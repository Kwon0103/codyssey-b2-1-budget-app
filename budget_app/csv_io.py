"""CSV 입출력. 큰 파일은 정렬된 임시 묶음으로 나누어 병합한다."""

import csv
from contextlib import ExitStack, closing, contextmanager
from itertools import islice
from operator import attrgetter
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Iterable, Iterator

from .models import LedgerError, Transaction, positive, split_tags
from .storage import JsonLines, Repository, atomic_path, newest_first

COLUMNS = ("date", "type", "category", "amount", "memo", "tags")
BATCH_SIZE = 2000


@contextmanager
def large_csv_fields() -> Iterator[None]:
    # Windows의 C long에서도 허용되는 크기로 확장하고 호출자의 설정을 복원한다.
    previous = csv.field_size_limit()
    csv.field_size_limit(max(previous, 2**31 - 1))
    try:
        yield
    finally:
        csv.field_size_limit(previous)


def read_csv(path: Path, categories: set[str]) -> Iterator[Transaction]:
    with path.open(encoding="utf-8-sig", newline="") as file:
        reader = csv.DictReader(file, strict=True)
        fields = reader.fieldnames or []
        if not set(COLUMNS[:4]).issubset(fields) or len(set(fields)) != len(fields):
            raise LedgerError(
                "CSV 헤더가 잘못되었습니다.",
                "date,type,category,amount,memo,tags 순서의 헤더를 확인하세요.",
            )
        for row in reader:
            try:
                if None in row or None in row.values():
                    raise LedgerError(
                        "열 수가 헤더와 다릅니다.",
                        "쉼표가 있는 값은 큰따옴표로 감싸세요.",
                    )
                item = Transaction(
                    date=row["date"].strip(),
                    type=row["type"].strip(),
                    category=row["category"].strip(),
                    amount=positive(row["amount"].strip()),
                    memo=row.get("memo", ""),
                    tags=split_tags(row.get("tags", "")),
                )
                if item.category not in categories:
                    raise LedgerError(
                        f"미등록 카테고리입니다 ({item.category}).",
                        "category add로 먼저 등록하세요.",
                    )
                yield item
            except LedgerError as exc:
                raise LedgerError(
                    f"CSV {reader.line_num}행 오류. {exc}", exc.hint
                ) from exc


@contextmanager
def merge_runs(
    runs: Iterable[JsonLines[Transaction]],
) -> Iterator[Iterator[Transaction]]:
    # Windows에서는 병합 도중 오류가 나도 임시 폴더를 지우기 전에 모든 파일을 닫아야 한다.
    with ExitStack() as stack:
        readers = [stack.enter_context(closing(iter(run))) for run in runs]
        yield newest_first(*readers)


def import_csv(repo: Repository, source: Path) -> int:
    categories = {category.name for category in repo.categories}
    rows = read_csv(source, categories)
    count = 0
    with large_csv_fields(), TemporaryDirectory(dir=repo.directory) as directory:
        runs: dict[int, JsonLines[Transaction]] = {}
        while batch := list(islice(rows, BATCH_SIZE)):
            count += len(batch)
            batch.reverse()
            batch.sort(key=attrgetter("date"), reverse=True)
            run = JsonLines(Path(directory) / f"{count}.jsonl", Transaction)
            run.write(batch)
            # 같은 크기의 묶음끼리 병합해 동시에 여는 파일 수를 제한한다.
            level = 0
            while level in runs:
                older = runs.pop(level)
                with merge_runs([run, older]) as merged:
                    run.write(merged)
                older.path.unlink()
                level += 1
            runs[level] = run
        if count:
            with merge_runs(runs[level] for level in sorted(runs)) as merged:
                repo.insert(merged)
    return count


def export_csv(target: Path, rows: Iterable[Transaction]) -> int:
    if target.suffix.lower() != ".csv":
        raise LedgerError(
            "내보낼 파일 이름이 잘못되었습니다.", "--out에 .csv 파일 경로를 지정하세요."
        )
    count = 0
    with atomic_path(target) as temporary:
        with temporary.open("w", encoding="utf-8", newline="") as file:
            writer = csv.writer(file)
            writer.writerow(COLUMNS)
            for row in rows:
                writer.writerow(
                    (
                        row.date,
                        row.type,
                        row.category,
                        row.amount,
                        row.memo,
                        ",".join(row.tags),
                    )
                )
                count += 1
    return count

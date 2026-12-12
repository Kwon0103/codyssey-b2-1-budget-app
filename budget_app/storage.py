"""JSONL 순차 읽기, 원자적 교체, 실행 간 파일 잠금."""

import json
import os
import tempfile
from contextlib import contextmanager
from dataclasses import asdict
from datetime import datetime
from heapq import merge
from operator import attrgetter
from pathlib import Path
from typing import Generator, Generic, Iterable, Iterator, TypeVar
from zipfile import ZIP_DEFLATED, ZipFile

from .models import Budget, Category, LedgerError, Rule, Transaction

T = TypeVar("T", Budget, Category, Rule, Transaction)
DEFAULT_CATEGORIES = ("food", "transport", "rent", "salary", "etc")


@contextmanager
def locked(directory: Path) -> Iterator[None]:
    directory.mkdir(parents=True, exist_ok=True)
    with (directory / ".budget.lock").open("a+b") as handle:
        try:
            if os.name == "nt":
                import msvcrt

                handle.seek(0)
                msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl

                fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as exc:
            raise LedgerError(
                "저장 폴더를 잠글 수 없습니다.", "다른 실행이 끝난 뒤 다시 시도하세요."
            ) from exc
        yield


@contextmanager
def atomic_path(target: Path) -> Iterator[Path]:
    # 같은 파일 시스템에서만 원자적으로 교체할 수 있다.
    with tempfile.NamedTemporaryFile(
        dir=target.parent, suffix=".tmp", delete=False
    ) as file:
        temporary = Path(file.name)
    try:
        yield temporary
        with temporary.open("r+b") as file:
            os.fsync(file.fileno())
        os.replace(temporary, target)
    finally:
        temporary.unlink(missing_ok=True)


class JsonLines(Generic[T]):
    def __init__(self, path: Path, model: type[T]):
        self.path = path
        self.model = model

    def __iter__(self) -> Generator[T, None, None]:
        with self.path.open(encoding="utf-8") as file:
            for number, line in enumerate(file, 1):
                try:
                    data = json.loads(line)
                    if self.model in (Transaction, Rule) and "id" not in data:
                        raise ValueError("id 누락")
                    yield self.model(**data)
                except (
                    TypeError,
                    AttributeError,
                    ValueError,
                    LedgerError,
                    RecursionError,
                ) as exc:
                    raise LedgerError(
                        f"{self.path.name} {number}행을 읽을 수 없습니다 ({exc}).",
                        "해당 행의 JSON과 필드를 확인하거나 백업을 복원하세요.",
                    ) from exc

    def write(self, rows: Iterable[T]) -> None:
        with atomic_path(self.path) as temporary:
            with temporary.open("w", encoding="utf-8") as file:
                for row in rows:
                    file.write(json.dumps(asdict(row), ensure_ascii=False) + "\n")


def newest_first(*streams: Iterable[Transaction]) -> Iterator[Transaction]:
    return merge(*streams, key=attrgetter("date"), reverse=True)


class Repository:
    def __init__(self, directory: Path):
        self.directory = directory
        self.transactions = JsonLines(directory / "transactions.jsonl", Transaction)
        self.categories = JsonLines(directory / "categories.jsonl", Category)
        self.budgets = JsonLines(directory / "budgets.jsonl", Budget)
        self.rules = JsonLines(directory / "rules.jsonl", Rule)
        self.paths = [
            self.transactions.path,
            self.categories.path,
            self.budgets.path,
            self.rules.path,
        ]
        for path in self.paths:
            if not path.exists():
                path.touch()
        if not self.categories.path.stat().st_size:
            self.categories.write(Category(name) for name in DEFAULT_CATEGORIES)

    def insert(self, ordered: Iterable[Transaction]) -> None:
        self.transactions.write(newest_first(ordered, self.transactions))

    def backup(self) -> Path:
        target = self.directory / datetime.now().strftime("backup-%Y%m%d-%H%M%S-%f.zip")
        with atomic_path(target) as temporary:
            with ZipFile(temporary, "w", ZIP_DEFLATED) as archive:
                for path in self.paths:
                    archive.write(path, path.name)
        return target

"""명령행 인자, 대화형 입력, 종료 코드."""

import argparse
import csv
import sys
from functools import wraps
from itertools import islice
from pathlib import Path
from typing import Callable

from .csv_io import export_csv, import_csv
from .formatting import print_rows, print_summary
from .models import (
    Budget,
    LedgerError,
    Rule,
    Transaction,
    check_date,
    positive,
    split_tags,
)
from .service import Ledger
from .storage import Repository, locked


class Parser(argparse.ArgumentParser):
    def __init__(self, **kwargs):
        super().__init__(allow_abbrev=False, add_help=False, **kwargs)
        self.add_argument("--help", action="help", help="사용법 표시")
        self.add_argument(
            "--data-dir",
            type=Path,
            default=argparse.SUPPRESS,
            help="저장 폴더 (기본 ./data)",
        )

    def error(self, message: str) -> None:
        raise LedgerError(message, f"{self.prog} --help로 사용법을 확인하세요.")


def parser() -> Parser:
    root = Parser(prog="python -m budget_app", description="나만의 용돈 기입장")
    commands = root.add_subparsers(dest="command", required=True)

    commands.add_parser("add", help="대화형 거래 추가")
    listing = commands.add_parser("list", help="최근 거래 조회")
    listing.add_argument("--limit", default="10", help="출력 건수 (기본 10)")

    search = commands.add_parser("search", help="조건에 맞는 거래 검색")
    search.add_argument("--category")
    search.add_argument("--type", choices=("income", "expense"))
    search.add_argument("--q", help="메모에 포함된 문자열")
    search.add_argument("--tag", help="일치하는 태그 하나")

    update = commands.add_parser("update", help="옵션으로 거래 수정")
    update.add_argument("--id", required=True)
    update.add_argument("--date", metavar="YYYY-MM-DD")
    update.add_argument("--type", choices=("income", "expense"))
    update.add_argument("--category")
    update.add_argument("--amount")
    update.add_argument("--memo", help="빈 문자열로 삭제")
    update.add_argument("--tags", help="쉼표로 구분, 빈 문자열로 삭제")
    delete = commands.add_parser("delete", help="거래 삭제")
    delete.add_argument("--id", required=True)

    summary = commands.add_parser("summary", help="월별 수지와 카테고리별 지출")
    summary.add_argument("--top", default="3", help="상위 카테고리 수 (기본 3)")
    budget = commands.add_parser("budget", help="월 예산 관리").add_subparsers(
        dest="action", required=True
    )
    setting = budget.add_parser("set", help="예산 등록 또는 변경")
    setting.add_argument("--amount", required=True)
    getting = budget.add_parser("get", help="예산 조회")

    category = commands.add_parser("category", help="카테고리 관리").add_subparsers(
        dest="action", required=True
    )
    category.add_parser("list", help="목록 조회")
    for action, help_text in [("add", "등록"), ("remove", "삭제")]:
        category.add_parser(action, help=help_text).add_argument(
            "--name", help="생략 시 대화형 입력"
        )

    commands.add_parser("backup", help="저장 파일을 ZIP으로 백업")
    repeat = commands.add_parser("repeat", help="매월 반복 거래 관리").add_subparsers(
        dest="action", required=True
    )
    repeat.add_parser("add", help="대화형 반복 규칙 등록")
    repeat.add_parser("list", help="규칙 목록 조회")
    repeat.add_parser("remove", help="규칙 삭제").add_argument("--id", required=True)
    generate = repeat.add_parser("generate", help="해당 월의 반복 거래 생성")
    for command in (setting, getting, summary, generate):
        command.add_argument("--month", required=True, metavar="YYYY-MM")

    load = commands.add_parser("import", help="CSV 일괄 등록")
    load.add_argument("--from", dest="source", type=Path, required=True, metavar="CSV")
    save = commands.add_parser(
        "export", help="CSV 저장", description="월 또는 시작일과 종료일을 지정하세요."
    )
    save.add_argument("--out", type=Path, required=True, metavar="CSV")
    save.add_argument("--month", metavar="YYYY-MM")
    for command in (search, save):
        command.add_argument("--from", dest="start", metavar="YYYY-MM-DD")
        command.add_argument("--to", dest="end", metavar="YYYY-MM-DD")
    return root


def prompt(label: str) -> str:
    return input(label).removeprefix("\ufeff").strip()


def read_entry(ledger: Ledger, recurring: bool) -> None:
    if recurring:
        day = positive(prompt("매월 반복일(1~31): "), "반복일")
        if day > 31:
            raise LedgerError("반복일이 너무 큽니다.", "1~31을 입력하세요.")
    else:
        date = check_date(prompt("날짜(YYYY-MM-DD): "))
    kind = prompt("타입(income/expense): ")
    if kind not in ("income", "expense"):
        raise LedgerError(
            "잘못된 거래 타입입니다.", "income 또는 expense를 입력하세요."
        )
    names = ", ".join(c.name for c in ledger.repo.categories)
    category = prompt(f"카테고리({names}): ")
    ledger.require_category(category)
    amount = positive(prompt("금액(양수): "))
    memo = input("메모(선택): ")
    tags = split_tags(input("태그(쉼표로 구분, 선택): "))
    if recurring:
        rule = Rule(
            day=day, type=kind, category=category, amount=amount, memo=memo, tags=tags
        )
        ledger.add_rule(rule)
        print(f"[저장 완료] id={rule.id}")
    else:
        row = Transaction(
            date=date, type=kind, category=category, amount=amount, memo=memo, tags=tags
        )
        ledger.add(row)
        print(f"[저장 완료] id={row.id}")


def execute(args: argparse.Namespace, ledger: Ledger) -> None:
    repo = ledger.repo
    match args.command:
        case "add":
            read_entry(ledger, False)
        case "list":
            print_rows(islice(repo.transactions, positive(args.limit, "출력 건수")))
        case "search":
            print_rows(
                ledger.search(
                    start=args.start,
                    end=args.end,
                    category=args.category,
                    kind=args.type,
                    query=args.q,
                    tag=args.tag,
                )
            )
        case "update":
            changes = {
                name: value
                for name in ("date", "type", "category", "memo")
                if (value := getattr(args, name)) is not None
            }
            if args.amount is not None:
                changes["amount"] = positive(args.amount)
            if args.tags is not None:
                changes["tags"] = split_tags(args.tags)
            ledger.change(args.id, changes)
            print(f"[수정 완료] id={args.id}")
        case "delete":
            ledger.change(args.id, None)
            print(f"[삭제 완료] id={args.id}")
        case "summary":
            print_summary(ledger.summarize(args.month), positive(args.top, "순위"))
        case "budget":
            if args.action == "set":
                budget = Budget(args.month, positive(args.amount))
                ledger.set_budget(budget)
                print(f"[저장 완료] {budget.month} 예산 {budget.amount:,}원")
            else:
                amount = ledger.get_budget(args.month)
                print(
                    f"{args.month} 예산 {amount:,}원" if amount else "설정된 예산 없음"
                )
        case "category":
            if args.action == "list":
                for category in repo.categories:
                    print(f"- {category.name}")
            else:
                name = (
                    prompt("카테고리명: ") if args.name is None else args.name.strip()
                )
                if args.action == "add":
                    ledger.add_category(name)
                    print(f"[저장 완료] category={name}")
                else:
                    ledger.remove_category(name)
                    print(f"[삭제 완료] category={name}")
        case "import":
            print(f"[완료] imported={import_csv(repo, args.source)}")
        case "export":
            if args.month is None and (args.start is None or args.end is None):
                raise LedgerError(
                    "내보낼 기간이 필요합니다.",
                    "--month 또는 --from과 --to를 함께 지정하세요.",
                )
            rows = ledger.search(month=args.month, start=args.start, end=args.end)
            print(f"[완료] {args.out} ({export_csv(args.out, rows)}건)")
        case "backup":
            print(f"[백업 완료] {repo.backup()}")
        case "repeat":
            match args.action:
                case "add":
                    read_entry(ledger, True)
                case "list":
                    print_rows(repo.rules)
                case "remove":
                    ledger.remove_rule(args.id)
                    print(f"[삭제 완료] id={args.id}")
                case "generate":
                    print(f"[완료] {ledger.generate(args.month)}건 생성")


def handle_errors(function: Callable[[], int]) -> Callable[[], int]:
    @wraps(function)
    def wrapped() -> int:
        try:
            return function()
        except LedgerError as exc:
            message, hint = str(exc), exc.hint
        except (EOFError, KeyboardInterrupt):
            message, hint = "입력이 중단되었습니다.", "명령을 다시 실행하세요."
        except UnicodeError as exc:
            message, hint = str(exc), "파일 및 터미널의 UTF-8 인코딩을 확인하세요."
        except csv.Error as exc:
            message, hint = str(exc), "CSV의 구분자와 큰따옴표를 확인하세요."
        except OSError as exc:
            message, hint = str(exc), "파일 경로, 권한과 디스크 여유 공간을 확인하세요."
        except (ValueError, OverflowError) as exc:
            message, hint = str(exc), "입력값의 형식과 크기를 확인하세요."
        print(f"[오류] {message}\n[힌트] {hint}", file=sys.stderr)
        return 1

    return wrapped


@handle_errors
def main() -> int:
    args = parser().parse_args()
    directory = getattr(args, "data_dir", Path("data"))
    with locked(directory):
        execute(args, Ledger(Repository(directory)))
    return 0

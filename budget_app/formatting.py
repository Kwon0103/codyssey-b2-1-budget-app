"""콘솔 출력 형식."""

import unicodedata
from decimal import Decimal
from typing import Iterable

from .models import Rule, Transaction
from .service import Summary


def pad(value: str, width: int) -> str:
    used = sum(
        2 if unicodedata.east_asian_width(char) in ("W", "F") else 1 for char in value
    )
    return value + " " * max(0, width - used)


def print_rows(rows: Iterable[Transaction | Rule]) -> None:
    found = False
    for row in rows:
        found = True
        when = (
            row.date if isinstance(row, Transaction) else pad(f"매월 {row.day}일", 10)
        )
        memo = " ".join(row.memo.splitlines()).replace("\t", " ")
        print(
            f"{row.id:<35} | {when} | {row.type:<7} | {pad(row.category, 12)} | "
            f"{row.amount:>10,}원 | {memo} | {', '.join(row.tags)}"
        )
    if not found:
        print("데이터 없음")


def print_summary(summary: Summary, top: int) -> None:
    spent = summary.spent
    if not summary.income and not spent:
        print("데이터 없음")
    print(f"총 수입 {summary.income:,}원")
    print(f"총 지출 {spent:,}원")
    print(f"잔액 {summary.income - spent:,}원")
    if summary.budget is not None:
        rate = Decimal(spent) * 100 / summary.budget
        print(f"예산 {summary.budget:,}원 (사용률 {rate:.1f}%)")
        if spent > summary.budget:
            print(f"[경고] 예산 초과 {spent - summary.budget:,}원")
    if spent:
        print(f"\n지출 TOP {top}")
        for index, (name, amount) in enumerate(summary.expenses.most_common(top), 1):
            print(f"{index}) {name} {amount:,}원")

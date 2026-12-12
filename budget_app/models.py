"""거래와 설정에 공통으로 적용하는 입력 규칙."""

import re
from calendar import monthrange
from dataclasses import dataclass, field
from datetime import date
from uuid import uuid4


class LedgerError(Exception):
    def __init__(self, message: str, hint: str):
        super().__init__(message)
        self.hint = hint


def check_date(value: str) -> str:
    try:
        if not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", value):
            raise ValueError
        date.fromisoformat(value)
    except ValueError:
        raise LedgerError(
            f"잘못된 날짜입니다 ({value}).",
            "YYYY-MM-DD 형식으로 실제 날짜를 입력하세요.",
        ) from None
    return value


def check_month(value: str) -> str:
    try:
        check_date(value + "-01")
    except LedgerError:
        raise LedgerError(
            f"잘못된 월입니다 ({value}).", "YYYY-MM 형식으로 입력하세요. 예) 2024-01"
        ) from None
    return value


def positive(value: str, label: str = "금액") -> int:
    if not re.fullmatch(r"[0-9]+", value) or int(value) == 0:
        raise LedgerError(
            f"{label} 입력이 올바르지 않습니다.", "0보다 큰 정수를 입력하세요."
        )
    return int(value)


def split_tags(value: str) -> list[str]:
    return [tag.strip() for tag in value.split(",") if tag.strip()]


def check_amount(amount: int) -> None:
    if type(amount) is not int or amount <= 0:
        raise LedgerError("잘못된 금액입니다.", "양의 정수를 입력하세요.")


@dataclass(frozen=True)
class Category:
    name: str

    def __post_init__(self) -> None:
        if (
            not self.name.strip()
            or self.name != self.name.strip()
            or not self.name.isprintable()
        ):
            raise LedgerError(
                "카테고리명이 올바르지 않습니다.",
                "공백이나 줄바꿈 없이 이름을 입력하세요.",
            )


@dataclass(frozen=True)
class Budget:
    month: str
    amount: int

    def __post_init__(self) -> None:
        check_month(self.month)
        check_amount(self.amount)


@dataclass(frozen=True, kw_only=True)
class Entry:
    type: str
    category: str
    amount: int
    memo: str = ""
    tags: list[str] = field(default_factory=list)

    def __post_init__(self) -> None:
        if self.type not in ("income", "expense"):
            raise LedgerError(
                "잘못된 거래 타입입니다.", "income 또는 expense를 입력하세요."
            )
        Category(self.category)
        check_amount(self.amount)
        if (
            not isinstance(self.memo, str)
            or not isinstance(self.tags, list)
            or not all(
                isinstance(tag, str) and tag and "," not in tag for tag in self.tags
            )
        ):
            raise LedgerError(
                "잘못된 메모 또는 태그입니다.",
                "메모는 문자열, 태그는 문자열 목록을 사용하세요.",
            )


@dataclass(frozen=True, kw_only=True)
class Transaction(Entry):
    date: str
    id: str = field(default_factory=lambda: "TX-" + uuid4().hex)

    def __post_init__(self) -> None:
        super().__post_init__()
        check_date(self.date)
        if not isinstance(self.id, str) or not self.id:
            raise ValueError("거래 id가 비어 있습니다.")


@dataclass(frozen=True, kw_only=True)
class Rule(Entry):
    day: int
    id: str = field(default_factory=lambda: "R-" + uuid4().hex)

    def __post_init__(self) -> None:
        super().__post_init__()
        if type(self.day) is not int or not 1 <= self.day <= 31:
            raise LedgerError("반복일이 올바르지 않습니다.", "1~31을 입력하세요.")
        if not isinstance(self.id, str) or not self.id.startswith("R-"):
            raise ValueError("잘못된 반복 규칙 id입니다.")

    def transaction(self, month: str) -> Transaction:
        year, number = map(int, check_month(month).split("-"))
        day = min(self.day, monthrange(year, number)[1])
        return Transaction(
            id=f"TX-{self.id[2:]}-{month}",
            date=f"{month}-{day:02}",
            type=self.type,
            category=self.category,
            amount=self.amount,
            memo=self.memo,
            tags=self.tags,
        )

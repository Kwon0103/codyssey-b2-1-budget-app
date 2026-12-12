"""거래 검색, 변경, 집계 및 반복 규칙."""

from collections import Counter
from dataclasses import dataclass, field, replace
from itertools import chain
from operator import attrgetter
from typing import Iterator

from .models import (
    Budget,
    Category,
    LedgerError,
    Rule,
    Transaction,
    check_date,
    check_month,
)
from .storage import Repository, newest_first


@dataclass
class Summary:
    income: int = 0
    expenses: Counter[str] = field(default_factory=Counter)
    budget: int | None = None

    @property
    def spent(self) -> int:
        return self.expenses.total()


class Ledger:
    def __init__(self, repo: Repository):
        self.repo = repo

    def require_category(self, name: str) -> None:
        if Category(name) not in self.repo.categories:
            raise LedgerError(
                f"미등록 카테고리입니다 ({name}).",
                "category list로 확인하거나 category add로 등록하세요.",
            )

    def add_category(self, name: str) -> None:
        category = Category(name)
        if category in self.repo.categories:
            raise LedgerError(
                "이미 등록된 카테고리입니다.", "category list로 목록을 확인하세요."
            )
        self.repo.categories.write(chain(self.repo.categories, [category]))

    def remove_category(self, name: str) -> None:
        self.require_category(name)
        if any(
            row.category == name
            for row in chain(self.repo.rules, self.repo.transactions)
        ):
            raise LedgerError(
                "사용 중인 카테고리입니다.",
                "관련 거래와 반복 규칙을 먼저 변경하거나 삭제하세요.",
            )
        self.repo.categories.write(c for c in self.repo.categories if c.name != name)

    def add(self, item: Transaction) -> None:
        self.require_category(item.category)
        self.repo.insert([item])

    def change(
        self, item_id: str, changes: dict[str, str | int | list[str]] | None
    ) -> None:
        matches = (row for row in self.repo.transactions if row.id == item_id)
        current = next(matches, None)
        if current is None:
            raise LedgerError(
                f"없는 데이터입니다 ({item_id}).",
                "list 또는 search에서 거래 id를 확인하세요.",
            )
        if next(matches, None) is not None:
            raise LedgerError(
                f"중복된 거래 id입니다 ({item_id}). 변경하지 않았습니다.",
                "transactions.jsonl에서 중복 항목을 확인하거나 백업을 복원하세요.",
            )
        others = (row for row in self.repo.transactions if row.id != item_id)
        if changes is None:
            self.repo.transactions.write(others)
            return
        if not changes:
            raise LedgerError(
                "수정할 항목이 없습니다.", "update --help에서 수정 옵션을 확인하세요."
            )
        updated = replace(current, **changes)
        self.require_category(updated.category)
        self.repo.transactions.write(newest_first([updated], others))

    def search(
        self,
        *,
        start: str | None = None,
        end: str | None = None,
        month: str | None = None,
        category: str | None = None,
        kind: str | None = None,
        query: str | None = None,
        tag: str | None = None,
    ) -> Iterator[Transaction]:
        if start is not None:
            check_date(start)
        if end is not None:
            check_date(end)
        if start and end and start > end:
            raise LedgerError(
                "시작일이 종료일보다 늦습니다.", "--from과 --to를 확인하세요."
            )
        if month is not None:
            check_month(month)
        if category is not None:
            self.require_category(category)
        for row in self.repo.transactions:
            if (start and row.date < start) or (month and row.date[:7] < month):
                break
            if (end and row.date > end) or (month and row.date[:7] != month):
                continue
            if category is not None and row.category != category:
                continue
            if kind is not None and row.type != kind:
                continue
            if query is not None and query.casefold() not in row.memo.casefold():
                continue
            if tag is not None and tag not in row.tags:
                continue
            yield row

    def set_budget(self, budget: Budget) -> None:
        others = (row for row in self.repo.budgets if row.month != budget.month)
        self.repo.budgets.write(chain(others, [budget]))

    def get_budget(self, month: str) -> int | None:
        check_month(month)
        return next((b.amount for b in self.repo.budgets if b.month == month), None)

    def summarize(self, month: str) -> Summary:
        result = Summary(budget=self.get_budget(month))
        for row in self.search(month=month):
            if row.type == "income":
                result.income += row.amount
            else:
                result.expenses[row.category] += row.amount
        return result

    def add_rule(self, rule: Rule) -> None:
        self.require_category(rule.category)
        self.repo.rules.write(chain(self.repo.rules, [rule]))

    def remove_rule(self, rule_id: str) -> None:
        if not any(rule.id == rule_id for rule in self.repo.rules):
            raise LedgerError(
                "없는 반복 규칙입니다.", "repeat list에서 id를 확인하세요."
            )
        self.repo.rules.write(rule for rule in self.repo.rules if rule.id != rule_id)

    def generate(self, month: str) -> int:
        check_month(month)
        items = (rule.transaction(month) for rule in self.repo.rules)
        pending = {item.id: item for item in items}
        for row in self.repo.transactions:
            pending.pop(row.id, None)
        if pending:
            self.repo.insert(
                sorted(pending.values(), key=attrgetter("date"), reverse=True)
            )
        return len(pending)

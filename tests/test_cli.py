import csv
import io
import json
import os
import subprocess
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from zipfile import ZipFile

from budget_app.cli import main
from budget_app.storage import locked


class CliTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name)
        self.data = self.folder / "장부"
        self.transactions = self.data / "transactions.jsonl"
        self.csv = self.folder / "거래.csv"

    def cli(self, *args, stdin="", error=False):
        argv = ["budget_app", "--data-dir", str(self.data), *map(str, args)]
        out, err = io.StringIO(), io.StringIO()
        with patch.multiple(
            sys, argv=argv, stdin=io.StringIO(stdin), stdout=out, stderr=err
        ):
            try:
                status = main()
            except SystemExit as exc:
                status = exc.code
        if error:
            self.assertNotEqual(status, 0, out.getvalue())
            self.assertIn("[힌트]", err.getvalue())
            self.assertNotIn("Traceback", err.getvalue())
            return err.getvalue()
        self.assertEqual(status, 0, err.getvalue())
        return out.getvalue()

    def add(
        self,
        day="2024-01-15",
        category="food",
        amount=15000,
        kind="expense",
        memo="점심",
    ):
        result = self.cli(
            "add",
            stdin=f"\ufeff{day}\n{kind}\n{category}\n{amount}\n{memo}\nmeal, 외식\n",
        )
        return result.split("id=")[1].strip()

    def test_help_without_initializing_files(self):
        paths = [
            "",
            "list",
            "add",
            "delete",
            "update",
            "search",
            "summary",
            "export",
            "import",
            "budget",
            "budget get",
            "budget set",
            "backup",
            "category",
            "category list",
            "category add",
            "category remove",
            "repeat",
            "repeat add",
            "repeat list",
            "repeat remove",
            "repeat generate",
        ]
        for path in paths:
            with self.subTest(path=path):
                self.assertIn("--help", self.cli(*path.split(), "--help"))
        self.assertFalse(self.data.exists())

    def test_crud_date_order_and_filters(self):
        first = self.add(memo="Lunch 점심")
        second = self.add(day="2024-01-16")
        third = self.add(day="2024-01-01", category="rent")
        self.assertTrue(self.cli("list", "--limit", 1).startswith(second))
        output = self.cli(
            "search",
            "--from",
            "2024-01-01",
            "--to",
            "2024-01-15",
            "--category",
            "food",
            "--type",
            "expense",
            "--q",
            "lunch",
            "--tag",
            "외식",
        )
        self.assertIn(first, output)
        self.assertNotIn(second, output)
        self.assertNotIn(third, output)
        self.cli(
            "update",
            "--id",
            third,
            "--date",
            "2024-02-01",
            "--amount",
            50000,
            "--type",
            "income",
            "--category",
            "salary",
            "--memo",
            "",
            "--tags",
            "",
        )
        updated = self.cli("list").splitlines()[0]
        for value in (third, "2024-02-01", "income", "salary", "50,000"):
            self.assertIn(value, updated)
        self.assertNotIn("점심", updated)
        self.assertNotIn(third, self.cli("search", "--tag", "meal"))
        self.cli("delete", "--id", third)
        self.assertNotIn(third, self.cli("list"))
        for command in ("delete", "update"):
            self.assertIn("없는 데이터", self.cli(command, "--id", third, error=True))

    def test_invalid_inputs_do_not_modify_transactions(self):
        item = self.add()
        before = self.transactions.read_bytes()
        for raw in (
            "2023-02-29",
            "20240201",
            "2024-01-01\nother",
            "2024-01-01\nincome\nmissing",
            "2024-01-01\nincome\nsalary\n0",
            "",
        ):
            self.cli("add", stdin=raw, error=True)
        for command in (
            "list --limit 0",
            "summary --month 2024-13",
            "summary --month 2024-01 --top -2",
            "budget set --month 2024-02 --amount -1",
            "search --type typo",
            "search --from 2024-02-01 --to 2024-01-01",
            "delete",
            "unknown",
        ):
            self.cli(*command.split(), error=True)
        for options in (
            "--amount 0",
            "--amount 1.5",
            "--category missing",
            "--date 2024-2-01",
            "",
        ):
            self.cli("update", "--id", item, *options.split(), error=True)
        self.assertEqual(before, self.transactions.read_bytes())

    def test_duplicate_id_cannot_modify_or_delete_either_row(self):
        item = self.add()
        duplicate = json.loads(self.transactions.read_text(encoding="utf-8"))
        duplicate["amount"] = 42
        with self.transactions.open("a", encoding="utf-8") as file:
            file.write(json.dumps(duplicate) + "\n")
        original = self.transactions.read_bytes()
        for args in (("update", "--amount", "5"), ("delete",)):
            with self.subTest(args=args):
                message = self.cli(*args, "--id", item, error=True)
                self.assertIn("중복", message)
                self.assertEqual(self.transactions.read_bytes(), original)

    def test_deep_json_includes_filename_and_hint(self):
        self.cli("list")
        self.transactions.write_text("[" * 1500 + "]" * 1500, encoding="utf-8")
        self.assertIn("transactions.jsonl 1행", self.cli("list", error=True))

    def test_legacy_pipe_can_report_success_for_unicode_category(self):
        process = subprocess.run(
            [
                sys.executable,
                "-m",
                "budget_app",
                "--data-dir",
                str(self.data),
                "category",
                "add",
                "--name",
                "🍎",
            ],
            cwd=Path(__file__).resolve().parents[1],
            env=dict(os.environ, PYTHONIOENCODING="cp949"),
            capture_output=True,
            timeout=15,
        )
        self.assertEqual(process.returncode, 0, process.stderr)
        self.assertIn("저장 완료", process.stdout.decode("cp949"))
        self.assertIn("🍎", self.cli("category", "list"))

    def test_summary_budget_and_top(self):
        self.add(category="salary", amount=50000, kind="income")
        self.add()
        self.add(category="rent", amount=20000)
        self.add("2024-02-01")
        self.add(amount=1000)
        for amount in (36000, 30000):
            self.cli("budget", "set", "--month", "2024-01", "--amount", amount)
            output = self.cli("summary", "--month", "2024-01", "--top", 1)
            self.assertEqual("경고" in output, amount == 30000)
        self.assertIn("30,000원", self.cli("budget", "get", "--month", "2024-01"))
        for value in (
            "총 수입 50,000원",
            "총 지출 36,000원",
            "잔액 14,000원",
            "120.0%",
            "1) rent 20,000원",
        ):
            self.assertIn(value, output)
        self.assertNotIn("food", output)
        self.assertIn("데이터 없음", self.cli("summary", "--month", "2024-03"))

    def test_categories_and_repeat(self):
        self.cli("category", "add", stdin="저축\n")
        self.cli("category", "add", "--name", "저축", error=True)
        rule = (
            self.cli("repeat", "add", stdin="31\nexpense\n저축\n5000\n\n\n")
            .split("id=")[1]
            .strip()
        )
        self.assertIn(rule, self.cli("repeat", "list"))
        self.cli("category", "remove", "--name", "저축", error=True)
        for count in [1, 0]:
            self.assertIn(
                f"{count}건", self.cli("repeat", "generate", "--month", "2024-02")
            )
        self.cli("repeat", "remove", "--id", rule)
        self.cli("category", "remove", "--name", "저축", error=True)
        listing = self.cli("list")
        self.assertIn("2024-02-29", listing)
        self.cli("delete", "--id", listing.split()[0])
        self.cli("category", "remove", stdin="저축\n")
        self.assertNotIn("저축", self.cli("category", "list"))

    def test_csv_roundtrip_and_range(self):
        self.add(memo='점심, "한식"')
        self.add("2024-02-01")
        self.cli("export", "--out", self.csv, "--from", "2024-01-15", error=True)
        self.cli(
            "export", "--out", self.csv, "--from", "2024-01-15", "--to", "2024-01-15"
        )
        with self.csv.open(encoding="utf-8", newline="") as file:
            rows = list(csv.DictReader(file))
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["memo"], '점심, "한식"')
        self.assertEqual(rows[0]["tags"], "meal,외식")
        self.data = self.folder / "복사본"
        self.assertIn("imported=1", self.cli("import", "--from", self.csv))
        self.assertIn("한식", self.cli("search", "--tag", "외식"))
        self.assertIn(
            "0건", self.cli("export", "--month", "2024-02", "--out", self.csv)
        )

    def test_large_csv_field_roundtrip_restores_limit(self):
        memo = "한" * 131073
        previous = csv.field_size_limit()
        self.add(memo=memo)
        self.cli("export", "--month", "2024-01", "--out", self.csv)
        self.data = self.folder / "복사본"
        self.cli("import", "--from", self.csv)
        self.assertIn(memo, self.cli("list"))
        self.assertEqual(csv.field_size_limit(), previous)
        self.csv.write_text("bad header", encoding="utf-8")
        self.cli("import", "--from", self.csv, error=True)
        self.assertEqual(csv.field_size_limit(), previous)

    @patch("budget_app.csv_io.BATCH_SIZE", 2)
    def test_csv_many_batches_and_invalid_last_row(self):
        self.add()
        before = self.transactions.read_bytes()
        rows = "date,type,category,amount\n" + "".join(
            f"2024-01-{day:02},expense,food,{day}\n"
            for day in (4, 1, 2, 9, 5, 8, 7, 3, 6)
        )
        for invalid in (
            "badheader",
            rows + "2024-01-01,income,bad,10",
            rows + "2024-01-01,income,food,1,x",
        ):
            self.csv.write_text(invalid, encoding="utf-8")
            self.cli("import", "--from", self.csv, error=True)
            self.assertEqual(before, self.transactions.read_bytes())
        self.csv.write_text(rows, encoding="utf-8-sig")
        self.assertIn("imported=9", self.cli("import", "--from", self.csv))
        dates = [
            json.loads(line)["date"]
            for line in self.transactions.read_text(encoding="utf-8").splitlines()
        ]
        self.assertEqual(dates, sorted(dates, reverse=True))
        self.assertEqual(len(dates), 10)

    def test_lazy_list_and_damaged_file(self):
        item = self.add()
        with self.transactions.open("a", encoding="utf-8") as file:
            file.write("{bad json}\n")
        before = self.transactions.read_bytes()
        self.assertIn(item, self.cli("list", "--limit", 1))
        self.assertIn("2행", self.cli("delete", "--id", item, error=True))
        self.assertEqual(before, self.transactions.read_bytes())
        self.csv.write_bytes(b"previous export")
        self.cli("export", "--month", "2024-01", "--out", self.csv, error=True)
        self.assertEqual(self.csv.read_bytes(), b"previous export")

    def test_import_closes_batch_files_when_existing_data_is_damaged(self):
        self.cli("list")
        self.transactions.write_bytes(b"broken\n")
        self.csv.write_text(
            "date,type,category,amount\n2024-01-01,expense,food,10\n", encoding="utf-8"
        )
        error = self.cli("import", "--from", self.csv, error=True)
        self.assertIn("transactions.jsonl 1행", error)
        self.assertEqual(self.transactions.read_bytes(), b"broken\n")
        self.assertFalse(any(path.is_dir() for path in self.data.iterdir()))

    def test_write_failure_and_concurrent_access(self):
        item = self.add()
        before = self.transactions.read_bytes()
        with patch(
            "budget_app.storage.os.replace", side_effect=PermissionError("파일 사용 중")
        ):
            self.cli("update", "--id", item, "--amount", 100, error=True)
        with locked(self.data):
            self.cli("delete", "--id", item, error=True)
        self.assertEqual(before, self.transactions.read_bytes())
        self.assertEqual(list(self.data.glob("*.tmp")), [])

    def test_backup_contents(self):
        self.add()
        self.cli("backup")
        with ZipFile(next(self.data.glob("backup-*.zip"))) as archive:
            self.assertEqual(len(archive.namelist()), 4)
            for file in self.data.glob("*.jsonl"):
                self.assertEqual(archive.read(file.name), file.read_bytes())

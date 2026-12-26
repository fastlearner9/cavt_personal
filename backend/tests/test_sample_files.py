import csv
from pathlib import Path
from uuid import uuid4

import pytest

from app.sample_files import SampleAccount, generate_sample_files


def test_sample_files_have_seven_real_acl_rows_and_arabic_scan(
    tmp_path: Path,
) -> None:
    staff_username = f"synthetic-staff-{uuid4().hex}"
    reviewer_username = f"synthetic-reviewer-{uuid4().hex}"
    accounts = [
        SampleAccount(staff_username, frozenset({"staff"})),
        SampleAccount(reviewer_username, frozenset({"reviewer"})),
    ]
    root = tmp_path / "incoming"

    generate_sample_files(root, accounts=accounts, roles={"staff", "reviewer"})

    with (root / "manifest.csv").open(encoding="utf-8", newline="") as stream:
        rows = list(csv.DictReader(stream))
    if len(rows) != 7:
        pytest.fail("sample manifest should contain seven records")
    if len({row["id"] for row in rows}) != len(rows):
        pytest.fail("sample record IDs should be unique")

    version_two = next(row for row in rows if row["version"] == "2")
    version_one = next(
        row
        for row in rows
        if row["id"] == version_two["supersedes"]
    )
    if version_one["title"] != version_two["title"]:
        pytest.fail("procedure versions should share a title")

    reviewer_row = next(
        row for row in rows if row["path"].endswith("reviewer-correspondence.txt")
    )
    if (
        reviewer_row["allowed_roles"] != "reviewer"
        or reviewer_row["reply_required"] != "true"
        or not reviewer_row["due_date"]
        or reviewer_row["reply_id"]
    ):
        pytest.fail("reviewer correspondence should require a dated reply")

    blank_acl = next(
        row for row in rows if row["path"].endswith("blank-permissions.txt")
    )
    if blank_acl["allowed_users"] or blank_acl["allowed_roles"]:
        pytest.fail("blank-permission sample must have no ACL grants")

    finance_row = next(
        row for row in rows if row["path"].endswith("restricted-finance.txt")
    )
    finance_text = (root / finance_row["path"]).read_text(encoding="utf-8")
    if (
        finance_row["allowed_users"] != staff_username
        or finance_row["allowed_roles"]
        or "FINANCE-ONLY-" not in finance_text
    ):
        pytest.fail("finance sample should be user-scoped and contain a unique phrase")
    second_root = tmp_path / "second-incoming"
    generate_sample_files(second_root, accounts=accounts, roles={"staff", "reviewer"})
    with (second_root / "manifest.csv").open(
        encoding="utf-8",
        newline="",
    ) as stream:
        second_finance_row = next(
            row
            for row in csv.DictReader(stream)
            if row["path"].endswith("restricted-finance.txt")
        )
    second_finance_text = (second_root / second_finance_row["path"]).read_text(
        encoding="utf-8"
    )
    if finance_text == second_finance_text:
        pytest.fail("separate sample generations should use distinct finance phrases")

    scanned_row = next(
        row for row in rows if row["path"].endswith("scanned-arabic.pdf")
    )
    if not (root / scanned_row["path"]).read_bytes().startswith(b"%PDF"):
        pytest.fail("Arabic scan sample should be a PDF")


def test_sample_file_generation_preserves_nonempty_incoming(
    tmp_path: Path,
) -> None:
    root = tmp_path / "incoming"
    root.mkdir()
    sentinel = root / "keep.txt"
    sentinel.write_text("keep", encoding="utf-8")

    with pytest.raises(FileExistsError):
        generate_sample_files(
            root,
            accounts=[
                SampleAccount(
                    f"synthetic-staff-{uuid4().hex}",
                    frozenset({"staff"}),
                )
            ],
            roles={"staff", "reviewer"},
        )

    if not sentinel.is_file():
        pytest.fail("existing incoming content must be preserved")

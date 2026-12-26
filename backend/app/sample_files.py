import csv
import secrets
import tempfile
from dataclasses import dataclass
from datetime import date, timedelta
from pathlib import Path
from uuid import uuid4

from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session, selectinload

from app.config import BACKEND_DIR
from app.folder_import import MANIFEST_FIELDS, _source_engine
from app.models import Role, User


INCOMING_DIR = BACKEND_DIR.parent / "incoming"


@dataclass(frozen=True)
class SampleAccount:
    username: str
    roles: frozenset[str]


def _write_scanned_arabic_pdf(path: Path) -> None:
    from PIL import Image, ImageDraw, ImageFont, features

    font_path = Path("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf")
    if not features.check("raqm") or not font_path.is_file():
        raise RuntimeError(
            "Arabic sample PDF generation requires Pillow RAQM and DejaVu Sans."
        )
    image = Image.new("RGB", (1800, 650), "white")
    draw = ImageDraw.Draw(image)
    font = ImageFont.truetype(
        str(font_path),
        64,
        layout_engine=ImageFont.Layout.RAQM,
    )
    draw.text(
        (1700, 250),
        "محضر اجتماع اصطناعي لأرشيف المركبات.",
        font=font,
        fill="black",
        direction="rtl",
        language="ar",
    )
    image.save(path, "PDF", resolution=300)


def _sample_row(
    *,
    record_id: str,
    source: str,
    path: str,
    title: str,
    kind: str,
    version: str,
    allowed_users: str = "",
    allowed_roles: str = "",
    supersedes: str = "",
    date_value: str = "",
    due_date: str = "",
    reply_required: bool = False,
) -> dict[str, str]:
    return {
        "id": record_id,
        "source": source,
        "path": path,
        "title": title,
        "kind": kind,
        "department": "records",
        "status": "approved",
        "version": version,
        "supersedes": supersedes,
        "date": date_value,
        "due_date": due_date,
        "reply_id": "",
        "reply_required": "true" if reply_required else "",
        "allowed_users": allowed_users,
        "allowed_roles": allowed_roles,
    }


def _accounts_from_database() -> tuple[list[SampleAccount], set[str]]:
    engine = _source_engine()
    try:
        with Session(engine) as session:
            users = session.scalars(
                select(User)
                .where(User.is_active.is_(True))
                .options(selectinload(User.roles))
                .order_by(User.id)
            ).all()
            roles = set(session.scalars(select(Role.name)).all())
            accounts = [
                SampleAccount(
                    username=user.username,
                    roles=frozenset(role.name for role in user.roles),
                )
                for user in users
            ]
    finally:
        engine.dispose()
    return accounts, roles


def generate_sample_files(
    root: Path,
    *,
    accounts: list[SampleAccount],
    roles: set[str],
) -> None:
    if not accounts:
        raise RuntimeError("No active accounts exist in the configured database.")
    if "staff" not in roles or "reviewer" not in roles:
        raise RuntimeError(
            "The configured database must contain staff and reviewer roles."
        )
    finance_account = next(
        (account for account in accounts if "staff" in account.roles),
        None,
    )
    if finance_account is None:
        raise RuntimeError(
            "No active staff account is available for the restricted sample."
        )

    if root.is_symlink():
        raise RuntimeError("The incoming path must not be a symbolic link.")
    if root.exists() and (not root.is_dir() or any(root.iterdir())):
        raise FileExistsError(
            "incoming already contains files; refusing to overwrite it."
        )

    root.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(
        prefix=".cavt-sample-",
        dir=root.parent,
    ) as temporary:
        staging = Path(temporary)
        (staging / "diwan").mkdir()
        (staging / "shared").mkdir()

        version_one_id = uuid4().hex
        version_two_id = uuid4().hex
        meeting_id = uuid4().hex
        finance_id = uuid4().hex
        correspondence_id = uuid4().hex
        scan_id = uuid4().hex
        blank_acl_id = uuid4().hex
        today = date.today()
        public_users = ";".join(account.username for account in accounts)
        finance_phrase = f"FINANCE-ONLY-{secrets.token_urlsafe(18)}"

        (staging / "shared" / "procedure-v1.txt").write_text(
            "Synthetic records procedure, version one. "
            "This file contains sample text only.",
            encoding="utf-8",
        )
        (staging / "shared" / "procedure-v2.txt").write_text(
            "Synthetic records procedure, version two. "
            "This file contains sample text only.",
            encoding="utf-8",
        )
        (staging / "diwan" / "meeting-minutes.txt").write_text(
            "محضر اجتماع اصطناعي. لا يحتوي هذا الملف على بيانات حقيقية.",
            encoding="utf-8",
        )
        (staging / "diwan" / "restricted-finance.txt").write_text(
            "Synthetic finance-only record. Unique verification phrase: "
            + finance_phrase,
            encoding="utf-8",
        )
        (staging / "diwan" / "reviewer-correspondence.txt").write_text(
            "Synthetic reviewer-only correspondence awaiting a response.",
            encoding="utf-8",
        )
        _write_scanned_arabic_pdf(staging / "diwan" / "scanned-arabic.pdf")
        (staging / "shared" / "blank-permissions.txt").write_text(
            "Synthetic record with intentionally blank permissions.",
            encoding="utf-8",
        )

        rows = [
            _sample_row(
                record_id=version_one_id,
                source="shared",
                path="shared/procedure-v1.txt",
                title="Synthetic public procedure",
                kind="procedure",
                version="1",
                allowed_users=public_users,
                date_value=today.isoformat(),
            ),
            _sample_row(
                record_id=version_two_id,
                source="shared",
                path="shared/procedure-v2.txt",
                title="Synthetic public procedure",
                kind="procedure",
                version="2",
                supersedes=version_one_id,
                allowed_users=public_users,
                date_value=(today + timedelta(days=1)).isoformat(),
            ),
            _sample_row(
                record_id=meeting_id,
                source="diwan",
                path="diwan/meeting-minutes.txt",
                title="محضر اجتماع اصطناعي",
                kind="minutes",
                version="1",
                allowed_users=public_users,
                date_value=today.isoformat(),
            ),
            _sample_row(
                record_id=finance_id,
                source="diwan",
                path="diwan/restricted-finance.txt",
                title="Synthetic restricted finance record",
                kind="correspondence",
                version="1",
                allowed_users=finance_account.username,
                date_value=today.isoformat(),
            ),
            _sample_row(
                record_id=correspondence_id,
                source="diwan",
                path="diwan/reviewer-correspondence.txt",
                title="Synthetic reviewer correspondence",
                kind="correspondence",
                version="1",
                allowed_roles="reviewer",
                date_value=today.isoformat(),
                due_date=(today + timedelta(days=30)).isoformat(),
                reply_required=True,
            ),
            _sample_row(
                record_id=scan_id,
                source="diwan",
                path="diwan/scanned-arabic.pdf",
                title="Synthetic scanned Arabic record",
                kind="minutes",
                version="1",
                allowed_users=public_users,
                date_value=today.isoformat(),
            ),
            _sample_row(
                record_id=blank_acl_id,
                source="shared",
                path="shared/blank-permissions.txt",
                title="Synthetic record with blank permissions",
                kind="procedure",
                version="1",
                date_value=today.isoformat(),
            ),
        ]
        with (staging / "manifest.csv").open(
            "w",
            newline="",
            encoding="utf-8",
        ) as stream:
            writer = csv.DictWriter(stream, fieldnames=MANIFEST_FIELDS)
            writer.writeheader()
            writer.writerows(rows)

        if root.exists():
            root.rmdir()
        staging.rename(root)


def main() -> int:
    try:
        accounts, roles = _accounts_from_database()
        generate_sample_files(
            INCOMING_DIR,
            accounts=accounts,
            roles=roles,
        )
    except (OSError, RuntimeError, SQLAlchemyError, ValueError) as exc:
        detail = (
            str(exc)
            if isinstance(exc, (OSError, RuntimeError, ValueError))
            else type(exc).__name__
        )
        print(f"Sample-file generation failed: {detail}")
        return 1
    print("Generated seven synthetic sample files and manifest.csv in incoming/.")
    print("No database records were imported.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

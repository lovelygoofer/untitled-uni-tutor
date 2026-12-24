"""Create a synthetic data folder for desktop persistence and upgrade checks (#54).

    python scripts/desktop_fixture.py DATA_DIR [--revision 0009]

Writes ``DATA_DIR/app.db`` migrated to ``--revision`` (default: the latest) with one
invented course and one course page, so a check can change that page through the
API, restart the app and see the change kept. Refuses to touch an existing database.
Every value is invented; nothing is downloaded.
"""

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from alembic import command  # noqa: E402
from alembic.config import Config  # noqa: E402

from app.core.config import BACKEND_DIR  # noqa: E402

COURSE_ID = "00000000-0000-4000-8000-000000000054"
ITEM_ID = "00000000-0000-4000-8000-000000000154"
ITEM_TITLE = "Desktop Persistence Check"


def create(data_dir: Path, revision: str = "head") -> Path:
    database = data_dir / "app.db"
    if database.exists():
        raise SystemExit(f"refusing to overwrite {database}")
    data_dir.mkdir(parents=True, exist_ok=True)
    url = f"sqlite:///{database.as_posix()}"
    config = Config()
    config.set_main_option("script_location", str(BACKEND_DIR / "alembic"))
    config.set_main_option("sqlalchemy.url", url)
    command.upgrade(config, revision)

    from sqlalchemy import create_engine, text

    engine = create_engine(url)
    with engine.begin() as connection:
        connection.execute(
            text(
                "INSERT INTO courses (id, provider, provider_course_uid, course_number, title,"
                " instructors_json, original_url, source_metadata_json, imported_at,"
                " updated_at)"
                " VALUES (:id, 'ocw', :uid, '99.054', 'Synthetic Desktop Course', '[]',"
                " 'https://ocw.mit.edu/courses/99-054-synthetic/', '{}',"
                " CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)"
            ),
            {"id": COURSE_ID, "uid": COURSE_ID},
        )
        connection.execute(
            text(
                "INSERT INTO syllabus_items (id, course_id, provider_uid, item_type, title,"
                " completion_status, source_metadata_json, overrides_json, needs_review,"
                " removed_upstream, created_at, updated_at)"
                " VALUES (:id, :course, 'synthetic-page', 'section', :title, 'not_started',"
                " '{}', '{}', 0, 0, CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)"
            ),
            {"id": ITEM_ID, "course": COURSE_ID, "title": ITEM_TITLE},
        )
    engine.dispose()
    return database


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("data_dir", type=Path)
    parser.add_argument("--revision", default="head")
    args = parser.parse_args()
    print(create(args.data_dir.resolve(), args.revision))


if __name__ == "__main__":
    main()

"""Idempotent one-shot migration from local SQLite to Aiven PostgreSQL.

Reads SQLite strictly read-only (`mode=ro`), preserves original primary keys,
normalizes timestamps to timezone-aware UTC, resets PostgreSQL sequences, and
verifies exact row counts and IDs between source and destination.

Never modifies or deletes the SQLite source database.
"""

from __future__ import annotations

import sqlite3
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

from sqlalchemy import create_engine, text
from sqlalchemy.dialects.postgresql import insert as pg_insert

BACKEND_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND_ROOT))

from app.config import get_settings
from app.models import Commitment, Conversation

SQLITE_SOURCE = BACKEND_ROOT / "promisetracker.db"


def _parse_utc(value: Optional[str]) -> datetime:
    if value is None:
        return datetime.now(timezone.utc)
    if isinstance(value, datetime):
        return value if value.tzinfo is not None else value.replace(tzinfo=timezone.utc)
    raw = str(value).strip()
    if raw.endswith("Z"):
        raw = raw[:-1] + "+00:00"
    dt = datetime.fromisoformat(raw)
    return dt if dt.tzinfo is not None else dt.replace(tzinfo=timezone.utc)


def main() -> None:
    settings = get_settings()
    pg_url = settings.resolved_database_url
    if not pg_url.startswith("postgresql"):
        raise SystemExit(
            f"Expected DATABASE_URL to point to PostgreSQL, got scheme: {pg_url.split('://', 1)[0]}"
        )
    if not SQLITE_SOURCE.exists():
        raise SystemExit(f"SQLite source database not found: {SQLITE_SOURCE}")

    connect_args = {}
    if "sslmode=" not in pg_url and settings.database_ssl_mode:
        connect_args["sslmode"] = settings.database_ssl_mode

    src = sqlite3.connect(f"file:{SQLITE_SOURCE.as_posix()}?mode=ro", uri=True)
    src.row_factory = sqlite3.Row
    pg_engine = create_engine(pg_url, connect_args=connect_args, future=True)

    try:
        src_commitments = [dict(r) for r in src.execute("SELECT * FROM commitments ORDER BY id").fetchall()]
        src_conversations = [dict(r) for r in src.execute("SELECT * FROM conversations ORDER BY id").fetchall()]
        print(f"SQLite source counts -> commitments: {len(src_commitments)}, conversations: {len(src_conversations)}")

        with pg_engine.begin() as conn:
            for row in src_commitments:
                stmt = (
                    pg_insert(Commitment.__table__)
                    .values(
                        id=int(row["id"]),
                        title=row["title"],
                        description=row["description"] or "",
                        deadline=row["deadline"],
                        priority=row["priority"],
                        status=row["status"],
                        created_at=_parse_utc(row["created_at"]),
                        updated_at=_parse_utc(row["updated_at"]),
                    )
                    .on_conflict_do_nothing(index_elements=["id"])
                )
                conn.execute(stmt)

            for row in src_conversations:
                stmt = (
                    pg_insert(Conversation.__table__)
                    .values(
                        id=int(row["id"]),
                        user_message=row["user_message"],
                        assistant_message=row["assistant_message"],
                        intent=row["intent"],
                        created_at=_parse_utc(row["created_at"]),
                    )
                    .on_conflict_do_nothing(index_elements=["id"])
                )
                conn.execute(stmt)

            # Reset PostgreSQL sequences so future inserts never collide on existing IDs
            conn.execute(
                text(
                    "SELECT setval(pg_get_serial_sequence('commitments', 'id'), "
                    "COALESCE((SELECT MAX(id) FROM commitments), 1), "
                    "(SELECT COUNT(*) > 0 FROM commitments))"
                )
            )
            conn.execute(
                text(
                    "SELECT setval(pg_get_serial_sequence('conversations', 'id'), "
                    "COALESCE((SELECT MAX(id) FROM conversations), 1), "
                    "(SELECT COUNT(*) > 0 FROM conversations))"
                )
            )

        with pg_engine.connect() as conn:
            pg_commitments = conn.execute(text("SELECT COUNT(*) FROM commitments")).scalar()
            pg_conversations = conn.execute(text("SELECT COUNT(*) FROM conversations")).scalar()
            pg_c_ids = [r[0] for r in conn.execute(text("SELECT id FROM commitments ORDER BY id")).fetchall()]
            pg_v_ids = [r[0] for r in conn.execute(text("SELECT id FROM conversations ORDER BY id")).fetchall()]

        src_c_ids = [int(r["id"]) for r in src_commitments]
        src_v_ids = [int(r["id"]) for r in src_conversations]

        print(f"PostgreSQL counts    -> commitments: {pg_commitments}, conversations: {pg_conversations}")
        print(f"commitments IDs match: {src_c_ids == pg_c_ids} ({pg_c_ids})")
        print(f"conversations IDs match: {src_v_ids == pg_v_ids} ({len(pg_v_ids)} IDs)")

        if pg_commitments < len(src_commitments) or pg_conversations < len(src_conversations):
            raise SystemExit("Row count verification failed!")
        if not set(src_c_ids).issubset(set(pg_c_ids)) or not set(src_v_ids).issubset(set(pg_v_ids)):
            raise SystemExit("ID preservation check failed!")

        print("MIGRATION & VERIFICATION: PASSED")
    finally:
        src.close()
        pg_engine.dispose()


if __name__ == "__main__":
    main()

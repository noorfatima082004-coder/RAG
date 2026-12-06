import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from sqlalchemy.dialects.postgresql import insert
from app.database.db import Business, Document, session_factory

BACKEND = Path(__file__).resolve().parents[1]
SOURCE = Path(__import__("os").getenv("MULTIBIZ_DB_PATH", BACKEND / "multibiz.sqlite3"))

def parse_datetime(value):
    if not value:
        return datetime.now(timezone.utc)
    try:
        parsed = datetime.fromisoformat(value)
        return parsed.replace(tzinfo=timezone.utc) if parsed.tzinfo is None else parsed
    except (TypeError, ValueError):
        return datetime.now(timezone.utc)

def migrate():
    if not SOURCE.exists():
        print("No legacy SQLite database found; nothing to migrate.")
        return
    sqlite = sqlite3.connect(f"file:{SOURCE.as_posix()}?mode=ro", uri=True)
    sqlite.row_factory = sqlite3.Row
    businesses = sqlite.execute("SELECT id, category_id, profile_json, created_at FROM businesses").fetchall()
    documents = sqlite.execute("SELECT business_id, filename, path, status, page_count, sheet_count, chunk_count, image_count, error, updated_at FROM documents").fetchall()
    processed_businesses = processed_documents = 0
    with session_factory()() as session, session.begin():
        for row in businesses:
            stmt = insert(Business).values(id=row["id"], category_id=row["category_id"], profile_json=json.loads(row["profile_json"] or "{}"), created_at=parse_datetime(row["created_at"]))
            result = session.execute(stmt.on_conflict_do_nothing(index_elements=["id"]))
            processed_businesses += 1
        for row in documents:
            # Legacy vectors remain only in local Qdrant. Never mark them cloud-ready.
            status = "legacy_local" if row["status"] == "ready" else f"legacy_{row['status']}"
            document_id = row["business_id"]
            stmt = insert(Document).values(
                id=document_id, business_id=row["business_id"], filename=row["filename"], path=row["path"], status=status,
                page_count=row["page_count"] or 0, sheet_count=row["sheet_count"] or 0,
                chunk_count=row["chunk_count"] or 0, image_count=row["image_count"] or 0,
                warnings=[], error=row["error"], updated_at=parse_datetime(row["updated_at"]),
            )
            result = session.execute(stmt.on_conflict_do_nothing(index_elements=["id"]))
            processed_documents += 1
    sqlite.close()
    print(f"Processed {processed_businesses} SQLite business record(s) and {processed_documents} document record(s) idempotently. Legacy ready documents are marked legacy_local; no vectors were copied.")

if __name__ == "__main__":
    migrate()
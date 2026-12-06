import os
from collections.abc import Generator
from contextlib import contextmanager
from datetime import datetime, timezone
from typing import Any
from pgvector.sqlalchemy import Vector
from sqlalchemy import DateTime, ForeignKey, Integer, JSON, String, Text, create_engine, delete, func, inspect, select, text, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column, sessionmaker
from ..config import BACKEND_ROOT

VECTOR_SIZE = 384
CHUNK_WRITE_BATCH_SIZE = 128

class Base(DeclarativeBase):
    pass

class Business(Base):
    __tablename__ = "businesses"
    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    category_id: Mapped[str] = mapped_column(String(40), nullable=False, index=True)
    profile_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))

class Document(Base):
    __tablename__ = "documents"
    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    business_id: Mapped[str] = mapped_column(ForeignKey("businesses.id", ondelete="CASCADE"), nullable=False, index=True)
    filename: Mapped[str] = mapped_column(String(512), nullable=False)
    path: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    page_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    sheet_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    chunk_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    image_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    warnings: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc), onupdate=lambda: datetime.now(timezone.utc))

class DocumentChunk(Base):
    __tablename__ = "document_chunks"
    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    # Keep orphaned legacy vectors during migration; retrieval joins only valid ready documents.
    business_id: Mapped[str] = mapped_column(String(36), nullable=False)
    document_id: Mapped[str] = mapped_column(String(36), nullable=False)
    category_id: Mapped[str] = mapped_column(String(40), nullable=False)
    payload: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False)
    embedding: Mapped[list[float]] = mapped_column(Vector(VECTOR_SIZE), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))

_engine = None
_Session = None

def engine():
    global _engine, _Session
    if _engine is None:
        url = os.getenv("DATABASE_URL")
        if not url:
            raise RuntimeError("DATABASE_URL must be configured in backend/.env")
        _engine = create_engine(url, pool_pre_ping=True, pool_size=3, max_overflow=2)
        _Session = sessionmaker(_engine, expire_on_commit=False)
    return _engine

def session_factory():
    engine()
    return _Session

@contextmanager
def tx(org_id: str) -> Generator[Session, None, None]:
    if not org_id.strip():
        raise ValueError("org_id must not be empty")
    with session_factory()() as session, session.begin():
        session.execute(text("SELECT set_config('app.org_id', :org_id, true)"), {"org_id": org_id})
        yield session

def init_db() -> None:
    db_engine = engine()
    with db_engine.connect() as connection:
        connection.execute(text("SELECT 1"))
        present = set(inspect(connection).get_table_names())
        required = {"businesses", "documents", "document_chunks", "alembic_version"}
        missing = required - present
        if missing:
            raise RuntimeError(f"PostgreSQL schema is missing {sorted(missing)}; run alembic upgrade head before starting the API")

def save_business(business_id: str, category_id: str, profile: dict[str, Any]) -> None:
    with tx(business_id) as session:
        business = session.get(Business, business_id)
        if business:
            business.category_id = category_id
            business.profile_json = profile
        else:
            session.add(Business(id=business_id, category_id=category_id, profile_json=profile))

def get_business(business_id: str) -> dict[str, Any] | None:
    with tx(business_id) as session:
        item = session.get(Business, business_id)
        return {"id": item.id, "category_id": item.category_id, "profile": item.profile_json, "created_at": item.created_at.isoformat()} if item else None

def create_document(document_id: str, business_id: str, filename: str, path: str, status: str = "processing") -> None:
    with tx(business_id) as session:
        session.add(Document(id=document_id, business_id=business_id, filename=filename, path=path, status=status))

def update_document(document_id: str, business_id: str, status: str, **values: Any) -> None:
    allowed = {"page_count", "sheet_count", "chunk_count", "image_count", "warnings", "error"}
    changes = {key: value for key, value in values.items() if key in allowed}
    changes.update(status=status, updated_at=datetime.now(timezone.utc))
    with tx(business_id) as session:
        result = session.execute(update(Document).where(Document.id == document_id, Document.business_id == business_id).values(**changes))
        if result.rowcount != 1:
            raise LookupError(f"Document record {document_id} was not found")

def get_document(business_id: str) -> dict[str, Any] | None:
    with tx(business_id) as session:
        item = session.scalar(select(Document).where(Document.business_id == business_id).order_by(Document.created_at.desc()).limit(1))
        if not item:
            return None
        return {"document_id": item.id, "business_id": item.business_id, "filename": item.filename, "status": item.status, "page_count": item.page_count, "sheet_count": item.sheet_count, "chunk_count": item.chunk_count, "image_count": item.image_count, "warnings": item.warnings or [], "error": item.error, "updated_at": item.updated_at.isoformat()}

def get_ready_document_ids(business_id: str) -> list[str]:
    with tx(business_id) as session:
        return list(session.scalars(select(Document.id).where(Document.business_id == business_id, Document.status == "ready")))

def archive_other_documents(business_id: str, current_document_id: str) -> None:
    with tx(business_id) as session:
        session.execute(update(Document).where(Document.business_id == business_id, Document.id != current_document_id, Document.status == "ready").values(status="archived", updated_at=datetime.now(timezone.utc)))

def store_document_chunks(business_id: str, chunks: list[dict[str, Any]]) -> int:
    for start in range(0, len(chunks), CHUNK_WRITE_BATCH_SIZE):
        batch = chunks[start:start + CHUNK_WRITE_BATCH_SIZE]
        statement = pg_insert(DocumentChunk).values(batch)
        statement = statement.on_conflict_do_update(
            index_elements=[DocumentChunk.id],
            set_={
                "business_id": statement.excluded.business_id,
                "document_id": statement.excluded.document_id,
                "category_id": statement.excluded.category_id,
                "payload": statement.excluded.payload,
                "embedding": statement.excluded.embedding,
            },
        )
        ids = [row["id"] for row in batch]
        with tx(business_id) as session:
            session.execute(statement)
            stored = session.scalar(
                select(func.count()).select_from(DocumentChunk).where(
                    DocumentChunk.id.in_(ids),
                    DocumentChunk.business_id == business_id,
                )
            )
            if stored != len(ids):
                raise RuntimeError(f"PostgreSQL stored {stored} vectors but {len(ids)} were expected for this batch.")
    return len(chunks)

def delete_document_chunks(business_id: str, document_id: str) -> None:
    with tx(business_id) as session:
        session.execute(
            delete(DocumentChunk).where(
                DocumentChunk.business_id == business_id,
                DocumentChunk.document_id == document_id,
            )
        )

def count_document_chunks(business_id: str, document_id: str) -> int:
    with tx(business_id) as session:
        return session.scalar(
            select(func.count()).select_from(DocumentChunk).where(
                DocumentChunk.business_id == business_id,
                DocumentChunk.document_id == document_id,
            )
        ) or 0

def search_document_chunks(business_id: str, query_vector: list[float], limit: int) -> list[dict[str, Any]]:
    distance = DocumentChunk.embedding.cosine_distance(query_vector).label("distance")
    statement = (
        select(DocumentChunk.payload, distance)
        .join(Document, Document.id == DocumentChunk.document_id)
        .where(
            DocumentChunk.business_id == business_id,
            Document.business_id == business_id,
            Document.status == "ready",
        )
        .order_by(distance)
        .limit(limit)
    )
    with tx(business_id) as session:
        rows = session.execute(statement).all()
    return [{**payload, "score": 1.0 - float(score_distance)} for payload, score_distance in rows]
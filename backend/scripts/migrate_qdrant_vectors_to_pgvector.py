"""Copy the configured Qdrant collection to Supabase pgvector without deleting the source."""
import os
from collections import defaultdict
from typing import Any
from qdrant_client import QdrantClient
from app.database.db import VECTOR_SIZE, store_document_chunks

VECTOR_COLLECTION = os.getenv("VECTOR_COLLECTION", "multibiz_chunks_v2")
SCROLL_PAGE_SIZE = 128


def migrate() -> None:
    url, key = os.getenv("QDRANT_URL"), os.getenv("QDRANT_API_KEY")
    if not url or not key:
        raise RuntimeError("QDRANT_URL and QDRANT_API_KEY must be configured for this one-time migration.")
    client = QdrantClient(url=url, api_key=key, check_compatibility=False, timeout=30)
    if not client.collection_exists(VECTOR_COLLECTION):
        raise RuntimeError(f"Qdrant collection {VECTOR_COLLECTION} does not exist.")
    info = client.get_collection(VECTOR_COLLECTION)
    if isinstance(info.config.params.vectors, dict):
        raise RuntimeError("Named Qdrant vectors are not supported by this migration.")
    if info.config.params.vectors.size != VECTOR_SIZE:
        raise RuntimeError(f"Qdrant vectors must have {VECTOR_SIZE} dimensions.")
    expected = client.count(collection_name=VECTOR_COLLECTION, exact=True).count
    copied = 0
    offset = None

    while True:
        points, next_offset = client.scroll(
            collection_name=VECTOR_COLLECTION,
            limit=SCROLL_PAGE_SIZE,
            offset=offset,
            with_payload=True,
            with_vectors=True,
        )
        grouped: dict[str, list[dict[str, Any]]] = defaultdict(list)
        for point in points:
            payload = point.payload
            vector = point.vector
            if not isinstance(payload, dict):
                raise RuntimeError(f"Qdrant point {point.id} has no payload.")
            if not isinstance(vector, list) or len(vector) != VECTOR_SIZE:
                raise RuntimeError(f"Qdrant point {point.id} does not contain a {VECTOR_SIZE}-dimension vector.")
            business_id = payload.get("business_id")
            document_id = payload.get("document_id")
            category_id = payload.get("category_id")
            if not all(isinstance(value, str) and value for value in (business_id, document_id, category_id)):
                raise RuntimeError(f"Qdrant point {point.id} is missing business/document/category metadata.")
            grouped[business_id].append({
                "id": str(point.id),
                "business_id": business_id,
                "document_id": document_id,
                "category_id": category_id,
                "payload": payload,
                "embedding": vector,
            })

        for business_id, chunks in grouped.items():
            copied += store_document_chunks(business_id, chunks)

        if next_offset is None:
            break
        offset = next_offset

    if copied != expected:
        raise RuntimeError(f"Copied {copied} vectors but Qdrant reported {expected}.")
    print(f"Copied and verified {copied} vectors into Supabase pgvector. Qdrant source was left unchanged.")


if __name__ == "__main__":
    migrate()

import logging
import os
import uuid
from typing import Any
import httpx
import numpy as np
from sentence_transformers import SentenceTransformer
from ..database.db import VECTOR_SIZE, count_document_chunks, delete_document_chunks, get_ready_document_ids, search_document_chunks, store_document_chunks

MODEL_NAME = os.getenv("EMBEDDING_MODEL", "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2")
GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite")
GEMINI_API_URL = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
EMBED_BATCH_SIZE = 16
NARRATIVE_TOKENS = 110
NARRATIVE_OVERLAP = 15
_embedder: SentenceTransformer | None = None


def embedder() -> SentenceTransformer:
    global _embedder
    if _embedder is None:
        _embedder = SentenceTransformer(MODEL_NAME, device="cpu")
        dimension = _embedder.get_sentence_embedding_dimension()
        if dimension != VECTOR_SIZE:
            raise RuntimeError(f"Configured embedding model returns {dimension} dimensions; expected {VECTOR_SIZE}.")
    return _embedder


def log_embedding_diagnostics(vectors: Any, batch_size: int) -> None:
    values = np.asarray(vectors)
    norms = np.linalg.norm(values, axis=-1)
    logging.getLogger(__name__).info(
        "Embedding diagnostics: model=%s dimension=%s shape=%s finite=%s mean_norm=%s batch_size=%s",
        MODEL_NAME, values.shape[-1] if values.ndim else 0, tuple(values.shape),
        bool(np.isfinite(values).all()), float(norms.mean()) if norms.size else 0.0, batch_size,
    )


def _token_offsets(text: str) -> tuple[Any, list[tuple[int, int]]]:
    tokenizer = embedder().tokenizer
    if getattr(tokenizer, "is_fast", False):
        encoded = tokenizer.backend_tokenizer.encode(text, add_special_tokens=False)
        offsets = [tuple(item) for item in encoded.offsets if item[1] > item[0]]
    else:
        encoded = tokenizer(text, add_special_tokens=False, return_offsets_mapping=True, truncation=False)
        offsets = [tuple(item) for item in encoded["offset_mapping"] if item[1] > item[0]]
    return tokenizer, offsets

def _token_count(tokenizer: Any, text: str) -> int:
    if getattr(tokenizer, "is_fast", False):
        return len(tokenizer.backend_tokenizer.encode(text, add_special_tokens=False).ids)
    return len(tokenizer.encode(text, add_special_tokens=False))


def _split_text(text: str, metadata: dict[str, Any], *, max_tokens: int, overlap: int, prefix: str = "") -> list[dict[str, Any]]:
    if not text.strip():
        return []
    tokenizer, offsets = _token_offsets(text)
    prefix_count = _token_count(tokenizer, prefix) if prefix else 0
    budget = max_tokens - prefix_count
    if budget < 1:
        raise ValueError("Record name and identifier exceed the configured chunk token limit.")
    if len(offsets) <= budget:
        return [{**metadata, "text": (prefix + text).strip()}]
    output = []
    start = 0
    while start < len(offsets):
        end = min(start + budget, len(offsets))
        char_start = offsets[start][0]
        char_end = offsets[end - 1][1]
        piece = text[char_start:char_end].strip()
        if piece:
            output.append({**metadata, "text": (prefix + piece).strip(), "record_part": len(output) + 1 if metadata.get("record_type") not in (None, "narrative") else None})
        if end >= len(offsets):
            break
        start = max(start + 1, end - overlap)
    return output


def split_chunks(chunks: list[dict[str, Any]], max_tokens: int = NARRATIVE_TOKENS, overlap_tokens: int = NARRATIVE_OVERLAP) -> list[dict[str, Any]]:
    max_tokens = min(max_tokens, max(16, embedder().max_seq_length - 18))
    overlap_tokens = min(overlap_tokens, max_tokens // 4)
    output: list[dict[str, Any]] = []
    record_types = {"product", "service", "doctor", "policy", "table_record"}
    for chunk in chunks:
        text = str(chunk.get("text", ""))
        record_type = chunk.get("record_type")
        if record_type in record_types:
            record_id = str(chunk.get("record_id") or "record")
            record_name = str(chunk.get("record_name") or record_id)
            prefix = f"{record_type.title()} {record_name} (ID: {record_id})\n" if _token_count(embedder().tokenizer, text) > max_tokens else ""
            output.extend(_split_text(text, chunk, max_tokens=max_tokens, overlap=0, prefix=prefix))
        else:
            heading = chunk.get("section_heading")
            split_text = text
            prefix = ""
            if heading and _token_count(embedder().tokenizer, text) > max_tokens:
                prefix = f"{heading}\n"
                if text.startswith(str(heading)):
                    split_text = text[len(str(heading)):].lstrip("\r\n: ")
            output.extend(_split_text(split_text, chunk, max_tokens=max_tokens, overlap=overlap_tokens, prefix=prefix))
    return [item for item in output if item.get("text", "").strip()]


def index_business(business_id: str, document_id: str, category_id: str, chunks: list[dict[str, Any]]) -> int:
    prepared = split_chunks(chunks)
    if not prepared:
        raise ValueError("No searchable text was extracted. The file may be image-only or empty.")
    vectors = embedder().encode([item["text"] for item in prepared], batch_size=EMBED_BATCH_SIZE, normalize_embeddings=True, show_progress_bar=False)
    log_embedding_diagnostics(vectors, batch_size=EMBED_BATCH_SIZE)
    records = []
    for index, (item, vector) in enumerate(zip(prepared, vectors.tolist(), strict=True)):
        payload = {**item, "business_id": business_id, "category_id": category_id, "document_id": document_id, "original_text": item["text"]}
        records.append({
            "id": str(uuid.uuid5(uuid.NAMESPACE_URL, f"multibiz:{document_id}:{index}")),
            "business_id": business_id,
            "document_id": document_id,
            "category_id": category_id,
            "payload": payload,
            "embedding": vector,
        })
    store_document_chunks(business_id, records)
    count = count_document_chunks(business_id, document_id)
    if count != len(records):
        raise RuntimeError(f"PostgreSQL stored {count} vectors but {len(records)} were expected.")
    return count


def discard_document_chunks(document_id: str, business_id: str) -> None:
    delete_document_chunks(business_id, document_id)


def retrieve(business_id: str, query: str, limit: int = 5) -> list[dict[str, Any]]:
    if not get_ready_document_ids(business_id):
        return []
    vector = embedder().encode(query, normalize_embeddings=True)
    log_embedding_diagnostics(vector, batch_size=1)
    matches = search_document_chunks(business_id, vector.tolist(), limit)
    return [match for match in matches if match["score"] >= 0.22]


async def answer(query: str, evidence: list[dict[str, Any]], clinic: bool) -> str:
    if not evidence:
        return "I couldn't find this information in your uploaded business knowledge."
    api_key = os.getenv("GEMINI_API_KEY")
    if not api_key:
        raise RuntimeError("GEMINI_API_KEY must be configured in backend/.env")
    context = "\n\n".join(f"[{item.get('source')} - {item.get('location')} - record {item.get('record_id')}]\n{item['text']}" for item in evidence)
    system = "Answer only from the supplied business knowledge. If it does not contain the answer, say exactly: I couldn't find this information in your uploaded business knowledge. Never guess or infer prices, availability, fees, timings, ingredients, or policies. Cite the source page when available."
    if clinic:
        system += " This is a clinic assistant. Only answer administrative and clinic-information questions. Do not diagnose, provide medical advice, or prescribe treatment. For medical questions, say you can only help with clinic information and appointments."
    prompt = f"Business knowledge:\n{context}\n\nQuestion: {query}"
    async with httpx.AsyncClient(timeout=90) as session:
        response = await session.post(
            GEMINI_API_URL.format(model=GEMINI_MODEL),
            headers={"x-goog-api-key": api_key},
            json={
                "systemInstruction": {"parts": [{"text": system}]},
                "contents": [{"role": "user", "parts": [{"text": prompt}]}],
                "generationConfig": {"temperature": 0},
            },
        )
        response.raise_for_status()
        candidates = response.json().get("candidates", [])
        if not candidates:
            raise RuntimeError("Gemini returned no answer candidate.")
        parts = candidates[0].get("content", {}).get("parts", [])
        text = "\n".join(part["text"] for part in parts if isinstance(part.get("text"), str)).strip()
        if not text:
            raise RuntimeError("Gemini returned an empty answer.")
        return text
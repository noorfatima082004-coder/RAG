import logging
import os
import uuid
from pathlib import Path
from uuid import UUID
from fastapi import APIRouter, File, Form, HTTPException, UploadFile
from ..category_config import CATEGORIES, get_form
from ..database.db import archive_other_documents, create_document, get_business, get_document, get_ready_document_ids, save_business, update_document
from ..models.schemas import BusinessProfile, QueryRequest
from ..services.extractor import extract, profile_chunks
from ..rag.engine import answer, discard_document_chunks, index_business, retrieve
from ..config import BACKEND_ROOT

router = APIRouter()
UPLOAD_ROOT = Path(os.getenv("MULTIBIZ_UPLOADS", BACKEND_ROOT / "uploads"))
IMAGE_ROOT = Path(os.getenv("MULTIBIZ_IMAGES", BACKEND_ROOT / "extracted_images"))
ALLOWED = {".pdf", ".xlsx", ".xls", ".csv"}
MAX_BYTES = int(os.getenv("MAX_UPLOAD_BYTES", 25 * 1024 * 1024))
logger = logging.getLogger(__name__)

@router.get("/categories")
def categories():
    return CATEGORIES

@router.get("/categories/{category_id}/form")
def category_form(category_id: str):
    form = get_form(category_id)
    if not form:
        raise HTTPException(404, "Category not found")
    return form

@router.post("/business/profile")
def business_profile(payload: BusinessProfile):
    form = get_form(payload.category_id)
    if not form:
        raise HTTPException(422, "Unsupported category")
    missing = [field["label"] for field in form["fields"] if field["required"] and not str(payload.profile.get(field["name"], "")).strip()]
    if missing:
        raise HTTPException(422, f"Complete the required fields: {', '.join(missing)}")
    business_id = str(payload.business_id or uuid.uuid4())
    save_business(business_id, payload.category_id, payload.profile)
    return {"business_id": business_id, "category_id": payload.category_id, "business_name": payload.profile.get("business_name", "Your business"), "profile": payload.profile}

@router.get("/business/{business_id}")
def business_details(business_id: UUID):
    business = get_business(str(business_id))
    if not business:
        raise HTTPException(404, "Business profile not found")
    return {"business_id": business["id"], "category_id": business["category_id"], "profile": business["profile"], "business_name": business["profile"].get("business_name", "Your business")}

@router.post("/documents/upload")
async def upload_document(business_id: UUID = Form(...), file: UploadFile = File(...)):
    business_id = str(business_id)
    business = get_business(business_id)
    if not business:
        raise HTTPException(404, "Business profile not found. Complete onboarding first.")
    suffix = Path(file.filename or "").suffix.lower()
    if suffix not in ALLOWED:
        raise HTTPException(415, "Supported formats: PDF, XLSX, XLS, CSV")
    content = await file.read(MAX_BYTES + 1)
    if len(content) > MAX_BYTES:
        raise HTTPException(413, f"File is larger than {MAX_BYTES // (1024 * 1024)} MB")
    if not content:
        raise HTTPException(422, "The uploaded file is empty")
    if suffix == ".pdf" and not content.startswith(b"%PDF-"):
        raise HTTPException(422, "The uploaded file does not have a valid PDF header")
    safe_name = Path(file.filename or f"knowledge{suffix}").name
    document_id = str(uuid.uuid4())
    target_dir = UPLOAD_ROOT / business_id / document_id
    target = target_dir / safe_name
    create_document(document_id, business_id, safe_name, str(target), "processing")
    try:
        target_dir.mkdir(parents=True, exist_ok=True)
        target.write_bytes(content)
        chunks, stats = extract(target, business_id, IMAGE_ROOT, category_id=business["category_id"])
        if not chunks:
            image_detail = f" Found {stats['image_count']} embedded image(s), but image contents are not interpreted." if stats["image_count"] else ""
            raise ValueError("No searchable text could be extracted from this document." + image_detail)
        all_chunks = profile_chunks(business["profile"], business["category_id"]) + chunks
        count = index_business(business_id, document_id, business["category_id"], all_chunks)
        update_document(document_id, business_id, "ready", chunk_count=count, **stats)
    except Exception as exc:
        try:
            discard_document_chunks(document_id, business_id)
        except Exception:
            logger.exception("Could not clean up partial vectors for document %s", document_id)
        update_document(document_id, business_id, "error", error=str(exc)[:2000])
        raise HTTPException(422, f"Document processing failed: {exc}") from exc
    try:
        archive_other_documents(business_id, document_id)
    except Exception:
        logger.exception("New document is ready, but older document statuses could not be archived")
    return {"business_id": business_id, "document_id": document_id, "status": "ready", "filename": safe_name, "chunk_count": count, **stats, "images_note": "Embedded images were extracted and counted. Image contents are not interpreted by this text-only MVP."}

@router.get("/documents/status")
def document_status(business_id: UUID):
    business_id = str(business_id)
    if not get_business(business_id):
        raise HTTPException(404, "Business profile not found")
    document = get_document(business_id)
    if not document:
        return {"business_id": business_id, "status": "not_uploaded", "ready_for_query": False}
    document["ready_for_query"] = bool(get_ready_document_ids(business_id))
    return document

@router.post("/rag/query")
async def rag_query(payload: QueryRequest):
    business_id = str(payload.business_id)
    business = get_business(business_id)
    if not business:
        raise HTTPException(404, "Business profile not found")
    if not get_ready_document_ids(business_id):
        raise HTTPException(409, "Upload and process a document before testing the assistant")
    evidence = retrieve(business_id, payload.question)
    try:
        response = await answer(payload.question, evidence, business["category_id"] == "clinic")
    except Exception as exc:
        logger.exception("Gemini answer generation failed")
        raise HTTPException(503, "Gemini answer generation failed. Check GEMINI_API_KEY and GEMINI_MODEL configuration.") from exc
    return {"answer": response, "sources": [{"document": item.get("source"), "location": item.get("location"), "page": item.get("page"), "record_id": item.get("record_id"), "record_type": item.get("record_type"), "excerpt": item.get("text")} for item in evidence]}
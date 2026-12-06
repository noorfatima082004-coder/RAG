# MultiBiz RAG

A local-first React + FastAPI RAG MVP with Supabase PostgreSQL for business/document state, Qdrant Cloud for vectors, Sentence Transformers for embeddings, and Gemini for answer generation. Four categories are supported: boutique, cosmetics, freelancer/agency, and clinic.

## Data protection and migration status

Before cloud changes, a backup was created at `backups/pre-cloud-2026-12-04/` containing the pre-change SQLite database, local Qdrant data, uploads, extracted-images directory, and source files. The original local Qdrant collection and uploaded proposal PDF remain unchanged. The proposal metadata was migrated as `legacy_local`; its vectors were not copied or reindexed, and it cannot be retrieved from Qdrant Cloud.

New PDFs are stored under a unique business/document folder. A new PostgreSQL document row starts as `processing`; after extraction, embedding, Qdrant upload, and point-count verification, it becomes `ready`. A failed replacement is marked `error`, and the previous ready document remains queryable. Successful replacement documents are versioned; older ready metadata becomes `archived`, while the old points remain in the Cloud collection for audit/rollback.

The Cloud collection is `multibiz_chunks_v2`, shared across businesses. Every retrieval includes both `business_id` and ready `document_id` filters. This prevents accidental cross-business retrieval in this MVP, but a business ID is not authentication or authorization. Keep the API private until access control is implemented.

## Configuration

The local, ignored `backend/.env` holds credentials. Never commit it. `backend/.env.example` contains placeholders only. Required settings:

- `DATABASE_URL`: Supabase PostgreSQL URL using the `postgresql+psycopg` driver and `sslmode=require`.
- `QDRANT_URL` and `QDRANT_API_KEY`: Qdrant Cloud endpoint and key.
- `VECTOR_COLLECTION`: `multibiz_chunks_v2`.
- `EMBEDDING_MODEL`: `sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2` (384 dimensions).
- `GEMINI_API_KEY`: Google AI Studio API key, kept in the backend environment and never exposed to the frontend.
- `GEMINI_MODEL`: Gemini model used for answer generation; defaults to `gemini-3.5-flash-lite`.

URL-encode reserved characters in the PostgreSQL password. The configured model runs on CPU, normalizes embeddings, and embeds batches of 16. The model’s actual maximum sequence length is 128 tokens, so narrative and structured chunks are capped at 110 tokens with 15-token narrative overlap to avoid silent truncation. Oversized product, service, and doctor records are split into labeled parts that repeat their record ID and name.

Every tenant-scoped runtime transaction uses `db.tx(business_id)`, which sets the transaction-local `app.org_id` with PostgreSQL `set_config`. In this app, `business_id` is the org ID. This context does not enforce row-level security by itself; the app continues to filter records by `business_id`.

To check the context in Supabase SQL Editor, run the statements together in one execution, replacing the placeholder with a business UUID:

```sql
BEGIN;
SELECT set_config('app.org_id', 'YOUR_BUSINESS_UUID', true);
SELECT current_setting('app.org_id', true) AS org_id;
SELECT id, business_id, status
FROM documents
WHERE business_id = current_setting('app.org_id', true)
LIMIT 10;
ROLLBACK;
```

## Setup and run

From the project root in PowerShell:

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r backend\requirements.txt
if (-not (Test-Path backend\.env)) { Copy-Item backend\.env.example backend\.env }
```

Set the real credentials in `backend\.env`, then run the database migration and legacy metadata import:

```powershell
cd backend
python -m alembic -c alembic.ini upgrade head
python -m scripts.migrate_sqlite_to_postgres
cd ..
```

The SQLite import is idempotent and preserves business IDs. Legacy documents previously marked ready in SQLite are stored as `legacy_local`, because their vectors remain only in the backed-up local collection. The script never modifies SQLite or Qdrant local files.

Run the backend and frontend in separate windows:

```powershell
.\.venv\Scripts\Activate.ps1
uvicorn app.main:app --app-dir backend --reload --host 127.0.0.1 --port 8000
```

```powershell
cd frontend
npm run dev
```

Open <http://127.0.0.1:5173>. The frontend keeps only the active business ID as a local pointer; it reloads the profile and latest document status from the backend.

## Ingestion and chunking

PDF extraction keeps text and tables separate where possible. Table rows become category-aware product, service, doctor, or policy records. Narrative text is tokenized with the configured Sentence Transformer tokenizer. Source filename, page, category, document ID, section heading, record ID/type, original chunk text, and location are stored in each Qdrant payload. Extraction warnings identify tables that could not be read and scanned PDFs that need OCR; OCR is out of scope.

PDF table detection is heuristic and depends on the source layout. Review `warnings` and test with representative PDFs before relying on every row being parsed correctly. This MVP does not include OCR, authentication, background queues, payment, WhatsApp, social integrations, or cloud deployment.

## Repeatable synthetic test

Run from `backend` after configuration:

```powershell
python -m scripts.smoke_test_cloud
```

This generates synthetic PDFs for all four categories, exercises PostgreSQL profile/document state, writes synthetic vectors to a separate `multibiz_chunks_v2_smoke_test` Cloud collection, and checks retrieval, citations, business filtering, and failed-replacement behavior. It does not read the existing proposal PDF. Test records and vectors remain in PostgreSQL/Qdrant Cloud; each run creates a new synthetic test business set.

The smoke test checks retrieval, citations, business filters, and failure recovery. When `GEMINI_API_KEY` is configured, it also checks generated answers and unsupported-question abstention; otherwise those checks are reported as failed.

## API

- `GET /health`
- `GET /categories`
- `GET /categories/{category_id}/form`
- `POST /business/profile`
- `GET /business/{business_id}`
- `POST /documents/upload`
- `GET /documents/status?business_id=...`
- `POST /rag/query`

The RAG response includes the answer and source citations with document name, page/location, and record ID where available.
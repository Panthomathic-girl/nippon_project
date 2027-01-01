# System Design — Nippon AI Document Processing

## High-Level Architecture

```mermaid
flowchart LR
    subgraph Sources["Ingestion Sources"]
        UI["React + Vite Frontend"]
        Mail["IMAP Inbox ([PROCESS])"]
    end

    subgraph Backend["FastAPI Backend"]
        API["/api/v1/documents Router"]
        Poller["Background Email Poller<br/>(Thread Executor + fcntl Lock)"]
        Cleanup["Stuck-Doc Cleanup Task<br/>(Every 30m)"]
        Service["Ingestion Service"]
        Factory["Parser Factory"]
        Parsers["PDF / Excel / Word / XML / Image Parsers"]
        AI["Classifier + Field Schema Extractor"]
        Post["Glossary + OCR Post-Processor"]
    end

    subgraph Storage["Storage & External Services"]
        DB["PostgreSQL (documents)"]
        Disk["Local File Storage (uploads/)"]
        Models["OpenAI GPT-4o / GPT-4o-mini<br/>Groq / EasyOCR"]
    end

    UI -->|HTTP / FormData| API
    Mail -->|IMAP Poll| Poller
    API --> Service
    Poller -->|upload_only| Service
    Cleanup --> DB
    Service --> Factory --> Parsers
    Parsers --> AI --> Post --> DB
    Service --> Disk
    Parsers --> Models
    AI --> Models
```

## Core Components

### 1. Backend API Layer (`backend/main.py`, `backend/data_ingestion/router.py`)
- **Framework**: FastAPI with CORS enabled and `redirect_slashes=False`.
- **Lifespan Management**:
  - Initializes the database via `init_db()`.
  - Acquires an exclusive non-blocking file lock (`uploads/.email_poll_lock`) using `fcntl.flock` so only one worker executes background tasks when running in multi-worker production mode (`--production`, 4 workers).
  - Spawns `poll_emails_loop()` and `cleanup_stuck_documents()` as `asyncio` tasks on the lock-owning worker.
- **API Endpoints** (prefixed with `/api/v1/documents`):
  - `POST /upload` — Validates, saves, and runs the full pipeline for manual uploads (`201 Created`).
  - `POST /{document_id}/process` — Triggers the pipeline for an already-uploaded document (e.g., from email).
  - `GET /` — Lists documents ordered by `created_at DESC` with pagination (`skip`, `limit`).
  - `GET /{document_id}` — Returns full metadata and `raw_content` for a document.
  - `GET /{document_id}/file` — Streams the original uploaded file via `FileResponse`.
  - `GET /{document_id}/preview?page=N` — Renders a PDF page to PNG at `170 DPI` using PyMuPDF (`fitz`), or streams the image directly for non-PDF files.
  - `DELETE /{document_id}` — Removes the database record and deletes the underlying file from disk.

### 2. Ingestion & Processing Pipeline (`backend/data_ingestion/service.py`)

```mermaid
flowchart TD
    A["1. Validate File & Detect MIME Type"] --> B["2. Save to uploads/"]
    B --> C{"Source?"}
    C -->|Email| D["Save DB Record (status='uploaded')"]
    D -->|User clicks Process| E["3. Parse / OCR (Parser Factory)"]
    C -->|Manual Upload| E
    E --> F["4. Preserve Native Text & Tables<br/>(Translation currently bypassed)"]
    F --> G["5. Classify Document<br/>(Text + Tables + Metadata)"]
    G --> H["6. Build Dynamic Field Schema<br/>& Extract Line Items"]
    H --> I["7. Apply Glossary Corrections"]
    I --> J["8. Post-Process Validation<br/>(Units & Anti-Hallucination)"]
    J --> K["9. Store raw_content & Update status='parsed'"]
```

- **Error Handling**: Any exception in the pipeline marks the document `status = "failed"` and records `error_message` on the DB row before re-raising.
- **Parser Selection** (`backend/data_ingestion/parsers/parser_factory.py`):
  - `pdf` → `PDFParser`
  - `xlsx`, `xls`, `csv` → `ExcelParser`
  - `docx` → `WordParser`
  - `xml` → `XMLParser`
  - `jpg`, `jpeg`, `png`, `tiff` (default fallback) → `ImageParser`

### 3. Background Email Polling
- **Interval**: Configurable via `EMAIL_POLL_INTERVAL` (default `120` seconds).
- **Non-Blocking Design**: Because Python's `imaplib` is synchronous, `_sync_download_attachments()` runs inside `loop.run_in_executor(None, ...)` so API requests remain responsive during polling.
- **Filtering**: Only processes `UNSEEN` emails whose subject contains `[PROCESS]` (case-insensitive) and attachments matching `ALLOWED_EXTENSIONS`.
- **Idempotency**: Marks matched emails with `\Seen` after downloading attachments.

### 4. Data Model (`backend/data_ingestion/models.py`)

Table: **`documents`**

| Column | Type | Notes |
| --- | --- | --- |
| `id` | `UUID` | Primary key (default `uuid.uuid4`) |
| `original_filename` | `String(500)` | Not null |
| `file_type` | `String(50)` | Extension (`pdf`, `xlsx`, `docx`, etc.) |
| `mime_type` | `String(100)` | Detected MIME type |
| `file_size_bytes` | `BigInteger` | Size in bytes |
| `upload_path` | `String(1000)` | Disk path (local or S3-compatible path string) |
| `raw_content` | `JSON` | Parsed text, tables, metadata, `page_dimensions`, `source_regions`, `normalized_fields`, `dynamic_fields`, `field_schema`, `line_items`, `summary`, `confidence_score`, `language` |
| `status` | `String(50)` | Indexed (`uploaded`, `parsing`, `parsed`, `failed`) |
| `upload_source` | `String(20)` | Deferred column (`"manual"` or `"email"`) |
| `category` | `String(50)` | Document category (default `"others"`) |
| `classification_confidence` | `BigInteger` | Confidence percentage (1–100) |
| `classification_reason` | `Text` | Explanation from classifier |
| `error_message` | `Text` | Failure details when `status = "failed"` |
| `created_at` | `DateTime` | Indexed for descending list queries |
| `updated_at` | `DateTime` | Auto-updated; part of composite index `ix_documents_status_updated` |

### 5. Frontend Architecture (`frontend/src/`)
- **Stack**: React 18, TypeScript, Vite 5, Tailwind CSS 3, `lucide-react`.
- **Typography**: `Inter` (loaded in `frontend/index.html`).
- **API Client** (`frontend/src/lib/api.ts`):
  - Configured via `VITE_API_BASE_URL` (defaults to `http://localhost:8000/api/v1`).
  - Wraps `fetch` with `AbortController` timeouts: `15s` for standard reads/deletes, `120s` for upload and AI processing calls.
- **Key Components** (`frontend/src/components/`):
  - `Sidebar.tsx` — Navigation & filters.
  - `UploadDropzone.tsx` — Drag-and-drop and click-to-upload interface.
  - `DocumentRow.tsx` — Document list item showing status, source, category, and actions (view, process, delete).
  - `DocumentViewer.tsx` — Renders document previews from `/documents/{id}/preview`.
  - `ResultsDrawer.tsx` — Displays extracted structured fields, line items, metadata, and confidence details.
  - `ErrorBoundary.tsx` — Graceful runtime error handling.

## Non-Functional & Reliability Design

- **Worker Coordination**: `fcntl` lock prevents duplicate email ingestion and duplicate cleanup runs in multi-worker deployments.
- **Graceful Degradation**: `safe_upload_source` and dynamic column checks prevent hard crashes if the DB schema lags behind application code.
- **Predictable Failures**: Timeouts on both frontend requests (`15s`/`120s`) and stuck-document cleanup (`30m`) prevent indefinite loading states.
- **CORS & Security Hygiene**:
  - Current development config allows `allow_origins=["*"]`; restrict origins to trusted frontend domains before exposing publicly.
  - Keep all secrets and DB credentials in environment variables (`.env`) and ensure `.env` and `uploads/` are ignored by Git.

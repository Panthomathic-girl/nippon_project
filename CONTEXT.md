# Project Context — Nippon AI Document Processing

## Overview

**Nippon AI Document Processing** is an enterprise document intelligence platform built to ingest, parse, classify, and extract structured data from multi-format business documents (especially bilingual Japanese and English operational documents such as invoices, purchase orders, and delivery orders).

Documents can enter the system through two channels:
1. **Manual Web Upload** — Users upload files via the React dashboard and trigger immediate end-to-end processing.
2. **Automated Email Ingestion** — A background IMAP poller monitors an inbox for unread messages containing `[PROCESS]` in the subject line, saves valid attachments with status `uploaded`, and holds them for user-triggered processing.

## Key Business & Domain Decisions

- **Native-Language Fidelity First**: Automatic translation during ingestion (`translate_to_english`) is currently bypassed in the main pipeline (`backend/data_ingestion/service.py`) to preserve 100% accuracy of original-language text and tables (e.g., Japanese documents). Original content is preserved under `metadata.text_original` and `metadata.tables_original`.
- **No Naive Classification Overrides**: Classification relies on full extracted text, table structures, and metadata (including Japanese keywords and Vision AI signals) rather than brittle substring overrides (which previously caused false positives between `purchase_order` and `delivery_order`).
- **Upload-Only Email Flow**: Email attachments are deliberately stored with `status = "uploaded"` without running AI/OCR automatically. Operators trigger processing explicitly via the **Process** action in the UI or `POST /api/v1/documents/{document_id}/process`.
- **Post-Processing Guardrails**: Extracted field payloads pass through:
  - `glossary.py` corrections for domain terminology consistency.
  - `ocr_postprocessor.py` checks for unit consistency and anti-hallucination validation.
- **Single-Worker Background Lock**: In multi-worker production mode (`--production`, 4 Uvicorn workers), an `fcntl` file lock (`uploads/.email_poll_lock`) ensures only one worker runs the email poller and stuck-document cleanup loop.
- **Safe Schema Evolution**: The `upload_source` column on `documents` is marked `deferred` in SQLAlchemy and dynamically checked before querying so the API stays resilient even if migrations haven't yet added that column.

## Supported Document Formats

| Category | Extensions | Parser Module |
| --- | --- | --- |
| PDF | `pdf` | `backend/data_ingestion/parsers/pdf_parser.py` |
| Spreadsheets | `xlsx`, `xls`, `csv` | `backend/data_ingestion/parsers/excel_parser.py` |
| Word | `docx` | `backend/data_ingestion/parsers/word_parser.py` |
| XML | `xml` | `backend/data_ingestion/parsers/xml_parser.py` |
| Images / Scans | `jpg`, `jpeg`, `png`, `tiff` | `backend/data_ingestion/parsers/image_parser.py` |

- **Max Upload Size**: `10 MB` (configured via `Settings.MAX_UPLOAD_SIZE` in `backend/config.py`).

## External Services & Models

- **Database**: PostgreSQL (via SQLAlchemy + `psycopg2-binary`).
- **OpenAI API**:
  - Vision model: `gpt-4o` (`OPENAI_VISION_MODEL`)
  - Text model: `gpt-4o-mini` (`OPENAI_TEXT_MODEL`)
  - Translation model: `gpt-4o` (`OPENAI_TRANSLATION_MODEL`, centralized for optional translation flows)
- **Groq API**: Configured via `GROQ_API_KEY`.
- **OCR Engine**: EasyOCR + PyMuPDF (`fitz`) + `pdfplumber` + Pillow.
- **Email Ingestion**: IMAP (`imap.gmail.com` by default), polled every `EMAIL_POLL_INTERVAL` seconds (default `120`s).

## Document Lifecycle States

| Status | Meaning |
| --- | --- |
| `uploaded` | File saved to disk and DB (typically from email ingestion); awaiting manual processing. |
| `parsing` | Currently executing parse/OCR, classification, and field extraction. |
| `parsed` | Successfully processed; `raw_content` populated with extracted fields, schema, and line items. |
| `failed` | Error occurred during processing (or marked failed by cleanup job); details stored in `error_message`. |

> **Note**: In `backend/main.py`, `cleanup_stuck_documents()` runs every 30 minutes and checks for documents stuck in `status = 'processing'` longer than 30 minutes, marking them `failed` so users don't see an infinite spinner after a crash or restart.

## Repository Layout

```text
.
├── Docs/                        # Project documentation & sample documents
├── backend/
│   ├── config.py                # Centralized settings & model names (.env loaded)
│   ├── main.py                  # FastAPI app, lifespan, email poller, cleanup loop
│   ├── database/                # SQLAlchemy engine, session, init_db
│   ├── data_ingestion/
│   │   ├── models.py            # Document ORM model
│   │   ├── schemas.py           # Pydantic request/response schemas
│   │   ├── router.py            # /api/v1/documents REST endpoints
│   │   ├── service.py           # End-to-end ingestion & processing pipeline
│   │   └── parsers/             # Format-specific parsers + parser_factory.py
│   └── utils/
│       ├── classifier.py        # AI & keyword document classification
│       ├── coordinate_mapper.py # Bounding-box / source-region mapping
│       ├── email_utils.py       # IMAP connection & attachment helpers
│       ├── field_schema.py      # Dynamic field & line-item extraction
│       ├── file_utils.py        # Validation, disk persistence, MIME detection
│       ├── glossary.py          # Domain glossary post-processing
│       ├── image_preprocessor.py# Image cleanup prior to OCR
│       ├── json_extractor.py    # Structured JSON parsing helpers
│       ├── ocr_postprocessor.py # Unit consistency & anti-hallucination checks
│       └── translator.py        # Translation utility (available, currently bypassed)
├── frontend/
│   ├── index.html               # App entry & Inter font setup
│   ├── package.json             # React 18, TypeScript, Vite, Tailwind CSS
│   └── src/
│       ├── App.tsx              # Main dashboard orchestration
│       ├── types.ts             # Shared TypeScript interfaces
│       ├── lib/api.ts           # Fetch client with timeout handling
│       └── components/          # Sidebar, UploadDropzone, DocumentRow,
│                                # DocumentViewer, ResultsDrawer, ErrorBoundary
└── requirements.txt             # Python dependencies
```

## Working Guidelines for Contributors

- Keep secrets (`DATABASE_URL`, `OPENAI_API_KEY`, `GROQ_API_KEY`, `EMAIL_USER`, `EMAIL_PASSWORD`) exclusively in `.env` — never commit credentials or hardcoded connection strings.
- Centralize model identifiers in `backend/config.py`.
- Avoid running blocking I/O (such as `imaplib`) directly on the FastAPI event loop; use `loop.run_in_executor`.
- Preserve `backend/utils/glossary.py` and `backend/utils/ocr_postprocessor.py` steps when modifying extraction logic.

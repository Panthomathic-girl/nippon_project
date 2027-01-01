# Nippon AI Document Processing

Enterprise AI document processing platform that ingests multi-format files (PDF, Excel, Word, XML, CSV, images) via web upload or automated email polling. It extracts text with OCR, classifies document types, preserves native-language fidelity, and maps structured JSON fields with source coordinate highlighting.

![React](https://img.shields.io/badge/React-18-61DAFB?logo=react&logoColor=white)
![TypeScript](https://img.shields.io/badge/TypeScript-5.5-3178C6?logo=typescript&logoColor=white)
![Vite](https://img.shields.io/badge/Vite-5.4-646CFF?logo=vite&logoColor=white)
![Tailwind CSS](https://img.shields.io/badge/Tailwind_CSS-3.4-06B6D4?logo=tailwindcss&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-Python-009688?logo=fastapi&logoColor=white)
![PostgreSQL](https://img.shields.io/badge/PostgreSQL-SQLAlchemy-4169E1?logo=postgresql&logoColor=white)

## Features

- **Multi-Format Ingestion**: Supports `pdf`, `xlsx`, `xls`, `csv`, `docx`, `xml`, `jpg`, `jpeg`, `png`, and `tiff` (up to `10 MB` per file).
- **Automated Email Polling**: Background IMAP listener checks unread emails with `[PROCESS]` in the subject and stages valid attachments for manual review/processing.
- **OCR & Native-Language Parsing**: Uses PyMuPDF, `pdfplumber`, EasyOCR, and Vision AI (`gpt-4o`) with preprocessing and post-processing guardrails.
- **Document Classification**: Classifies documents using extracted text, table structures, and metadata (including Japanese keyword signals).
- **Dynamic Field & Line-Item Extraction**: Builds structured JSON schemas with glossary corrections, unit consistency checks, and source-region coordinate mapping.
- **Interactive Preview & Results UI**: Renders PDF/image previews alongside an expandable results drawer.

## Tech Stack

| Layer | Technologies |
| --- | --- |
| **Frontend** | React 18, TypeScript, Vite, Tailwind CSS, `lucide-react` |
| **Backend** | FastAPI, Python, Uvicorn, Pydantic, Loguru |
| **Database** | PostgreSQL, SQLAlchemy, `psycopg2-binary` |
| **AI & OCR** | OpenAI (`gpt-4o`, `gpt-4o-mini`), Groq, EasyOCR, PyMuPDF, `pdfplumber`, Pillow |
| **Document Parsing** | `pandas`, `openpyxl`, `python-docx`, `lxml`, `python-magic` |
| **Email Ingestion** | Python `imaplib` (background thread executor) |

## Quick Start

### Prerequisites

- Python 3.10+
- Node.js 18+ and npm
- PostgreSQL database
- OpenAI API key (and optional Groq API key / IMAP email credentials)

### 1. Backend Setup

```bash
# From the repository root
python -m venv myvenv
source myvenv/bin/activate   # On Windows: myvenv\Scripts\activate
pip install -r requirements.txt
```

Create `backend/.env` with your environment variables:

```env
DATABASE_URL=postgresql+psycopg2://<user>:<password>@<host>:5432/<dbname>
OPENAI_API_KEY=<your-openai-api-key>
GROQ_API_KEY=<your-groq-api-key>

# Optional: automated email ingestion
EMAIL_HOST=imap.gmail.com
EMAIL_USER=<your-email>
EMAIL_PASSWORD=<your-app-password>
EMAIL_POLL_INTERVAL=120
```

Run the backend server:

```bash
# Development mode (single worker, auto-reload)
python backend/main.py

# Production mode (4 workers with file lock for background tasks)
python backend/main.py --production
```

The API will be available at `http://localhost:8000` (Swagger UI at `http://localhost:8000/docs`).

### 2. Frontend Setup

```bash
cd frontend
npm install
```

Optionally configure `VITE_API_BASE_URL` (defaults to `http://localhost:8000/api/v1`), then start the dev server:

```bash
npm run dev
```

For a production build:

```bash
npm run build
npm run preview
```

## API Overview

Base prefix: `/api/v1/documents`

| Method | Endpoint | Description |
| --- | --- | --- |
| `POST` | `/upload` | Upload and immediately process a document |
| `POST` | `/{document_id}/process` | Process a previously uploaded document (e.g., from email) |
| `GET` | `/` | List documents (`skip`, `limit`) |
| `GET` | `/{document_id}` | Get full document metadata and extracted `raw_content` |
| `GET` | `/{document_id}/file` | Download/stream the original uploaded file |
| `GET` | `/{document_id}/preview?page=1` | Render a PNG preview of a PDF page or return the image |
| `DELETE` | `/{document_id}` | Delete a document record and its stored file |

## Documentation

- [CONTEXT.md](./CONTEXT.md) — Product context, domain decisions, lifecycle states, and repository layout
- [DESIGN.md](./DESIGN.md) — Architecture diagram, processing pipeline, data model, and reliability design

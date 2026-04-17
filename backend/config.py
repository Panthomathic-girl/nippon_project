import os
from dotenv import load_dotenv

# Load .env file
load_dotenv()


class Settings:
    PROJECT_NAME = "Nippon AI Document Processing"
    API_V1_STR = "/api/v1"

    # File Storage
    UPLOAD_DIR = "uploads"
    MAX_UPLOAD_SIZE = 10 * 1024 * 1024  # 10 MB
    ALLOWED_EXTENSIONS = ["pdf", "xlsx", "xls", "docx", "xml", "csv", "jpg", "jpeg", "png", "tiff"]

    # Database
    # DATABASE_URL = os.getenv("DATABASE_URL", "postgresql+psycopg2://postgres:w4Eu2*E7Oluc@144.24.131.42:5432/nippon_db")
    DATABASE_URL = os.getenv("DATABASE_URL", "postgresql+psycopg2://shalini@localhost:5432/nippon_ai")

    # AI API Keys (from .env only)
    GROQ_API_KEY = os.getenv("GROQ_API_KEY", "")
    GOOGLE_API_KEY = os.getenv("GOOGLE_API_KEY", "")

    # Email Ingestion Settings
    EMAIL_HOST = os.getenv("EMAIL_HOST", "imap.gmail.com")
    EMAIL_USER = os.getenv("EMAIL_USER", "")
    EMAIL_PASSWORD = os.getenv("EMAIL_PASSWORD", "")
    EMAIL_POLL_INTERVAL = int(os.getenv("EMAIL_POLL_INTERVAL", "300"))

    # Model Names (Centralized — not in .env)
    GEMINI_VISION_MODEL = "gemini-2.5-pro"
    GEMINI_TEXT_MODEL = "gemini-2.5-flash"
    GEMINI_TRANSLATION_MODEL = "gemini-2.5-pro"


settings = Settings()

# Ensure upload directory exists
os.makedirs(settings.UPLOAD_DIR, exist_ok=True)

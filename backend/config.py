import os
from pydantic_settings import BaseSettings, SettingsConfigDict
from typing import List

class Settings(BaseSettings):
    PROJECT_NAME: str = "Nippon AI Document Processing"
    API_V1_STR: str = "/api/v1"

    # File Storage
    UPLOAD_DIR: str = "uploads"
    MAX_UPLOAD_SIZE: int = 10 * 1024 * 1024  # 10 MB
    ALLOWED_EXTENSIONS: List[str] = ["pdf", "xlsx", "xls", "docx", "xml", "csv", "jpg", "jpeg", "png", "tiff"]

    # Database
    DATABASE_URL: str = "postgresql+psycopg2://shalini@localhost:5432/nippon_ai"

    # AI API Keys
    GROQ_API_KEY: str = ""
    GOOGLE_API_KEY: str = "AIzaSyCyePqnCReVGri4p64UuX47kHE1gsDPPeQ"
    
    # Model Names (Centralized)
    GEMINI_VISION_MODEL: str = "gemini-2.5-pro"
    GEMINI_TEXT_MODEL: str = "gemini-2.5-flash"
    GEMINI_TRANSLATION_MODEL: str = "gemini-2.5-pro"

    model_config = SettingsConfigDict(env_file=".env", case_sensitive=True)

settings = Settings()

# Ensure upload directory exists
os.makedirs(settings.UPLOAD_DIR, exist_ok=True)

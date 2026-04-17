from data_ingestion.parsers.base import BaseParser
from data_ingestion.parsers.pdf_parser import PDFParser
from data_ingestion.parsers.excel_parser import ExcelParser
from data_ingestion.parsers.image_parser import ImageParser
from data_ingestion.parsers.word_parser import WordParser
from data_ingestion.parsers.xml_parser import XMLParser


def get_parser(extension: str, mime_type: str) -> BaseParser:
    """Factory to return the appropriate parser based on extension."""
    if extension in ["pdf"]:
        return PDFParser()
    elif extension in ["xlsx", "xls", "csv"]:
        return ExcelParser()
    elif extension in ["docx"]:
        return WordParser()
    elif extension in ["xml"]:
        return XMLParser()
    elif extension in ["jpg", "jpeg", "png", "tiff"]:
        return ImageParser()
    else:
        return ImageParser()

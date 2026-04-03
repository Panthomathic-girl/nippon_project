from docx import Document as DocxDocument
from data_ingestion.schemas import ParsedContent
from data_ingestion.parsers.base import BaseParser


class WordParser(BaseParser):
    async def parse(self, file_path: str) -> ParsedContent:
        """Extracts paragraphs and tables from Word (.docx) files."""
        text = ""
        tables = []
        try:
            doc = DocxDocument(file_path)
            for para in doc.paragraphs:
                text += para.text + "\n"
            for table in doc.tables:
                rows = []
                for row in table.rows:
                    rows.append([cell.text for cell in row.cells])
                tables.append({"rows": rows})
        except Exception as e:
            return ParsedContent(text=f"Error parsing Word: {str(e)}", confidence_score=0.0)

        return ParsedContent(text=text, tables=tables, metadata={"source": "WordParser"}, confidence_score=1.0)

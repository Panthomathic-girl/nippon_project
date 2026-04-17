import pandas as pd
from data_ingestion.schemas import ParsedContent
from data_ingestion.parsers.base import BaseParser


class ExcelParser(BaseParser):
    async def parse(self, file_path: str) -> ParsedContent:
        """Extracts data from Excel (.xlsx, .xls) and CSV files."""
        ext = file_path.split(".")[-1].lower()
        tables = []
        try:
            if ext == "csv":
                df = pd.read_csv(file_path)
                tables.append({"sheet": "default", "data": df.to_dict(orient="records")})
            else:
                excel_file = pd.ExcelFile(file_path)
                for sheet_name in excel_file.sheet_names:
                    df = pd.read_excel(file_path, sheet_name=sheet_name)
                    tables.append({
                        "sheet": sheet_name,
                        "data": df.to_dict(orient="records"),
                        "columns": df.columns.tolist(),
                    })
        except Exception as e:
            return ParsedContent(text=f"Error parsing Excel/CSV: {str(e)}", confidence_score=0.0)

        return ParsedContent(
            text=f"Extracted {len(tables)} sheets/tables from {ext} file.",
            tables=tables,
            metadata={"source": "ExcelParser", "format": ext},
            confidence_score=1.0,
        )

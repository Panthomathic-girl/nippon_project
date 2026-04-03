from abc import ABC, abstractmethod
from data_ingestion.schemas import ParsedContent


class BaseParser(ABC):
    @abstractmethod
    async def parse(self, file_path: str) -> ParsedContent:
        """Parse a document and return structured content."""
        pass

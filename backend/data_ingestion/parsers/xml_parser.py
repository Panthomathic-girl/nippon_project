from lxml import etree
from data_ingestion.schemas import ParsedContent
from data_ingestion.parsers.base import BaseParser
import json


class XMLParser(BaseParser):
    async def parse(self, file_path: str) -> ParsedContent:
        """Parses XML files and flattens nested elements into key-value pairs."""
        try:
            tree = etree.parse(file_path)
            root = tree.getroot()

            def xml_to_dict(element):
                node = {}
                for child in element:
                    if len(child) > 0:
                        node[child.tag] = xml_to_dict(child)
                    else:
                        node[child.tag] = child.text
                return node

            data = xml_to_dict(root)
            return ParsedContent(
                text=json.dumps(data, indent=2),
                metadata={"source": "XMLParser", "root_tag": root.tag},
                confidence_score=1.0,
            )
        except Exception as e:
            return ParsedContent(text=f"Error parsing XML: {str(e)}", confidence_score=0.0)

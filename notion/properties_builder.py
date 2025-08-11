from __future__ import annotations

from datetime import datetime
from typing import Any, Dict, List, Optional


class NotionPropertiesBuilder:
    def __init__(self, field_map: Dict[str, str]) -> None:
        self.field_map = field_map
        self.props: Dict[str, Any] = {}

    def title(self, text: str) -> "NotionPropertiesBuilder":
        if text:
            self.props["Назва"] = {"title": [{"text": {"content": text}}]}
        return self

    def date(self, dt: datetime) -> "NotionPropertiesBuilder":
        key = self.field_map.get("date")
        if key and dt:
            self.props[key] = {"date": {"start": dt.isoformat()}}
        return self

    def rich_text_if(self, key_name: str, text: Optional[str]) -> "NotionPropertiesBuilder":
        key = self.field_map.get(key_name)
        if key and text:
            self.props[key] = {"rich_text": [{"text": {"content": text}}]}
        return self

    def select_if(self, key_name: str, name: Optional[str]) -> "NotionPropertiesBuilder":
        key = self.field_map.get(key_name)
        if key and name:
            self.props[key] = {"select": {"name": name}}
        return self

    def multi_select_if(self, key_name: str, names: Optional[List[str]]) -> "NotionPropertiesBuilder":
        key = self.field_map.get(key_name)
        if key and names:
            self.props[key] = {"multi_select": [{"name": n} for n in names if n]}
        return self

    def number_if(self, key_name: str, value: Optional[float]) -> "NotionPropertiesBuilder":
        key = self.field_map.get(key_name)
        if key and value is not None:
            self.props[key] = {"number": value}
        return self

    def checkbox(self, key_name: str, value: bool) -> "NotionPropertiesBuilder":
        key = self.field_map.get(key_name)
        if key:
            self.props[key] = {"checkbox": bool(value)}
        return self

    def build(self) -> Dict[str, Any]:
        return self.props

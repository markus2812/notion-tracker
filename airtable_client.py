from __future__ import annotations

from dataclasses import asdict
from typing import Dict, List
import requests

from config import settings
from analysis import AnalysisResult


class AirtableClient:
    def __init__(self) -> None:
        self.api_key = settings.airtable_api_key
        self.base_url = settings.airtable_api_base.rstrip("/")
        self.base_id = settings.airtable_base_id
        self.default_table = settings.airtable_default_table
        self.category_table_map = settings.airtable_category_table_map or {}
        # STORAGE_BACKEND can switch base URL to an MCP proxy if desired
        # e.g., set AIRTABLE_API_BASE to your MCP endpoint

    def _headers(self) -> Dict[str, str]:
        return {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
        }

    def _resolve_table_for_categories(self, categories: List[str]) -> str:
        for cat in categories:
            table = self.category_table_map.get(cat.lower())
            if table:
                return table
        return self.default_table

    def save_entry(self, result: AnalysisResult) -> str:
        table = self._resolve_table_for_categories(result.categories)
        url = f"{self.base_url}/{self.base_id}/{table}"
        f = settings.airtable_field_map
        fields: Dict[str, object] = {
            f.get("date", "Дата"): None,
            f.get("mood_text", "Настрій (опис)"): result.text,
            f.get("productivity_score", "Оцінка ефективності"): result.productivity,
            f.get("notes", "Нотатки"): " \n".join(result.tips),
            f.get("day_score", "Оцінка дня"): None,
            f.get("sleep_quality", "Якість сну"): None,
            f.get("energy_level", "Рівень енергії"): None,
            f.get("physical_activity", "Фізична активність"): ", ".join(result.categories),
            f.get("water_liters", "Кількість води (л)"): None,
            f.get("stress_level", "Стрес рівень"): None,
        }
        payload = {"fields": fields}
        try:
            resp = requests.post(url, json=payload, headers=self._headers(), timeout=30)
            resp.raise_for_status()
            data = resp.json()
            return data.get("id", "")
        except requests.RequestException as e:
            raise RuntimeError(f"Airtable save failed: {e}")

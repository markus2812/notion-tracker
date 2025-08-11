from __future__ import annotations

from typing import Any, Dict
from datetime import datetime, timezone

from notion.text_utils import trim_for_notion


def map_instruction_properties(instr_props: Dict[str, Any], target_dt: datetime, field_map: Dict[str, str]) -> Dict[str, Any]:
    props: Dict[str, Any] = {}

    # Date
    date_prop_name = field_map.get("date", "Дата")
    date_str = target_dt.astimezone(timezone.utc).date().isoformat()
    props[date_prop_name] = {"date": {"start": date_str}}

    # Summary -> Notes
    summary_text = instr_props.get("Summary") or ""
    if summary_text and field_map.get("notes"):
        props[field_map["notes"]] = {
            "rich_text": [{"text": {"content": trim_for_notion(str(summary_text), 800, 12)}}]
        }

    # Productivity (number -> select)
    prod_val = instr_props.get("Productivity")
    if prod_val is not None and field_map.get("productivity_score"):
        try:
            pv = int(prod_val)
        except Exception:
            pv = 5
        label = "Висока" if pv >= 7 else ("Середня" if pv >= 4 else "Низька")
        props[field_map["productivity_score"]] = {"select": {"name": label}}

    # Structured data fields
    energy_level = instr_props.get("Energy Level")
    if energy_level and field_map.get("energy_level"):
        props[field_map["energy_level"]] = {"select": {"name": energy_level}}
    
    stress_level = instr_props.get("Stress Level")
    if stress_level and field_map.get("stress_level"):
        props[field_map["stress_level"]] = {"select": {"name": stress_level}}
    
    day_score = instr_props.get("Day Score")
    if day_score and field_map.get("day_score"):
        props[field_map["day_score"]] = {"select": {"name": day_score}}
    
    sleep_quality = instr_props.get("Sleep Quality")
    if sleep_quality and field_map.get("sleep_quality"):
        props[field_map["sleep_quality"]] = {"select": {"name": sleep_quality}}
    
    # Categories -> Physical Activity (з MCP валідацією)
    categories = instr_props.get("Categories") or []
    if categories and field_map.get("physical_activity"):
        # Спробуємо використати MCP для розумного мапування
        try:
            from notion.mcp_helpers import smart_category_mapping
            # TODO: Передати database_id сюди коли буде доступний
            # mapped_values = smart_category_mapping(categories, database_id, field_map["physical_activity"])
            
            # Поки використовуємо fallback логіку
            category_map = {
                "fitness": "Високий",        # Фітнес = висока активність
                "health": "Середній",        # Здоров'я = середня активність  
                "work": "Помірний",          # Робота = помірна активність
                "relationships": "Середній", # Стосунки = середня активність
                "finance": "Низький",        # Фінанси = низька активність
                "mood": "Низький",           # Настрій = низька активність
                "tasks": "Помірний",         # Завдання = помірна активність
                "notes": "Низький"           # Нотатки = низька активність
            }
            
            category_options = []
            for cat in categories:
                display_name = category_map.get(cat, "Середній")
                category_options.append({"name": display_name})
            
            if category_options:
                props[field_map["physical_activity"]] = {"multi_select": category_options}
                
        except Exception:
            # Fallback до старої логіки якщо MCP не працює
            category_options = []
            for cat in categories:
                category_options.append({"name": cat.title()})
            if category_options:
                props[field_map["physical_activity"]] = {"multi_select": category_options}

    # NOTE: Mood Score и Tags больше не добавляются в quick_notes
    # quick_notes должны содержать только чистые заметки пользователя

    # Non-summary marker
    if field_map.get("is_summary"):
        props[field_map["is_summary"]] = {"checkbox": False}

    return props

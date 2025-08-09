import os
from dataclasses import dataclass
from dotenv import load_dotenv
import json

# Ensure .env overrides any pre-set system variables
load_dotenv(override=True)


@dataclass
class Settings:
    telegram_bot_token: str
    groq_api_key: str
    groq_chat_model: str
    groq_whisper_model: str
    airtable_api_key: str
    airtable_base_id: str
    airtable_default_table: str
    storage_backend: str
    airtable_api_base: str
    airtable_category_table_map: dict
    airtable_field_map: dict
    productivity_label_map: dict
    category_label_map: dict
    # Notion settings
    notion_api_key: str
    notion_version: str
    notion_parent_page_id: str
    notion_default_database_id: str
    notion_default_database_title: str
    notion_category_database_map: dict
    notion_field_map: dict


def _get_env(name: str, default: str | None = None, required: bool = False) -> str:
    value = os.getenv(name, default)
    if required and not value:
        raise RuntimeError(f"Missing required environment variable: {name}")
    return value or ""


def _get_json_env(name: str, default: str = "{}") -> dict:
    raw = os.getenv(name, default)
    try:
        return json.loads(raw) if raw else {}
    except Exception:
        return {}


settings = Settings(
    telegram_bot_token=_get_env("TELEGRAM_BOT_TOKEN", required=True),
    groq_api_key=_get_env("GROQ_API_KEY", required=True),
    groq_chat_model=_get_env("GROQ_CHAT_MODEL", default="meta-llama/llama-4-maverick-17b-128e-instruct"),
    groq_whisper_model=_get_env("GROQ_WHISPER_MODEL", default="whisper-large-v3-turbo"),
    airtable_api_key=_get_env("AIRTABLE_API_KEY", default="dummy"),
    airtable_base_id=_get_env("AIRTABLE_BASE_ID", default="dummy"),
    airtable_default_table=_get_env("AIRTABLE_TABLE_NAME", default="MoodEntries"),
    storage_backend=_get_env("STORAGE_BACKEND", default="notion"),
    airtable_api_base=_get_env("AIRTABLE_API_BASE", default="https://api.airtable.com/v0"),
    airtable_category_table_map=_get_json_env("AIRTABLE_CATEGORY_TABLE_MAP", default="{}"),
    airtable_field_map=_get_json_env("AIRTABLE_FIELD_MAP", default='{"date":"Дата","day_score":"Оцінка дня","productivity_score":"Оцінка ефективності","notes":"Нотатки","sleep_quality":"Якість сну","energy_level":"Рівень енергії","physical_activity":"Фізична активність","mood_text":"Настрій (опис)","water_liters":"Кількість води (л)","stress_level":"Стрес рівень"}'),
    productivity_label_map=_get_json_env("PRODUCTIVITY_LABEL_MAP", default='{"high":"Висока","medium":"Середня","low":"Низька"}'),
    category_label_map=_get_json_env("CATEGORY_LABEL_MAP", default='{"health":"health","work":"work","relationships":"relationships","general":"general"}'),
    # Notion settings
    notion_api_key=_get_env("NOTION_API_KEY", required=True),
    notion_version=_get_env("NOTION_VERSION", default="2022-06-28"),
    notion_parent_page_id=_get_env("NOTION_PARENT_PAGE_ID", default="24aee658-9500-8036-96a7-dc24e0cb7463"),
    notion_default_database_id=_get_env("NOTION_DEFAULT_DATABASE_ID", default=""),
    notion_default_database_title=_get_env("NOTION_DEFAULT_DATABASE_TITLE", default="Mood & Productivity"),
    notion_category_database_map=_get_json_env("NOTION_CATEGORY_DATABASE_MAP", default="{}"),
    notion_field_map=_get_json_env("NOTION_FIELD_MAP", default='{"date":"Дата","day_score":"Оцінка дня","day_summary":"Характеристика дня","productivity_score":"Оцінка ефективності","notes":"Нотатки","sleep_quality":"Якість сну","energy_level":"Рівень енергії","physical_activity":"Фізична активність","mood_text":"Настрій (опис)","water_liters":"Кількість води (л)","stress_level":"Стрес рівень"}'),
)

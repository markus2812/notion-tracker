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
    # Notion settings
    notion_api_key=_get_env("NOTION_API_KEY", required=True),
    notion_version=_get_env("NOTION_VERSION", default="2022-06-28"),
    notion_parent_page_id=_get_env("NOTION_PARENT_PAGE_ID", default="24aee658-9500-8036-96a7-dc24e0cb7463"),
    notion_default_database_id=_get_env("NOTION_DEFAULT_DATABASE_ID", default=""),
    notion_default_database_title=_get_env("NOTION_DEFAULT_DATABASE_TITLE", default="Mood & Productivity"),
    notion_category_database_map=_get_json_env("NOTION_CATEGORY_DATABASE_MAP", default="{}"),
    notion_field_map=_get_json_env(
        "NOTION_FIELD_MAP",
        default='{"date":"Дата","day_score":"Оцінка дня","day_summary":"Характеристика дня","productivity_score":"Оцінка ефективності","quick_notes":"Швидкі нотатки","sleep_quality":"Якість сну","sleep_hours":"Години сну","energy_level":"Рівень енергії","physical_activity":"Фізична активність","water_liters":"Кількість води (л)","steps_count":"Кількість кроків","stress_level":"Стрес рівень","is_summary":"Самарі дня"}'
    )
)

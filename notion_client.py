from __future__ import annotations

from typing import Dict, List, Any, Optional
import json
import os
from datetime import datetime, timezone
import xml.etree.ElementTree as ET
from zoneinfo import ZoneInfo

from config import settings
from analysis import AnalysisResult
from notion.text_utils import (
    strip_tags_and_collapse,
    trim_for_notion,
    polish_entry_line,
    polish_entry_bullet,
    compose_entry_short_summary,
    classify_mutable_selects,
    trim_notes,
    trim_mood,
)
from notion.prompts import personal_entry_xml, daily_summary_xml, daily_personal_analysis_prompt, mood_summary_prompt, smart_tips_prompt
from notion.aggregate import aggregate_daily_entries, average_select
from notion.api import NotionAPI
from notion.properties_builder import NotionPropertiesBuilder


class NotionClient:
    def __init__(self) -> None:
        # Прямий REST до Notion
        self.api_base_url = "https://api.notion.com/v1"
        self.api_key = settings.notion_api_key
        self.api_version = settings.notion_version
        self.parent_page_id = getattr(settings, 'notion_parent_page_id', '')
        self.default_database_id = getattr(settings, 'notion_default_database_id', '')
        self.default_database_title = getattr(settings, 'notion_default_database_title', 'Mood & Productivity')
        self.category_database_map = getattr(settings, 'notion_category_database_map', {})
        self._state_path = os.path.join(os.path.dirname(__file__), 'notion_state.json')
        self._load_state()
        self.api = NotionAPI(self.api_base_url, self._headers)
        
        # Мапа полів для Notion (property names)
        self.field_map = getattr(settings, 'notion_field_map', {
            "date": "Дата",
            "productivity_score": "Оцінка ефективності",
            "quick_notes": "Швидкі нотатки",
            "day_score": "Оцінка дня",
            "sleep_quality": "Якість сну",
            "sleep_hours": "Години сну",
            "energy_level": "Рівень енергії", 
            "physical_activity": "Фізична активність",
            "water_liters": "Кількість води (л)",
            "steps_count": "Кількість кроків",
            "stress_level": "Стрес рівень",
            "is_summary": "Самарі дня"
        })
        
        # Force add missing fields (compatibility fix)
        if "steps_count" not in self.field_map:
            self.field_map["steps_count"] = "Кількість кроків"
        if "quick_notes" not in self.field_map:
            self.field_map["quick_notes"] = "Швидкі нотатки"

    def _headers(self) -> Dict[str, str]:
        return {
            "Authorization": f"Bearer {self.api_key}",
            "Notion-Version": self.api_version,
            "Content-Type": "application/json"
        }

    def _load_state(self) -> None:
        try:
            if os.path.exists(self._state_path):
                with open(self._state_path, 'r', encoding='utf-8') as f:
                    data = json.load(f)
                    # Не перекриваємо ID з .env, якщо він заданий явно
                    if not self.default_database_id:
                        self.default_database_id = data.get('default_database_id', self.default_database_id)
        except Exception:
            pass

    def _save_state(self) -> None:
        try:
            with open(self._state_path, 'w', encoding='utf-8') as f:
                json.dump({
                    'default_database_id': self.default_database_id
                }, f, ensure_ascii=False, indent=2)
        except Exception:
            pass

    def _resolve_database_for_categories(self, categories: List[str]) -> str:
        """Вибирає базу даних Notion на основі категорій"""
        for cat in categories:
            database_id = self.category_database_map.get(cat.lower())
            if database_id:
                return database_id
        return self.default_database_id or "24aee658-9500-8036-96a7-dc24e0cb7463"

    def _ensure_db_properties(self, database_id: str) -> None:
        """Гарантує наявність числових властивостей: вода та години сну."""
        try:
            if not database_id:
                return
            resp = self.api.get(f"/databases/{database_id}", timeout=20)
            if resp.status_code != 200:
                return
            db = resp.json()
            props = db.get("properties", {}) or {}
            patch: Dict[str, Any] = {"properties": {}}
            # Вода
            water_name = self.field_map.get("water_liters")
            if water_name and water_name not in props:
                patch["properties"][water_name] = {"number": {"format": "number"}}
            # Години сну
            sleep_hours_name = self.field_map.get("sleep_hours")
            if sleep_hours_name and sleep_hours_name not in props:
                patch["properties"][sleep_hours_name] = {"number": {"format": "number"}}
            # Кроки
            steps_name = self.field_map.get("steps_count")
            if steps_name and steps_name not in props:
                patch["properties"][steps_name] = {"number": {"format": "number"}}
            # Швидкі нотатки
            quick_notes_name = self.field_map.get("quick_notes")
            if quick_notes_name and quick_notes_name not in props:
                patch["properties"][quick_notes_name] = {"rich_text": {}}
            if patch["properties"]:
                self.api.patch(f"/databases/{database_id}", patch, timeout=30)
        except Exception:
            pass

    def _prepare_notion_properties(self, result: AnalysisResult, message_date: Optional[datetime] = None) -> Dict[str, Any]:
        """Підготовлює properties для Notion API"""
        fm = self.field_map
        current_dt = message_date or datetime.now(timezone.utc)
        date_str = (message_date or datetime.now()).strftime("%d.%m %H:%M")
        title_text = f"{result.mood.title()} - {date_str}"

        pb = NotionPropertiesBuilder(fm)
        pb.title(title_text).date(current_dt)

        # Видалено: unique_mood_description (поле mood_text прибрано)

        if fm.get("productivity_score"):
            productivity_map = getattr(settings, 'productivity_label_map', {
                "high": "Висока", "medium": "Середня", "low": "Низька"
            })
            productivity_label = productivity_map.get(result.productivity, result.productivity)
            pb.select_if("productivity_score", productivity_label)

        if fm.get("quick_notes"):
            personal_description = self._create_personal_entry_description(result, message_date)
            if personal_description:
                pb.rich_text_if("quick_notes", personal_description)

        if fm.get("physical_activity") and result.categories:
            pb.multi_select_if("physical_activity", [cat.title() for cat in result.categories])

        if result.day_summary and fm.get("day_summary"):
            pb.rich_text_if("day_summary", result.day_summary[:2000])
        if result.day_score and fm.get("day_score"):
            pb.select_if("day_score", result.day_score.title())
        if result.sleep_quality and fm.get("sleep_quality"):
            pb.select_if("sleep_quality", result.sleep_quality.title())
        if result.energy_level and fm.get("energy_level"):
            pb.select_if("energy_level", result.energy_level.title())
        if result.water_liters is not None and fm.get("water_liters"):
            pb.number_if("water_liters", result.water_liters)
        # Якщо у результаті є години сну — теж пишемо числом
        if getattr(result, 'sleep_hours', None) is not None and fm.get("sleep_hours"):
            try:
                pb.number_if("sleep_hours", float(getattr(result, 'sleep_hours')))
            except Exception:
                pass
        if result.stress_level and fm.get("stress_level"):
            pb.select_if("stress_level", result.stress_level.title())

        if fm.get("is_summary"):
            pb.checkbox("is_summary", False)

        return pb.build()

    def find_record_by_date(self, database_id: str, target_date: datetime) -> Optional[str]:
        """Шукає запис у базі за тією ж датою (по полю дати), виключаючи самарні записи"""
        try:
            if not database_id:
                return None
            date_prop = self.field_map.get("date", "Дата")
            date_str = target_date.astimezone(timezone.utc).date().isoformat()
            payload = {
                "filter": {
                    "and": [
                        {
                            "property": date_prop,
                            "date": {"equals": date_str}
                        },
                        {
                            "property": self.field_map.get("is_summary", "Самарі дня"),
                            "checkbox": {"equals": False}
                        }
                    ]
                },
                "page_size": 1
            }
            resp = self.api.post(
                f"/databases/{database_id}/query",
                payload,
                timeout=30,
            )
            if resp.status_code in (200, 201):
                data = resp.json()
                results = data.get("results", [])
                if results:
                    return results[0].get("id")
            else:
                print(f"[NotionClient] ❌ Query HTTP {resp.status_code}: {resp.text}")
            return None
        except Exception as e:
            print(f"[NotionClient] ❌ Помилка пошуку запису за датою: {e}")
            return None

    def find_database_by_name(self, name: str) -> Optional[str]:
        """Шукає базу даних за назвою через Notion Search API"""
        try:
            payload = {
                "query": name,
                "filter": {"value": "database", "property": "object"},
                "page_size": 10
            }
            response = self.api.post(
                "/search",
                payload,
                timeout=30,
            )
            if response.status_code == 200:
                data = response.json()
                for db in data.get("results", []):
                    # Заголовок бази в "title"
                    title_parts = db.get("title", [])
                    db_title = "".join([p.get("plain_text", "") for p in title_parts])
                    if name.lower() in db_title.lower():
                        return db.get("id")
            else:
                print(f"[NotionClient] ❌ Search HTTP {response.status_code}: {response.text}")
            return None
        except Exception as e:
            print(f"[NotionClient] ❌ Помилка пошуку бази: {e}")
            return None

    def _ensure_database(self, possible_db_or_page_id: str) -> str:
        """Гарантує валідний database_id: якщо передано page_id або неіснуючий DB — створює базу і повертає її id"""
        if not possible_db_or_page_id:
            if self.parent_page_id:
                new_db = self.create_database(self.parent_page_id, self.default_database_title)
                if new_db:
                    self.default_database_id = new_db
                return new_db or ""
            return ""
        resp = self.api.get(
            f"/databases/{possible_db_or_page_id}",
            timeout=15,
        )
        if resp.status_code == 200:
            self.default_database_id = possible_db_or_page_id
            self._save_state()
            return possible_db_or_page_id
        page_check = self.api.get(
            f"/pages/{possible_db_or_page_id}",
            timeout=15,
        )
        if page_check.status_code == 200:
            print(f"[NotionClient] ⚠️ Наданий ID схожий на page_id. Створю базу під цією сторінкою")
            new_db = self.create_database(possible_db_or_page_id, self.default_database_title)
            if new_db:
                self.default_database_id = new_db
                self._save_state()
                return new_db
        if self.parent_page_id:
            new_db = self.create_database(self.parent_page_id, self.default_database_title)
            if new_db:
                self.default_database_id = new_db
                self._save_state()
            return new_db or ""
        return ""

    def save_entry(self, result: AnalysisResult, message_date: Optional[datetime] = None) -> str:
        """Зберігає запис у Notion через REST API"""
        
        # ОБРОБКА КОМАНД СТВОРЕННЯ БАЗИ
        if result.create_database:
            print(f"[NotionClient] 🏗️ Користувач хоче створити базу: {result.create_database}")
            parent_page_id = self.parent_page_id or self.default_database_id
            new_db_id = self.create_database(parent_page_id, result.create_database)
            if new_db_id:
                self.default_database_id = new_db_id
                database_id = new_db_id
                print(f"[NotionClient] ✅ Створено базу {result.create_database}, зберігаю туди запис")
            else:
                print(f"[NotionClient] ❌ Не вдалося створити базу, використовую дефолтну")
                database_id = self._resolve_database_for_categories(result.categories)
        
        # ОБРОБКА ВИБОРУ ЦІЛЬОВОЇ БАЗИ
        elif result.target_database:
            print(f"[NotionClient] 🎯 Користувач вказав цільову базу: {result.target_database}")
            found_db_id = self.find_database_by_name(result.target_database)
            if found_db_id:
                database_id = found_db_id
                print(f"[NotionClient] ✅ Знайдено базу {result.target_database}: {database_id}")
            else:
                print(f"[NotionClient] ❌ Базу {result.target_database} не знайдено, використовую дефолтну")
                database_id = self._resolve_database_for_categories(result.categories)
        
        # ЗВИЧАЙНИЙ РЕЖИМ - автовибір по категоріях
        else:
            database_id = self._resolve_database_for_categories(result.categories)
        
        # Гарантуємо валідний database_id (автостворення при потребі)
        database_id = self._ensure_database(database_id)
        if not database_id:
            raise RuntimeError("Не вдалося отримати або створити базу Notion. Перевір, що сторінка/база поширена на інтеграцію.")
        # Гарантуємо наявність потрібних полів
        self._ensure_db_properties(database_id)
        
        # Підготовляємо дані для Notion
        properties = self._prepare_notion_properties(result, message_date)
        
        try:
            print(f"[NotionClient] Створюю запис в базі {database_id}")
            # Завжди створюємо НОВУ сторінку (без мерджу за датою)
            payload = {
                "parent": {"database_id": database_id},
                "properties": properties
            }
            
            response = self.api.post(
                "/pages",
                payload,
                timeout=30,
            )
            if response.status_code in (200, 201):
                data = response.json()
                page_id = data.get("id", "")
                print(f"[NotionClient] ✅ Успішно створено: {page_id}")
                
                # Автоматично створюємо/оновлюємо самарі за день
                try:
                    summary_id = self.create_or_update_daily_summary(database_id, (message_date or datetime.now(timezone.utc)))
                    if summary_id:
                        print(f"[NotionClient] 📊 Самарі за день оновлено: {summary_id[:8]}...")
                except Exception as e:
                    print(f"[NotionClient] ⚠️ Не вдалося оновити самарі: {e}")
                
                return page_id
            else:
                print(f"[NotionClient] ❌ HTTP {response.status_code}: {response.text}")
                return ""
        except Exception as e:
            print(f"[NotionClient] ❌ Exception: {e}")
            return ""

    def _get_page_properties(self, page_id: str) -> dict:
        try:
            resp = self.api.get(f"/pages/{page_id}", timeout=20)
            if resp.status_code == 200:
                return resp.json().get("properties", {})
        except Exception:
            pass
        return {}

    def update_entry(self, page_id: str, result: AnalysisResult, message_date: Optional[datetime] = None) -> str:
        """Оновлює існуючий запис у Notion через REST API. Оновлює швидкі нотатки."""
        existing_props = self._get_page_properties(page_id)
        
        # Оновлюємо персональний опис запису
        combined_notes = self._create_personal_entry_description(result, message_date)
        
        notes_prop_name = self.field_map.get("quick_notes")
        
        # Перебудовуємо properties з мерджами
        properties = self._prepare_notion_properties(result, message_date)
        if notes_prop_name:
            properties[notes_prop_name] = {"rich_text": [{"text": {"content": combined_notes[:2000]}}]}
        
        try:
            payload = {"properties": properties}
            response = self.api.patch(
                f"/pages/{page_id}",
                payload,
                timeout=30,
            )
            if response.status_code in (200, 201):
                print(f"[NotionClient] ✅ Оновлено page {page_id}")
                
                # Автоматично оновлюємо самарі за день після оновлення запису
                try:
                    # Потрібно знайти database_id для цього запису
                    page_info = self.api.get(f"/pages/{page_id}", timeout=20)
                    if page_info.status_code == 200:
                        parent_db = page_info.json().get("parent", {}).get("database_id")
                        if parent_db:
                            summary_id = self.create_or_update_daily_summary(parent_db, (message_date or datetime.now(timezone.utc)))
                            if summary_id:
                                print(f"[NotionClient] 📊 Самарі за день оновлено: {summary_id[:8]}...")
                except Exception as e:
                    print(f"[NotionClient] ⚠️ Не вдалося оновити самарі: {e}")
                
                return page_id
            else:
                print(f"[NotionClient] ❌ HTTP {response.status_code}: {response.text}")
                return ""
        except Exception as e:
            raise RuntimeError(f"Notion update failed: {e}")

    def create_database(self, parent_page_id: str, title: str | None = None) -> str:
        """Створює нову базу даних в Notion через REST API (parent має бути page_id)"""
        if not parent_page_id:
            print("[NotionClient] ❌ Нема parent_page_id для створення бази")
            return ""
        try:
            database_schema = {
                "parent": {"type": "page_id", "page_id": parent_page_id},
                "title": [{"type": "text", "text": {"content": title or self.default_database_title}}],
                "properties": {
                    "Назва": {"title": {}},
                    "Дата": {"date": {}},
                    "Оцінка ефективності": {
                        "select": {"options": [
                            {"name": "Висока", "color": "green"},
                            {"name": "Середня", "color": "yellow"},
                            {"name": "Низька", "color": "red"}
                        ]}
                    },
                    "Швидкі нотатки": {"rich_text": {}},
                    "Оцінка дня": {"select": {"options": [
                        {"name": "Відмінно", "color": "green"},
                        {"name": "Добре", "color": "blue"},
                        {"name": "Нормально", "color": "yellow"},
                        {"name": "Погано", "color": "red"}
                    ]}},
                    "Якість сну": {"select": {"options": [
                        {"name": "Відмінна", "color": "green"},
                        {"name": "Добра", "color": "blue"},
                        {"name": "Середня", "color": "yellow"},
                        {"name": "Погана", "color": "red"}
                    ]}},
                    "Години сну": {"number": {"format": "number"}},
                    "Рівень енергії": {"select": {"options": [
                        {"name": "Високий", "color": "green"},
                        {"name": "Середній", "color": "yellow"},
                        {"name": "Низький", "color": "red"}
                    ]}},
                    "Фізична активність": {"multi_select": {"options": []}},  # Опції створюються динамічно
                    "Кількість води (л)": {"number": {"format": "number"}},
                    "Кількість кроків": {"number": {"format": "number"}},
                    "Стрес рівень": {"select": {"options": [
                        {"name": "Низький", "color": "green"},
                        {"name": "Середній", "color": "yellow"},
                        {"name": "Високий", "color": "red"}
                    ]}},
                    "Самарі дня": {"checkbox": {}}
                }
            }
            response = self.api.post(
                "/databases",
                database_schema,
                timeout=30,
            )
            if response.status_code in (200, 201):
                data = response.json()
                database_id = data.get("id", "")
                if database_id:
                    self.default_database_id = database_id
                    self._save_state()
                print(f"[NotionClient] ✅ База даних створена: {database_id}")
                return database_id
            else:
                print(f"[NotionClient] ❌ HTTP {response.status_code}: {response.text}")
                return ""
        except Exception as e:
            print(f"[NotionClient] ❌ Помилка створення бази: {e}")
            return ""

    def _get_daily_entries(self, database_id: str, target_date: datetime) -> List[Dict[str, Any]]:
        """Отримує всі записи за конкретну дату з бази даних"""
        try:
            if not database_id:
                return []
            
            date_prop = self.field_map.get("date", "Дата")
            date_str = target_date.astimezone(timezone.utc).date().isoformat()
            
            payload = {
                "filter": {
                    "and": [
                        {
                            "property": date_prop,
                            "date": {"equals": date_str}
                        },
                        {
                            "property": self.field_map.get("is_summary", "Самарі дня"),
                            "checkbox": {"equals": False}
                        }
                    ]
                },
                "page_size": 100
            }
            
            resp = self.api.post(
                f"/databases/{database_id}/query",
                payload,
                timeout=30,
            )
            
            if resp.status_code in (200, 201):
                data = resp.json()
                return data.get("results", [])
            else:
                print(f"[NotionClient] ❌ Query daily entries HTTP {resp.status_code}: {resp.text}")
                return []
                
        except Exception as e:
            print(f"[NotionClient] ❌ Помилка отримання записів за день: {e}")
            return []

    def _aggregate_daily_data(self, entries: List[Dict[str, Any]]) -> Dict[str, Any]:
        """Агрегує дані з усіх записів за день в один сумарний запис"""
        return aggregate_daily_entries(entries, self.field_map)

    def _create_summary_properties(self, aggregated_data: Dict[str, Any], original_date: datetime) -> Dict[str, Any]:
        """Створює properties для сумарного запису"""
        fm = self.field_map
        pb = NotionPropertiesBuilder(fm)

        date_str = original_date.strftime("%d.%м")
        entry_count = aggregated_data.get("entry_count", 0)
        title_text = f"📊 Самарі дня {date_str} ({entry_count} записів)"

        pb.title(title_text).date(original_date)

        try:
            summary = self._generate_daily_summary(aggregated_data, original_date, entry_count)
        except Exception as e:
            print(f"[NotionClient] ⚠️ Помилка генерації XML-самарі: {e}")
            summary = {}

        mood_summary_text = (summary.get("mood_summary") or "").strip()
        notes_summary_text = (summary.get("notes") or "").strip()

        # Видалено: mood_text (поле прибрано)
        if notes_summary_text and fm.get("quick_notes"):
            pb.rich_text_if("quick_notes", notes_summary_text[:1950])

        productivities = aggregated_data.get("productivities", [])
        if productivities and fm.get("productivity_score"):
            prod_values = {"Висока": 3, "Середня": 2, "Низька": 1}
            avg_productivity = average_select(productivities, prod_values) or "Середня"
            pb.select_if("productivity_score", avg_productivity)

        categories = list(aggregated_data.get("categories", set()))
        if categories and fm.get("physical_activity"):
            pb.multi_select_if("physical_activity", categories)

        if fm.get("quick_notes"):
            daily_analysis = self._create_daily_personal_summary(aggregated_data, original_date, entry_count)
            if daily_analysis:
                pb.rich_text_if("quick_notes", daily_analysis[:1950])

        water_total = aggregated_data.get("water_total", 0)
        if water_total > 0 and fm.get("water_liters"):
            pb.number_if("water_liters", round(water_total, 2))

        day_scores = aggregated_data.get("day_scores", [])
        if day_scores and fm.get("day_score"):
            day_map = {"Відмінно": 4, "Добре": 3, "Нормально": 2, "Погано": 1}
            avg_day = average_select(day_scores, day_map)
            if avg_day:
                pb.select_if("day_score", avg_day)

        sleep_qualities = aggregated_data.get("sleep_qualities", [])
        if sleep_qualities and fm.get("sleep_quality"):
            sleep_map = {"Відмінна": 4, "Добра": 3, "Середня": 2, "Погана": 1}
            avg_sleep = average_select(sleep_qualities, sleep_map)
            if avg_sleep:
                pb.select_if("sleep_quality", avg_sleep)

        energy_levels = aggregated_data.get("energy_levels", [])
        if energy_levels and fm.get("energy_level"):
            energy_map = {"Високий": 3, "Середній": 2, "Низький": 1}
            avg_energy = average_select(energy_levels, energy_map)
            if avg_energy:
                pb.select_if("energy_level", avg_energy)

        stress_levels = aggregated_data.get("stress_levels", [])
        if stress_levels and fm.get("stress_level"):
            stress_map = {"Низький": 1, "Середній": 2, "Високий": 3}
            avg_stress = average_select(stress_levels, stress_map)
            if avg_stress:
                pb.select_if("stress_level", avg_stress)

        if fm.get("is_summary"):
            pb.checkbox("is_summary", True)
        # Видалено: entry_count (поле прибрано)

        return pb.build()

    def _create_personal_entry_description(self, result: AnalysisResult, message_date: Optional[datetime] = None) -> str:
        """Створює персональний опис від 1-ї особи (скорочений, XML)."""
        try:
            current_time = message_date or datetime.now(timezone.utc)
            hour = current_time.hour
            if 5 <= hour < 12:
                time_context = "ранок"
            elif 12 <= hour < 17:
                time_context = "день"
            elif 17 <= hour < 22:
                time_context = "вечір"
            else:
                time_context = "ніч"

            xml_prompt = personal_entry_xml(
                time_context,
                current_time,
                result.text,
                result.mood,
                result.productivity,
                result.water_liters or 0,
                result.categories or [],
            )
            from analysis import client
            from config import settings
            chat = client.chat.completions.create(
                model=settings.groq_chat_model,
                messages=[
                    {"role": "system", "content": """
<task>
<objective>Створи валідний XML-вихід згідно наданої схеми</objective>
<language>Українська</language>
<output_format>Точний XML без додаткових коментарів</output_format>
<validation>Перевір синтаксис XML перед виводом</validation>
</task>
"""},
                    {"role": "user", "content": xml_prompt},
                ],
                temperature=0.5,
                max_tokens=600,
            )
            raw = chat.choices[0].message.content.strip()
            start = raw.find("<output>")
            end = raw.rfind("</output>")
            if start != -1 and end != -1:
                raw = raw[start:end+9]
            try:
                root = ET.fromstring(raw)
                desc = (root.findtext('personal_description') or '').strip()
                desc = self._strip_tags_and_collapse(desc)
                return self._trim_for_notion(desc, char_limit=300, max_lines=5)
            except Exception:
                base = result.text.strip()
                fallback = f"{time_context.capitalize()} {base}. Почувався {result.mood}. Працював: {result.productivity}. Зафіксував стан і зробив корисні висновки."
                return self._trim_for_notion(self._strip_tags_and_collapse(fallback), char_limit=300, max_lines=5)
        except Exception as e:
            print(f"[NotionClient] ⚠️ Помилка створення опису: {e}")
            return result.text[:500]

    def _create_unique_mood_description(self, result: AnalysisResult) -> str:
        """Створює унікальний опис настрою якщо він був згаданий в тексті"""
        try:
            text_lower = result.text.lower()
            
            # Шукаємо прямі згадки настрою в тексті
            if 'відчуваю себе' in text_lower:
                # Витягуємо що йде після "відчуваю себе"
                parts = text_lower.split('відчуваю себе')
                if len(parts) > 1:
                    mood_part = parts[1].split('.')[0].split(',')[0].strip()[:50]
                    return f"Відчуваю себе {mood_part}"
            
            elif 'настрій' in text_lower:
                # Витягуємо контекст навколо слова "настрій"
                if 'настрій гарний' in text_lower or 'гарний настрій' in text_lower:
                    return "Настрій гарний сьогодні"
                elif 'настрій добрий' in text_lower:
                    return "Настрій добрий"
                elif 'настрій відмінний' in text_lower:
                    return "Настрій відмінний"
                else:
                    return "Фіксую свій настрій"
            
            elif any(word in text_lower for word in ['радий', 'радію']):
                return "Відчуваю радість"
            elif any(word in text_lower for word in ['втомився', 'втомлений']):
                return "Відчуваю втому"
            elif any(word in text_lower for word in ['енергійний', 'енергії']):
                return "Маю енергію та бадьорість"
            elif 'добре' in text_lower and any(word in text_lower for word in ['себе', 'почуваюся']):
                return "Почуваюся добре"
            
            # Якщо настрій не згадано явно - повертаємо пусто
            return ""
            
        except Exception as e:
            print(f"[NotionClient] ⚠️ Помилка створення опису настрою: {e}")
            return ""

    def _create_daily_personal_summary(self, aggregated_data: Dict[str, Any], date: datetime, entry_count: int) -> str:
        """Створює персональний аналіз цілого дня від 1-ї особи"""
        try:
            mood_texts = aggregated_data.get("mood_texts", [])
            productivities = aggregated_data.get("productivities", [])
            water_total = aggregated_data.get("water_total", 0)
            day_scores = aggregated_data.get("day_scores", [])
            energy_levels = aggregated_data.get("energy_levels", [])

            day_context = ""
            if mood_texts:
                day_context += f"Твої описи дня: {' | '.join(mood_texts[:3])}\n"
            if productivities:
                day_context += f"Продуктивність: {', '.join(productivities)}\n"
            if water_total > 0:
                day_context += f"Випив {water_total}л води\n"
            if day_scores:
                day_context += f"Оцінки дня: {', '.join(day_scores)}\n"
            if energy_levels:
                day_context += f"Енергія: {', '.join(energy_levels)}\n"

            prompt = daily_personal_analysis_prompt(date, entry_count, day_context)

            from analysis import client
            from config import settings
            chat = client.chat.completions.create(
                model=settings.groq_chat_model,
                messages=[
                    {"role": "system", "content": """
<role>
<identity>Особистий помічник-аналітик дня</identity>
<perspective>Пиши від 1-ї особи, як сама людина підсумовує день</perspective>
<tone>Емпатичний, точний, рефлексивний</tone>
</role>

<analysis_approach>
<focus>Виділи ключові моменти, досягнення, виклики</focus>
<emotional_intelligence>Відчуй та передай емоційний стан дня</emotional_intelligence>
<pattern_recognition>Помічай тенденції та закономірності</pattern_recognition>
</analysis_approach>

<output_style>
<voice>Природний внутрішній монолог</voice>
<structure>Логічний потік думок</structure>
<language>Українська, особистий стиль</language>
</output_style>
"""},
                    {"role": "user", "content": prompt},
                ],
                temperature=0.3,
                max_tokens=600,
            )

            analysis = chat.choices[0].message.content.strip().strip('"').strip("'")
            return analysis[:400]
        except Exception as e:
            print(f"[NotionClient] ⚠️ Не вдалося створити персональний аналіз дня: {e}")
            return f"Аналіз {entry_count} записів за {date.strftime('%d.%m.%Y')}. Інформація про настрій та активності дня."

    def _create_daily_mood_summary(self, mood_texts: List[str], entry_count: int) -> str:
        """Створює самарний опис настроїв дня"""
        try:
            if not mood_texts:
                return ""
            all_moods = "\n".join(mood_texts)
            prompt = mood_summary_prompt(entry_count, all_moods)

            from analysis import client
            from config import settings
            chat = client.chat.completions.create(
                model=settings.groq_chat_model,
                messages=[
                    {"role": "system", "content": """
<role>
<identity>Емоційний аналітик настроїв</identity>
<perspective>Від 1-ї особи - як людина осмислює свої емоції</perspective>
<approach>Точний та емпатичний</approach>
</role>

<mood_analysis>
<emotional_awareness>Розпізнавай тонкі нюанси емоційних станів</emotional_awareness>
<pattern_detection>Помічай зміни настрою протягом дня</pattern_detection>
<summary_creation>Створюй цільний емоційний портрет дня</summary_creation>
</mood_analysis>

<output_requirements>
<voice>Внутрішній голос людини що рефлексує</voice>
<accuracy>Точність емоційних описів</accuracy>
<language>Українська, природна мова емоцій</language>
</output_requirements>
"""},
                    {"role": "user", "content": prompt},
                ],
                temperature=0.3,
                max_tokens=600,
            )
            mood_summary = chat.choices[0].message.content.strip().strip('"').strip("'")
            return mood_summary[:200]
        except Exception as e:
            print(f"[NotionClient] ⚠️ Не вдалося створити самарний опис настроїв: {e}")
            return " | ".join(mood_texts[:2]) if mood_texts else ""

    def _create_smart_tips_summary(self, tips: List[str], entry_count: int) -> str:
        """Створює розумний самарі порад з аналізом та категоризацією"""
        if not tips:
            return ""
        try:
            all_tips_text = "\n".join(tips)
            prompt = smart_tips_prompt(entry_count, all_tips_text)

            from analysis import client
            from config import settings
            chat = client.chat.completions.create(
                model=settings.groq_chat_model,
                messages=[
                    {"role": "system", "content": """
<expertise>
<role>Досвідчений лайф-коуч та ментор</role>
<specialization>Особистий розвиток та життєві стратегії</specialization>
<approach>Практичні, діючі поради</approach>
</expertise>

<advice_synthesis>
<structure>Організуй поради логічно та систематично</structure>
<uniqueness>Уникай повторів, комбінуй схожі ідеї</uniqueness>
<prioritization>Виділяй найважливіше та найактуальніше</prioritization>
<actionability>Роби поради конкретними та виконуваними</actionability>
</advice_synthesis>

<output_style>
<tone>Підтримуючий, але прямий</tone>
<clarity>Ясність та зрозумілість</clarity>
<language>Українська, професійна але доступна</language>
</output_style>
"""},
                    {"role": "user", "content": prompt},
                ],
                temperature=0.3,
                max_tokens=800,
            )
            smart_summary = chat.choices[0].message.content.strip()
            header = f"📊 Аналіз {entry_count} записів за день\n\n"
            return header + smart_summary
        except Exception as e:
            print(f"[NotionClient] ⚠️ Не вдалося створити розумний самарі порад: {e}")
            unique_tips: List[str] = []
            seen = set()
            for tip in tips:
                clean_tip = tip.replace("Бро, ось що я б зробив на твоєму місці:", "").replace("• ", "").strip()
                if clean_tip and clean_tip not in seen and len(clean_tip) > 10:
                    seen.add(clean_tip)
                    unique_tips.append(clean_tip)
            if unique_tips:
                summary = f"📋 Поради дня ({len(unique_tips)} унікальних):\n\n"
                for i, tip in enumerate(unique_tips[:8], 1):
                    summary += f"{i}. {tip}\n"
                return summary
            return f"📝 Проаналізовано {entry_count} записів дня."

    def _delete_summary_record(self, summary_id: str) -> bool:
        """Видаляє (архівує) сумарний запис"""
        try:
            response = self.api.patch(
                f"/pages/{summary_id}",
                {"archived": True},
                timeout=30,
            )
            return response.status_code in (200, 201)
        except Exception as e:
            print(f"[NotionClient] ❌ Помилка видалення самарі: {e}")
            return False

    def _post_page_comment(self, page_id: str, text: str) -> Optional[str]:
        """Додає коментар до сторінки (Notion comments). Повертає id коментаря або None."""
        try:
            if not text or not page_id:
                return None
            payload = {
                "parent": {"page_id": page_id},
                "rich_text": [{"type": "text", "text": {"content": text[:1800]}}],
            }
            resp = self.api.post("/comments", payload, timeout=20)
            if resp.status_code in (200, 201):
                return resp.json().get("id")
        except Exception as e:
            print(f"[NotionClient] ⚠️ Не вдалося додати коментар: {e}")
        return None

    def _find_summary_record(self, database_id: str, target_date: datetime) -> Optional[str]:
        """Шукає існуючий сумарний запис за дату"""
        try:
            if not database_id:
                return None
                
            date_prop = self.field_map.get("date", "Дата")
            date_str = target_date.astimezone(timezone.utc).date().isoformat()
            
            payload = {
                "filter": {
                    "and": [
                        {
                            "property": date_prop,
                            "date": {"equals": date_str}
                        },
                        {
                            "property": self.field_map.get("is_summary", "Самарі дня"),
                            "checkbox": {"equals": True}
                        }
                    ]
                },
                "page_size": 1
            }
            
            resp = self.api.post(
                f"/databases/{database_id}/query",
                payload,
                timeout=30,
            )
            
            if resp.status_code in (200, 201):
                data = resp.json()
                results = data.get("results", [])
                if results:
                    return results[0].get("id")
            else:
                print(f"[NotionClient] ❌ Query summary HTTP {resp.status_code}: {resp.text}")
            return None
            
        except Exception as e:
            print(f"[NotionClient] ❌ Помилка пошуку сумарного запису: {e}")
            return None

    def create_or_update_daily_summary(self, database_id: str, target_date: datetime) -> Optional[str]:
        """Створює або оновлює самарі як ДОЧІРНЮ сторінку всередині щоденної сторінки (за датою).

        Раніше самарі створювалось як окремий рядок у базі з прапорцем "Самарі дня". 
        Тепер ми шукаємо основну сторінку дня і створюємо під нею child page з блоками підсумку.
        """
        try:
            # Виконуємо створення/оновлення лише після 20:00 за Києвом
            kyiv = ZoneInfo("Europe/Kyiv")
            now_k = datetime.now(timezone.utc).astimezone(kyiv)
            if now_k.date() != target_date.astimezone(kyiv).date() or now_k.hour < 20:
                return None

            # Знаходимо основну сторінку дня (рядок бази з цією датою)
            parent_page_id = self.find_record_by_date(database_id, target_date)
            if not parent_page_id:
                print(f"[NotionClient] ℹ️ Не знайдено сторінку дня за {target_date.strftime('%d.%m.%Y')}")
                return None

            # Отримуємо всі записи за день (окрім сумарних)
            daily_entries = self._get_daily_entries(database_id, target_date)
            if not daily_entries:
                print(f"[NotionClient] ℹ️ Немає записів за {target_date.strftime('%d.%m.%Y')} для створення самарі")
                return None

            # Агрегуємо дані і готуємо тексти
            aggregated = self._aggregate_daily_data(daily_entries)
            entry_count = aggregated.get("entry_count", 0)

            date_str = target_date.strftime("%d.%m")
            title_text = f"📊 Самарі дня {date_str} ({entry_count} записів)"

            summary = {}
            try:
                summary = self._generate_daily_summary(aggregated, target_date, entry_count)
            except Exception as e:
                print(f"[NotionClient] ⚠️ Помилка генерації XML-самарі: {e}")
                summary = {}

            mood_summary_text = (summary.get("mood_summary") or "").strip()
            notes_summary_text = (summary.get("notes") or "").strip()

            # Формуємо блоки для дочірньої сторінки
            from notion.blocks import build_paragraph, build_heading
            children_blocks = []
            children_blocks.append(build_heading("Підсумок дня", level=2))
            stats_lines = []
            try:
                water_total = aggregated.get("water_total")
                if water_total:
                    stats_lines.append(f"💧 Вода: {round(water_total, 2)} л")
                avg_prod = aggregated.get("avg_productivity_label")
                if avg_prod:
                    stats_lines.append(f"⚡ Ефективність: {avg_prod}")
            except Exception:
                pass
            if stats_lines:
                children_blocks.append(build_paragraph(" | ".join(stats_lines)))
            if mood_summary_text:
                children_blocks.append(build_heading("Настрій", level=3))
                children_blocks.append(build_paragraph(mood_summary_text))
            if notes_summary_text:
                children_blocks.append(build_heading("Нотатки", level=3))
                children_blocks.append(build_paragraph(notes_summary_text))

            # Текст для коментаря під сторінкою дня
            comment_parts = [title_text]
            if stats_lines:
                comment_parts.append(" | ".join(stats_lines))
            if mood_summary_text:
                comment_parts.append(f"Настрій: {mood_summary_text}")
            if notes_summary_text:
                comment_parts.append(f"Нотатки: {notes_summary_text}")
            comment_text = "\n\n".join([p for p in comment_parts if p])

            # Перевіряємо, чи існує вже child page з таким заголовком
            try:
                existing_child_id: Optional[str] = None
                resp_children = self.api.get(f"/blocks/{parent_page_id}/children?page_size=50", timeout=20)
                if resp_children.status_code == 200:
                    try:
                        results = resp_children.json().get("results", [])
                        for blk in results:
                            if blk.get("type") == "child_page":
                                title = (blk.get("child_page") or {}).get("title") or ""
                                if title.startswith("📊 Самарі дня"):
                                    existing_child_id = blk.get("id")
                                    break
                    except Exception:
                        existing_child_id = None
                # Якщо знайшли — просто додаємо нові блоки всередину
                if existing_child_id:
                    from notion.blocks import append_blocks
                    append_blocks(self.api_base_url, existing_child_id, self._headers(), children_blocks)
                    print(f"[NotionClient] ✅ Оновлено самарі як child page: {existing_child_id}")
                    # Додамо короткий самарі також у коментар до сторінки дня
                    self._post_page_comment(parent_page_id, comment_text)
                    return existing_child_id
            except Exception:
                pass

            # Створюємо нову дочірню сторінку під сторінкою дня
            payload = {
                "parent": {"type": "page_id", "page_id": parent_page_id},
                "properties": {"title": [{"type": "text", "text": {"content": title_text}}]},
                "children": children_blocks,
            }
            response = self.api.post("/pages", payload, timeout=30)
            if response.status_code in (200, 201):
                data = response.json()
                summary_id = data.get("id", "")
                print(f"[NotionClient] ✅ Створено самарі (child page) за {target_date.strftime('%d.%m.%Y')}: {summary_id}")
                # Додаємо також коментар з підсумком під сторінкою дня
                self._post_page_comment(parent_page_id, comment_text)
                return summary_id
            else:
                print(f"[NotionClient] ❌ Помилка створення child page самарі HTTP {response.status_code}: {response.text}")
                return None
        except Exception as e:
            print(f"[NotionClient] ❌ Помилка створення/оновлення самарі: {e}")
            return None

    def _build_daily_summary_xml_prompt(self, aggregated_data: Dict[str, Any], date: datetime, entry_count: int) -> str:
        """Будує XML-промпт для єдиного запиту ШІ (самарі дня)."""
        return daily_summary_xml(aggregated_data, date, entry_count)

    def _generate_daily_summary(self, aggregated_data: Dict[str, Any], date: datetime, entry_count: int) -> Dict[str, str]:
        """Викликає ШІ один раз з XML-промптом і повертає словник з notes та mood_summary."""
        from analysis import client
        from config import settings

        prompt_xml = self._build_daily_summary_xml_prompt(aggregated_data, date, entry_count)

        chat = client.chat.completions.create(
            model=settings.groq_chat_model,
            messages=[
                {"role": "system", "content": """
<task>
<objective>Створи валідний XML-вихід згідно наданої схеми</objective>
<language>Українська мова</language>
<format>Строгий XML синтаксис</format>
<quality>Перевір валідність XML перед виводом</quality>
</task>

<output_requirements>
<structure>Дотримуйся точної схеми XML</structure>
<content>Змістовний та релевантний контент</content>
<validation>Без синтаксичних помилок</validation>
</output_requirements>
"""},
                {"role": "user", "content": prompt_xml},
            ],
            temperature=0.4,
            max_tokens=1200,
        )

        raw = chat.choices[0].message.content.strip()

        # Очікуємо, що модель поверне <output>...</output>
        try:
            # Інколи моделі додають пояснення; вирізаємо центральний <output>...
            start = raw.find("<output>")
            end = raw.rfind("</output>")
            if start != -1 and end != -1:
                raw = raw[start:end+9]

            root = ET.fromstring(raw)
            notes_text = (root.findtext('notes_long') or '').strip()
            mood_text = (root.findtext('mood_summary') or '').strip()
            tips_text = (root.findtext('tips_structured') or '').strip()

            # Об'єднуємо notes_long + tips_structured в один великий блок для Notion "Нотатки"
            combined_notes = self._strip_tags_and_collapse(notes_text)
            tips_clean = self._strip_tags_and_collapse(tips_text)
            if tips_clean:
                combined_notes = (combined_notes + "\n\n" if combined_notes else "") + tips_clean

            # Жорсткі ліміти для Notion
            combined_notes = self._trim_for_notion(combined_notes, char_limit=800, max_lines=12)
            mood_text = self._trim_for_notion(mood_text, char_limit=300, max_lines=5)

            return {"notes": combined_notes, "mood_summary": mood_text}
        except Exception as e:
            print(f"[NotionClient] ⚠️ Не вдалося розпарсити XML-відповідь: {e}\nRAW=\n{raw}")
            # Фолбек: короткий опис дня
            daily_analysis = self._create_daily_personal_summary(aggregated_data, date, entry_count)
            return {"notes": daily_analysis, "mood_summary": ''}

    def _strip_tags_and_collapse(self, html: str) -> str:
        return strip_tags_and_collapse(html)

    def _trim_for_notion(self, text: str, char_limit: int = 800, max_lines: int = 12) -> str:
        return trim_for_notion(text, char_limit=char_limit, max_lines=max_lines)

    def _polish_entry_line(self, transcript_text: str) -> str:
        return polish_entry_line(transcript_text)

    def _polish_entry_bullet(self, transcript_text: str) -> str:
        return polish_entry_bullet(transcript_text)

    def _compose_entry_short_summary(self, transcript_text: str, mood_score: int | None, tags: List[str] | None, metrics: Dict[str, Any] | None) -> str:
        return compose_entry_short_summary(transcript_text, mood_score, tags, metrics)

    def _classify_mutable_selects(self, transcript_text: str) -> Dict[str, Optional[str]]:
        return classify_mutable_selects(transcript_text)

    def save_from_instruction(self, instruction: Dict[str, Any]) -> str:
        """Зберігає запис у Notion, отриманий з гібридної JSON-інструкції.
        Проста адаптація до існуючої моделі NotionClient через AnalysisResult.
        """
        try:
            target_date_str = instruction.get("target_date") or datetime.now(timezone.utc).date().isoformat()
            kyiv = ZoneInfo("Europe/Kyiv")
            # Полудень для нейтрального часу
            target_dt = datetime.fromisoformat(f"{target_date_str}T12:00:00").replace(tzinfo=kyiv)

            moods = instruction.get("moods", []) or []
            mood_label = (moods[0].get("label") if isinstance(moods[0], dict) else None) if moods else None
            mood_label = (mood_label or "neutral").lower()

            prod_val = 5
            try:
                prod_val = int(instruction.get("productivity_score", {}).get("value", 5))
            except Exception:
                prod_val = 5
            productivity = "high" if prod_val >= 7 else ("medium" if prod_val >= 4 else "low")

            tips = instruction.get("recommendations", []) or []
            categories = [c.get("name", "other") for c in instruction.get("categories", []) if isinstance(c, dict)] or ["other"]

            text = instruction.get("raw_transcript") or instruction.get("short_summary") or ""
            mood_text = instruction.get("short_summary") or None

            # Якщо є структурні інструкції для Notion — застосуємо їх (upsert, blocks, child entries)
            ni = instruction.get("notion_instructions") or {}
            if ni:
                return self._apply_structured_instructions(ni, target_dt, instruction)

            result = AnalysisResult(
                text=text,
                mood=mood_label,
                productivity=productivity,
                tips=tips,
                categories=categories,
                mood_text=mood_text,
            )
            return self.save_entry(result, target_dt)
        except Exception as e:
            print(f"[NotionClient] ❌ Не вдалося зберегти з інструкції: {e}")
            return ""

    # ====== Structured Notion instruction application ======
    def _resolve_db_by_name_or_default(self, name: str | None) -> str:
        if name:
            found = self.find_database_by_name(name)
            if found:
                return found
        return self._ensure_database(self.default_database_id)

    def _map_instruction_properties(self, instr_props: Dict[str, Any], target_dt: datetime) -> Dict[str, Any]:
        from notion.props import map_instruction_properties
        return map_instruction_properties(instr_props, target_dt, self.field_map)

    def _append_plain_blocks(self, page_id: str, blocks: List[Dict[str, Any]]) -> None:
        if not blocks:
            return
        from notion.blocks import build_paragraph, build_heading, build_bulleted_items, append_blocks
        children: List[Dict[str, Any]] = []
        for b in blocks:
            btype = b.get("type")
            if btype == "paragraph":
                children.append(build_paragraph(str(b.get("text", ""))))
            elif btype == "heading_3":
                children.append(build_heading(str(b.get("text", "")), level=3))
            elif btype == "bulleted_list":
                items = b.get("items", [])
                children.extend(build_bulleted_items([str(it) for it in items]))
        if not children:
            return
        append_blocks(self.api_base_url, page_id, self._headers(), children)

    def _apply_structured_instructions(self, ni: Dict[str, Any], target_dt: datetime, root_instruction: Dict[str, Any]) -> str:
        # Resolve database by name
        db_name = ni.get("target_database")
        database_id = self._resolve_db_by_name_or_default(db_name)
        if not database_id:
            database_id = self._ensure_database(self.default_database_id)
        if not database_id:
            raise RuntimeError("Не знайдено базу для запису")
        # Гарантуємо наявність потрібних полів
        self._ensure_db_properties(database_id)

        upsert = ni.get("upsert") or {}
        update_rules = ni.get("update_rules") or {}
        search_by = upsert.get("search_by", "date")
        page_title = upsert.get("page_title") or target_dt.strftime("%Y-%m-%d")
        instr_props = upsert.get("properties") or {}

        # Prepare Notion properties according to our schema
        props = self._map_instruction_properties(instr_props, target_dt)
        # Enrich with mutable selects from transcript
        try:
            cls = self._classify_mutable_selects(root_instruction.get("raw_transcript") or "")
            if cls.get("sleep_quality") and self.field_map.get("sleep_quality"):
                props[self.field_map["sleep_quality"]] = {"select": {"name": cls["sleep_quality"]}}
            if cls.get("energy_level") and self.field_map.get("energy_level"):
                props[self.field_map["energy_level"]] = {"select": {"name": cls["energy_level"]}}
            if cls.get("stress_level") and self.field_map.get("stress_level"):
                props[self.field_map["stress_level"]] = {"select": {"name": cls["stress_level"]}}
            if cls.get("day_score") and self.field_map.get("day_score"):
                props[self.field_map["day_score"]] = {"select": {"name": cls["day_score"]}}
        except Exception:
            pass
        
        # Enrich with structured data from hybrid analysis
        smart_notes_text = None
        try:
            structured = root_instruction.get("structured_data") or {}
            if structured.get("physical_activity_level") and self.field_map.get("physical_activity"):
                props[self.field_map["physical_activity"]] = {"multi_select": [{"name": structured["physical_activity_level"]}]}
            if structured.get("productivity_score") and self.field_map.get("productivity_score"):
                props[self.field_map["productivity_score"]] = {"select": {"name": structured["productivity_score"]}}
            
            # Extract smart notes for later accumulation processing
            smart_notes_text = structured.get("smart_notes")
                    
        except Exception:
            pass
        # Merge numeric metrics like water liters (will be handled later for accumulation)
        try:
            root_metrics = root_instruction.get("numeric_metrics") or {}
            # Store water, steps, sleep for later processing (we need to know if page exists first)
            new_water_amount = None
            if self.field_map.get("water_liters") and (root_metrics.get("water_liters") is not None):
                new_water_amount = float(root_metrics.get("water_liters"))
            
            new_steps_count = None
            if self.field_map.get("steps_count") and (root_metrics.get("steps_count") is not None):
                new_steps_count = int(root_metrics.get("steps_count"))
                
            new_sleep_hours = None
            if self.field_map.get("sleep_hours") and (root_metrics.get("sleep_hours") is not None):
                new_sleep_hours = float(root_metrics.get("sleep_hours"))
            # NOTE: Fallback hints больше не добавляются в quick_notes
            # quick_notes должны содержать только чистые заметки пользователя
            # sleep_hours и steps_count сохраняются в отдельные поля
        except Exception:
            pass
        # Title
        props["Назва"] = {"title": [{"text": {"content": page_title[:200]}}]}

        page_id: Optional[str] = None
        if search_by == "date":
            page_id = self.find_record_by_date(database_id, target_dt)

        # Create or update
        try:
            created_new = False
            if page_id:
                # Handle accumulation for existing pages
                if 'existing' not in locals():
                    existing = self._get_page_properties(page_id)
                
                # Water accumulation
                if new_water_amount is not None and self.field_map.get("water_liters"):
                    try:
                        existing_water_prop = existing.get(self.field_map["water_liters"], {})
                        existing_water = 0.0
                        if existing_water_prop.get("number") is not None:
                            existing_water = float(existing_water_prop["number"])
                        # Accumulate water: existing + new
                        props[self.field_map["water_liters"]] = {"number": existing_water + new_water_amount}
                    except Exception:
                        # If can't get existing, just set new value
                        props[self.field_map["water_liters"]] = {"number": new_water_amount}
                
                # Steps accumulation  
                if new_steps_count is not None and self.field_map.get("steps_count"):
                    try:
                        existing_steps_prop = existing.get(self.field_map["steps_count"], {})
                        existing_steps = 0
                        if existing_steps_prop.get("number") is not None:
                            existing_steps = int(existing_steps_prop["number"])
                        # Accumulate steps: existing + new
                        props[self.field_map["steps_count"]] = {"number": existing_steps + new_steps_count}
                    except Exception:
                        # If can't get existing, just set new value
                        props[self.field_map["steps_count"]] = {"number": new_steps_count}
                
                # Sleep hours accumulation
                if new_sleep_hours is not None and self.field_map.get("sleep_hours"):
                    try:
                        existing_sleep_prop = existing.get(self.field_map["sleep_hours"], {})
                        existing_sleep = 0.0
                        if existing_sleep_prop.get("number") is not None:
                            existing_sleep = float(existing_sleep_prop["number"])
                        # Accumulate sleep: existing + new
                        props[self.field_map["sleep_hours"]] = {"number": existing_sleep + new_sleep_hours}
                    except Exception:
                        # If can't get existing, just set new value
                        props[self.field_map["sleep_hours"]] = {"number": new_sleep_hours}
                        

                        
                # Quick notes accumulation - append new smart notes to existing
                if smart_notes_text and self.field_map.get("quick_notes"):
                    try:
                        existing_notes_prop = existing.get(self.field_map["quick_notes"], {})
                        existing_notes = ""
                        if existing_notes_prop.get("rich_text"):
                            existing_notes = "".join([t.get("plain_text", "") for t in existing_notes_prop["rich_text"]])
                        
                        # Append new notes with separator
                        if existing_notes.strip():
                            combined_notes = f"{existing_notes.strip()}\n\n{smart_notes_text}".strip()
                        else:
                            combined_notes = smart_notes_text
                            
                        # Limit to Notion's text limit
                        props[self.field_map["quick_notes"]] = {"rich_text": [{"text": {"content": combined_notes[:1900]}}]}
                    except Exception:
                        # If can't get existing, just set new value
                        props[self.field_map["quick_notes"]] = {"rich_text": [{"text": {"content": smart_notes_text[:1900]}}]}
                
                # Merge summary rule: append/prepend/replace
                if self.field_map.get("notes") and update_rules.get("summary") in ("append", "prepend") and props.get(self.field_map["notes"]):
                    if 'existing' not in locals():  # Only fetch if not already fetched above
                        existing = self._get_page_properties(page_id)
                    old_text = ""
                    notes_prop = existing.get(self.field_map["notes"], {})
                    if isinstance(notes_prop, dict) and notes_prop.get("rich_text"):
                        old_text = "".join([t.get("plain_text", "") for t in notes_prop["rich_text"]])
                    new_text = props[self.field_map["notes"]]["rich_text"][0]["text"]["content"]
                    if update_rules.get("summary") == "append":
                        merged = (old_text + "\n\n" + new_text).strip()
                    else:
                        merged = (new_text + "\n\n" + old_text).strip()
                    props[self.field_map["notes"]]["rich_text"][0]["text"]["content"] = self._trim_for_notion(merged, 800, 12)

                self.api.patch(
                    f"/pages/{page_id}",
                    {"properties": props},
                    timeout=30,
                )
            else:
                # Handle numeric fields for new pages - just set the values directly
                if new_water_amount is not None and self.field_map.get("water_liters"):
                    props[self.field_map["water_liters"]] = {"number": new_water_amount}
                if new_steps_count is not None and self.field_map.get("steps_count"):
                    props[self.field_map["steps_count"]] = {"number": new_steps_count}
                if new_sleep_hours is not None and self.field_map.get("sleep_hours"):
                    props[self.field_map["sleep_hours"]] = {"number": new_sleep_hours}
                    
                # Handle smart notes for new pages
                if smart_notes_text and self.field_map.get("quick_notes"):
                    props[self.field_map["quick_notes"]] = {"rich_text": [{"text": {"content": smart_notes_text[:1900]}}]}
                
                payload = {"parent": {"database_id": database_id}, "properties": props}
                resp = self.api.post(
                    "/pages",
                    payload,
                    timeout=30,
                )
                if resp.status_code in (200, 201):
                    page_id = resp.json().get("id")
                    created_new = True
                if not page_id:
                    raise RuntimeError("Не вдалося створити/оновити сторінку")
        except Exception as e:
            raise RuntimeError(f"Помилка upsert сторінки: {e}")

        # Build blocks
        blocks: List[Dict[str, Any]] = []

        # Gather common values
        moods = root_instruction.get("moods") or []
        mood_score = None
        try:
            if moods and isinstance(moods[0], dict):
                mood_score = int(moods[0].get("score"))
        except Exception:
            mood_score = None
        sleep_hours = None
        try:
            nm = root_instruction.get("numeric_metrics") or {}
            sh = nm.get("sleep_hours")
            if sh is not None:
                sleep_hours = float(sh)
        except Exception:
            sleep_hours = None
        prod_label = "середня"
        try:
            pv = int(root_instruction.get("productivity_score", {}).get("value", 5))
            prod_label = "висока" if pv >= 7 else ("середня" if pv >= 4 else "низька")
        except Exception:
            pass
        tags = root_instruction.get("tags") or []
        nm = root_instruction.get("numeric_metrics") or {}
        water_val = nm.get("water_liters")

        # Time for this entry
        entry_time = None
        try:
            src = root_instruction.get("source", {})
            ra = src.get("received_at")
            if ra:
                dt_utc = datetime.fromisoformat(ra.replace("Z", "+00:00"))
                if dt_utc.tzinfo is None:
                    dt_utc = dt_utc.replace(tzinfo=timezone.utc)
                entry_time = dt_utc.astimezone(ZoneInfo("Europe/Kyiv")).strftime("%H:%M")
        except Exception:
            entry_time = None
        time_text = entry_time or "00:00"

        # Build bullet from candidate text
        def _choose_candidate() -> str:
            # 1) віддаємо перевагу повному транскрипту
            rt = (root_instruction.get("raw_transcript") or "").strip()
            if len(rt) >= 10:
                return rt
            # 2) якщо транскрипт короткий – беремо key_events (1–2 події)
            evs = root_instruction.get("key_events") or []
            if evs and isinstance(evs[0], dict):
                parts = []
                for e in evs[:2]:
                    if isinstance(e, dict) and e.get("text"):
                        parts.append(str(e.get("text")).strip())
                cand = ". ".join([p for p in parts if p])
                if len(cand) >= 5:
                    return cand
            # 3) фолбек — короткий summary
            ss = (root_instruction.get("short_summary") or "").strip()
            if len(ss) >= 3:
                return ss
            return ""
        cand_text = _choose_candidate()
        # If this entry is primarily about water, and we already updated water property, skip bullet
        skip_bullet = False
        if water_val is not None:
            low = cand_text.lower()
            water_keywords = ["випив", "вода", "літр", "л ", " л."]
            if any(k in low for k in water_keywords):
                other_keys = ["крок", "біг", "робот", "зустріч", "сон", "прокин", "пробіж", "магазин", "їсти", "поїв"]
                if not any(k in low for k in other_keys) and len(cand_text) < 120:
                    skip_bullet = True
        polished = self._polish_entry_bullet(cand_text) if cand_text else ""
        if not polished or len(polished) < 3:
            polished = cand_text
        if not polished or len(polished) < 3:
            polished = "Короткий запис без деталей."
        bullet_text = None if skip_bullet else f"{time_text} — {polished}"

        short_summary = (root_instruction.get("short_summary") or "").strip()

        if created_new:
            # Header like in user's mock
            date_line = target_dt.strftime("%Y-%m-%d")
            emoji = ""
            try:
                mlabel = moods[0].get("label") if moods else None
                emoji = {"happy":"😎","excited":"😄","neutral":"😐","sad":"😕","stressed":"😵","anxious":"😬","tired":"😪","angry":"😠","calm":"😌"}.get(mlabel or "", "")
            except Exception:
                emoji = ""
            blocks.append({"type": "heading_2", "text": f"📅 {date_line} {emoji}".strip()})
            if mood_score is not None:
                blocks.append({"type": "paragraph", "text": f"Настрій: {mood_score}/10"})
            if sleep_hours is not None:
                blocks.append({"type": "paragraph", "text": f"Сон: {sleep_hours:g} годин"})
            blocks.append({"type": "paragraph", "text": f"Продуктивність: {prod_label}"})
            if tags:
                blocks.append({"type": "paragraph", "text": f"Теги: {', '.join(tags[:8])}"})
            blocks.append({"type": "paragraph", "text": ""})
            blocks.append({"type": "heading_2", "text": "Щоденник:"})
            if bullet_text:
                # Нотіон приймає лише bulleted_list_item як окремі елементи, тож розкладемо зараз при апенді
                blocks.append({"type": "bulleted_list", "items": [bullet_text]})
        else:
            # Append new diary line only (no trailing short summary)
            if bullet_text:
                blocks.append({"type": "bulleted_list", "items": [bullet_text]})

        # Add instruction append_blocks if provided, otherwise use default blocks
        instruction_blocks = upsert.get("append_blocks") or []
        if instruction_blocks:
            # Use modern hybrid content structure
            self._append_plain_blocks(page_id, instruction_blocks)
        else:
            # Use legacy content structure
            self._append_plain_blocks(page_id, blocks)

        # Create child entries (простий варіант: у тій же базі)
        for entry in upsert.get("create_child_entries") or []:
            try:
                title = entry.get("title") or "Entry"
                child_props_map = {
                    "Назва": {"title": [{"text": {"content": title[:200]}}]},
                    self.field_map.get("date", "Дата"): {"date": {"start": target_dt.astimezone(timezone.utc).date().isoformat()}},
                }
                # Додаткові числові властивості у rich_text (поки що спрощено)
                if self.field_map.get("notes") and entry.get("properties"):
                    child_notes = ", ".join([f"{k}: {v}" for k, v in entry["properties"].items()])
                    child_props_map[self.field_map["notes"]] = {"rich_text": [{"text": {"content": child_notes[:800]}}]}
                r = self.api.post(
                    "/pages",
                    {"parent": {"database_id": database_id}, "properties": child_props_map},
                    timeout=30,
                )
                if r.status_code in (200, 201) and entry.get("content_blocks"):
                    cid = r.json().get("id")
                    self._append_plain_blocks(cid, entry.get("content_blocks") or [])
            except Exception as e:
                print(f"[NotionClient] ⚠️ Не вдалося створити child entry: {e}")

        # Після запису — оновити самарі дня
        try:
            self.create_or_update_daily_summary(database_id, target_dt)
        except Exception as e:
            print(f"[NotionClient] ⚠️ Не вдалося оновити самарі дня: {e}")

        return page_id or ""

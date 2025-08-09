from __future__ import annotations

from dataclasses import asdict
from typing import Dict, List, Any, Optional
import requests
import json
import os
from datetime import datetime, timezone

from config import settings
from analysis import AnalysisResult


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
        
        # Мапа полів для Notion (property names)
        self.field_map = getattr(settings, 'notion_field_map', {
            "date": "Дата",
            "mood_text": "Настрій (опис)", 
            "productivity_score": "Оцінка ефективності",
            "notes": "Нотатки",
            "day_score": "Оцінка дня",
            "sleep_quality": "Якість сну",
            "energy_level": "Рівень енергії", 
            "physical_activity": "Фізична активність",
            "water_liters": "Кількість води (л)",
            "stress_level": "Стрес рівень"
        })
    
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

    def _prepare_notion_properties(self, result: AnalysisResult, message_date: Optional[datetime] = None) -> Dict[str, Any]:
        """Підготовлює properties для Notion API"""
        properties = {}
        
        # Назва (title) - автогенерується з настрою і дати
        date_str = (message_date or datetime.now()).strftime("%d.%m %H:%M")
        title_text = f"{result.mood.title()} - {date_str}"
        properties["Назва"] = {
            "title": [{"text": {"content": title_text}}]
        }
        
        # Дата - використовуємо дату повідомлення або поточну
        date_value = message_date or datetime.now(timezone.utc)
        if self.field_map.get("date"):
            properties[self.field_map["date"]] = {
                "date": {
                    "start": date_value.isoformat()
                }
            }
        
        # Текст настрою — оптимізований mood_text від ШІ, фолбек на сирий текст
        if self.field_map.get("mood_text"):
            mood_content = (result.mood_text or result.text)[:2000]
            properties[self.field_map["mood_text"]] = {
                "rich_text": [{"text": {"content": mood_content}}]
            }
        
        # Продуктивність (select)
        if self.field_map.get("productivity_score"):
            productivity_map = getattr(settings, 'productivity_label_map', {
                "high": "Висока", "medium": "Середня", "low": "Низька"
            })
            productivity_label = productivity_map.get(result.productivity, result.productivity)
            properties[self.field_map["productivity_score"]] = {
                "select": {"name": productivity_label}
            }
        
        # Нотатки (поради) — більш дружні поради
        if self.field_map.get("notes") and result.tips:
            tips_text = "\n".join(f"• {tip}" for tip in result.tips)
            friendly_intro = "Бро, ось що я б зробив на твоєму місці:" if tips_text else ""
            properties[self.field_map["notes"]] = {
                "rich_text": [{"text": {"content": f"{friendly_intro}\n{tips_text}".strip()}}]
            }
        
        # Категорії у фізичну активність (multi-select)
        if self.field_map.get("physical_activity") and result.categories:
            properties[self.field_map["physical_activity"]] = {
                "multi_select": [{"name": cat.title()} for cat in result.categories]
            }
        
        # ДОДАТКОВІ МЕТРИКИ (якщо є в тексті)
        
        # Характеристика дня (summary)
        if result.day_summary and self.field_map.get("day_summary"):
            properties[self.field_map["day_summary"]] = {
                "rich_text": [{"text": {"content": result.day_summary[:2000]}}]
            }
        
        # Оцінка дня
        if result.day_score and self.field_map.get("day_score"):
            properties[self.field_map["day_score"]] = {
                "select": {"name": result.day_score.title()}
            }
        
        # Якість сну
        if result.sleep_quality and self.field_map.get("sleep_quality"):
            properties[self.field_map["sleep_quality"]] = {
                "select": {"name": result.sleep_quality.title()}
            }
        
        # Рівень енергії
        if result.energy_level and self.field_map.get("energy_level"):
            properties[self.field_map["energy_level"]] = {
                "select": {"name": result.energy_level.title()}
            }
        
        # Кількість води
        if result.water_liters is not None and self.field_map.get("water_liters"):
            properties[self.field_map["water_liters"]] = {
                "number": result.water_liters
            }
        
        # Стрес рівень
        if result.stress_level and self.field_map.get("stress_level"):
            properties[self.field_map["stress_level"]] = {
                "select": {"name": result.stress_level.title()}
            }
        
        return properties

    def find_record_by_date(self, database_id: str, target_date: datetime) -> Optional[str]:
        """Шукає запис у базі за тією ж датою (по полю дати)"""
        try:
            if not database_id:
                return None
            date_prop = self.field_map.get("date", "Дата")
            date_str = target_date.astimezone(timezone.utc).date().isoformat()
            payload = {
                "filter": {
                    "property": date_prop,
                    "date": {"equals": date_str}
                },
                "page_size": 1
            }
            resp = requests.post(
                f"{self.api_base_url}/databases/{database_id}/query",
                headers=self._headers(),
                data=json.dumps(payload),
                timeout=30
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
            response = requests.post(
                f"{self.api_base_url}/search",
                headers=self._headers(),
                data=json.dumps(payload),
                timeout=30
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
            # Нема нічого — створюємо під parent_page_id
            if self.parent_page_id:
                new_db = self.create_database(self.parent_page_id, "Mood & Productivity")
                if new_db:
                    self.default_database_id = new_db
                return new_db or ""
            return ""
        # Пробуємо отримати базу напряму — якщо 200, все ок
        # Перевіряємо як database_id
        resp = requests.get(f"{self.api_base_url}/databases/{possible_db_or_page_id}", headers=self._headers(), timeout=15)
        if resp.status_code == 200:
            # Зберігаємо як дефолт і не створюємо більше
            self.default_database_id = possible_db_or_page_id
            self._save_state()
            return possible_db_or_page_id
        # Якщо не 200 — перевіримо, чи це page_id (існує сторінка?)
        page_check = requests.get(f"{self.api_base_url}/pages/{possible_db_or_page_id}", headers=self._headers(), timeout=15)
        if page_check.status_code == 200:
            print(f"[NotionClient] ⚠️ Наданий ID схожий на page_id. Створю базу під цією сторінкою")
            new_db = self.create_database(possible_db_or_page_id, self.default_database_title)
            if new_db:
                self.default_database_id = new_db
                self._save_state()
                return new_db
        # Якщо не існує ні база, ні сторінка — фолбек на parent_page_id
        if self.parent_page_id:
            new_db = self.create_database(self.parent_page_id, self.default_database_title)
            if new_db:
                self.default_database_id = new_db
                self._save_state()
            return new_db or ""
        # Інакше — пробуємо під parent_page_id
        if self.parent_page_id:
            new_db = self.create_database(self.parent_page_id, "Mood & Productivity")
            if new_db:
                self.default_database_id = new_db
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
        
        # Підготовляємо дані для Notion
        properties = self._prepare_notion_properties(result, message_date)
        
        try:
            print(f"[NotionClient] Створюю запис в базі {database_id}")
            # Якщо існує запис за цю дату — мержимо (апдейт) замість створення нового
            existing_id = self.find_record_by_date(database_id, (message_date or datetime.now(timezone.utc)))
            payload = {
                "parent": {"database_id": database_id},
                "properties": properties
            }
            if existing_id:
                print(f"[NotionClient] 🔁 Знайдено запис за цю дату: {existing_id} — оновлюю")
                return self.update_entry(existing_id, result, message_date)
            
            response = requests.post(
                f"{self.api_base_url}/pages",
                headers=self._headers(),
                data=json.dumps(payload),
                timeout=30
            )
            if response.status_code in (200, 201):
                data = response.json()
                page_id = data.get("id", "")
                print(f"[NotionClient] ✅ Успішно створено: {page_id}")
                return page_id
            else:
                print(f"[NotionClient] ❌ HTTP {response.status_code}: {response.text}")
                return ""
        except Exception as e:
            print(f"[NotionClient] ❌ Exception: {e}")
            return ""

    def _get_page_properties(self, page_id: str) -> dict:
        try:
            resp = requests.get(f"{self.api_base_url}/pages/{page_id}", headers=self._headers(), timeout=20)
            if resp.status_code == 200:
                return resp.json().get("properties", {})
        except Exception:
            pass
        return {}

    def update_entry(self, page_id: str, result: AnalysisResult, message_date: Optional[datetime] = None) -> str:
        """Оновлює існуючий запис у Notion через REST API. Акуратно мерджить mood_text і append-ить поради."""
        existing_props = self._get_page_properties(page_id)
        # Мердж mood_text
        prev_mood_text = ""
        mood_prop_name = self.field_map.get("mood_text")
        if mood_prop_name and isinstance(existing_props.get(mood_prop_name), dict):
            rich = existing_props[mood_prop_name].get("rich_text", [])
            prev_mood_text = "".join([t.get("plain_text", "") for t in rich])
        from analysis import summarize_bro_mood
        merged_mood = summarize_bro_mood(prev_mood_text, result.mood_text or result.text)
        
        # Поради: append до існуючих
        notes_prop_name = self.field_map.get("notes")
        prev_notes = ""
        if notes_prop_name and isinstance(existing_props.get(notes_prop_name), dict):
            rich = existing_props[notes_prop_name].get("rich_text", [])
            prev_notes = "".join([t.get("plain_text", "") for t in rich])
        new_tips = "\n".join(f"• {t}" for t in (result.tips or []) if t)
        friendly_intro = "Бро, ось що я б зробив на твоєму місці:" if new_tips else ""
        combined_notes = (prev_notes + "\n" + (friendly_intro + "\n" + new_tips if new_tips else "")).strip()
        
        # Перебудовуємо properties з мерджами
        properties = self._prepare_notion_properties(result, message_date)
        if mood_prop_name:
            properties[mood_prop_name] = {"rich_text": [{"text": {"content": merged_mood[:2000]}}]}
        if notes_prop_name:
            properties[notes_prop_name] = {"rich_text": [{"text": {"content": combined_notes[:2000]}}]}
        
        try:
            payload = {"properties": properties}
            response = requests.patch(
                f"{self.api_base_url}/pages/{page_id}",
                headers=self._headers(),
                data=json.dumps(payload),
                timeout=30
            )
            if response.status_code in (200, 201):
                print(f"[NotionClient] ✅ Оновлено page {page_id}")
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
                    "Настрій (опис)": {"rich_text": {}},
                    "Оцінка ефективності": {
                        "select": {"options": [
                            {"name": "Висока", "color": "green"},
                            {"name": "Середня", "color": "yellow"},
                            {"name": "Низька", "color": "red"}
                        ]}
                    },
                    "Нотатки": {"rich_text": {}},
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
                    "Рівень енергії": {"select": {"options": [
                        {"name": "Високий", "color": "green"},
                        {"name": "Середній", "color": "yellow"},
                        {"name": "Низький", "color": "red"}
                    ]}},
                    "Фізична активність": {"multi_select": {"options": [
                        {"name": "Health", "color": "green"},
                        {"name": "Work", "color": "blue"},
                        {"name": "Relationships", "color": "pink"},
                        {"name": "General", "color": "gray"}
                    ]}},
                    "Кількість води (л)": {"number": {"format": "number"}},
                    "Стрес рівень": {"select": {"options": [
                        {"name": "Низький", "color": "green"},
                        {"name": "Середній", "color": "yellow"},
                        {"name": "Високий", "color": "red"}
                    ]}}
                }
            }
            response = requests.post(
                f"{self.api_base_url}/databases",
                headers=self._headers(),
                data=json.dumps(database_schema),
                timeout=30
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

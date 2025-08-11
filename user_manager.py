"""
Система управління користувачами для мультиюзер бота
"""
from __future__ import annotations

import json
import os
from dataclasses import dataclass, asdict
from typing import Dict, Optional
from datetime import datetime


@dataclass
class UserConfig:
    """Конфігурація одного користувача"""
    user_id: str
    telegram_username: str
    notion_api_key: str
    notion_parent_page_id: str
    notion_database_id: str = ""
    notion_database_title: str = "Mood & Productivity"
    created_at: str = ""
    last_used: str = ""
    is_active: bool = True
    
    def __post_init__(self):
        if not self.created_at:
            self.created_at = datetime.utcnow().isoformat()
        self.last_used = datetime.utcnow().isoformat()


class UserManager:
    """Менеджер користувачів"""
    
    def __init__(self, storage_path: str = "users_config.json"):
        self.storage_path = storage_path
        self.users: Dict[str, UserConfig] = {}
        self._load_users()
    
    def _load_users(self) -> None:
        """Завантажує користувачів з файлу"""
        try:
            if os.path.exists(self.storage_path):
                with open(self.storage_path, 'r', encoding='utf-8') as f:
                    data = json.load(f)
                    for user_id, user_data in data.items():
                        self.users[user_id] = UserConfig(**user_data)
                print(f"[UserManager] ✅ Завантажено {len(self.users)} користувачів")
        except Exception as e:
            print(f"[UserManager] ⚠️ Помилка завантаження користувачів: {e}")
            self.users = {}
    
    def _save_users(self) -> None:
        """Зберігає користувачів у файл"""
        try:
            data = {user_id: asdict(config) for user_id, config in self.users.items()}
            with open(self.storage_path, 'w', encoding='utf-8') as f:
                json.dump(data, f, ensure_ascii=False, indent=2)
            print(f"[UserManager] 💾 Збережено {len(self.users)} користувачів")
        except Exception as e:
            print(f"[UserManager] ❌ Помилка збереження користувачів: {e}")
    
    def add_user(self, user_id: str, telegram_username: str, notion_api_key: str, 
                 notion_parent_page_id: str) -> UserConfig:
        """Додає нового користувача або реактивує існуючого"""
        if user_id in self.users:
            # Оновлюємо існуючого користувача (реактивація після reset)
            existing_user = self.users[user_id]
            existing_user.telegram_username = telegram_username
            existing_user.notion_api_key = notion_api_key
            existing_user.notion_parent_page_id = notion_parent_page_id
            existing_user.is_active = True
            existing_user.created_at = datetime.utcnow().isoformat()
            existing_user.last_used = datetime.utcnow().isoformat()
            # Очищаємо database_id щоб створити нову базу
            existing_user.notion_database_id = ""
            self._save_users()
            print(f"[UserManager] 🔄 Реактивовано користувача {telegram_username} ({user_id})")
            return existing_user
        else:
            # Створюємо нового користувача
            user_config = UserConfig(
                user_id=user_id,
                telegram_username=telegram_username,
                notion_api_key=notion_api_key,
                notion_parent_page_id=notion_parent_page_id
            )
            self.users[user_id] = user_config
            self._save_users()
            print(f"[UserManager] ✅ Додано користувача {telegram_username} ({user_id})")
            return user_config
    
    def get_user(self, user_id: str) -> Optional[UserConfig]:
        """Отримує конфігурацію користувача"""
        user = self.users.get(user_id)
        if user:
            # Оновлюємо last_used
            user.last_used = datetime.utcnow().isoformat()
            self._save_users()
        return user
    
    def update_user_database(self, user_id: str, database_id: str) -> bool:
        """Оновлює ID бази користувача"""
        if user_id in self.users:
            self.users[user_id].notion_database_id = database_id
            self.users[user_id].last_used = datetime.utcnow().isoformat()
            self._save_users()
            print(f"[UserManager] ✅ Оновлено базу для користувача {user_id}: {database_id}")
            return True
        return False
    
    def user_exists(self, user_id: str) -> bool:
        """Перевіряє чи існує активний користувач"""
        return user_id in self.users and self.users[user_id].is_active
    
    def get_stats(self) -> Dict[str, int]:
        """Статистика користувачів"""
        active_users = sum(1 for user in self.users.values() if user.is_active)
        return {
            "total_users": len(self.users),
            "active_users": active_users,
            "inactive_users": len(self.users) - active_users
        }
    
    def deactivate_user(self, user_id: str) -> bool:
        """Деактивує користувача"""
        if user_id in self.users:
            self.users[user_id].is_active = False
            self._save_users()
            return True
        return False


# Глобальний інстанс менеджера
user_manager = UserManager()

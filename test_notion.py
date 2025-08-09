#!/usr/bin/env python3
"""
Тестовий скрипт для перевірки підключення до Notion через MCP та створення бази даних
"""

from notion_client import NotionClient
from analysis import AnalysisResult
from datetime import datetime

def test_notion_connection():
    """Тестуємо підключення до Notion"""
    print("🧪 Тестуємо підключення до Notion...")
    
    # Створюємо клієнт
    notion = NotionClient()
    
    # Спробуємо створити базу даних на існуючій сторінці
    parent_page_id = "24aee658-9500-8036-96a7-dc24e0cb7463"  # Health Tracker page
    
    print(f"📄 Створюємо базу даних на сторінці: {parent_page_id}")
    database_id = notion.create_database(parent_page_id, "Bot Test Database")
    
    if database_id:
        print(f"✅ База даних створена: {database_id}")
        
        # Тестуємо збереження запису
        print("\n📝 Тестуємо збереження запису...")
        test_result = AnalysisResult(
            text="Тестове повідомлення для перевірки інтеграції з Notion",
            mood="happy",
            productivity="high",
            tips=["Продовжуй в тому ж дусі!", "Не забувай відпочивати"],
            categories=["general", "work"]
        )
        
        # Перевизначаємо database_id для тесту
        notion.default_database_id = database_id
        
        entry_id = notion.save_entry(test_result, datetime.now())
        print(f"✅ Запис збережено: {entry_id}")
        
    else:
        print("❌ Не вдалося створити базу даних")
        
        # Спробуємо просто зберегти в існуючу сторінку
        print("\n📝 Тестуємо збереження в існуючу сторінку...")
        test_result = AnalysisResult(
            text="Тестове повідомлення для перевірки інтеграції з Notion",
            mood="happy", 
            productivity="high",
            tips=["Продовжуй в тому ж дусі!", "Не забувай відпочивати"],
            categories=["general", "work"]
        )
        
        entry_id = notion.save_entry(test_result, datetime.now())
        print(f"✅ Запис збережено: {entry_id}")

if __name__ == "__main__":
    test_notion_connection()

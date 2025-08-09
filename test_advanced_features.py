#!/usr/bin/env python3
"""
Тестуємо нові фічі: парсинг метрик і створення баз
"""

from analysis import analyze_text_with_groq
from notion_client import NotionClient
from datetime import datetime

def test_metrics_parsing():
    """Тестуємо витягання метрик з тексту"""
    print("🧪 Тестуємо парсинг метрик...")
    
    test_cases = [
        "Сьогодні встав о 7 ранку, випив 2 літри води, пробіг 5 км. Почуваюся бадьоро, енергії повно!",
        "Спав погано, води випив мало, стресу багато. День був так собі.",
        "Відмінний день! Спав як немовля, енергії море, води випив 1.5 літра."
    ]
    
    for i, text in enumerate(test_cases, 1):
        print(f"\n--- Тест {i} ---")
        print(f"Текст: {text}")
        
        try:
            result = analyze_text_with_groq(text)
            print(f"Настрій: {result.mood}")
            print(f"Продуктивність: {result.productivity}")
            print(f"Категорії: {result.categories}")
            
            # Метрики
            if result.day_score: print(f"⭐ Оцінка дня: {result.day_score}")
            if result.sleep_quality: print(f"😴 Якість сну: {result.sleep_quality}")
            if result.energy_level: print(f"⚡ Енергія: {result.energy_level}")
            if result.water_liters: print(f"💧 Вода: {result.water_liters}л")
            if result.stress_level: print(f"😰 Стрес: {result.stress_level}")
            
            print(f"💡 Поради: {result.tips}")
            
        except Exception as e:
            print(f"❌ Помилка: {e}")

def test_database_commands():
    """Тестуємо команди для баз даних"""
    print("\n\n🗃️ Тестуємо команди для баз...")
    
    test_cases = [
        "Створи базу тренувань для моїх спортивних досягнень",
        "Збережи це в базу роботи",
        "Можеш створити таблицю для харчування?",
        "Запиши в базу здоров'я"
    ]
    
    for i, text in enumerate(test_cases, 1):
        print(f"\n--- Команда {i} ---")
        print(f"Текст: {text}")
        
        try:
            result = analyze_text_with_groq(text)
            print(f"Настрій: {result.mood}")
            print(f"Категорії: {result.categories}")
            
            # Команди бази
            if result.create_database: 
                print(f"🏗️ Створити базу: {result.create_database}")
            if result.target_database: 
                print(f"🎯 Цільова база: {result.target_database}")
            
            print(f"💡 Поради: {result.tips}")
            
        except Exception as e:
            print(f"❌ Помилка: {e}")

def test_full_workflow():
    """Тестуємо повний воркфлоу з NotionClient"""
    print("\n\n🚀 Тестуємо повний воркфлоу...")
    
    notion = NotionClient()
    
    # Тест створення бази
    text = "Створи базу тренувань. Сьогодні пробіг 5км, випив 2 літри води, почуваюся супер!"
    print(f"Текст: {text}")
    
    try:
        result = analyze_text_with_groq(text)
        print(f"Розпізнані команди:")
        if result.create_database: print(f"  🏗️ Створити: {result.create_database}")
        if result.water_liters: print(f"  💧 Вода: {result.water_liters}л")
        if result.energy_level: print(f"  ⚡ Енергія: {result.energy_level}")
        
        # Спробуємо зберегти (буде логи у консолі)
        notion_id = notion.save_entry(result, datetime.now())
        print(f"✅ Результат: {notion_id}")
        
    except Exception as e:
        print(f"❌ Помилка: {e}")

if __name__ == "__main__":
    test_metrics_parsing()
    test_database_commands()
    test_full_workflow()

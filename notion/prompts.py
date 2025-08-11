from __future__ import annotations

from datetime import datetime
from typing import Any, Dict, List


def personal_entry_xml(time_context: str, current_time: datetime, result_text: str, mood: str, productivity: str, water_liters: float, categories: List[str]) -> str:
    return f"""
<task>
  <meta>
    <language>uk-UA</language>
    <person>first-person</person>
    <time_of_day>{time_context}</time_of_day>
    <clock>{current_time.strftime('%H:%M')}</clock>
  </meta>
  <inputs>
    <original_text><![CDATA[{result_text}]]></original_text>
    <mood>{mood}</mood>
    <productivity>{productivity}</productivity>
    <water_liters>{water_liters or 0}</water_liters>
    <categories>{', '.join(categories or [])}</categories>
  </inputs>
  <instructions>
    <style>
      - First person; diary-like; warm and concrete.
      - 2–4 речення максимум, без зайвих деталей.
      - Описати дію/контекст/відчуття у момент запису.
      - Якщо доречно – 1 коротка порада вкінці.
      - Без повторів.
    </style>
    <output_schema>
      <output>
        <personal_description><![CDATA[
          Long first-person narrative about the moment: actions, context, feelings, and helpful micro-advice.
        ]]></personal_description>
      </output>
    </output_schema>
    <task_definition>Return only <output>...</output>.</task_definition>
  </instructions>
</task>
"""


def daily_summary_xml(aggregated_data: Dict[str, Any], date: datetime, entry_count: int) -> str:
    moods = aggregated_data.get("mood_texts", [])
    entries = aggregated_data.get("tips", [])
    productivities = aggregated_data.get("productivities", [])
    categories = list(aggregated_data.get("categories", []))
    water_total = aggregated_data.get("water_total", 0)
    day_scores = aggregated_data.get("day_scores", [])
    energy_levels = aggregated_data.get("energy_levels", [])
    sleep_qualities = aggregated_data.get("sleep_qualities", [])
    stress_levels = aggregated_data.get("stress_levels", [])

    def wrap_list(tag: str, items: List[str]) -> str:
        if not items:
            return f"<{tag}/>"
        out = [f"<{tag}>"]
        for i, it in enumerate(items, 1):
            safe = (it or "").replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
            out.append(f"  <item index=\"{i}\">{safe}</item>")
        out.append(f"</{tag}>")
        return "\n".join(out)

    return f"""
<task>
  <meta>
    <date>{date.strftime('%Y-%m-%d')}</date>
    <entry_count>{entry_count}</entry_count>
    <language>uk-UA</language>
    <person>first-person</person>
  </meta>
  <inputs>
    <entries>
{wrap_list('list', entries)}
    </entries>
    <moods>
{wrap_list('list', moods)}
    </moods>
    <productivities>
{wrap_list('list', productivities)}
    </productivities>
    <categories>
{wrap_list('list', categories)}
    </categories>
    <metrics>
      <water_liters_total>{water_total}</water_liters_total>
      <day_scores>{', '.join(day_scores) if day_scores else ''}</day_scores>
      <energy_levels>{', '.join(energy_levels) if energy_levels else ''}</energy_levels>
      <sleep_qualities>{', '.join(sleep_qualities) if sleep_qualities else ''}</sleep_qualities>
      <stress_levels>{', '.join(stress_levels) if stress_levels else ''}</stress_levels>
    </metrics>
  </inputs>
  <instructions>
    <style>
      - Ukrainian language; warm, supportive, diary-like tone.
      - First person ("Я ...", "Мій день ...").
      - Be concise but rich: 2–3 короткі абзаци, без води.
      - Derive smart, non-duplicative tips from the day.
      - Avoid repetition; merge similar ideas.
      - Keep it short: сумарно до 700–900 символів для notes_long + tips_structured.
    </style>
    <output_schema>
      <output>
        <notes_long><![CDATA[
          1–2 абзаци від 1-ї особи про день: ключові події, відчуття, що допомогло/завадило продуктивності. Короткий recap метрик.
        ]]></notes_long>
        <mood_summary><![CDATA[
          1 короткий абзац про динаміку настрою за день.
        ]]></mood_summary>
        <tips_structured><![CDATA[
          Розділи з 1–2 булітами: Health, Sleep/Rest, Water/Nutrition, Work/Productivity, General. Без дублів, тільки конкретика.
        ]]></tips_structured>
      </output>
    </output_schema>
    <task_definition>
      Use inputs to produce the output section. Do not include the XML wrapper in the response; return only the <output>...</output> block.
    </task_definition>
  </instructions>
</task>
"""


def daily_personal_analysis_prompt(date: datetime, entry_count: int, day_context: str) -> str:
    return f"""
Створи персональний аналіз дня від 1-ї особи українською мовою.

ДАТА: {date.strftime('%d.%m.%Y')}
КІЛЬКІСТЬ ЗАПИСІВ: {entry_count}

ІНФОРМАЦІЯ ПРО ДЕНЬ:
{day_context}

ЗАВДАННЯ:
Напиши аналіз дня від 1-ї особи (2-3 речення) що підсумовує як пройшов день.

ПРАВИЛА:
- Від 1-ї особи: "Мій день був...", "Я відчував...", "Загалом..."
- Враховуй всі активності та настрої
- Згадай найважливіше з дня
- Максимум 400 символів
- Особистий тон, як у щоденнику

Відповідай ТІЛЬКИ аналізом дня, без додаткового тексту.
"""


def mood_summary_prompt(entry_count: int, all_moods: str) -> str:
    return f"""
Створи самарний опис настроїв дня від 1-ї особи українською мовою.

ОПИСИ НАСТРОЇВ З {entry_count} ЗАПИСІВ:
{all_moods}

ЗАВДАННЯ:
Проаналізуй та об'єднай всі настрої дня в один короткий самарний опис.

ПРАВИЛА:
- Від 1-ї особи: "Протягом дня мій настрій...", "Загалом відчував..."
- Покажи динаміку настрою (якщо була)
- Максимум 200 символів
- Згадай ключові емоційні моменти

Відповідай ТІЛЬКИ самарним описом настрою.
"""


def smart_tips_prompt(entry_count: int, all_tips_text: str) -> str:
    return f"""
Проаналізуй ці поради за день та створи структурований самарі українською мовою.

ПОРАДИ З {entry_count} ЗАПИСІВ:
{all_tips_text}

ЗАВДАННЯ:
1. Згрупуй схожі поради по темах (здоров'я, робота, сон, харчування тощо)
2. Видали дублікати та схожі поради
3. Створи стислий але корисний самарі

ФОРМАТ ВІДПОВІДІ:
📋 Головні рекомендації дня:

🏃‍♂️ ЗДОРОВ'Я:
• [узагальнена порада по здоров'ю]

💧 ВОДА/ХАРЧУВАННЯ:
• [поради по воді та харчуванню]

😴 СОН/ВІДПОЧИНОК:
• [поради по сну]

💼 РОБОТА/ПРОДУКТИВНІСТЬ:
• [поради по роботі]

🎯 ЗАГАЛЬНІ ПОРАДИ:
• [інші важливі поради]

Максимум 1500 символів. Без повторів. Тільки найкорисніші поради.
"""


def smart_notes_prompt(original_text: str, context: str = "") -> str:
    """Промпт для генерації розумних швидких нотаток"""
    return f"""
Витягни найважливіші швидкі нотатки з цього тексту українською мовою.

ОРИГІНАЛЬНИЙ ТЕКСТ:
{original_text}

{f"КОНТЕКСТ: {context}" if context else ""}

ЗАВДАННЯ:
Створи стислі але змістовні швидкі нотатки, зосередившись на:

🎯 ДОСЯГНЕННЯ ТА СПРАВИ:
- Що конкретно зробив/завершив
- Які результати отримав

💡 ДУМКИ ТА ІДЕЇ:
- Важливі інсайти, відкриття
- Нові знання чи навички

📅 ПЛАНИ ТА ЦІЛІ:
- Що планує робити далі
- Встановлені цілі

🤝 СОЦІАЛЬНІ МОМЕНТИ:
- Зустрічі, розмови, контакти
- Отримані поради

⚠️ ПРОБЛЕМИ ТА РІШЕННЯ:
- Виклики що виникли
- Як вирішував проблеми

ФОРМАТ:
- 2-4 конкретних речення
- Фокус на дії та результати  
- Структуровано та зрозуміло
- Максимум 400 символів

Приклад: "Завершив презентацію для нового клієнта, отримав схвалення команди. Вивчив нову функцію автоматизації в Photoshop - зекономить 2 години щодня. Домовився зустрітися з ментором у п'ятницю для обговорення кар'єрних планів."
"""

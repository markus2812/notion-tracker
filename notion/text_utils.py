from __future__ import annotations

import re
from typing import Any, Dict, Optional, List

from config import settings
from analysis import client


def strip_tags_and_collapse(html: str) -> str:
    if not html:
        return ""
    text = re.sub(r"\s*<li>\s*", "\n- ", html, flags=re.IGNORECASE)
    text = re.sub(r"\s*</li>\s*", "", text, flags=re.IGNORECASE)
    text = re.sub(r"<[^>]+>", "", text)
    text = text.replace("&nbsp;", " ").replace("&amp;", "&").replace("&lt;", "<").replace("&gt;", ">")
    text = re.sub(r"\s+", " ", text).strip()
    text = text.replace(" - ", "\n- ")
    return text


def trim_for_notion(text: str, char_limit: int = 800, max_lines: int = 12) -> str:
    if not text:
        return ""
    text = text.strip()
    if len(text) > char_limit:
        text = text[:char_limit].rstrip() + "…"
    lines = text.splitlines()
    if len(lines) > max_lines:
        text = "\n".join(lines[:max_lines]) + "\n…"
    return text


# Preset trimmers

def trim_notes(text: str) -> str:
    return trim_for_notion(text, char_limit=800, max_lines=12)


def trim_mood(text: str) -> str:
    return trim_for_notion(text, char_limit=300, max_lines=5)


def trim_bullet(text: str) -> str:
    return trim_for_notion(text, char_limit=900, max_lines=6)


def polish_entry_line(transcript_text: str) -> str:
    text = (transcript_text or "").strip()
    if not text:
        return ""
    try:
        prompt = f"""
<editing_task>
<objective>Перепиши рядок щоденника ОДНИМ лаконічним реченням українською</objective>
<corrections>Виправ орфографію та пунктуацію</corrections>
<preservation>Збережи зміст і числа точно</preservation>
</editing_task>

<constraints>
<no_additions>Не додавай нових фактів</no_additions>
<no_quotes>Не ставь лапки</no_quotes>
<no_markdown>Не використовуй маркдаун</no_markdown>
<single_sentence>Тільки одне речення</single_sentence>
</constraints>

<input_text>{text}</input_text>
"""
        chat = client.chat.completions.create(
            model=settings.groq_chat_model,
            messages=[
                {"role": "system", "content": """
<expertise>
<role>Професійний редактор українських текстів</role>
<specialization>Опрацювання щоденникових записів</specialization>
<quality>Граматична точність та стилістична відшліфованість</quality>
</expertise>

<output_requirements>
<format>1 речення без лапок</format>
<style>Лаконічно та природно</style>
<accuracy>Збереження всіх фактів</accuracy>
</output_requirements>
"""},
                {"role": "user", "content": prompt},
            ],
            temperature=0.2,
            max_tokens=120,
        )
        out = (chat.choices[0].message.content or "").strip()
        return trim_for_notion(out, char_limit=180, max_lines=1)
    except Exception:
        return trim_for_notion(text.replace("  ", " "), char_limit=180, max_lines=1)


def polish_entry_bullet(transcript_text: str) -> str:
    text = (transcript_text or "").strip()
    if not text:
        return ""
    try:
        prompt = f"""
<editing_task>
<objective>Перепиши текст щоденника в 1–3 короткі речення українською</objective>
<corrections>Виправ орфографію і пунктуацію</corrections>
<preservation>Збережи всі важливі факти й числа</preservation>
</editing_task>

<style_requirements>
<conciseness>Будь конкретною та стислою</conciseness>
<no_lists>Без списків</no_lists>
<no_quotes>Без лапок</no_quotes>
<no_markdown>Без Markdown форматування</no_markdown>
</style_requirements>

<length_constraint>1–3 речення максимум</length_constraint>

<input_text>{text}</input_text>
"""
        chat = client.chat.completions.create(
            model=settings.groq_chat_model,
            messages=[
                {"role": "system", "content": """
<expertise>
<role>Редактор щоденникових записів</role>
<language>Українська мова</language>
<focus>Стислість та ясність</focus>
</expertise>

<formatting_rules>
<output>1–3 речення без лапок і Markdown</output>
<style>Природна та читабельна мова</style>
<structure>Логічний потік думок</structure>
</formatting_rules>
"""},
                {"role": "user", "content": prompt},
            ],
            temperature=0.25,
            max_tokens=360,
        )
        out = (chat.choices[0].message.content or "").strip()
        return trim_for_notion(out, char_limit=900, max_lines=6)
    except Exception:
        return trim_for_notion(text, char_limit=600, max_lines=4)


def compose_entry_short_summary(transcript_text: str, mood_score: Optional[int], tags: List[str] | None, metrics: Dict[str, Any] | None) -> str:
    base = (transcript_text or "").strip()
    try:
        ms = mood_score if (isinstance(mood_score, int) and 1 <= mood_score <= 10) else None
        tg = ", ".join((tags or [])[:6])
        mm = metrics or {}
        ctx = []
        if ms is not None:
            ctx.append(f"настрій {ms}/10")
        if mm.get("sleep_hours"):
            ctx.append(f"сон {mm['sleep_hours']} год")
        if mm.get("distance_km"):
            ctx.append(f"пробіжка {mm['distance_km']} км")
        if mm.get("work_minutes"):
            ctx.append(f"робота {mm['work_minutes']} хв")
        if mm.get("money_amount") and isinstance(mm.get("money_amount"), dict):
            ctx.append(f"витрати {mm['money_amount'].get('amount')} {mm['money_amount'].get('currency')}")
        ctx_line = "; ".join(ctx)
        prompt = f"""
<summarization_task>
<objective>Зроби короткий підсумок (1–2 речення) українською з тексту щоденника</objective>
<style>Грамотно, конкретно, без води і без лапок</style>
<focus>Згадай ключові дії та стан, якщо доречно</focus>
</summarization_task>

<input_data>
<main_text>{base}</main_text>
<context_info>{ctx_line}</context_info>
<tags>{tg}</tags>
</input_data>

<output_requirements>
<length>1–2 речення максимум</length>
<essence>Витягни найважливіше</essence>
<integration>Поєднай текст з контекстними даними</integration>
</output_requirements>
"""
        chat = client.chat.completions.create(
            model=settings.groq_chat_model,
            messages=[
                {"role": "system", "content": """
<expertise>
<role>Професійний редактор щоденникових записів</role>
<language>Українська мова</language>
<specialty>Створення стислих підсумків</specialty>
</expertise>

<output_guidelines>
<format>1–2 речення, без лапок і Markdown</format>
<quality>Високий стандарт грамотності</quality>
<essence>Передача ключової інформації</essence>
</output_guidelines>
"""},
                {"role": "user", "content": prompt},
            ],
            temperature=0.3,
            max_tokens=160,
        )
        out = (chat.choices[0].message.content or "").strip()
        return trim_for_notion(out, char_limit=260, max_lines=3)
    except Exception:
        return trim_for_notion(base, char_limit=200, max_lines=2)


def classify_mutable_selects(transcript_text: str) -> Dict[str, Optional[str]]:
    try:
        system = """
<classification_task>
<role>Класифікатор життєвих показників</role>
<output_format>JSON з точними ключами та значеннями</output_format>
<accuracy>Не вигадуй фактів - тільки те, що явно згадано</accuracy>
</classification_task>

<classification_schema>
<sleep_quality>Відмінна|Добра|Середня|Погана|null</sleep_quality>
<energy_level>Високий|Середній|Низький|null</energy_level>
<stress_level>Низький|Середній|Високий|null</stress_level>
<day_score>Відмінно|Добре|Нормально|Погано|null</day_score>
</classification_schema>

<processing_rules>
<explicit_mentions>Класифікуй тільки явно згадані показники</explicit_mentions>
<null_fallback>Використовуй null для невизначених значень</null_fallback>
<precise_matching>Точне співставлення з категоріями</precise_matching>
</processing_rules>
"""
        chat = client.chat.completions.create(
            model=settings.groq_chat_model,
            messages=[
                {"role": "system", "content": system},
                {"role": "user", "content": transcript_text[:1000]},
            ],
            temperature=0.0,
            max_tokens=120,
            response_format={"type": "json_object"}
        )
        import json as _json
        data = _json.loads(chat.choices[0].message.content or "{}")
        return {
            "sleep_quality": data.get("sleep_quality"),
            "energy_level": data.get("energy_level"),
            "stress_level": data.get("stress_level"),
            "day_score": data.get("day_score"),
        }
    except Exception:
        t = (transcript_text or "").lower()
        def pick(pairs, default=None):
            for key, val in pairs:
                if key in t:
                    return val
            return default
        sleep_q = pick([("спав чудово","Відмінна"),("добре спав","Добра"),("сон так собі","Середня"),("погано спав","Погана")])
        energy = pick([("повно енергії","Високий"),("енергії норм","Середній"),("немає сил","Низький")])
        stress = pick([("мінімум стрес","Низький"),("стрес","Середній"),("дуже стрес","Високий")])
        day_sc = pick([("відмінний день","Відмінно"),("добрий день","Добре"),("нормальний день","Нормально"),("поганий день","Погано")])
        return {"sleep_quality": sleep_q, "energy_level": energy, "stress_level": stress, "day_score": day_sc}

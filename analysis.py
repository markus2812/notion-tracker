from __future__ import annotations

import io
import json
import re
from dataclasses import dataclass
from typing import List

from groq import Groq

from config import settings


@dataclass
class AnalysisResult:
    text: str  # оригінальний текст/транскрипт
    mood: str
    productivity: str
    tips: List[str]
    categories: List[str]
    # Дружня відповідь від ШІ (бро-тон)
    bro_reply: str | None = None
    # Оптимізований опис настрою (1–2 речення, дружній тон)
    mood_text: str | None = None
    # Додаткові метрики
    day_score: str | None = None
    day_summary: str | None = None
    sleep_quality: str | None = None
    energy_level: str | None = None
    water_liters: float | None = None
    stress_level: str | None = None
    sleep_hours: float | None = None  # додано
    steps_count: int | None = None    # додано
    physical_activity: str | None = None  # додано
    productivity_score: str | None = None # додано
    # Команди для управління базами
    create_database: str | None = None  # назва нової бази
    target_database: str | None = None  # ID бази куди писати


# Initialize Groq client
client = Groq(api_key=settings.groq_api_key)


def transcribe_audio(file_bytes: bytes, filename: str = "audio.ogg") -> str:
    """Transcribe audio using Groq Whisper API."""
    try:
        # Create a file-like object from bytes
        audio_file = io.BytesIO(file_bytes)
        audio_file.name = filename  # Set filename for proper content type detection
        
        transcription = client.audio.transcriptions.create(
            model=settings.groq_whisper_model,
            file=audio_file,
            response_format="json"
        )
        return transcription.text.strip()
    except Exception as e:
        raise RuntimeError(f"Groq Whisper transcription failed: {e}")


def analyze_text_with_groq(text: str) -> AnalysisResult:
    """Analyze text using Groq chat completion API."""
    system_prompt = """
<analysis_task>
<objective>Аналізуй українські щоденникові записи та витягни ВСІ згадані дані</objective>
<language_processing>Розумій природні числа: '5 тисяч кроків' = 5000, 'одного літру' = 1</language_processing>
<output_format>JSON формат з наступними ключами</output_format>
</analysis_task>

<data_extraction>
<emotional_data>
<mood>happy|sad|stressed|neutral|anxious|excited</mood>
<productivity>high|medium|low</productivity>
<mood_text>Самарі настрою українською (1-2 речення)</mood_text>
</emotional_data>

<metrics_conversion>
<water_liters type="number">Конвертуй: 'одного'=1, 'пів'=0.5</water_liters>
<sleep_hours type="number">Конвертуй: 'вісім'=8, 'сім'=7</sleep_hours>
<steps_count type="number">Конвертуй: 'тисяч'=*1000, 'п'ять тисяч'=5000</steps_count>
</metrics_conversion>

<categorical_assessment>
<day_score>відмінно|добре|нормально|погано</day_score>
<sleep_quality>відмінна|добра|середня|погана</sleep_quality>
<energy_level>високий|середній|низький</energy_level>
<stress_level>низький|середній|високий</stress_level>
<physical_activity>низький|помірний|середній|вище_середнього|високий</physical_activity>
<productivity_score>низька|середня|висока</productivity_score>
</categorical_assessment>

<supportive_response>
<bro_reply>Як найкращий друг, дай персональну підтримуючу відповідь українською. 
Аналізуй контекст: втома→заспокій, продуктивність→похвали, стрес→конкретна порада. 
Максимум 3 речення, тон як до брата.</bro_reply>
</supportive_response>

<content_organization>
<categories>Масив з: health|work|relationships|general</categories>
<tips>Масив корисних порад українською</tips>
<day_summary>Короткий самарі дня українською</day_summary>
</content_organization>

<technical_fields>
<create_database>null</create_database>
<target_database>null</target_database>
</technical_fields>
</data_extraction>

<processing_rules>
<missing_values>Використовуй null для відсутніх значень</missing_values>
<response_style>Стислі та дружні відповіді</response_style>
</processing_rules>
"""

    try:
        chat_completion = client.chat.completions.create(
            model=settings.groq_chat_model,
            messages=[
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": text},
            ],
            temperature=0.3,
            max_tokens=1500,
            response_format={"type": "json_object"}
        )
        
        content = chat_completion.choices[0].message.content.strip()
        
        # Try to extract JSON from response (Groq might wrap in markdown)
        if content.startswith("{"):
            parsed = json.loads(content)
        else:
            # Extract JSON from markdown code blocks or other formatting
            # Be robust to trailing text/code fences
            code_block_match = re.search(r"```(?:json)?\s*(\{[\s\S]*?\})\s*```", content)
            if code_block_match:
                raw = code_block_match.group(1)
                parsed = json.loads(raw)
            else:
                # Fallback: first top-level JSON object
                brace_start = content.find('{')
                brace_end = content.rfind('}')
                if brace_start != -1 and brace_end != -1 and brace_end > brace_start:
                    raw = content[brace_start:brace_end+1]
                    parsed = json.loads(raw)
                else:
                    raise ValueError("No JSON found in response")
        
        mood = str(parsed.get("mood", "neutral")).lower()
        productivity = str(parsed.get("productivity", "medium")).lower()
        tips = [str(t).strip() for t in parsed.get("tips", [])][:3]
        categories = [str(c).lower() for c in parsed.get("categories", [])]
        
        # Дружня відповідь і оптимізований опис настрою
        bro_reply = parsed.get("bro_reply")
        mood_text = parsed.get("mood_text")
        
        # Додаткові метрики
        day_score = parsed.get("day_score")
        day_summary = parsed.get("day_summary")
        sleep_quality = parsed.get("sleep_quality")
        energy_level = parsed.get("energy_level")
        water_liters = parsed.get("water_liters")
        stress_level = parsed.get("stress_level")
        sleep_hours = parsed.get("sleep_hours")
        steps_count = parsed.get("steps_count")
        physical_activity = parsed.get("physical_activity")
        productivity_score = parsed.get("productivity_score")
        create_database = parsed.get("create_database")
        target_database = parsed.get("target_database")
        
        # Конвертуємо числові поля
        if water_liters is not None:
            try:
                water_liters = float(water_liters)
            except (ValueError, TypeError):
                water_liters = None
                
        if sleep_hours is not None:
            try:
                sleep_hours = float(sleep_hours)
            except (ValueError, TypeError):
                sleep_hours = None
                
        if steps_count is not None:
            try:
                steps_count = int(steps_count)
            except (ValueError, TypeError):
                steps_count = None
        
        return AnalysisResult(
            text=text, 
            mood=mood, 
            productivity=productivity, 
            tips=tips, 
            categories=categories,
            bro_reply=bro_reply,
            mood_text=mood_text,
            day_score=day_score,
            day_summary=day_summary,
            sleep_quality=sleep_quality,
            energy_level=energy_level,
            water_liters=water_liters,
            stress_level=stress_level,
            sleep_hours=sleep_hours,
            steps_count=steps_count,
            physical_activity=physical_activity,
            productivity_score=productivity_score,
            create_database=create_database,
            target_database=target_database
        )
    except (json.JSONDecodeError, ValueError, KeyError, Exception) as e:
        raise RuntimeError(f"Groq analysis failed: {e}")


# --- helper to expose pure JSON instruction for other modules/tests ---
def build_instruction_json(transcript: str, message_id: str, user_id: str, received_at_iso_utc: str) -> str:
    try:
        from hybrid_journal_analysis import analyze_transcript_to_instruction
    except Exception as e:  # pragma: no cover
        raise RuntimeError(f"Hybrid analyzer unavailable: {e}")
    payload = {
        "transcript": transcript,
        "message_id": message_id,
        "user_id": user_id,
        "received_at": received_at_iso_utc,
        "attachment_meta": {}
    }
    data = analyze_transcript_to_instruction(payload)
    return json.dumps(data, ensure_ascii=False)


def summarize_bro_mood(previous_text: str, new_text: str) -> str:
    """Build a 1–2 sentence friendly 'bro' summary in Ukrainian that merges previous and new mood notes."""
    base = (previous_text or "").strip()
    latest = (new_text or "").strip()
    if not base:
        return latest[:400]
    try:
        prompt = f"""
<role>
<identity>Друг-психолог</identity>
<communication_style>Дружній тон 'бро' з дорослими жартами та чорним гумором, аналітикою від психолога та порадами від бро.</communication_style>
<approach>Короткий, по суті, з підтримкою</approach>
</role>

<task>
<objective>Стисни думки у 3-4 речення українською</objective>
<mood_synthesis>Об'єднай попередній та новий опис настрою</mood_synthesis>
<output_format>Тільки текст без списків і без лапок</output_format>
</task>

<input_data>
<previous_mood>{base}</previous_mood>
<new_mood>{latest}</new_mood>
</input_data>

<synthesis_approach>
<integration>Створи цільний емоційний портрет</integration>
<continuity>Покажи динаміку та зв'язки</continuity>
<support>Додай елемент підтримки</support>
</synthesis_approach>
"""
        chat = client.chat.completions.create(
            model=settings.groq_chat_model,
            messages=[
                {"role": "system", "content": """
<expertise>
<role>Психолог-консультант</role>
<style>Стислий та дружній</style>
<focus>Емоційна підтримка</focus>
</expertise>

<output_requirements>
<format>Короткий психологічний коментар</format>
<tone>Підтримуючий 'бro' стиль</tone>
<language>Українська</language>
</output_requirements>
"""},
                {"role": "user", "content": prompt},
            ],
            temperature=0.4,
            max_tokens=120,
        )
        merged = chat.choices[0].message.content.strip()
        return merged[:400]
    except Exception:
        # Fallback: просте злиття
        merged = f"{base} | {latest}"
        return merged[:400]

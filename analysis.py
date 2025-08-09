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
    system_prompt = (
        "You are an assistant that evaluates user's mood and productivity from daily journal entries. "
        
        "MAIN ANALYSIS:"
        "- Classify mood (happy, sad, stressed, neutral, anxious, excited)"
        "- Classify productivity (high, medium, low)"
        "- Provide a natural 'bro' reply in Ukrainian (key 'bro_reply'), supportive and concise (3-6 lines max)"
        "- Summarize mood_text: 1–2 sentences in Ukrainian, friendly 'bro' tone (short, clear, useful)"
        "- Classify into categories among: health, work, relationships, general"
        
        "METRICS EXTRACTION (if mentioned in text):"
        "- day_score: overall day rating (відмінно, добре, нормально, погано)"
        "- sleep_quality: sleep quality (відмінна, добра, середня, погана)"
        "- energy_level: energy level (високий, середній, низький)"
        "- water_liters: water consumption in liters (extract number, e.g. '2 літри води' → 2.0)"
        "- stress_level: stress level (низький, середній, високий)"
        
        "DATABASE COMMANDS (if user requests):"
        "- create_database: if user asks to create new database/table (extract name)"
        "- target_database: if user specifies which database to use (extract name/reference)"
        
        "AGGREGATION LOGIC (implicit):"
        "- day_score: deduce an overall day score based on all entries during the same day"
        "- day_summary: generate a short, friendly, empathetic day summary (tone: best friend/coach)"
        
        "Respond in strict JSON with keys: mood, productivity, tips (array), categories (array), "
        "bro_reply, mood_text, day_score, day_summary, sleep_quality, energy_level, water_liters, stress_level, create_database, target_database. "
        "Use null for missing values. All Ukrainian, friendly bro tone."
    )

    try:
        chat_completion = client.chat.completions.create(
            model=settings.groq_chat_model,
            messages=[
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": text},
            ],
            temperature=0.3,
            max_tokens=500,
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
        create_database = parsed.get("create_database")
        target_database = parsed.get("target_database")
        
        # Конвертуємо water_liters в float
        if water_liters is not None:
            try:
                water_liters = float(water_liters)
            except (ValueError, TypeError):
                water_liters = None
        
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
            create_database=create_database,
            target_database=target_database
        )
    except (json.JSONDecodeError, ValueError, KeyError, Exception) as e:
        raise RuntimeError(f"Groq analysis failed: {e}")


def summarize_bro_mood(previous_text: str, new_text: str) -> str:
    """Build a 1–2 sentence friendly 'bro' summary in Ukrainian that merges previous and new mood notes."""
    base = (previous_text or "").strip()
    latest = (new_text or "").strip()
    if not base:
        return latest[:400]
    try:
        prompt = (
            "Ти друг-психолог. Стисни думки у 1–2 речення українською, дружнім тоном 'бро'. "
            "Зроби коротко, по суті, з підтримкою.\n\n"
            f"Попередній опис: {base}\n"
            f"Новий опис: {latest}\n\n"
            "Відповідай тільки текстом без списків і без лапок."
        )
        chat = client.chat.completions.create(
            model=settings.groq_chat_model,
            messages=[
                {"role": "system", "content": "Стислий дружній психологічний коментар."},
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

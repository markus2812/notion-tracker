from __future__ import annotations

import hashlib
import json
import os
import re
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional, Tuple
from groq import Groq
from config import settings

from zoneinfo import ZoneInfo

try:
    from dateparser.search import search_dates
    import dateparser
except Exception:  # pragma: no cover
    search_dates = None  # type: ignore
    dateparser = None  # type: ignore


KYIV_TZ = ZoneInfo("Europe/Kyiv")
CATEGORY_VOCAB = [
    "mood", "health", "fitness", "finance", "relationships", "work", "tasks", "notes", "other"
]
DB_ROUTING = {
    "fitness": "Fitness",
    "finance": "Finance",
    "tasks": "Tasks",
}
DEFAULT_DB = "DailyJournal"

# Initialize Groq client for AI-powered analysis
groq_client = Groq(api_key=settings.groq_api_key)

MOOD_EMOJI = {
    "happy": "😊", "excited": "😄", "neutral": "😐", "sad": "😕", "stressed": "😵", "anxious": "😬",
    "tired": "😪", "angry": "😠", "calm": "😌"
}

AMOUNT_CURRENCIES = {
    "uah": "UAH", "грн": "UAH", "грн.": "UAH", "₴": "UAH",
    "$": "USD", "usd": "USD", "дол": "USD", "дол.": "USD",
    "eur": "EUR", "євро": "EUR", "€": "EUR"
}


@dataclass
class InputPayload:
    transcript: str
    message_id: str
    user_id: str
    received_at: str
    attachment_meta: Optional[Dict[str, Any]] = None


def _sha256_short(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def _build_idempotency_key(user_id: str, message_id: str, transcript: str) -> str:
    first_80 = transcript[:80]
    base = f"{user_id}|{message_id}|{first_80}"
    return _sha256_short(base)


def _idempotency_store_path() -> str:
    # Store in project root
    return os.path.join(os.path.dirname(__file__), ".idempotency_store.json")


def _idempotency_check_and_mark(key: str) -> bool:
    path = _idempotency_store_path()
    store: Dict[str, Any] = {}
    try:
        if os.path.exists(path):
            with open(path, "r", encoding="utf-8") as f:
                store = json.load(f)
    except Exception:
        store = {}
    if key in store:
        return True
    # Mark
    store[key] = {"first_seen_at": datetime.now(timezone.utc).isoformat()}
    try:
        with open(path, "w", encoding="utf-8") as f:
            json.dump(store, f, ensure_ascii=False, indent=2)
    except Exception:
        pass
    return False


def _to_kyiv_date(utc_iso: str) -> datetime:
    try:
        dt = datetime.fromisoformat(utc_iso.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(KYIV_TZ)
    except Exception:
        return datetime.now(timezone.utc).astimezone(KYIV_TZ)


def _resolve_target_database(cat_names: List[str]) -> str:
    """Розв'язує цільову базу на основі категорій."""
    for cat in cat_names:
        if cat in DB_ROUTING:
            return DB_ROUTING[cat]
    return DEFAULT_DB


def _extract_hashtags_and_keywords(text: str) -> List[str]:
    """Витягує хештеги та ключові слова з тексту."""
    tags = []
    # Хештеги
    hashtags = re.findall(r'#(\w+)', text)
    tags.extend(hashtags)
    
    # Ключові слова на основі категорій
    t = text.lower()
    if any(w in t for w in ["робота", "проект", "зустріч"]):
        tags.append("work")
    if any(w in t for w in ["тренув", "біг", "спорт"]):
        tags.append("fitness")
    if any(w in t for w in ["грошi", "витрати", "покупка"]):
        tags.append("finance")
    if any(w in t for w in ["настрій", "почування"]):
        tags.append("mood")
    
    return list(set(tags))[:10]


def _detect_mood_and_score(text: str) -> Tuple[List[Dict[str, Any]], int, float]:
    """Визначає настрій та оцінку з тексту."""
    moods = []
    t = text.lower()
    
    # Позитивні настрої
    if any(w in t for w in ["радий", "щасливий", "відмінно", "супер", "класно"]):
        moods.append({"label": "happy", "score": 8, "confidence": 0.8})
    elif any(w in t for w in ["спокійний", "нормально", "непогано"]):
        moods.append({"label": "calm", "score": 6, "confidence": 0.7})
    elif any(w in t for w in ["втомлений", "втома", "устав"]):
        moods.append({"label": "tired", "score": 4, "confidence": 0.8})
    elif any(w in t for w in ["сумний", "погано", "депресія"]):
        moods.append({"label": "sad", "score": 3, "confidence": 0.8})
    elif any(w in t for w in ["стрес", "нервую", "тривожний"]):
        moods.append({"label": "stressed", "score": 3, "confidence": 0.8})
    else:
        moods.append({"label": "neutral", "score": 5, "confidence": 0.5})
    
    overall_score = moods[0]["score"] if moods else 5
    confidence = moods[0]["confidence"] if moods else 0.5
    
    return moods, overall_score, confidence


def _detect_productivity(text: str) -> Tuple[int, float]:
    """Визначає продуктивність з тексту."""
    t = text.lower()
    
    if any(w in t for w in ["продуктивно", "багато зробив", "ефективно", "все встиг"]):
        return 8, 0.8
    elif any(w in t for w in ["нічого не зробив", "лінився", "прокрастинація"]):
        return 2, 0.8
    elif any(w in t for w in ["трохи зробив", "середньо", "не дуже продуктивно"]):
        return 4, 0.7
    else:
        return 5, 0.5


def _parse_numbers_uk(text: str) -> List[str]:
    # captures numbers like 5, 5.2, 5,2
    return re.findall(r"(?<!\w)(\d+[\.,]?\d*)(?!\w)", text)


def _to_float(num_str: str) -> Optional[float]:
    try:
        return float(num_str.replace(",", "."))
    except Exception:
        return None


def _extract_money(text: str) -> Tuple[Optional[float], Optional[str], float]:
    # returns amount, currency, confidence
    t = text.lower()
    money_patterns = [
        r"(\d+[\.,]?\d*)\s*(uah|грн\.?|₴)",
        r"(\d+[\.,]?\d*)\s*(usd|\$|дол\.? )",
        r"(\d+[\.,]?\d*)\s*(eur|€|євро)",
    ]
    for pat in money_patterns:
        m = re.search(pat, t)
        if m:
            amount = _to_float(m.group(1))
            cur_raw = m.group(2).strip().lower()
            # normalize currency symbol-only
            for key, code in AMOUNT_CURRENCIES.items():
                if cur_raw == key:
                    currency = code
                    break
            else:
                currency = cur_raw.upper()
            if amount is not None:
                return amount, currency, 0.9
    # heuristic words
    if any(w in t for w in ["витратив", "заплатив", "рахунок", "покупк", "бюджет"]):
        # no precise amount
        return None, None, 0.4
    return None, None, 0.0


def _extract_distance_km(text: str) -> Tuple[Optional[float], float]:
    t = text.lower().replace(" ", "")
    m = re.search(r"(\d+[\.,]?\d*)\s*(км|km)", text.lower())
    if not m:
        m = re.search(r"(\d+[\.,]?\d*)(?=км|km)", t)
    if m:
        val = _to_float(m.group(1))
        if val is not None:
            return val, 0.9
    # words like пробіжка without number -> low confidence
    if any(w in text.lower() for w in ["пробіг", "пробіж", "біг", "тренув", "спорт"]):
        return None, 0.5
    return None, 0.0


def _extract_sleep_hours(text: str) -> Tuple[Optional[float], float]:
    t = text.lower()
    # patterns: 5 год, 5 годин, спав 5 год, спав 5:30, 7.5 год
    m = re.search(r"(\d+[\.,]?\d*)\s*(год|годин|h|hrs)", t)
    if m:
        val = _to_float(m.group(1))
        if val is not None:
            return val, 0.85
    m = re.search(r"спав\s+(\d+):(\d{2})", t)
    if m:
        h = int(m.group(1)); mins = int(m.group(2))
        return round(h + mins/60.0, 2), 0.9
    if "спав" in t or "сон" in t:
        return None, 0.5
    return None, 0.0


def _extract_work_minutes(text: str) -> Tuple[Optional[int], float]:
    t = text.lower()
    # patterns: працював 3 години, 120 хвилин, 2h
    m = re.search(r"(\d+)\s*(хв|хвилин)", t)
    if m:
        return int(m.group(1)), 0.85
    m = re.search(r"(\d+[\.,]?\d*)\s*(год|години|h|hrs)", t)
    if m:
        val = _to_float(m.group(1))
        if val is not None:
            return int(round(val * 60)), 0.8
    if any(w in t for w in ["працював", "робот", "кодив", "зустріч"]):
        return None, 0.5
    return None, 0.0


def _extract_water_liters(text: str) -> Tuple[Optional[float], float]:
    t = text.lower().replace(" ", "")
    # 2л, 2.0л, 1,5л, 2 літри, випив 2 л води
    m = re.search(r"(\d+[\.,]?\d*)\s*(л|літр(?:и)?|l)\b", text.lower())
    if not m:
        m = re.search(r"(\d+[\.,]?\d*)(?=л|літр|l)", t)
    if m:
        val = _to_float(m.group(1))
        if val is not None:
            return val, 0.85
    if any(w in text.lower() for w in ["вода", "випив", "пити", "гідратац"]):
        return None, 0.5
    return None, 0.0


def _extract_steps_count(text: str) -> Tuple[Optional[int], float]:
    """Витягує кількість кроків з тексту."""
    t = text.lower()
    # Patterns: 2000 кроків, пройшов 5000 кроків, 10000 steps
    patterns = [
        r"(\d+)\s*крок[іів]*",
        r"(\d+)\s*step[s]?",
        r"пройшов.*?(\d+).*?крок",
        r"зробив.*?(\d+).*?крок",
        r"пробіг.*?(\d+).*?крок"
    ]
    
    for pattern in patterns:
        m = re.search(pattern, t)
        if m:
            steps = int(m.group(1))
            if 100 <= steps <= 50000:  # realistic range
                return steps, 0.9
    
    return None, 0.0


def _extract_energy_level(text: str) -> Tuple[Optional[str], float]:
    """Витягує рівень енергії з тексту."""
    t = text.lower()
    # Високий рівень
    if any(w in t for w in ["повно енергії", "енергійний", "бадьорий", "активний", "потужно", "супер енергія"]):
        return "Високий", 0.85
    # Низький рівень  
    if any(w in t for w in ["немає сил", "втомлений", "виснажений", "без енергії", "слабкий", "втома"]):
        return "Низький", 0.85
    # Середній рівень
    if any(w in t for w in ["нормальна енергія", "середні сили", "енергії норм", "звичайний стан"]):
        return "Середній", 0.8
    # Контекстні підказки
    if any(w in t for w in ["енергія", "сили", "бадьор", "втом"]):
        return None, 0.4
    return None, 0.0


def _extract_stress_level(text: str) -> Tuple[Optional[str], float]:
    """Витягує рівень стресу з тексту."""
    t = text.lower()
    # Високий стрес
    if any(w in t for w in ["дуже стрес", "паніка", "тривог", "нервую", "переживаю", "стресую сильно"]):
        return "Високий", 0.85
    # Низький стрес
    if any(w in t for w in ["спокійний", "релакс", "мінімум стрес", "без стресу", "умиротворен"]):
        return "Низький", 0.85
    # Середній стрес
    if any(w in t for w in ["трохи стрес", "невеликий стрес", "стрес є", "напружен"]):
        return "Середній", 0.8
    # Контекстні підказки
    if any(w in t for w in ["стрес", "тривож", "спокій", "нерв"]):
        return None, 0.4
    return None, 0.0


def _extract_day_score(text: str) -> Tuple[Optional[str], float]:
    """Витягує загальну оцінку дня з тексту."""
    t = text.lower()
    # Відмінно
    if any(w in t for w in ["відмінний день", "чудовий день", "супер день", "ідеальний день", "день був топ"]):
        return "Відмінно", 0.9
    # Добре
    if any(w in t for w in ["добрий день", "гарний день", "непогано", "день вдався", "позитивний день"]):
        return "Добре", 0.85
    # Нормально
    if any(w in t for w in ["нормальний день", "звичайний день", "день як день", "так собі", "середній день"]):
        return "Нормально", 0.8
    # Погано
    if any(w in t for w in ["поганий день", "жахливий день", "важкий день", "день не вдався", "все погано"]):
        return "Погано", 0.85
    # Контекстні підказки
    if any(w in t for w in ["день був", "сьогодні було", "як день"]):
        return None, 0.3
    return None, 0.0


def _extract_sleep_quality(text: str) -> Tuple[Optional[str], float]:
    """Витягує якість сну з тексту."""
    t = text.lower()
    # Відмінна
    if any(w in t for w in ["спав чудово", "відмінний сон", "спав як немовля", "сон супер"]):
        return "Відмінна", 0.9
    # Добра
    if any(w in t for w in ["добре спав", "сон добрий", "виспався", "сон норм"]):
        return "Добра", 0.85
    # Середня
    if any(w in t for w in ["сон так собі", "спав середньо", "не дуже спав", "сон нормальний"]):
        return "Середня", 0.8
    # Погана
    if any(w in t for w in ["погано спав", "не спав", "бессонница", "сон жахливий", "не виспався"]):
        return "Погана", 0.85
    # Контекстні підказки
    if any(w in t for w in ["спав", "сон", "спати", "виспав"]):
        return None, 0.4
    return None, 0.0


def _extract_physical_activity_level(text: str) -> Tuple[Optional[str], float]:
    """Витягує рівень фізичної активності з тексту."""
    t = text.lower()
    # Високий
    if any(w in t for w in ["інтенсивне тренування", "важке тренування", "багато спорту", "активний день", "біг", "зал", "тренажерний", "кросфіт", "футбол", "баскетбол"]):
        return "Високий", 0.9
    # Вище середнього  
    if any(w in t for w in ["тренування", "спорт", "зарядка", "йога", "фітнес", "плавання", "велосипед", "теніс"]):
        return "Вище середнього", 0.85
    # Середній
    if any(w in t for w in ["прогулянка", "ходьба", "пішки", "легка активність", "домашні справи", "прибирання"]):
        return "Середній", 0.8
    # Помірний
    if any(w in t for w in ["мало рухався", "трохи ходив", "невелика активність"]):
        return "Помірний", 0.75
    # Низький
    if any(w in t for w in ["сидів", "лежав", "не рухався", "весь день за комп'ютером", "малорухливий", "без активності"]):
        return "Низький", 0.8
    return None, 0.0


def _extract_productivity_score(text: str) -> Tuple[Optional[str], float]:
    """Витягує оцінку ефективності з тексту."""
    t = text.lower()
    # Висока
    if any(w in t for w in ["дуже продуктивний", "все зробив", "багато встиг", "ефективний день", "результативний", "продуктивно", "все по плану"]):
        return "Висока", 0.9
    # Середня
    if any(w in t for w in ["нормально працював", "середня продуктивність", "щось зробив", "не все встиг", "так собі день"]):
        return "Середня", 0.85
    # Низька
    if any(w in t for w in ["нічого не зробив", "непродуктивний", "марно витратив час", "лінивий день", "прокрастинація", "нічого не встиг"]):
        return "Низька", 0.8
    return None, 0.0


def _extract_times_and_events(text: str) -> List[Dict[str, str]]:
    events: List[Dict[str, str]] = []
    # find times like 09:12 or 9:05
    for m in re.finditer(r"(?:о\s*)?(\d{1,2}[:\.](\d{2}))", text.lower()):
        ts = m.group(1).replace(".", ":")
        # naive: take the sentence around it
        start = max(0, text.rfind(".", 0, m.start()) + 1)
        end = text.find(".", m.end())
        if end == -1:
            end = len(text)
        sentence = text[start:end].strip()
        if sentence:
            events.append({"text": sentence, "timestamp": ts})
    # fallback: first sentence as key event
    if not events:
        first_end = text.find(".")
        snippet = text if first_end == -1 else text[:first_end+1]
        snippet = snippet.strip()
        if snippet:
            events.append({"text": snippet})
    return events[:3]


def _detect_categories(text: str) -> List[Tuple[str, float]]:
    t = text.lower()
    cats: List[Tuple[str, float]] = []
    def add(name: str, conf: float):
        if name not in [c for c, _ in cats]:
            cats.append((name, conf))
    # finance
    if any(w in t for w in ["витратив", "заплатив", "грн", "uah", "$", "eur", "євро", "рахунок", "покупк", "бюджет"]):
        add("finance", 0.8)
    # fitness
    if any(w in t for w in ["пробіг", "пробіж", "біг", "км", "тренув", "спорт", "зал", "віджиман", "присідан"]):
        add("fitness", 0.8)
    # tasks
    if any(w in t for w in ["зробити", "план", "todo", "to-do", "список", "задач", "завдан", "дедлайн", "deadline"]):
        add("tasks", 0.7)
    # work
    if any(w in t for w in ["робота", "проект", "зустріч", "міт", "код", "звіт", "джира", "jira", "таск"]):
        add("work", 0.7)
    # health
    if any(w in t for w in ["здоров", "лікар", "болит", "температур", "захвор", "самопочут"]):
        add("health", 0.6)
    # relationships
    if any(w in t for w in ["дружин", "дівчин", "хлопе", "син", "доньк", "дитин", "родин", "друг", "сварк", "стосун"]):
        add("relationships", 0.6)
    # mood/notes if text talks about feelings
    if any(w in t for w in ["настрій", "радіс", "сумн", "стрес", "тривог", "спокійн", "емоці", "почуваю"]):
        add("mood", 0.7)
    if not cats:
        add("notes", 0.5)
    return cats


def _detect_mood_and_score(text: str) -> Tuple[List[Dict[str, Any]], int, float]:
    t = text.lower()
    # explicit numeric score like "настрій 4 з 10" or "4/10"
    m = re.search(r"настр\w*\s*(\d+)[\s*/\\-]?(?:з|/)?\s*10", t)
    score: Optional[int] = None
    if m:
        try:
            s = int(m.group(1))
            if 1 <= s <= 10:
                score = s
        except Exception:
            pass
    if not score:
        m2 = re.search(r"\b(\d)\s*/\s*10\b", t)
        if m2:
            score = int(m2.group(1))
    # mood label keywords
    label = "neutral"
    label_conf = 0.5
    if any(w in t for w in ["щаслив", "радіс", "круто", "кайф", "супер", "класно", "добре"]):
        label, label_conf = "happy", 0.8
    if any(w in t for w in ["сумн", "жаль", "пригніч", "погано"]):
        label, label_conf = "sad", 0.8
    if any(w in t for w in ["стрес", "вигоран", "виснаж", "напряж"]):
        label, label_conf = "stressed", 0.85
    if any(w in t for w in ["тривог", "пережив", "нерв"]):
        label, label_conf = "anxious", 0.8
    if any(w in t for w in ["втом", "сонлив", "спати хоч", "задрім"]):
        label, label_conf = "tired", 0.75
    if any(w in t for w in ["спокійн", "рівн", "баланс"]):
        label, label_conf = "calm", 0.75

    if score is None:
        score = 7 if label in ["happy", "excited", "calm"] else 4 if label in ["sad", "stressed", "anxious", "tired"] else 6
    overall = max(1, min(10, score))
    moods = [{"label": label, "score": overall, "confidence": round(label_conf, 2)}]
    return moods, overall, label_conf


def _detect_productivity(text: str) -> Tuple[int, float]:
    t = text.lower()
    # direct numeric like "продуктивність 7/10"
    m = re.search(r"продуктивн\w*\s*(\d+)[\s*/\\-]?(?:з|/)?\s*10", t)
    if m:
        try:
            val = int(m.group(1))
            if 1 <= val <= 10:
                return val, 0.85
        except Exception:
            pass
    # keywords
    if any(w in t for w in ["встиг багато", "зробив багато", "ефективн", "сконцентр", "продуктивн день", "форсаж"]):
        return 8, 0.75
    if any(w in t for w in ["ледь щось", "нічого не", "прокраст", "розслаб", "втомився і не працював"]):
        return 3, 0.75
    if any(w in t for w in ["працював", "завдання", "таски", "зустріч", "дзвінок", "кодив"]):
        return 6, 0.6
    return 5, 0.5


def _extract_tags(text: str, categories: List[str]) -> List[str]:
    tags: List[str] = []
    for cat in categories:
        if cat not in tags:
            tags.append(cat)
    # add simple keywords as tags
    for word in ["сон", "пробіжка", "тренування", "витрати", "робота", "сім'я", "план", "нотатки"]:
        if word in text.lower() and word not in tags:
            tags.append(word)
    return tags[:8]


def _resolve_target_database(categories: List[str]) -> str:
    for c in categories:
        if c in DB_ROUTING:
            return DB_ROUTING[c]
    return DEFAULT_DB


def _parse_dates_uk(text: str, received_at_utc: str) -> Tuple[datetime, str, float, bool]:
    # returns (target_dt_kyiv, detected_text, confidence, ambiguous)
    t = text.lower()
    base_kyiv = _to_kyiv_date(received_at_utc)

    if any(w in t for w in ["вчора"]):
        return (base_kyiv - timedelta(days=1)).replace(hour=12, minute=0, second=0, microsecond=0), "вчора", 0.9, False
    if any(w in t for w in ["позавчора"]):
        return (base_kyiv - timedelta(days=2)).replace(hour=12, minute=0, second=0, microsecond=0), "позавчора", 0.9, False
    if any(w in t for w in ["завтра"]):
        return (base_kyiv + timedelta(days=1)).replace(hour=12, minute=0, second=0, microsecond=0), "завтра", 0.85, False
    if any(w in t for w in ["сьогодні", "сьодні", "сьогоднішній", "сьогоднішня"]):
        return base_kyiv.replace(hour=12, minute=0, second=0, microsecond=0), "сьогодні", 0.9, False

    detected_text = ""
    conf = 0.0
    ambiguous = False

    # Use dateparser if available
    candidates: List[Tuple[str, datetime]] = []
    if search_dates and dateparser:
        try:
            settings = {
                "TIMEZONE": "Europe/Kyiv",
                "RETURN_AS_TIMEZONE_AWARE": True,
                "PREFER_DAY_OF_MONTH": "first",
                "RELATIVE_BASE": base_kyiv,
                "LANGUAGE_DETECTION_CONFIDENCE_THRESHOLD": 0.0,
            }
            found = search_dates(text, languages=["uk", "ru", "en"], settings=settings) or []
            for frag, dt in found:
                if dt.tzinfo is None:
                    dt = dt.replace(tzinfo=base_kyiv.tzinfo)
                dt_k = dt.astimezone(KYIV_TZ)
                candidates.append((frag, dt_k))
        except Exception:
            candidates = []

    # fallback: DD.MM.YYYY, DD.MM (but avoid numbers that are clearly not dates)
    for m in re.finditer(r"\b(\d{1,2})[\.\-/](\d{1,2})(?:[\.\-/](\d{2,4}))?\b", text):
        full_match = m.group(0)
        day = int(m.group(1)); mon = int(m.group(2)); year = base_kyiv.year
        
        # Skip if this looks like steps count, distance, etc.
        context_before = text[max(0, m.start()-20):m.start()].lower()
        context_after = text[m.end():m.end()+20].lower()
        
        skip_keywords = ["крок", "step", "км", "метр", "л", "год", "хв", "сек", "гр", "кг", "₴", "$", "евро", "uah", "грн"]
        if any(kw in context_before + context_after for kw in skip_keywords):
            continue
            
        if m.group(3):
            y = int(m.group(3))
            # Skip years that look like step counts (>= 1000 but < 1900)
            if 1000 <= y < 1900:
                continue
            year = y if y > 31 else (2000 + y)
        try:
            dt = datetime(year, mon, day, tzinfo=KYIV_TZ)
            candidates.append((full_match, dt))
        except Exception:
            pass

    # choose most specific or latest
    if candidates:
        # Prefer those with year provided
        def score_cand(c: Tuple[str, datetime]) -> Tuple[int, datetime]:
            frag, dtt = c
            has_year = 1 if re.search(r"\d{4}", frag) else 0
            return (has_year, dtt)
        candidates.sort(key=score_cand, reverse=True)
        # If multiple dates far apart -> ambiguous
        unique_days = {d.date() for _, d in candidates}
        if len(unique_days) > 1:
            ambiguous = True
        detected_text = candidates[0][0]
        conf = 0.8 if re.search(r"\d{4}", detected_text) else 0.7
        return candidates[0][1], detected_text, conf, ambiguous

    # default: today (received_at in Kyiv)
    return base_kyiv.replace(hour=12, minute=0, second=0, microsecond=0), "", 0.7, False


def _short_summary(text: str, metrics: Dict[str, Any], cats: List[str], mood_score: int) -> str:
    bits: List[str] = []
    if metrics.get("sleep_hours"):
        bits.append(f"сон {metrics['sleep_hours']} год")
    if metrics.get("distance_km"):
        bits.append(f"пробіжка {metrics['distance_km']} км")
    if metrics.get("money_amount") and metrics["money_amount"]:
        a = metrics["money_amount"]["amount"]; c = metrics["money_amount"]["currency"]
        bits.append(f"витрати {a} {c}")
    if metrics.get("work_minutes"):
        bits.append(f"робота {metrics['work_minutes']} хв")
    cat_str = ", ".join(cats[:3]) if cats else "загальне"
    core = "; ".join(bits) if bits else "нотатки дня"
    return f"{core}; категорії: {cat_str}; настрій {mood_score}/10."


def _recommendations(metrics: Dict[str, Any], mood_score: int, cats: List[str]) -> List[str]:
    recs: List[str] = []
    if metrics.get("sleep_hours") is not None and metrics["sleep_hours"] is not None and metrics["sleep_hours"] < 7:
        recs.append("Ляж сьогодні раніше і вимкни екран за годину до сну.")
    if metrics.get("distance_km") and metrics["distance_km"]:
        recs.append("Після бігу виділи 5–10 хв на розтяжку і воду.")
    if metrics.get("money_amount") and metrics["money_amount"] and metrics["money_amount"]["amount"] and metrics["money_amount"]["amount"] > 0:
        recs.append("Занеси витрату в бюджет та переглянь цілі на тиждень.")
    # Прибираємо загальні рекомендації - повертаємо тільки конкретні
    return recs[:3]


def _generate_bro_reply(transcript: str, mood_score: int, productivity_label: str, categories: List[str], metrics: Dict[str, Any]) -> str:
    """Генерує персональну відповідь як найкращий друг"""
    try:
        # Створюємо контекстний промпт для ШІ
        context_parts = []
        
        # Аналіз настрою
        if mood_score >= 8:
            context_parts.append("Друг в відмінному настрої")
        elif mood_score >= 6:
            context_parts.append("Друг в гарному настрої") 
        elif mood_score >= 4:
            context_parts.append("Друг в нейтральному настрої")
        else:
            context_parts.append("Друг в поганому настрої, потребує підтримки")
            
        # Аналіз продуктивності
        if productivity_label == "Висока":
            context_parts.append("був дуже продуктивний")
        elif productivity_label == "Середня":
            context_parts.append("мав середню продуктивність")
        else:
            context_parts.append("мав низьку продуктивність")
            
        # Спеціальні категорії
        if "fitness" in categories:
            context_parts.append("займався спортом")
        if "work" in categories:
            context_parts.append("працював")
        if "health" in categories:
            context_parts.append("турбується про здоров'я")
            
        # Метрики
        if metrics.get("sleep_hours") and metrics["sleep_hours"] < 6:
            context_parts.append("мало спав")
        if metrics.get("water_liters") and metrics["water_liters"] >= 2:
            context_parts.append("добре п'є воду")
            
        context = ", ".join(context_parts)
        
        # Промпт для ШІ
        prompt = f"""
<context>
<role>Ти мій корешь і відповідаєш як найближчий товариш</role>
<language>Українська</language>
<tone>Дружній "бро" стиль із чорним гумором, сарказмом, жартами. БЕЗ піднятого пальця!</tone>
</context>

<user_input>
<message>"{transcript[:200]}"</message>
<background_context>{context}</background_context>
</user_input>

<response_guidelines>
<analysis>
- Проаналізуй емоційний стан та контекст
- Визнач ключові моменти з повідомлення
- Оціни продуктивність/настрій/енергію
</analysis>

<response_strategy>
<if condition="поганий настрій">Підтримай, заспокій, дай розгорнуту пораду та аналітику</if>
<if condition="хороший настрій">Похвали, підбадьор, дай розгорнуту пораду та аналітику</if>
<if condition="втома">Дай пораду щодо відпочинку, розгорнуту аналітику</if>
<if condition="продуктивність">Відзнач досягнення, дай розгорнуту пораду та аналітику</if>
</response_strategy>

<constraints>
<max_sentences>5</max_sentences>
<humor>Використовуй чорний гумор, сарказм, жарти з моїх вчинків</humor>
<style>Корешівський тон без офіційності</style>
</constraints>
</response_guidelines>

"""

        chat = groq_client.chat.completions.create(
            model=settings.groq_chat_model,
            messages=[
                {"role": "system", "content": """
<personality>
<role>Ти мій найближчий корешь і товариш</role>
<communication_style>Дружній "бро" стиль спілкування</communication_style>
<tone>Чорний гумор, сарказм, жарти зі мною та моїх вчинків</tone>
<restrictions>БЕЗ піднятого пальця, емодзі типу 👍, офіційності, лекцій</restrictions>
</personality>

<response_approach>
<analysis>Аналізуй мій емоційний стан, енергію, продуктивність</analysis>
<advice>Давай розгорнуті, практичні поради</advice>
<support>Підтримай якщо погано, похвали якщо добре</support>
<humor>Використовуй жарти для розрядки та мотивації</humor>
</response_approach>

<language>Українська, корешівський сленг</language>
"""},
                {"role": "user", "content": prompt},
            ],
            temperature=0.7,
            max_tokens=300,
        )
        
        reply = chat.choices[0].message.content.strip()
        
        # Додаємо емодзі залежно від настрою
        if mood_score >= 8:
            reply = f"😎 {reply}"
        elif mood_score >= 6:
            reply = f"👍 {reply}" 
        elif mood_score >= 4:
            reply = f"🤝 {reply}"
        else:
            reply = f"🤗 {reply}"
            
        return reply[:500]  # Обмеження довжини
        
    except Exception as e:
        # Фолбек відповіді якщо ШІ не працює
        print(f"[BroReply] ❌ Помилка генерації: {e}")
        
        if mood_score >= 7:
            return "😎 Бро, круто! Тримаєш планку, пишаюся тобою! 💪"
        elif mood_score >= 5:
            return "👍 Все норм, бро! Крок за кроком до мети. Я з тобою! 🤝"
        elif mood_score >= 3:
            return "🤗 Бро, буває... Головне не зупинятися. Завтра буде краще! 💙"
        else:
            return "🤗 Тримайся, бро! Важкі дні роблять нас сильнішими. Я поруч! 💪❤️"


def _compute_confidence_overall(date_conf: float, mood_conf: float, cats: List[Tuple[str, float]], metrics_confs: List[float]) -> float:
    parts = [date_conf, mood_conf]
    if cats:
        parts.append(sum(c for _, c in cats) / len(cats))
    if metrics_confs:
        parts.append(sum(metrics_confs) / len(metrics_confs))
    avg = sum(parts) / len(parts)
    return round(max(0.0, min(1.0, avg)), 2)


def _extract_smart_metrics_with_groq(transcript: str) -> Dict[str, Any]:
    """Використовує Groq AI для розумного витягування метрик замість regex."""
    system_prompt = """
<task>
<objective>Витягни метрики та розумні нотатки з українського тексту</objective>
<output_format>JSON з ТІЛЬКИ згаданими значеннями (null для відсутніх)</output_format>
</task>

<metrics_extraction>
<numeric_metrics>
<sleep_hours type="number">Конвертуй текст: 'вісім'=8, 'сім'=7, 'пів'=0.5, etc.</sleep_hours>
<steps_count type="number">Конвертуй: 'тисяч'=*1000, 'п'ять тисяч'=5000, etc.</steps_count>
<water_liters type="number">Конвертуй: 'одного'=1, 'пів'=0.5, 'літр'=1, etc.</water_liters>
<mood_score type="number">Шкала 1-10 на основі емоційного стану</mood_score>
</numeric_metrics>

<categorical_metrics>
<physical_activity_level>низький|помірний|середній|вище_середнього|високий</physical_activity_level>
<productivity_score>низька|середня|висока</productivity_score>
<energy_level>низький|середній|високий</energy_level>
</categorical_metrics>
</metrics_extraction>

<smart_notes_generation>
<purpose>ДЕТАЛЬНІ швидкі нотатки українською - витягни найважливіше з дня</purpose>
<content_categories>
<achievements>Конкретні досягнення та зроблені справи</achievements>
<insights>Важливі думки, ідеї, відкриття</insights>
<future_plans>Плани на майбутнє, цілі</future_plans>
<interactions>Зустрічі, розмови, навчання</interactions>
<problem_solving>Проблеми що виникли та їх рішення</problem_solving>
<emotional_moments>Емоційні моменти та висновки</emotional_moments>
</content_categories>
<format>2-4 речення, структуровано, фокус на дії та результати</format>
</smart_notes_generation>

<examples>
<number_conversion>'5 тисяч кроків' → steps_count: 5000</number_conversion>
<smart_notes_example>Завершив презентацію для клієнта - отримав позитивний фідбек. Вивчив нову функцію в Figma для автоматизації дизайну. Домовився про зустріч з ментором на четвер. Зрозумів що потрібно більше часу планувати на складні таски.</smart_notes_example>
</examples>
"""
    
    try:
        response = groq_client.chat.completions.create(
            model=settings.groq_chat_model,
            messages=[
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": transcript}
            ],
            temperature=0.1,
            max_tokens=500,
            response_format={"type": "json_object"}
        )
        
        content = response.choices[0].message.content.strip()
        parsed = json.loads(content)
        
        # Convert strings to proper types
        result = {}
        for key, value in parsed.items():
            if value is not None:
                if key in ['sleep_hours', 'water_liters', 'mood_score']:
                    try:
                        result[key] = float(value)
                    except (ValueError, TypeError):
                        result[key] = None
                elif key in ['steps_count']:
                    try:
                        result[key] = int(value)
                    except (ValueError, TypeError):
                        result[key] = None
                elif key == 'smart_notes':
                    # Clean up smart notes - ensure it's a proper string
                    result[key] = str(value).strip() if value and str(value).strip() else None
                else:
                    result[key] = value
        
        return result
        
    except Exception as e:
        print(f"Groq extraction failed: {e}")
        return {}


def analyze_transcript_to_instruction(payload: Dict[str, Any]) -> Dict[str, Any]:
    # Input extraction
    transcript = str(payload.get("transcript", "") or "").strip()
    message_id = str(payload.get("message_id", "") or "").strip()
    user_id = str(payload.get("user_id", "") or "").strip()
    received_at = str(payload.get("received_at", "") or "").strip()

    if not transcript or not message_id or not user_id or not received_at:
        # minimal invalid payload handling -> clarify
        now_kyiv = _to_kyiv_date(datetime.now(timezone.utc).isoformat())
        return {
            "idempotency_key": _build_idempotency_key(user_id, message_id, transcript or "-"),
            "action": "clarify",
            "target_date": now_kyiv.date().isoformat(),
            "detected_date_text": "",
            "date_confidence": 0.0,
            "moods": [{"label": "neutral", "score": 5, "confidence": 0.2}],
            "overall_mood_score": 5,
            "productivity_score": {"value": 5, "confidence": 0.2},
            "categories": [{"name": "other", "confidence": 0.2}],
            "tags": [],
            "numeric_metrics": {
                "distance_km": None,
                "money_amount": None,
                "sleep_hours": None,
                "work_minutes": None,
                "water_liters": None
            },
            "structured_data": {
                "energy_level": None,
                "stress_level": None,
                "day_score": None,
                "sleep_quality": None
            },
            "key_events": [],
            "short_summary": "",
            "recommendations": [],
            "notion_instructions": {},
            "raw_transcript": transcript,
            "source": {"type": "telegram", "user_id": user_id, "message_id": message_id, "received_at": received_at},
            "confidence_overall": 0.1
        }

    idem_key = _build_idempotency_key(user_id, message_id, transcript)
    already = _idempotency_check_and_mark(idem_key)

    # Simplified date logic: use today unless user specifically mentioned another date
    base_kyiv = _to_kyiv_date(received_at)
    
    # Check if user mentioned specific dates (simple keywords)
    t = transcript.lower()
    if any(w in t for w in ["вчора", "позавчора"]):
        if "вчора" in t:
            target_dt = (base_kyiv - timedelta(days=1)).replace(hour=12, minute=0, second=0, microsecond=0)
            detected_date_text = "вчора"
        else:
            target_dt = (base_kyiv - timedelta(days=2)).replace(hour=12, minute=0, second=0, microsecond=0)
            detected_date_text = "позавчора"
        date_confidence = 0.9
    elif "завтра" in t:
        target_dt = (base_kyiv + timedelta(days=1)).replace(hour=12, minute=0, second=0, microsecond=0)
        detected_date_text = "завтра"
        date_confidence = 0.85
    else:
        # Default: today
        target_dt = base_kyiv.replace(hour=12, minute=0, second=0, microsecond=0)
        detected_date_text = "сьогодні"
        date_confidence = 0.95
    
    target_date_str = target_dt.date().isoformat()

    # Use Groq AI for smart extraction instead of regex
    groq_metrics = _extract_smart_metrics_with_groq(transcript)
    
    # Legacy metrics (keep money, distance, work for now)
    money_amount, money_currency, money_conf = _extract_money(transcript)
    distance_km, dist_conf = _extract_distance_km(transcript)
    work_minutes, work_conf = _extract_work_minutes(transcript)
    
    # Smart AI-extracted metrics (high confidence)
    sleep_hours = groq_metrics.get("sleep_hours")
    sleep_conf = 0.95 if sleep_hours is not None else 0.0
    
    water_liters = groq_metrics.get("water_liters")
    water_conf = 0.95 if water_liters is not None else 0.0
    
    steps_count = groq_metrics.get("steps_count")
    steps_conf = 0.95 if steps_count is not None else 0.0

    # Structured data extraction (AI-powered)
    energy_level = groq_metrics.get("energy_level") or _extract_energy_level(transcript)[0]
    energy_conf = 0.9 if energy_level else 0.0
    
    stress_level, stress_conf = _extract_stress_level(transcript)
    day_score, day_score_conf = _extract_day_score(transcript)
    
    sleep_quality, sleep_quality_conf = _extract_sleep_quality(transcript)
    physical_activity_level = groq_metrics.get("physical_activity_level")
    physical_activity_conf = 0.9 if physical_activity_level else 0.0
    
    productivity_score = groq_metrics.get("productivity_score") 
    productivity_conf = 0.9 if productivity_score else 0.0
    
    # Smart notes extraction  
    smart_notes = groq_metrics.get("smart_notes")

    numeric_metrics: Dict[str, Any] = {
        "distance_km": distance_km if distance_km is not None else None,
        "money_amount": ({"amount": money_amount, "currency": money_currency} if money_amount is not None and money_currency else None),
        "sleep_hours": sleep_hours if sleep_hours is not None else None,
        "work_minutes": work_minutes if work_minutes is not None else None,
        "water_liters": water_liters if water_liters is not None else None,
        "steps_count": steps_count if steps_count is not None else None,
    }

    structured_data: Dict[str, Any] = {
        "energy_level": energy_level,
        "stress_level": stress_level,
        "day_score": day_score,
        "sleep_quality": sleep_quality,
        "physical_activity_level": physical_activity_level,
        "productivity_score": productivity_score,
        "smart_notes": smart_notes
    }

    # Mood
    moods, overall_mood_score, mood_conf = _detect_mood_and_score(transcript)

    # Categories
    cat_pairs = _detect_categories(transcript)
    categories = [{"name": name if name in CATEGORY_VOCAB else "other", "confidence": round(conf, 2)} for name, conf in cat_pairs]
    cat_names = [c["name"] for c in categories]
    if not cat_names:
        categories = [{"name": "other", "confidence": 0.5}]
        cat_names = ["other"]

    # Productivity 
    prod_value, prod_conf = _detect_productivity(transcript)

    # Tags
    tags = _extract_hashtags_and_keywords(transcript)

    # Key events
    key_events = _extract_times_and_events(transcript)

    # Short summary
    short_summary = _short_summary(transcript, numeric_metrics, cat_names, overall_mood_score)

    # Recommendations
    recommendations = _recommendations(numeric_metrics, overall_mood_score, cat_names)

    # Prepare enhanced page title with more context
    page_title = f"{target_date_str}"
    if energy_level:
        page_title += f" — {energy_level} енергія"
    elif overall_mood_score >= 7:
        page_title += " — ☀️"
    elif overall_mood_score <= 3:
        page_title += " — ⛅"
    else:
        page_title += " — 😐"

    # Build blocks to append to page
    append_blocks: List[Dict[str, Any]] = []
    
    # Main content: тільки чистий текст, що написав користувач
    append_blocks.append({"type": "paragraph", "text": transcript})

    # Child entries for finance/fitness
    create_child_entries: List[Dict[str, Any]] = []
    if numeric_metrics.get("money_amount"):
        ma = numeric_metrics["money_amount"]
        create_child_entries.append({
            "title": f"Expense {target_date_str}",
            "properties": {
                "Date": target_date_str,
                "Amount": ma["amount"],
                "Currency": ma["currency"],
                "Category": "Finance"
            },
            "content_blocks": [
                {"type": "paragraph", "text": transcript[:500]}
            ]
        })
    if numeric_metrics.get("distance_km"):
        create_child_entries.append({
            "title": f"Run {target_date_str}",
            "properties": {
                "Date": target_date_str,
                "Distance (km)": numeric_metrics["distance_km"],
                "Category": "Fitness"
            },
            "content_blocks": [
                {"type": "paragraph", "text": "Автоматично зафіксована пробіжка."}
            ]
        })

    # Notion routing
    target_db = _resolve_target_database(cat_names)

    notion_instructions = {
        "target_database": target_db,
        "upsert": {
            "search_by": "date",
            "page_title": page_title,
            "properties": {
                "Date": target_date_str,
                "Mood": [m["label"] for m in moods],
                "Mood Score": overall_mood_score,
                "Productivity": prod_value,
                "Tags": tags,
                "Summary": short_summary,
                # Add structured data to properties
                "Energy Level": energy_level,
                "Stress Level": stress_level,
                "Day Score": day_score,
                "Sleep Quality": sleep_quality,
                # Add categories for physical activity
                "Categories": cat_names
            },
            "append_blocks": append_blocks,
            "create_child_entries": create_child_entries
        },
        "update_rules": {
            "mood": "average",
            "productivity": "average",
            "summary": "append",
            "tags": "union",
            "water_liters": "accumulate"
        }
    }

    # Clarifications
    clarify_needed = False
    clarify_text = None
    # Date ambiguity
    if date_confidence < 0.5:
        clarify_needed = True
        clarify_text = "Ти маєш на увазі сьогодні чи іншу дату?"
    # Essential numeric (money) ambiguity
    finance_mentioned = any(c["name"] == "finance" for c in categories)
    if finance_mentioned and numeric_metrics.get("money_amount") is None:
        if any(w in transcript.lower() for w in ["витратив", "заплатив", "рахунок", "покупк", "бюджет", "грн", "uah", "$", "eur", "євро", "₴", "€"]):
            clarify_needed = True
            clarify_text = (clarify_text + " \n" if clarify_text else "") + "Скільки саме ти витратив і в якій валюті? Напиши, напр., '200 грн'."

    # Action selection
    if clarify_needed:
        action = "clarify"
        notion_obj: Dict[str, Any] = {}
    else:
        action = "upsert_daily_page"
        notion_obj = notion_instructions

    # Confidence overall
    conf_overall = _compute_confidence_overall(
        date_confidence,
        mood_conf,
        cat_pairs,
        [c for c in [money_conf, dist_conf, sleep_conf, work_conf, water_conf, energy_conf, stress_conf, day_score_conf, sleep_quality_conf] if c > 0]
    )

    # Генеруємо персональну відповідь як найкращий друг
    productivity_label = structured_data.get("productivity_score", "Середня")
    cat_names = [c["name"] for c in categories]
    bro_reply = _generate_bro_reply(transcript, overall_mood_score, productivity_label, cat_names, numeric_metrics)

    # Final response
    return {
        "idempotency_key": idem_key,
        "action": action,
        "target_date": target_date_str,
        "detected_date_text": detected_date_text,
        "date_confidence": date_confidence,
        "moods": moods,
        "overall_mood_score": overall_mood_score,
        "productivity_score": {"value": prod_value, "confidence": prod_conf},
        "categories": categories,
        "tags": tags,
        "numeric_metrics": numeric_metrics,
        "structured_data": structured_data,
        "key_events": key_events,
        "short_summary": short_summary,
        "recommendations": recommendations,
        "bro_reply": bro_reply,
        "notion_instructions": notion_obj,
        "raw_transcript": transcript,
        "source": {"type": "telegram", "user_id": user_id, "message_id": message_id, "received_at": received_at},
        "confidence_overall": conf_overall
    }

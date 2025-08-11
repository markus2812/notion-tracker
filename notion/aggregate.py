from __future__ import annotations

from typing import Any, Dict, List


def aggregate_daily_entries(entries: List[Dict[str, Any]], field_map: Dict[str, str]) -> Dict[str, Any]:
    if not entries:
        return {}

    aggregated: Dict[str, Any] = {
        "entry_count": len(entries),
        "mood_texts": [],
        "productivities": [],
        "categories": set(),
        "tips": [],
        "water_total": 0.0,
        "day_scores": [],
        "sleep_qualities": [],
        "energy_levels": [],
        "stress_levels": [],
    }

    for entry in entries:
        props = entry.get("properties", {})

        mood_prop = props.get(field_map.get("mood_text"))
        if mood_prop and mood_prop.get("rich_text"):
            mood_text = "".join([t.get("plain_text", "") for t in mood_prop["rich_text"]]).strip()
            if mood_text:
                aggregated["mood_texts"].append(mood_text)

        prod_prop = props.get(field_map.get("productivity_score"))
        if prod_prop and prod_prop.get("select"):
            aggregated["productivities"].append(prod_prop["select"]["name"])

        cat_prop = props.get(field_map.get("physical_activity"))
        if cat_prop and cat_prop.get("multi_select"):
            for cat in cat_prop["multi_select"]:
                aggregated["categories"].add(cat["name"])

        notes_prop = props.get(field_map.get("notes"))
        if notes_prop and notes_prop.get("rich_text"):
            text = "".join([t.get("plain_text", "") for t in notes_prop["rich_text"]]).strip()
            if text:
                aggregated["tips"].append(text)

        water_prop = props.get(field_map.get("water_liters"))
        if water_prop and water_prop.get("number") is not None:
            aggregated["water_total"] += float(water_prop["number"]) or 0.0

        for field, key in [
            ("day_score", "day_scores"),
            ("sleep_quality", "sleep_qualities"),
            ("energy_level", "energy_levels"),
            ("stress_level", "stress_levels"),
        ]:
            prop = props.get(field_map.get(field))
            if prop and prop.get("select"):
                aggregated[key].append(prop["select"]["name"])

    return aggregated


def average_select(values: List[str], value_map: Dict[str, int]) -> str | None:
    if not values:
        return None
    avg_val = sum(value_map.get(v, 0) for v in values) / len(values)
    # pick the highest threshold <= avg
    best_name = None
    best_threshold = -1
    for name, threshold in value_map.items():
        if threshold <= avg_val and threshold > best_threshold:
            best_name, best_threshold = name, threshold
    return best_name or next(iter(value_map.keys()), None)

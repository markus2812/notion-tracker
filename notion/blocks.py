from __future__ import annotations

from typing import List, Dict, Any
import json
import requests


def build_paragraph(text: str) -> Dict[str, Any]:
    return {
        "object": "block",
        "type": "paragraph",
        "paragraph": {"rich_text": [{"type": "text", "text": {"content": text[:1800]}}]},
    }


def build_heading(text: str, level: int = 2) -> Dict[str, Any]:
    key = f"heading_{level}"
    return {
        "object": "block",
        "type": key,
        key: {"rich_text": [{"type": "text", "text": {"content": text[:200]}}]},
    }


def build_bulleted_items(items: List[str]) -> List[Dict[str, Any]]:
    out: List[Dict[str, Any]] = []
    for it in items:
        out.append({
            "object": "block",
            "type": "bulleted_list_item",
            "bulleted_list_item": {"rich_text": [{"type": "text", "text": {"content": str(it)[:700]}}]},
        })
    return out


def append_blocks(api_base_url: str, page_id: str, headers: Dict[str, str], blocks: List[Dict[str, Any]]) -> None:
    if not blocks:
        return
    try:
        resp = requests.patch(
            f"{api_base_url}/blocks/{page_id}/children",
            headers=headers,
            data=json.dumps({"children": blocks}),
            timeout=30,
        )
        if resp.status_code not in (200, 201):
            print(f"[Blocks] ⚠️ Children append HTTP {resp.status_code}: {resp.text}")
    except Exception as e:
        print(f"[Blocks] ⚠️ Не вдалося додати блоки: {e}")

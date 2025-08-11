"""
MCP-based helpers for dynamic Notion operations
"""
from typing import Dict, List, Optional, Any


def get_database_schema_via_mcp(database_id: str) -> Optional[Dict[str, Any]]:
    """
    Отримує схему бази через MCP замість хардкодених значень
    """
    try:
        # Тут буде MCP виклик для отримання схеми
        # Поки що заглушка - потім допишемо
        return None
    except Exception:
        return None


def validate_select_option(database_id: str, field_name: str, option_value: str) -> bool:
    """
    Перевіряє чи існує опція в select/multi-select полі через MCP
    """
    try:
        schema = get_database_schema_via_mcp(database_id)
        if not schema:
            return True  # Fallback - дозволяємо якщо не можемо перевірити
        
        properties = schema.get("properties", {})
        field_info = properties.get(field_name, {})
        field_type = field_info.get("type")
        
        if field_type == "select":
            options = field_info.get("select", {}).get("options", [])
            return any(opt.get("name") == option_value for opt in options)
        elif field_type == "multi_select":
            options = field_info.get("multi_select", {}).get("options", [])
            return any(opt.get("name") == option_value for opt in options)
        
        return True
    except Exception:
        return True  # Fallback


def get_available_options(database_id: str, field_name: str) -> List[str]:
    """
    Отримує всі доступні опції для поля через MCP
    """
    try:
        schema = get_database_schema_via_mcp(database_id)
        if not schema:
            return []
        
        properties = schema.get("properties", {})
        field_info = properties.get(field_name, {})
        field_type = field_info.get("type")
        
        if field_type == "select":
            options = field_info.get("select", {}).get("options", [])
            return [opt.get("name", "") for opt in options]
        elif field_type == "multi_select":
            options = field_info.get("multi_select", {}).get("options", [])
            return [opt.get("name", "") for opt in options]
        
        return []
    except Exception:
        return []


def smart_category_mapping(categories: List[str], database_id: str, field_name: str) -> List[str]:
    """
    Розумне мапування категорій на основі реальних опцій в базі
    """
    available_options = get_available_options(database_id, field_name)
    if not available_options:
        # Fallback до старої логіки
        category_map = {
            "fitness": "Високий",
            "health": "Середній", 
            "work": "Помірний",
            "relationships": "Середній",
            "finance": "Низький",
            "mood": "Низький",
            "tasks": "Помірний",
            "notes": "Низький"
        }
        return [category_map.get(cat, "Середній") for cat in categories]
    
    # Розумне мапування на базі доступних опцій
    mapped_options = []
    for cat in categories:
        if cat == "fitness":
            # Для фітнесу шукаємо найвищий рівень
            if "Високий" in available_options:
                mapped_options.append("Високий")
            elif "Вище середнього" in available_options:
                mapped_options.append("Вище середнього")
            else:
                mapped_options.append(available_options[0] if available_options else "Середній")
        elif cat in ["work", "tasks"]:
            # Для роботи - помірний рівень
            if "Помірний" in available_options:
                mapped_options.append("Помірний") 
            elif "Середній" in available_options:
                mapped_options.append("Середній")
            else:
                mapped_options.append(available_options[0] if available_options else "Середній")
        elif cat in ["finance", "mood", "notes"]:
            # Для пасивних категорій - низький рівень
            if "Низький" in available_options:
                mapped_options.append("Низький")
            elif "Середній" in available_options:
                mapped_options.append("Середній") 
            else:
                mapped_options.append(available_options[-1] if available_options else "Середній")
        else:
            # За замовчуванням - середній
            if "Середній" in available_options:
                mapped_options.append("Середній")
            else:
                mapped_options.append(available_options[0] if available_options else "Середній")
    
    return mapped_options

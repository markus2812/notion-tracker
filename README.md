# AI Mood & Productivity Tracker (Telegram Bot)

A production-ready Telegram bot that analyzes your daily mood and productivity:
- **Accepts text and voice messages** in Ukrainian
- **Transcribes voice** with Groq Whisper
- **AI Analysis** of mood, productivity, and life categories
- **Smart Notion Integration** with automatic database management
- **🔥 Daily Aggregation**: Groups records by date and creates daily summaries
- **📊 Smart Metrics**: Combines numerical values and averages ratings automatically

## 🆕 New Features

### Daily Records Aggregation
- **Auto-grouping**: All entries for the same day are automatically grouped
- **Smart Summaries**: Creates a master record with aggregated data
- **Numerical Addition**: Water intake (2L + 0.5L = 2.5L), exercise time, etc.
- **Rating Averaging**: Sleep quality, energy levels, stress - all averaged intelligently
- **Combined Tips**: Merges all daily tips into a comprehensive summary

### Example:
```
Day entries:
📝 "Випив 2 літри води, настрій відмінний"
📝 "Ще 0.5 літра води під час тренування"
📝 "Загалом день був добрий"

↓ Creates summary record ↓

📊 Самарі дня 28.12 (3 записів)
💧 Загальна вода: 2.5 літра
⭐ Середня оцінка дня: Добре
🎯 Усереднена продуктивність: Висока
📝 Об'єднані поради та спостереження
```

## Tech Stack

- **Python 3.10+** with async/await patterns
- **python-telegram-bot** for Telegram API
- **Groq API** with openai/gpt-oss-20b model
- **Notion API** for smart database management
- **Whisper** for voice transcription
- **python-dotenv** for configuration

## Project Structure
```
.
├── bot.py                    # Telegram handlers and main bot logic
├── analysis.py               # AI analysis and audio transcription
├── notion_client.py          # Notion API integration with aggregation
├── config.py                 # Configuration and settings management
├── test_daily_summary.py     # Testing script for aggregation features
├── update_database_schema.py # Database schema migration utility
├── requirements.txt
├── .env                      # Your secrets (not committed)
└── README.md
```

## Key Features

- **AI-Powered Analysis**: Uses Groq GPT-OSS-20B for sophisticated mood and productivity analysis
- **Voice & Text Support**: Handles both text messages and voice recordings with automatic transcription  
- **Smart Notion Integration**: Automatically creates and manages Notion databases with proper field mapping
- **🔥 Daily Aggregation**: **NEW!** Automatically groups records by date and creates daily summaries
- **📊 Smart Summaries**: Combines numerical values (water intake: 2L + 0.5L = 2.5L) and averages ratings
- **Ukrainian Language Support**: Optimized for Ukrainian language input and responses
- **Mood Detection**: Identifies 6 mood states (happy, sad, stressed, neutral, anxious, excited)
- **Productivity Tracking**: Categorizes productivity levels (high, medium, low)
- **Category Classification**: Automatically sorts entries into health, work, relationships, general
- **Personalized Tips**: Provides contextual advice based on mood and productivity analysis
- **Metric Extraction**: Automatically extracts numerical metrics (water intake, sleep quality, etc.)
- **Database Management**: Smart database selection and creation based on categories

## Setup

### 1. Clone and Setup Environment
```bash
git clone <repository-url>
cd notion-tracker
python -m venv .venv
source .venv/bin/activate  # On Windows: .venv\Scripts\activate
```

### 2. Install Dependencies
```bash
pip install -r requirements.txt
```

### 3. Environment Configuration
Create a `.env` file with:
```env
# Telegram Bot
TELEGRAM_BOT_TOKEN=your_telegram_bot_token

# Groq AI
GROQ_API_KEY=your_groq_api_key
GROQ_CHAT_MODEL=openai/gpt-oss-20b
GROQ_WHISPER_MODEL=whisper-large-v3-turbo

# Notion Integration
NOTION_API_KEY=your_notion_integration_token
NOTION_VERSION=2022-06-28
NOTION_PARENT_PAGE_ID=your_page_id_for_databases
NOTION_DEFAULT_DATABASE_ID=your_default_database_id
```

### 4. Notion Setup
1. Create a Notion integration at https://www.notion.so/my-integrations
2. Get your integration token (NOTION_API_KEY)
3. Share a page with your integration (for NOTION_PARENT_PAGE_ID)
4. Run the schema updater: `python update_database_schema.py`

### 5. Test the Setup
```bash
# Test aggregation functionality
python test_daily_summary.py

# Start the bot
python bot.py
```

## Usage

### Basic Commands
- `/start` - Welcome message and feature overview
- `/help` - Detailed help with all features
- `/summary` - Manually create/update daily summary

### Text Messages
Send any text describing your mood, activities, or thoughts:
```
"Випив 2 літри води сьогодні, настрій відмінний, тренувався 30 хвилин"
```

### Voice Messages
Record voice messages in Ukrainian - they'll be automatically transcribed and analyzed.

### Daily Aggregation
The bot automatically:
1. **Groups entries** by date
2. **Creates summary records** with 📊 prefix
3. **Combines numerical metrics** (water, exercise time, etc.)
4. **Averages rating metrics** (mood, energy, sleep quality)
5. **Merges tips and advice** from all daily entries

### Extracted Metrics
The AI automatically detects and extracts:
- 💧 **Water intake**: "випив 2 літри води" → 2.0L
- 😴 **Sleep quality**: "спав добре" → "Добра"
- ⚡ **Energy level**: "енергії мало" → "Низький"  
- ⭐ **Day rating**: "день був відмінний" → "Відмінно"
- 😰 **Stress level**: "стресу багато" → "Високий"

## Database Schema

The bot creates Notion databases with these fields:
- **Назва** (Title): Auto-generated entry name
- **Дата** (Date): Entry date
- **Настрій (опис)** (Rich Text): Mood description
- **Оцінка ефективності** (Select): Productivity level
- **Нотатки** (Rich Text): AI tips and advice
- **Оцінка дня** (Select): Day rating
- **Якість сну** (Select): Sleep quality  
- **Рівень енергії** (Select): Energy level
- **Фізична активність** (Multi-select): Categories
- **Кількість води (л)** (Number): Water intake in liters
- **Стрес рівень** (Select): Stress level
- **🔥 Самарі дня** (Checkbox): Marks summary records
- **🔥 Кількість записів** (Number): Number of aggregated entries

## Testing

```bash
# Test aggregation logic
python test_daily_summary.py

# Update database schema (if needed)
python update_database_schema.py
```

## Deployment

For production deployment:
1. Set up environment variables on your hosting platform
2. Ensure Python 3.10+ is available
3. Install dependencies: `pip install -r requirements.txt`
4. Run: `python bot.py`

## Troubleshooting

### Common Issues

**"Could not find property"**: Run `python update_database_schema.py` to add missing fields

**"Validation error"**: Check your Notion integration permissions and database sharing

**"API Key invalid"**: Verify your `.env` file contains correct tokens

### Development

```bash
# Test aggregation without creating real entries
python -c "from test_daily_summary import test_aggregation_logic; test_aggregation_logic()"

# Check database schema
python -c "from notion_client import NotionClient; nc = NotionClient(); print(nc.default_database_id)"
```

## License

MIT License - feel free to use and modify for your projects!

## Hybrid Voice-to-Notion Journal (JSON інструкції)

Додано модуль `hybrid_journal_analysis.py`, який перетворює транскрипт (Whisper) у детерміновану JSON-інструкцію для Notion:

- Визначає дату (Europe/Kyiv), категорії, настрій, продуктивність, числові метрики
- Формує `notion_instructions` для upsert'у щоденної сторінки, блоків і дочірніх entries
- Повертає `idempotency_key` та `confidence`-поля
- У випадку неоднозначності повертає `action: "clarify"` з `clarify_text`

Швидкий тест у боті:
- Надішли повідомлення з текстом, що починається з `/json ...` — у відповідь отримаєш чистий JSON.

Локальний приклад:

```bash
python3 - << 'PY'
from hybrid_journal_analysis import analyze_transcript_to_instruction
from datetime import datetime, timezone
payload = {
  "transcript": "Сьогодні я погано спав, 5 годин. Зробив 5 км пробіжки і витратив 200 грн на бензин. Настрій 4 з 10.",
  "message_id": "m1",
  "user_id": "u1",
  "received_at": datetime.now(timezone.utc).isoformat().replace('+00:00','Z')
}
import json
print(json.dumps(analyze_transcript_to_instruction(payload), ensure_ascii=False, indent=2))
PY
```

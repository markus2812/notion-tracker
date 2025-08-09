# AI Mood & Productivity Tracker (Telegram Bot)

A production-ready Telegram bot that:
- Accepts text and voice messages
- Transcribes voice with Groq Whisper
- Analyzes mood, productivity, and categories with Groq
- Saves entries to Airtable
- Replies with a short summary and 1–2 tips

## Tech Stack
- Python 3.10+
- python-telegram-bot
- Groq for both analysis and audio transcription
- pyairtable
- python-dotenv
- requests

## Project Structure
```
.
├── bot.py                # Telegram handlers and polling
├── analysis.py           # Whisper transcription + GPT analysis
├── airtable_client.py    # Airtable persistence
├── config.py             # .env loading and settings
├── requirements.txt
├── .env                  # Your secrets (not committed)
└── README.md
```

## Setup
1) Create and activate a virtual environment
```
python -m venv .venv
. .venv/Scripts/activate  # Windows PowerShell: . .venv/Scripts/Activate.ps1
```

2) Install dependencies
```
pip install -r requirements.txt
```

3) Environment variables
Create a `.env` file (same folder) with:
```
TELEGRAM_BOT_TOKEN=your_telegram_token
GROQ_API_KEY=your_groq_api_key
GROQ_CHAT_MODEL=llama3-maverick
GROQ_WHISPER_MODEL=whisper-large-v3-turbo
AIRTABLE_API_KEY=your_airtable_pat
AIRTABLE_BASE_ID=appXXXXXXXXXXXXXX
AIRTABLE_TABLE_NAME=MoodEntries
```

## Airtable Setup
- Create a Base and a Table (default name `MoodEntries`).
- Recommended fields (Airtable column names):
  - Created time (type: Created time) — auto timestamp
  - Original text (type: Long text)
  - Detected mood (type: Single select: happy, sad, stressed, neutral, anxious, excited)
  - Productivity score (type: Single select: high, medium, low)
  - Tips from GPT (type: Long text)
  - Category (type: Multiple select: health, work, relationships, general)
- Copy your Base ID from Airtable and set it in `.env`.

## Run the Bot
```
python bot.py
```
The bot uses long polling for simplicity.

## Error Handling
- Robust exceptions around Whisper, GPT, and Airtable calls with friendly Telegram replies
- Logs written to stdout

## Notes
- Voice messages are downloaded, transcribed via Groq Whisper API, then analyzed.
- Text messages go directly to Groq analysis.

## Security
- Keep `.env` out of version control.
- Use a dedicated Airtable Personal Access Token with least privilege.

## License
MIT

from __future__ import annotations

import logging
import os
from io import BytesIO

from telegram import Update
from telegram.ext import Application, CommandHandler, MessageHandler, filters, ContextTypes
from telegram.request import HTTPXRequest

from config import settings
from analysis import analyze_text_with_groq, transcribe_audio
from notion_client import NotionClient


logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
)
logger = logging.getLogger(__name__)

notion = NotionClient()


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    await update.message.reply_text(
        "Привіт! 👋\n\n"
        "Надішли мені текст або голосове повідомлення, і я проаналізую твій настрій та продуктивність, "
        "дам поради і збережу все в твій Notion! 📝\n\n"
        "Бот автоматично розподіляє записи по категоріях і зберігає дату повідомлення."
    )


async def help_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    await update.message.reply_text(
        "🤖 Що я вмію:\n\n"
        "📝 **АНАЛІЗ:**\n"
        "• Текст або голосові повідомлення\n"
        "• Настрій (happy, sad, stressed, neutral, anxious, excited)\n"
        "• Продуктивність (висока, середня, низька)\n"
        "• Категорії (health, work, relationships, general)\n"
        "• Персоналізовані поради\n\n"
        
        "📊 **ВИТЯГАЮ МЕТРИКИ:**\n"
        "• 'Випив 2 літри води' → 💧 Вода: 2л\n"
        "• 'Спав добре' → 😴 Якість сну: добра\n"
        "• 'Енергії мало' → ⚡ Енергія: низький\n"
        "• 'День був відмінний' → ⭐ Оцінка дня: відмінно\n"
        "• 'Стресу багато' → 😰 Стрес: високий\n\n"
        
        "🗃️ **УПРАВЛІННЯ БАЗАМИ:**\n"
        "• 'Створи базу тренувань' → 🏗️ Створює нову базу\n"
        "• 'Збережи в базу роботи' → 🎯 Знаходить існуючу\n"
        "• Автоматично розподіляє по категоріях\n\n"
        
        "💾 Все зберігається в Notion з датою і часом!\n\n"
        "Просто говори що на душі! 🎤"
    )


async def handle_text(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not update.message or not update.message.text:
        return
    text = update.message.text.strip()
    try:
        result = analyze_text_with_groq(text)
        # Передаємо дату повідомлення
        message_date = update.message.date
        notion_id = notion.save_entry(result, message_date)
        
        # Формуємо відповідь (бро-тон)
        reply_parts = []
        if result.bro_reply:
            reply_parts.append(result.bro_reply)
        else:
            reply_parts.append(f"Бро, настрій: {result.mood}, продуктивність: {result.productivity}.")
        
        # Короткий статус про збереження/оновлення
        if notion_id:
            reply_parts.append(f"💾 Заніс у Notion ({notion_id[:8]}…).")
        
        reply = "\n\n".join(reply_parts)
        await update.message.reply_text(reply)
    except Exception as e:
        logger.exception("Text handling failed")
        await update.message.reply_text(f"Вибач, щось пішло не так: {e}")


async def handle_voice(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not update.message or not update.message.voice:
        return
    try:
        file = await context.bot.get_file(update.message.voice.file_id)
        bio = BytesIO()
        await file.download_to_memory(bio)
        audio_bytes = bio.getvalue()
        text = transcribe_audio(audio_bytes, filename="message.ogg")
        if not text:
            await update.message.reply_text("Не вдалося розшифрувати аудіо. Спробуй ще раз.")
            return
        result = analyze_text_with_groq(text)
        # Передаємо дату повідомлення
        message_date = update.message.date
        notion_id = notion.save_entry(result, message_date)
        
        # Формуємо відповідь (бро-тон) для голосового
        reply_parts = []
        if result.bro_reply:
            reply_parts.append(result.bro_reply)
        else:
            reply_parts.append(f"Бро, розшифрував: {text}\nНастрій: {result.mood}, продуктивність: {result.productivity}.")
        
        if notion_id:
            reply_parts.append(f"💾 Заніс у Notion ({notion_id[:8]}…).")
        
        reply = "\n\n".join(reply_parts)
        await update.message.reply_text(reply)
    except Exception as e:
        logger.exception("Voice handling failed")
        await update.message.reply_text(f"Вибач, щось пішло не так: {e}")


def main() -> None:
    # Глобальні таймаути/ретраї для HTTP
    request = HTTPXRequest(
        connect_timeout=30.0,
        read_timeout=60.0,
        write_timeout=60.0,
    )
    application = Application.builder().token(settings.telegram_bot_token).request(request).build()

    application.add_handler(CommandHandler("start", start))
    application.add_handler(CommandHandler("help", help_cmd))
    application.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, handle_text))
    application.add_handler(MessageHandler(filters.VOICE, handle_voice))

    logger.info("Bot polling started")
    application.run_polling(allowed_updates=Update.ALL_TYPES)


if __name__ == "__main__":
    main()

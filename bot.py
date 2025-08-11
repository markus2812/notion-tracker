from __future__ import annotations

import logging
import os
from io import BytesIO
from datetime import datetime, timezone

from telegram import Update
from telegram.ext import Application, CommandHandler, MessageHandler, filters, ContextTypes
from telegram.request import HTTPXRequest

from config import settings
from analysis import analyze_text_with_groq, transcribe_audio
from notion_client import NotionClient
from user_manager import user_manager, UserConfig
# --- new import for hybrid analyzer ---
try:
    from hybrid_journal_analysis import analyze_transcript_to_instruction
except Exception:
    analyze_transcript_to_instruction = None  # type: ignore


logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
)
logger = logging.getLogger(__name__)

notion = NotionClient()

# Стани реєстрації користувачів
user_registration_states = {}


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    user_id = str(update.message.from_user.id)
    username = update.message.from_user.username or "Unknown"
    
    # Перевіряємо чи користувач вже зареєстрований
    if user_manager.user_exists(user_id):
        await update.message.reply_text(
            f"Привіт знову, {username}! 👋\n\n"
            "Ти вже налаштований! Можеш надсилати мені:\n"
            "📝 Текстові повідомлення\n"
            "🎤 Голосові повідомлення\n"
            "📊 /summary - створити самарі дня\n\n"
            "Я все збережу в твою Notion базу!"
        )
    else:
        await update.message.reply_text(
            f"Привіт, {username}! 👋\n\n"
            "Я твій особистий помічник для ведення щоденника в Notion!\n\n"
            "🚀 **Для початку роботи:**\n"
            "Напиши /setup щоб налаштувати інтеграцію з Notion\n\n"
            "📋 **Що я вмію:**\n"
            "• Записувати твої думки та справи\n"
            "• Відстежувати настрій та продуктивність\n"
            "• Автоматично створювати самарі дня\n"
            "• Давати поради як найкращий друг\n\n"
            "Готовий почати? Напиши /setup! 🎯"
        )


async def setup_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Команда для налаштування нового користувача"""
    user_id = str(update.message.from_user.id)
    username = update.message.from_user.username or "Unknown"
    
    # Перевіряємо чи користувач вже зареєстрований
    if user_manager.user_exists(user_id):
        await update.message.reply_text(
            "✅ Ти вже налаштований!\n\n"
            "Якщо хочеш змінити налаштування, напиши /reset і потім знову /setup"
        )
        return
    
    # Починаємо процес реєстрації
    user_registration_states[user_id] = {"step": "notion_api_key"}
    
    await update.message.reply_text(
        f"🔧 **Налаштування {username}**\n\n"
        "📋 **Крок 1 з 2: Notion API ключ**\n\n"
        "1️⃣ Йди на https://www.notion.so/my-integrations\n"
        "2️⃣ Натисни '+ New integration'\n"
        "3️⃣ Дай назву (наприклад 'Мій щоденник')\n"
        "4️⃣ Натисни 'Submit'\n"
        "5️⃣ Скопіюй 'Internal Integration Secret'\n\n"
        "📤 **Надішли мені цей ключ:**\n"
        "(він виглядає як `ntn_...`)"
    )


async def reset_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Команда для скидання налаштувань користувача"""
    user_id = str(update.message.from_user.id)
    
    if user_manager.user_exists(user_id):
        user_manager.deactivate_user(user_id)
        await update.message.reply_text(
            "🔄 Твої налаштування скинуто!\n\n"
            "Напиши /setup щоб налаштувати знову."
        )
    else:
        await update.message.reply_text(
            "ℹ️ У тебе немає налаштувань для скидання.\n\n"
            "Напиши /setup щоб почати!"
        )
    
    # Очищаємо стан реєстрації
    if user_id in user_registration_states:
        del user_registration_states[user_id]


async def handle_registration_step(update: Update, context: ContextTypes.DEFAULT_TYPE, 
                                 text: str, user_id: str, username: str) -> None:
    """Обробляє кроки реєстрації користувача"""
    state = user_registration_states[user_id]
    step = state["step"]
    
    if step == "notion_api_key":
        # Перевіряємо чи схоже на API ключ (за документацією Notion)
        if not text.startswith("ntn_") or len(text) < 30:
            await update.message.reply_text(
                "❌ Це не схоже на Notion API ключ!\n\n"
                "API ключ повинен:\n"
                "• Починатися з `ntn_`\n"
                "• Бути досить довгим (30+ символів)\n\n"
                "📤 Спробуй ще раз:"
            )
            return
        
        # Зберігаємо API ключ і переходимо до наступного кроку
        state["notion_api_key"] = text
        state["step"] = "notion_page_id"
        
        await update.message.reply_text(
            "✅ **API ключ збережено!**\n\n"
            "📋 **Крок 2 з 2: ID сторінки**\n\n"
            "1️⃣ Йди в Notion до будь-якої сторінки\n"
            "2️⃣ Натисни '...' → 'Share' → 'Share to web'\n"
            "3️⃣ Скопіюй ID зі URL (останню частину після останнього '-')\n\n"
            "Приклад URL: `notion.so/My-Page-abc123def456`\n"
            "ID сторінки: `abc123def456`\n\n"
            "📤 **Надішли мені ID сторінки:**"
        )
    
    elif step == "notion_page_id":
        # Перевіряємо чи схоже на UUID (формат page ID в Notion)
        import re
        uuid_pattern = r'^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$'
        clean_id = text.strip().replace("-", "").lower()
        
        # Перевіряємо чи це UUID формат або чистий hex (32 символи)
        if not (re.match(uuid_pattern, text.strip().lower()) or (len(clean_id) == 32 and all(c in '0123456789abcdef' for c in clean_id))):
            await update.message.reply_text(
                "❌ Це не схоже на ID сторінки Notion!\n\n"
                "ID сторінки повинен:\n"
                "• Бути в UUID форматі (наприклад: 12345678-1234-1234-1234-123456789abc)\n"
                "• Або 32 символи без дефісів\n"
                "• Містити тільки цифри та букви a-f\n\n"
                "📤 Спробуй ще раз:"
            )
            return
        
        # Нормалізуємо ID - якщо без дефісів, додаємо їх
        if len(clean_id) == 32:
            normalized_id = f"{clean_id[:8]}-{clean_id[8:12]}-{clean_id[12:16]}-{clean_id[16:20]}-{clean_id[20:]}"
        else:
            normalized_id = text.strip()
        
        # Створюємо користувача та базу
        await update.message.reply_text("🔧 Створюю твою базу в Notion... ⏳")
        
        try:
            # Додаємо користувача
            user_config = user_manager.add_user(
                user_id=user_id,
                telegram_username=username,
                notion_api_key=state["notion_api_key"],
                notion_parent_page_id=normalized_id
            )
            
            # Створюємо базу даних
            user_notion = get_user_notion_client(user_id)
            
            database_id = user_notion.create_database(
                parent_page_id=user_config.notion_parent_page_id,
                title=f"Щоденник {username}"
            )
            
            if database_id:
                # Зберігаємо ID бази
                user_manager.update_user_database(user_id, database_id)
                
                await update.message.reply_text(
                    f"🎉 **Готово, {username}!**\n\n"
                    "✅ База створена в Notion\n"
                    "✅ Всі поля налаштовані\n"
                    "✅ Готовий до роботи!\n\n"
                    "📝 **Тепер можеш:**\n"
                    "• Писати мені будь-що\n"
                    "• Надсилати голосові\n"
                    "• Використовувати /summary\n\n"
                    "Я все збережу в твою базу! 🚀"
                )
            else:
                await update.message.reply_text(
                    "❌ Не вдалося створити базу в Notion!\n\n"
                    "Можливо:\n"
                    "• Неправильний ID сторінки\n"
                    "• Інтеграція не має доступу до сторінки\n\n"
                    "Спробуй /setup знову"
                )
                return
                
        except Exception as e:
            logger.exception("Registration failed")
            await update.message.reply_text(
                f"❌ Помилка створення бази: {str(e)}\n\n"
                "Спробуй /setup знову або звернись до адміністратора."
            )
            return
        
        # Очищаємо стан реєстрації
        del user_registration_states[user_id]


def get_user_notion_client(user_id: str) -> NotionClient:
    """Створює NotionClient для конкретного користувача"""
    user_config = user_manager.get_user(user_id)
    if not user_config:
        raise RuntimeError(f"User {user_id} not found")
    
    # Створюємо новий NotionClient з налаштуваннями користувача
    user_notion = NotionClient()
    user_notion.api_key = user_config.notion_api_key
    user_notion.default_database_id = user_config.notion_database_id
    user_notion.parent_page_id = user_config.notion_parent_page_id
    user_notion.default_database_title = user_config.notion_database_title
    
    # Оновлюємо headers функцію
    user_notion._headers = lambda: {
        "Authorization": f"Bearer {user_config.notion_api_key}",
        "Notion-Version": user_notion.api_version,
        "Content-Type": "application/json"
    }
    
    return user_notion


async def help_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    await update.message.reply_text(
        "🤖 **Команди бота:**\n\n"
        "/start - початок роботи\n"
        "/setup - налаштування Notion\n"
        "/reset - скинути налаштування\n"
        "/summary - створити самарі дня\n"
        "/help - ця допомога\n\n"
        "📝 **Використання:**\n"
        "Просто пиши мені або надсилай голосові - я все зрозумію та збережу в Notion!"
    )


async def summary_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    user_id = str(update.message.from_user.id)
    
    # Перевіряємо чи користувач зареєстрований
    if not user_manager.user_exists(user_id):
        await update.message.reply_text(
            "❌ Ти ще не налаштований!\n\n"
            "Напиши /setup щоб почати налаштування Notion інтеграції."
        )
        return
    
    try:
        user_notion = get_user_notion_client(user_id)
        database_id = user_notion._ensure_database(user_notion.default_database_id)
        if not database_id:
            await update.message.reply_text("❌ Не вдалося знайти базу для створення самарі.")
            return
        today = datetime.now(timezone.utc)
        summary_id = user_notion.create_or_update_daily_summary(database_id, today)
        if summary_id:
            await update.message.reply_text(
                f"📊 Самарі за сьогодні створено/оновлено!\n\n"
                f"ID: {summary_id[:8]}...\n"
                f"Дата: {today.strftime('%d.%m.%Y')}\n\n"
                f"Перевір у своєму Notion — там будуть усі агреговані дані за день! 🎯"
            )
        else:
            await update.message.reply_text(
                "ℹ️ Немає записів за сьогодні для створення самарі.\n"
                "Спочатку додай кілька записів протягом дня!"
            )
    except Exception as e:
        logger.exception("Summary command failed")
        await update.message.reply_text(f"❌ Помилка створення самарі: {e}")


async def handle_text(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not update.message or not update.message.text:
        return
    text = update.message.text.strip()
    user_id = str(update.message.from_user.id)
    username = update.message.from_user.username or "Unknown"

    # Перевіряємо чи користувач в процесі реєстрації
    if user_id in user_registration_states:
        await handle_registration_step(update, context, text, user_id, username)
        return

    # Перевіряємо чи користувач зареєстрований для звичайних повідомлень
    if not user_manager.user_exists(user_id):
        await update.message.reply_text(
            "❌ Ти ще не налаштований!\n\n"
            "Напиши /setup щоб почати налаштування Notion інтеграції."
        )
        return

    # Debug: return pure JSON
    if text.lower().startswith("/json") and analyze_transcript_to_instruction:
        transcript = text[len("/json"):].strip() or text
        payload = {
            "transcript": transcript,
            "message_id": str(update.message.message_id),
            "user_id": str(update.message.from_user.id if update.message.from_user else "0"),
            "received_at": update.message.date.astimezone(timezone.utc).isoformat().replace("+00:00","Z"),
            "attachment_meta": {}
        }
        import json
        try:
            result = analyze_transcript_to_instruction(payload)
            await update.message.reply_text(text=json.dumps(result, ensure_ascii=False))
            return
        except Exception as e:
            await update.message.reply_text(f"❌ JSON аналіз не вдався: {e}")
            return

    # Default: hybrid pipeline
    if analyze_transcript_to_instruction:
        # Показуємо прогрес для текстових повідомлень
        progress_msg = await update.message.reply_text("🧠 Обробляю повідомлення...")
        
        payload = {
            "transcript": text,
            "message_id": str(update.message.message_id),
            "user_id": str(update.message.from_user.id if update.message.from_user else "0"),
            "received_at": update.message.date.astimezone(timezone.utc).isoformat().replace("+00:00","Z"),
            "attachment_meta": {}
        }
        try:
            instr = analyze_transcript_to_instruction(payload)
            if instr.get("action") == "clarify":
                question = instr.get("clarify_text") or "Потрібно трохи уточнити дату або суму."
                await progress_msg.edit_text(f"❓ {question}")
                return
                
            # Показуємо прогрес збереження
            await progress_msg.edit_text("💾 Додаю в Notion...")
            
            # apply to Notion - використовуємо користувацький client
            user_notion = get_user_notion_client(user_id)
            page_id = user_notion.save_from_instruction(instr)
            if page_id:
                # summary only after 20:00 Kyiv
                from zoneinfo import ZoneInfo
                kyiv = ZoneInfo("Europe/Kyiv")
                now_k = datetime.now(timezone.utc).astimezone(kyiv)
                if now_k.hour >= 20:
                    try:
                        parent_id = user_notion.default_database_id or user_notion._ensure_database(user_notion.default_database_id)
                        user_notion.create_or_update_daily_summary(parent_id, now_k)
                    except Exception:
                        pass
                
                # Формуємо відповідь з AI рефлексією
                reply_parts = []
                bro_reply = instr.get("bro_reply")
                if bro_reply:
                    reply_parts.append(bro_reply)
                else:
                    # Фолбек якщо немає bro_reply
                    reply_parts.append("💾 Записав дані в Notion, бро!")
                
                reply_parts.append("📊 Самарі дня оновиться о 20:00 за Києвом.")
                
                # Видаляємо progress повідомлення і відправляємо результат
                await progress_msg.delete()
                await update.message.reply_text("\n\n".join(reply_parts))
                return
        except Exception as e:
            logger.exception("Hybrid flow failed, falling back")
            # fallthrough to legacy below

    # Legacy fallback
    try:
        # Якщо немає progress_msg з hybrid flow - створюємо новий
        if 'progress_msg' not in locals():
            progress_msg = await update.message.reply_text("🧠 Аналізую...")
        else:
            await progress_msg.edit_text("🧠 Аналізую (legacy)...")
            
        result = analyze_text_with_groq(text)
        
        await progress_msg.edit_text("💾 Зберігаю в Notion...")
        user_notion = get_user_notion_client(user_id)
        notion_id = user_notion.save_entry(result, update.message.date)
        reply_parts = []
        if result.bro_reply:
            reply_parts.append(result.bro_reply)
        else:
            reply_parts.append(f"Бро, настрій: {result.mood}, продуктивність: {result.productivity}.")
        if notion_id:
            reply_parts.append(f"💾 Заніс у Notion ({notion_id[:8]}…).")
            reply_parts.append("📊 Самарі дня оновлюється автоматично!")
        
        # Видаляємо progress повідомлення і відправляємо результат
        await progress_msg.delete()
        await update.message.reply_text("\n\n".join(reply_parts))
    except Exception as e:
        logger.exception("Text handling failed")
        try:
            await progress_msg.delete()
        except:
            pass
        await update.message.reply_text(f"Вибач, щось пішло не так: {e}")


async def handle_voice(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not update.message or not update.message.voice:
        return
    
    user_id = str(update.message.from_user.id)
    
    # Перевіряємо чи користувач зареєстрований
    if not user_manager.user_exists(user_id):
        await update.message.reply_text(
            "❌ Ти ще не налаштований!\n\n"
            "Напиши /setup щоб почати налаштування Notion інтеграції."
        )
        return
    
    # Показуємо що починаємо обробку
    progress_msg = await update.message.reply_text("🎤 Слухаю твоє голосове...")
    
    try:
        file = await context.bot.get_file(update.message.voice.file_id)
        bio = BytesIO()
        await file.download_to_memory(bio)
        audio_bytes = bio.getvalue()
        
        # Оновлюємо прогрес
        await progress_msg.edit_text("🔍 Розшифровую аудіо...")
        
        text = transcribe_audio(audio_bytes, filename="message.ogg")
        if not text:
            await progress_msg.edit_text("❌ Не вдалося розшифрувати аудіо. Спробуй ще раз.")
            return

        # Debug via caption
        if analyze_transcript_to_instruction and update.message.caption and update.message.caption.lower().startswith("/json"):
            payload = {
                "transcript": text,
                "message_id": str(update.message.message_id),
                "user_id": str(update.message.from_user.id if update.message.from_user else "0"),
                "received_at": update.message.date.astimezone(timezone.utc).isoformat().replace("+00:00","Z"),
                "attachment_meta": {"audio_duration_sec": update.message.voice.duration, "audio_lang": "uk"}
            }
            import json
            try:
                result = analyze_transcript_to_instruction(payload)
                await update.message.reply_text(text=json.dumps(result, ensure_ascii=False))
                return
            except Exception as e:
                await update.message.reply_text(f"❌ JSON аналіз не вдався: {e}")
                return

        # Default: hybrid pipeline
        if analyze_transcript_to_instruction:
            # Оновлюємо прогрес - аналіз
            await progress_msg.edit_text("🧠 Аналізую контент...")
            
            payload = {
                "transcript": text,
                "message_id": str(update.message.message_id),
                "user_id": str(update.message.from_user.id if update.message.from_user else "0"),
                "received_at": update.message.date.astimezone(timezone.utc).isoformat().replace("+00:00","Z"),
                "attachment_meta": {"audio_duration_sec": update.message.voice.duration, "audio_lang": "uk"}
            }
            try:
                instr = analyze_transcript_to_instruction(payload)
                if instr.get("action") == "clarify":
                    question = instr.get("clarify_text") or "Потрібно трохи уточнити дату або суму."
                    await progress_msg.edit_text(f"❓ {question}")
                    return
                    
                # Оновлюємо прогрес - збереження
                await progress_msg.edit_text("💾 Додаю в Notion...")
                
                user_notion = get_user_notion_client(user_id)
                page_id = user_notion.save_from_instruction(instr)
                if page_id:
                    from zoneinfo import ZoneInfo
                    kyiv = ZoneInfo("Europe/Kyiv")
                    now_k = datetime.now(timezone.utc).astimezone(kyiv)
                    if now_k.hour >= 20:
                        try:
                            parent_id = user_notion.default_database_id or user_notion._ensure_database(user_notion.default_database_id)
                            user_notion.create_or_update_daily_summary(parent_id, now_k)
                        except Exception:
                            pass
                    
                    # Формуємо відповідь з AI рефлексією для голосу
                    reply_parts = []
                    bro_reply = instr.get("bro_reply")
                    if bro_reply:
                        reply_parts.append(bro_reply)
                    else:
                        # Фолбек якщо немає bro_reply
                        reply_parts.append("🎤 Розшифрував і записав в Notion, бро!")
                    
                    reply_parts.append("📊 Самарі дня оновиться о 20:00 за Києвом.")
                    
                    # Видаляємо progress повідомлення і відправляємо результат
                    await progress_msg.delete()
                    await update.message.reply_text("\n\n".join(reply_parts))
                    return
            except Exception as e:
                logger.exception("Hybrid flow (voice) failed, falling back")
                # fallthrough

        # Legacy fallback
        await progress_msg.edit_text("🧠 Аналізую (legacy)...")
        result = analyze_text_with_groq(text)
        
        await progress_msg.edit_text("💾 Зберігаю в Notion...")
        user_notion = get_user_notion_client(user_id)
        notion_id = user_notion.save_entry(result, update.message.date)
        reply_parts = []
        if result.bro_reply:
            reply_parts.append(result.bro_reply)
        else:
            reply_parts.append(f"Бро, розшифрував: {text}\nНастрій: {result.mood}, продуктивність: {result.productivity}.")
        if notion_id:
            reply_parts.append(f"💾 Заніс у Notion ({notion_id[:8]}…).")
            reply_parts.append("📊 Самарі дня оновлюється автоматично!")
        
        # Видаляємо progress повідомлення і відправляємо результат
        await progress_msg.delete()
        await update.message.reply_text("\n\n".join(reply_parts))
    except Exception as e:
        logger.exception("Voice handling failed")
        try:
            await progress_msg.delete()
        except:
            pass
        await update.message.reply_text(f"Вибач, щось пішло не так: {e}")


def main() -> None:
    request = HTTPXRequest(
        connect_timeout=30.0,
        read_timeout=60.0,
        write_timeout=60.0,
    )
    application = Application.builder().token(settings.telegram_bot_token).request(request).build()

    application.add_handler(CommandHandler("start", start))
    application.add_handler(CommandHandler("setup", setup_cmd))
    application.add_handler(CommandHandler("reset", reset_cmd))
    application.add_handler(CommandHandler("help", help_cmd))
    application.add_handler(CommandHandler("summary", summary_cmd))
    application.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, handle_text))
    application.add_handler(MessageHandler(filters.VOICE, handle_voice))

    logger.info("Bot polling started")
    application.run_polling(allowed_updates=Update.ALL_TYPES)


if __name__ == "__main__":
    main()

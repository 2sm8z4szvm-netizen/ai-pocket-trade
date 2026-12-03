

import os
import asyncio
import logging

from google import genai
from google.genai import types
from telegram import Update
from telegram.ext import (
    Application,
    CommandHandler,
    MessageHandler,
    ContextTypes,
    filters,
)

logging.basicConfig(level=logging.INFO)

BOT_TOKEN = os.environ["BOT_TOKEN"]
GEMINI_API_KEY = os.environ["GEMINI_API_KEY"]

MODEL = os.getenv("GEMINI_MODEL", "gemini-2.5-flash")

client = genai.Client(api_key=GEMINI_API_KEY)

PROMPT = """
Ты AI Pocket Trader — помощник по техническому анализу.

Настройки:
Таймфрейм M1.
Экспирация 30 секунд.
RSI 14.
Stochastic 14, 3, 3.
Умеренный стиль.

Проанализируй изображение:
1. Направление тренда.
2. Свечи и их тени.
3. Поддержку и сопротивление.
4. RSI и Stochastic, если видны.
5. Возможный разворот или продолжение тренда.

Ответ строго в формате:

РЕШЕНИЕ: CALL / PUT / ПРОПУСК
ПАРА:
ТРЕНД:
СВЕЧНОЙ АНАЛИЗ:
RSI:
STOCHASTIC:
КАЧЕСТВО СИГНАЛА: 1-10
ОБОСНОВАНИЕ:
РИСКИ:

Не придумывай невидимые значения.
Если данных недостаточно, выбирай ПРОПУСК.
Не обещай прибыль.
Оценка качества не является вероятностью выигрыша.
"""

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        "🤖 AI POCKET TRADER работает!\n\n"
        "Отправь мне скриншот графика Pocket Option.\n\n"
        "/start — запуск\n"
        "/help — помощь\n"
        "/id — твой Telegram ID"
    )

async def help_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        "Отправь скриншот графика M1.\n"
        "Желательно, чтобы были видны свечи, RSI и Stochastic."
    )

async def show_id(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        f"Твой Telegram ID: {update.effective_user.id}"
    )

def analyze_chart(image_bytes, mime_type, caption):
    response = client.models.generate_content(
        model=MODEL,
        contents=[
            PROMPT + "\nКомментарий пользователя: " + caption,
            types.Part.from_bytes(
                data=image_bytes,
                mime_type=mime_type
            )
        ]
    )
    return response.text or "ИИ не смог сформировать ответ."

async def photo_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    message = update.message

    await message.reply_text("🔍 Анализирую твой график...")

    try:
        photo = message.photo[-1]
        file = await context.bot.get_file(photo.file_id)
        image_bytes = bytes(await file.download_as_bytearray())

        result = await asyncio.to_thread(
            analyze_chart,
            image_bytes,
            "image/jpeg",
            message.caption or "Анализ графика"
        )

        await message.reply_text("📊 AI POCKET TRADER\n\n" + result)

    except Exception:
        logging.exception("Ошибка анализа")
        await message.reply_text(
            "Ошибка анализа. Проверь настройки API и попробуй снова."
        )

def main():
    app = Application.builder().token(BOT_TOKEN).build()

    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("help", help_command))
    app.add_handler(CommandHandler("id", show_id))
    app.add_handler(MessageHandler(filters.PHOTO, photo_handler))

    logging.info("AI Pocket Trader запущен")
    app.run_polling()

if __name__ == "__main__":
    main()

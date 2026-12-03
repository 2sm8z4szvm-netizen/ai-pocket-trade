
import os
import asyncio
import logging
import base64

from openai import OpenAI
from telegram import Update
from telegram.ext import (
    Application,
    CommandHandler,
    MessageHandler,
    ContextTypes,
    filters,
)

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(message)s"
)

BOT_TOKEN = os.environ["BOT_TOKEN"]
OPENAI_API_KEY = os.environ["OPENAI_API_KEY"]
MODEL = os.getenv("OPENAI_MODEL", "gpt-4.1-mini")

client = OpenAI(api_key=OPENAI_API_KEY)

PROMPT = """
Ты AI Pocket Trader — помощник по техническому анализу.

Анализируй присланный скриншот графика Pocket Option.

Параметры пользователя:
- Таймфрейм M1
- Экспирация 30 секунд
- RSI 14
- Stochastic 14, 3, 3
- Умеренный стиль торговли.

Проверь:
1. Направление тренда.
2. Последние свечи и их тени.
3. Поддержку и сопротивление.
4. RSI и Stochastic, если они видны.
5. Возможный разворот или продолжение движения.
6. Есть ли подтверждение сигнала.

Формат ответа:

РЕШЕНИЕ: CALL / PUT / ПРОПУСК

ВАЛЮТНАЯ ПАРА:
ТРЕНД:
СВЕЧНОЙ АНАЛИЗ:
RSI:
STOCHASTIC:
ОЦЕНКА КАЧЕСТВА: от 1 до 10

ОБОСНОВАНИЕ:
РИСКИ:

Не придумывай значения индикаторов, которых не видно.
Если информации недостаточно — выбирай ПРОПУСК.
Не обещай прибыль и не называй оценку
качества вероятностью выигрыша.
Это аналитическая оценка, а не гарантия результата.
"""


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        "🤖 AI POCKET TRADER запущен!\n\n"
        "Я умею анализировать скриншоты графиков.\n\n"
        "Отправь фотографию графика Pocket Option.\n\n"
        "Команды:\n"
        "/start — запуск\n"
        "/help — помощь\n"
        "/id — узнать свой Telegram ID"
    )


async def help_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        "Отправь скриншот графика M1.\n"
        "Желательно, чтобы были видны свечи, RSI и Stochastic.\n"
        "Я проведу технический анализ."
    )


async def show_id(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        f"Твой Telegram ID: {update.effective_user.id}"
    )


def analyze_chart(image_bytes: bytes, caption: str):
    encoded = base64.b64encode(image_bytes).decode("utf-8")
    image_url = f"data:image/jpeg;base64,{encoded}"

    response = client.responses.create(
        model=MODEL,
        input=[
            {
                "role": "user",
                "content": [
                    {
                        "type": "input_text",
                        "text": PROMPT + "\nКомментарий: " + caption
                    },
                    {
                        "type": "input_image",
                        "image_url": image_url,
                        "detail": "high"
                    }
                ]
            }
        ],
        max_output_tokens=700
    )

    return response.output_text


async def photo_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    message = update.message

    await message.reply_text(
        "🔍 Получил график. Провожу ИИ-анализ..."
    )

    try:
        photo = message.photo[-1]
        telegram_file = await context.bot.get_file(photo.file_id)
        image_bytes = bytes(await telegram_file.download_as_bytearray())

        caption = message.caption or "Анализ графика"

        result = await asyncio.to_thread(
            analyze_chart,
            image_bytes,
            caption
        )

        await message.reply_text("📊 AI POCKET TRADER\n\n" + result)

    except Exception:
        logging.exception("Ошибка анализа графика")
        await message.reply_text(
            "Не удалось провести анализ. "
            "Проверь подключение ИИ и попробуй ещё раз."
        )


def main():
    app = Application.builder().token(BOT_TOKEN).build()

    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("help", help_command))
    app.add_handler(CommandHandler("id", show_id))
    app.add_handler(
        MessageHandler(filters.PHOTO, photo_handler)
    )

    logging.info("AI Pocket Trader started")

    app.run_polling()


if __name__ == "__main__":
    main()

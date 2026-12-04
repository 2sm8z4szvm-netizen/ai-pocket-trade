

import os
import asyncio
import hmac
import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request, HTTPException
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
logger = logging.getLogger(__name__)

BOT_TOKEN = os.environ["BOT_TOKEN"].strip()
GEMINI_API_KEY = os.environ["GEMINI_API_KEY"]
PUBLIC_URL = os.environ["PUBLIC_URL"].strip().rstrip("/")
WEBHOOK_SECRET = os.environ["WEBHOOK_SECRET"]
MODEL = os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite")

client = genai.Client(api_key=GEMINI_API_KEY)

PROMPT = """
Ты — помощник по техническому анализу графиков Pocket Option.

Анализируй присланный скриншот.
Настройки пользователя:
- Таймфрейм: M1
- Экспирация: 30 секунд
- RSI: 14
- Stochastic: 14, 3, 3
- Стиль: умеренный.

Учитывай направление тренда, свечные модели, тени,
уровни поддержки и сопротивления, RSI и Stochastic,
если они видны на изображении.

В начале ответа обязательно укажи один вариант:
CALL — возможная покупка
PUT — возможная продажа
ПРОПУСК — недостаточно подтверждений.

Затем кратко объясни причины.
Если показатели или график неразборчивы, прямо скажи об этом.
Не выдумывай значения индикаторов и не обещай прибыль.
Оценка сигнала не является гарантией выигрыша.
"""

telegram_app = Application.builder().token(BOT_TOKEN).build()


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        "Привет! Я AI Pocket Trader.\n\n"
        "Отправь скриншот графика Pocket Option, "
        "и я помогу его проанализировать.\n\n"
        "Настройки: M1, экспирация 30 секунд, "
        "RSI 14, Stochastic 14,3,3."
    )


async def help_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        "Для анализа отправь мне скриншот графика Pocket Option."
    )


async def id_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        f"Твой Telegram ID: {update.effective_user.id}"
    )


async def photo_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    message = update.message
    await message.reply_text("Изучаю график. Подожди немного...")

    try:
        photo = message.photo[-1]
        telegram_file = await context.bot.get_file(photo.file_id)
        image_bytes = bytes(await telegram_file.download_as_bytearray())

        response = await asyncio.to_thread(
            client.models.generate_content,
            model=MODEL,
            contents=[
                PROMPT,
                types.Part.from_bytes(
                    data=image_bytes,
                    mime_type="image/jpeg"
                ),
            ],
        )

        result = response.text or "Не удалось получить анализ."
        await message.reply_text(result)

    except Exception:
        logger.exception("Ошибка анализа изображения")
        await message.reply_text(
            "Не получилось проанализировать изображение. "
            "Попробуй отправить скриншот ещё раз."
        )


telegram_app.add_handler(CommandHandler("start", start))
telegram_app.add_handler(CommandHandler("help", help_command))
telegram_app.add_handler(CommandHandler("id", id_command))
telegram_app.add_handler(
    MessageHandler(filters.PHOTO, photo_handler)
)


@asynccontextmanager
async def lifespan(api: FastAPI):
    await telegram_app.initialize()
    await telegram_app.start()

    await telegram_app.bot.set_webhook(
        url=f"{PUBLIC_URL}/telegram",
        secret_token=WEBHOOK_SECRET,
    )

    logger.info("Telegram webhook установлен")
    yield

    await telegram_app.stop()
    await telegram_app.shutdown()


api = FastAPI(lifespan=lifespan)


@api.get("/")
async def home():
    return {"status": "AI Pocket Trader is running"}


@api.get("/health")
async def health():
    return {"status": "ok"}


@api.post("/telegram")
async def telegram_webhook(request: Request):
    received_secret = request.headers.get(
        "X-Telegram-Bot-Api-Secret-Token", ""
    )

    if not hmac.compare_digest(received_secret, WEBHOOK_SECRET):
        raise HTTPException(status_code=403, detail="Forbidden")

    data = await request.json()
    update = Update.de_json(data, telegram_app.bot)
    await telegram_app.process_update(update)

    return {"ok": True}


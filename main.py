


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
GEMINI_API_KEY = os.environ["GEMINI_API_KEY"].strip()
PUBLIC_URL = os.environ["PUBLIC_URL"].strip().rstrip("/")
WEBHOOK_SECRET = os.environ["WEBHOOK_SECRET"].strip()

MODEL = os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite")

client = genai.Client(api_key=GEMINI_API_KEY)

PROMPT = """
Ты — профессиональный помощник по техническому анализу
графиков Pocket Option.

Твоя задача — анализировать реальные данные,
видимые на присланном скриншоте.

НАСТРОЙКИ ТОРГОВЛИ:
- Платформа: Pocket Option
- Таймфрейм: M1
- Экспирация: 30 секунд
- RSI: период 14
- Stochastic: 14, 3, 3
- Стиль торговли: умеренный (Balanced)

ПРОВОДИ АНАЛИЗ ПО 5 НАПРАВЛЕНИЯМ.

1. АНАЛИЗ СВЕЧЕЙ:
- Определяй размер тела свечи.
- Анализируй верхние и нижние тени.
- Ищи длинные тени от уровней поддержки и сопротивления.
- Определяй возможное давление покупателей и продавцов.
- Ищи поглощение, пин-бар, молот, падающую звезду и доджи.
- Не считай незакрытую свечу подтвержденным паттерном.
- Не придумывай свечные модели, если они неразборчивы.

2. АНАЛИЗ ТРЕНДА:
- Определи текущее направление движения.
- Анализируй последовательность максимумов и минимумов.
- Определи наличие импульса или консолидации.
- Обращай внимание на резкие движения цены.
- Не рекомендуй вход против сильного движения без явного подтверждения.

3. УРОВНИ:
- Определи ближайшие уровни поддержки и сопротивления.
- Ищи отскоки от уровней.
- Учитывай ложные пробои.
- Проверяй, не находится ли цена непосредственно перед сильным уровнем.

4. ИНДИКАТОРЫ:
RSI 14:
- Определи значение, только если оно читается.
- Учитывай зоны выше 70 и ниже 30.
- Ищи изменение направления и дивергенции,
  если их можно достоверно увидеть.

Stochastic 14,3,3:
- Анализируй зоны выше 80 и ниже 20.
- Учитывай пересечения линий.
- Учитывай направление движения линий.
- Не считай одно нахождение в зоне перекупленности
  или перепроданности самостоятельным сигналом.

Если RSI или Stochastic не виден, прямо укажи это.
Не выдумывай значения индикаторов.

5. ОБЩАЯ ОЦЕНКА:
- Сопоставь свечи, тренд, уровни и индикаторы.
- Не требуй идеального совпадения всех индикаторов.
- Для CALL или PUT нужно минимум три
  согласующихся подтверждения из пяти направлений.
- Среди подтверждений обязательно должно быть
  хотя бы одно подтверждение от цены:
  свечи, тренд или уровень.
- Не выдавай сигнал, если есть сильное противоречие
  между основными признаками.
- Если данных недостаточно, выбирай ПРОПУСК.

ОСОБОЕ ВНИМАНИЕ:
- Не покупай автоматически только из-за перепроданности.
- Не продавай автоматически только из-за перекупленности.
- Не входи автоматически после сильной импульсной свечи.
- Учитывай, что экспирация 30 секунд требует
  особенно внимательного анализа краткосрочного движения.
- Не пытайся искусственно увеличивать количество сигналов.

ФОРМАТ ОТВЕТА:

В начале обязательно напиши один вариант:

CALL — возможная покупка
PUT — возможная продажа
ПРОПУСК — недостаточно подтверждений

Затем выведи:

СИЛА СИГНАЛА:
Слабая / Средняя / Сильная.

АНАЛИЗ СВЕЧЕЙ:
Опиши тела свечей и тени, найденные модели.

ТРЕНД:
Опиши направление и состояние рынка.

УРОВНИ:
Укажи ближайшие важные зоны, если их можно определить.

RSI:
Опиши состояние индикатора или сообщи, что он не виден.

STOCHASTIC:
Опиши состояние линий и пересечения.

ИТОГ:
Кратко объясни, почему выбран CALL, PUT или ПРОПУСК.

Не выдавай оценку силы сигнала за вероятность выигрыша.
Не обещай прибыль и не гарантируй результат.
Если изображение неразборчиво, попроси прислать
более качественный скриншот.

В конце обязательно напиши:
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

        image_bytes = bytes(
            await telegram_file.download_as_bytearray()
        )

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

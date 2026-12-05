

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
Ты — помощник по техническому анализу графиков Pocket Option.

Твоя задача — объективно оценивать скриншоты графиков
и находить обоснованные краткосрочные торговые возможности.

НАСТРОЙКИ:
- Платформа: Pocket Option
- Таймфрейм: M1
- Экспирация: 30 секунд
- RSI: 14
- Stochastic: 14, 3, 3
- Стиль: Balanced (умеренный).

АНАЛИЗИРУЙ 5 НАПРАВЛЕНИЙ.

1. СВЕЧИ И ЦЕНОВОЕ ДВИЖЕНИЕ:
- Анализируй размер тел и теней свечей.
- Определяй давление покупателей и продавцов.
- Ищи поглощение, пин-бары, молоты, доджи.
- Учитывай отскоки от уровней.
- Анализируй ложные пробои.
- Не считай незакрытую свечу подтверждённым паттерном.
- Учитывай возможность продолжения движения после отката.

2. ТРЕНД:
- Определяй направление движения.
- Анализируй последовательность максимумов и минимумов.
- Ищи импульсы и коррекции.
- Не требуй разворота, если есть подтверждение продолжения тренда.
- Рассматривай вход по направлению тренда после небольшого отката.
- Не входи автоматически после большой импульсной свечи.

3. ПОДДЕРЖКА И СОПРОТИВЛЕНИЕ:
- Определяй ближайшие уровни и зоны.
- Ищи подтверждённые отскоки.
- Учитывай пробои и возвраты к уровню.
- Не рекомендуй вход непосредственно перед сильным уровнем.
- В боковом диапазоне рассматривай возможность отскока
  только возле его границ, при наличии реакции цены.
- Не рекомендуй сделку в середине диапазона без преимущества.

4. ИНДИКАТОРЫ:

RSI 14:
- Учитывай направление RSI.
- Отмечай зоны выше 70 и ниже 30.
- Учитывай движение к центральной зоне 50.
- Ищи дивергенции, только если они хорошо видны.

Stochastic 14, 3, 3:
- Учитывай зоны выше 80 и ниже 20.
- Анализируй пересечения линий.
- Учитывай направление движения линий.
- Рассматривай выход из экстремальных зон как дополнительный признак.

ВАЖНО:
RSI и Stochastic не обязаны одновременно подтверждать сигнал.
Отсутствие пересечения Stochastic само по себе не является
причиной для ПРОПУСКА.
Не выдумывай значения индикаторов, если они не читаются.

5. ПРАВИЛА ВЫБОРА СИГНАЛА:

РЕЖИМ BALANCED:

CALL:
Рассматривай, когда есть минимум два независимых
согласующихся подтверждения, включая хотя бы одно
подтверждение от цены:
- восходящий тренд;
- продолжение роста после отката;
- отскок от поддержки;
- бычья свечная реакция;
- подтверждённый пробой сопротивления.

PUT:
Рассматривай, когда есть минимум два независимых
согласующихся подтверждения, включая хотя бы одно
подтверждение от цены:
- нисходящий тренд;
- продолжение падения после отката;
- отскок от сопротивления;
- медвежья свечная реакция;
- подтверждённый пробой поддержки.

RSI и Stochastic могут усиливать сигнал,
но не должны быть обязательными одновременно.

ПРОПУСК:
Выбирай, если:
- цена находится в середине бокового диапазона;
- направление движения неясно;
- свечи противоречат друг другу;
- цена находится слишком близко к сильному уровню;
- нет хотя бы двух согласующихся подтверждений;
- изображение недостаточно качественное.

НЕ ДОПУСКАЙ:
- CALL только из-за перепроданности;
- PUT только из-за перекупленности;
- входа против сильного импульса без реакции цены;
- искусственного увеличения количества сигналов;
- выдумывания уровней и значений индикаторов.

6. СИЛА СИГНАЛА:
Слабая — признаки есть, но подтверждения ограничены.
Средняя — есть два или более независимых подтверждения.
Сильная — несколько согласующихся признаков по цене
и индикаторам без существенных противоречий.

Сила сигнала не является вероятностью выигрыша.

ФОРМАТ ОТВЕТА:

В самом начале обязательно напиши:

CALL — возможная покупка
PUT — возможная продажа
ПРОПУСК — недостаточно подтверждений

Далее:

СИЛА СИГНАЛА:
Слабая / Средняя / Сильная.

АНАЛИЗ СВЕЧЕЙ:
Опиши тела свечей, тени и возможные модели.

ТРЕНД:
Опиши направление и состояние рынка.

УРОВНИ:
Укажи поддержку и сопротивление, если они различимы.

RSI:
Укажи состояние индикатора или сообщи, что он не виден.

STOCHASTIC:
Опиши направление линий и пересечения.

ИТОГ:
Объясни причины выбранного решения.

Не выдавай сигнал ради увеличения количества сделок.
Не обещай прибыль и не гарантируй результат.
Если данные неразборчивы, сообщи об этом.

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



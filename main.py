
import os
import asyncio
import hmac
import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request, HTTPException
from google import genai
from google.genai import types
from telegram import (
    Update,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
)
from telegram.ext import (
    Application,
    CommandHandler,
    MessageHandler,
    CallbackQueryHandler,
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

ТВОЯ ЗАДАЧА:
Объективно анализировать скриншот графика и находить
обоснованные краткосрочные торговые возможности.

НАСТРОЙКИ:
- Таймфрейм графика: M1
- Экспирация выбранная пользователем: EXPIRY
- RSI: 14
- Stochastic: 14, 3, 3
- Стиль: Balanced (умеренный).

ВАЖНО:
Учитывай выбранную экспирацию при оценке краткосрочного
движения цены. Не считай, что более длинная экспирация
автоматически делает сигнал надёжнее.
Не выдумывай данные, которых не видно на скриншоте.

1. АНАЛИЗ СВЕЧЕЙ:
- Размер тел и теней.
- Давление покупателей и продавцов.
- Поглощение, пин-бары, молоты и доджи.
- Реакция цены на уровни.
- Возможность продолжения движения после отката.
- Незакрытую свечу не считай подтверждённым паттерном.

2. АНАЛИЗ ТРЕНДА:
- Направление движения.
- Последовательность максимумов и минимумов.
- Импульсы и коррекции.
- Возможность входа по тренду после отката.
- Не входи автоматически после большой импульсной свечи.

3. УРОВНИ:
- Поддержка и сопротивление.
- Отскоки от уровней.
- Ложные пробои.
- Возврат цены после пробоя.
- Не рекомендуй вход непосредственно перед сильным уровнем.

4. RSI 14:
- Учитывай направление индикатора.
- Зоны выше 70 и ниже 30.
- Центральную зону 50.
- Дивергенции, если они хорошо видны.

5. STOCHASTIC 14, 3, 3:
- Зоны выше 80 и ниже 20.
- Пересечения линий.
- Направление линий.
- Выход из экстремальных зон.

RSI и Stochastic не обязаны одновременно подтверждать
сигнал. Они могут усиливать ценовые признаки, но не должны
быть обязательными условиями входа.
Не придумывай значения индикаторов.

6. ПРАВИЛА ВЫБОРА:

CALL:
Рассматривай при наличии минимум двух независимых
согласующихся подтверждений, одно из которых должно
быть связано с ценой:
- восходящий тренд;
- продолжение роста после отката;
- отскок от поддержки;
- бычья свечная реакция;
- подтверждённый пробой сопротивления.

PUT:
Рассматривай при наличии минимум двух независимых
согласующихся подтверждений, одно из которых должно
быть связано с ценой:
- нисходящий тренд;
- продолжение падения после отката;
- отскок от сопротивления;
- медвежья свечная реакция;
- подтверждённый пробой поддержки.

ПРОПУСК:
- середина бокового диапазона;
- нет понятного направления;
- признаки противоречат друг другу;
- цена находится слишком близко к сильному уровню;
- нет двух согласующихся подтверждений;
- изображение неразборчиво.

Не выдавай сигнал ради увеличения количества сделок.

7. СИЛА СИГНАЛА:
Слабая — признаки ограничены.
Средняя — минимум два независимых подтверждения.
Сильная — несколько согласующихся подтверждений
без существенных противоречий.

ФОРМАТ ОТВЕТА:

В начале обязательно выбери:
CALL — возможная покупка
PUT — возможная продажа
ПРОПУСК — недостаточно подтверждений

СИЛА СИГНАЛА:
Слабая / Средняя / Сильная.

ЭКСПИРАЦИЯ:
Укажи выбранное пользователем время.

АНАЛИЗ СВЕЧЕЙ:
Опиши тела, тени и модели.

ТРЕНД:
Опиши направление и состояние рынка.

УРОВНИ:
Укажи поддержку и сопротивление.

RSI:
Опиши состояние индикатора.

STOCHASTIC:
Опиши направление линий и пересечения.

ИТОГ:
Объясни причины выбранного решения.

Не выдавай силу сигнала за вероятность выигрыша.
Не обещай прибыль и не гарантируй результат.

В конце обязательно напиши:
Оценка сигнала не является гарантией выигрыша.
"""

telegram_app = Application.builder().token(BOT_TOKEN).build()


def expiry_keyboard():
    buttons = [
        [
            InlineKeyboardButton("30 секунд", callback_data="exp_30"),
            InlineKeyboardButton("45 секунд", callback_data="exp_45"),
        ],
        [
            InlineKeyboardButton("1 минута", callback_data="exp_60"),
            InlineKeyboardButton("1:30 минуты", callback_data="exp_90"),
        ],
        [
            InlineKeyboardButton("2 минуты", callback_data="exp_120"),
            InlineKeyboardButton("3 минуты", callback_data="exp_180"),
        ],
    ]
    return InlineKeyboardMarkup(buttons)


EXPIRY_OPTIONS = {
    "exp_30": "30 секунд",
    "exp_45": "45 секунд",
    "exp_60": "1 минута",
    "exp_90": "1 минута 30 секунд",
    "exp_120": "2 минуты",
    "exp_180": "3 минуты",
}


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    context.user_data.pop("pending_image", None)

    await update.message.reply_text(
        "Привет! Я AI Pocket Trader.\n\n"
        "Отправь скриншот графика Pocket Option.\n"
        "Я спрошу время экспирации и проведу анализ.\n\n"
        "Таймфрейм: M1\n"
        "RSI: 14\n"
        "Stochastic: 14,3,3"
    )


async def help_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        "Отправь скриншот графика Pocket Option. "
        "Затем выбери время экспирации."
    )


async def id_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        f"Твой Telegram ID: {update.effective_user.id}"
    )


async def photo_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    message = update.message

    try:
        photo = message.photo[-1]
        telegram_file = await context.bot.get_file(photo.file_id)

        image_bytes = bytes(
            await telegram_file.download_as_bytearray()
        )

        context.user_data["pending_image"] = image_bytes

        await message.reply_text(
            "Скриншот получен!\n\n"
            "На какую экспирацию планируешь входить?",
            reply_markup=expiry_keyboard(),
        )

    except Exception:
        logger.exception("Ошибка получения изображения")
        await message.reply_text(
            "Не удалось получить изображение. "
            "Попробуй отправить скриншот ещё раз."
        )


async def expiry_handler(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE
):
    query = update.callback_query
    await query.answer()

    expiry = EXPIRY_OPTIONS.get(query.data)

    if not expiry:
        return

    image_bytes = context.user_data.get("pending_image")

    if not image_bytes:
        await query.edit_message_text(
            "Скриншот не найден. Отправь его ещё раз."
        )
        return

    context.user_data.pop("pending_image", None)

    await query.edit_message_text(
        f"Экспирация: {expiry}\n\n"
        "Изучаю график. Подожди немного..."
    )

    try:
        selected_prompt = PROMPT.replace("EXPIRY", expiry)

        response = await asyncio.to_thread(
            client.models.generate_content,
            model=MODEL,
            contents=[
                selected_prompt,
                types.Part.from_bytes(
                    data=image_bytes,
                    mime_type="image/jpeg"
                ),
            ],
        )

        result = response.text or "Не удалось получить анализ."

        await query.message.reply_text(result)

    except Exception:
        logger.exception("Ошибка анализа изображения")
        await query.message.reply_text(
            "Не получилось проанализировать изображение. "
            "Попробуй отправить скриншот ещё раз."
        )


telegram_app.add_handler(CommandHandler("start", start))
telegram_app.add_handler(CommandHandler("help", help_command))
telegram_app.add_handler(CommandHandler("id", id_command))

telegram_app.add_handler(
    MessageHandler(filters.PHOTO, photo_handler)
)

telegram_app.add_handler(
    CallbackQueryHandler(
        expiry_handler,
        pattern=r"^exp_(30|45|60|90|120|180)$"
    )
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



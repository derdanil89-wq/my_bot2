import asyncio
import html
import json
import logging
import random
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from aiogram import Bot, Dispatcher, F, Router
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from aiogram.exceptions import RetryAfter, TelegramAPIError
from aiogram.filters import Command, CommandObject
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import (
    CallbackQuery,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    KeyboardButton,
    Message,
    ReplyKeyboardMarkup,
)
from aiogram.dispatcher.middlewares.base import BaseMiddleware
from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.cron import CronTrigger

import db
from config import ADMIN_IDS, BOT_TOKEN, SUPPORT_USERNAME, TIMEZONE


logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
)

logger = logging.getLogger(__name__)
router = Router()
MOSCOW = ZoneInfo(TIMEZONE)


class OnboardingStates(StatesGroup):
    waiting_tiktok = State()


class ProfileStates(StatesGroup):
    waiting_tiktok = State()


class CustomBetStates(StatesGroup):
    waiting_bet = State()


class AddChannelStates(StatesGroup):
    waiting_title = State()
    waiting_chat_id = State()
    waiting_link = State()


class TaskStates(StatesGroup):
    waiting_title = State()
    waiting_description = State()
    waiting_reward = State()
    waiting_mode = State()
    waiting_min_days = State()
    waiting_revoke = State()
    waiting_notify = State()


class AdjustPointsStates(StatesGroup):
    waiting_user_id = State()
    waiting_amount = State()


class AdjustDonationStates(StatesGroup):
    waiting_user_id = State()
    waiting_amount = State()


def is_admin(user_id: int) -> bool:
    return user_id in ADMIN_IDS


def today_moscow() -> str:
    return datetime.now(MOSCOW).date().isoformat()


def yesterday_moscow() -> str:
    return (
        datetime.now(MOSCOW).date() - timedelta(days=1)
    ).isoformat()


def midnight_timer() -> str:
    current = datetime.now(MOSCOW)
    tomorrow = (current + timedelta(days=1)).replace(
        hour=0,
        minute=0,
        second=0,
        microsecond=0,
    )

    seconds = int((tomorrow - current).total_seconds())
    hours, remainder = divmod(seconds, 3600)
    minutes, seconds = divmod(remainder, 60)

    return f"{hours:02d}:{minutes:02d}:{seconds:02d}"


def register_user(message: Message) -> None:
    db.register_user(
        user_id=message.from_user.id,
        username=message.from_user.username or "",
        first_name=message.from_user.first_name or "",
    )


def main_menu(user_id: int) -> ReplyKeyboardMarkup:
    rows = [
        [
            KeyboardButton(text="🎁 Получить бонус"),
            KeyboardButton(text="🎡 Колёса"),
        ],
        [
            KeyboardButton(text="📣 Задания"),
            KeyboardButton(text="🏆 Топ-20"),
        ],
        [
            KeyboardButton(text="💎 Платные подписчики"),
            KeyboardButton(text="📊 Профиль"),
        ],
    ]

    if is_admin(user_id):
        rows.append(
            [
                KeyboardButton(text="🛠 Админ-панель"),
            ]
        )

    return ReplyKeyboardMarkup(
        keyboard=rows,
        resize_keyboard=True,
        input_field_placeholder="Выберите действие",
    )


def admin_menu() -> ReplyKeyboardMarkup:
    return ReplyKeyboardMarkup(
        keyboard=[
            [
                KeyboardButton(text="📊 Статистика"),
                KeyboardButton(text="📣 Каналы"),
            ],
            [
                KeyboardButton(text="➕ Добавить канал"),
                KeyboardButton(text="➖ Убрать канал"),
            ],
            [
                KeyboardButton(text="📝 Создать задание"),
                KeyboardButton(text="🎡 Список колёс"),
            ],
            [
                KeyboardButton(text="➕ Изменить баллы"),
                KeyboardButton(text="💰 Изменить донат"),
            ],
            [
                KeyboardButton(text="🏆 Управление топ-20"),
            ],
            [
                KeyboardButton(text="🔙 В меню"),
            ],
        ],
        resize_keyboard=True,
    )


def channel_keyboard(prefix: str) -> InlineKeyboardMarkup:
    channels = db.get_channels()

    rows = [
        [
            InlineKeyboardButton(
                text=f"{channel['id']}. {channel['title']}"[:60],
                callback_data=f"{prefix}:{channel['id']}",
            )
        ]
        for channel in channels
    ]

    return InlineKeyboardMarkup(inline_keyboard=rows)


def subscription_keyboard(
    channel: db.sqlite3.Row,
) -> InlineKeyboardMarkup:
    rows = []

    if channel["channel_invite_link"]:
        rows.append(
            [
                InlineKeyboardButton(
                    text="📣 Подписаться на канал",
                    url=channel["channel_invite_link"],
                )
            ]
        )

    rows.append(
        [
            InlineKeyboardButton(
                text="✅ Проверить подписку",
                callback_data="subscription:check",
            )
        ]
    )

    if SUPPORT_USERNAME:
        rows.append(
            [
                InlineKeyboardButton(
                    text="🆘 Поддержка",
                    url=f"https://t.me/{SUPPORT_USERNAME.lstrip('@')}",
                )
            ]
        )

    return InlineKeyboardMarkup(inline_keyboard=rows)


def task_keyboard(tasks: list) -> InlineKeyboardMarkup:
    rows = []

    for task in tasks:
        rows.append(
            [
                InlineKeyboardButton(
                    text=f"🎯 {task['title']} +{task['reward']}"[:64],
                    callback_data=f"task:{task['id']}",
                )
            ]
        )

    rows.append(
        [
            InlineKeyboardButton(
                text="🔙 В меню",
                callback_data="common:menu",
            )
        ]
    )

    return InlineKeyboardMarkup(inline_keyboard=rows)


def wheel_list_keyboard() -> InlineKeyboardMarkup:
    rows = []

    for wheel in db.get_wheels():
        rows.append(
            [
                InlineKeyboardButton(
                    text=wheel["name"][:60],
                    callback_data=f"wheelselect:{wheel['id']}",
                )
            ]
        )

    rows.append(
        [
            InlineKeyboardButton(
                text="🔙 В меню",
                callback_data="common:menu",
            )
        ]
    )

    return InlineKeyboardMarkup(inline_keyboard=rows)


def wheel_bet_keyboard(wheel_id: int) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text="1",
                    callback_data=f"wheelbet:{wheel_id}:1",
                ),
                InlineKeyboardButton(
                    text="3",
                    callback_data=f"wheelbet:{wheel_id}:3",
                ),
                InlineKeyboardButton(
                    text="5",
                    callback_data=f"wheelbet:{wheel_id}:5",
                ),
                InlineKeyboardButton(
                    text="10",
                    callback_data=f"wheelbet:{wheel_id}:10",
                ),
            ],
            [
                InlineKeyboardButton(
                    text="✏️ Своя ставка",
                    callback_data=f"wheelcustom:{wheel_id}",
                )
            ],
            [
                InlineKeyboardButton(
                    text="🔙 К колёсам",
                    callback_data="wheel:back",
                )
            ],
        ]
    )


def admin_top_keyboard(channel_id: int) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text="♻️ Обнулить весь топ",
                    callback_data=f"top:reset:{channel_id}",
                )
            ],
            [
                InlineKeyboardButton(
                    text="↩️ Вернуть последнее действие",
                    callback_data="top:restore",
                )
            ],
            [
                InlineKeyboardButton(
                    text="🔙 В меню",
                    callback_data="common:admin",
                )
            ],
        ]
    )


async def get_selected_channel(user_id: int):
    row = db.get_user_channel(user_id)

    if row is None or row["channel_id"] is None:
        return None

    return row


async def check_subscription(
    bot: Bot,
    user_id: int,
    channel: db.sqlite3.Row,
) -> bool:
    try:
        member = await bot.get_chat_member(
            chat_id=channel["channel_chat_id"],
            user_id=user_id,
        )

        allowed = {"member", "administrator", "creator"}

        subscribed = (
            member.status in allowed
            or (
                member.status == "restricted"
                and bool(getattr(member, "is_member", False))
            )
        )

        db.set_subscription_status(
            user_id=user_id,
            channel_id=channel["channel_id"],
            subscribed=subscribed,
        )

        return subscribed

    except TelegramAPIError as error:
        logger.warning(
            "Не удалось проверить подписку user=%s channel=%s: %s",
            user_id,
            channel["channel_id"],
            error,
        )
        return False


async def show_subscription_prompt(
    message: Message,
    user_id: int,
) -> None:
    channel = await get_selected_channel(user_id)

    if channel is None:
        await message.answer(
            "⚠️ Канал пока не настроен. "
            "Администратор должен добавить его в панели."
        )
        return

    await message.answer(
        f"📣 <b>Подпишитесь на канал «{html.escape(channel['channel_title'])}»</b>\n\n"
        "Подписка обязательна для участия в рейтинге и получения бонусов.",
        reply_markup=subscription_keyboard(channel),
    )


async def onboarding(
    message: Message,
    state: FSMContext,
) -> None:
    user = db.get_user(message.from_user.id)

    if user is None:
        return

    if not user["tiktok_username"]:
        await state.set_state(OnboardingStates.waiting_tiktok)
        await message.answer(
            "🎵 Перед началом укажите свой TikTok username.\n\n"
            "Например:\n"
            "<code>@my_tiktok</code>"
        )
        return

    await show_subscription_prompt(message, message.from_user.id)


async def prepare_user(
    message: Message,
    state: FSMContext,
) -> bool:
    register_user(message)

    user_channel = await get_selected_channel(message.from_user.id)

    if user_channel is None:
        channels = db.get_channels()

        if len(channels) == 0:
            await message.answer(
                "⚠️ Активных каналов пока нет. "
                "Администратор должен добавить канал."
            )
            return False

        if len(channels) == 1:
            db.assign_channel(
                message.from_user.id,
                int(channels[0]["id"]),
            )
            user_channel = await get_selected_channel(
                message.from_user.id
            )
        else:
            await message.answer(
                "📣 Выберите канал, в котором будете участвовать:",
                reply_markup=channel_keyboard("choosechannel"),
            )
            return False

    user = db.get_user(message.from_user.id)

    if user is None or not user["tiktok_username"]:
        await state.set_state(OnboardingStates.waiting_tiktok)
        await message.answer(
            "🎵 Укажите свой TikTok username.\n\n"
            "Например: <code>@my_tiktok</code>"
        )
        return False

    subscribed = await check_subscription(
        message.bot,
        message.from_user.id,
        user_channel,
    )

    if not subscribed:
        await show_subscription_prompt(
            message,
            message.from_user.id,
        )
        return False

    return True


async def send_task_notification(
    bot: Bot,
    user_id: int,
    task: db.sqlite3.Row,
) -> None:
    try:
        await bot.send_message(
            user_id,
            "📣 <b>Новое задание!</b>\n\n"
            f"{html.escape(task['title'])}\n"
            f"{html.escape(task['description'])}\n\n"
            f"Награда: <b>+{task['reward']}</b> баллов",
        )
    except RetryAfter as error:
        await asyncio.sleep(float(error.retry_after))

        try:
            await bot.send_message(
                user_id,
                "📣 <b>Новое задание!</b>\n\n"
                f"{html.escape(task['title'])}\n"
                f"Награда: <b>+{task['reward']}</b> баллов",
            )
        except TelegramAPIError as retry_error:
            logger.warning(
                "Повторная ошибка уведомления %s: %s",
                user_id,
                retry_error,
            )
    except TelegramAPIError as error:
        logger.warning(
            "Не удалось уведомить пользователя %s: %s",
            user_id,
            error,
        )


class BanMiddleware(BaseMiddleware):
    async def __call__(self, handler, event, data):
        user = getattr(event, "from_user", None)

        if user is not None and not is_admin(user.id):
            row = db.get_user(user.id)

            if row and int(row["is_banned"]) == 1:
                reason = html.escape(
                    row["ban_reason"] or "Причина не указана"
                )

                if isinstance(event, CallbackQuery):
                    await event.answer(
                        "🚫 Вы заблокированы",
                        show_alert=True,
                    )

                    if event.message:
                        await event.message.answer(
                            f"🚫 <b>Вы заблокированы</b>\n\nПричина: {reason}"
                        )
                elif isinstance(event, Message):
                    await event.answer(
                        f"🚫 <b>Вы заблокированы</b>\n\nПричина: {reason}"
                    )

                return

        return await handler(event, data)


router.message.outer_middleware(BanMiddleware())
router.callback_query.outer_middleware(BanMiddleware())


@router.message(Command("start"))
async def start_handler(
    message: Message,
    state: FSMContext,
    command: CommandObject,
) -> None:
    await state.clear()
    register_user(message)

    payload = (command.args or "").strip()

    channels = db.get_channels()

    if payload.startswith("ref_") and len(payload) > 4:
        try:
            referrer_id = int(payload[4:])

            if channels and db.get_user_channel(message.from_user.id):
                channel_id = db.get_user_channel(
                    message.from_user.id
                )["channel_id"]

                if channel_id:
                    db.attach_referrer(
                        referred_id=message.from_user.id,
                        referrer_id=referrer_id,
                        channel_id=int(channel_id),
                    )
        except ValueError:
            logger.warning("Некорректный referral payload: %s", payload)

    user_channel = await get_selected_channel(message.from_user.id)

    if user_channel is None and len(channels) > 1:
        await message.answer(
            "👋 Добро пожаловать!\n\n"
            "Сначала выберите нужный канал:",
            reply_markup=channel_keyboard("choosechannel"),
        )
        return

    if user_channel is None and len(channels) == 1:
        db.assign_channel(
            message.from_user.id,
            int(channels[0]["id"]),
        )

    await onboarding(message, state)


@router.callback_query(F.data.startswith("choosechannel:"))
async def choose_channel_handler(
    callback: CallbackQuery,
    state: FSMContext,
) -> None:
    try:
        channel_id = int(callback.data.split(":")[1])
    except ValueError:
        await callback.answer("Ошибка канала", show_alert=True)
        return

    channel = db.get_channel(channel_id)

    if channel is None or not channel["is_active"]:
        await callback.answer(
            "Канал недоступен",
            show_alert=True,
        )
        return

    db.assign_channel(callback.from_user.id, channel_id)
    await callback.answer("Канал выбран")

    if callback.message:
        await callback.message.answer(
            f"✅ Вы выбрали канал «{html.escape(channel['title'])}»."
        )

        await onboarding(callback.message, state)


@router.message(OnboardingStates.waiting_tiktok)
async def onboarding_tiktok(
    message: Message,
    state: FSMContext,
) -> None:
    value = (message.text or "").strip()

    if not value:
        await message.answer("❌ TikTok username не может быть пустым.")
        return

    if len(value) > 100:
        await message.answer("❌ Username слишком длинный.")
        return

    if not value.startswith("@"):
        value = f"@{value}"

    db.set_tiktok_username(message.from_user.id, value)
    await state.clear()

    await message.answer(
        f"✅ TikTok username сохранён: <b>{html.escape(value)}</b>"
    )

    await show_subscription_prompt(
        message,
        message.from_user.id,
    )


@router.callback_query(F.data == "subscription:check")
async def subscription_check(
    callback: CallbackQuery,
) -> None:
    channel = await get_selected_channel(callback.from_user.id)

    if channel is None:
        await callback.answer(
            "Канал не выбран",
            show_alert=True,
        )
        return

    subscribed = await check_subscription(
        callback.bot,
        callback.from_user.id,
        channel,
    )

    if not subscribed:
        await callback.answer(
            "Подписка не найдена",
            show_alert=True,
        )

        if callback.message:
            await callback.message.answer(
                "❌ Я не вижу подписку.\n\n"
                "Подпишитесь на канал и нажмите кнопку проверки ещё раз."
            )

        return

    await callback.answer("Подписка подтверждена")

    if callback.message:
        await callback.message.answer(
            "✅ Подписка подтверждена!\n\n"
            "Теперь можно пользоваться ботом.",
            reply_markup=main_menu(callback.from_user.id),
        )


@router.message(F.text == "🔙 В меню")
async def menu_handler(
    message: Message,
    state: FSMContext,
) -> None:
    await state.clear()

    await message.answer(
        "🏠 Главное меню",
        reply_markup=main_menu(message.from_user.id),
    )


@router.message(F.text == "🎵 Изменить TikTok")
async def change_tiktok_handler(
    message: Message,
    state: FSMContext,
) -> None:
    await state.set_state(ProfileStates.waiting_tiktok)
    await message.answer(
        "🎵 Введите новый TikTok username:"
    )


@router.message(ProfileStates.waiting_tiktok)
async def change_tiktok_input(
    message: Message,
    state: FSMContext,
) -> None:
    value = (message.text or "").strip()

    if not value:
        await message.answer("❌ Username не может быть пустым.")
        return

    if not value.startswith("@"):
        value = f"@{value}"

    db.set_tiktok_username(message.from_user.id, value)
    await state.clear()

    await message.answer(
        "✅ TikTok username изменён.",
        reply_markup=main_menu(message.from_user.id),
    )


@router.message(F.text == "🎁 Получить бонус")
async def daily_bonus_handler(
    message: Message,
    state: FSMContext,
) -> None:
    if not await prepare_user(message, state):
        return

    user_channel = await get_selected_channel(message.from_user.id)
    channel_id = int(user_channel["channel_id"])

    wallet = db.get_wallet(
        message.from_user.id,
        channel_id,
    )

    streak_preview = int(wallet["streak"]) + 1

    if streak_preview >= 7:
        reward = 10
    elif streak_preview == 3:
        reward = 5
    elif streak_preview == 2:
        reward = 2
    else:
        reward = 1

    result = db.claim_daily_bonus(
        user_id=message.from_user.id,
        channel_id=channel_id,
        today=today_moscow(),
        reward=reward,
    )

    if not result["ok"] and result["reason"] == "already_claimed":
        await message.answer(
            "🎁 Вы уже получили бонус сегодня.\n\n"
            f"🔥 Серия: <b>{result['streak']}</b>\n"
            f"💰 Баланс: <b>{result['balance']}</b>\n"
            f"До нового дня: <b>{midnight_timer()}</b>"
        )
        return

    if not result["ok"]:
        await message.answer("❌ Не удалось начислить бонус.")
        return

    db.reward_referrer_for_daily(
        referred_id=message.from_user.id,
        reward_date=today_moscow(),
    )

    await message.answer(
        "🎁 <b>Бонус получен!</b>\n\n"
        f"Начислено: <b>+{result['reward']}</b>\n"
        f"🔥 Серия: <b>{result['streak']}</b>\n"
        f"💰 Баланс: <b>{result['balance']}</b>\n\n"
        f"Следующий бонус через: <b>{midnight_timer()}</b>"
    )


@router.message(F.text == "🎡 Колёса")
async def wheels_handler(
    message: Message,
    state: FSMContext,
) -> None:
    if not await prepare_user(message, state):
        return

    await message.answer(
        "🎡 <b>Колёса фортуны</b>\n\n"
        "Выберите колесо:",
        reply_markup=wheel_list_keyboard(),
    )


@router.callback_query(F.data.startswith("wheelselect:"))
async def wheel_select_handler(
    callback: CallbackQuery,
) -> None:
    try:
        wheel_id = int(callback.data.split(":")[1])
    except ValueError:
        await callback.answer("Ошибка колеса", show_alert=True)
        return

    wheel = db.get_wheel(wheel_id)

    if wheel is None:
        await callback.answer("Колесо недоступно", show_alert=True)
        return

    await callback.answer()

    if callback.message:
        await callback.message.edit_text(
            f"{wheel['name']}\n\n"
            f"{html.escape(wheel['description'])}\n\n"
            f"Ставка: от <b>{wheel['min_bet']}</b> "
            f"до <b>{wheel['max_bet']}</b>\n\n"
            "Выберите ставку:",
            reply_markup=wheel_bet_keyboard(wheel_id),
        )


@router.callback_query(F.data == "wheel:back")
async def wheel_back_handler(
    callback: CallbackQuery,
) -> None:
    await callback.answer()

    if callback.message:
        await callback.message.edit_text(
            "🎡 Выберите колесо:",
            reply_markup=wheel_list_keyboard(),
        )


@router.callback_query(F.data.startswith("wheelcustom:"))
async def custom_bet_start(
    callback: CallbackQuery,
    state: FSMContext,
) -> None:
    try:
        wheel_id = int(callback.data.split(":")[1])
    except ValueError:
        await callback.answer("Ошибка колеса", show_alert=True)
        return

    await state.update_data(wheel_id=wheel_id)
    await state.set_state(CustomBetStates.waiting_bet)
    await callback.answer()

    if callback.message:
        await callback.message.answer(
            "✏️ Введите ставку целым числом:"
        )


def choose_wheel_outcome(wheel: db.sqlite3.Row) -> dict:
    outcomes = json.loads(wheel["outcomes_json"])
    weights = [int(item["weight"]) for item in outcomes]

    return random.choices(
        outcomes,
        weights=weights,
        k=1,
    )[0]


async def spin_and_show(
    message: Message,
    user_id: int,
    wheel_id: int,
    bet: int,
) -> None:
    channel = await get_selected_channel(user_id)

    if channel is None:
        await message.answer("❌ Канал не выбран.")
        return

    subscribed = await check_subscription(
        message.bot,
        user_id,
        channel,
    )

    if not subscribed:
        await message.answer(
            "🚫 Для вращения нужно быть подписанным на канал."
        )
        return

    wheel = db.get_wheel(wheel_id)

    if wheel is None:
        await message.answer("❌ Колесо недоступно.")
        return

    if bet < int(wheel["min_bet"]) or bet > int(wheel["max_bet"]):
        await message.answer(
            f"❌ Ставка должна быть от {wheel['min_bet']} "
            f"до {wheel['max_bet']}."
        )
        return

    wallet = db.get_wallet(
        user_id,
        int(channel["channel_id"]),
    )

    if wallet is None or int(wallet["balance"]) < bet:
        await message.answer(
            f"❌ Недостаточно баллов.\n"
            f"Ваш баланс: <b>{wallet['balance'] if wallet else 0}</b>"
        )
        return

    outcome = choose_wheel_outcome(wheel)
    multiplier = int(outcome["multiplier"])
    reward = bet * multiplier

    success = db.spin_wheel(
        user_id=user_id,
        channel_id=int(channel["channel_id"]),
        wheel_id=wheel_id,
        bet=bet,
        reward=reward,
        multiplier=multiplier,
        spin_date=today_moscow(),
    )

    if not success:
        await message.answer("❌ Не удалось выполнить вращение.")
        return

    frames = [
        "🎡 Колесо вращается...",
        "🎡 Колесо замедляется...",
        "🎡 Остался последний оборот...",
    ]

    for frame in frames:
        try:
            await message.edit_text(frame)
            await asyncio.sleep(0.4)
        except TelegramAPIError as error:
            logger.warning("Ошибка анимации: %s", error)

    wallet_after = db.get_wallet(
        user_id,
        int(channel["channel_id"]),
    )

    if multiplier == 0:
        result = f"😔 Проигрыш: <b>{bet}</b> баллов"
    elif multiplier == 1:
        result = f"🙂 Возврат ставки: <b>{bet}</b> баллов"
    else:
        result = (
            f"🎉 Выигрыш x{multiplier}: "
            f"<b>{reward}</b> баллов"
        )

    await message.edit_text(
        "🎡 <b>Результат</b>\n\n"
        f"{result}\n\n"
        f"💰 Баланс: <b>{wallet_after['balance']}</b>",
        reply_markup=wheel_bet_keyboard(wheel_id),
    )


@router.callback_query(F.data.startswith("wheelbet:"))
async def wheel_bet_handler(
    callback: CallbackQuery,
) -> None:
    try:
        _, wheel_id_text, bet_text = callback.data.split(":")
        wheel_id = int(wheel_id_text)
        bet = int(bet_text)
    except ValueError:
        await callback.answer("Ошибка ставки", show_alert=True)
        return

    await callback.answer()

    if callback.message:
        await spin_and_show(
            callback.message,
            callback.from_user.id,
            wheel_id,
            bet,
        )


@router.message(CustomBetStates.waiting_bet)
async def custom_bet_input(
    message: Message,
    state: FSMContext,
) -> None:
    try:
        bet = int((message.text or "").strip())
    except ValueError:
        await message.answer("❌ Введите целое число.")
        return

    data = await state.get_data()
    await state.clear()

    spin_message = await message.answer(
        "🎡 Подготавливаем колесо..."
    )

    await spin_and_show(
        spin_message,
        message.from_user.id,
        int(data["wheel_id"]),
        bet,
    )


@router.message(F.text == "📣 Задания")
async def tasks_handler(
    message: Message,
    state: FSMContext,
) -> None:
    if not await prepare_user(message, state):
        return

    channel = await get_selected_channel(message.from_user.id)
    tasks = db.get_tasks(int(channel["channel_id"]))

    if not tasks:
        await message.answer("📣 Активных заданий пока нет.")
        return

    text = "📣 <b>Задания</b>\n\n"

    for task in tasks:
        text += (
            f"▫️ <b>{html.escape(task['title'])}</b>\n"
            f"Награда: +{task['reward']}\n"
            f"{html.escape(task['description'])}\n\n"
        )

    await message.answer(
        text,
        reply_markup=task_keyboard(tasks),
    )


@router.callback_query(F.data.startswith("task:"))
async def task_claim_handler(
    callback: CallbackQuery,
) -> None:
    try:
        task_id = int(callback.data.split(":")[1])
    except ValueError:
        await callback.answer("Ошибка задания", show_alert=True)
        return

    task = db.get_task(task_id)

    if task is None or not task["is_active"]:
        await callback.answer(
            "Задание больше недоступно.",
            show_alert=True,
        )
        return

    channel = db.get_channel(int(task["channel_id"]))

    if channel is None:
        await callback.answer("Канал не найден.", show_alert=True)
        return

    subscribed = await check_subscription(
        callback.bot,
        callback.from_user.id,
        {
            "channel_id": channel["id"],
            "channel_chat_id": channel["chat_id"],
        },
    )

    if not subscribed:
        await callback.answer(
            "Сначала подпишитесь на канал.",
            show_alert=True,
        )
        return

    result = db.claim_task(
        user_id=callback.from_user.id,
        task_id=task_id,
        today=today_moscow(),
    )

    if not result["ok"]:
        if result["reason"] == "already_claimed":
            await callback.answer(
                "Вы уже получали эту награду.",
                show_alert=True,
            )
        else:
            await callback.answer(
                "Не удалось получить награду.",
                show_alert=True,
            )
        return

    await callback.answer("Награда начислена!")

    if callback.message:
        await callback.message.answer(
            "🎉 <b>Задание выполнено!</b>\n\n"
            f"Начислено: <b>+{result['reward']}</b>\n"
            f"Баланс: <b>{result['balance']}</b>"
        )


@router.message(F.text == "📊 Профиль")
async def profile_handler(
    message: Message,
    state: FSMContext,
) -> None:
    if not await prepare_user(message, state):
        return

    user = db.get_user(message.from_user.id)
    channel = await get_selected_channel(message.from_user.id)
    wallet = db.get_wallet(
        message.from_user.id,
        int(channel["channel_id"]),
    )

    referral_link = (
        f"https://t.me/{(await message.bot.get_me()).username}"
        f"?start=ref_{message.from_user.id}"
    )

    await message.answer(
        "📊 <b>Профиль</b>\n\n"
        f"🎵 TikTok: <b>{html.escape(user['tiktok_username'])}</b>\n"
        f"📣 Канал: <b>{html.escape(channel['channel_title'])}</b>\n"
        f"💰 Баллы: <b>{wallet['balance']}</b>\n"
        f"🔥 Серия: <b>{wallet['streak']}</b>\n"
        f"💎 Донаты: <b>{wallet['donation_total']} ₽</b>\n\n"
        f"🔗 Реферальная ссылка:\n<code>{referral_link}</code>",
        reply_markup=ReplyKeyboardMarkup(
            keyboard=[
                [
                    KeyboardButton(text="🎵 Изменить TikTok"),
                ],
                [
                    KeyboardButton(text="🔙 В меню"),
                ],
            ],
            resize_keyboard=True,
        ),
    )


@router.message(F.text == "🏆 Топ-20")
async def top_handler(
    message: Message,
    state: FSMContext,
) -> None:
    if not await prepare_user(message, state):
        return

    channel = await get_selected_channel(message.from_user.id)
    rows = db.get_top20(int(channel["channel_id"]))

    if not rows:
        await message.answer("🏆 Рейтинг пока пуст.")
        return

    text = (
        f"🏆 <b>Топ-20 канала "
        f"{html.escape(channel['channel_title'])}</b>\n\n"
    )

    for index, row in enumerate(rows, start=1):
        name = row["tiktok_username"] or "TikTok не указан"
        paid = " 💎" if int(row["donation_total"]) > 0 else ""

        text += (
            f"<b>{index}.</b> {html.escape(name)}{paid} — "
            f"<b>{row['balance']}</b> баллов"
        )

        if int(row["donation_total"]) > 0:
            text += f" / {row['donation_total']} ₽"

        text += "\n"

    await message.answer(text)


@router.message(F.text == "💎 Платные подписчики")
async def paid_menu_handler(message: Message) -> None:
    await message.answer(
        "💎 <b>Платные подписчики</b>\n\n"
        "Оплата пока недоступна.\n"
        "Раздел уже подготовлен для будущего подключения "
        "донатов в рублях."
    )


@router.message(F.text == "🛠 Админ-панель")
async def admin_panel_handler(message: Message) -> None:
    if not is_admin(message.from_user.id):
        await message.answer("❌ Нет доступа.")
        return

    await message.answer(
        "🛠 <b>Админ-панель</b>",
        reply_markup=admin_menu(),
    )


@router.message(F.text == "📣 Каналы")
async def admin_channels_handler(message: Message) -> None:
    if not is_admin(message.from_user.id):
        return

    channels = db.get_channels(active_only=False)

    if not channels:
        await message.answer("Каналов пока нет.")
        return

    text = "📣 <b>Каналы</b>\n\n"

    for channel in channels:
        status = "✅" if channel["is_active"] else "❌"

        text += (
            f"{status} <b>{channel['id']}. "
            f"{html.escape(channel['title'])}</b>\n"
            f"ID: <code>{html.escape(channel['chat_id'])}</code>\n\n"
        )

    await message.answer(text)


@router.message(F.text == "➕ Добавить канал")
async def add_channel_start(
    message: Message,
    state: FSMContext,
) -> None:
    if not is_admin(message.from_user.id):
        return

    await state.set_state(AddChannelStates.waiting_title)
    await message.answer("Введите название канала:")


@router.message(AddChannelStates.waiting_title)
async def add_channel_title(
    message: Message,
    state: FSMContext,
) -> None:
    await state.update_data(title=(message.text or "").strip())
    await state.set_state(AddChannelStates.waiting_chat_id)
    await message.answer(
        "Введите Telegram ID канала или @username:\n"
        "Например: <code>-1001234567890</code>"
    )


@router.message(AddChannelStates.waiting_chat_id)
async def add_channel_chat_id(
    message: Message,
    state: FSMContext,
) -> None:
    await state.update_data(chat_id=(message.text or "").strip())
    await state.set_state(AddChannelStates.waiting_link)
    await message.answer(
        "Введите ссылку-приглашение на канал.\n"
        "Если её нет, напишите: <code>-</code>"
    )


@router.message(AddChannelStates.waiting_link)
async def add_channel_link(
    message: Message,
    state: FSMContext,
) -> None:
    data = await state.get_data()
    link = (message.text or "").strip()

    if link == "-":
        link = ""

    channel_id = db.create_channel(
        title=data["title"],
        chat_id=data["chat_id"],
        invite_link=link,
    )

    await state.clear()

    if channel_id is None:
        await message.answer(
            "❌ Такой Telegram-канал уже добавлен."
        )
        return

    db.audit_log(
        message.from_user.id,
        "create_channel",
        str(channel_id),
    )

    await message.answer(
        f"✅ Канал создан. ID записи: <code>{channel_id}</code>"
    )


@router.message(F.text == "➖ Убрать канал")
async def remove_channel_start(message: Message) -> None:
    if not is_admin(message.from_user.id):
        return

    await message.answer(
        "Выберите канал:",
        reply_markup=channel_keyboard("removechannel"),
    )


@router.callback_query(F.data.startswith("removechannel:"))
async def remove_channel_handler(
    callback: CallbackQuery,
) -> None:
    if not is_admin(callback.from_user.id):
        await callback.answer("Нет доступа", show_alert=True)
        return

    channel_id = int(callback.data.split(":")[1])
    success = db.deactivate_channel(channel_id)

    await callback.answer(
        "Канал отключён" if success else "Канал не найден",
        show_alert=True,
    )


@router.message(F.text == "📝 Создать задание")
async def create_task_start(
    message: Message,
) -> None:
    if not is_admin(message.from_user.id):
        return

    await message.answer(
        "Выберите канал для задания:",
        reply_markup=channel_keyboard("taskchannel"),
    )


@router.callback_query(F.data.startswith("taskchannel:"))
async def task_channel_selected(
    callback: CallbackQuery,
    state: FSMContext,
) -> None:
    if not is_admin(callback.from_user.id):
        await callback.answer("Нет доступа", show_alert=True)
        return

    channel_id = int(callback.data.split(":")[1])
    await state.update_data(channel_id=channel_id)
    await state.set_state(TaskStates.waiting_title)
    await callback.answer()

    if callback.message:
        await callback.message.answer(
            "Введите название задания:"
        )


@router.message(TaskStates.waiting_title)
async def task_title_input(
    message: Message,
    state: FSMContext,
) -> None:
    await state.update_data(title=(message.text or "").strip())
    await state.set_state(TaskStates.waiting_description)
    await message.answer("Введите описание задания:")


@router.message(TaskStates.waiting_description)
async def task_description_input(
    message: Message,
    state: FSMContext,
) -> None:
    await state.update_data(
        description=(message.text or "").strip()
    )
    await state.set_state(TaskStates.waiting_reward)
    await message.answer("Введите награду в баллах:")


@router.message(TaskStates.waiting_reward)
async def task_reward_input(
    message: Message,
    state: FSMContext,
) -> None:
    try:
        reward = int((message.text or "").strip())
    except ValueError:
        await message.answer("Введите целое число.")
        return

    if reward <= 0:
        await message.answer("Награда должна быть больше нуля.")
        return

    await state.update_data(reward=reward)
    await state.set_state(TaskStates.waiting_mode)
    await message.answer(
        "Введите режим:\n"
        "<code>once</code> — один раз\n"
        "<code>daily</code> — каждый день"
    )


@router.message(TaskStates.waiting_mode)
async def task_mode_input(
    message: Message,
    state: FSMContext,
) -> None:
    mode = (message.text or "").strip().lower()

    if mode not in {"once", "daily"}:
        await message.answer("Напишите once или daily.")
        return

    await state.update_data(mode=mode)
    await state.set_state(TaskStates.waiting_min_days)
    await message.answer(
        "Сколько дней пользователь должен быть подписан?\n"
        "Для обычного задания напишите 0."
    )


@router.message(TaskStates.waiting_min_days)
async def task_min_days_input(
    message: Message,
    state: FSMContext,
) -> None:
    try:
        days = int((message.text or "").strip())
    except ValueError:
        await message.answer("Введите число дней.")
        return

    if days < 0:
        await message.answer("Количество дней не может быть отрицательным.")
        return

    await state.update_data(min_days=days)
    await state.set_state(TaskStates.waiting_revoke)
    await message.answer(
        "Снимать награду при отписке?\n"
        "Напишите: да или нет"
    )


@router.message(TaskStates.waiting_revoke)
async def task_revoke_input(
    message: Message,
    state: FSMContext,
) -> None:
    value = (message.text or "").strip().lower()

    if value not in {"да", "нет"}:
        await message.answer("Напишите да или нет.")
        return

    await state.update_data(revoke=value == "да")
    await state.set_state(TaskStates.waiting_notify)
    await message.answer(
        "Отправить уведомление зарегистрированным пользователям?\n"
        "Напишите: да или нет"
    )


@router.message(TaskStates.waiting_notify)
async def task_notify_input(
    message: Message,
    state: FSMContext,
) -> None:
    value = (message.text or "").strip().lower()

    if value not in {"да", "нет"}:
        await message.answer("Напишите да или нет.")
        return

    data = await state.get_data()
    notify = value == "да"

    task_id = db.create_task(
        channel_id=int(data["channel_id"]),
        title=data["title"],
        description=data["description"],
        reward=int(data["reward"]),
        mode=data["mode"],
        min_subscription_days=int(data["min_days"]),
        revoke_on_unsubscribe=bool(data["revoke"]),
        notify_users=notify,
    )

    task = db.get_task(task_id)

    await state.clear()

    await message.answer(
        f"✅ Задание создано. ID: <code>{task_id}</code>"
    )

    if notify and task:
        users = db.get_users_in_channel(int(data["channel_id"]))

        for user in users:
            await send_task_notification(
                message.bot,
                int(user["user_id"]),
                task,
            )
            await asyncio.sleep(random.uniform(0.05, 0.1))


@router.message(F.text == "➕ Изменить баллы")
async def adjust_points_start(
    message: Message,
    state: FSMContext,
) -> None:
    if not is_admin(message.from_user.id):
        return

    await state.set_state(AdjustPointsStates.waiting_user_id)
    await message.answer(
        "Введите Telegram ID пользователя:"
    )


@router.message(AdjustPointsStates.waiting_user_id)
async def adjust_points_user(
    message: Message,
    state: FSMContext,
) -> None:
    try:
        user_id = int((message.text or "").strip())
    except ValueError:
        await message.answer("ID должен быть числом.")
        return

    user = db.get_user_channel(user_id)

    if user is None or not user["channel_id"]:
        await message.answer("Пользователь или канал не найдены.")
        return

    await state.update_data(
        user_id=user_id,
        channel_id=int(user["channel_id"]),
    )
    await state.set_state(AdjustPointsStates.waiting_amount)

    await message.answer(
        "Введите изменение баланса.\n"
        "Например: <code>100</code> или <code>-50</code>"
    )


@router.message(AdjustPointsStates.waiting_amount)
async def adjust_points_amount(
    message: Message,
    state: FSMContext,
) -> None:
    try:
        amount = int((message.text or "").strip())
    except ValueError:
        await message.answer("Введите целое число.")
        return

    data = await state.get_data()

    success = db.add_points(
        user_id=int(data["user_id"]),
        channel_id=int(data["channel_id"]),
        amount=amount,
        kind="admin_adjustment",
        description=f"Изменение администратором {message.from_user.id}",
    )

    await state.clear()

    await message.answer(
        "✅ Баланс изменён." if success else "❌ Не удалось изменить баланс."
    )


@router.message(F.text == "💰 Изменить донат")
async def adjust_donation_start(
    message: Message,
    state: FSMContext,
) -> None:
    if not is_admin(message.from_user.id):
        return

    await state.set_state(AdjustDonationStates.waiting_user_id)
    await message.answer(
        "Введите Telegram ID пользователя:"
    )


@router.message(AdjustDonationStates.waiting_user_id)
async def adjust_donation_user(
    message: Message,
    state: FSMContext,
) -> None:
    try:
        user_id = int((message.text or "").strip())
    except ValueError:
        await message.answer("ID должен быть числом.")
        return

    user = db.get_user_channel(user_id)

    if user is None or not user["channel_id"]:
        await message.answer("Пользователь или канал не найдены.")
        return

    await state.update_data(
        user_id=user_id,
        channel_id=int(user["channel_id"]),
    )
    await state.set_state(AdjustDonationStates.waiting_amount)

    await message.answer(
        "Введите изменение доната в рублях.\n"
        "Например: <code>500</code> или <code>-100</code>"
    )


@router.message(AdjustDonationStates.waiting_amount)
async def adjust_donation_amount(
    message: Message,
    state: FSMContext,
) -> None:
    try:
        amount = int((message.text or "").strip())
    except ValueError:
        await message.answer("Введите целое число.")
        return

    data = await state.get_data()

    success = db.adjust_donation(
        user_id=int(data["user_id"]),
        channel_id=int(data["channel_id"]),
        amount=amount,
    )

    await state.clear()

    await message.answer(
        "✅ Сумма доната изменена."
        if success
        else "❌ Не удалось изменить донат."
    )


@router.message(F.text == "🎡 Список колёс")
async def admin_wheels_handler(message: Message) -> None:
    if not is_admin(message.from_user.id):
        return

    wheels = db.get_wheels()
    text = "🎡 <b>Колёса</b>\n\n"

    for wheel in wheels:
        text += (
            f"<b>{wheel['id']}. {html.escape(wheel['name'])}</b>\n"
            f"{html.escape(wheel['description'])}\n"
            f"Ставка: {wheel['min_bet']}–{wheel['max_bet']}\n\n"
        )

    await message.answer(text)


@router.message(F.text == "🏆 Управление топ-20")
async def admin_top_start(message: Message) -> None:
    if not is_admin(message.from_user.id):
        return

    await message.answer(
        "Выберите канал:",
        reply_markup=channel_keyboard("admintopchannel"),
    )


@router.callback_query(F.data.startswith("admintopchannel:"))
async def admin_top_channel(
    callback: CallbackQuery,
) -> None:
    if not is_admin(callback.from_user.id):
        await callback.answer("Нет доступа", show_alert=True)
        return

    channel_id = int(callback.data.split(":")[1])
    channel = db.get_channel(channel_id)
    rows = db.get_top20(channel_id)

    if channel is None:
        await callback.answer("Канал не найден", show_alert=True)
        return

    text = (
        f"🏆 <b>Топ-20: {html.escape(channel['title'])}</b>\n\n"
    )

    if not rows:
        text += "Рейтинг пуст."
    else:
        for index, row in enumerate(rows, start=1):
            name = row["tiktok_username"] or "не указан"
            paid = " 💎" if int(row["donation_total"]) > 0 else ""

            text += (
                f"{index}. {html.escape(name)}{paid} — "
                f"{row['balance']} баллов"
            )

            if int(row["donation_total"]) > 0:
                text += f", {row['donation_total']} ₽"

            text += "\n"

    await callback.answer()

    if callback.message:
        await callback.message.answer(
            text,
            reply_markup=admin_top_keyboard(channel_id),
        )


@router.callback_query(F.data.startswith("top:reset:"))
async def admin_reset_top(
    callback: CallbackQuery,
) -> None:
    if not is_admin(callback.from_user.id):
        await callback.answer("Нет доступа", show_alert=True)
        return

    channel_id = int(callback.data.split(":")[2])
    count = db.reset_top20(channel_id)

    db.audit_log(
        callback.from_user.id,
        "reset_top20",
        f"channel={channel_id}; count={count}",
    )

    await callback.answer(
        f"Обнулено участников: {count}",
        show_alert=True,
    )


@router.callback_query(F.data == "top:restore")
async def admin_restore_top(
    callback: CallbackQuery,
) -> None:
    if not is_admin(callback.from_user.id):
        await callback.answer("Нет доступа", show_alert=True)
        return

    snapshot = db.get_last_snapshot()

    if snapshot is None:
        await callback.answer(
            "Нет сохранённых действий.",
            show_alert=True,
        )
        return

    success = db.restore_snapshot(int(snapshot["id"]))

    await callback.answer(
        "Последнее действие восстановлено."
        if success
        else "Не удалось восстановить.",
        show_alert=True,
    )


@router.message(F.text == "📊 Статистика")
async def statistics_handler(message: Message) -> None:
    if not is_admin(message.from_user.id):
        return

    stats = db.get_statistics()

    text = (
        "📊 <b>Общая статистика</b>\n\n"
        f"👥 Пользователей: <b>{stats['users']}</b>\n"
        f"💰 Баллов в кошельках: <b>{stats['points']}</b>\n"
        f"💎 Донатов: <b>{stats['donations']} ₽</b>\n"
        f"🎯 Активных заданий: <b>{stats['tasks']}</b>\n"
        f"🎡 Вращений: <b>{stats['spins']}</b>\n"
    )

    for channel in db.get_channels():
        channel_stats = db.get_statistics(int(channel["id"]))

        text += (
            f"\n📣 <b>{html.escape(channel['title'])}</b>\n"
            f"Пользователей: {channel_stats['users']}\n"
            f"Баллов: {channel_stats['points']}\n"
            f"Донатов: {channel_stats['donations']} ₽\n"
            f"Вращений: {channel_stats['spins']}\n"
        )

    await message.answer(text)


@router.callback_query(F.data == "common:menu")
async def common_menu_callback(
    callback: CallbackQuery,
) -> None:
    await callback.answer()

    if callback.message:
        await callback.message.answer(
            "🏠 Главное меню",
            reply_markup=main_menu(callback.from_user.id),
        )


@router.callback_query(F.data == "common:admin")
async def common_admin_callback(
    callback: CallbackQuery,
) -> None:
    if not is_admin(callback.from_user.id):
        await callback.answer("Нет доступа", show_alert=True)
        return

    await callback.answer()

    if callback.message:
        await callback.message.answer(
            "🛠 Админ-панель",
            reply_markup=admin_menu(),
        )


async def settle_daily_pools(bot: Bot) -> None:
    pool_date = yesterday_moscow()

    for channel in db.get_channels():
        channel_id = int(channel["id"])
        pool = db.get_pool(channel_id, pool_date)

        if pool <= 0:
            db.settle_pool(
                channel_id=channel_id,
                pool_date=pool_date,
                winner_id=None,
                amount=pool,
            )
            continue

        users = db.get_eligible_pool_users(
            channel_id=channel_id,
            pool_date=pool_date,
        )

        if not users:
            db.settle_pool(
                channel_id=channel_id,
                pool_date=pool_date,
                winner_id=None,
                amount=pool,
            )
            continue

        weights = []

        for user in users:
            balance = int(user["balance"])
            weights.append(1 / max(1, balance + 1))

        winner = random.choices(
            users,
            weights=weights,
            k=1,
        )[0]

        winner_id = int(winner["user_id"])

        db.settle_pool(
            channel_id=channel_id,
            pool_date=pool_date,
            winner_id=winner_id,
            amount=pool,
        )

        try:
            await bot.send_message(
                winner_id,
                "🎉 Вы получили дневной бонус из пула проигрышей!\n\n"
                f"Начислено: <b>+{pool}</b> баллов.",
            )
        except TelegramAPIError as error:
            logger.warning(
                "Не удалось уведомить победителя пула %s: %s",
                winner_id,
                error,
            )


async def midnight_broadcast(bot: Bot) -> None:
    await settle_daily_pools(bot)

    text = (
        "🌅 <b>Новый день!</b>\n\n"
        "Не забудьте подписаться на канал и забрать ежедневный бонус."
    )

    for channel in db.get_channels():
        users = db.get_users_in_channel(int(channel["id"]))

        for user in users:
            try:
                await bot.send_message(
                    int(user["user_id"]),
                    text,
                )
            except RetryAfter as error:
                await asyncio.sleep(float(error.retry_after))
            except TelegramAPIError as error:
                logger.warning(
                    "Ошибка ночной рассылки user=%s: %s",
                    user["user_id"],
                    error,
                )

            await asyncio.sleep(random.uniform(0.05, 0.1))


async def main() -> None:
    if not BOT_TOKEN:
        raise RuntimeError(
            "Переменная BOT_TOKEN не задана."
        )

    db.init_db()

    bot = Bot(
        token=BOT_TOKEN,
        default=DefaultBotProperties(
            parse_mode=ParseMode.HTML,
        ),
    )

    dispatcher = Dispatcher()
    dispatcher.include_router(router)

    scheduler = AsyncIOScheduler(timezone=MOSCOW)

    scheduler.add_job(
        midnight_broadcast,
        trigger=CronTrigger(
            hour=0,
            minute=0,
            timezone=MOSCOW,
        ),
        args=[bot],
        id="midnight_broadcast",
        replace_existing=True,
        misfire_grace_time=300,
    )

    scheduler.start()

    logger.info("Бот запущен.")
    logger.info("Часовой пояс: %s", TIMEZONE)

    try:
        await dispatcher.start_polling(bot)
    finally:
        scheduler.shutdown(wait=False)
        await bot.session.close()
        logger.info("Бот остановлен корректно.")


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        logging.info("Бот остановлен пользователем.")
    except Exception:
        logging.exception("Критическая ошибка бота.")

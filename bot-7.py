import asyncio
import os
import sqlite3
import time

from aiogram import Bot, Dispatcher, F
from aiogram.filters import Command
from aiogram.types import (
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    LabeledPrice,
    Message,
    PreCheckoutQuery,
)

from dotenv import load_dotenv

load_dotenv()

BOT_TOKEN = os.environ["BOT_TOKEN"]
CHANNEL_ID = int(os.environ["CHANNEL_ID"])  # например -1001234567890
PRICE_STARS = int(os.getenv("PRICE_STARS", "100"))
PERIOD = 2592000  # 30 дней, другого периода Telegram не поддерживает

bot = Bot(BOT_TOKEN)
dp = Dispatcher()

db = sqlite3.connect("subs.db")
db.execute("CREATE TABLE IF NOT EXISTS subs (user_id INTEGER PRIMARY KEY, expires INTEGER)")
db.commit()


@dp.message(Command("start"))
async def start(m: Message):
    link = await bot.create_invoice_link(
        title="Доступ в приватку",
        description=f"Подписка на 30 дней, {PRICE_STARS} звёзд. Продлевается автоматически.",
        payload=f"sub:{m.from_user.id}",
        currency="XTR",
        prices=[LabeledPrice(label="Подписка", amount=PRICE_STARS)],
        subscription_period=PERIOD,
    )
    kb = InlineKeyboardMarkup(
        inline_keyboard=[[InlineKeyboardButton(text=f"Оплатить {PRICE_STARS} ⭐", url=link)]]
    )
    await m.answer("Оформи подписку, и я пришлю ссылку в канал.", reply_markup=kb)


@dp.pre_checkout_query()
async def pre_checkout(q: PreCheckoutQuery):
    await q.answer(ok=True)  # нужно ответить за 10 секунд


@dp.message(F.successful_payment)
async def paid(m: Message):
    p = m.successful_payment
    uid = m.from_user.id
    expires = p.subscription_expiration_date or int(time.time()) + PERIOD

    db.execute(
        "INSERT INTO subs (user_id, expires) VALUES (?, ?) "
        "ON CONFLICT(user_id) DO UPDATE SET expires = excluded.expires",
        (uid, expires),
    )
    db.commit()

    # Ссылку выдаём только при первой оплате, при автопродлении просто двигаем срок
    if p.is_recurring and not p.is_first_recurring:
        await m.answer("Подписка продлена ✅")
        return

    # на случай если человека раньше кикнули
    await bot.unban_chat_member(CHANNEL_ID, uid, only_if_banned=True)
    invite = await bot.create_chat_invite_link(
        CHANNEL_ID, member_limit=1, expire_date=int(time.time()) + 3600
    )
    await m.answer(f"Оплата прошла ✅\nТвоя ссылка (действует 1 час, один вход):\n{invite.invite_link}")


async def kick_expired():
    while True:
        now = int(time.time())
        rows = db.execute("SELECT user_id FROM subs WHERE expires < ?", (now - 3600,)).fetchall()
        for (uid,) in rows:
            try:
                await bot.ban_chat_member(CHANNEL_ID, uid)
                await bot.unban_chat_member(CHANNEL_ID, uid)  # чтобы мог вернуться после оплаты
                await bot.send_message(uid, "Подписка закончилась. Нажми /start, чтобы оформить снова.")
            except Exception as e:
                print("kick error", uid, e)
            db.execute("DELETE FROM subs WHERE user_id = ?", (uid,))
            db.commit()
        await asyncio.sleep(600)


async def main():
    asyncio.create_task(kick_expired())
    await dp.start_polling(bot)


if __name__ == "__main__":
    asyncio.run(main())

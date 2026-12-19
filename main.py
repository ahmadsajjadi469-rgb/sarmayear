
import os
import asyncio
import psycopg
from datetime import datetime
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from telegram import Update, ReplyKeyboardMarkup
from telegram.ext import (
    Application,
    CommandHandler,
    MessageHandler,
    ContextTypes,
    filters,
)

TOKEN = os.environ["BOT_TOKEN"]
ADMIN_ID = int(os.environ["ADMIN_ID"])
CARD_NUMBER = os.getenv("CARD_NUMBER", "")
DATABASE_URL = os.environ["DATABASE_URL"]
WEBHOOK_URL = os.environ["WEBHOOK_URL"].rstrip("/")
PORT = int(os.getenv("PORT", "10000"))

bot = Application.builder().token(TOKEN).build()

USER_MENU = [
    ["💰 موجودی من", "📜 تاریخچه"],
    ["📥 درخواست واریز", "📤 درخواست برداشت"],
    ["🆘 پشتیبانی"],
]

ADMIN_MENU = [
    ["➕ ثبت افزایش موجودی", "➖ ثبت کاهش موجودی"],
    ["📋 درخواست‌ها", "👥 کاربران"],
    ["🔙 منوی اصلی"],
]


def db():
    return psycopg.connect(DATABASE_URL)


def setup_db():
    with db() as con:
        con.execute("""
            CREATE TABLE IF NOT EXISTS users (
                uid BIGINT PRIMARY KEY,
                name TEXT,
                balance NUMERIC DEFAULT 0
            )
        """)
        con.execute("""
            CREATE TABLE IF NOT EXISTS history (
                id SERIAL PRIMARY KEY,
                uid BIGINT,
                amount NUMERIC,
                action TEXT,
                created TEXT
            )
        """)
        con.execute("""
            CREATE TABLE IF NOT EXISTS requests (
                id SERIAL PRIMARY KEY,
                uid BIGINT,
                amount NUMERIC,
                action TEXT,
                status TEXT DEFAULT 'در انتظار',
                created TEXT
            )
        """)


def admin(uid):
    return uid == ADMIN_ID


def menu(uid):
    return ADMIN_MENU if admin(uid) else USER_MENU


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user

    with db() as con:
        con.execute("""
            INSERT INTO users(uid, name)
            VALUES (%s, %s)
            ON CONFLICT(uid) DO UPDATE SET name = EXCLUDED.name
        """, (user.id, user.full_name))

    await update.message.reply_text(
        f"سلام {user.first_name} 🌹\nبه سرمایه‌یار خوش آمدید.",
        reply_markup=ReplyKeyboardMarkup(
            menu(user.id), resize_keyboard=True
        )
    )


async def balance(update: Update, context: ContextTypes.DEFAULT_TYPE):
    with db() as con:
        row = con.execute(
            "SELECT balance FROM users WHERE uid=%s",
            (update.effective_user.id,)
        ).fetchone()

    amount = row[0] if row else 0
    await update.message.reply_text(f"💰 موجودی ثبت‌شده: {amount}")


async def history(update: Update, context: ContextTypes.DEFAULT_TYPE):
    with db() as con:
        rows = con.execute("""
            SELECT amount, action, created
            FROM history WHERE uid=%s
            ORDER BY id DESC LIMIT 10
        """, (update.effective_user.id,)).fetchall()

    if not rows:
        await update.message.reply_text("تاریخچه‌ای وجود ندارد.")
        return

    result = "📜 تاریخچه:\n\n"
    for amount, action, created in rows:
        result += f"{action}: {amount}\n{created}\n\n"

    await update.message.reply_text(result)


async def request_menu(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not CARD_NUMBER:
        await update.message.reply_text("شماره کارت تنظیم نشده است.")
        return

    context.user_data["mode"] = "deposit"
    await update.message.reply_text(
        f"💳 اطلاعات واریز\n\nشماره کارت:\n{CARD_NUMBER}\n\n"
        "مبلغ موردنظر را وارد کنید."
    )


async def withdraw_menu(update: Update, context: ContextTypes.DEFAULT_TYPE):
    context.user_data["mode"] = "withdraw"
    await update.message.reply_text("مبلغ درخواست برداشت را وارد کنید.")


async def requests_list(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not admin(update.effective_user.id):
        return

    with db() as con:
        rows = con.execute("""
            SELECT id, uid, amount, action, created
            FROM requests WHERE status='در انتظار'
            ORDER BY id
        """).fetchall()

    if not rows:
        await update.message.reply_text("درخواستی وجود ندارد.")
        return

    result = "📋 درخواست‌های در انتظار:\n\n"
    for rid, uid, amount, action, created in rows:
        result += (
            f"شماره: {rid}\nکاربر: {uid}\n"
            f"نوع: {action}\nمبلغ: {amount}\n"
            f"تاریخ: {created}\n\n"
        )

    result += "/approve شماره\n/reject شماره"
    await update.message.reply_text(result)


async def approve(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not admin(update.effective_user.id):
        return
    if not context.args:
        await update.message.reply_text("مثال: /approve 1")
        return

    with db() as con:
        row = con.execute("""
            UPDATE requests SET status='تأیید شد'
            WHERE id=%s AND status='در انتظار'
            RETURNING id
        """, (int(context.args[0]),)).fetchone()

    await update.message.reply_text(
        "درخواست تأیید شد." if row else "درخواست پیدا نشد."
    )


async def reject(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not admin(update.effective_user.id):
        return
    if not context.args:
        await update.message.reply_text("مثال: /reject 1")
        return

    with db() as con:
        row = con.execute("""
            UPDATE requests SET status='رد شد'
            WHERE id=%s AND status='در انتظار'
            RETURNING id
        """, (int(context.args[0]),)).fetchone()

    await update.message.reply_text(
        "درخواست رد شد." if row else "درخواست پیدا نشد."
    )


async def handle_text(update: Update, context: ContextTypes.DEFAULT_TYPE):
    uid = update.effective_user.id
    msg = update.message.text
    mode = context.user_data.get("mode")

    if msg == "💰 موجودی من":
        await balance(update, context)
        return
    if msg == "📜 تاریخچه":
        await history(update, context)
        return
    if msg == "📥 درخواست واریز":
        await request_menu(update, context)
        return
    if msg == "📤 درخواست برداشت":
        await withdraw_menu(update, context)
        return
    if msg == "📋 درخواست‌ها":
        await requests_list(update, context)
        return
    if msg == "🔙 منوی اصلی":
        context.user_data.clear()
        await update.message.reply_text(
            "منوی اصلی",
            reply_markup=ReplyKeyboardMarkup(menu(uid), resize_keyboard=True)
        )
        return
    if msg == "🆘 پشتیبانی":
        await update.message.reply_text("پیام خود را ارسال کنید.")
        return

    if mode in ("deposit", "withdraw"):
        try:
            amount = float(msg.replace(",", ""))
            if amount <= 0:
                raise ValueError
        except ValueError:
            await update.message.reply_text("مبلغ معتبر وارد کنید.")
            return

        action = "واریز" if mode == "deposit" else "برداشت"
        with db() as con:
            con.execute("""
                INSERT INTO requests(uid, amount, action, created)
                VALUES (%s, %s, %s, %s)
            """, (uid, amount, action, datetime.now().isoformat()))

        context.user_data.clear()
        await update.message.reply_text("درخواست ثبت شد و منتظر بررسی مدیر است.")
        return

    await update.message.reply_text("از منوی ربات استفاده کنید.")


bot.add_handler(CommandHandler("start", start))
bot.add_handler(CommandHandler("approve", approve))
bot.add_handler(CommandHandler("reject", reject))
bot.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, handle_text))


@asynccontextmanager
async def lifespan(app: FastAPI):
    setup_db()
    await bot.initialize()
    await bot.start()
    await bot.bot.set_webhook(
        url=f"{WEBHOOK_URL}/telegram",
        allowed_updates=Update.ALL_TYPES
    )
    yield
    await bot.bot.delete_webhook()
    await bot.stop()
    await bot.shutdown()


app = FastAPI(lifespan=lifespan)


@app.get("/")
async def home():
    return {"status": "SarmayeYar is running"}


@app.post("/telegram")
async def telegram_webhook(request: Request):
    data = await request.json()
    update = Update.de_json(data, bot.bot)
    await bot.process_update(update)
    return {"ok": True}

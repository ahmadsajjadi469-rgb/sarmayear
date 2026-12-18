
import os
import sqlite3
from datetime import datetime
from telegram import Update, ReplyKeyboardMarkup
from telegram.ext import (
    Application, CommandHandler,
    MessageHandler, ContextTypes, filters
)

TOKEN = os.getenv("BOT_TOKEN")
ADMIN_ID = int(os.getenv("ADMIN_ID", "0"))
DB = "sarmayear.db"

USER_MENU = [
    ["💰 موجودی من", "📊 گزارش عملکرد"],
    ["💱 نرخ تبدیل", "📜 تاریخچه"],
    ["➕ درخواست واریز", "➖ درخواست برداشت"],
    ["☎️ پشتیبانی"]
]

ADMIN_MENU = [
    ["👥 کاربران", "💱 تنظیم نرخ"],
    ["📈 ثبت سود", "📉 ثبت زیان"],
    ["📋 درخواست‌های مالی", "📜 گزارش مالی"],
    ["🔙 بازگشت"]
]


def database():
    return sqlite3.connect(DB)


def setup():
    with database() as db:
        db.execute("""
        CREATE TABLE IF NOT EXISTS users(
            uid INTEGER PRIMARY KEY,
            name TEXT,
            toman REAL DEFAULT 0,
            usdt REAL DEFAULT 0
        )""")
        db.execute("""
        CREATE TABLE IF NOT EXISTS history(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            uid INTEGER,
            action TEXT,
            amount REAL,
            unit TEXT,
            date TEXT
        )""")
        db.execute("""
        CREATE TABLE IF NOT EXISTS requests(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            uid INTEGER,
            action TEXT,
            amount REAL,
            unit TEXT,
            status TEXT DEFAULT 'در انتظار بررسی'
        )""")
        db.execute("""
        CREATE TABLE IF NOT EXISTS settings(
            key TEXT PRIMARY KEY,
            value TEXT
        )""")


def menu(uid):
    return ReplyKeyboardMarkup(
        ADMIN_MENU if uid == ADMIN_ID else USER_MENU,
        resize_keyboard=True
    )


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    with database() as db:
        db.execute(
            "INSERT OR IGNORE INTO users(uid,name) VALUES (?,?)",
            (user.id, user.full_name)
        )

    await update.message.reply_text(
        "💎 به سرمایه‌یار خوش آمدید\n"
        "سامانه مدیریت سرمایه و گزارش مالی",
        reply_markup=menu(user.id)
    )


async def balance(update, context):
    uid = update.effective_user.id

    with database() as db:
        row = db.execute(
            "SELECT toman,usdt FROM users WHERE uid=?",
            (uid,)
        ).fetchone()

    if row:
        await update.message.reply_text(
            f"💰 موجودی تومان: {row[0]:,.0f}\n"
            f"💵 موجودی تتر: {row[1]:,.2f} USDT"
        )


async def rate(update, context):
    with database() as db:
        result = db.execute(
            "SELECT value FROM settings WHERE key='rate'"
        ).fetchone()

    value = float(result[0]) if result else 0
    await update.message.reply_text(
        f"💱 هر تتر: {value:,.0f} تومان"
    )


async def set_rate(update, context):
    if update.effective_user.id != ADMIN_ID:
        return

    if len(context.args) != 1:
        await update.message.reply_text("/setrate 100000")
        return

    try:
        value = float(context.args[0])
        if value <= 0:
            raise ValueError
    except ValueError:
        await update.message.reply_text("نرخ معتبر نیست.")
        return

    with database() as db:
        db.execute(
            "INSERT OR REPLACE INTO settings VALUES ('rate',?)",
            (str(value),)
        )

    await update.message.reply_text("✅ نرخ تبدیل ذخیره شد.")


async def add_capital(update, context):
    if update.effective_user.id != ADMIN_ID:
        return

    if len(context.args) != 3:
        await update.message.reply_text(
            "/addcapital USER_ID AMOUNT usdt"
        )
        return

    try:
        uid = int(context.args[0])
        amount = float(context.args[1])
        unit = context.args[2].lower()

        if amount <= 0 or unit not in ("usdt", "toman"):
            raise ValueError
    except ValueError:
        await update.message.reply_text("اطلاعات نامعتبر است.")
        return

    column = "usdt" if unit == "usdt" else "toman"

    with database() as db:
        exists = db.execute(
            "SELECT uid FROM users WHERE uid=?", (uid,)
        ).fetchone()

        if not exists:
            await update.message.reply_text("کاربر پیدا نشد.")
            return

        db.execute(
            f"UPDATE users SET {column}={column}+? WHERE uid=?",
            (amount, uid)
        )
        db.execute("""
        INSERT INTO history(uid,action,amount,unit,date)
        VALUES(?,?,?,?,?)
        """, (uid, "ثبت سرمایه حسابداری", amount,
              unit, datetime.now().isoformat()))

    await update.message.reply_text("✅ ثبت حسابداری انجام شد.")


async def profit(update, context):
    if update.effective_user.id != ADMIN_ID:
        return

    if len(context.args) != 1:
        await update.message.reply_text("/profit 100")
        return

    try:
        amount = float(context.args[0])
        if amount <= 0:
            raise ValueError
    except ValueError:
        await update.message.reply_text("مبلغ معتبر نیست.")
        return

    with database() as db:
        users = db.execute(
            "SELECT uid,usdt FROM users WHERE usdt>0"
        ).fetchall()

        total = sum(item[1] for item in users)
        if total <= 0:
            await update.message.reply_text("سرمایه‌ای ثبت نشده است.")
            return

        manager = amount * 0.02
        investors = amount - manager

        for uid, capital in users:
            share = investors * capital / total
            db.execute(
                "UPDATE users SET usdt=usdt+? WHERE uid=?",
                (share, uid)
            )
            db.execute("""
            INSERT INTO history(uid,action,amount,unit,date)
            VALUES(?,?,?,?,?)
            """, (uid, "سهم سود محاسباتی", share,
                  "usdt", datetime.now().isoformat()))

    await update.message.reply_text(
        f"سود ثبت‌شده: {amount:.2f} USDT\n"
        f"سهم مدیر: {manager:.2f} USDT\n"
        f"سهم سرمایه‌گذاران: {investors:.2f} USDT"
    )


async def financial_request(update, context):
    if len(context.args) != 3:
        await update.message.reply_text(
            "/request deposit 100 usdt\n"
            "/request withdraw 100 toman"
        )
        return

    action, amount_text, unit = context.args

    if action not in ("deposit", "withdraw"):
        await update.message.reply_text("نوع درخواست نامعتبر است.")
        return

    try:
        amount = float(amount_text)
        if amount <= 0 or unit not in ("usdt", "toman"):
            raise ValueError
    except ValueError:
        await update.message.reply_text("مبلغ یا واحد نامعتبر است.")
        return

    with database() as db:
        db.execute("""
        INSERT INTO requests(uid,action,amount,unit)
        VALUES(?,?,?,?)
        """, (update.effective_user.id, action, amount, unit))

    await update.message.reply_text(
        "درخواست ثبت شد و در انتظار بررسی است."
    )


async def history(update, context):
    uid = update.effective_user.id

    with database() as db:
        rows = db.execute("""
        SELECT action,amount,unit FROM history
        WHERE uid=? ORDER BY id DESC LIMIT 10
        """, (uid,)).fetchall()

    if not rows:
        await update.message.reply_text("تاریخچه خالی است.")
        return

    result = "📜 تاریخچه:\n\n"
    for action, amount, unit in rows:
        result += f"{action}: {amount:,.2f} {unit}\n"

    await update.message.reply_text(result)


async def handle(update: Update, context: ContextTypes.DEFAULT_TYPE):
    text = update.message.text
    uid = update.effective_user.id

    if text == "💰 موجودی من":
        await balance(update, context)
    elif text == "💱 نرخ تبدیل":
        await rate(update, context)
    elif text == "📜 تاریخچه":
        await history(update, context)
    elif text == "➕ درخواست واریز":
        await update.message.reply_text(
            "/request deposit 100 usdt"
        )
    elif text == "➖ درخواست برداشت":
        await update.message.reply_text(
            "/request withdraw 100 toman"
        )
    elif text == "👥 کاربران" and uid == ADMIN_ID:
        with database() as db:
            count = db.execute(
                "SELECT COUNT(*) FROM users"
            ).fetchone()[0]
        await update.message.reply_text(f"تعداد کاربران: {count}")
    elif text == "💱 تنظیم نرخ" and uid == ADMIN_ID:
        await update.message.reply_text("/setrate 100000")
    elif text == "📈 ثبت سود" and uid == ADMIN_ID:
        await update.message.reply_text("/profit 100")
    elif text == "➕ ثبت سرمایه کاربر" and uid == ADMIN_ID:
        await update.message.reply_text(
            "/addcapital USER_ID AMOUNT usdt"
        )
    elif text == "📊 گزارش عملکرد":
        await update.message.reply_text(
            "گزارش عملکرد از تاریخچه قابل بررسی است."
        )


def main():
    if not TOKEN or not ADMIN_ID:
        raise RuntimeError("BOT_TOKEN و ADMIN_ID تنظیم نشده‌اند.")

    setup()
    app = Application.builder().token(TOKEN).build()

    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("setrate", set_rate))
    app.add_handler(CommandHandler("addcapital", add_capital))
    app.add_handler(CommandHandler("profit", profit))
    app.add_handler(CommandHandler("request", financial_request))
    app.add_handler(
        MessageHandler(filters.TEXT & ~filters.COMMAND, handle)
    )

    app.run_polling()


if __name__ == "__main__":
    main()

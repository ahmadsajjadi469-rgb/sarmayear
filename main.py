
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
        )
        """)

        db.execute("""
        CREATE TABLE IF NOT EXISTS history(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            uid INTEGER,
            action TEXT,
            amount REAL,
            unit TEXT,
            date TEXT
        )
        """)

        db.execute("""
        CREATE TABLE IF NOT EXISTS requests(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            uid INTEGER,
            action TEXT,
            amount REAL,
            unit TEXT,
            status TEXT DEFAULT 'در انتظار بررسی'
        )
        """)

        db.execute("""
        CREATE TABLE IF NOT EXISTS settings(
            key TEXT PRIMARY KEY,
            value TEXT
        )
        """)


def menu(uid):
    return ReplyKeyboardMarkup(
        ADMIN_MENU if uid == ADMIN_ID else USER_MENU,
        resize_keyboard=True
    )


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user

    with database() as db:
        db.execute("""
        INSERT INTO users(uid,name)
        VALUES(?,?)
        ON CONFLICT(uid) DO UPDATE SET name=excluded.name
        """, (user.id, user.full_name))

    await update.message.reply_text(
        "💎 به سرمایه‌یار خوش آمدید\n\n"
        "سامانه واقعی مدیریت و گزارش حسابداری",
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
            f"💵 موجودی تتر: {row[1]:,.2f} USDT\n\n"
            "این ارقام صرفاً ثبت حسابداری واقعی هستند."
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
        await update.message.reply_text("نرخ نامعتبر است.")
        return

    with database() as db:
        db.execute(
            "INSERT OR REPLACE INTO settings VALUES ('rate',?)",
            (str(value),)
        )

    await update.message.reply_text("✅ نرخ ذخیره شد.")


async def adjust(update, context):
    if update.effective_user.id != ADMIN_ID:
        return

    if len(context.args) < 3:
        await update.message.reply_text(
            "/adjust USER_ID AMOUNT usdt توضیحات"
        )
        return

    try:
        uid = int(context.args[0])
        amount = float(context.args[1])
        unit = context.args[2].lower()

        if amount == 0 or unit not in ("usdt", "toman"):
            raise ValueError
    except ValueError:
        await update.message.reply_text("اطلاعات نامعتبر است.")
        return

    column = "usdt" if unit == "usdt" else "toman"
    note = " ".join(context.args[3:]) or "اصلاح حساب واقعی"

    with database() as db:
        row = db.execute(
            f"SELECT {column} FROM users WHERE uid=?",
            (uid,)
        ).fetchone()

        if not row:
            await update.message.reply_text("کاربر پیدا نشد.")
            return

        if row[0] + amount < 0:
            await update.message.reply_text(
                "موجودی واقعی کافی نیست."
            )
            return

        db.execute(
            f"UPDATE users SET {column}={column}+? WHERE uid=?",
            (amount, uid)
        )

        db.execute("""
        INSERT INTO history(uid,action,amount,unit,date)
        VALUES(?,?,?,?,?)
        """, (
            uid, note, amount, unit,
            datetime.now().isoformat()
        ))

    await update.message.reply_text(
        "✅ تغییر حساب واقعی ثبت شد."
    )


async def financial_request(update, context):
    if len(context.args) != 3:
        await update.message.reply_text(
            "نمونه:\n"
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
        await update.message.reply_text("مبلغ نامعتبر است.")
        return

    with database() as db:
        db.execute("""
        INSERT INTO requests(uid,action,amount,unit)
        VALUES(?,?,?,?)
        """, (
            update.effective_user.id,
            action, amount, unit
        ))

    await update.message.reply_text(
        "✅ درخواست ثبت شد.\n"
        "وضعیت: در انتظار بررسی مدیر\n"
        "ثبت درخواست به معنی پرداخت یا دریافت وجه است."

async def requests_list(update, context):
    if update.effective_user.id != ADMIN_ID:
        return

    with database() as db:
        rows = db.execute("""
        SELECT id,uid,action,amount,unit,status
        FROM requests
        WHERE status='در انتظار بررسی'
        ORDER BY id DESC LIMIT 20
        """).fetchall()

    if not rows:
        await update.message.reply_text("درخواستی وجود ندارد.")
        return

    result = "📋 درخواست‌های در انتظار:\n\n"

    for r in rows:
        result += (
            f"شماره: {r[0]}\n"
            f"کاربر: {r[1]}\n"
            f"نوع: {r[2]}\n"
            f"مبلغ: {r[3]} {r[4]}\n"
            f"وضعیت: {r[5]}\n"
            f"/approve {r[0]} یا /reject {r[0]}\n\n"
        )

    await update.message.reply_text(result)


async def change_request(update, context):
    if update.effective_user.id != ADMIN_ID:
        return

    if len(context.args) != 1:
        await update.message.reply_text(
            "شناسه درخواست را وارد کنید."
        )
        return

    try:
        request_id = int(context.args[0])
    except ValueError:
        await update.message.reply_text("شناسه نامعتبر است.")
        return

    action = update.message.text.split()[0].replace("/", "")

    status = (
        "تأیید حسابداری"
        if action == "approve"
        else "رد شده"
    )

    with database() as db:
        cursor = db.execute("""
        UPDATE requests SET status=?
        WHERE id=? AND status='در انتظار بررسی'
        """, (status, request_id))

        if cursor.rowcount == 0:
            await update.message.reply_text(
                "درخواست پیدا نشد یا قبلاً بررسی شده است."
            )
            return

    await update.message.reply_text(
        f"وضعیت درخواست: {status}\n"
        "این تغییر وضعیت، انتقال وجه انجام نمی‌دهد."
    )


async def history(update, context):
    uid = update.effective_user.id

    with database() as db:
        rows = db.execute("""
        SELECT action,amount,unit,date
        FROM history
        WHERE uid=?
        ORDER BY id DESC LIMIT 15
        """, (uid,)).fetchall()

    if not rows:
        await update.message.reply_text("تاریخچه خالی است.")
        return

    result = "📜 تاریخچه حساب:\n\n"

    for action, amount, unit, date in rows:
        result += (
            f"{action}: {amount:,.2f} {unit}\n"
            f"{date[:16]}\n\n"
        )

    await update.message.reply_text(result)


async def report(update, context):
    uid = update.effective_user.id

    with database() as db:
        rows = db.execute("""
        SELECT action,amount,unit
        FROM history WHERE uid=?
        """, (uid,)).fetchall()

    profit = {}
    loss = {}

    for action, amount, unit in rows:
        if "سود" in action:
            profit[unit] = profit.get(unit, 0) + max(amount, 0)
        elif "زیان" in action:
            loss[unit] = loss.get(unit, 0) + abs(amount)

    await update.message.reply_text(
        "📊 گزارش ثبت‌های حسابداری\n\n"
        f"سود ثبت‌شده آزمایشی USDT: {profit.get('usdt', 0):,.2f}\n"
        f"زیان ثبت‌شده آزمایشی USDT: {loss.get('usdt', 0):,.2f}\n\n"
        "این گزارش به معنی بازده واقعی سرمایه نیست."
    )


async def admin_report(update, context):
    if update.effective_user.id != ADMIN_ID:
        return

    with database() as db:
        users = db.execute(
            "SELECT COUNT(*) FROM users"
        ).fetchone()[0]

        requests = db.execute(
            "SELECT COUNT(*) FROM requests"
        ).fetchone()[0]

        pending = db.execute("""
        SELECT COUNT(*) FROM requests
        WHERE status='در انتظار بررسی'
        """).fetchone()[0]

    await update.message.reply_text(
        f"📊 گزارش مدیر\n\n"
        f"تعداد کاربران: {users}\n"
        f"کل درخواست‌ها: {requests}\n"
        f"در انتظار بررسی: {pending}"
    )


async def handle(update: Update, context):
    text = update.message.text
    uid = update.effective_user.id

    if text == "💰 موجودی من":
        await balance(update, context)

    elif text == "💱 نرخ تبدیل":
        await rate(update, context)

    elif text == "📜 تاریخچه":
        await history(update, context)

    elif text == "📊 گزارش عملکرد":
        await report(update, context)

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

        await update.message.reply_text(
            f"تعداد کاربران: {count}"
        )

    elif text == "💱 تنظیم نرخ" and uid == ADMIN_ID:
        await update.message.reply_text("/setrate 100000")

    elif text == "📋 درخواست‌های مالی" and uid == ADMIN_ID:
        await requests_list(update, context)

    elif text == "📜 گزارش مالی" and uid == ADMIN_ID:
        await admin_report(update, context)

    elif text == "☎️ پشتیبانی":
        await update.message.reply_text(
            "برای پشتیبانی با مدیر سامانه تماس بگیرید."
        )

    elif text == "🔙 بازگشت":
        await update.message.reply_text(
            "منوی اصلی",
            reply_markup=menu(uid)
        )


async def error_handler(update, context):
    print("Bot error:", context.error)


def main():
    if not TOKEN or not ADMIN_ID:
        raise RuntimeError(
            "BOT_TOKEN و ADMIN_ID تنظیم نشده‌اند."
        )

    setup()

    app = Application.builder().token(TOKEN).build()

    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("setrate", set_rate))
    app.add_handler(CommandHandler("adjust", adjust))
    app.add_handler(CommandHandler("request", financial_request))
    app.add_handler(CommandHandler("requests", requests_list))
    app.add_handler(CommandHandler("approve", change_request))
    app.add_handler(CommandHandler("reject", change_request))

    app.add_handler(
        MessageHandler(
            filters.TEXT & ~filters.COMMAND,
            handle
        )
    )

    app.add_error_handler(error_handler)

    app.run_polling()


if __name__ == "__main__":
    main()

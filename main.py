
import os
import sqlite3
from datetime import datetime

from telegram import Update, ReplyKeyboardMarkup
from telegram.ext import (
    Application,
    CommandHandler,
    MessageHandler,
    ContextTypes,
    filters,
)

TOKEN = os.getenv("BOT_TOKEN")
ADMIN_ID = int(os.getenv("ADMIN_ID", "0"))
CARD_NUMBER = os.getenv("CARD_NUMBER", "")
DB = "sarmayear.db"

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


def connect():
    return sqlite3.connect(DB)


def setup():
    with connect() as db:
        db.execute("""
            CREATE TABLE IF NOT EXISTS users (
                uid INTEGER PRIMARY KEY,
                name TEXT,
                balance REAL DEFAULT 0
            )
        """)
        db.execute("""
            CREATE TABLE IF NOT EXISTS history (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                uid INTEGER,
                amount REAL,
                action TEXT,
                note TEXT,
                created TEXT
            )
        """)
        db.execute("""
            CREATE TABLE IF NOT EXISTS requests (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                uid INTEGER,
                amount REAL,
                action TEXT,
                status TEXT DEFAULT 'در انتظار',
                created TEXT
            )
        """)


def is_admin(uid):
    return uid == ADMIN_ID


def keyboard(uid):
    return ADMIN_MENU if is_admin(uid) else USER_MENU


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user

    with connect() as db:
        db.execute(
            "INSERT OR IGNORE INTO users (uid, name) VALUES (?, ?)",
            (user.id, user.full_name)
        )

    await update.message.reply_text(
        f"سلام {user.first_name} 🌹\nبه سرمایه‌یار خوش آمدید.",
        reply_markup=ReplyKeyboardMarkup(
            keyboard(user.id), resize_keyboard=True
        )
    )


async def balance(update: Update, context: ContextTypes.DEFAULT_TYPE):
    uid = update.effective_user.id

    with connect() as db:
        row = db.execute(
            "SELECT balance FROM users WHERE uid = ?", (uid,)
        ).fetchone()

    amount = row[0] if row else 0
    await update.message.reply_text(
        f"💰 موجودی ثبت‌شده: {amount:,.2f}"
    )


async def history(update: Update, context: ContextTypes.DEFAULT_TYPE):
    uid = update.effective_user.id

    with connect() as db:
        rows = db.execute("""
            SELECT amount, action, note, created
            FROM history WHERE uid = ?
            ORDER BY id DESC LIMIT 10
        """, (uid,)).fetchall()

    if not rows:
        await update.message.reply_text("هنوز سابقه‌ای ثبت نشده است.")
        return

    result = "📜 تاریخچه:\n\n"
    for amount, action, note, created in rows:
        result += (
            f"نوع: {action}\n"
            f"مبلغ: {amount:,.2f}\n"
            f"توضیح: {note}\n"
            f"تاریخ: {created}\n\n"
        )

    await update.message.reply_text(result)


async def request_menu(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not CARD_NUMBER:
        await update.message.reply_text(
            "شماره کارت توسط مدیر تنظیم نشده است."
        )
        return

    context.user_data["mode"] = "deposit"

    await update.message.reply_text(
        f"💳 اطلاعات واریز\n\n"
        f"شماره کارت:\n{CARD_NUMBER}\n\n"
        "مبلغ موردنظر را وارد کنید."
    )


async def withdraw_menu(update: Update, context: ContextTypes.DEFAULT_TYPE):
    context.user_data["mode"] = "withdraw"
    await update.message.reply_text("مبلغ درخواست را وارد کنید:")


async def admin_add(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not is_admin(update.effective_user.id):
        return

    context.user_data["mode"] = "add"
    await update.message.reply_text(
        "شناسه کاربر و مبلغ را وارد کن:\n123456789 500"
    )


async def admin_remove(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not is_admin(update.effective_user.id):
        return

    context.user_data["mode"] = "remove"
    await update.message.reply_text(
        "شناسه کاربر و مبلغ را وارد کن:\n123456789 100"
    )


async def requests_list(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not is_admin(update.effective_user.id):
        return

    with connect() as db:
        rows = db.execute("""
            SELECT id, uid, amount, action, created
            FROM requests
            WHERE status = 'در انتظار'
            ORDER BY id
        """).fetchall()

    if not rows:
        await update.message.reply_text("درخواستی وجود ندارد.")
        return

    result = "📋 درخواست‌ها:\n\n"
    for rid, uid, amount, action, created in rows:
        result += (
            f"شماره درخواست: {rid}\n"
            f"کاربر: {uid}\n"
            f"نوع: {action}\n"
            f"مبلغ: {amount:,.2f}\n"
            f"تاریخ: {created}\n\n"
        )

    result += "/approve شماره\n/reject شماره"
    await update.message.reply_text(result)


async def approve(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not is_admin(update.effective_user.id):
        return

    if not context.args:
        await update.message.reply_text("مثال: /approve 1")
        return

    with connect() as db:
        result = db.execute("""
            UPDATE requests SET status = 'تأیید شد'
            WHERE id = ? AND status = 'در انتظار'
        """, (int(context.args[0]),))

    await update.message.reply_text(
        "درخواست تأیید شد." if result.rowcount
        else "درخواست پیدا نشد یا قبلاً بررسی شده است."
    )


async def reject(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not is_admin(update.effective_user.id):
        return

    if not context.args:
        await update.message.reply_text("مثال: /reject 1")
        return

    with connect() as db:
        result = db.execute("""
            UPDATE requests SET status = 'رد شد'
            WHERE id = ? AND status = 'در انتظار'
        """, (int(context.args[0]),))

    await update.message.reply_text(
        "درخواست رد شد." if result.rowcount
        else "درخواست پیدا نشد یا قبلاً بررسی شده است."
    )


async def users_list(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not is_admin(update.effective_user.id):
        return

    with connect() as db:
        rows = db.execute(
            "SELECT uid, name, balance FROM users"
        ).fetchall()

    result = "👥 کاربران:\n\n"
    for uid, name, amount in rows:
        result += f"{name}\nشناسه: {uid}\nموجودی: {amount:,.2f}\n\n"

    await update.message.reply_text(result or "کاربری وجود ندارد.")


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

    if msg == "➕ ثبت افزایش موجودی":
        await admin_add(update, context)
        return

    if msg == "➖ ثبت کاهش موجودی":
        await admin_remove(update, context)
        return

    if msg == "📋 درخواست‌ها":
        await requests_list(update, context)
        return

    if msg == "👥 کاربران":
        await users_list(update, context)
        return

    if msg == "🔙 منوی اصلی":
        context.user_data.clear()
        await update.message.reply_text(
            "منوی اصلی",
            reply_markup=ReplyKeyboardMarkup(
                keyboard(uid), resize_keyboard=True
            )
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

        with connect() as db:
            db.execute("""
                INSERT INTO requests (uid, amount, action, created)
                VALUES (?, ?, ?, ?)
            """, (
                uid, amount, action,
                datetime.now().strftime("%Y-%m-%d %H:%M")
            ))

        context.user_data.clear()
        await update.message.reply_text(
            "درخواست ثبت شد و منتظر بررسی مدیر است."
        )
        return

    if mode in ("add", "remove") and is_admin(uid):
        try:
            target, amount = msg.split()
            target = int(target)
            amount = float(amount.replace(",", ""))
            if amount <= 0:
                raise ValueError
        except ValueError:
            await update.message.reply_text(
                "فرمت اشتباه است. مثال: 123456789 500"
            )
            return

        with connect() as db:
            user = db.execute(
                "SELECT balance FROM users WHERE uid = ?", (target,)
            ).fetchone()

            if not user:
                await update.message.reply_text("کاربر پیدا نشد.")
                return

            new_balance = (
                user[0] + amount if mode == "add"
                else user[0] - amount
            )

            if new_balance < 0:
                await update.message.reply_text("موجودی کافی نیست.")
                return

            db.execute(
                "UPDATE users SET balance = ? WHERE uid = ?",
                (new_balance, target)
            )

            db.execute("""
                INSERT INTO history
                (uid, amount, action, note, created)
                VALUES (?, ?, ?, ?, ?)
            """, (
                target, amount,
                "افزایش موجودی" if mode == "add" else "کاهش موجودی",
                "ثبت توسط مدیر",
                datetime.now().strftime("%Y-%m-%d %H:%M")
            ))

        context.user_data.clear()
        await update.message.reply_text("ثبت حسابداری انجام شد.")
        return

    await update.message.reply_text("از منوی ربات استفاده کنید.")


def main():
    if not TOKEN or not ADMIN_ID:
        raise RuntimeError("تنظیمات BOT_TOKEN و ADMIN_ID ناقص است.")

    setup()

    app = Application.builder().token(TOKEN).build()

    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("approve", approve))
    app.add_handler(CommandHandler("reject", reject))
    app.add_handler(
        MessageHandler(filters.TEXT & ~filters.COMMAND, handle_text)
    )

    print("SarmayeYar is running...")
    app.run_polling()


if __name__ == "__main__":
    main()

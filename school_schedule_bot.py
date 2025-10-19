# file: school_schedule_bot.py
import logging
import re
import sqlite3
from datetime import datetime
import os
from typing import Optional

from telegram import Update
from telegram.ext import ApplicationBuilder, CommandHandler, ContextTypes

# ---------- CONFIG ----------
TELEGRAM_BOT_TOKEN = "8360708500:AAEjANRXR7pWgHNb6ecviO3h65KAyaPoZ5c"
# Укажи свой Telegram numeric user id как ADMIN (например 123456789)
ADMIN_TELEGRAM_ID = 1867886516
DB_PATH = "schedule.db"
# ----------------------------

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

DATE_RE = re.compile(r"^(\d{1,2})\.(\d{1,2})$")  # dd.mm

# ---------- DB ----------
def init_db():
    conn = sqlite3.connect(DB_PATH)
    cur = conn.cursor()
    cur.execute(
        """
    CREATE TABLE IF NOT EXISTS schedules (
        date TEXT,     -- ISO YYYY-MM-DD
        class TEXT,
        text TEXT,
        updated TIMESTAMP,
        PRIMARY KEY (date, class)
    )
    """
    )
    conn.commit()
    conn.close()


def set_schedule_db(date_iso: str, class_name: str, text: str):
    conn = sqlite3.connect(DB_PATH)
    cur = conn.cursor()
    cur.execute(
        """
      INSERT INTO schedules(date, class, text, updated)
      VALUES (?, ?, ?, ?)
      ON CONFLICT(date, class) DO UPDATE SET text=excluded.text, updated=excluded.updated
    """,
        (date_iso, class_name, text, datetime.utcnow().isoformat()),
    )
    conn.commit()
    conn.close()


def get_schedule_db(date_iso: str, class_name: str) -> Optional[str]:
    conn = sqlite3.connect(DB_PATH)
    cur = conn.cursor()
    cur.execute("SELECT text FROM schedules WHERE date=? AND class=?", (date_iso, class_name))
    row = cur.fetchone()
    conn.close()
    return row[0] if row else None


# ---------- Helpers ----------
def parse_date_dd_mm(s: str) -> Optional[str]:
    """Парсит '20.10' -> '2025-10-20' (текущий год). Возвращает ISO строку или None."""
    m = DATE_RE.match(s)
    if not m:
        return None
    day = int(m.group(1))
    month = int(m.group(2))
    year = datetime.now().year
    try:
        d = datetime(year=year, month=month, day=day)
        return d.date().isoformat()
    except ValueError:
        return None


ERROR_MSG = (
    "допущена ошибка в написании, пример правильного написания /view 20.10 10А "
    "(20-день, 10-месяц, 10А-класс, буква заглавная русская)"
)


# ---------- Handlers ----------
async def start_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text("Привет! Я бот-расписание школьный. Используй /view и /help.")


async def help_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        "Примеры:\n"
        "/view 20.10 10А  — посмотреть расписание\n"
        "/set 20.10 10А Пн: Математика, Физика; Вт: ...  — (только админ) установить/изменить\n"
        "Формат даты: дд.мм (например 5.2 или 05.02)"
    )


async def view_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    args = context.args  # список аргументов
    if len(args) < 2:
        await update.message.reply_text(ERROR_MSG)
        return

    date_str = args[0]
    class_name = args[1]

    date_iso = parse_date_dd_mm(date_str)
    if date_iso is None:
        await update.message.reply_text(ERROR_MSG)
        return

    result = get_schedule_db(date_iso, class_name)
    if result:
        await update.message.reply_text(f"Расписание на {date_str} для {class_name}:\n\n{result}")
    else:
        await update.message.reply_text(f"На дату {date_str} расписания нет.")


SET_RE = re.compile(r'^/set\s+(\S+)\s+(\S+)\s*(.*)$', re.DOTALL)

async def set_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Команда /set <дд.мм> <Класс> <Текст...>
    Поддерживает многострочный текст после класса.
    Только для ADMIN_TELEGRAM_ID.
    """
    # Проверим, кто отправил
    user = update.effective_user
    if not user:
        await update.message.reply_text("Не удалось определить пользователя.")
        return

    if user.id != ADMIN_TELEGRAM_ID:
        await update.message.reply_text("У вас нет прав для этой команды.")
        return

    # Проверим, есть ли текст сообщения
    msg = update.message
    if not msg or not msg.text:
        await update.message.reply_text(
            "Неправильный формат. Пример: /set 20.10 10А Пн: Математика, Физика"
        )
        return

    text_full = msg.text.strip()

    # Парсим команду: дата, класс, остальной текст (сохраняет переводы строки)
    m = SET_RE.match(text_full)
    if not m:
        await update.message.reply_text(
            "Неправильный формат. Пример: /set 20.10 10А Пн: Математика, Физика\n"
            "Если расписание многострочное — ставьте перевод строки после класса."
        )
        return

    date_str = m.group(1)
    class_name = m.group(2)
    schedule_text = m.group(3).strip()

    if not schedule_text:
        await update.message.reply_text(
            "Пустое расписание. Пример: /set 20.10 10А Пн: Математика, Физика"
        )
        return

    # Проверим дату
    date_iso = parse_date_dd_mm(date_str)
    if date_iso is None:
        await update.message.reply_text(
            "Неправильная дата. Пример правильного написания: /set 20.10 10А ..."
        )
        return

    # Сохраняем в БД
    try:
        set_schedule_db(date_iso, class_name, schedule_text)
    except Exception as e:
        await update.message.reply_text(f"Ошибка при сохранении: {e}")
        return

    await update.message.reply_text(f"Готово: расписание для {class_name} на {date_str} сохранено.")

# ---------- Main ----------
def main():
    init_db()
    app = ApplicationBuilder().token(TELEGRAM_BOT_TOKEN).build()

    app.add_handler(CommandHandler("start", start_cmd))
    app.add_handler(CommandHandler("help", help_cmd))
    app.add_handler(CommandHandler("view", view_cmd))
    app.add_handler(CommandHandler("set", set_cmd))

    # Запуск в polling режиме (удобно для разработки / прототипа)
    app.run_polling()


if __name__ == "__main__":
    main()
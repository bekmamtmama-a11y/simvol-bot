import subprocess
import sys
import os
import io
import html
import re
from pathlib import Path


def ensure_pkg(import_name, pip_name=None):
    try:
        __import__(import_name)
    except ImportError:
        pip_name = pip_name or import_name
        print(f"Устанавливаю {pip_name}...")
        subprocess.check_call([sys.executable, "-m", "pip", "install", pip_name])


ensure_pkg("telebot", "pyTelegramBotAPI")
ensure_pkg("pyfiglet", "pyfiglet")
ensure_pkg("PIL", "Pillow")
ensure_pkg("flask", "Flask")

import pyfiglet
from PIL import Image, ImageOps, ImageEnhance, ImageDraw, ImageFont
from telebot import TeleBot, types
from flask import Flask, request

# ================= НАСТРОЙКИ =================
BOT_TOKEN = os.getenv("BOT_TOKEN", "")
AUTHOR = os.getenv("AUTHOR", "@prosto_loki")

DEFAULT_FONT = "cricket"
DEFAULT_WIDTH = 80
MIN_WIDTH = 20
MAX_WIDTH = 160

POPULAR_FONTS = [
    "cricket", "slant", "standard", "big", "digital",
    "block", "bubble", "doom", "starwars", "shadow"
]

RAMPS = {
    "classic": "@%#*+=-:. ",
    "blocks":  "█▓▒░ ",
    "dots":    "@#S%?*+;:,. ",
    "mini":    "#. ",
}
DEFAULT_RAMP = "classic"
# ============================================

app = Flask(__name__)
bot = TeleBot(BOT_TOKEN, threaded=False)
ALL_FONTS = sorted(pyfiglet.FigletFont.getFonts())

user_font = {}
user_width = {}
user_invert = {}
user_ramp = {}

# Шрифты для рендера кириллицы/эмодзи через Pillow
FONT_PATHS = [
    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
    "/usr/share/fonts/truetype/noto/NotoSans-Bold.ttf",
]


def find_ttf():
    for p in FONT_PATHS:
        if Path(p).exists():
            return p
    return None


def get_width(uid):
    return user_width.get(uid, DEFAULT_WIDTH)


def get_invert(uid):
    return user_invert.get(uid, False)


def get_ramp(uid):
    return user_ramp.get(uid, DEFAULT_RAMP)


def send_pre(chat_id, art):
    if len(art) > 3900:
        art = art[:3900] + "\n...обрезано"
    bot.send_message(chat_id, f"<pre>{html.escape(art)}</pre>", parse_mode="HTML")


def has_non_ascii(text):
    return any(ord(ch) > 127 for ch in text)


# ---------------- ТЕКСТ -> ASCII ----------------
def render_text_art(chat_id, text, uid):
    # Если только ASCII — pyfiglet
    if not has_non_ascii(text):
        font = user_font.get(uid, DEFAULT_FONT)
        try:
            art = pyfiglet.Figlet(font=font, width=110).renderText(text).rstrip()
        except Exception as e:
            bot.send_message(chat_id, f"Ошибка шрифта: {e}")
            return
        if art.strip():
            send_pre(chat_id, art)
            return

    # Кириллица, эмодзи и т.д. — рисуем картинку и переводим в ASCII
    ttf = find_ttf()
    if not ttf:
        bot.send_message(
            chat_id,
            "Не могу отрисовать русский текст/эмодзи: нет подходящего шрифта на сервере."
        )
        return

    try:
        font_size = 72
        font = ImageFont.truetype(ttf, font_size)
        # считаем размер текста
        dummy = Image.new("L", (10, 10))
        d = ImageDraw.Draw(dummy)
        bbox = d.textbbox((0, 0), text, font=font)
        tw = max(1, bbox[2] - bbox[0])
        th = max(1, bbox[3] - bbox[1])
        pad = 20
        img = Image.new("L", (tw + pad * 2, th + pad * 2), 255)
        d = ImageDraw.Draw(img)
        d.text((pad, pad), text, font=font, fill=0)

        art = image_to_ascii(img, get_width(uid), get_invert(uid), get_ramp(uid))
        send_pre(chat_id, art)
    except Exception as e:
        bot.send_message(chat_id, f"Не смог отрисовать текст: {e}")


# ---------------- ФОТО -> ASCII ----------------
def image_to_ascii(img, width, invert, ramp_key):
    ramp = RAMPS.get(ramp_key, RAMPS[DEFAULT_RAMP])

    img = ImageOps.exif_transpose(img).convert("L")
    img = ImageOps.autocontrast(img)

    w = max(MIN_WIDTH, min(width, MAX_WIDTH))
    ow, oh = img.size
    h = max(5, int(w * oh / ow * 0.5))

    img = img.resize((w, h), Image.LANCZOS)
    img = ImageEnhance.Contrast(img).enhance(1.6)

    if invert:
        ramp = ramp[::-1]

    n = len(ramp) - 1
    data = img.tobytes()

    lines = []
    for y in range(h):
        row = data[y * w:(y + 1) * w]
        lines.append("".join(ramp[p * n // 255] for p in row))
    return "\n".join(lines)


# ---------- /start ----------
@bot.message_handler(commands=["start", "help"])
def cmd_start(m):
    markup = types.InlineKeyboardMarkup(row_width=2)
    markup.add(
        types.InlineKeyboardButton("🎨 Шрифты", callback_data="menu:fonts"),
        types.InlineKeyboardButton("📐 Ширина", callback_data="menu:width"),
        types.InlineKeyboardButton("🔁 Инверсия", callback_data="menu:invert"),
        types.InlineKeyboardButton("✳️ Символы", callback_data="menu:ramp"),
    )

    bot.send_message(
        m.chat.id,
        "<b>ASCII Art Bot</b>\n\n"
        "• Текст (латиница, кириллица, смайлы) → ASCII-арт\n"
        "• Фото → ASCII-рисунок\n\n"
        "<b>Команды:</b>\n"
        "/art &lt;текст&gt; — сделать арт из текста\n"
        "/font — выбрать шрифт для латиницы\n"
        "/preview &lt;шрифт&gt; — пример шрифта\n"
        "/width &lt;число&gt; — ширина рисунка\n"
        "/invert — перевернуть яркость для фото\n"
        "/ramp — набор символов для фото\n\n"
        f"Бот создан {AUTHOR}",
        parse_mode="HTML",
        disable_web_page_preview=True,
        reply_markup=markup
    )


# ---------- меню ----------
@bot.callback_query_handler(func=lambda c: c.data.startswith("menu:"))
def cb_menu(call):
    what = call.data.split(":", 1)[1]
    if what == "fonts":
        show_fonts(call.message.chat.id, call.from_user.id)
    elif what == "width":
        show_width_info(call.message.chat.id, call.from_user.id)
    elif what == "invert":
        toggle_invert(call.message.chat.id, call.from_user.id)
    elif what == "ramp":
        show_ramps(call.message.chat.id, call.from_user.id)
    elif what == "main":
        cmd_start(call.message)
    bot.answer_callback_query(call.id)


# ---------- шрифты ----------
def show_fonts(chat_id, uid):
    markup = types.InlineKeyboardMarkup(row_width=2)
    current = user_font.get(uid)
    buttons = []
    for f in POPULAR_FONTS:
        label = f"✅ {f}" if current == f else f
        buttons.append(types.InlineKeyboardButton(label, callback_data=f"font:{f}"))
    buttons.append(types.InlineKeyboardButton("⬅️ Назад", callback_data="menu:main"))
    markup.add(*buttons)
    bot.send_message(
        chat_id,
        "Выбери шрифт для латиницы.\n"
        "Пример шрифта: /preview slant",
        reply_markup=markup
    )


@bot.message_handler(commands=["font"])
def cmd_font(m):
    args = m.text.split(maxsplit=1)
    if len(args) == 1:
        show_fonts(m.chat.id, m.from_user.id)
        return

    f = args[1].strip().lower()
    if f not in ALL_FONTS:
        bot.send_message(m.chat.id, "Такого шрифта нет. Выбери из /font.")
        return

    user_font[m.from_user.id] = f
    bot.send_message(m.chat.id, f"Шрифт установлен: <code>{f}</code>", parse_mode="HTML")


@bot.message_handler(commands=["preview"])
def cmd_preview(m):
    args = m.text.split(maxsplit=1)
    if len(args) < 2:
        bot.send_message(m.chat.id, "Пример: /preview slant")
        return
    f = args[1].strip().lower()
    if f not in ALL_FONTS:
        bot.send_message(m.chat.id, "Такого шрифта нет.")
        return
    art = pyfiglet.Figlet(font=f, width=110).renderText("Hello 123").rstrip()
    send_pre(m.chat.id, art)


@bot.callback_query_handler(func=lambda c: c.data.startswith("font:"))
def cb_font(call):
    f = call.data.split(":", 1)[1]
    if f not in ALL_FONTS:
        bot.answer_callback_query(call.id, "Ошибка")
        return
    user_font[call.from_user.id] = f
    bot.answer_callback_query(call.id, f"Шрифт: {f}")
    try:
        bot.edit_message_text(
            f"Шрифт выбран: <code>{f}</code>",
            call.message.chat.id,
            call.message.message_id,
            parse_mode="HTML"
        )
    except Exception:
        pass


# ---------- ширина ----------
def show_width_info(chat_id, uid):
    w = get_width(uid)
    bot.send_message(
        chat_id,
        f"Ширина рисунка: <b>{w}</b>\n"
        f"Минимум: {MIN_WIDTH}, максимум: {MAX_WIDTH}\n"
        f"Чтобы изменить: /width <число>\n"
        f"Пример: /width 90",
        parse_mode="HTML"
    )


@bot.message_handler(commands=["width"])
def cmd_width(m):
    uid = m.from_user.id
    args = m.text.split(maxsplit=1)
    if len(args) < 2:
        show_width_info(m.chat.id, uid)
        return

    arg = args[1].strip()
    if not arg.isdigit():
        bot.send_message(m.chat.id, "Нужно число. Пример: /width 90")
        return

    w = int(arg)
    if w < MIN_WIDTH:
        bot.send_message(m.chat.id, f"Минимальная ширина: {MIN_WIDTH}")
        return
    if w > MAX_WIDTH:
        bot.send_message(m.chat.id, f"Максимальная ширина: {MAX_WIDTH}")
        return

    user_width[uid] = w
    bot.send_message(m.chat.id, f"Ширина установлена: <b>{w}</b>", parse_mode="HTML")


# ---------- инверсия ----------
def toggle_invert(chat_id, uid):
    was = get_invert(uid)
    new_val = not was
    user_invert[uid] = new_val
    bot.send_message(
        chat_id,
        f"Инверсия: <b>{'ВКЛ' if new_val else 'ВЫКЛ'}</b>\n"
        f"Было: {'ВКЛ' if was else 'ВЫКЛ'} → стало: {'ВКЛ' if new_val else 'ВЫКЛ'}\n\n"
        "Что это: для фото тёмные участки становятся светлыми, а светлые — тёмными.\n"
        "Полезно, если рисунок «вывернут» или фон мешает.",
        parse_mode="HTML"
    )


@bot.message_handler(commands=["invert"])
def cmd_invert(m):
    toggle_invert(m.chat.id, m.from_user.id)


# ---------- набор символов ----------
def show_ramps(chat_id, uid):
    markup = types.InlineKeyboardMarkup(row_width=2)
    current = get_ramp(uid)
    buttons = []
    for k in RAMPS:
        label = f"✅ {k}" if current == k else k
        buttons.append(types.InlineKeyboardButton(label, callback_data=f"ramp:{k}"))
    buttons.append(types.InlineKeyboardButton("⬅️ Назад", callback_data="menu:main"))
    markup.add(*buttons)
    bot.send_message(chat_id, "Набор символов для картинок:", reply_markup=markup)


@bot.message_handler(commands=["ramp"])
def cmd_ramp(m):
    show_ramps(m.chat.id, m.from_user.id)


@bot.callback_query_handler(func=lambda c: c.data.startswith("ramp:"))
def cb_ramp(call):
    k = call.data.split(":", 1)[1]
    if k not in RAMPS:
        bot.answer_callback_query(call.id, "Ошибка")
        return
    user_ramp[call.from_user.id] = k
    bot.answer_callback_query(call.id, f"Набор: {k}")


# ---------- /art ----------
@bot.message_handler(commands=["art"])
def cmd_art(m):
    args = m.text.split(maxsplit=1)
    if len(args) < 2:
        bot.send_message(m.chat.id, 'Введите /art "текст"\nНапример: /art привет')
        return
    render_text_art(m.chat.id, args[1], m.from_user.id)


# ---------- фото ----------
def handle_image_bytes(chat_id, uid, raw):
    try:
        img = Image.open(io.BytesIO(raw))
    except Exception as e:
        bot.send_message(chat_id, f"Не смог открыть картинку: {e}")
        return
    art = image_to_ascii(img, get_width(uid), get_invert(uid), get_ramp(uid))
    send_pre(chat_id, art)


@bot.message_handler(content_types=["photo"])
def photo_handler(m):
    fi = bot.get_file(m.photo[-1].file_id)
    handle_image_bytes(m.chat.id, m.from_user.id, bot.download_file(fi.file_path))


@bot.message_handler(content_types=["document"])
def doc_handler(m):
    if m.document and (m.document.mime_type or "").startswith("image/"):
        fi = bot.get_file(m.document.file_id)
        handle_image_bytes(m.chat.id, m.from_user.id, bot.download_file(fi.file_path))
    else:
        bot.send_message(m.chat.id, "Кинь картинку как фото или файлом-изображением.")


# ---------- любой текст ----------
@bot.message_handler(func=lambda m: bool(m.text))
def on_text(m):
    render_text_art(m.chat.id, m.text, m.from_user.id)


# ---------- Flask / Webhook ----------
@app.route("/", methods=["GET"])
def home():
    return "ASCII bot is alive"


@app.route("/webhook", methods=["POST"])
def webhook():
    try:
        update = types.Update.de_json(request.get_data().decode("utf-8"))
        bot.process_new_updates([update])
    except Exception as e:
        print("webhook error:", e)
    return "ok", 200


def set_webhook():
    url = os.getenv("RENDER_EXTERNAL_URL")
    if url and BOT_TOKEN:
        try:
            bot.remove_webhook()
            bot.set_webhook(f"{url}/webhook")
            print("Webhook set:", url)
        except Exception as e:
            print("set_webhook error:", e)


if __name__ == "__main__":
    set_webhook()
    port = int(os.getenv("PORT", 10000))
    app.run(host="0.0.0.0", port=port)

import subprocess
import sys
import os
import io
import html
import json


# --- Автоустановка библиотек при первом запуске ---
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

import pyfiglet
from PIL import Image, ImageOps, ImageEnhance
from telebot import TeleBot, types

# ================= НАСТРОЙКИ =================
BOT_TOKEN = os.getenv("BOT_TOKEN", "9199516901:AAFUHSSYNtG86tE_ltMgQPkcF-Ux2oWSCc8")
AUTHOR = os.getenv("AUTHOR", "@prosto_loki")

STATE_FILE = "state.json"
DEFAULT_FONT = "cricket"
DEFAULT_WIDTH = 65
DEFAULT_RAMP = "classic"

RAMPS = {
    "classic": "@%#*+=-:. ",
    "blocks":  "█▓▒░ ",
    "dots":    "@#S%?*+;:,. ",
    "binary":  "10 ",
    "mini":    "#. ",
}

POPULAR_FONTS = [
    "cricket", "slant", "standard", "big", "digital",
    "block", "bubble", "doom", "starwars", "shadow"
]
# ============================================

bot = TeleBot(BOT_TOKEN)
ALL_FONTS = sorted(pyfiglet.FigletFont.getFonts())

state = {"users": {}}
if os.path.exists(STATE_FILE):
    try:
        state = json.load(open(STATE_FILE, encoding="utf-8"))
        state.setdefault("users", {})
    except Exception:
        state = {"users": {}}


def save_state():
    try:
        json.dump(state, open(STATE_FILE, "w", encoding="utf-8"), ensure_ascii=False)
    except Exception:
        pass


def ucfg(uid):
    u = state["users"].setdefault(str(uid), {})
    u.setdefault("font", DEFAULT_FONT)
    u.setdefault("width", DEFAULT_WIDTH)
    u.setdefault("invert", False)
    u.setdefault("ramp", DEFAULT_RAMP)
    return u


def send_pre(chat_id, art):
    if len(art) > 3900:
        art = art[:3900] + "\n...обрезано (уменьши /width)"
    bot.send_message(chat_id, f"<pre>{html.escape(art)}</pre>", parse_mode="HTML")


def render_text_art(chat_id, text, uid):
    cfg = ucfg(uid)
    try:
        art = pyfiglet.Figlet(font=cfg["font"], width=110).renderText(text).rstrip()
    except Exception as e:
        bot.send_message(chat_id, f"Ошибка шрифта: {e}")
        return
    send_pre(chat_id, art)


def image_to_ascii(img, width, invert, ramp_key):
    ramp = RAMPS.get(ramp_key, RAMPS[DEFAULT_RAMP])
    img = ImageOps.exif_transpose(img).convert("L")
    w = max(10, min(width, 120))
    ow, oh = img.size
    h = max(5, int(w * oh / ow * 0.5))
    img = img.resize((w, h))
    img = ImageEnhance.Contrast(img).enhance(1.4)
    if invert:
        ramp = ramp[::-1]
    n = len(ramp) - 1
    data = img.tobytes()
    return "\n".join(
        "".join(ramp[p * n // 255] for p in data[y * w:(y + 1) * w])
        for y in range(h)
    )


# ---------- /start ----------
@bot.message_handler(commands=["start", "help"])
def cmd_start(m):
    bot.send_message(m.chat.id, (
        "<b>ASCII Art Bot</b>\n\n"
        "Текст → ASCII-буквы (pyfiglet)\n"
        "Фото/картинка → ASCII-рисунок\n\n"
        "<b>Команды:</b>\n"
        "/font — выбрать шрифт кнопками\n"
        "/fonts — все шрифты\n"
        "/art &lt;текст&gt; — сделать арт явно\n"
        "/width &lt;10–120&gt; — ширина рисунка из фото\n"
        "/ramp — набор символов для картинок\n"
        "/invert — перевернуть яркость\n"
        "/settings — текущие настройки\n\n"
        f"Бот создан {AUTHOR}"
    ), parse_mode="HTML", disable_web_page_preview=True)


# ---------- шрифты ----------
@bot.message_handler(commands=["font"])
def cmd_font(m):
    args = m.text.split(maxsplit=1)
    if len(args) == 1:
        cfg = ucfg(m.from_user.id)
        markup = types.InlineKeyboardMarkup(row_width=2)
        markup.add(*[
            types.InlineKeyboardButton(
                f"✅ {f}" if cfg["font"] == f else f,
                callback_data=f"font:{f}"
            ) for f in POPULAR_FONTS
        ])
        bot.send_message(m.chat.id, "Выбери шрифт:", reply_markup=markup)
        return
    f = args[1].strip()
    if f not in ALL_FONTS:
        bot.send_message(m.chat.id, "Нет такого. Глянь /fonts")
        return
    ucfg(m.from_user.id)["font"] = f
    save_state()
    bot.send_message(m.chat.id, f"Шрифт: <code>{f}</code>", parse_mode="HTML")


@bot.callback_query_handler(func=lambda c: c.data.startswith("font:"))
def cb_font(call):
    f = call.data.split(":", 1)[1]
    if f not in ALL_FONTS:
        bot.answer_callback_query(call.id, "Ошибка")
        return
    ucfg(call.from_user.id)["font"] = f
    save_state()
    bot.answer_callback_query(call.id, f"Шрифт: {f}")


@bot.message_handler(commands=["fonts"])
def cmd_fonts(m):
    bot.send_message(m.chat.id, ", ".join(ALL_FONTS)[:4000])


# ---------- режимы картинки ----------
@bot.message_handler(commands=["ramp"])
def cmd_ramp(m):
    args = m.text.split(maxsplit=1)
    if len(args) == 1:
        cfg = ucfg(m.from_user.id)
        markup = types.InlineKeyboardMarkup(row_width=2)
        markup.add(*[
            types.InlineKeyboardButton(
                f"✅ {k}" if cfg["ramp"] == k else k,
                callback_data=f"ramp:{k}"
            ) for k in RAMPS
        ])
        bot.send_message(m.chat.id, "Набор символов для картинок:", reply_markup=markup)
        return
    k = args[1].strip()
    if k not in RAMPS:
        bot.send_message(m.chat.id, "Нет такого. Доступно: " + ", ".join(RAMPS))
        return
    ucfg(m.from_user.id)["ramp"] = k
    save_state()
    bot.send_message(m.chat.id, f"Набор символов: <code>{k}</code>", parse_mode="HTML")


@bot.callback_query_handler(func=lambda c: c.data.startswith("ramp:"))
def cb_ramp(call):
    k = call.data.split(":", 1)[1]
    if k not in RAMPS:
        bot.answer_callback_query(call.id, "Ошибка")
        return
    ucfg(call.from_user.id)["ramp"] = k
    save_state()
    bot.answer_callback_query(call.id, f"Набор: {k}")


# ---------- ширина / инверсия / арт ----------
@bot.message_handler(commands=["width"])
def cmd_width(m):
    args = m.text.split(maxsplit=1)
    cfg = ucfg(m.from_user.id)
    if len(args) < 2 or not args[1].strip().isdigit():
        bot.send_message(m.chat.id, f"Ширина: {cfg['width']}")
        return
    cfg["width"] = max(10, min(int(args[1]), 120))
    save_state()
    bot.send_message(m.chat.id, f"Ширина: {cfg['width']}")


@bot.message_handler(commands=["invert"])
def cmd_invert(m):
    cfg = ucfg(m.from_user.id)
    cfg["invert"] = not cfg["invert"]
    save_state()
    bot.send_message(m.chat.id, f"Инверсия: {'ВКЛ' if cfg['invert'] else 'ВЫКЛ'}")


@bot.message_handler(commands=["settings"])
def cmd_settings(m):
    c = ucfg(m.from_user.id)
    bot.send_message(m.chat.id, (
        f"Шрифт: <code>{c['font']}</code>\n"
        f"Ширина: <code>{c['width']}</code>\n"
        f"Набор символов: <code>{c['ramp']}</code>\n"
        f"Инверсия: <code>{'ВКЛ' if c['invert'] else 'ВЫКЛ'}</code>"
    ), parse_mode="HTML")


@bot.message_handler(commands=["art"])
def cmd_art(m):
    args = m.text.split(maxsplit=1)
    if len(args) < 2:
        bot.send_message(m.chat.id, "Пример: /art dj")
        return
    render_text_art(m.chat.id, args[1], m.from_user.id)


# ---------- фото ----------
def handle_image_bytes(chat_id, uid, raw):
    try:
        img = Image.open(io.BytesIO(raw))
    except Exception as e:
        bot.send_message(chat_id, f"Не смог открыть: {e}")
        return
    cfg = ucfg(uid)
    art = image_to_ascii(img, cfg["width"], cfg["invert"], cfg["ramp"])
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
        bot.send_message(m.chat.id, "Кинь картинку фото или файлом-изображением.")


# ---------- текст ----------
@bot.message_handler(func=lambda m: bool(m.text))
def on_text(m):
    render_text_art(m.chat.id, m.text, m.from_user.id)


if __name__ == "__main__":
    print("Бот запущен...")
    bot.infinity_polling(timeout=30, long_polling_timeout=25)
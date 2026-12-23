import subprocess
import sys
import os
import io
import html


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
from PIL import Image, ImageOps, ImageEnhance
from telebot import TeleBot, types
from flask import Flask, request

# ================= НАСТРОЙКИ =================
BOT_TOKEN = os.getenv("BOT_TOKEN", "9199516901:AAFUHSSYNtG86tE_ltMgQPkcF-Ux2oWSCc8")
AUTHOR = os.getenv("AUTHOR", "@prosto_loki")

DEFAULT_FONT = "cricket"
DEFAULT_WIDTH = 65
RAMP = "@%#*+=-:. "
POPULAR_FONTS = [
    "cricket", "slant", "standard", "big", "digital",
    "block", "bubble", "doom", "starwars", "shadow"
]
# ============================================

app = Flask(__name__)
bot = TeleBot(BOT_TOKEN, threaded=False)
ALL_FONTS = sorted(pyfiglet.FigletFont.getFonts())

user_font = {}
user_width = {}
user_invert = {}


def get_width(uid):
    return user_width.get(uid, DEFAULT_WIDTH)


def get_invert(uid):
    return user_invert.get(uid, False)


def send_pre(chat_id, art):
    if len(art) > 3900:
        art = art[:3900] + "\n...обрезано (уменьши /width)"
    bot.send_message(chat_id, f"<pre>{html.escape(art)}</pre>", parse_mode="HTML")


def render_text_art(chat_id, text, uid):
    font = user_font.get(uid, DEFAULT_FONT)
    try:
        art = pyfiglet.Figlet(font=font, width=110).renderText(text).rstrip()
    except Exception as e:
        bot.send_message(chat_id, f"Ошибка шрифта: {e}")
        return
    send_pre(chat_id, art)


def image_to_ascii(img, width, invert):
    img = ImageOps.exif_transpose(img).convert("L")
    w = max(10, min(width, 120))
    ow, oh = img.size
    h = max(5, int(w * oh / ow * 0.5))
    img = img.resize((w, h))
    img = ImageEnhance.Contrast(img).enhance(1.4)
    ramp = RAMP[::-1] if invert else RAMP
    n = len(ramp) - 1
    data = img.tobytes()
    return "\n".join(
        "".join(ramp[p * n // 255] for p in data[y * w:(y + 1) * w])
        for y in range(h)
    )


# ---------- /start ----------
@bot.message_handler(commands=["start", "help"])
def cmd_start(m):
    bot.send_message(
        m.chat.id,
        "<b>ASCII Art Bot</b>\n\n"
        "• Текст → ASCII-буквы\n"
        "• Фото → ASCII-рисунок\n\n"
        "<b>Команды:</b>\n"
        "/font — выбрать шрифт кнопками\n"
        "/fonts — список шрифтов\n"
        "/art &lt;текст&gt; — сделать арт\n"
        "/width &lt;10–120&gt; — ширина рисунка\n"
        "/invert — перевернуть яркость\n\n"
        f"Бот создан {AUTHOR}",
        parse_mode="HTML",
        disable_web_page_preview=True
    )


# ---------- шрифты ----------
@bot.message_handler(commands=["font"])
def cmd_font(m):
    args = m.text.split(maxsplit=1)
    if len(args) == 1:
        markup = types.InlineKeyboardMarkup(row_width=2)
        markup.add(*[
            types.InlineKeyboardButton(
                f"✅ {f}" if user_font.get(m.from_user.id) == f else f,
                callback_data=f"font:{f}"
            ) for f in POPULAR_FONTS
        ])
        bot.send_message(m.chat.id, "Выбери шрифт:", reply_markup=markup)
        return

    f = args[1].strip()
    if f not in ALL_FONTS:
        bot.send_message(m.chat.id, "Такого шрифта нет. Глянь /fonts")
        return

    user_font[m.from_user.id] = f
    bot.send_message(m.chat.id, f"Шрифт: <code>{f}</code>", parse_mode="HTML")


@bot.callback_query_handler(func=lambda c: c.data.startswith("font:"))
def cb_font(call):
    f = call.data.split(":", 1)[1]
    if f not in ALL_FONTS:
        bot.answer_callback_query(call.id, "Ошибка")
        return
    user_font[call.from_user.id] = f
    bot.answer_callback_query(call.id, f"Шрифт: {f}")


@bot.message_handler(commands=["fonts"])
def cmd_fonts(m):
    bot.send_message(m.chat.id, ", ".join(ALL_FONTS)[:4000])


# ---------- ширина / инверсия / арт ----------
@bot.message_handler(commands=["width"])
def cmd_width(m):
    args = m.text.split(maxsplit=1)
    if len(args) < 2 or not args[1].strip().isdigit():
        bot.send_message(m.chat.id, f"Ширина: {get_width(m.from_user.id)}")
        return
    w = max(10, min(int(args[1]), 120))
    user_width[m.from_user.id] = w
    bot.send_message(m.chat.id, f"Ширина: {w}")


@bot.message_handler(commands=["invert"])
def cmd_invert(m):
    uid = m.from_user.id
    user_invert[uid] = not get_invert(uid)
    bot.send_message(m.chat.id, f"Инверсия: {'ВКЛ' if user_invert[uid] else 'ВЫКЛ'}")


@bot.message_handler(commands=["art"])
def cmd_art(m):
    args = m.text.split(maxsplit=1)
    if len(args) < 2:
        bot.send_message(m.chat.id, "Пример: /art dj")
        return
    render_text_art(m.chat.id, args[1], m.from_user.id)


# ---------- фото ----------
@bot.message_handler(content_types=["photo"])
def photo_handler(m):
    fi = bot.get_file(m.photo[-1].file_id)
    data = bot.download_file(fi.file_path)
    try:
        img = Image.open(io.BytesIO(data))
    except Exception as e:
        bot.send_message(m.chat.id, f"Не открыл: {e}")
        return
    send_pre(m.chat.id, image_to_ascii(img, get_width(m.from_user.id), get_invert(m.from_user.id)))


@bot.message_handler(content_types=["document"])
def doc_handler(m):
    if m.document and (m.document.mime_type or "").startswith("image/"):
        fi = bot.get_file(m.document.file_id)
        data = bot.download_file(fi.file_path)
        try:
            img = Image.open(io.BytesIO(data))
        except Exception as e:
            bot.send_message(m.chat.id, f"Не открыл: {e}")
            return
        send_pre(m.chat.id, image_to_ascii(img, get_width(m.from_user.id), get_invert(m.from_user.id)))
    else:
        bot.send_message(m.chat.id, "Кинь картинку фото или файлом-изображением.")


# ---------- текст ----------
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

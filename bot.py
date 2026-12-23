import subprocess
import sys
import os
import io
import html
import re
import urllib.request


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
DEFAULT_WIDTH = 65
MIN_WIDTH = 20
MAX_WIDTH = 160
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

BASE_FONT_CACHE = None
EMOJI_FONT_CACHE = None


def get_width(uid):
    return user_width.get(uid, DEFAULT_WIDTH)


def get_invert(uid):
    return user_invert.get(uid, False)


def get_font(uid):
    return user_font.get(uid, DEFAULT_FONT)


def send_pre(chat_id, art):
    if len(art) > 3900:
        art = art[:3900] + "\n...обрезано"
    bot.send_message(chat_id, f"<pre>{html.escape(art)}</pre>", parse_mode="HTML")


# ================= ТЕКСТ =================
CYR_MAP = {
    'а': 'a', 'б': 'b', 'в': 'v', 'г': 'g', 'д': 'd', 'е': 'e', 'ё': 'e',
    'ж': 'zh', 'з': 'z', 'и': 'i', 'й': 'y', 'к': 'k', 'л': 'l', 'м': 'm',
    'н': 'n', 'о': 'o', 'п': 'p', 'р': 'r', 'с': 's', 'т': 't', 'у': 'u',
    'ф': 'f', 'х': 'kh', 'ц': 'ts', 'ч': 'ch', 'ш': 'sh', 'щ': 'shch',
    'ъ': '', 'ы': 'y', 'ь': '', 'э': 'e', 'ю': 'yu', 'я': 'ya',
    'А': 'A', 'Б': 'B', 'В': 'V', 'Г': 'G', 'Д': 'D', 'Е': 'E', 'Ё': 'E',
    'Ж': 'Zh', 'З': 'Z', 'И': 'I', 'Й': 'Y', 'К': 'K', 'Л': 'L', 'М': 'M',
    'Н': 'N', 'О': 'O', 'П': 'P', 'Р': 'R', 'С': 'S', 'Т': 'T', 'У': 'U',
    'Ф': 'F', 'Х': 'Kh', 'Ц': 'Ts', 'Ч': 'Ch', 'Ш': 'Sh', 'Щ': 'Shch',
    'Ъ': '', 'Ы': 'Y', 'Ь': '', 'Э': 'E', 'Ю': 'Yu', 'Я': 'Ya'
}


def transliterate(text):
    return ''.join(CYR_MAP.get(ch, ch) for ch in text)


def has_non_ascii(text):
    return any(ord(ch) > 127 for ch in text)


def find_fonts():
    global BASE_FONT_CACHE, EMOJI_FONT_CACHE
    if BASE_FONT_CACHE is None:
        paths = [
            "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
            "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
            "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
        ]
        BASE_FONT_CACHE = next((p for p in paths if os.path.exists(p)), "")
    if EMOJI_FONT_CACHE is None:
        paths = [
            "/tmp/NotoEmoji-Regular.ttf",
            "/usr/share/fonts/truetype/noto/NotoEmoji-Regular.ttf",
        ]
        EMOJI_FONT_CACHE = next((p for p in paths if os.path.exists(p)), "")
        if not EMOJI_FONT_CACHE:
            try:
                url = "https://github.com/googlefonts/noto-emoji/raw/main/fonts/NotoEmoji-Regular.ttf"
                urllib.request.urlretrieve(url, "/tmp/NotoEmoji-Regular.ttf")
                EMOJI_FONT_CACHE = "/tmp/NotoEmoji-Regular.ttf"
            except Exception:
                EMOJI_FONT_CACHE = ""
    return BASE_FONT_CACHE, EMOJI_FONT_CACHE


def is_emoji_char(ch):
    cp = ord(ch)
    return (0x1F000 <= cp <= 0x1FAFF) or (0x2600 <= cp <= 0x27BF) or (0x2190 <= cp <= 0x21FF)


def render_text_via_image(chat_id, text, uid):
    base_path, emoji_path = find_fonts()
    if not base_path and not emoji_path:
        bot.send_message(chat_id, "Не могу отрисовать: на сервере нет шрифтов.")
        return
    size = 80
    base_font = ImageFont.truetype(base_path, size) if base_path else None
    emoji_font = ImageFont.truetype(emoji_path, size) if emoji_path else None

    dummy = Image.new("L", (10, 10))
    d = ImageDraw.Draw(dummy)

    chars = []
    total_w = 0
    max_h = 0
    for ch in text:
        use_emoji = is_emoji_char(ch) and emoji_font is not None
        f = emoji_font if use_emoji else (base_font or emoji_font)
        if f is None:
            continue
        try:
            w = int(d.textlength(ch, font=f))
        except Exception:
            w = size
        h = size
        chars.append((ch, f, w, h))
        total_w += max(w, 1)
        max_h = max(max_h, h)

    if not chars or total_w <= 0:
        bot.send_message(chat_id, "Не смог отрисовать этот текст.")
        return

    pad = 24
    img = Image.new("L", (total_w + pad * 2, max_h + pad * 2), 255)
    draw = ImageDraw.Draw(img)
    x = pad
    for ch, f, w, h in chars:
        draw.text((x, pad), ch, font=f, fill=0)
        x += max(w, 1)

    art = image_to_ascii(img, get_width(uid), get_invert(uid))
    send_pre(chat_id, art)


def render_text_art(chat_id, text, uid):
    if not text:
        return

    latin = transliterate(text)

    # Если остались эмодзи/символы — рисуем картинкой
    if has_non_ascii(latin):
        render_text_via_image(chat_id, text, uid)
        return

    font = get_font(uid)
    try:
        art = pyfiglet.Figlet(font=font, width=110).renderText(latin).rstrip()
    except Exception as e:
        bot.send_message(chat_id, f"Ошибка шрифта: {e}")
        return

    if not art.strip():
        render_text_via_image(chat_id, text, uid)
        return
    send_pre(chat_id, art)


# ================= ФОТО =================
def image_to_ascii(img, width, invert):
    img = ImageOps.exif_transpose(img).convert("L")
    w = max(MIN_WIDTH, min(width, MAX_WIDTH))
    ow, oh = img.size
    h = max(5, int(w * oh / ow * 0.5))
    img = img.resize((w, h), Image.LANCZOS)
    img = ImageEnhance.Contrast(img).enhance(1.4)
    ramp = RAMP[::-1] if invert else RAMP
    n = len(ramp) - 1
    data = img.tobytes()
    return "\n".join(
        "".join(ramp[p * n // 255] for p in data[y * w:(y + 1) * w])
        for y in range(h)
    )


def handle_image_bytes(chat_id, uid, raw):
    try:
        img = Image.open(io.BytesIO(raw))
        if img.mode not in ("RGB", "L"):
            img = img.convert("RGBA")
        art = image_to_ascii(img, get_width(uid), get_invert(uid))
        send_pre(chat_id, art)
    except Exception as e:
        bot.send_message(chat_id, f"Не смог открыть картинку: {e}")


# ================= ЭКРАНЫ =================
def start_text():
    return (
        "🎨 <b>Simvol Robot</b>\n\n"
        "<b>Команды:</b>\n"
        "/art текст — сделать арт из текста\n"
        "/font — выбор шрифта\n"
        "/width — ширина рисунка\n"
        "/invert — инверсия для фото\n"
        "/reset — вернуть настройки по умолчанию"
    )


def start_kb():
    kb = types.InlineKeyboardMarkup(row_width=2)
    kb.add(
        types.InlineKeyboardButton("🎨 Шрифт", callback_data="menu:font"),
        types.InlineKeyboardButton("📐 Ширина", callback_data="menu:width"),
        types.InlineKeyboardButton("🔄 Инверсия", callback_data="menu:invert"),
        types.InlineKeyboardButton("♻️ Сбросить настройки", callback_data="menu:reset"),
        types.InlineKeyboardButton("ℹ️ Помощь", callback_data="menu:help"),
    )
    return kb


def help_text():
    return (
        "ℹ️ <b>Помощь</b>\n\n"
        "Бот создан для создания ascii арт telegram'а (рисунки, надписи, узоры из букв)\n\n"
        "• Напишите текст — бот сразу сделает ASCII-арт\n"
        "• Кинь фото или стикер — бот перерисует в символы\n\n"
        "Справочник команд:\n"
        "/start — главное меню\n"
        "/art текст — сделать арт из текста\n"
        "/font — выбрать шрифт\n"
        "/width — ширина рисунка\n"
        "/invert — инверсия для фото\n"
        "/reset — вернуть настройки по умолчанию\n\n"
        "Бот создан @prosto_loki"
    )


def help_kb():
    kb = types.InlineKeyboardMarkup()
    kb.add(types.InlineKeyboardButton("⬅️ Назад", callback_data="menu:main"))
    return kb


def font_preview(font_name):
    try:
        art = pyfiglet.Figlet(font=font_name, width=110).renderText("Hello").rstrip()
        if len(art) > 1500:
            art = art[:1500] + "\n..."
        return art
    except Exception:
        return "Hello"


def font_screen_text(uid):
    f = get_font(uid)
    art = font_preview(f)
    return (
        f"🎨 <b>Шрифт</b>\n"
        f"Текущий: <code>{html.escape(f)}</code>\n\n"
        f"Пример на «Hello»:\n"
        f"<pre>{html.escape(art)}</pre>\n\n"
        f"Нажми на шрифт, чтобы применить."
    )


def font_kb(uid):
    current = get_font(uid)
    kb = types.InlineKeyboardMarkup(row_width=2)
    for i in range(0, len(POPULAR_FONTS), 2):
        row = []
        for f in POPULAR_FONTS[i:i + 2]:
            label = f"✅ {f}" if f == current else f
            row.append(types.InlineKeyboardButton(label, callback_data=f"font:{f}"))
        kb.row(*row)
    kb.add(types.InlineKeyboardButton("⬅️ Назад", callback_data="menu:main"))
    return kb


def width_screen_text(uid):
    w = get_width(uid)
    return (
        f"📐 <b>Ширина рисунка</b>\n"
        f"Сейчас: <b>{w}</b>\n"
        f"Минимум: {MIN_WIDTH}, максимум: {MAX_WIDTH}\n\n"
        f"Чтобы изменить, напишите <code>/width число</code>\n"
        f"Например: <code>/width 90</code>"
    )


def width_kb():
    kb = types.InlineKeyboardMarkup(row_width=4)
    kb.row(
        types.InlineKeyboardButton("-20", callback_data="wadd:-20"),
        types.InlineKeyboardButton("-10", callback_data="wadd:-10"),
        types.InlineKeyboardButton("+10", callback_data="wadd:10"),
        types.InlineKeyboardButton("+20", callback_data="wadd:20"),
    )
    kb.row(
        types.InlineKeyboardButton("50", callback_data="wset:50"),
        types.InlineKeyboardButton("65", callback_data="wset:65"),
        types.InlineKeyboardButton("80", callback_data="wset:80"),
        types.InlineKeyboardButton("100", callback_data="wset:100"),
        types.InlineKeyboardButton("120", callback_data="wset:120"),
    )
    kb.add(types.InlineKeyboardButton("⬅️ Назад", callback_data="menu:main"))
    return kb


def invert_screen_text(uid):
    state = "вкл" if get_invert(uid) else "выкл"
    return f"🔄 Инверсия для фото: <b>{state}</b>"


def invert_kb():
    kb = types.InlineKeyboardMarkup()
    kb.row(
        types.InlineKeyboardButton("🔄 Переключить", callback_data="inv:toggle"),
        types.InlineKeyboardButton("⬅️ Назад", callback_data="menu:main"),
    )
    return kb


def reset_screen_text():
    return (
        "♻️ <b>Вернуть настройки по умолчанию?</b>\n"
        "Шрифт <code>cricket</code>, ширина <code>65</code>, инверсия выкл."
    )


def reset_kb():
    kb = types.InlineKeyboardMarkup()
    kb.row(
        types.InlineKeyboardButton("♻️ Да", callback_data="reset:yes"),
        types.InlineKeyboardButton("⬅️ Отмена", callback_data="menu:main"),
    )
    return kb


def edit_or_send(call, text, kb=None):
    try:
        bot.edit_message_text(
            text,
            call.message.chat.id,
            call.message.message_id,
            parse_mode="HTML",
            reply_markup=kb,
            disable_web_page_preview=True
        )
    except Exception:
        pass


# ================= КОМАНДЫ =================
@bot.message_handler(commands=["start"])
def cmd_start(m):
    bot.send_message(
        m.chat.id, start_text(), parse_mode="HTML",
        reply_markup=start_kb(), disable_web_page_preview=True
    )


@bot.message_handler(commands=["help"])
def cmd_help(m):
    bot.send_message(
        m.chat.id, help_text(), parse_mode="HTML",
        reply_markup=help_kb(), disable_web_page_preview=True
    )


@bot.message_handler(commands=["font"])
def cmd_font(m):
    args = m.text.split(maxsplit=1)
    if len(args) == 1:
        bot.send_message(
            m.chat.id, font_screen_text(m.from_user.id),
            parse_mode="HTML", reply_markup=font_kb(m.from_user.id)
        )
        return
    f = args[1].strip().lower()
    if f not in ALL_FONTS:
        bot.send_message(m.chat.id, "Такого шрифта нет. Выбери из /font.")
        return
    user_font[m.from_user.id] = f
    bot.send_message(m.chat.id, f"Шрифт установлен: <code>{f}</code>", parse_mode="HTML")


@bot.message_handler(commands=["width"])
def cmd_width(m):
    uid = m.from_user.id
    args = m.text.split(maxsplit=1)
    if len(args) == 1:
        bot.send_message(
            m.chat.id, width_screen_text(uid),
            parse_mode="HTML", reply_markup=width_kb()
        )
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


@bot.message_handler(commands=["invert"])
def cmd_invert(m):
    uid = m.from_user.id
    user_invert[uid] = not get_invert(uid)
    bot.send_message(m.chat.id, invert_screen_text(uid), parse_mode="HTML")


@bot.message_handler(commands=["reset"])
def cmd_reset(m):
    bot.send_message(
        m.chat.id, reset_screen_text(),
        parse_mode="HTML", reply_markup=reset_kb()
    )


@bot.message_handler(commands=["art"])
def cmd_art(m):
    args = m.text.split(maxsplit=1)
    if len(args) < 2:
        bot.send_message(m.chat.id, 'Введите /art "текст"\nНапример: /art привет')
        return
    render_text_art(m.chat.id, args[1], m.from_user.id)


# ================= CALLBACKS =================
@bot.callback_query_handler(func=lambda c: c.data.startswith("menu:"))
def cb_menu(call):
    what = call.data.split(":", 1)[1]
    uid = call.from_user.id
    if what == "main":
        edit_or_send(call, start_text(), start_kb())
    elif what == "font":
        edit_or_send(call, font_screen_text(uid), font_kb(uid))
    elif what == "width":
        edit_or_send(call, width_screen_text(uid), width_kb())
    elif what == "invert":
        edit_or_send(call, invert_screen_text(uid), invert_kb())
    elif what == "reset":
        edit_or_send(call, reset_screen_text(), reset_kb())
    elif what == "help":
        edit_or_send(call, help_text(), help_kb())
    bot.answer_callback_query(call.id)


@bot.callback_query_handler(func=lambda c: c.data.startswith("font:"))
def cb_font(call):
    f = call.data.split(":", 1)[1]
    uid = call.from_user.id
    if f in ALL_FONTS:
        user_font[uid] = f
        edit_or_send(call, font_screen_text(uid), font_kb(uid))
    bot.answer_callback_query(call.id)


@bot.callback_query_handler(func=lambda c: c.data.startswith("wadd:") or c.data.startswith("wset:"))
def cb_width(call):
    uid = call.from_user.id
    kind, val = call.data.split(":", 1)
    val = int(val)
    cur = get_width(uid)
    if kind == "wadd":
        new_w = cur + val
    else:
        new_w = val
    new_w = max(MIN_WIDTH, min(new_w, MAX_WIDTH))
    user_width[uid] = new_w
    edit_or_send(call, width_screen_text(uid), width_kb())
    bot.answer_callback_query(call.id, f"Ширина: {new_w}")


@bot.callback_query_handler(func=lambda c: c.data == "inv:toggle")
def cb_invert(call):
    uid = call.from_user.id
    user_invert[uid] = not get_invert(uid)
    edit_or_send(call, invert_screen_text(uid), invert_kb())
    bot.answer_callback_query(call.id)


@bot.callback_query_handler(func=lambda c: c.data == "reset:yes")
def cb_reset(call):
    uid = call.from_user.id
    user_font.pop(uid, None)
    user_width.pop(uid, None)
    user_invert.pop(uid, None)
    edit_or_send(call, "♻️ Настройки сброшены.\n\n" + start_text(), start_kb())
    bot.answer_callback_query(call.id)


# ================= ФОТО / СТИКЕРЫ =================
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


@bot.message_handler(content_types=["sticker"])
def sticker_handler(m):
    st = m.sticker
    file_id = None
    if not st.is_animated and not st.is_video:
        file_id = st.file_id
    elif getattr(st, "thumbnail", None):
        file_id = st.thumbnail.file_id
    if not file_id:
        bot.send_message(m.chat.id, "Этот стикер не могу обработать. Кинь обычный.")
        return
    fi = bot.get_file(file_id)
    handle_image_bytes(m.chat.id, m.from_user.id, bot.download_file(fi.file_path))


# ================= ЛЮБОЙ ТЕКСТ =================
@bot.message_handler(func=lambda m: bool(m.text) and not m.text.startswith("/"))
def on_text(m):
    render_text_art(m.chat.id, m.text, m.from_user.id)


# ================= FLASK / WEBHOOK =================
@app.route("/", methods=["GET"])
def home():
    return "Simvol Robot is alive"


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

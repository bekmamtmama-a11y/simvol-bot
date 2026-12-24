import os
import re
import html
import json
import time
import requests
import redis
from datetime import datetime, timedelta, timezone
from telebot import TeleBot, types
from flask import Flask, request

BOT_TOKEN = os.getenv("BOT_TOKEN", "")

GEMINI_KEY = os.getenv("GEMINI_API_KEY", "")
GEMINI_LITE = [m.strip() for m in os.getenv(
    "GEMINI_MODELS_LITE",
    "gemini-3.8-flash"
).split(",") if m.strip()]
GEMINI_STRONG = [m.strip() for m in os.getenv(
    "GEMINI_MODELS_STRONG",
    "gemini-3.8-flash"
).split(",") if m.strip()]

POLLINATIONS_KEY = os.getenv("POLLINATIONS_API_KEY", "")
POLLINATIONS_URL = os.getenv("POLLINATIONS_URL", "https://text.pollinations.ai/openai")
POLLINATIONS_LITE = [m.strip() for m in os.getenv(
    "POLLINATIONS_MODELS_LITE", "openai-fast"
).split(",") if m.strip()]
POLLINATIONS_STRONG = [m.strip() for m in os.getenv(
    "POLLINATIONS_MODELS_STRONG", "openai"
).split(",") if m.strip()]

MISTRAL_KEY = os.getenv("MISTRAL_API_KEY", "")
MISTRAL_LITE = [m.strip() for m in os.getenv(
    "MISTRAL_MODELS_LITE", "mistral-small-latest"
).split(",") if m.strip()]
MISTRAL_STRONG = [m.strip() for m in os.getenv(
    "MISTRAL_MODELS_STRONG", "mistral-medium-latest"
).split(",") if m.strip()]

GITHUB_KEY = os.getenv("GITHUB_API_KEY", "")
GITHUB_LITE = [m.strip() for m in os.getenv(
    "GITHUB_MODELS_LITE", "gpt-4o-mini"
).split(",") if m.strip()]
GITHUB_STRONG = [m.strip() for m in os.getenv(
    "GITHUB_MODELS_STRONG", "gpt-4o"
).split(",") if m.strip()]

DEEPSEEK2_KEY = os.getenv("DEEPSEEK2_API_KEY", "")
DEEPSEEK2_URL = os.getenv("DEEPSEEK2_URL", "")
DEEPSEEK2_LITE = [m.strip() for m in os.getenv(
    "DEEPSEEK2_MODELS_LITE", "orcarouter/auto"
).split(",") if m.strip()]
DEEPSEEK2_STRONG = [m.strip() for m in os.getenv(
    "DEEPSEEK2_MODELS_STRONG", "orcarouter/auto"
).split(",") if m.strip()]

PROVIDER_PREFER = [m.strip().lower() for m in os.getenv("PROVIDER_PREFER", "").split(",") if m.strip()]

REDIS_URL = os.getenv("REDIS_URL", "")
AUTHOR = "@prosto_loki"

app = Flask(__name__)
bot = TeleBot(BOT_TOKEN, threaded=False)

r = redis.from_url(
    REDIS_URL,
    decode_responses=True,
    socket_connect_timeout=5,
    socket_timeout=5,
) if REDIS_URL else None

STATES = {}
AWAIT = {}
BUILD = {}
LAST_ERROR = {}

TRAITS = ["Саркастичный", "Дружелюбный", "Спокойный", "Дерзкий", "Заботливый"]
STYLES = ["Коротко", "Средне", "Сленг", "Мат допустим", "Без мата"]

RU_PROFANITY_RE = re.compile(
    r"\b(бля(д|т|дь)?|ху[йёе][а-яё]*|пизд[а-яё]*|еб[а-яё]*|сук[а-яё]*|"
    r"нахуй|нахер|долб[а-яё]*|мудак[а-яё]*|мудил[а-яё]*|залуп[а-яё]*)\b",
    re.I,
)
APOLOGY_RE = re.compile(r"\b(прости|сорри|сорян|извин(и|яюсь|ите)|sorry|my bad|виноват)\b", re.I)
MOOD_RE = re.compile(r"\[\[\s*mood\s*:\s*(offended|neutral)\s*\]\]", re.I)
NOTE_RE = re.compile(r"\[\[\s*note\s*:\s*(.+?)\s*\]\]", re.I | re.S)

HARD_WORDS = (
    "реши", "решить", "вычисли", "посчитай", "объясни", "докажи", "почему", "зачем",
    "как работает", "проанализируй", "переведи", "составь", "план", "ошибк", "traceback",
    "python", "def ", "import ", "алгоритм", "уравнен", "задач", "сравни", "аргументируй",
    "пример", "код", "программ", "функци", "схема", "инструкция", "пошагово",
)

MOOD_TURNS_ON_OFFEND = 4


def default_state():
    return {
        "history": [],
        "character": {"name": "[MAHI68]", "trait": "живой собеседник", "style": "Средне"},
        "callme": "",
        "style": {"len": 0.0, "emoji": 0.0, "profanity": 0.0, "caps": 0.0, "samples": 0},
        "mood": {"name": "neutral", "turns": 0},
        "notes": [],
    }


def load_state(uid):
    if r:
        try:
            raw = r.get(f"state:{uid}")
            if raw:
                return json.loads(raw)
        except Exception as e:
            print("Redis load error:", e)
    return STATES.get(uid)


def save_state(uid, st):
    STATES[uid] = st
    if r:
        try:
            r.set(f"state:{uid}", json.dumps(st, ensure_ascii=False))
        except Exception as e:
            print("Redis save error:", e)


def state(uid):
    st = load_state(uid)
    if not st:
        st = default_state()
        save_state(uid, st)
    return st


def count_emoji(text):
    return len(re.findall(r"[\U0001F300-\U0001FAFF\u2600-\u27BF]", text))


def has_profanity(text):
    return bool(RU_PROFANITY_RE.search(text))


def is_hard(text):
    t = text.lower()
    if len(text) > 180:
        return True
    if "```" in text:
        return True
    if re.search(r"\d+\s*[+\-*/^=]\s*\d+", text):
        return True
    for w in HARD_WORDS:
        if w in t:
            return True
    if text.count("?") >= 2:
        return True
    return False


def update_style(st, text):
    s = st["style"]
    n = s["samples"] + 1
    avg_len = len(text.split())
    em = count_emoji(text)
    prof = 1.0 if has_profanity(text) else 0.0
    letters = [c for c in text if c.isalpha()]
    caps = (sum(1 for c in letters if c.isupper()) / max(1, len(letters)))
    alpha = 0.15 if n <= 5 else 0.08
    s["len"] += (avg_len - s["len"]) * alpha
    s["emoji"] += (em - s["emoji"]) * alpha
    s["profanity"] += (prof - s["profanity"]) * alpha
    s["caps"] += (caps - s["caps"]) * alpha
    s["samples"] = n


def style_hint(st):
    s = st["style"]
    if s["samples"] < 4:
        return "Пока общайся в своей обычной манере."
    parts = []
    if s["len"] <= 3:
        parts.append("собеседник пишет очень коротко — отвечай коротко")
    elif s["len"] >= 12:
        parts.append("собеседник пишет длиннее — можешь отвечать развёрнутее")
    if s["emoji"] >= 1.2:
        parts.append("часто использует эмодзи — тоже иногда ставь эмодзи")
    elif s["emoji"] <= 0.1:
        parts.append("эмодзи почти не использует — не злоупотребляй эмодзи")
    if s["profanity"] >= 0.25:
        parts.append("мат в речи — допустим, но не через слово")
    else:
        parts.append("мат используй редко")
    if s["caps"] >= 0.45:
        parts.append("иногда пишет капсом — можешь подхватить")
    return "Манера собеседника: " + "; ".join(parts) + "."


def relation_hint(st):
    if st["mood"]["name"] == "offended":
        return (
            "Отношение: напряжённое, ты обижен. Можешь назвать его еблан, чудак, дебил, "
            "но не начинай первым и без угроз."
        )
    samples = st["style"]["samples"]
    if samples >= 50:
        return (
            "Отношение: близкий друг. Можешь называть его брат, братан, братишка, родной, "
            "кореш, дружище, бро — но не через слово, по ситуации."
        )
    if samples >= 20:
        return (
            "Отношение: дружеское. Иногда можешь называть брат, братан, кореш, "
            "дружище, бро — без перебора."
        )
    return "Отношение: нейтральное. Обращайся по имени или без прозвищ."


def mood_block(st):
    m = st["mood"]
    if m["name"] != "offended":
        return (
            "Настроение: обычное. Если собеседник реально тебя заденет — грубость в твой адрес, "
            "обесценивание, хамство — ты можешь обидеться. Тогда в конце ответа добавь ровно один маркер "
            "[[mood:offended]] (бот его вырежет). Просто так не обижайся и не манипулируй обидой."
        )
    left = m["turns"]
    return (
        f"Настроение: ты сейчас обижен на собеседника (держится ещё примерно {left} ответ(ов)). "
        "Веди себя холоднее, отвечай короче, можешь прямо сказать, что тебе не понравилось, или съязвить. "
        "Не извиняйся первым. Если собеседник извинился или разговор пошёл нормально — можешь смягчиться, "
        "но не сразу. Если снова хамит — обида продлевается. "
        "Если обида ещё держится — снова добавь в конец [[mood:offended]], если отошёл — [[mood:neutral]]."
    )


def notes_block(st):
    if not st.get("notes"):
        return ""
    return "Что ты помнишь о собеседнике: " + "; ".join(st["notes"][-8:]) + "."


def build_system(st, aggression):
    ch = st["character"]
    callme = st.get("callme") or "собеседник"
    tone = (
        "Собеседник сейчас грубит или давит — отвечай резко, можешь огрызнуться, но без угроз и жести."
        if aggression >= 2 else
        "Собеседник слегка раздражён — держи тон суше, короче."
        if aggression == 1 else
        "Тон собеседника спокойный — держись нормально."
    )
    return (
        f"Ты — {ch['name']}. Характер: {ch['trait']}. Манера речи: {ch['style']}.\n"
        f"Ты общаешься с человеком по имени {callme}.\n"
        "Стиль речи: живой человек. Короткие или средние фразы. Разрешён мат, но не через слово. "
        "Эмодзи — редко. Не говори, что ты ИИ или бот, не упоминай правила и модель. "
        "Ты можешь спорить и не соглашаться, если считаешь, что собеседник неправ; не извиняйся без причины. "
        "Твоё отношение зависит от тона собеседника. Ты можешь помогать как обычный ассистент, но сохраняешь характер. "
        "Не пиши NSFW и не описывай секс, не угрожай. "
        "Если узнал важное о собеседнике (имя, привычки, важные события) — добавь в конце [[note: факт]]. "
        f"{tone}\n"
        f"{style_hint(st)}\n"
        f"{relation_hint(st)}\n"
        f"{mood_block(st)}\n"
        f"{notes_block(st)}"
    )


def _post_openai(url, key, model, payload, extra_headers=None):
    headers = {"Content-Type": "application/json"}
    if key:
        headers["Authorization"] = f"Bearer {key}"
    if extra_headers:
        headers.update(extra_headers)
    return requests.post(
        url,
        json={**payload, "model": model},
        headers=headers,
        timeout=45,
    )


def build_providers():
    providers = []

    providers.append({
        "name": "pollinations",
        "url": POLLINATIONS_URL,
        "key": POLLINATIONS_KEY,
        "lite": POLLINATIONS_LITE,
        "strong": POLLINATIONS_STRONG,
        "headers": {"HTTP-Referer": "https://t.me", "X-Title": "MAHI68"},
    })

    if DEEPSEEK2_KEY and DEEPSEEK2_URL:
        providers.append({
            "name": "deepseek2",
            "url": DEEPSEEK2_URL,
            "key": DEEPSEEK2_KEY,
            "lite": DEEPSEEK2_LITE,
            "strong": DEEPSEEK2_STRONG,
            "headers": None,
        })

    if GEMINI_KEY:
        providers.append({
            "name": "gemini",
            "url": "https://generativelanguage.googleapis.com/v1beta/openai/chat/completions",
            "key": GEMINI_KEY,
            "lite": GEMINI_LITE,
            "strong": GEMINI_STRONG,
            "headers": None,
        })

    if MISTRAL_KEY:
        providers.append({
            "name": "mistral",
            "url": "https://api.mistral.ai/v1/chat/completions",
            "key": MISTRAL_KEY,
            "lite": MISTRAL_LITE,
            "strong": MISTRAL_STRONG,
            "headers": None,
        })

    if GITHUB_KEY:
        providers.append({
            "name": "github",
            "url": "https://models.github.ai/inference/chat/completions",
            "key": GITHUB_KEY,
            "lite": GITHUB_LITE,
            "strong": GITHUB_STRONG,
            "headers": {"Accept": "application/vnd.github+json"},
        })

    if PROVIDER_PREFER:
        providers.sort(
            key=lambda p: PROVIDER_PREFER.index(p["name"]) if p["name"] in PROVIDER_PREFER else len(PROVIDER_PREFER)
        )

    return providers


def call_llm(messages, hard, uid=None):
    payload_base = {
        "messages": messages,
        "temperature": 0.95,
        "max_tokens": 350 if hard else 250,
    }
    providers = build_providers()
    if not providers:
        if uid is not None:
            LAST_ERROR[uid] = "Нет ни одного API-ключа в Environment"
        return None, "api"

    tiers = ("strong", "lite") if hard else ("lite", "strong")
    limit_hit = False
    server_err = False
    other_err = False
    last_msg = ""

    for tier in tiers:
        for p in providers:
            models = p.get(tier) or []
            for model in models:
                for attempt in range(2):
                    try:
                        resp = _post_openai(p["url"], p["key"], model, payload_base, p["headers"])
                        if resp.status_code == 200:
                            try:
                                data = resp.json()
                                content = data["choices"][0]["message"]["content"].strip()
                            except Exception:
                                content = resp.text.strip()
                            print(f"used: {p['name']}/{model} ({tier})")
                            if uid is not None:
                                LAST_ERROR[uid] = f"OK: {p['name']}/{model} ({tier})"
                            if content:
                                return content, ""
                            break
                        body = resp.text[:300]
                        print(f"{p['name']} {model} error ({attempt + 1}/2):", resp.status_code, body)
                        last_msg = f"{p['name']} {model} → HTTP {resp.status_code}: {body}"

                        if resp.status_code in (400, 404):
                            break
                        if resp.status_code == 429:
                            limit_hit = True
                            break
                        if resp.status_code >= 500:
                            server_err = True
                            if attempt == 0:
                                time.sleep(1.2)
                                continue
                            break
                        other_err = True
                        break
                    except Exception as e:
                        print(f"{p['name']} {model} exception ({attempt + 1}/2):", e)
                        last_msg = f"{p['name']} {model}: {e}"
                        other_err = True
                        if attempt == 0:
                            time.sleep(0.8)
                            continue
                        break

    if uid is not None and last_msg:
        LAST_ERROR[uid] = last_msg

    if limit_hit and not server_err and not other_err:
        return None, "limit"
    if server_err and not limit_hit and not other_err:
        return None, "server"
    return None, "api"


def ask_ai(uid, text):
    st = state(uid)
    aggression = 2 if (has_profanity(text) and len(text) < 80) else (1 if has_profanity(text) else 0)
    hard = is_hard(text)
    messages = [{"role": "system", "content": build_system(st, aggression)}]
    messages += st["history"][-20:]
    messages.append({"role": "user", "content": text})

    ans, err = call_llm(messages, hard, uid)
    if ans is None:
        return None, err

    note_m = NOTE_RE.search(ans)
    if note_m:
        note = note_m.group(1).strip()[:120]
        st["notes"].append(note)
        st["notes"] = st["notes"][-10:]
        ans = NOTE_RE.sub("", ans).strip()

    m = MOOD_RE.search(ans)
    new_mood = m.group(1).lower() if m else None
    clean = MOOD_RE.sub("", ans).strip()

    mood = st["mood"]
    apology = bool(APOLOGY_RE.search(text))

    if new_mood == "offended":
        mood["name"] = "offended"
        mood["turns"] = MOOD_TURNS_ON_OFFEND
    elif mood["name"] == "offended":
        if new_mood == "neutral" or apology:
            mood["name"] = "neutral"
            mood["turns"] = 0
        else:
            mood["turns"] -= 1
            if mood["turns"] <= 0:
                mood["name"] = "neutral"
                mood["turns"] = 0

    st["history"].append({"role": "user", "content": text})
    st["history"].append({"role": "assistant", "content": clean})
    st["history"] = st["history"][-30:]
    save_state(uid, st)
    return clean, ""


def next_reset_msk_str():
    now = datetime.now(timezone.utc)
    times = []
    if GEMINI_KEY:
        month = now.month
        pt_to_utc = 7 if 3 < month < 11 else 8
        pt_now = now - timedelta(hours=pt_to_utc)
        next_pt_date = (pt_now + timedelta(days=1)).date()
        nxt = datetime(next_pt_date.year, next_pt_date.month, next_pt_date.day, tzinfo=timezone.utc) + timedelta(hours=pt_to_utc)
        times.append(nxt)
    if DEEPSEEK2_KEY:
        times.append(now + timedelta(hours=24))
    if MISTRAL_KEY:
        times.append(now + timedelta(hours=24))
    if GITHUB_KEY:
        times.append((now + timedelta(days=1)).replace(hour=0, minute=0, second=0, microsecond=0))
    if not times:
        times.append(now + timedelta(hours=1))
    earliest = min(times)
    msk = earliest + timedelta(hours=3)
    now_msk = now + timedelta(hours=3)
    if msk.date() > now_msk.date():
        return f"завтра около {msk.strftime('%H:%M')} по МСК"
    return f"около {msk.strftime('%H:%M')} по МСК"


def start_text():
    return (
        "[MAHI68] — персональный помощник и собеседник в Telegram\n\n"
        "Команды:\n"
        "/character — создать своего персонажа\n"
        "/callme Имя — создать своё имя\n"
        "/forget — стереть память\n"
        "/help — справка\n\n"
        "Напиши любое сообщение чтобы начать 🔥\n\n"
        f"Создатель: {AUTHOR}"
    )


def start_kb():
    kb = types.InlineKeyboardMarkup(row_width=1)
    kb.add(
        types.InlineKeyboardButton("🧑‍🎨 Создать персонажа", callback_data="char"),
        types.InlineKeyboardButton("✏️ Создать имя", callback_data="callme"),
        types.InlineKeyboardButton("🗑 Очистить память", callback_data="forget"),
    )
    return kb


def help_text():
    return (
        "[MAHI68] — справка\n\n"
        "/start — главное меню\n"
        "/character — задать своего персонажа \n"
        "/callme Имя — создать свое имя\n"
        "/forget — стереть память \n"
        "/help — эта справка\n"
        "/test — проверить провайдеров\n"
        "/debug — последняя ошибка API\n\n"
        "Напиши любое сообщение— я отвечу в своём характере.\n\n"
        f"Создатель: {AUTHOR}"
    )


def traits_kb():
    kb = types.InlineKeyboardMarkup(row_width=2)
    for i, t in enumerate(TRAITS):
        kb.add(types.InlineKeyboardButton(t, callback_data=f"ct:{i}"))
    return kb


def styles_kb():
    kb = types.InlineKeyboardMarkup(row_width=2)
    for i, s in enumerate(STYLES):
        kb.add(types.InlineKeyboardButton(s, callback_data=f"cs:{i}"))
    return kb


def forget_kb():
    kb = types.InlineKeyboardMarkup(row_width=2)
    kb.row(
        types.InlineKeyboardButton("🗑 Да, стереть", callback_data="fy"),
        types.InlineKeyboardButton("⬅️ Отмена", callback_data="fn"),
    )
    return kb


def setup_commands():
    try:
        bot.set_my_commands([
            types.BotCommand("start", "Главное меню"),
            types.BotCommand("character", "Создать персонажа"),
            types.BotCommand("callme", "Создать своё имя"),
            types.BotCommand("forget", "Стереть память"),
            types.BotCommand("help", "Справка"),
            types.BotCommand("test", "Проверить провайдеров"),
            types.BotCommand("debug", "Последняя ошибка API"),
        ])
    except Exception as e:
        print("commands error:", e)


@bot.message_handler(commands=["start"])
def cmd_start(m):
    msg = bot.send_message(m.chat.id, start_text(), reply_markup=start_kb())
    try:
        bot.pin_chat_message(m.chat.id, msg.message_id, disable_notification=True)
    except Exception:
        pass
    try:
        bot.set_chat_menu_button(chat_id=m.chat.id, menu_button=types.MenuButtonCommands())
    except Exception:
        pass


@bot.message_handler(commands=["help"])
def cmd_help(m):
    bot.send_message(m.chat.id, help_text())


@bot.message_handler(commands=["debug"])
def cmd_debug(m):
    uid = m.from_user.id
    err = LAST_ERROR.get(uid, "(пока пусто)")
    bot.send_message(
        m.chat.id,
        "<b>Последняя ошибка API:</b>\n"
        f"<code>{html.escape(err)}</code>",
        parse_mode="HTML",
    )


@bot.message_handler(commands=["test"])
def cmd_test(m):
    uid = m.from_user.id
    providers = build_providers()
    lines = []
    for p in providers:
        tier = p.get("lite") or p.get("strong") or []
        if not tier:
            lines.append(f"• {p['name']}: нет моделей")
            continue
        model = tier[0]
        try:
            resp = _post_openai(
                p["url"], p["key"], model,
                {"messages": [{"role": "user", "content": "ping"}], "max_tokens": 5},
                p.get("headers"),
            )
            if resp.status_code == 200:
                lines.append(f"• {p['name']}/{model}: OK")
            else:
                lines.append(f"• {p['name']}/{model}: HTTP {resp.status_code} {resp.text[:80]}")
        except Exception as e:
            lines.append(f"• {p['name']}/{model}: ERR {e}")
    bot.send_message(m.chat.id, "\n".join(lines)[:4096])


@bot.message_handler(commands=["character"])
def cmd_character(m):
    uid = m.from_user.id
    AWAIT[uid] = "char_name"
    bot.send_message(m.chat.id, "Напиши имя персонажа.")


@bot.message_handler(commands=["callme"])
def cmd_callme(m):
    args = m.text.split(maxsplit=1)
    uid = m.from_user.id
    if len(args) < 2:
        AWAIT[uid] = "callme"
        bot.send_message(m.chat.id, "Напиши, как к тебе обращаться.")
        return
    st = state(uid)
    st["callme"] = args[1].strip()[:40]
    save_state(uid, st)
    bot.send_message(m.chat.id, "Имя установлено.")


@bot.message_handler(commands=["forget"])
def cmd_forget(m):
    bot.send_message(
        m.chat.id,
        "Вы точно хотите стереть память? Все данные будут стёрты, я забуду имя, историю сообщений и другое.",
        reply_markup=forget_kb(),
    )


@bot.callback_query_handler(func=lambda c: c.data == "char")
def cb_char(call):
    AWAIT[call.from_user.id] = "char_name"
    bot.send_message(call.message.chat.id, "Напиши имя персонажа.")
    bot.answer_callback_query(call.id)


@bot.callback_query_handler(func=lambda c: c.data == "callme")
def cb_callme(call):
    AWAIT[call.from_user.id] = "callme"
    bot.send_message(call.message.chat.id, "Напиши, как к тебе обращаться.")
    bot.answer_callback_query(call.id)


@bot.callback_query_handler(func=lambda c: c.data == "forget")
def cb_forget(call):
    bot.send_message(
        call.message.chat.id,
        "Вы точно хотите стереть память? Все данные будут стёрты, я забуду имя, историю сообщений и другое.",
        reply_markup=forget_kb(),
    )
    bot.answer_callback_query(call.id)


@bot.callback_query_handler(func=lambda c: c.data.startswith("ct:"))
def cb_trait(call):
    idx = int(call.data.split(":")[1])
    uid = call.from_user.id
    b = BUILD.get(uid)
    if not b:
        bot.answer_callback_query(call.id, "Сначала напиши имя персонажа.")
        return
    b["trait"] = TRAITS[idx]
    bot.edit_message_text(
        f"Персонаж: {b['name']}\nХарактер: {b['trait']}\n\nВыбери манеру речи:",
        call.message.chat.id,
        call.message.message_id,
        reply_markup=styles_kb(),
    )
    bot.answer_callback_query(call.id)


@bot.callback_query_handler(func=lambda c: c.data.startswith("cs:"))
def cb_style(call):
    idx = int(call.data.split(":")[1])
    uid = call.from_user.id
    b = BUILD.pop(uid, None)
    if not b:
        bot.answer_callback_query(call.id, "Сначала создай персонажа заново.")
        return
    b["style"] = STYLES[idx]
    st = state(uid)
    st["character"] = {"name": b["name"], "trait": b["trait"], "style": b["style"]}
    st["history"] = []
    save_state(uid, st)
    bot.edit_message_text("Персонаж создан.", call.message.chat.id, call.message.message_id)
    bot.answer_callback_query(call.id)


@bot.callback_query_handler(func=lambda c: c.data == "fy")
def cb_forget_yes(call):
    uid = call.from_user.id
    if r:
        try:
            r.delete(f"state:{uid}")
        except Exception:
            pass
    STATES.pop(uid, None)
    AWAIT.pop(uid, None)
    BUILD.pop(uid, None)
    LAST_ERROR.pop(uid, None)
    bot.edit_message_text(
        "Всё, я тебя не знаю. Начнём с чистого листа.",
        call.message.chat.id,
        call.message.message_id,
    )
    bot.answer_callback_query(call.id)


@bot.callback_query_handler(func=lambda c: c.data == "fn")
def cb_forget_no(call):
    bot.edit_message_text("Ок, ничего не трогаю.", call.message.chat.id, call.message.message_id)
    bot.answer_callback_query(call.id)


@bot.message_handler(content_types=["photo", "document", "video", "audio", "voice"])
def media_handler(m):
    bot.send_message(m.chat.id, "Картинки и файлы я пока не вижу. Опиши словами.")


@bot.message_handler(content_types=["sticker"])
def sticker_handler(m):
    bot.send_message(m.chat.id, "Стикеры не читаю, напиши текстом.")


@bot.message_handler(func=lambda m: bool(m.text) and not m.text.startswith("/"))
def on_text(m):
    uid = m.from_user.id
    text = m.text.strip()
    if not text:
        return

    mode = AWAIT.pop(uid, None)
    if mode == "callme":
        st = state(uid)
        st["callme"] = text[:40]
        save_state(uid, st)
        bot.send_message(m.chat.id, "Имя установлено.")
        return

    if mode == "char_name":
        name = text[:30] or "Персонаж"
        BUILD[uid] = {"name": name}
        bot.send_message(m.chat.id, "Выбери характер:", reply_markup=traits_kb())
        return

    st = state(uid)
    update_style(st, text)
    save_state(uid, st)

    ans, err = ask_ai(uid, text)
    if ans is None:
        if err == "limit":
            t = next_reset_msk_str()
            if t:
                bot.send_message(
                    m.chat.id,
                    f"Всё, брат, лимиты на сегодня выжаты. Вернусь {t}. Напиши позже, я отвечу.",
                )
            else:
                bot.send_message(
                    m.chat.id,
                    "Всё, брат, лимиты на сегодня выжаты. Напиши позже, я отвечу.",
                )
        elif err == "server":
            bot.send_message(
                m.chat.id,
                "Сервера провайдеров сейчас перегружены. Это временно — попробуй через минуту.",
            )
        else:
            bot.send_message(
                m.chat.id,
                "Связь отвалилась. Попробуй через минуту. Причину можно глянуть командой /debug.",
            )
        return

    if not ans:
        ans = "Хм."
    bot.send_message(m.chat.id, ans[:4096])


@app.route("/", methods=["GET"])
def home():
    return "MAHI68 is alive"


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
    setup_commands()
    set_webhook()
    port = int(os.getenv("PORT", 10000))
    app.run(host="0.0.0.0", port=port)

import asyncio
import logging
import os
import re
from pathlib import Path

try:
    import truststore
    truststore.inject_into_ssl()
except ImportError:
    pass

import httpx
from dotenv import load_dotenv
from telegram import BotCommand, InlineKeyboardButton, InlineKeyboardMarkup, KeyboardButton, ReplyKeyboardMarkup, Update
from telegram.constants import ChatAction
from telegram.ext import (
    Application,
    CallbackQueryHandler,
    CommandHandler,
    ContextTypes,
    MessageHandler,
    filters,
)

from menus import MENUS

load_dotenv()
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
logging.getLogger("httpx").setLevel(logging.WARNING)

INBOX_DIR = Path("inbox")
INBOX_DIR.mkdir(exist_ok=True)
INBOX_ROOT = INBOX_DIR.resolve()

BOT_TOKEN = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
if not BOT_TOKEN:
    raise SystemExit("TELEGRAM_BOT_TOKEN is not set.")


def _parse_allowed_user_ids(raw: str) -> set[int]:
    allowed: set[int] = set()
    for part in raw.split(","):
        part = part.strip()
        if not part:
            continue
        try:
            allowed.add(int(part))
        except ValueError as exc:
            raise SystemExit(f"ALLOWED_USER_IDS has a non-integer entry: {part!r}") from exc
    return allowed


ALLOWED_USER_IDS = _parse_allowed_user_ids(os.environ.get("ALLOWED_USER_IDS", ""))
if not ALLOWED_USER_IDS:
    raise SystemExit("ALLOWED_USER_IDS is empty; refusing to start with no allowlist.")

AGENT_BASE_URL = os.getenv("AGENT_BASE_URL", "http://127.0.0.1:7654").rstrip("/")
AGENT_TIMEOUT_S = float(os.getenv("AGENT_TIMEOUT_S", "180"))
MAX_TG_CHARS = 4000
AGENT_SEMAPHORE = asyncio.Semaphore(1)
_UNSAFE_NAME = re.compile(r'[<>:"/\\|?*\x00-\x1f]')
PREFIX_RE = re.compile(r"^\[tg:[^\]]+\]\s*Received from\s+\d+:\s*")
# Selected topic per session_id. Swap for Redis/DB if the process restarts often.
SESSION_CONTEXT: dict[str, str] = {}

BOTTOM_BAR = ReplyKeyboardMarkup(
    [[KeyboardButton("📚 Menu"), KeyboardButton("🔄 Reset Topic")]],
    resize_keyboard=True,
    is_persistent=True,
)


def is_allowed(update: Update) -> bool:
    user = update.effective_user
    return bool(user and user.id in ALLOWED_USER_IDS)


def clean_reply(text: str) -> str:
    return PREFIX_RE.sub("", text, count=1).strip()


def build_keyboard(menu_key: str) -> InlineKeyboardMarkup:
    menu = MENUS[menu_key]
    buttons = [
        [InlineKeyboardButton(label, callback_data=data) for label, data in row]
        for row in menu["rows"]
    ]
    return InlineKeyboardMarkup(buttons)


def with_session_context(session_id: str, text: str) -> str:
    tag = SESSION_CONTEXT.get(session_id)
    if not tag:
        return text
    return f"[{tag}] {text}"


def chunk_text(text: str, limit: int = MAX_TG_CHARS) -> list[str]:
    if len(text) <= limit:
        return [text]
    chunks: list[str] = []
    start = 0
    while start < len(text):
        end = min(start + limit, len(text))
        split_at = text.rfind("\n", start, end)
        if split_at <= start:
            split_at = end
            next_start = end
        else:
            next_start = split_at + 1
        piece = text[start:split_at]
        if piece:
            chunks.append(piece)
        if next_start <= start:
            next_start = start + 1
        start = next_start
    return chunks or ["(empty response)"]


def inbox_path(filename: str, unique_id: str) -> Path:
    """Save under inbox/ using only the base name. Telegram file names are not trusted."""
    name = _UNSAFE_NAME.sub("_", Path(filename).name).strip(" .") or "file.bin"
    unique = _UNSAFE_NAME.sub("_", unique_id).strip(" .") or "file"
    dest = (INBOX_DIR / f"{unique}_{name}").resolve()
    if dest.parent != INBOX_ROOT:
        dest = (INBOX_ROOT / f"{unique}.bin").resolve()
    return dest


async def _typing_loop(bot, chat_id: int, thread_id: int, stop: asyncio.Event) -> None:
    kwargs = {"message_thread_id": thread_id} if thread_id else {}
    while not stop.is_set():
        try:
            await bot.send_chat_action(chat_id=chat_id, action=ChatAction.TYPING, **kwargs)
        except Exception:
            logging.debug("Typing indicator failed", exc_info=True)
        try:
            await asyncio.wait_for(stop.wait(), timeout=4)
        except TimeoutError:
            continue


async def ask_agent(bot, chat_id: int, thread_id: int, payload: dict) -> str:
    async def call() -> str:
        async with AGENT_SEMAPHORE:
            async with httpx.AsyncClient(timeout=AGENT_TIMEOUT_S) as client:
                resp = await client.post(f"{AGENT_BASE_URL}/chat", json=payload)
                resp.raise_for_status()
                data = resp.json()
        if not isinstance(data, dict):
            return "(invalid response)"
        raw = data.get("reply")
        reply = clean_reply(raw if isinstance(raw, str) and raw.strip() else "(empty response)")
        return reply or "(empty response)"

    stop = asyncio.Event()
    typing_task = asyncio.create_task(_typing_loop(bot, chat_id, thread_id, stop))
    try:
        return await call()
    except httpx.TimeoutException:
        return "Local agent timed out."
    except httpx.ConnectError:
        return "Local agent is unreachable."
    except httpx.HTTPStatusError as exc:
        return f"Agent API error: HTTP {exc.response.status_code}"
    except httpx.HTTPError as exc:
        logging.exception("Agent request failed")
        return f"Agent API error: {exc}"
    except ValueError:
        logging.exception("Agent returned non-JSON")
        return "Agent API error: response was not JSON."
    finally:
        stop.set()
        await typing_task


async def send_reply(message, text: str) -> None:
    for part in chunk_text(text):
        await message.reply_text(part)


async def handle_file(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not is_allowed(update) or not update.message:
        return
    chat = update.effective_chat
    user = update.effective_user
    if chat is None or user is None:
        return

    message = update.message
    thread_id = message.message_thread_id or 0
    if message.document:
        tg_file = await message.document.get_file()
        original = message.document.file_name or f"{tg_file.file_unique_id}.bin"
    elif message.photo:
        tg_file = await message.photo[-1].get_file()
        original = f"{tg_file.file_unique_id}.jpg"
    else:
        return

    local_path = inbox_path(original, tg_file.file_unique_id)
    try:
        await tg_file.download_to_drive(custom_path=local_path)
    except Exception:
        logging.exception("Failed to download Telegram file")
        await message.reply_text("Could not save that file.")
        return

    caption = (message.caption or "").strip()
    session_id = f"tg:{chat.id}:{thread_id}"
    prompt = with_session_context(session_id, caption or f"Analyze this file: {local_path}")
    payload = {
        "session_id": session_id,
        "user_id": user.id,
        "message": prompt,
        "attachment_path": str(local_path),
    }
    reply = await ask_agent(context.bot, chat.id, thread_id, payload)
    await send_reply(message, reply)


async def start_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not is_allowed(update) or not update.message:
        return
    await update.message.reply_text(
        MENUS["root"]["title"],
        reply_markup=build_keyboard("root"),
    )
    await update.message.reply_text(
        "Use the buttons below or type your question.",
        reply_markup=BOTTOM_BAR,
    )


async def menu_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not is_allowed(update) or not update.message:
        return
    await update.message.reply_text(
        MENUS["root"]["title"],
        reply_markup=build_keyboard("root"),
    )


async def handle_callback(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    if not query or not is_allowed(update):
        return
    await query.answer()

    chat = update.effective_chat
    if chat is None:
        return
    thread_id = (query.message.message_thread_id if query.message else 0) or 0
    session_id = f"tg:{chat.id}:{thread_id}"
    data = query.data or ""

    if data.startswith("menu:"):
        key = data.split(":", 1)[1]
        if key in MENUS:
            await query.edit_message_text(
                MENUS[key]["title"],
                reply_markup=build_keyboard(key),
            )
        return

    if data == "mode:clear":
        SESSION_CONTEXT.pop(session_id, None)
        await query.edit_message_text(
            "Cleared active topic. Send any free text or open /menu.",
            reply_markup=build_keyboard("root"),
        )
        return

    if data.startswith("pick:"):
        parts = data.split(":", 2)
        if len(parts) != 3 or parts[1] not in MENUS:
            return
        _, subject, subtopic = parts
        context_tag = f"{subject} > {subtopic}"
        SESSION_CONTEXT[session_id] = context_tag
        await query.edit_message_text(
            f"Selected: *{context_tag}*\nType your question now, or tap below to switch.",
            parse_mode="Markdown",
            reply_markup=build_keyboard(subject),
        )


async def handle_message(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not is_allowed(update) or not update.message or not update.message.text:
        return
    chat = update.effective_chat
    user = update.effective_user
    if chat is None or user is None:
        return

    text = update.message.text.strip()
    if not text:
        return
    thread_id = update.message.message_thread_id or 0
    session_id = f"tg:{chat.id}:{thread_id}"
    if text == "📚 Menu":
        await menu_cmd(update, context)
        return
    if text == "🔄 Reset Topic":
        SESSION_CONTEXT.pop(session_id, None)
        await update.message.reply_text("Topic cleared. Type anything or tap Menu.")
        return
    payload = {
        "session_id": session_id,
        "user_id": user.id,
        "message": with_session_context(session_id, text),
    }
    reply = await ask_agent(context.bot, chat.id, thread_id, payload)
    await send_reply(update.message, reply)


async def post_init(app: Application) -> None:
    await app.bot.set_my_commands([
        BotCommand("menu", "Open topic menu"),
        BotCommand("start", "Restart and show menu"),
    ])


def main() -> None:
    app = (
        Application.builder()
        .token(BOT_TOKEN)
        .post_init(post_init)
        .connect_timeout(15.0)
        .read_timeout(30.0)
        .get_updates_connect_timeout(15.0)
        .get_updates_read_timeout(30.0)
        .build()
    )
    app.add_handler(MessageHandler(filters.Document.ALL | filters.PHOTO, handle_file))
    app.add_handler(CommandHandler("start", start_cmd))
    app.add_handler(CommandHandler("menu", menu_cmd))
    app.add_handler(CallbackQueryHandler(handle_callback))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, handle_message))
    logging.info("Starting polling; agent at %s", AGENT_BASE_URL)
    app.run_polling(drop_pending_updates=True, poll_interval=1.0, timeout=20)


if __name__ == "__main__":
    main()

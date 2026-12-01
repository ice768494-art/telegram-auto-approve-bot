
import asyncio
import logging
import os
import sqlite3
import sys
import html

from dotenv import load_dotenv
from aiogram import Bot, Dispatcher, Router, types
from aiogram.client.session.aiohttp import AiohttpSession
from aiogram.exceptions import (
    TelegramAPIError,
    TelegramBadRequest,
    TelegramRetryAfter,
)
from aiogram.filters import Command
from aiohttp import web


# ==============================
# LOGGING
# ==============================

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(levelname)s - %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
    handlers=[logging.StreamHandler(sys.stdout)]
)

logger = logging.getLogger("telegram_auto_approver")


# ==============================
# ENVIRONMENT VARIABLES
# ==============================

load_dotenv()

BOT_TOKEN = os.getenv("BOT_TOKEN")


WELCOME_MESSAGE = """
<b>Welcome To Our Channel ⚡</b>

Powered By : @AnimeNetworkTamil
"""

WELCOME_IMAGE = "https://imgyx.pages.dev/WnRUf"

AUTO_APPROVE_STR = os.getenv("AUTO_APPROVE", "true").lower()
AUTO_APPROVE = AUTO_APPROVE_STR in ("true", "1", "yes", "on")

ADMIN_ID_STR = os.getenv("ADMIN_ID")
ADMIN_ID = (
    int(ADMIN_ID_STR)
    if ADMIN_ID_STR and ADMIN_ID_STR.isdigit()
    else None
)

START_MESSAGE = """
<b>Hey {username} I am a Auto Acceptor who can approve request instantly. I can approve your channel or group join requests.😉</b>

<b>Powered By : @AnimeNetworkTamil</b>
"""

if not BOT_TOKEN or BOT_TOKEN == "your_bot_token_here":
    logger.error("BOT_TOKEN is not set.")
    sys.exit(1)


# ==============================
# SQLITE DATABASE
# ==============================

DB_FILE = "users.db"


def init_db():
    try:
        with sqlite3.connect(DB_FILE) as conn:
            conn.execute("""
                CREATE TABLE IF NOT EXISTS users (
                    user_id INTEGER PRIMARY KEY,
                    username TEXT,
                    full_name TEXT,
                    joined_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                )
            """)

            conn.execute("""
                CREATE TABLE IF NOT EXISTS pending_requests (
                    chat_id INTEGER NOT NULL,
                    user_id INTEGER NOT NULL,
                    chat_title TEXT,
                    requested_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    PRIMARY KEY (chat_id, user_id)
                )
            """)

        logger.info("Database initialized successfully.")

    except Exception as e:
        logger.critical(f"Failed to initialize database: {e}")
        sys.exit(1)


def add_user(user_id: int, username: str = None, full_name: str = None):
    try:
        with sqlite3.connect(DB_FILE) as conn:
            conn.execute(
                """
                INSERT OR IGNORE INTO users
                (user_id, username, full_name)
                VALUES (?, ?, ?)
                """,
                (user_id, username, full_name)
            )

    except Exception as e:
        logger.error(f"Error saving user {user_id}: {e}")


def get_all_users():
    try:
        with sqlite3.connect(DB_FILE) as conn:
            rows = conn.execute(
                "SELECT user_id FROM users"
            ).fetchall()

        return [row[0] for row in rows]

    except Exception as e:
        logger.error(f"Error fetching users: {e}")
        return []


def add_pending(chat_id: int, user_id: int, chat_title: str = None):
    try:
        with sqlite3.connect(DB_FILE) as conn:
            conn.execute(
                """
                INSERT OR REPLACE INTO pending_requests
                (chat_id, user_id, chat_title)
                VALUES (?, ?, ?)
                """,
                (chat_id, user_id, chat_title)
            )
    except Exception as e:
        logger.error(f"Error saving pending request {user_id}: {e}")


def remove_pending(chat_id: int, user_id: int):
    try:
        with sqlite3.connect(DB_FILE) as conn:
            conn.execute(
                "DELETE FROM pending_requests WHERE chat_id = ? AND user_id = ?",
                (chat_id, user_id)
            )
    except Exception as e:
        logger.error(f"Error removing pending request {user_id}: {e}")


def get_pending(chat_id: int = None):
    try:
        with sqlite3.connect(DB_FILE) as conn:
            if chat_id is None:
                rows = conn.execute(
                    "SELECT chat_id, user_id FROM pending_requests"
                ).fetchall()
            else:
                rows = conn.execute(
                    "SELECT chat_id, user_id FROM pending_requests WHERE chat_id = ?",
                    (chat_id,)
                ).fetchall()
        return rows
    except Exception as e:
        logger.error(f"Error fetching pending requests: {e}")
        return []


# ==============================
# MESSAGE FORMATTER
# ==============================

def format_message(template: str, user, chat=None) -> str:

    placeholders = {
        "{first_name}": html.escape(user.first_name or ""),
        "{last_name}": html.escape(user.last_name or ""),
        "{full_name}": html.escape(user.full_name or ""),
        "{username}": html.escape(
            f"@{user.username}" if user.username else user.first_name or "there"
        ),
        "{user_id}": str(user.id),
    }

    if chat:
        placeholders["{chat_title}"] = html.escape(chat.title or "")
        placeholders["{chat_id}"] = str(chat.id)

    for key, value in placeholders.items():
        template = template.replace(key, value)

    return template


# ==============================
# BOT INITIALIZATION
# ==============================

TELEGRAM_PROXY = os.getenv("TELEGRAM_PROXY")

if TELEGRAM_PROXY:
    logger.info("Using proxy configuration.")
    session = AiohttpSession(proxy=TELEGRAM_PROXY)
    bot = Bot(token=BOT_TOKEN, session=session)
else:
    bot = Bot(token=BOT_TOKEN)

dp = Dispatcher()
router = Router()


# ==============================
# START COMMAND
# ==============================

@router.message(Command("start"))
async def cmd_start(message: types.Message):

    user = message.from_user

    if not user:
        return

    add_user(user.id, user.username, user.full_name)

    await message.answer(
        format_message(START_MESSAGE, user),
        parse_mode="HTML"
    )


# ==============================
# JOIN REQUEST HANDLER
# ==============================


@router.chat_join_request()
async def handle_chat_join_request(request: types.ChatJoinRequest):
    user = request.from_user
    chat = request.chat

    add_user(user.id, user.username, user.full_name)

    user_name_info = user.full_name

    if user.username:
        user_name_info += f" (@{user.username})"

    logger.info(f"Join request received from {user_name_info}")

    # Remember the request until it is approved (used by /acceptold)
    add_pending(chat.id, user.id, chat.title)

    # Send welcome image
    try:
        pm_chat_id = getattr(request, "user_chat_id", user.id)

        await bot.send_photo(
            chat_id=pm_chat_id,
            photo=WELCOME_IMAGE,
            caption=format_message(WELCOME_MESSAGE, user, chat),
            parse_mode="HTML"
        )

        logger.info(f"Welcome image sent to {user_name_info}")

    except TelegramAPIError as e:
        logger.warning(f"Could not send welcome image: {e}")

    except Exception as e:
        logger.error(f"Welcome image error: {e}")

    # Approve join request
    if AUTO_APPROVE:
        try:
            await request.approve()
            remove_pending(chat.id, user.id)
            logger.info(f"Successfully approved {user_name_info}")

        except TelegramAPIError as e:
            logger.error(f"Approval failed: {e}")

        except Exception as e:
            logger.error(f"Unexpected approval error: {e}")

    else:
        logger.info("Auto-approval is disabled.")



# ==============================
# BROADCAST COMMAND
# ==============================

@router.message(Command("broadcast"))
async def cmd_broadcast(message: types.Message):

    # Check admin
    if not ADMIN_ID or message.from_user.id != ADMIN_ID:
        await message.answer(
            "⚠️ You are not authorized to use this command."
        )
        return

    # Check reply or text
    is_reply = message.reply_to_message is not None
    broadcast_msg = message.reply_to_message if is_reply else None

    broadcast_text = ""

    if not is_reply:
        parts = message.text.split(maxsplit=1)

        if len(parts) > 1:
            broadcast_text = parts[1]
        else:
            await message.answer(
                "Usage: /broadcast Your message\n"
                "Or reply to a message with /broadcast."
            )
            return

    # Get users
    users = get_all_users()

    if not users:
        await message.answer("No users found in database.")
        return

    status_message = await message.answer(
        f"⏳ Starting broadcast to {len(users)} users..."
    )

    success_count = 0
    fail_count = 0

    # Send broadcast
    for user_id in users:

        await asyncio.sleep(0.05)

        try:
            if is_reply:
                await bot.copy_message(
                    chat_id=user_id,
                    from_chat_id=message.chat.id,
                    message_id=broadcast_msg.message_id
                )
            else:
                await bot.send_message(
                    chat_id=user_id,
                    text=broadcast_text
                )

            success_count += 1

        except TelegramAPIError as e:
            logger.warning(
                f"Broadcast failed for {user_id}: {e}"
            )
            fail_count += 1

        except Exception as e:
            logger.error(
                f"Unexpected broadcast error for {user_id}: {e}"
            )
            fail_count += 1

    await status_message.edit_text(
        f"✅ Broadcast Completed!\n\n"
        f"👤 Total users: {len(users)}\n"
        f"✔️ Successful: {success_count}\n"
        f"❌ Failed: {fail_count}"
    )


# ==============================
# ACCEPT OLD PENDING REQUESTS COMMAND
# ==============================

# Telegram errors that mean the request no longer exists / is already handled
STALE_REQUEST_ERRORS = (
    "USER_ALREADY_PARTICIPANT",
    "HIDE_REQUESTER_MISSING",
    "USER_CHANNELS_TOO_MUCH",
    "PARTICIPANT_ID_INVALID",
)


@router.message(Command("acceptold"))
async def cmd_acceptold(message: types.Message):

    if not ADMIN_ID or not message.from_user or message.from_user.id != ADMIN_ID:
        await message.answer(
            "⚠️ You are not authorized to use this command."
        )
        return

    # Optional argument: /acceptold <chat_id>
    parts = (message.text or "").split(maxsplit=1)
    target_chat = None

    if len(parts) > 1:
        try:
            target_chat = int(parts[1].strip())
        except ValueError:
            await message.answer(
                "Usage: /acceptold\n"
                "Or: /acceptold -1001234567890 (approve one chat only)"
            )
            return

    pending = get_pending(target_chat)

    if not pending:
        await message.answer("✅ No pending requests found.")
        return

    status_message = await message.answer(
        f"⏳ Approving {len(pending)} pending requests..."
    )

    approved = 0
    failed = 0
    stale = 0

    for chat_id, user_id in pending:

        await asyncio.sleep(0.05)

        for attempt in range(3):
            try:
                await bot.approve_chat_join_request(
                    chat_id=chat_id,
                    user_id=user_id
                )
                remove_pending(chat_id, user_id)
                approved += 1
                break

            except TelegramRetryAfter as e:
                logger.warning(f"Flood limit hit, sleeping {e.retry_after}s")
                await asyncio.sleep(e.retry_after + 1)
                continue

            except TelegramBadRequest as e:
                if any(err in str(e) for err in STALE_REQUEST_ERRORS):
                    # Already approved/declined/left - drop it from the queue
                    remove_pending(chat_id, user_id)
                    stale += 1
                else:
                    logger.warning(
                        f"Approve failed for {user_id} in {chat_id}: {e}"
                    )
                    failed += 1
                break

            except TelegramAPIError as e:
                logger.warning(
                    f"Approve failed for {user_id} in {chat_id}: {e}"
                )
                failed += 1
                break

            except Exception as e:
                logger.error(
                    f"Unexpected error approving {user_id} in {chat_id}: {e}"
                )
                failed += 1
                break
        else:
            failed += 1  # all retries hit flood limit

    await status_message.edit_text(
        f"✅ Accept Old Completed!\n\n"
        f"📋 Total pending: {len(pending)}\n"
        f"✔️ Approved: {approved}\n"
        f"♻️ Already handled/expired: {stale}\n"
        f"❌ Failed: {failed}"
    )


# ==============================
# BOT LIFECYCLE
# ==============================

async def bot_lifecycle(app):

    init_db()

    dp.include_router(router)

    try:
        bot_user = await bot.get_me()

        logger.info("Bot initialized successfully!")
        logger.info(f"Username: @{bot_user.username}")
        logger.info(f"Name: {bot_user.first_name}")
        logger.info(f"Auto-Approve: {AUTO_APPROVE}")
        logger.info("Listening for join requests...")

    except TelegramAPIError as e:
        logger.critical(f"Telegram connection failed: {e}")
        raise

    polling_task = asyncio.create_task(
        dp.start_polling(
            bot,
            allowed_updates=dp.resolve_used_update_types(),
            skip_updates=True
        )
    )

    try:
        yield

    finally:
        logger.info("Shutting down bot polling...")

        await dp.stop_polling()

        if not polling_task.done():
            polling_task.cancel()

        try:
            await polling_task
        except asyncio.CancelledError:
            pass

        await bot.session.close()

        logger.info("Bot session closed.")


# ==============================
# WEB SERVER
# ==============================

async def handle_ping(request):
    return web.Response(text="Bot is running!")


app = web.Application()

app.router.add_get("/", handle_ping)
app.cleanup_ctx.append(bot_lifecycle)


# ==============================
# START APPLICATION
# ==============================

if __name__ == "__main__":

    PORT = int(os.getenv("PORT", "8080"))

    try:
        logger.info(f"Starting web server on port {PORT}...")

        web.run_app(
            app,
            host="0.0.0.0",
            port=PORT,
            access_log=None
        )

    except (KeyboardInterrupt, SystemExit):
        logger.info("Bot stopped.")

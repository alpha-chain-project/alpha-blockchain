"""Alpha Blockchain Telegram channel bot.

Public commands read the live alphacoin.network API. When AUTO_POST is on,
the channel keeps one pinned network status message and edits it whenever
height or supply changes. A welcome post is published once per setup id.

Setup:
    pip install python-telegram-bot
    set TG_BOT_TOKEN=...                     # from @BotFather
    set CHANNEL_ID=@alpha_blockchain_official
    python tools/alpha_tg_bot.py
"""

import json
import os
import urllib.error
import urllib.request
from datetime import datetime, time
from zoneinfo import ZoneInfo

try:
    from telegram import InputProfilePhotoStatic, Update
    from telegram.error import BadRequest
    from telegram.ext import Application, CommandHandler, ContextTypes, JobQueue
except ImportError:  # format helpers stay importable without the bot package
    InputProfilePhotoStatic = Update = object
    BadRequest = Exception
    Application = CommandHandler = ContextTypes = JobQueue = None

API = os.environ.get("ALPHA_API", "https://alphacoin.network").rstrip("/")
SITE = os.environ.get("ALPHA_SITE", "https://alphacoin.network").rstrip("/")
CHANNEL = os.environ.get("CHANNEL_ID", "@alpha_blockchain_official")
CHANNEL_URL = os.environ.get(
    "CHANNEL_URL", "https://t.me/alpha_blockchain_official")
ADMIN = int(os.environ.get("ADMIN_TG_ID", "0"))
AUTO_POST = os.environ.get("AUTO_POST", "1") != "0"
SETUP_ID = os.environ.get("CHANNEL_SETUP_ID", "2026-12-23-logo-welcome-live")
STATE = os.environ.get(
    "BOT_STATE",
    os.path.join(os.path.expanduser("~"), "alpha-data", "tg_channel_state.json"),
)
SUPPORT = os.environ.get("SUPPORT_CONTACT", "https://alphacoin.network/community.html")
LOGO = os.environ.get(
    "CHANNEL_LOGO",
    os.path.join(os.path.dirname(__file__), "..", "website", "assets", "icon-512.png"),
)
STATUS_INTERVAL = int(os.environ.get("STATUS_INTERVAL", "90"))
# Evening and Sunday morning India time, when readers are most likely to open the channel.
CHANNEL_TZ = ZoneInfo(os.environ.get("CHANNEL_TZ", "Asia/Kolkata"))
DIGEST_HOUR = int(os.environ.get("DIGEST_HOUR", "19"))
DIGEST_MINUTE = int(os.environ.get("DIGEST_MINUTE", "30"))
WEEKLY_HOUR = int(os.environ.get("WEEKLY_HOUR", "11"))
WEEKLY_MINUTE = int(os.environ.get("WEEKLY_MINUTE", "0"))


def api(path):
    try:
        with urllib.request.urlopen(f"{API}{path}", timeout=15) as r:
            return json.loads(r.read())
    except Exception as e:
        return {"error": str(e)}


def fmt_int(n):
    try:
        return f"{int(n):,}"
    except (TypeError, ValueError):
        return str(n)


def fmt_num(n, digits=2):
    try:
        return f"{float(n):,.{digits}f}"
    except (TypeError, ValueError):
        return str(n)


def fmt_hashrate(hps):
    try:
        v = float(hps)
    except (TypeError, ValueError):
        return str(hps)
    units = [("TH/s", 1e12), ("GH/s", 1e9), ("MH/s", 1e6), ("kH/s", 1e3)]
    for name, scale in units:
        if v >= scale:
            return f"{v / scale:.2f} {name}"
    return f"{v:.2f} H/s"


def load_state():
    try:
        with open(STATE, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}


def save_state(data):
    os.makedirs(os.path.dirname(STATE) or ".", exist_ok=True)
    tmp = STATE + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f)
    os.replace(tmp, STATE)


def network_snapshot():
    stats = api("/api/stats")
    if "error" in stats or stats.get("height") is None:
        return None
    pos = api("/api/pos")
    info = pos.get("info") if isinstance(pos, dict) else None
    return {"stats": stats, "pos": info or {}}


def stats_text(snap=None):
    snap = snap or network_snapshot()
    if not snap:
        return None
    s = snap["stats"]
    p = snap.get("pos") or {}
    height = s.get("height")
    finalized = p.get("finalized_tip_height")
    validators = p.get("validators")
    lines = [
        "Alpha Blockchain — mainnet status",
        "",
        f"Height: {fmt_int(height)}",
        f"Supply issued: {fmt_num(s.get('supply'), 0)} ALPHA",
        f"Hard cap: 21,000,000 ALPHA",
        f"Difficulty: {fmt_num(s.get('difficulty'), 2)}",
        f"Hashrate: {fmt_hashrate(s.get('hashrate'))}",
        f"Mempool: {fmt_int(s.get('mempool'))}",
        f"Peers: {fmt_int(s.get('connections'))}",
    ]
    if finalized is not None:
        lines.append(f"Finalized height: {fmt_int(finalized)}")
    if validators is not None:
        lines.append(f"Active validators: {fmt_int(validators)}")
    lines += [
        "",
        "This status updates from the public explorer.",
        f"Explorer: {SITE}/explorer.html",
        f"Wallet: {SITE}/wallet.html",
        f"Mining: {SITE}/mining.html",
        f"Community: {SITE}/community.html",
    ]
    return "\n".join(lines)


WELCOME_TEXT = (
    "Welcome to the official Alpha Blockchain channel.\n\n"
    "Mainnet is live. This channel publishes official announcements and a "
    "live network status that follows the public explorer: height, issued "
    "supply, and related chain figures.\n\n"
    f"Website: {SITE}\n"
    f"Explorer: {SITE}/explorer.html\n"
    f"Wallet: {SITE}/wallet.html\n"
    f"Mining: {SITE}/mining.html\n"
    f"Validators: {SITE}/validators.html\n"
    f"Whitepaper: {SITE}/whitepaper.html\n"
    f"Community: {SITE}/community.html\n\n"
    "Official admins never DM first and never ask for a seed phrase, "
    "private key, or wallet password."
)

CHANNEL_DESCRIPTION = (
    "Official Alpha Blockchain channel. Live mainnet status, a daily "
    "network note, and announcements. https://alphacoin.network"
)


def channel_now():
    return datetime.now(CHANNEL_TZ)


def digest_text(snap=None):
    snap = snap or network_snapshot()
    if not snap:
        return None
    s = snap["stats"]
    p = snap.get("pos") or {}
    lines = [
        "Alpha Blockchain — daily network note",
        "",
        f"Height: {fmt_int(s.get('height'))}",
        f"Supply issued: {fmt_num(s.get('supply'), 0)} ALPHA",
        "Hard cap: 21,000,000 ALPHA",
        f"Difficulty: {fmt_num(s.get('difficulty'), 2)}",
        f"Hashrate: {fmt_hashrate(s.get('hashrate'))}",
        f"Mempool: {fmt_int(s.get('mempool'))}",
    ]
    if p.get("validators") is not None:
        lines.append(f"Active validators: {fmt_int(p.get('validators'))}")
    if p.get("finalized_tip_height") is not None:
        lines.append(f"Finalized height: {fmt_int(p.get('finalized_tip_height'))}")
    lines += [
        "",
        "The pinned status follows the public explorer through the day.",
        f"Explorer: {SITE}/explorer.html",
        f"Mining: {SITE}/mining.html",
        f"Validators: {SITE}/validators.html",
        f"Community: {SITE}/community.html",
    ]
    return "\n".join(lines)


WEEKLY_GUIDES = (
    (
        "mining",
        "Weekly guide — mining\n\n"
        "The network is young, and mining is open on the device you already have.\n\n"
        "Browser mining needs no install. Paste your alpha1 address and leave the tab open.\n"
        f"{SITE}/mining.html\n\n"
        "The Android app mines for 24 hours after one tap. iPhone uses browser mining.\n"
        f"{SITE}/downloads.html\n\n"
        "A desktop node can mine on the CPU, and on the GPU when the hash matches the node. "
        "Solo mining pays the block reward to your address.\n\n"
        "Create a wallet first and write the 12 words on paper. "
        "Coinbase rewards become spendable after 100 blocks.\n"
        f"Wallet: {SITE}/wallet.html",
    ),
    (
        "validators",
        "Weekly guide — validators\n\n"
        "A validator locks at least 100 ALPHA on its own node and signs checkpoints. "
        "The website wallet is not the validator key.\n\n"
        "The setup wizard asks for at least 105 ALPHA so the bond and the fee are covered. "
        "After 100 confirmations it bonds 100 ALPHA and binds the post-quantum key. "
        "The setup lock is 1000 blocks.\n\n"
        "From height 210240, each block pays 5% of the subsidy and 20% of the fees "
        "into the validator pool. That pool comes from the same 21 million supply. "
        "A vote earns a pro-rata share. Delegators keep 80% of the rewards from their delegated weight.\n\n"
        "Keep the node online. An offline validator misses rewards. "
        "Signing two different checkpoints at the same height can slash the bond.\n"
        f"Guide: {SITE}/validators.html\n"
        f"Downloads: {SITE}/downloads.html",
    ),
    (
        "wallet",
        "Weekly guide — wallet safety\n\n"
        "Create the wallet on the official site or in the official Android app. "
        "Write the 12 words on paper. Anyone with those words can spend the coins.\n\n"
        "Official staff never DM first and never ask for a seed phrase, private key, "
        "or wallet password.\n\n"
        f"Wallet: {SITE}/wallet.html\n"
        f"Security: {SITE}/security.html\n"
        f"Community: {SITE}/community.html",
    ),
    (
        "node",
        "Weekly guide — run a node\n\n"
        "A node verifies the chain for itself. Mining is optional. "
        "Leave the node window open if you want it to stay online.\n\n"
        "The Windows and Linux bundles start with a double-click. "
        "The first run downloads a chain snapshot, then the node follows the public network.\n\n"
        f"Downloads: {SITE}/downloads.html\n"
        f"Explorer: {SITE}/explorer.html\n"
        f"Validators: {SITE}/validators.html",
    ),
)


def weekly_guide_text(when=None):
    when = when or channel_now()
    index = when.isocalendar().week % len(WEEKLY_GUIDES)
    return WEEKLY_GUIDES[index][1]


async def start(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        "Alpha Blockchain\n\n"
        "Mainnet is live. I read the public explorer API.\n\n"
        "/stats — current network snapshot\n"
        "/blocks — latest blocks\n"
        "/balance <address> — ALPHA balance\n"
        "/wallet — wallet page\n"
        "/mining — mining guide\n"
        "/support — official links\n"
        "/help — all commands"
    )


async def help_cmd(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        "Commands:\n"
        "/stats — live network snapshot\n"
        "/blocks — latest blocks\n"
        "/balance <address> — ALPHA balance\n"
        "/wallet — open the web wallet\n"
        "/mining — mining guide\n"
        "/support — official links\n"
        "/start — welcome"
    )


async def stats(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    text = stats_text()
    await update.message.reply_text(text or "Explorer API is unavailable. Try later.")


async def balance(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    if not ctx.args:
        await update.message.reply_text("Usage: /balance <address>")
        return
    addr = ctx.args[0].strip()
    data = api(f"/api/address/{addr}")
    if "error" in data or data.get("balance") is None:
        await update.message.reply_text("Address not found or explorer error.")
        return
    await update.message.reply_text(
        f"{addr}\n\nBalance: {data['balance']} ALPHA"
    )


async def blocks(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    data = api("/api/blocks?n=3")
    rows = data if isinstance(data, list) else data.get("blocks") if isinstance(data, dict) else None
    if not rows:
        await update.message.reply_text("No block data.")
        return
    lines = ["Latest blocks:", ""]
    for x in rows[:3]:
        h = x.get("hash") or ""
        lines.append(f"#{x.get('height')}  {h[:16]}…")
    lines += ["", f"{SITE}/explorer.html"]
    await update.message.reply_text("\n".join(lines))


async def wallet(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        "Alpha Web Wallet\n"
        f"{SITE}/wallet.html\n\n"
        "Keys stay in your browser. Never share a seed phrase or password."
    )


async def mining(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        "Mining guide\n"
        f"{SITE}/mining.html\n\n"
        "Browser miner:\n"
        f"{SITE}/mine.html"
    )


async def support(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        "Official links\n\n"
        f"Channel: {CHANNEL_URL}\n"
        f"Community: {SITE}/community.html\n"
        f"Contact: {SITE}/contact.html\n"
        f"Security: {SITE}/security.html\n\n"
        "Admins never DM first and never ask for keys.\n"
        f"{SUPPORT}"
    )


async def _edit_or_send_status(bot, text, state):
    msg_id = state.get("status_message_id")
    if msg_id:
        try:
            await bot.edit_message_text(
                chat_id=CHANNEL,
                message_id=msg_id,
                text=text,
                disable_web_page_preview=True,
            )
            return msg_id
        except BadRequest as e:
            if "not modified" in str(e).lower():
                return msg_id
    sent = await bot.send_message(
        chat_id=CHANNEL, text=text, disable_web_page_preview=True)
    try:
        await bot.pin_chat_message(
            chat_id=CHANNEL, message_id=sent.message_id,
            disable_notification=True)
    except Exception as e:
        print("pin skipped:", e)
    return sent.message_id


async def refresh_status(bot, force=False):
    if not CHANNEL or not AUTO_POST:
        return
    snap = network_snapshot()
    text = stats_text(snap)
    if not snap or not text:
        return
    height = snap["stats"].get("height")
    supply = snap["stats"].get("supply")
    state = load_state()
    if (not force
            and state.get("last_height") == height
            and state.get("last_supply") == supply
            and state.get("status_message_id")):
        return
    msg_id = await _edit_or_send_status(bot, text, state)
    state["status_message_id"] = msg_id
    state["last_height"] = height
    state["last_supply"] = supply
    save_state(state)


async def channel_stats(ctx: ContextTypes.DEFAULT_TYPE):
    """Edit the pinned status when height or supply has moved."""
    await refresh_status(ctx.bot)


async def publish_once(bot, text, state_key):
    """Send one scheduled channel post and remember that it already went out."""
    if not CHANNEL or not AUTO_POST or not text:
        return False
    state = load_state()
    stamp = channel_now().date().isoformat()
    if state_key == "last_weekly_key":
        stamp = "{0}-W{1:02d}".format(*channel_now().isocalendar()[:2])
    if state.get(state_key) == stamp:
        return False
    await bot.send_message(
        chat_id=CHANNEL, text=text, disable_web_page_preview=True)
    state[state_key] = stamp
    save_state(state)
    return True


async def daily_digest(ctx: ContextTypes.DEFAULT_TYPE):
    """One evening network note. The pinned status stays the live figure."""
    await publish_once(ctx.bot, digest_text(), "last_digest_date")


async def weekly_guide(ctx: ContextTypes.DEFAULT_TYPE):
    """One Sunday guide, rotating through mining, validators, wallet, and node."""
    await publish_once(ctx.bot, weekly_guide_text(), "last_weekly_key")


async def setup_channel(app):
    """One-time professional setup: logo, description, welcome, live status."""
    if not CHANNEL:
        return
    bot = app.bot
    state = load_state()
    if state.get("setup_id") == SETUP_ID:
        if AUTO_POST:
            await refresh_status(bot, force=True)
        return

    if os.path.isfile(LOGO):
        try:
            with open(LOGO, "rb") as photo:
                await bot.set_chat_photo(chat_id=CHANNEL, photo=photo)
            print("channel photo updated")
        except Exception as e:
            print("channel photo failed:", e)
        try:
            with open(LOGO, "rb") as photo:
                await bot.set_my_profile_photo(
                    photo=InputProfilePhotoStatic(photo=photo))
            print("bot photo updated")
        except Exception as e:
            print("bot photo skipped:", e)

    try:
        await bot.set_chat_description(
            chat_id=CHANNEL, description=CHANNEL_DESCRIPTION)
    except Exception as e:
        print("channel description skipped:", e)
    try:
        await bot.set_my_description(
            "Official Alpha Blockchain bot. Live mainnet stats and official links.")
        await bot.set_my_short_description(
            "Alpha Blockchain mainnet stats and official links.")
    except Exception as e:
        print("bot description skipped:", e)

    welcome = await bot.send_message(
        chat_id=CHANNEL, text=WELCOME_TEXT, disable_web_page_preview=True)
    state["welcome_message_id"] = welcome.message_id
    await refresh_status(bot, force=True)
    state = load_state()
    state["setup_id"] = SETUP_ID
    state["welcome_message_id"] = welcome.message_id
    save_state(state)
    print("channel welcome posted")


async def announce(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    if ADMIN and update.effective_user.id != ADMIN:
        return
    msg = " ".join(ctx.args) if ctx.args else ""
    if not msg:
        await update.message.reply_text("Usage: /announce <message>")
        return
    if not CHANNEL:
        await update.message.reply_text("CHANNEL_ID not set")
        return
    await ctx.bot.send_message(chat_id=CHANNEL, text=msg, disable_web_page_preview=True)
    await update.message.reply_text("Posted to channel.")


async def post_init(app: Application):
    await setup_channel(app)


def main():
    if Application is None:
        raise SystemExit("python-telegram-bot is required: pip install python-telegram-bot")
    token = os.environ["TG_BOT_TOKEN"]
    app = (
        Application.builder()
        .token(token)
        .job_queue(JobQueue())
        .post_init(post_init)
        .build()
    )
    for cmd, fn in [
        ("start", start),
        ("help", help_cmd),
        ("stats", stats),
        ("balance", balance),
        ("blocks", blocks),
        ("wallet", wallet),
        ("mining", mining),
        ("support", support),
        ("announce", announce),
    ]:
        app.add_handler(CommandHandler(cmd, fn))
    if CHANNEL and AUTO_POST:
        app.job_queue.run_repeating(
            channel_stats, interval=STATUS_INTERVAL, first=STATUS_INTERVAL)
        # Daily channel note is posted by tools/telegram_autopost.py via cron.
        app.job_queue.run_daily(
            weekly_guide,
            time=time(WEEKLY_HOUR, WEEKLY_MINUTE, tzinfo=CHANNEL_TZ),
            days=(0,),
        )
    print("Alpha bot running… channel:", CHANNEL or "(none)",
          "auto_post:", AUTO_POST,
          "digest:", f"{DIGEST_HOUR:02d}:{DIGEST_MINUTE:02d}",
          "weekly: Sun", f"{WEEKLY_HOUR:02d}:{WEEKLY_MINUTE:02d}",
          str(CHANNEL_TZ))
    app.run_polling()


if __name__ == "__main__":
    main()

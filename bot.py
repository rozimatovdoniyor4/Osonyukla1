"""
Telegram Media Downloader Bot
Instagram, YouTube, TikTok, Snapchat, Pinterest'dan video/rasm/audio yuklab beruvchi bot.

Ishga tushirish:
    pip install -r requirements.txt
    .env faylga BOT_TOKEN qo'shing
    python bot.py
"""

import asyncio
import logging
import os
import re
import time
import urllib.parse
import uuid
from pathlib import Path

from aiogram import Bot, Dispatcher, F
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from aiogram.filters import Command, CommandStart
from aiogram.types import (
    CallbackQuery,
    FSInputFile,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    Message,
)
from dotenv import load_dotenv
import imageio_ffmpeg
import yt_dlp

# ---------------------------------------------------------------------------
# Sozlamalar
# ---------------------------------------------------------------------------
load_dotenv()

BOT_TOKEN = os.getenv("BOT_TOKEN")
if not BOT_TOKEN:
    raise SystemExit("BOT_TOKEN topilmadi! .env faylga BOT_TOKEN=... qo'shing (.env.example ga qarang).")

DOWNLOAD_DIR = Path(__file__).parent / "downloads"
DOWNLOAD_DIR.mkdir(exist_ok=True)

# imageio-ffmpeg o'zi bilan ffmpeg binary faylini olib keladi — shu sababli
# serverda ffmpeg alohida o'rnatilishiga hojat qolmaydi
FFMPEG_PATH = imageio_ffmpeg.get_ffmpeg_exe()

MAX_FILE_SIZE = 50 * 1024 * 1024        # Telegram Bot API limiti ~50MB
MAX_CONCURRENT_DOWNLOADS = 3             # bir vaqtda nechta yuklash borsin (tezlik/barqarorlik balansi)
DOWNLOAD_TIMEOUT = 90                    # sekund
PENDING_TTL = 15 * 60                    # link tanlovi necha soniya "eslab qolinadi"

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(levelname)s - %(message)s",
)
logger = logging.getLogger("media-bot")

bot = Bot(token=BOT_TOKEN, default=DefaultBotProperties(parse_mode=ParseMode.HTML))
dp = Dispatcher()

# Bir vaqtda ortiqcha yuklashlarni cheklab, botni tez va barqaror ushlab turadi
download_semaphore = asyncio.Semaphore(MAX_CONCURRENT_DOWNLOADS)

# Callback tugmalar uchun URL'larni vaqtincha saqlash (callback_data uzunligi cheklangani sabab)
# {short_id: (url, timestamp)}
pending_urls: dict[str, tuple[str, float]] = {}

# ---------------------------------------------------------------------------
# Platformalarni aniqlash
# ---------------------------------------------------------------------------
URL_PATTERNS = {
    "Instagram": re.compile(r"(https?://)?(www\.)?instagram\.com/\S+", re.I),
    "YouTube": re.compile(r"(https?://)?(www\.)?(youtube\.com|youtu\.be)/\S+", re.I),
    "TikTok": re.compile(r"(https?://)?(www\.)?(vm\.|vt\.)?tiktok\.com/\S+", re.I),
    "Snapchat": re.compile(r"(https?://)?(www\.)?snapchat\.com/\S+", re.I),
    "Pinterest": re.compile(r"(https?://)?(www\.)?(pin\.it|pinterest\.com)/\S+", re.I),
}
GENERIC_URL_RE = re.compile(r"https?://\S+")


def detect_platform(text: str) -> str | None:
    for name, pattern in URL_PATTERNS.items():
        if pattern.search(text):
            return name
    return None


def extract_url(text: str) -> str | None:
    match = GENERIC_URL_RE.search(text)
    return match.group(0) if match else None


def _cleanup_pending() -> None:
    now = time.time()
    expired = [k for k, (_, ts) in pending_urls.items() if now - ts > PENDING_TTL]
    for k in expired:
        pending_urls.pop(k, None)


# ---------------------------------------------------------------------------
# yt-dlp bilan yuklab olish (bloklovchi kod — executor'da ishlaydi)
# ---------------------------------------------------------------------------
def _blocking_download_video(url: str, out_template: str) -> str:
    ydl_opts = {
        "outtmpl": out_template,
        "format": "best[filesize<50M]/best",
        "noplaylist": True,
        "quiet": True,
        "no_warnings": True,
        "merge_output_format": "mp4",
        "retries": 3,
        "socket_timeout": 30,
        "ffmpeg_location": FFMPEG_PATH,
        # Agar login talab qiladigan (private) postlar bo'lsa, cookies fayl qo'shish mumkin:
        # "cookiefile": "cookies.txt",
    }
    with yt_dlp.YoutubeDL(ydl_opts) as ydl:
        info = ydl.extract_info(url, download=True)
        return ydl.prepare_filename(info)


def _blocking_download_audio(url: str, out_template: str) -> tuple[str, dict]:
    """Videodan faqat ovoz qismini (MP3) ajratib oladi. ffmpeg talab qilinadi."""
    ydl_opts = {
        "outtmpl": out_template,
        "format": "bestaudio/best",
        "noplaylist": True,
        "quiet": True,
        "no_warnings": True,
        "retries": 3,
        "socket_timeout": 30,
        "ffmpeg_location": FFMPEG_PATH,
        "postprocessors": [
            {
                "key": "FFmpegExtractAudio",
                "preferredcodec": "mp3",
                "preferredquality": "192",
            }
        ],
    }
    with yt_dlp.YoutubeDL(ydl_opts) as ydl:
        info = ydl.extract_info(url, download=True)
        filename = ydl.prepare_filename(info)
        # Postprocessor kengaytmani .mp3 ga o'zgartiradi
        filename = str(Path(filename).with_suffix(".mp3"))
        return filename, info


async def download_video(url: str) -> Path:
    loop = asyncio.get_running_loop()
    uid = uuid.uuid4().hex[:10]
    out_template = str(DOWNLOAD_DIR / f"{uid}.%(ext)s")

    filename_str = await asyncio.wait_for(
        loop.run_in_executor(None, _blocking_download_video, url, out_template),
        timeout=DOWNLOAD_TIMEOUT,
    )
    file_path = Path(filename_str)

    if not file_path.exists():
        candidates = list(DOWNLOAD_DIR.glob(f"{uid}.*"))
        if candidates:
            file_path = candidates[0]
        else:
            raise FileNotFoundError("Yuklab olingan fayl diskda topilmadi")

    return file_path


async def download_audio(url: str) -> tuple[Path, dict]:
    loop = asyncio.get_running_loop()
    uid = uuid.uuid4().hex[:10]
    out_template = str(DOWNLOAD_DIR / f"{uid}.%(ext)s")

    filename_str, info = await asyncio.wait_for(
        loop.run_in_executor(None, _blocking_download_audio, url, out_template),
        timeout=DOWNLOAD_TIMEOUT,
    )
    file_path = Path(filename_str)

    if not file_path.exists():
        candidates = list(DOWNLOAD_DIR.glob(f"{uid}.*"))
        if candidates:
            file_path = candidates[0]
        else:
            raise FileNotFoundError("Yuklab olingan audio fayl diskda topilmadi")

    return file_path, info


def build_lyrics_search_url(info: dict) -> str | None:
    """Video sarlavhasi/ijrochisidan Genius qidiruv havolasini quradi (matnni o'zi ko'chirmaydi)."""
    title = (info.get("track") or info.get("title") or "").strip()
    artist = (info.get("artist") or info.get("uploader") or "").strip()
    if not title:
        return None
    query = f"{artist} {title}".strip()
    return "https://genius.com/search?" + urllib.parse.urlencode({"q": query})


# ---------------------------------------------------------------------------
# Handlerlar
# ---------------------------------------------------------------------------
@dp.message(CommandStart())
async def cmd_start(message: Message):
    await message.answer(
        "Salom! 👋\n\n"
        "Menga <b>Instagram, YouTube, TikTok, Snapchat</b> yoki <b>Pinterest</b> "
        "havolasini yuboring — video, rasm yoki qo'shiqni (MP3) yuklab beraman.\n\n"
        "Shunchaki linkni tashlang, qolganini o'zim bajaraman 🚀\n"
        "Buyruqlar: /help"
    )


@dp.message(Command("help"))
async def cmd_help(message: Message):
    await message.answer(
        "📌 <b>Qo'llab-quvvatlanadigan platformalar:</b>\n"
        "• Instagram — post / reels\n"
        "• YouTube — video / shorts\n"
        "• TikTok\n"
        "• Snapchat — ochiq (public) spotlight havolalar\n"
        "• Pinterest — pin'lar\n\n"
        "🎬 Video yoki 🎵 faqat audio (MP3) tarzida yuklab olishingiz mumkin.\n\n"
        "⚠️ Fayl hajmi 50MB dan katta bo'lsa, Telegram bot API orqali yuborib bo'lmaydi.\n"
        "⚠️ Maxfiy (private) akkauntlar/postlar yuklanmaydi.\n"
        "⚠️ Qo'shiq matnini (lyrics) botimiz ko'chirib bermaydi — mualliflik huquqi sababli "
        "faqat qidiruv havolasini beradi."
    )


@dp.message(F.text)
async def handle_message(message: Message):
    text = message.text.strip()
    url = extract_url(text)

    if not url:
        await message.answer("Iltimos, to'g'ri havola (link) yuboring 🔗")
        return

    _cleanup_pending()
    platform = detect_platform(url) or "Noma'lum platforma"

    short_id = uuid.uuid4().hex[:12]
    pending_urls[short_id] = (url, time.time())

    keyboard = InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(text="🎬 Video", callback_data=f"dl:video:{short_id}"),
                InlineKeyboardButton(text="🎵 Audio (MP3)", callback_data=f"dl:audio:{short_id}"),
            ]
        ]
    )
    await message.answer(
        f"📥 {platform} havolasi aniqlandi. Nima tarzda yuklab beray?",
        reply_markup=keyboard,
    )


@dp.callback_query(F.data.startswith("dl:"))
async def handle_download_choice(callback: CallbackQuery):
    await callback.answer()  # Telegram'dagi "yuklanmoqda" spinnerini yopish

    parts = callback.data.split(":", 2)
    if len(parts) != 3:
        await callback.message.edit_text("❌ Noto'g'ri so'rov.")
        return

    _, mode, short_id = parts
    entry = pending_urls.pop(short_id, None)

    if entry is None:
        await callback.message.edit_text(
            "⌛ Havola muddati tugagan, iltimos linkni qaytadan yuboring."
        )
        return

    url, _ = entry
    platform = detect_platform(url) or "Noma'lum platforma"
    await callback.message.edit_text(f"⏳ {platform} dan yuklanmoqda...")

    file_path: Path | None = None
    try:
        async with download_semaphore:
            start = time.monotonic()

            if mode == "audio":
                file_path, info = await download_audio(url)
            else:
                file_path = await download_video(url)
                info = {}

            elapsed = time.monotonic() - start

        size = file_path.stat().st_size
        if size > MAX_FILE_SIZE:
            await callback.message.edit_text(
                "⚠️ Fayl hajmi 50MB dan katta, Telegram bot API orqali yuborib bo'lmadi."
            )
            return

        input_file = FSInputFile(file_path)
        ext = file_path.suffix.lower()
        caption = f"✅ {platform} | {elapsed:.1f}s"

        if mode == "audio":
            title = info.get("track") or info.get("title") or "Noma'lum"
            artist = info.get("artist") or info.get("uploader") or ""
            caption = f"🎵 {artist} — {title}\n{caption}"

            await callback.message.answer_audio(
                input_file, caption=caption, title=title, performer=artist or None
            )

            lyrics_url = build_lyrics_search_url(info)
            if lyrics_url:
                lyrics_kb = InlineKeyboardMarkup(
                    inline_keyboard=[
                        [InlineKeyboardButton(text="🔍 Qo'shiq matnini qidirish", url=lyrics_url)]
                    ]
                )
                await callback.message.answer(
                    "Qo'shiq matnini (lyrics) ko'rish uchun:",
                    reply_markup=lyrics_kb,
                )

        elif ext in (".jpg", ".jpeg", ".png", ".webp"):
            await callback.message.answer_photo(input_file, caption=caption)
        elif ext in (".mp4", ".mov", ".webm", ".mkv"):
            await callback.message.answer_video(input_file, caption=caption)
        else:
            await callback.message.answer_document(input_file, caption=caption)

        await callback.message.delete()

    except asyncio.TimeoutError:
        await callback.message.edit_text("⌛ Yuklash juda uzoq davom etdi, qayta urinib ko'ring.")
    except yt_dlp.utils.DownloadError as e:
        logger.warning("Download error: %s", e)
        await callback.message.edit_text(
            "❌ Yuklab bo'lmadi. Havola noto'g'ri, kontent o'chirilgan yoki maxfiy bo'lishi mumkin."
        )
    except Exception as e:
        logger.exception("Kutilmagan xatolik")
        await callback.message.edit_text(f"❌ Xatolik yuz berdi: {e}")
    finally:
        if file_path and file_path.exists():
            try:
                file_path.unlink()
            except OSError:
                pass


# ---------------------------------------------------------------------------
async def main():
    logger.info("Bot ishga tushdi...")
    await bot.delete_webhook(drop_pending_updates=True)
    await dp.start_polling(bot)


if __name__ == "__main__":
    asyncio.run(main())
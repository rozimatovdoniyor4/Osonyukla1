# Telegram Media Downloader Bot

Instagram, YouTube, TikTok, Snapchat va Pinterest'dan video/rasm yuklab beruvchi tezkor Telegram bot.

## Texnologiyalar
- **aiogram 3** — to'liq asinxron (async) Telegram bot freymvork, shu sababli bot bir vaqtda ko'p foydalanuvchini bloklanmasdan xizmat qiladi.
- **yt-dlp** — YouTube, TikTok, Instagram, Pinterest va (public) Snapchat postlarini yuklab oladigan kutubxona.

## O'rnatish (VS Code'da)

1. Loyihani oching va terminalda virtual muhit yarating:
   ```bash
   python -m venv venv
   # Windows:
   venv\Scripts\activate
   # macOS/Linux:
   source venv/bin/activate
   ```

2. Kutubxonalarni o'rnating:
   ```bash
   pip install -r requirements.txt
   ```

3. `.env.example` faylini `.env` deb nomlang va o'z bot tokeningizni kiriting
   (tokenni @BotFather orqali olasiz):
   ```
   BOT_TOKEN=123456789:AAExampleTokenHere
   ```

4. Botni ishga tushiring:
   ```bash
   python bot.py
   ```

5. Telegramda botingizga istalgan Instagram/YouTube/TikTok/Snapchat/Pinterest
   havolasini yuboring — bot avtomatik yuklab, sizga qaytarib beradi.

## Tezlik va barqarorlik bo'yicha eslatmalar

- `MAX_CONCURRENT_DOWNLOADS` (bot.py ichida) — bir vaqtda nechta yuklash
  parallel ishlashini belgilaydi. Serveringiz kuchliroq bo'lsa, bu sonni
  oshirishingiz mumkin.
- Telegram Bot API orqali fayl yuborish limiti **50MB**. Undan katta
  fayllar uchun botingizni "local Bot API server" bilan ishlatish kerak
  bo'ladi (2GB gacha ruxsat beradi) — bu murakkabroq sozlash talab qiladi.
- Maxfiy (private) akkauntlar yoki login talab qiladigan kontent uchun
  `bot.py` ichidagi `cookiefile` qatorini yoqib, cookies fayl qo'shishingiz
  mumkin.
- Snapchat'da faqat ochiq (public) Spotlight havolalar ishlaydi.

## Muhim eslatma

Botni faqat qonuniy va shaxsiy maqsadlarda, mualliflik huquqlariga rioya
qilgan holda ishlating. Ba'zi platformalar o'z kontentini yuklashni
taqiqlaydi — bu holatlarda botdan ehtiyotkorlik bilan foydalaning.

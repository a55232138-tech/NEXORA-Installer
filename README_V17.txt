NEXORA SELF V17 - Supabase License + Worker bundle

- نسخه V17 بر پایه فایل آپلودشده ساخته شده است.
- لایسنس از طریق RPCهای redeem_nexora_license و check_nexora_device بررسی می‌شود.
- کد خام لایسنس ذخیره نمی‌شود؛ فقط هش کد و شناسه تصادفی نصب ذخیره می‌شود.
- lifetime با expires_at=NULL پشتیبانی می‌شود.
- برای بررسی اعتبار در هر اجرا اینترنت لازم است.
- Worker: bash worker.sh on | off | status | log
- FFmpeg برای تبدیل ویدیو مسیج، هنگام نصب/اجرا/آپدیت خودکار نصب و بررسی می‌شود.
- اگر Worker آماده نشد: bash worker.sh log را اجرا کن؛ مهلت آماده‌سازی تا ۱۲۰ ثانیه است.
- برای ماندگاری Worker در اندروید، محدودیت باتری Termux را روی Unrestricted/بدون محدودیت بگذار و اجازه اجرای پس‌زمینه بده. در صورت نصب Termux:API و بسته termux-api، Worker هنگام روشن‌شدن Wake Lock را فعال می‌کند.
- اجرای نخست: bash start.sh در ترمینال تعاملی.
- آپدیت از config، داده‌ها، license، شناسه دستگاه و session پشتیبان می‌گیرد.
- UNIFIED_SPAM_HANDLER بایت‌به‌بایت حفظ شده است.
- URL و دستور تک‌خطی نصب قبلی حفظ شده‌اند.

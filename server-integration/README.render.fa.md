# راه‌اندازی حاج‌علی روی Render (نسخهٔ رایگان آزمایشی)

این راهنما مخصوص شاخهٔ `hajali-voice-upgrade` و سرویس Web Service روی Render است. فایل‌های مخصوص Fly.io تغییر نکرده‌اند.

## تنظیمات سرویس Render

| گزینه | مقدار |
|---|---|
| Name | `hajali-xiaozhi-voice` |
| Language | Docker |
| Branch | `hajali-voice-upgrade` |
| Region | Frankfurt (EU Central) |
| Root Directory | خالی |
| Dockerfile Path | `server-integration/Dockerfile.render` |
| Instance Type | Free |

در بخش Advanced، مقدار **Health Check Path** را `/health` قرار بده.

## متغیرهای محیطی

در بخش Environment Variables این موارد را اضافه کن. مقادیر رمزها را خودت بساز؛ آن‌ها را در GitHub یا چت قرار نده.

| Key | Value |
|---|---|
| `GEMINI_API_KEY` | کلید API از Google AI Studio |
| `ADMIN_PASSWORD` | یک رمز عبور قوی و اختصاصی برای داشبورد |
| `CLIENT_AUTH_TOKEN` | یک رشتهٔ تصادفی طولانی و غیرقابل حدس |
| `HOST` | `0.0.0.0` |
| `PORT` | `10000` |
| `LLM_BACKEND` | `gemini` |
| `GEMINI_MODEL` | `gemini-3.8-live` |
| `GEMINI_VOICE` | `Charon` |

سه متغیر اول اجباری‌اند. اسامی `ADMIN_PASSWORD` و `CLIENT_AUTH_TOKEN` دقیقاً مطابق کد سرور هستند؛ از نام‌های مشابه با پیشوند `HAJALI_` استفاده نکن.

## محدودیت مهم نسخهٔ رایگان

این نسخه برای آزمایش اولیه است، نه سرویس دائمی و قابل اتکای خانه:

- Render Free پس از ۱۵ دقیقه بدون ترافیک ورودی سرویس را متوقف می‌کند؛ اتصال بعدی ممکن است حدود یک دقیقه برای راه‌اندازی مجدد زمان ببرد.
- فایل‌سیستم Render Free موقتی است. با توقف، restart یا deploy، فایل‌های `devices.json` و `mcp_devices.json` ممکن است از بین بروند؛ در نتیجه تأیید دستگاه XiaoZhi یا MCP ممکن است نیاز به انجام دوباره داشته باشد.
- نشست ورود داشبورد نیز موقتی است.
- این Dockerfile عمداً از `/data` و Volume مخصوص Fly.io استفاده نمی‌کند.
- برای نگهداری دائمی تأییدها باید ذخیره‌سازی خارجی پایدار به برنامه اضافه شود. Render Postgres رایگان هم طبق محدودیت فعلی پس از ۳۰ روز منقضی می‌شود؛ بنابراین آن را راه‌حل دائمی رایگان فرض نکن.
- سهمیهٔ رایگان Gemini محدود است و استفادهٔ نامحدود تضمین نمی‌شود. دسترسی API تابع کشور و شرایط حساب Google است.

## پس از ساخت سرویس

1. در Render روی Deploy web service کلیک کن.
2. در تب Events/Logs منتظر پایان Build و Deploy بمان.
3. آدرس سرویس باید شبیه `https://hajali-xiaozhi-voice.onrender.com` باشد.
4. این آدرس را باز کن؛ برای بررسی سلامت باید مسیر `/health` پاسخ JSON با وضعیت `ok` بدهد.
5. صفحهٔ اصلی آدرس سرویس، داشبورد مدیریت است. با مقدار `ADMIN_PASSWORD` وارد شو.
6. وقتی برد برای اولین بار متصل شد، دستگاه را از بخش Pending تأیید کن. اگر سرویس بعداً spin down یا restart شود، ممکن است لازم باشد این مرحله تکرار شود.

## نکتهٔ امنیتی

هیچ‌وقت کلید Gemini، رمز داشبورد یا توکن را داخل فایل‌های مخزن قرار نده. فقط در Environment Variables خود سرویس Render وارد کن.

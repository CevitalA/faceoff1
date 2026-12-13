# تشغيل سيرفر أكواد التفعيل على Railway (نسخة Railpack)

Railway بقى بيبني المشاريع بـ **Railpack** افتراضيًا. الملفات اللي في الزيپ ده متظبطة عليه،
وفيها **Dockerfile** كخطة بديلة لو حصلت مشكلة في البناء.

السيرفر عملية واحدة: بوت تليجرام (long polling) + `GET /verify` على نفس المنفذ.

---

## 0) أهم حاجة: الملفات لازم تكون في جذر الريبو

خطأ «Railpack failed to prepare the build» بيحصل غالبًا لو:

- رفعت **الزيپ** نفسه على GitHub بدل ما تفكّه وترفع الملفات، أو
- الملفات جوه فولدر (مثال `faceoff1/railway-license-server/license_server.py`) مش في الجذر.

افتح الريبو على GitHub: أول صفحة لازم تشوف فيها **`license_server.py`** و**`requirements.txt`**
على طول، من غير أي فولدر. لو شايف ملف `.zip` امسحه.

---

## 1) الملفات اللي ترفعها (كلها في جذر الريبو)

| الملف | وظيفته |
|---|---|
| `license_server.py` | السيرفر (بايثون قياسي، ASCII بالكامل) |
| `requirements.txt` | فاضي (مفيش مكتبات) — بيخلي Railpack يعرف إنه مشروع بايثون |
| `.python-version` | `3.12` — تثبيت نسخة بايثون |
| `Procfile` | `web: python license_server.py` |
| `railway.json` | أمر التشغيل + healthcheck على `/health` (من غير أي builder) |
| `Dockerfile` | خطة بديلة لو Railpack فشل |
| `.gitignore` / `.dockerignore` | بيمنعوا رفع `codes.json` والتوكن |

**ملحوظة:** ملف `runtime.txt` اتشال، لأن Railpack مش بيعتمد عليه.

---

## 2) الخطوات على Railway

1. **New Project ← Deploy from GitHub repo** واختار الريبو (Railpack هيشتغل لوحده).
2. **Variables** ← ضيف:
   - `TELEGRAM_BOT_TOKEN` = توكن البوت من @BotFather
   - `ADMIN_CHAT_ID` = الـ id بتاعك من @userinfobot
   - `CODES_FILE` = `/data/codes.json` (اختياري، ده الافتراضي لو فيه Volume)
   - ولو حبيت تثبّت بايثون من المتغيرات بدل الملف: `RAILPACK_PYTHON_VERSION` = `3.12`
   - **متحطش `PORT`** — Railway بيديه لوحده.
3. **Volume**: من الـ Service ← **New ← Volume** ← Mount path = `/data`.
   من غيره الأكواد بتتمسح مع كل نشر.
4. **Networking ← Generate Domain**، وبعدين افتح:
   `https://<domain>/health` لازم يرد `{"ok": true}`.
5. حط اللينك (من غير `/` في الآخر) في خانة **«سيرفر التحقق»** في شاشة التفعيل بالتطبيق.
6. جرّب البوت: `/start` ثم `/new` ثم `/list` ثم `/revoke`.

---

## 3) لو البناء فشل تاني

### أ) اقرا اللوج
Deployments ← افتح آخر Deployment ← **View logs** ← تاب **Build**.
آخر ١٠–٢٠ سطر فيهم السبب الحقيقي (مش رسالة «failed to prepare the build» بس).
ابعتلي صورة اللوج وأنا أظبطه.

### ب) استخدم الـ Dockerfile
Settings ← **Builder** ← اختار **Dockerfile** ← **Redeploy**.
الـ Dockerfile بيعمل `FROM python:3.12-slim` وينسخ `license_server.py` ويشغّله،
ومن غير أي مكتبات خارجية، فمفروض يبني من أول مرة.

### ج) لو الريبو فيه فولدر
انقل الملفات للجذر: على GitHub اعمل **Add file ← Upload files** وارفع الملفات نفسها
(مش الفولدر)، وامسح القديم.

---

## 4) حل مشاكل شائعة

| المشكلة | الحل |
|---|---|
| `failed to prepare the build` | الملفات مش في الجذر، أو الزيپ مرفوع زي ما هو |
| البناء نجح والخدمة بتفشل | شوف **Deploy logs**؛ غالبًا `TELEGRAM_BOT_TOKEN` ناقص |
| `/health` بيرجع 502 | استنى دقيقة، أو شوف اللوج |
| الأكواد بتتمسح بعد كل نشر | مفيش Volume على `/data` |
| البوت مش بيرد | التوكن غلط، أو فيه نسختين شغالين بنفس التوكن |
| الأوامر مرفوضة | `ADMIN_CHAT_ID` مش مطابق |

---

## 5) حدود الأمان

- التفعيل تحكم من جوه التطبيق: بيمنع المستخدم العادي بعد انتهاء الكود،
  لكنه مش حماية ضد حد يقدر يعدّل الـ APK أو يمسح بيانات التطبيق.
- الإلغاء بيوصل للتطبيق بس لو التحقق من السيرفر مفعّل.
- خلي الريبو خاص، ومتحطش التوكن في أي ملف، وغيّره فورًا لو اتسرّب.
- خلي **نسخة واحدة** شغالة (replica واحد): نسختين على نفس التوكن بيتخانقوا على `getUpdates`.

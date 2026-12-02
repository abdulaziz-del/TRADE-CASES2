# تفعيل Claude على GitHub Pages

1. أنشئ **Web Service** لمستودع المنصة في Render، باختيار فرع `main` وبيئة Python 3.12. أمر البناء `pip install -r requirements.txt` وأمر التشغيل `gunicorn --bind 0.0.0.0:$PORT app:app`. اجعل مسار فحص الخدمة `/api/health`.
2. أضف `ANTHROPIC_API_KEY` في قسم **Environment** في Render. فعّل حد الإنفاق في حساب Anthropic. النموذج الافتراضي `claude-sonnet-4-6` ويمكن تغييره بمتغير `ANTHROPIC_MODEL`.
3. استخدم نسخة خادم واحدة مع قرص دائم، وحدد `AI_QUOTA_DB` كمسار لملف SQLite داخل القرص، مثل `/var/data/ai-quota.sqlite3`. الحد المشترك الافتراضي هو 5 طلبات في الدقيقة و50 في اليوم بتوقيت UTC. يمكن تغييره عبر `AI_PER_MINUTE` و`AI_PER_DAY`. يتحقق الخادم من الحصة قبل كل طلب إلى Claude. من دون القرص الدائم قد يُعاد ضبط العدّاد عند استبدال مثيل الخادم.
4. بعد أن يُرجع `/api/health` الحالة `ai_enabled: true`، ضع عنوان HTTPS لخادم Render في الحقل `aiBackend` في `pages/config.json`. القيمة عنوان الخادم فقط، مثل `https://your-service.onrender.com`. يبقى بحث القضايا وتصديرها على GitHub Pages. ميزات Claude وحدها ترسل الطلب إلى الخادم.
5. نفّذ `python pages/build.py docs` بعد تثبيت `requirements.txt`، ثم ارفع `pages/config.json` وملفات `docs` الناتجة إلى `main`. تحقق من المحادثة وتحليل قضية من رابط GitHub Pages.

يسمح إعداد CORS الافتراضي بالنطاق `https://abdulaziz-del.github.io`. إذا تغيّر نطاق الموقع، اضبط `AI_ALLOWED_ORIGIN` على النطاق الجديد. الخدمة عامة، والحصة المشتركة تحد استخدام الواجهة حتى لو أُرسلت الطلبات خارج المتصفح.

# HisobGo — Do'konlar uchun Multi-Tenant CRM & Xavfsiz Superadmin Tizimi

HisobGo — chakana savdo uchun CRM va POS tizimi. U ko'p do'konli (Multi-Tenant SaaS) arxitekturaga va yuqori xavfsizlikdagi **Superadmin** boshqaruv paneliga ega.

## Asosiy Imkoniyatlar

1. **Yuqori Xavfsizlikdagi Superadmin Paneli:**
   - Do'kon hisobini qo'shish, o'chirish va vaqtincha bloklash (`ACTIVE` / `BLOCKED` / `EXPIRED`).
   - Abonent to'lovi amal qilish sanasini (`subscription_expires_at`) belgilash va uzaytirish.
   - Yangi do'kon qo'shilganda kriptografik **bir martalik parol (OTP)** (`OTP-XXXX-XX`) generatsiya qilish.
   - O'zgarmas xavfsizlik audit jurnali (`security_audit_logs`).
2. **Bir Martalik Parol va Majburiy Parol Yangilash (`must_change_password`):**
   - Do'kon egasi birinchi marta OTP parol bilan kirganda, tizim uni majburiy ravishda yangi kuchli parol (kamida 8 belgi, `A-Z`, `a-z`, `0-9` va maxsus belgi) o'rnatish ekraniga yo'naltiradi.
3. **Do'kon CRM & POS modullari:**
   - **Dashboard va Analitika:** Tushum, sof foyda, o'rtacha ustama marjasi, ombor qiymati, haftalik savdo grafigi va kam qolgan tovarlar nazorati.
   - **Kassa (POS Terminal):** Shtrixkod / nom bo'yicha qidiruv, savat, chegirma, mijoz tanlash, Naqd / Karta / Click-Payme / **Nasiya** to'lov turlari va chek chiqarish.
   - **Tovarlar va Ombor:** Katalog, SKU, kelish va sotuv narxlari, marja hisobi va har bir kirimning sana-soati.
   - **Mijozlar va Nasiya (CRM):** Mijozlar ro'yxati va nasiya qarzlarini so'ndirish.
   - **Oylik va yillik hisobot:** Oy tugashiga 2 kun qolganda panelda taklif chiqadi; «Ko'rsatkichlar»da istalgan oy yoki yilni tanlab Excel hisobot olinadi: dashboard, qisqa xulosa va batafsil jadvallar (`backend/reports.py`).
   - **Xodimlar:** Ism, familiya, telefon, oylik va olingan avans.

## Ishga tushirish

```bash
cp .env.example .env        # qiymatlarni almashtiring (JWT_SECRET, SUPERADMIN_SECRET_KEY, POSTGRES_PASSWORD)
docker compose up --build
```

- Do'kon egalari paneli: http://localhost:8080  •  Superadmin paneli (alohida sahifa): http://localhost:8080/admin.html
- API hujjatlari: http://localhost:8000/docs  (`/health` — holat tekshiruvi)
- Jadvallar birinchi ishga tushishda avtomatik yaratiladi.
- Lokal sinov: `cd backend && pip install -r requirements-dev.txt && pytest` (`ENV=dev` SQLite ishlatadi).

## Rollar: do'kon egasi va sotuvchi

- **Do'kon egasi** (`index.html`) — to'liq huquq. «Sotuvchilar» bo'limida sotuvchi yaratadi (login + bir martalik parol), parolni tiklaydi, bloklaydi yoki o'chiradi.
- **Sotuvchi** (`seller.html`) — faqat kassa: tovar (tannarxsiz), sotuv (chegirma egasi belgilagan chegaradan oshmaydi (har bir sotuvchiga alohida, boshlang'ich 10%)), mijozni qidirish/qo'shish (ro'yxat va telefon ochilmaydi), o'z cheklari. Foyda/zarar, mijozlar, xodimlar, qaytarish va eksport — yopiq.
- `/api/seller/*` faqat sotuvchi tokeniga, `/api/store/*` faqat egasi tokeniga ochiq. Sotuvchi bloklanganda yoki paroli tiklanganda sessiyasi darhol tugaydi.

## API qisqacha

| Qism | Endpointlar |
|---|---|
| Superadmin (`X-Superadmin-Key`, ixtiyoriy `X-Superadmin-TOTP`) | `/api/superadmin/stores` (GET/POST), `.../{login}/block`, `.../subscription`, `.../reset-otp`, DELETE, `/api/superadmin/audit-logs` |
| Autentifikatsiya | `/api/auth/login`, `/api/auth/change-initial-password` (5 ta xato urinishdan keyin 15 daqiqa blok) |
| Do'kon (Bearer JWT, har so'rovda status/obuna tekshiriladi) | `/api/store/products` (PATCH/DELETE `/{sku}` — tahrirlash/o'chirish), `/customers` (PATCH/DELETE `/{id}`), `/employees` (ism, familiya, telefon, oylik, avans), `/sales` (`limit`, `offset`, `q`; `Idempotency-Key` sarlavhasi takroriy yozuvdan himoya qiladi), `GET /sales/{chek}`, `POST /sales/{chek}/refund` (to'liq yoki qisman), `/export/{sales\|products\|customers}` (CSV), `/report?period=month\|year&year=&month=` (Excel hisobot), `/change-password`, `/logout`, `/dashboard` |

## Telegram botlar

Ikkita bot (BotFather'da alohida yaratiladi):
- **Sotuv boti** — har bir sotuvda ulangan omborchi(lar)ga xabar yuboradi (tovar, soni, ombordagi qoldiq; kam qolsa ogohlantirish).
- **Hisobot boti** — har kuni 20:00 (Toshkent) da egaga kunlik hisobot: cheklar soni, tushum, foyda, to'lov turlari, nasiya, eng ko'p sotilganlar, kam qolgan tovarlar. `/hisobot` buyrug'i bilan istalgan vaqtda olish mumkin. Oy tugashiga 2 kun qolganda bot oylik (dekabrda yillik ham) hisobotni taklif qiladi: `/oylik` va `/yillik` Excel fayl yuboradi (oy oxirida joriy davr, boshqa kunlarda oxirgi tugagan davr).

Sozlash (Render → `hisobgo-api` → Environment): `SALES_BOT_TOKEN`, `REPORT_BOT_TOKEN`, `TELEGRAM_WEBHOOK_SECRET`, `CRON_KEY`. Keyin `admin.html` da **Webhooklarni sozlash** tugmasini bosing. Do'kon egasi CRM → **Botlar** bo'limidan bir martalik kod (15 daqiqa) oladi va Telegram'da `/start KOD` yuboradi (shaxsiy chat yoki guruh).

20:00 jadvali server ichida ishlaydi (`telegram_bot.scheduler_loop`). Render bepul tarifida server uxlab qolmasligi uchun tashqi xizmat (cron-job.org) har kuni 19:55 va 19:58 da (Asia/Tashkent) `https://hisobgo-api.onrender.com/health` ga so'rov yuboradi. So'rov kelmasa, server keyingi uyg'onishida o'tkazib yuborilgan oxirgi kun hisobotini yuboradi. Har bir chatga bir kunlik hisobot faqat bir marta ketadi (`telegram_links.last_report_day`).

## Muhim eslatmalar

- `frontend/index.html` (do'kon egalari) va `frontend/admin.html` (Superadmin, alohida manzil, do'kon sahifasidan havola yo'q) haqiqiy API ga ulangan (Tailwind CDN). API manzili: `localhost` da `http://localhost:8000`, aks holda `https://hisobgo-api.onrender.com` (faylning boshidagi `API` o'zgaruvchisida). Tenant izolyatsiyasi backendda `store_id` filtri orqali amalga oshirilgan; PostgreSQL RLS yoqilmagan.
- Production'da `ENV=production` (standart) bo'lib, `JWT_SECRET` va `SUPERADMIN_SECRET_KEY` majburiy; `CORS_ORIGINS` ni frontend manziliga qo'ying.

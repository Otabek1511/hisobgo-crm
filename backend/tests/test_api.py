import os
import sys
from datetime import date, timedelta

os.environ["ENV"] = "test"
os.environ["DATABASE_URL"] = "sqlite:///./test_hisobgo.db"
os.environ["SALES_BOT_TOKEN"] = "111:test-sales"
os.environ["REPORT_BOT_TOKEN"] = "222:test-report"
os.environ["TELEGRAM_WEBHOOK_SECRET"] = "whsecret"
os.environ["CRON_KEY"] = "cronkey"
sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

from fastapi.testclient import TestClient  # noqa: E402

from main import SUPERADMIN_SECRET_KEY, app  # noqa: E402

SA = {"X-Superadmin-Key": SUPERADMIN_SECRET_KEY}
STRONG = "Yangi#Parol2026"


def _store_payload(login="shop1"):
    return {
        "name": "Test Do'kon", "tin": "123456789", "owner_name": "Ega Egaev", "phone": "+998901234567",
        "login": login, "plan": "Start", "subscription_expires_at": str(date.today() + timedelta(days=30)),
    }


def test_full_flow():
    with TestClient(app) as c:
        assert c.post("/api/superadmin/stores", json=_store_payload()).status_code == 422  # sarlavha yo'q
        assert c.post("/api/superadmin/stores", json=_store_payload(), headers={"X-Superadmin-Key": "x"}).status_code == 403
        r = c.post("/api/superadmin/stores", json=_store_payload(), headers=SA)
        assert r.status_code == 201, r.text
        otp = r.json()["one_time_password"]

        r = c.post("/api/auth/login", json={"login": "shop1", "password": otp})
        assert r.json()["status"] == "FORCE_PASSWORD_CHANGE_REQUIRED"
        assert c.post("/api/auth/change-initial-password",
                      json={"login": "shop1", "one_time_password": otp, "new_strong_password": "weak"}).status_code == 400
        assert c.post("/api/auth/change-initial-password",
                      json={"login": "shop1", "one_time_password": otp, "new_strong_password": STRONG}).status_code == 200

        token = c.post("/api/auth/login", json={"login": "shop1", "password": STRONG}).json()["access_token"]
        H = {"Authorization": f"Bearer {token}"}
        assert c.post("/api/store/products", headers=H, json={
            "sku": "A1", "name": "Sut", "category": "Sut", "cost_uzs": 1000, "price_uzs": 1500, "stock_qty": 5}).status_code == 201
        cust = c.post("/api/store/customers", headers=H, json={"full_name": "Ali Vali", "phone": "+998931112233"}).json()

        sale = c.post("/api/store/sales", headers=H, json={
            "items": [{"sku": "A1", "qty": 2}], "payment_method": "Nasiya", "customer_id": cust["id"]})
        assert sale.status_code == 201 and sale.json()["total_uzs"] == 3000 and sale.json()["profit_uzs"] == 1000
        assert c.post("/api/store/sales", headers=H, json={
            "items": [{"sku": "A1", "qty": 99}], "payment_method": "Naqd"}).status_code == 400
        assert c.get("/api/store/customers", headers=H).json()[0]["debt_uzs"] == 3000

        c.patch("/api/superadmin/stores/shop1/block", headers=SA)
        assert c.get("/api/store/products", headers=H).status_code == 403
        c.delete("/api/superadmin/stores/shop1", headers=SA)


def test_product_edit_delete_and_refund():
    with TestClient(app) as c:
        otp = c.post("/api/superadmin/stores", json=_store_payload("refund0"), headers=SA).json()["one_time_password"]
        c.post("/api/auth/change-initial-password", json={"login": "refund0", "one_time_password": otp, "new_strong_password": STRONG})
        H = {"Authorization": "Bearer " + c.post("/api/auth/login", json={"login": "refund0", "password": STRONG}).json()["access_token"]}
        for sku in ("A1", "B2"):
            assert c.post("/api/store/products", headers=H, json={
                "sku": sku, "name": "T" + sku, "cost_uzs": 1000, "price_uzs": 1500, "stock_qty": 10}).status_code == 201

        # tahrirlash
        r = c.patch("/api/store/products/A1", headers=H, json={"price_uzs": 2000, "name": "Yangi nom"})
        assert r.status_code == 200 and r.json()["price_uzs"] == 2000 and r.json()["name"] == "Yangi nom"
        assert c.patch("/api/store/products/A1", headers=H, json={"sku": "B2"}).status_code == 400  # band SKU
        assert c.patch("/api/store/products/NOPE", headers=H, json={"price_uzs": 1}).status_code == 404

        # sotuv va qaytarish
        cust = c.post("/api/store/customers", headers=H, json={"full_name": "Ali Vali", "phone": "+998931112233"}).json()
        sale = c.post("/api/store/sales", headers=H, json={
            "items": [{"sku": "A1", "qty": 3}], "payment_method": "Nasiya", "customer_id": cust["id"]}).json()
        code = sale["receipt_code"]
        assert sale["total_uzs"] == 6000
        r = c.post(f"/api/store/sales/{code}/refund", headers=H)
        assert r.status_code == 200 and r.json()["refunded"] and r.json()["stock_restored"]
        assert c.post(f"/api/store/sales/{code}/refund", headers=H).status_code == 409
        prod = {p["sku"]: p for p in c.get("/api/store/products", headers=H).json()}
        assert prod["A1"]["stock_qty"] == 10
        cu = c.get("/api/store/customers", headers=H).json()[0]
        assert cu["debt_uzs"] == 0 and cu["total_spent_uzs"] == 0
        assert c.get("/api/store/dashboard", headers=H).json()["revenue_uzs"] == 0

        # o'chirish
        assert c.delete("/api/store/products/B2", headers=H).status_code == 200
        assert c.delete("/api/store/products/B2", headers=H).status_code == 404
        c.delete("/api/superadmin/stores/refund0", headers=SA)


def _login_store(c, login):
    otp = c.post("/api/superadmin/stores", json=_store_payload(login), headers=SA).json()["one_time_password"]
    assert c.post("/api/auth/change-initial-password",
                  json={"login": login, "one_time_password": otp, "new_strong_password": STRONG}).status_code == 200
    token = c.post("/api/auth/login", json={"login": login, "password": STRONG}).json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


def _product(c, H, sku="A1", price=1000, cost=400, stock=10):
    r = c.post("/api/store/products", headers=H, json={
        "sku": sku, "name": "T" + sku, "cost_uzs": cost, "price_uzs": price, "stock_qty": stock})
    assert r.status_code == 201, r.text


def test_password_change_and_token_revocation():
    with TestClient(app) as c:
        H = _login_store(c, "pw1")
        assert c.post("/api/store/change-password", headers=H,
                      json={"current_password": "xato", "new_password": "Boshqa#Parol2027"}).status_code == 400
        assert c.post("/api/store/change-password", headers=H,
                      json={"current_password": STRONG, "new_password": "zaif"}).status_code == 400
        r = c.post("/api/store/change-password", headers=H,
                   json={"current_password": STRONG, "new_password": "Boshqa#Parol2027"})
        assert r.status_code == 200, r.text
        H2 = {"Authorization": "Bearer " + r.json()["access_token"]}
        assert c.get("/api/store/me", headers=H).status_code == 401      # eski token bekor
        assert c.get("/api/store/me", headers=H2).status_code == 200
        assert c.post("/api/auth/login", json={"login": "pw1", "password": "Boshqa#Parol2027"}).status_code == 200
        assert c.post("/api/store/logout", headers=H2).status_code == 200
        assert c.get("/api/store/me", headers=H2).status_code == 401     # serverda chiqish
        c.delete("/api/superadmin/stores/pw1", headers=SA)


def test_idempotent_sale():
    with TestClient(app) as c:
        H = _login_store(c, "idem1")
        _product(c, H, stock=5)
        body = {"items": [{"sku": "A1", "qty": 2}], "payment_method": "Naqd"}
        r1 = c.post("/api/store/sales", headers={**H, "Idempotency-Key": "key-123"}, json=body)
        r2 = c.post("/api/store/sales", headers={**H, "Idempotency-Key": "key-123"}, json=body)
        assert r1.status_code == 201 and r2.status_code == 201
        assert r1.json()["receipt_code"] == r2.json()["receipt_code"]
        assert c.get("/api/store/products", headers=H).json()[0]["stock_qty"] == 3  # bir marta ayirilgan
        r3 = c.post("/api/store/sales", headers={**H, "Idempotency-Key": "key-456"}, json=body)
        assert r3.json()["receipt_code"] != r1.json()["receipt_code"]
        c.delete("/api/superadmin/stores/idem1", headers=SA)


def test_partial_refund():
    with TestClient(app) as c:
        H = _login_store(c, "ref1")
        _product(c, H, price=1000, cost=400, stock=10)
        cust = c.post("/api/store/customers", headers=H, json={"full_name": "Ali Vali", "phone": "+998931112233"}).json()
        sale = c.post("/api/store/sales", headers=H, json={
            "items": [{"sku": "A1", "qty": 4}], "payment_method": "Naqd", "customer_id": cust["id"]}).json()
        code = sale["receipt_code"]
        assert sale["total_uzs"] == 4000 and sale["profit_uzs"] == 2400

        assert c.post(f"/api/store/sales/{code}/refund", headers=H, json={"items": [{"sku": "A1", "qty": 9}]}).status_code == 400
        r = c.post(f"/api/store/sales/{code}/refund", headers=H, json={"items": [{"sku": "A1", "qty": 1}]})
        assert r.status_code == 200, r.text
        j = r.json()
        assert j["refund_uzs"] == 1000 and j["total_uzs"] == 3000 and j["profit_uzs"] == 1800
        assert j["refunded"] is False and j["refunded_uzs"] == 1000 and j["original_total_uzs"] == 4000
        assert c.get("/api/store/products", headers=H).json()[0]["stock_qty"] == 7
        assert c.get(f"/api/store/sales/{code}", headers=H).json()["lines"][0]["refunded_qty"] == 1

        r = c.post(f"/api/store/sales/{code}/refund", headers=H)  # qolgan hammasi
        assert r.status_code == 200 and r.json()["refunded"] is True and r.json()["total_uzs"] == 0
        assert r.json()["refunded_uzs"] == 4000
        assert c.get("/api/store/products", headers=H).json()[0]["stock_qty"] == 10
        cu = c.get("/api/store/customers", headers=H).json()[0]
        assert cu["total_spent_uzs"] == 0 and "cashback_uzs" not in cu
        assert c.post(f"/api/store/customers/{cust['id']}/bonus", headers=H, json={"amount_uzs": 10000}).status_code == 404
        assert c.post(f"/api/store/sales/{code}/refund", headers=H).status_code == 409
        c.delete("/api/superadmin/stores/ref1", headers=SA)


def test_customer_edit_delete():
    with TestClient(app) as c:
        H = _login_store(c, "cust1")
        _product(c, H, stock=10)
        a = c.post("/api/store/customers", headers=H, json={"full_name": "Ali Vali", "phone": "+998931112233"}).json()
        b = c.post("/api/store/customers", headers=H, json={"full_name": "Vali Soliyev", "phone": "+998901112233"}).json()
        r = c.patch(f"/api/store/customers/{a['id']}", headers=H, json={"full_name": "Ali Yangi"})
        assert r.status_code == 200 and r.json()["full_name"] == "Ali Yangi"
        c.post("/api/store/sales", headers=H, json={"items": [{"sku": "A1", "qty": 1}], "payment_method": "Nasiya", "customer_id": a["id"]})
        assert c.delete(f"/api/store/customers/{a['id']}", headers=H).status_code == 400  # qarzi bor
        assert c.delete(f"/api/store/customers/{b['id']}", headers=H).status_code == 200
        assert c.delete(f"/api/store/customers/{b['id']}", headers=H).status_code == 404
        c.delete("/api/superadmin/stores/cust1", headers=SA)


def test_export_and_pagination():
    with TestClient(app) as c:
        H = _login_store(c, "exp1")
        _product(c, H, stock=20)
        for _ in range(3):
            c.post("/api/store/sales", headers=H, json={"items": [{"sku": "A1", "qty": 1}], "payment_method": "Naqd"})
        assert len(c.get("/api/store/sales?limit=2", headers=H).json()) == 2
        assert len(c.get("/api/store/sales?limit=2&offset=2", headers=H).json()) == 1
        code = c.get("/api/store/sales", headers=H).json()[0]["receipt_code"]
        assert len(c.get(f"/api/store/sales?q={code[:7]}", headers=H).json()) >= 1
        r = c.get("/api/store/export/sales", headers=H)
        assert r.status_code == 200 and r.text.startswith("\ufeff") and code in r.text
        assert "A1" in c.get("/api/store/export/products", headers=H).text
        assert c.get("/api/store/export/customers", headers=H).status_code == 200
        assert c.get("/api/store/export/nope", headers=H).status_code == 422
        c.delete("/api/superadmin/stores/exp1", headers=SA)


SELLER_PW = "Sotuvchi#2027x"


def _make_seller(c, H, login, name="Karim Kassir"):
    r = c.post("/api/store/staff", headers=H, json={"full_name": name, "login": login})
    assert r.status_code == 201, r.text
    otp = r.json()["one_time_password"]
    first = c.post("/api/auth/login", json={"login": login, "password": otp}).json()
    assert first["status"] == "FORCE_PASSWORD_CHANGE_REQUIRED" and first["role"] == "seller"
    assert c.post("/api/auth/change-initial-password",
                  json={"login": login, "one_time_password": otp, "new_strong_password": SELLER_PW}).status_code == 200
    ok = c.post("/api/auth/login", json={"login": login, "password": SELLER_PW}).json()
    assert ok["role"] == "seller"
    return r.json(), {"Authorization": "Bearer " + ok["access_token"]}


def test_seller_role_isolation():
    with TestClient(app) as c:
        H = _login_store(c, "own1")
        _product(c, H, sku="A1", price=1000, cost=400, stock=10)
        cust = c.post("/api/store/customers", headers=H, json={"full_name": "Ali Vali", "phone": "+998931112233"}).json()
        staff, S = _make_seller(c, H, "sell1")
        assert staff["panel_path"] == "seller.html"

        # login band bo'lsa rad etiladi (egasi loginlari, boshqa sotuvchilar, yangi do'kon)
        assert c.post("/api/store/staff", headers=H, json={"full_name": "Boshqa", "login": "sell1"}).status_code == 409
        assert c.post("/api/store/staff", headers=H, json={"full_name": "Boshqa", "login": "own1"}).status_code == 409
        assert c.post("/api/superadmin/stores", json=_store_payload("sell1"), headers=SA).status_code == 400

        # sotuvchi ko'radigan ma'lumot: tannarxsiz, telefonsiz
        prods = c.get("/api/seller/products", headers=S).json()
        assert prods and "cost_uzs" not in prods[0] and prods[0]["price_uzs"] == 1000
        assert c.get("/api/seller/customers?q=a", headers=S).json() == []           # kamida 2 belgi
        found = c.get("/api/seller/customers?q=ali", headers=S).json()
        assert found[0]["full_name"] == "Ali Vali" and "phone" not in found[0] and found[0]["phone_hint"] == "2233"
        assert "debt_uzs" not in found[0]

        # sotuv: javobda foyda yo'q, chegirma cheklangan
        body = {"items": [{"sku": "A1", "qty": 2}], "payment_method": "Naqd", "customer_id": cust["id"]}
        assert c.post("/api/seller/sales", headers=S, json={**body, "discount_pct": 11}).status_code == 400   # boshlang'ich chegara 10%
        assert staff["max_discount_pct"] == 10 and c.get("/api/seller/me", headers=S).json()["max_discount_pct"] == 10
        # egasi chegarani o'zgartiradi; sotuvchi o'zi o'zgartira olmaydi
        assert c.patch(f"/api/store/staff/{staff['id']}", headers=S, json={"max_discount_pct": 90}).status_code == 403
        assert c.patch(f"/api/store/staff/{staff['id']}", headers=H, json={}).status_code == 400
        assert c.patch(f"/api/store/staff/{staff['id']}", headers=H, json={"max_discount_pct": 101}).status_code == 422
        up = c.patch(f"/api/store/staff/{staff['id']}", headers=H, json={"max_discount_pct": 25})
        assert up.status_code == 200 and up.json()["max_discount_pct"] == 25 and up.json()["active"] is True
        assert c.get("/api/seller/me", headers=S).json()["max_discount_pct"] == 25
        assert c.post("/api/seller/sales", headers=S, json={**body, "discount_pct": 26}).status_code == 400
        c.patch(f"/api/store/staff/{staff['id']}", headers=H, json={"max_discount_pct": 10})
        r = c.post("/api/seller/sales", headers={**S, "Idempotency-Key": "s-1"}, json=body)
        assert r.status_code == 201, r.text
        assert "profit_uzs" not in r.json() and r.json()["total_uzs"] == 2000 and r.json()["seller_name"] == "Karim Kassir"
        again = c.post("/api/seller/sales", headers={**S, "Idempotency-Key": "s-1"}, json=body)
        assert again.json()["receipt_code"] == r.json()["receipt_code"]
        mine = c.get("/api/seller/sales", headers=S).json()
        assert len(mine) == 1 and "profit_uzs" not in mine[0]

        # egasi endpointlari sotuvchiga yopiq
        for method, url in [
            ("get", "/api/store/me"), ("get", "/api/store/products"), ("get", "/api/store/customers"),
            ("get", "/api/store/dashboard"), ("get", "/api/store/sales"), ("get", "/api/store/employees"),
            ("get", "/api/store/staff"), ("get", "/api/store/export/sales"), ("get", "/api/store/bots"),
        ]:
            assert getattr(c, method)(url, headers=S).status_code == 403, url
        code = r.json()["receipt_code"]
        assert c.post(f"/api/store/sales/{code}/refund", headers=S).status_code == 403
        assert c.post("/api/store/sales", headers=S, json=body).status_code == 403
        assert c.post("/api/store/staff", headers=S, json={"full_name": "X Y", "login": "hack1"}).status_code == 403
        # egasi tokeni sotuvchi endpointlariga kira olmaydi
        assert c.get("/api/seller/products", headers=H).status_code == 403

        # egasi: sotuvchi nomi va foydani ko'radi
        rec = c.get("/api/store/sales", headers=H).json()[0]
        assert rec["seller_name"] == "Karim Kassir" and rec["profit_uzs"] == 1200
        lst = c.get("/api/store/staff", headers=H).json()
        assert lst[0]["today_count"] == 1 and lst[0]["today_total_uzs"] == 2000

        # bloklash: ochiq sessiya yopiladi, qayta yoqilgach eski token ishlamaydi
        sid = staff["id"]
        assert c.patch(f"/api/store/staff/{sid}", headers=H, json={"active": False}).status_code == 200
        assert c.get("/api/seller/products", headers=S).status_code in (401, 403)
        assert c.post("/api/auth/login", json={"login": "sell1", "password": SELLER_PW}).status_code == 403
        assert c.patch(f"/api/store/staff/{sid}", headers=H, json={"active": True}).status_code == 200
        assert c.get("/api/seller/products", headers=S).status_code == 401
        S = {"Authorization": "Bearer " + c.post("/api/auth/login", json={"login": "sell1", "password": SELLER_PW}).json()["access_token"]}

        # parolni o'zgartirish va qayta tiklash
        r = c.post("/api/seller/change-password", headers=S, json={"current_password": SELLER_PW, "new_password": "Yangi#Parol2027"})
        assert r.status_code == 200
        assert c.get("/api/seller/products", headers=S).status_code == 401
        rs = c.post(f"/api/store/staff/{sid}/reset-password", headers=H)
        assert rs.status_code == 200 and rs.json()["one_time_password"].startswith("OTP-")
        assert c.post("/api/auth/login", json={"login": "sell1", "password": rs.json()["one_time_password"]}).json()["status"] == "FORCE_PASSWORD_CHANGE_REQUIRED"

        # boshqa do'kon egasi bu sotuvchini boshqara olmaydi
        H2 = _login_store(c, "own2")
        assert c.delete(f"/api/store/staff/{sid}", headers=H2).status_code == 404
        assert c.delete(f"/api/store/staff/{sid}", headers=H).status_code == 200
        c.delete("/api/superadmin/stores/own1", headers=SA)
        c.delete("/api/superadmin/stores/own2", headers=SA)


def test_telegram_flow(monkeypatch):
    import telegram_bot as tg

    sent = []
    monkeypatch.setattr(tg, "send", lambda bot, chat_id, text: sent.append((bot, chat_id, text)) or True)
    monkeypatch.setattr(tg, "bot_username", lambda bot: f"test_{bot}_bot")

    with TestClient(app) as c:
        otp = c.post("/api/superadmin/stores", json=_store_payload("shop2"), headers=SA).json()["one_time_password"]
        c.post("/api/auth/change-initial-password", json={"login": "shop2", "one_time_password": otp, "new_strong_password": STRONG})
        token = c.post("/api/auth/login", json={"login": "shop2", "password": STRONG}).json()["access_token"]
        H = {"Authorization": f"Bearer {token}"}

        # webhook sirsiz rad etiladi
        assert c.post("/api/telegram/sales", json={}).status_code == 403

        # ulash kodi -> /start KOD
        code = c.post("/api/store/bots/sales/link-code", headers=H).json()["code"]
        upd = {"message": {"text": f"/start {code}", "chat": {"id": 555, "first_name": "Omborchi"}}}
        assert c.post("/api/telegram/sales", json=upd, headers={"X-Telegram-Bot-Api-Secret-Token": "whsecret"}).status_code == 200
        assert len(c.get("/api/store/bots", headers=H).json()["sales"]["links"]) == 1

        # sotuv -> ombor xabari
        c.post("/api/store/products", headers=H, json={"name": "Non", "cost_uzs": 1000, "price_uzs": 2000, "stock_qty": 3})
        sku = c.get("/api/store/products", headers=H).json()[0]["sku"]
        assert c.post("/api/store/sales", headers=H, json={"items": [{"sku": sku, "qty": 2}], "payment_method": "Naqd"}).status_code == 201
        assert any(b == "sales" and chat == 555 and "Non" in t for b, chat, t in sent)

        # cron kalitsiz rad etiladi
        assert c.post("/api/internal/daily-report").status_code == 403
        c.delete("/api/superadmin/stores/shop2", headers=SA)


def test_stock_entries_keep_time_and_qty():
    with TestClient(app) as c:
        H = _login_store(c, "stk1")
        other = _login_store(c, "stk2")
        assert c.post("/api/store/products", headers=H, json={
            "sku": "A1", "name": "Divan", "cost_uzs": 1000, "price_uzs": 2000, "stock_qty": 50}).status_code == 201
        rows = c.get("/api/store/products/A1/entries", headers=H).json()
        assert len(rows) == 1 and rows[0]["qty"] == 50 and rows[0]["created_at"]
        assert c.post("/api/store/products/A1/restock", headers=H, json={"qty": 10}).status_code == 200
        rows = c.get("/api/store/products/A1/entries", headers=H).json()
        assert [r["qty"] for r in rows] == [10, 50]
        assert c.patch("/api/store/products/A1", headers=H, json={"stock_qty": 70}).status_code == 200
        assert [r["qty"] for r in c.get("/api/store/products/A1/entries", headers=H).json()] == [10, 10, 50]
        assert c.patch("/api/store/products/A1", headers=H, json={"stock_qty": 60}).status_code == 200
        assert [r["qty"] for r in c.get("/api/store/products/A1/entries", headers=H).json()] == [10, 10, 50]
        assert c.get("/api/store/products/A1/entries", headers=other).status_code == 404
        c.delete("/api/superadmin/stores/stk1", headers=SA)
        c.delete("/api/superadmin/stores/stk2", headers=SA)


def test_expenses_and_net_profit():
    with TestClient(app) as c:
        H = _login_store(c, "exp1")
        other = _login_store(c, "exp2")
        assert c.post("/api/store/expenses", headers=H, json={"amount_uzs": 0}).status_code == 422
        assert c.post("/api/store/expenses", headers=H, json={"amount_uzs": 5, "spent_on": "2099-01-01"}).status_code == 400
        r = c.post("/api/store/expenses", headers=H, json={"amount_uzs": 300000, "category": "Ijara", "note": "Noyabr"})
        assert r.status_code == 201, r.text
        c.post("/api/store/expenses", headers=H, json={"amount_uzs": 50000, "category": "Transport"})
        lst = c.get("/api/store/expenses", headers=H).json()
        assert lst["total_uzs"] == 350000 and lst["by_category"]["Ijara"] == 300000 and len(lst["items"]) == 2
        assert c.get("/api/store/expenses?month=xx", headers=H).status_code == 400
        assert c.get("/api/store/expenses", headers=other).json()["items"] == []
        d = c.get("/api/store/dashboard", headers=H).json()
        assert d["expenses_uzs"] == 350000 and d["net_profit_uzs"] == d["profit_uzs"] - 350000
        assert len(d["series"]) == 7 and d["series"][-1]["expenses_uzs"] == 350000
        dm = c.get("/api/store/dashboard?period=month", headers=H).json()
        dy = c.get("/api/store/dashboard?period=year", headers=H).json()
        import calendar
        from datetime import date as _d
        t = _d.today()
        assert len(dm["series"]) == calendar.monthrange(t.year, t.month)[1] and dm["expenses_uzs"] == 350000
        assert dm["month"] == int(dm["series"][0]["date"][5:7]) and dm["series"][0]["date"].endswith("-01")
        jan = c.get("/api/store/dashboard?period=month&year=2020&month=1", headers=H).json()
        assert len(jan["series"]) == 31 and jan["expenses_uzs"] == 0
        assert len(c.get("/api/store/dashboard?period=month&year=2024&month=2", headers=H).json()["series"]) == 29
        assert c.get("/api/store/dashboard?period=month&month=13", headers=H).status_code == 400
        assert c.get("/api/store/dashboard?period=month&month=0", headers=H).status_code == 400
        assert len(dy["series"]) == 12 and dy["series"][0]["date"].endswith("-01-01") and dy["expenses_uzs"] == 350000
        assert dy["year"] == int(dy["series"][0]["date"][:4])
        assert c.get("/api/store/dashboard?period=year&year=2020", headers=H).json()["expenses_uzs"] == 0
        assert c.get("/api/store/dashboard?period=year&year=2061", headers=H).status_code == 400
        assert c.get("/api/store/dashboard?period=year&year=2019", headers=H).status_code == 400
        assert c.get("/api/store/dashboard?period=decade", headers=H).status_code == 400
        assert c.delete(f"/api/store/expenses/{r.json()['id']}", headers=other).status_code == 404
        assert c.delete(f"/api/store/expenses/{r.json()['id']}", headers=H).status_code == 200
        c.delete("/api/superadmin/stores/exp1", headers=SA)
        c.delete("/api/superadmin/stores/exp2", headers=SA)


def test_employees_salary_and_advance():
    with TestClient(app) as c:
        H = _login_store(c, "emp1")
        other = _login_store(c, "emp2")
        assert c.get("/api/store/employees", headers=H).json() == []
        bad = c.post("/api/store/employees", headers=H, json={
            "first_name": "A", "last_name": "Karimov", "phone": "+99890", "salary_uzs": -1, "advance_uzs": 0})
        assert bad.status_code == 422
        r = c.post("/api/store/employees", headers=H, json={
            "first_name": "Jasur", "last_name": "Karimov", "phone": "+998901112233",
            "salary_uzs": 3000000, "advance_uzs": 500000})
        assert r.status_code == 201, r.text
        emp = r.json()
        assert emp["payable_uzs"] == 2500000 and emp["position"] == ""
        pu = c.patch(f"/api/store/employees/{emp['id']}", headers=H, json={"position": " Omborchi "})
        assert pu.status_code == 200 and pu.json()["position"] == "Omborchi"
        assert len(c.get("/api/store/employees?q=ombor", headers=H).json()) == 1
        assert c.get("/api/store/employees", headers=other).json() == []
        assert c.patch(f"/api/store/employees/{emp['id']}", headers=other, json={"salary_uzs": 1}).status_code == 404
        updated = c.patch(f"/api/store/employees/{emp['id']}", headers=H, json={
            "advance_uzs": 1000000, "phone": "+998907776655"})
        assert updated.status_code == 200
        assert updated.json()["advance_uzs"] == 1000000 and updated.json()["payable_uzs"] == 2000000
        assert updated.json()["salary_uzs"] == 3000000
        listed = c.get("/api/store/employees?q=karim", headers=H).json()
        assert len(listed) == 1 and listed[0]["first_name"] == "Jasur"
        # avans tarixi: boshlang'ich, qo'lda tuzatish va yangi avans
        r = c.post(f"/api/store/employees/{emp['id']}/advances", headers=H, json={"amount_uzs": 200000, "note": "Kunlik"})
        assert r.status_code == 201 and r.json()["advance_uzs"] == 1200000
        assert c.post(f"/api/store/employees/{emp['id']}/advances", headers=H, json={"amount_uzs": 0}).status_code == 422
        assert c.post(f"/api/store/employees/{emp['id']}/advances", headers=other, json={"amount_uzs": 5}).status_code == 404
        hist = c.get(f"/api/store/employees/{emp['id']}/advances", headers=H).json()
        kinds = [a["kind"] for a in hist["advances"]]
        assert kinds == ["advance", "adjust", "initial"] and hist["advances"][0]["note"] == "Kunlik"
        assert [a["amount_uzs"] for a in hist["advances"]] == [200000, 500000, 500000]
        assert c.get(f"/api/store/employees/{emp['id']}/advances", headers=other).status_code == 404
        rm = c.delete(f"/api/store/employees/{emp['id']}/advances/{hist['advances'][0]['id']}", headers=H)
        assert rm.status_code == 200 and rm.json()["advance_uzs"] == 1000000
        # oylikni to'lash: avans ushlanadi, qolgani to'lanadi
        assert c.post(f"/api/store/employees/{emp['id']}/pay-salary", headers=other).status_code == 404
        ps = c.post(f"/api/store/employees/{emp['id']}/pay-salary", headers=H)
        assert ps.status_code == 200, ps.text
        assert ps.json()["paid_uzs"] == 2000000 and ps.json()["held_uzs"] == 1000000 and ps.json()["advance_uzs"] == 0
        h2 = c.get(f"/api/store/employees/{emp['id']}/advances", headers=H).json()["advances"]
        assert h2[0]["kind"] == "payout" and h2[0]["amount_uzs"] == -1000000
        # avans oylikdan oshsa, ortig'i keyingi oyga o'tadi
        c.post(f"/api/store/employees/{emp['id']}/advances", headers=H, json={"amount_uzs": 3500000})
        ps = c.post(f"/api/store/employees/{emp['id']}/pay-salary", headers=H).json()
        assert ps["paid_uzs"] == 0 and ps["advance_uzs"] == 500000
        assert c.delete(f"/api/store/employees/{emp['id']}", headers=H).status_code == 200
        assert c.delete(f"/api/store/employees/{emp['id']}", headers=H).status_code == 404
        # umumiy kirim jurnali
        _product(c, H, "J-1", stock=7)
        c.post("/api/store/products/J-1/restock", headers=H, json={"qty": 3})
        jr = c.get("/api/store/stock-entries", headers=H).json()
        assert [x["qty"] for x in jr[:2]] == [3, 7] and jr[0]["sku"] == "J-1"
        assert c.get("/api/store/stock-entries?q=zzzz", headers=H).json() == []
        assert c.get("/api/store/stock-entries", headers=other).json() == []
        c.delete("/api/superadmin/stores/emp1", headers=SA)
        c.delete("/api/superadmin/stores/emp2", headers=SA)


def test_report_offer_window(monkeypatch):
    from datetime import datetime

    import reports
    import telegram_bot as tg

    kinds = lambda d: [o["kind"] for o in reports.offers(d)]  # noqa: E731
    assert kinds(date(2026, 12, 28)) == [] and kinds(date(2027, 1, 1)) == []
    assert kinds(date(2026, 12, 29)) == ["month", "year"] == kinds(date(2026, 12, 31))
    assert kinds(date(2026, 11, 27)) == [] and kinds(date(2026, 11, 28)) == ["month"]
    assert kinds(date(2027, 2, 26)) == ["month"] and kinds(date(2028, 2, 26)) == []  # kabisa yili
    # bot taklifi: matn hisobot qachon ketganiga mos
    at = lambda *a: monkeypatch.setattr(tg, "now_local", lambda: datetime(*a, tzinfo=tg.TZ))  # noqa: E731
    at(2026, 12, 29, 20)
    assert "/yillik" in tg.offer_message(date(2026, 12, 29)) and "2 kun qoldi" in tg.offer_message(date(2026, 12, 29))
    at(2026, 12, 30, 9)  # server ertalab uyg'ondi
    assert "1 kun qoldi" in tg.offer_message(date(2026, 12, 29)) and tg.due_day() == date(2026, 12, 29)
    at(2027, 1, 1, 9)
    assert "Oy tugadi" in tg.offer_message(date(2026, 12, 31))
    at(2026, 12, 29, 19, 59)
    assert tg.due_day() == date(2026, 12, 28)
    assert "/oylik" in tg.offer_message(date(2026, 11, 28)) and "/yillik" not in tg.offer_message(date(2026, 11, 28))
    assert tg.offer_message(date(2026, 12, 28)) is None
    # oy oxirida joriy davr, boshqa kunlarda oxirgi tugagan davr
    assert reports.default_period("month", date(2026, 12, 30)) == (2026, 12)
    assert reports.default_period("month", date(2027, 1, 1)) == (2026, 12)
    assert reports.default_period("year", date(2027, 1, 1)) == (2026, None)
    assert reports.default_period("year", date(2026, 11, 29)) == (2025, None)


def test_period_report(monkeypatch):
    import io
    from datetime import datetime, timezone

    from openpyxl import load_workbook
    from sqlalchemy import select

    import telegram_bot as tg
    from db import SessionLocal
    from models import Expense, SaleItem, SaleReceipt, StoreTenant, TelegramLink

    sent, docs = [], []
    monkeypatch.setattr(tg, "send", lambda bot, chat_id, text: sent.append((chat_id, text)) or True)
    monkeypatch.setattr(tg, "send_document", lambda bot, chat_id, name, content, caption: docs.append((chat_id, name, content, caption)) or True)
    monkeypatch.setattr(tg, "now_local", lambda: datetime(2026, 12, 29, 20, 0, tzinfo=tg.TZ))

    def board(content):
        return [str(x) for r in load_workbook(io.BytesIO(content))["Dashboard"].iter_rows(values_only=True) for x in r if x is not None]

    def summary(content):
        rows = load_workbook(io.BytesIO(content))["Umumiy"].iter_rows(values_only=True)
        return {r[0]: r[1:] for r in rows if r[0]}

    with TestClient(app) as c:
        H = _login_store(c, "rep1")
        other = _login_store(c, "rep2")
        with SessionLocal() as db:
            sid = db.scalar(select(StoreTenant.id).where(StoreTenant.login == "rep1"))

            def sale(code, when, total, profit, method="Naqd", refunded=0, full=False, seller="", name="Sut", qty=2, back=0):
                r = SaleReceipt(store_id=sid, receipt_code=code, payment_method=method, total_uzs=total, profit_uzs=profit, seller_name=seller,
                                created_at=when, refunded_uzs=refunded, refunded_at=when if full else None)
                db.add(r)
                db.flush()
                db.add(SaleItem(receipt_id=r.id, store_id=sid, sku=name, name=name, qty=qty, line_total_uzs=total + refunded, refunded_qty=back))

            utc = timezone.utc
            sale("R1", datetime(2026, 11, 30, 18, 59, tzinfo=utc), 1000, 400)                       # 30-noyabr 23:59 Toshkent
            sale("R0", datetime(2026, 11, 10, 8, 0, tzinfo=utc), 4000, 800)                         # taqqoslash: 1–29-noyabr
            sale("R2", datetime(2026, 11, 30, 19, 0, tzinfo=utc), 5000, 2000)                       # 1-dekabr 00:00 Toshkent
            sale("R3", datetime(2026, 12, 15, 8, 0, tzinfo=utc), 3000, 1000, "Click/Payme", refunded=3000, seller="Lola", back=1)
            sale("R4", datetime(2026, 12, 16, 8, 0, tzinfo=utc), 0, 0, refunded=9000, full=True, back=2)
            sale("R5", datetime(2026, 12, 20, 8, 0, tzinfo=utc), 2000, 500, name="=1+1")
            sale("R6", datetime(2025, 12, 31, 19, 0, tzinfo=utc), 700, 100)                         # 1-yanvar 2026 Toshkent
            db.add(Expense(store_id=sid, amount_uzs=1500, category="Ijara", spent_on=date(2026, 12, 5)))
            db.add(Expense(store_id=sid, amount_uzs=200, category="Transport", spent_on=date(2026, 3, 5)))
            db.add(TelegramLink(store_id=sid, bot="report", chat_id=777, chat_title="Ega"))
            db.commit()

        assert [o["title"] for o in c.get("/api/store/dashboard", headers=H).json()["report_offers"]] == ["Dekabr 2026", "2026 yil"]
        r = c.get("/api/store/report?period=month&year=2026&month=12", headers=H)
        assert r.status_code == 200, r.text
        assert "hisobot-oylik-2026-12.xlsx" in r.headers["content-disposition"]
        s = summary(r.content)
        assert s["Cheklar soni"][:2] == (3, 1)  # 30-noyabr cheki kirmaydi: 29 kun 29 kun bilan solishtiriladi
        assert s["Tushum, so'm"] == (10000, 4000, "+150.0%")
        assert s["Sof foyda (tannarx ayirilgan), so'm"][:2] == (3500, 800)
        assert s["Toza foyda (xarajatdan keyin), so'm"][:2] == (2000, 800)
        assert s["Qaytarilgan tovarlar summasi, so'm"][0] == 12000
        assert s["Click/Payme"][:2] == (1, 3000) and s["Lola"][:2] == (1, 3000) and s["Do'kon egasi"][:2] == (2, 7000)
        assert any(str(k).startswith("Dastlabki: 29.12.2026") for k in s)
        b = board(r.content)
        assert load_workbook(io.BytesIO(r.content)).sheetnames == ["Dashboard", "Umumiy", "Kunlar", "Tovarlar"]
        assert "• Tushum 10 000 so'm, 3 ta chek. O'tgan oyga (01.11–29.11) nisbatan 150.0% ko'p." in b
        assert "• Eng yaxshi kun: 01.12.2026, tushum 5 000 so'm." in b and "• Eng ko'p sotilgan tovar: Sut, 3 dona." in b
        assert "• Eng katta xarajat: Ijara, 1 500 so'm (barcha xarajatlarning 100.0% qismi)." in b
        assert len(load_workbook(io.BytesIO(r.content))["Dashboard"]._charts) == 4
        # oylik raqamlar paneldagi bilan bir xil
        d = c.get("/api/store/dashboard?period=month&year=2026&month=12", headers=H).json()
        assert (d["revenue_uzs"], d["profit_uzs"], d["net_profit_uzs"]) == (10000, 3500, 2000)
        wb = load_workbook(io.BytesIO(r.content))
        assert wb["Kunlar"].max_row == 31  # sarlavha + 29 kun + jami
        assert [x.value for x in wb["Kunlar"][31]] == ["Jami", 3, 10000, 3500, 1500, 2000]
        goods = {x[0].value: (x[1].value, x[2].value) for x in wb["Tovarlar"].iter_rows(min_row=2)}
        assert goods["Sut"] == (3, 8000) and goods["=1+1"] == (2, 2000)
        assert all(x[0].data_type == "s" for x in wb["Tovarlar"].iter_rows(min_row=2))  # nom formulaga aylanmaydi

        y = summary(c.get("/api/store/report?period=year&year=2026", headers=H).content)
        assert y["Tushum, so'm"][0] == 15700 and y["Xarajatlar, so'm"][0] == 1700

        # boshqa do'kon ma'lumotlari aralashmaydi, noto'g'ri davr rad etiladi
        assert summary(c.get("/api/store/report?period=month&year=2026&month=12", headers=other).content)["Tushum, so'm"][0] == 0
        assert "• Bu davrda savdo bo'lmadi." in board(c.get("/api/store/report?period=year&year=2025", headers=other).content)
        for bad in ("period=month&year=2026", "period=month&year=2026&month=13", "period=month&year=2027&month=1", "period=year&year=2019", "period=week&year=2026"):
            assert c.get("/api/store/report?" + bad, headers=H).status_code in (400, 422), bad
        assert c.get("/api/store/report?period=year&year=2026").status_code == 401

        # 20:00 dagi jadval: kunlik hisobotdan keyin taklif, so'ng buyruq bilan fayl
        assert c.post("/api/internal/daily-report", headers={"X-Cron-Key": "cronkey"}).status_code == 200
        mine = [t for chat, t in sent if chat == 777]
        assert len(mine) == 2 and "/oylik" in mine[1] and "/yillik" in mine[1]
        c.post("/api/internal/daily-report", headers={"X-Cron-Key": "cronkey"})
        assert len([1 for chat, _ in sent if chat == 777]) == 2  # takror chaqiruv qayta yubormaydi
        W = {"X-Telegram-Bot-Api-Secret-Token": "whsecret"}
        for cmd in ("/oylik", "/yillik"):
            c.post("/api/telegram/report", json={"message": {"text": cmd, "chat": {"id": 777}}}, headers=W)
        assert [x[1] for x in docs] == ["hisobot-oylik-2026-12.xlsx", "hisobot-yillik-2026.xlsx"] and "10 000 so'm" in docs[0][3]
        assert all("Qisqa xulosa" in x[3] and len(x[3]) <= 1024 for x in docs)
        c.post("/api/telegram/report", json={"message": {"text": "/oylik", "chat": {"id": 888}}}, headers=W)
        assert len(docs) == 2 and "ulaning" in sent[-1][1]  # ulanmagan chatga hisobot berilmaydi

        # oy tugagach yakuniy hisobot; oddiy kunda taklif yo'q
        monkeypatch.setattr(tg, "now_local", lambda: datetime(2027, 1, 1, 9, 0, tzinfo=tg.TZ))
        assert c.get("/api/store/dashboard", headers=H).json()["report_offers"] == []
        c.post("/api/telegram/report", json={"message": {"text": "/oylik", "chat": {"id": 777}}}, headers=W)
        assert docs[-1][1] == "hisobot-oylik-2026-12.xlsx" and "Yakuniy" in docs[-1][3]
        assert "O'tgan oyga nisbatan 100.0% ko'p" in docs[-1][3]  # tugagan oy to'liq oy bilan: 5000
        c.patch("/api/superadmin/stores/rep1/block", headers=SA)
        c.post("/api/telegram/report", json={"message": {"text": "/oylik", "chat": {"id": 777}}}, headers=W)
        assert len(docs) == 3 and "obuna faol emas" in sent[-1][1]
        c.delete("/api/superadmin/stores/rep1", headers=SA)
        c.delete("/api/superadmin/stores/rep2", headers=SA)


def test_daily_report_schedule(monkeypatch):
    import threading
    from datetime import datetime

    from sqlalchemy import select

    import telegram_bot as tg
    from db import SessionLocal
    from models import TelegramLink

    sent = []
    monkeypatch.setattr(tg, "send", lambda bot, chat_id, text: sent.append((chat_id, text)) or True)
    monkeypatch.setattr(tg, "bot_username", lambda bot: f"test_{bot}_bot")
    at = lambda *a: monkeypatch.setattr(tg, "now_local", lambda: datetime(*a, tzinfo=tg.TZ))  # noqa: E731

    def tick():  # jadvalning bitta aylanishi; xabarlar sonini qaytaradi
        class Once(threading.Event):
            def wait(self, timeout=None):
                self.set()

        before = len(sent)
        tg.scheduler_loop(Once())
        return [t for chat, t in sent[before:] if chat == 901]

    with TestClient(app) as c:
        H = _login_store(c, "sch1")
        at(2026, 12, 27, 16, 0)
        code = c.post("/api/store/bots/report/link-code", headers=H).json()["code"]
        c.post("/api/telegram/report", json={"message": {"text": f"/start {code}", "chat": {"id": 901}}}, headers={"X-Telegram-Bot-Api-Secret-Token": "whsecret"})
        assert tick() == []                      # yangi ulangan chatga eski kun hisoboti ketmaydi
        at(2026, 12, 27, 19, 59)
        assert tick() == []
        at(2026, 12, 27, 20, 0)
        out = tick()
        assert len(out) == 1 and "27.12.2026" in out[0] and "Bugun savdo" in out[0]
        assert tick() == []                      # server qayta ishga tushsa ham takrorlanmaydi
        at(2026, 12, 29, 9, 0)                   # 28-dekabr 20:00 da server uxlab qolgan
        out = tick()
        assert len(out) == 1 and "28.12.2026" in out[0] and "Shu kuni savdo" in out[0]
        at(2026, 12, 29, 20, 1)
        out = tick()
        assert len(out) == 2 and "/oylik" in out[1] and "/yillik" in out[1]
        at(2026, 12, 30, 20, 1)
        assert len(tick()) == 1                  # taklif oyiga bir marta
        at(2027, 1, 30, 20, 1)
        assert len(tick()) == 2
        with SessionLocal() as db:
            link = db.scalar(select(TelegramLink).where(TelegramLink.chat_id == 901))
            assert link.last_report_day == date(2027, 1, 30) and link.last_offer == "2027-01"
        c.patch("/api/superadmin/stores/sch1/block", headers=SA)
        at(2027, 1, 31, 20, 1)
        assert tick() == []
        c.delete("/api/superadmin/stores/sch1", headers=SA)

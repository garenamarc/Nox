import asyncio
import hashlib
import json
import logging
import os
import secrets
import sqlite3
import time
from pathlib import Path

from aiohttp import web
from aiogram import Bot, Dispatcher, F
from aiogram.filters import Command, CommandStart
from aiogram.types import (
    BufferedInputFile,
    CallbackQuery,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    Message,
)

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(message)s")
log = logging.getLogger("shadow_pass")

BOT_TOKEN = os.getenv("BOT_TOKEN", "").strip()
DATABASE_URL = os.getenv("DATABASE_URL", "").strip()
PORT = int(os.getenv("PORT", "10000"))
ADMIN_PIN = os.getenv("ADMIN_PIN", "shadow 2026").strip().lower()
ENV_ALLOWED_ADMINS = [
    x.strip() for x in os.getenv("ALLOWED_ADMIN_IDS", "").split(",") if x.strip().isdigit()
][:1]

MERCHANT_NATCASH = "+509 56466804"
DEFAULT_TELEGRAM_URL = "https://t.me/Kaizen_sensi"
DEFAULT_PANEL_LINK = "https://t.me/Kaizen_sensi"
DEFAULT_VPN_LINK = "https://t.me/Kaizen_sensi"
DEFAULT_VIDEO_LINK = "https://t.me/Kaizen_sensi"

BASE_DIR = Path(__file__).parent
DB_PATH = BASE_DIR / "shadow_pass.db"
HTML_PATH = BASE_DIR / "webapp" / "index.html"

bot: Bot | None = Bot(token=BOT_TOKEN) if BOT_TOKEN else None
dp = Dispatcher()

ADMIN_WIZARDS: dict[int, dict] = {}
PENDING_KEY_DELIVERY: dict[int, int] = {}

UNIFIED_CATALOG = [
    {
        "category": "PASS ANDROID PANEL",
        "kind": "panel",
        "plans": [
            {"id": "android_2j", "duration": "2 jours", "price_htg": 701, "profit_htg": 200, "supplier_htg": 501},
            {"id": "android_7j", "duration": "7 jours", "price_htg": 1178, "profit_htg": 350, "supplier_htg": 828},
            {"id": "android_30j", "duration": "30 jours", "price_htg": 2244, "profit_htg": 650, "supplier_htg": 1594},
            {"id": "android_perm", "duration": "Permanent", "price_htg": 14331, "profit_htg": 2500, "supplier_htg": 11831},
        ],
    },
    {
        "category": "PASS IPHONE PANEL",
        "kind": "panel",
        "plans": [
            {"id": "iphone_1j", "duration": "1 jour", "price_htg": 701, "profit_htg": 200, "supplier_htg": 501},
            {"id": "iphone_7j", "duration": "7 jours", "price_htg": 1178, "profit_htg": 350, "supplier_htg": 828},
            {"id": "iphone_perm", "duration": "Permanent", "price_htg": 14310, "profit_htg": 2500, "supplier_htg": 11810},
        ],
    },
    {
        "category": "PASS ÉMULATEUR PANEL",
        "kind": "panel",
        "plans": [
            {"id": "emu_1j", "duration": "1 jour", "price_htg": 701, "profit_htg": 200, "supplier_htg": 501},
            {"id": "emu_15j", "duration": "15 jours", "price_htg": 1404, "profit_htg": 400, "supplier_htg": 1004},
            {"id": "emu_30j", "duration": "30 jours", "price_htg": 2584, "profit_htg": 750, "supplier_htg": 1834},
            {"id": "emu_perm", "duration": "Permanent", "price_htg": 14331, "profit_htg": 2500, "supplier_htg": 11831},
        ],
    },
]

pg_pool = None


def hash_password(pw: str) -> str:
    return hashlib.sha256(pw.encode("utf-8")).hexdigest()


def get_sqlite() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


async def init_storage():
    global pg_pool
    if DATABASE_URL:
        try:
            import asyncpg
            pg_pool = await asyncpg.create_pool(dsn=DATABASE_URL, min_size=1, max_size=5)
            async with pg_pool.acquire() as conn:
                await conn.execute("""
                    CREATE TABLE IF NOT EXISTS users (
                        id SERIAL PRIMARY KEY,
                        email TEXT UNIQUE NOT NULL,
                        name TEXT NOT NULL,
                        password_hash TEXT NOT NULL,
                        token TEXT UNIQUE NOT NULL,
                        created_at BIGINT NOT NULL
                    );
                    CREATE TABLE IF NOT EXISTS orders (
                        id SERIAL PRIMARY KEY,
                        user_id INTEGER NOT NULL,
                        client_name TEXT NOT NULL,
                        phone TEXT NOT NULL,
                        summary TEXT NOT NULL,
                        items_json TEXT NOT NULL,
                        total_htg DOUBLE PRECISION NOT NULL,
                        profit_htg DOUBLE PRECISION NOT NULL,
                        supplier_htg DOUBLE PRECISION NOT NULL,
                        transcode TEXT NOT NULL,
                        status TEXT NOT NULL,
                        delivered_once INTEGER DEFAULT 0,
                        delivery_html TEXT DEFAULT '',
                        created_at BIGINT NOT NULL
                    );
                    CREATE TABLE IF NOT EXISTS notifications (
                        id SERIAL PRIMARY KEY,
                        user_id INTEGER NOT NULL,
                        title TEXT NOT NULL,
                        message TEXT NOT NULL,
                        delivery TEXT DEFAULT '',
                        created_at BIGINT NOT NULL
                    );
                    CREATE TABLE IF NOT EXISTS gifts (
                        id SERIAL PRIMARY KEY,
                        title TEXT NOT NULL,
                        code TEXT NOT NULL,
                        created_at BIGINT NOT NULL
                    );
                    CREATE TABLE IF NOT EXISTS reviews (
                        id SERIAL PRIMARY KEY,
                        author TEXT NOT NULL,
                        stars INTEGER NOT NULL,
                        comment TEXT NOT NULL,
                        created_at BIGINT NOT NULL
                    );
                    CREATE TABLE IF NOT EXISTS site_config (
                        key TEXT PRIMARY KEY,
                        value TEXT NOT NULL
                    );
                """)
            return
        except Exception as exc:
            log.warning("PostgreSQL indisponible, repli SQLite : %s", exc)
            pg_pool = None

    with get_sqlite() as conn:
        conn.executescript("""
            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                email TEXT UNIQUE NOT NULL,
                name TEXT NOT NULL,
                password_hash TEXT NOT NULL,
                token TEXT UNIQUE NOT NULL,
                created_at INTEGER NOT NULL
            );
            CREATE TABLE IF NOT EXISTS orders (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                client_name TEXT NOT NULL,
                phone TEXT NOT NULL,
                summary TEXT NOT NULL,
                items_json TEXT NOT NULL,
                total_htg REAL NOT NULL,
                profit_htg REAL NOT NULL,
                supplier_htg REAL NOT NULL,
                transcode TEXT NOT NULL,
                status TEXT NOT NULL,
                delivered_once INTEGER DEFAULT 0,
                delivery_html TEXT DEFAULT '',
                created_at INTEGER NOT NULL
            );
            CREATE TABLE IF NOT EXISTS notifications (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                title TEXT NOT NULL,
                message TEXT NOT NULL,
                delivery TEXT DEFAULT '',
                created_at INTEGER NOT NULL
            );
            CREATE TABLE IF NOT EXISTS gifts (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                title TEXT NOT NULL,
                code TEXT NOT NULL,
                created_at INTEGER NOT NULL
            );
            CREATE TABLE IF NOT EXISTS reviews (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                author TEXT NOT NULL,
                stars INTEGER NOT NULL,
                comment TEXT NOT NULL,
                created_at INTEGER NOT NULL
            );
            CREATE TABLE IF NOT EXISTS site_config (
                key TEXT PRIMARY KEY,
                value TEXT NOT NULL
            );
        """)


def _to_pg_sql(sql: str) -> str:
    idx = 0
    out = []
    for ch in sql:
        if ch == "?":
            idx += 1
            out.append(f"${idx}")
        else:
            out.append(ch)
    return "".join(out)


async def db_fetchrow(sql: str, params: tuple = ()):
    if pg_pool:
        async with pg_pool.acquire() as conn:
            row = await conn.fetchrow(_to_pg_sql(sql), *params)
            return dict(row) if row else None
    with get_sqlite() as conn:
        row = conn.execute(sql, params).fetchone()
        return dict(row) if row else None


async def db_fetchall(sql: str, params: tuple = ()) -> list[dict]:
    if pg_pool:
        async with pg_pool.acquire() as conn:
            rows = await conn.fetch(_to_pg_sql(sql), *params)
            return [dict(r) for r in rows]
    with get_sqlite() as conn:
        rows = conn.execute(sql, params).fetchall()
        return [dict(r) for r in rows]


async def db_execute(sql: str, params: tuple = ()) -> int:
    if pg_pool:
        q = sql.strip()
        if q.upper().startswith("INSERT INTO") and "RETURNING" not in q.upper():
            q = q.rstrip(";") + " RETURNING id"
        async with pg_pool.acquire() as conn:
            row = await conn.fetchrow(_to_pg_sql(q), *params)
            return int(row["id"]) if row and "id" in row else 0
    with get_sqlite() as conn:
        cur = conn.execute(sql, params)
        return int(cur.lastrowid or 0)


async def get_cfg(key: str, default: str = "") -> str:
    row = await db_fetchrow("SELECT value FROM site_config WHERE key = ?", (key,))
    return row["value"] if row else default


async def set_cfg(key: str, value: str):
    if pg_pool:
        await db_execute(
            "INSERT INTO site_config (key, value) VALUES (?, ?) ON CONFLICT (key) DO UPDATE SET value = EXCLUDED.value",
            (key, value),
        )
    else:
        await db_execute(
            "INSERT INTO site_config (key, value) VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET value = excluded.value",
            (key, value),
        )


async def get_catalog() -> list[dict]:
    raw = await get_cfg("catalog_json", "")
    if raw:
        try:
            data = json.loads(raw)
            if isinstance(data, list) and data:
                return data
        except Exception:
            pass
    return UNIFIED_CATALOG


def match_plan(catalog: list[dict], category: str, duration: str) -> tuple[dict | None, str]:
    for cat in catalog:
        if cat.get("category") == category:
            kind = cat.get("kind", "panel")
            for p in cat.get("plans", []):
                if p.get("duration") == duration:
                    return p, kind
    return None, "panel"


def get_authorized_admin() -> str | None:
    if ENV_ALLOWED_ADMINS:
        return ENV_ALLOWED_ADMINS[0]
    return None


def is_admin(chat_id: int) -> bool:
    adm = get_authorized_admin()
    return adm is not None and str(chat_id) == adm


def build_delivery_html(kind: str, duration: str, main_link: str, video_link: str, panel_key: str = "") -> str:
    if kind == "vpn":
        return (
            f"<div><strong>Lien du VPN</strong> : <a href='{main_link}' target='_blank' style='color:#f5c451;'>{main_link}</a></div>"
            f"<div style='margin-top:6px;'><strong>Voici le lien de la vidéo pour savoir comment activer votre panel ou VPN</strong> : <a href='{video_link}' target='_blank' style='color:#f5c451;'>{video_link}</a></div>"
        )
    key_display = f"{panel_key} (Durée : {duration})" if panel_key else f"Durée : {duration}"
    return (
        f"<div><strong>Lien du Panel</strong> : <a href='{main_link}' target='_blank' style='color:#f5c451;'>{main_link}</a></div>"
        f"<div style='margin-top:4px;'><strong>Key du Panel</strong> : <span>{key_display}</span></div>"
        f"<div style='margin-top:6px;'><strong>Voici le lien de la vidéo pour savoir comment activer votre panel ou VPN</strong> : <a href='{video_link}' target='_blank' style='color:#f5c451;'>{video_link}</a></div>"
    )


def admin_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(text="📊 FINANCES", callback_data="adm:stats"),
                InlineKeyboardButton(text="🎁 Cadeau Pass", callback_data="adm:gift"),
            ],
            [
                InlineKeyboardButton(text="🔗 Liens", callback_data="adm:links"),
                InlineKeyboardButton(text="📢 Annonce", callback_data="adm:annonce"),
            ],
            [
                InlineKeyboardButton(text="📦 Commandes", callback_data="adm:orders"),
                InlineKeyboardButton(text="💾 Export JSON", callback_data="adm:export"),
            ],
        ]
    )


async def notify_admin_new_order(order_id: int, client_name: str, phone: str, summary: str, total_htg: float, transcode: str, date_label: str, photo_bytes: bytes | None, photo_name: str):
    if not bot:
        return
    adm = get_authorized_admin()
    if not adm:
        return
    kb = InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(text="Approuver", callback_data=f"ord:approve:{order_id}"),
                InlineKeyboardButton(text="Refuser", callback_data=f"ord:reject:{order_id}"),
            ]
        ]
    )
    txt = (
        f"🆕 Commande #{order_id} ({date_label})\n"
        f"• Client : {client_name}\n"
        f"• Numéro NatCash : {phone} (vers {MERCHANT_NATCASH})\n"
        f"• Articles : {summary}\n"
        f"• Montant : {total_htg:.0f} HTG\n"
        f"• Transcode (12 chiffres) : {transcode}"
    )
    try:
        if photo_bytes:
            await bot.send_photo(chat_id=int(adm), photo=BufferedInputFile(photo_bytes, filename=photo_name), caption=txt[:1020], reply_markup=kb)
        else:
            await bot.send_message(chat_id=int(adm), text=txt, reply_markup=kb)
    except Exception as exc:
        log.warning("Erreur envoi commande admin : %s", exc)


# ───────────────────────────── Routes HTTP ─────────────────────────────
async def handle_index(request: web.Request):
    if HTML_PATH.exists():
        return web.FileResponse(HTML_PATH)
    return web.Response(text="SHADOW PASS prêt", status=200)


async def handle_health(request: web.Request):
    return web.Response(text="OK", status=200)


async def api_register(request: web.Request):
    data = await request.json()
    email = (data.get("email") or "").strip().lower()
    name = (data.get("name") or "").strip()
    password = data.get("password") or ""
    if "@" not in email or len(name) < 2 or len(password) < 4:
        return web.json_response({"ok": False, "error": "E-mail, nom/identifiant et mot de passe (min. 4 caractères) requis."}, status=400)
    existing = await db_fetchrow("SELECT id FROM users WHERE email = ?", (email,))
    if existing:
        return web.json_response({"ok": False, "error": "Cet e-mail existe déjà."}, status=400)
    token = secrets.token_urlsafe(24)
    now = int(time.time())
    uid = await db_execute(
        "INSERT INTO users (email, name, password_hash, token, created_at) VALUES (?, ?, ?, ?, ?)",
        (email, name, hash_password(password), token, now),
    )
    return web.json_response({"ok": True, "token": token, "user": {"id": uid, "email": email, "name": name}})


async def api_login(request: web.Request):
    data = await request.json()
    email = (data.get("email") or "").strip().lower()
    password = data.get("password") or ""
    row = await db_fetchrow("SELECT id, email, name, password_hash, token FROM users WHERE email = ?", (email,))
    if not row or row["password_hash"] != hash_password(password):
        return web.json_response({"ok": False, "error": "Identifiants invalides."}, status=401)
    return web.json_response({"ok": True, "token": row["token"], "user": {"id": row["id"], "email": row["email"], "name": row["name"]}})


async def api_me(request: web.Request):
    token = request.headers.get("Authorization", "").replace("Bearer ", "").strip()
    if not token:
        return web.json_response({"ok": False}, status=401)
    row = await db_fetchrow("SELECT id, email, name FROM users WHERE token = ?", (token,))
    if not row:
        return web.json_response({"ok": False}, status=401)
    return web.json_response({"ok": True, "user": row})


async def api_state(request: web.Request):
    gifts = await db_fetchall("SELECT id, title, code FROM gifts ORDER BY id DESC")
    reviews = await db_fetchall("SELECT id, author, stars, comment, created_at FROM reviews ORDER BY id DESC LIMIT 50")
    rev_formatted = [
        {
            "id": r["id"],
            "author": r["author"],
            "stars": int(r["stars"]),
            "comment": r["comment"],
            "date": time.strftime("%d/%m/%Y %H:%M", time.localtime(int(r["created_at"]))),
        }
        for r in reviews
    ]
    total_stars = sum(int(r["stars"]) for r in reviews)
    return web.json_response({
        "ok": True,
        "announcement": await get_cfg("announcement", "SHADOW PASS — Pass Android Panel, Pass iPhone Panel & Pass Émulateur Panel · NatCash +509 56466804."),
        "telegramUrl": await get_cfg("telegram_url", DEFAULT_TELEGRAM_URL),
        "gifts": gifts,
        "reviews": rev_formatted,
        "totalStars": total_stars,
        "totalReviews": len(reviews),
    })


async def api_create_order(request: web.Request):
    token = request.headers.get("Authorization", "").replace("Bearer ", "").strip()
    user = await db_fetchrow("SELECT id, name FROM users WHERE token = ?", (token,))
    if not user:
        return web.json_response({"ok": False, "error": "Connexion requise."}, status=401)

    photo_bytes = None
    photo_name = "preuve.jpg"
    fields: dict[str, str] = {}

    if request.content_type.startswith("multipart/"):
        reader = await request.multipart()
        while True:
            part = await reader.next()
            if part is None:
                break
            if part.filename:
                raw = await part.read(decode=False)
                if raw:
                    photo_bytes = raw
                    photo_name = part.filename
            else:
                fields[part.name] = (await part.text()).strip()
    else:
        fields = await request.json()

    client_name = (fields.get("client_name") or user["name"]).strip()
    phone = "".join(ch for ch in (fields.get("phone") or "") if ch.isdigit())
    transcode = "".join(ch for ch in (fields.get("transcode") or "") if ch.isdigit())
    raw_items = fields.get("items_json") or "[]"
    items = json.loads(raw_items) if isinstance(raw_items, str) else raw_items

    if len(client_name) < 2 or len(phone) != 8:
        return web.json_response({"ok": False, "error": "Nom du client et numéro NatCash à 8 chiffres requis."}, status=400)
    if len(transcode) != 12:
        return web.json_response({"ok": False, "error": "Le transcode NatCash doit comporter 12 chiffres."}, status=400)
    if not isinstance(items, list) or not items:
        return web.json_response({"ok": False, "error": "Panier vide."}, status=400)

    catalog = await get_catalog()
    total_htg = 0.0
    profit_htg = 0.0
    supplier_htg = 0.0
    parts = []

    for it in items:
        cat = str(it.get("category") or "")
        dur = str(it.get("duration") or "")
        qty = max(1, int(it.get("qty") or 1))
        plan, _ = match_plan(catalog, cat, dur)
        if not plan:
            return web.json_response({"ok": False, "error": f"Offre invalide : {cat} ({dur})."}, status=400)
        total_htg += float(plan["price_htg"]) * qty
        profit_htg += float(plan.get("profit_htg", 0)) * qty
        supplier_htg += float(plan.get("supplier_htg", 0)) * qty
        parts.append(f"{cat} ({dur}) x{qty}")

    summary = ", ".join(parts)
    now = int(time.time())
    date_label = time.strftime("%d/%m/%Y %H:%M", time.localtime(now))

    order_id = await db_execute(
        """
        INSERT INTO orders (user_id, client_name, phone, summary, items_json, total_htg, profit_htg, supplier_htg, transcode, status, delivered_once, delivery_html, created_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'En attente', 0, '', ?)
        """,
        (user["id"], client_name, phone, summary, json.dumps(items, ensure_ascii=False), total_htg, profit_htg, supplier_htg, transcode, now),
    )

    asyncio.create_task(notify_admin_new_order(order_id, client_name, phone, summary, total_htg, transcode, date_label, photo_bytes, photo_name))
    return web.json_response({"ok": True, "orderId": order_id, "createdAtLabel": date_label})


async def api_client_orders(request: web.Request):
    token = request.headers.get("Authorization", "").replace("Bearer ", "").strip()
    user = await db_fetchrow("SELECT id FROM users WHERE token = ?", (token,))
    if not user:
        return web.json_response({"ok": False}, status=401)

    rows = await db_fetchall("SELECT * FROM orders WHERE user_id = ? ORDER BY id DESC", (user["id"],))
    notifs = await db_fetchall("SELECT * FROM notifications WHERE user_id = ? ORDER BY id DESC LIMIT 30", (user["id"],))

    formatted_orders = []
    for r in rows:
        is_approved = r["status"] in ("Approuvé", "Livré")
        formatted_orders.append({
            "id": r["id"],
            "summary": r["summary"],
            "total_htg": r["total_htg"],
            "transcode": r["transcode"],
            "status": r["status"],
            "waitingMessage": "Paiement approuvé — veuillez patienter quelques instants pour recevoir votre accès." if r["status"] == "Approuvé" else "",
            "deliveryHtml": r["delivery_html"] if is_approved and r["delivery_html"] else "",
            "date": time.strftime("%d/%m/%Y %H:%M", time.localtime(int(r["created_at"]))),
        })

    formatted_notifs = [
        {
            "id": n["id"],
            "title": n["title"],
            "message": n["message"],
            "delivery": n["delivery"] or "",
            "date": time.strftime("%d/%m/%Y %H:%M", time.localtime(int(n["created_at"]))),
        }
        for n in notifs
    ]
    return web.json_response({"ok": True, "orders": formatted_orders, "notifications": formatted_notifs})


async def api_create_review(request: web.Request):
    data = await request.json()
    author = (data.get("author") or "").strip()
    comment = (data.get("comment") or "").strip()
    stars = int(data.get("stars") or 5)
    if not author or not comment or stars < 1 or stars > 5:
        return web.json_response({"ok": False, "error": "Auteur, commentaire et note (1 à 5 étoiles) requis."}, status=400)
    await db_execute("INSERT INTO reviews (author, stars, comment, created_at) VALUES (?, ?, ?, ?)", (author[:50], stars, comment[:400], int(time.time())))
    reviews = await db_fetchall("SELECT id, author, stars, comment, created_at FROM reviews ORDER BY id DESC LIMIT 50")
    rev_formatted = [
        {"id": r["id"], "author": r["author"], "stars": int(r["stars"]), "comment": r["comment"], "date": time.strftime("%d/%m/%Y %H:%M", time.localtime(int(r["created_at"])))}
        for r in reviews
    ]
    return web.json_response({"ok": True, "reviews": rev_formatted, "totalStars": sum(int(r["stars"]) for r in reviews), "totalReviews": len(reviews)})


# ───────────────────────────── Bot Telegram Admin ─────────────────────────────
@dp.message(CommandStart())
@dp.message(Command("menu"))
async def cmd_menu(message: Message):
    if not is_admin(message.chat.id):
        await message.answer("🔒 Accès refusé.")
        return
    await message.answer("🎛️ Menu SHADOW PASS :", reply_markup=admin_keyboard())


@dp.message(Command("admin"))
async def cmd_admin(message: Message):
    code = (message.text or "")[len("/admin"):].strip().lower()
    if code != ADMIN_PIN:
        await message.answer("🔒 PIN invalide.")
        return
    await message.answer(f"✅ Admin vérifié (ID : {message.chat.id}).", reply_markup=admin_keyboard())


@dp.callback_query(F.data.startswith("ord:"))
async def cb_order_action(callback: CallbackQuery):
    if not is_admin(callback.message.chat.id):
        await callback.answer("Accès refusé.", show_alert=True)
        return
    _, action, order_id_str = callback.data.split(":", 2)
    order_id = int(order_id_str)
    order = await db_fetchrow("SELECT * FROM orders WHERE id = ?", (order_id,))
    if not order:
        await callback.answer("Commande introuvable.")
        return
    if int(order["delivered_once"] or 0) == 1:
        await callback.answer("Commande déjà livrée.", show_alert=True)
        return

    now = int(time.time())
    if action == "reject":
        await db_execute("UPDATE orders SET status = 'Refusé' WHERE id = ?", (order_id,))
        await db_execute(
            "INSERT INTO notifications (user_id, title, message, delivery, created_at) VALUES (?, ?, ?, '', ?)",
            (order["user_id"], f"Commande #{order_id} refusée", "Votre paiement n'a pas pu être validé.", now),
        )
        await callback.answer("Refusée.")
        return

    await db_execute("UPDATE orders SET status = 'Approuvé' WHERE id = ?", (order_id,))
    await db_execute(
        "INSERT INTO notifications (user_id, title, message, delivery, created_at) VALUES (?, ?, ?, '', ?)",
        (order["user_id"], f"Commande #{order_id} approuvée", "Paiement approuvé : veuillez patienter quelques instants pour recevoir votre accès.", now),
    )

    is_vpn = "VPN" in (order["summary"] or "").upper() and "PANEL" not in (order["summary"] or "").upper()
    if is_vpn:
        vpn_link = await get_cfg("default_vpn_link", DEFAULT_VPN_LINK)
        vid_link = await get_cfg("default_video_link", DEFAULT_VIDEO_LINK)
        html_deliv = build_delivery_html("vpn", "Permanent", vpn_link, vid_link)
        await db_execute("UPDATE orders SET status = 'Livré', delivered_once = 1, delivery_html = ? WHERE id = ?", (html_deliv, order_id))
        await db_execute(
            "INSERT INTO notifications (user_id, title, message, delivery, created_at) VALUES (?, ?, ?, ?, ?)",
            (order["user_id"], f"Livraison VPN #{order_id}", "Votre accès VPN est disponible.", html_deliv, now),
        )
        await callback.answer("VPN approuvé et livré.")
        await callback.message.answer(f"✅ Commande VPN #{order_id} approuvée et livrée au client.")
    else:
        PENDING_KEY_DELIVERY[callback.message.chat.id] = order_id
        await callback.answer("Approuvé — entrez la Key du Panel.")
        await callback.message.answer(f"✅ Commande Panel #{order_id} approuvée. Veuillez envoyer la **Key du Panel** :")


@dp.callback_query(F.data.startswith("adm:"))
async def cb_admin_menu(callback: CallbackQuery):
    if not is_admin(callback.message.chat.id):
        await callback.answer("Accès refusé.", show_alert=True)
        return
    act = callback.data.split(":", 1)[1]
    cid = callback.message.chat.id
    await callback.answer()

    if act == "stats":
        row = await db_fetchrow("""
            SELECT
                COUNT(*) AS nb,
                COALESCE(SUM(total_htg), 0) AS ca,
                COALESCE(SUM(profit_htg), 0) AS benef,
                COALESCE(SUM(supplier_htg), 0) AS four
            FROM orders WHERE status IN ('Approuvé', 'Livré')
        """)
        distinct_row = await db_fetchrow("SELECT COUNT(DISTINCT user_id) AS nb_clients FROM orders WHERE status IN ('Approuvé', 'Livré')")
        await callback.message.answer(
            "📊 FINANCES SHADOW PASS (commandes approuvées)\n"
            f"• Commandes approuvées : {int(row['nb'])}\n"
            f"• Clients distincts : {int(distinct_row['nb_clients'])}\n"
            f"• Total encaissé : {float(row['ca']):.0f} HTG\n"
            f"• Bénéfice net privé admin : {float(row['benef']):.0f} HTG\n"
            f"• Coût fournisseur : {float(row['four']):.0f} HTG",
            reply_markup=admin_keyboard(),
        )
    elif act == "gift":
        ADMIN_WIZARDS[cid] = {"mode": "gift", "step": "title", "data": {}}
        await callback.message.answer("🎁 Titre du Cadeau Pass public :")
    elif act == "links":
        ADMIN_WIZARDS[cid] = {"mode": "links", "step": "main", "data": {}}
        await callback.message.answer("🔗 Envoyez le lien du Panel / VPN :")
    elif act == "annonce":
        ADMIN_WIZARDS[cid] = {"mode": "annonce", "step": "text", "data": {}}
        await callback.message.answer("📢 Envoyez la nouvelle annonce :")
    elif act == "orders":
        rows = await db_fetchall("SELECT id, client_name, summary, total_htg, transcode, status FROM orders ORDER BY id DESC LIMIT 10")
        txt = "\n".join([f"#{r['id']} {r['client_name']} — {r['summary']} ({float(r['total_htg']):.0f} HTG) [{r['status']}]" for r in rows]) or "Aucune commande."
        await callback.message.answer(f"📦 Commandes récentes :\n{txt}", reply_markup=admin_keyboard())
    elif act == "export":
        payload = {
            "users": await db_fetchall("SELECT id, email, name, created_at FROM users"),
            "orders": await db_fetchall("SELECT * FROM orders"),
            "gifts": await db_fetchall("SELECT * FROM gifts"),
            "reviews": await db_fetchall("SELECT * FROM reviews"),
        }
        doc = BufferedInputFile(json.dumps(payload, ensure_ascii=False, indent=2).encode("utf-8"), filename="shadow_pass_backup.json")
        await callback.message.answer_document(document=doc, caption="💾 Export JSON SHADOW PASS")


@dp.message()
async def handle_admin_text(message: Message):
    if not is_admin(message.chat.id):
        return
    cid = message.chat.id
    txt = (message.text or "").strip()

    if cid in PENDING_KEY_DELIVERY:
        order_id = PENDING_KEY_DELIVERY.pop(cid)
        order = await db_fetchrow("SELECT * FROM orders WHERE id = ?", (order_id,))
        if not order or int(order["delivered_once"] or 0) == 1:
            return
        dur = "Permanent"
        for d_lbl in ("1 jour", "2 jours", "7 jours", "15 jours", "30 jours", "Permanent"):
            if d_lbl in (order["summary"] or ""):
                dur = d_lbl
                break
        panel_link = await get_cfg("default_panel_link", DEFAULT_PANEL_LINK)
        video_link = await get_cfg("default_video_link", DEFAULT_VIDEO_LINK)
        html_deliv = build_delivery_html("panel", dur, panel_link, video_link, panel_key=txt)
        now = int(time.time())
        await db_execute("UPDATE orders SET status = 'Livré', delivered_once = 1, delivery_html = ? WHERE id = ?", (html_deliv, order_id))
        await db_execute(
            "INSERT INTO notifications (user_id, title, message, delivery, created_at) VALUES (?, ?, ?, ?, ?)",
            (order["user_id"], f"Key Panel #{order_id} livrée", f"Votre Key ({txt} — Durée : {dur}) est disponible.", html_deliv, now),
        )
        await message.answer(f"✅ Key livrée pour la commande #{order_id}.", reply_markup=admin_keyboard())
        return

    wiz = ADMIN_WIZARDS.get(cid)
    if not wiz:
        return

    mode = wiz["mode"]
    step = wiz["step"]
    data = wiz["data"]

    if mode == "annonce":
        ADMIN_WIZARDS.pop(cid, None)
        await set_cfg("announcement", txt)
        await message.answer("✅ Annonce mise à jour.", reply_markup=admin_keyboard())
    elif mode == "links":
        if step == "main":
            data["main"] = txt
            wiz["step"] = "video"
            await message.answer("🎬 Envoyez maintenant le lien de la vidéo d'activation :")
        else:
            ADMIN_WIZARDS.pop(cid, None)
            await set_cfg("default_panel_link", data["main"])
            await set_cfg("default_vpn_link", data["main"])
            await set_cfg("default_video_link", txt)
            await message.answer("✅ Liens enregistrés.", reply_markup=admin_keyboard())
    elif mode == "gift":
        if step == "title":
            data["title"] = txt
            wiz["step"] = "code"
            await message.answer("🔑 Envoyez la clé ou le code cadeau public :")
        else:
            ADMIN_WIZARDS.pop(cid, None)
            await db_execute("INSERT INTO gifts (title, code, created_at) VALUES (?, ?, ?)", (data["title"], txt, int(time.time())))
            await message.answer("🎁 Cadeau Pass publié pour tous les clients.", reply_markup=admin_keyboard())


async def run_bot():
    if not bot:
        return
    while True:
        try:
            await dp.start_polling(bot, drop_pending_updates=True)
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            log.warning("Reconnexion bot dans 4s : %s", exc)
            await asyncio.sleep(4)


async def main():
    await init_storage()
    app = web.Application(client_max_size=10 * 1024 * 1024)
    app.router.add_get("/", handle_index)
    app.router.add_get("/health", handle_health)
    app.router.add_post("/api/auth/register", api_register)
    app.router.add_post("/api/auth/login", api_login)
    app.router.add_get("/api/auth/me", api_me)
    app.router.add_get("/api/state", api_state)
    app.router.add_post("/api/orders", api_create_order)
    app.router.add_get("/api/client/orders", api_client_orders)
    app.router.add_post("/api/reviews", api_create_review)

    runner = web.AppRunner(app)
    await runner.setup()
    await web.TCPSite(runner, "0.0.0.0", PORT).start()
    log.info("SHADOW PASS en ligne sur le port %s", PORT)
    await run_bot()


if __name__ == "__main__":
    asyncio.run(main())

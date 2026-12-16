import asyncio
import hashlib
import json
import logging
import os
import secrets
import sqlite3
import time
from pathlib import Path
from urllib.parse import urlencode
from urllib.request import urlopen

from aiohttp import web
from aiogram import Bot, Dispatcher, F
from aiogram.filters import Command, CommandStart
from aiogram.types import (
    BufferedInputFile,
    CallbackQuery,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    KeyboardButton,
    Message,
    ReplyKeyboardMarkup,
)

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(message)s")
log = logging.getLogger("shadow_pass")

BOT_TOKEN = os.getenv("BOT_TOKEN", "").strip()
DATABASE_URL = os.getenv("DATABASE_URL", "").strip()
GOOGLE_CLIENT_ID = os.getenv("GOOGLE_CLIENT_ID", "").strip()
PORT = int(os.getenv("PORT", "10000"))
ADMIN_PIN = os.getenv("ADMIN_PIN", "shadow 2026").strip().lower()
ENV_ALLOWED_ADMINS = [
    x.strip() for x in os.getenv("ALLOWED_ADMIN_IDS", "").split(",") if x.strip().isdigit()
][:1]

MERCHANT_NATCASH = "+509 56466804"
DEFAULT_TELEGRAM_URL = "https://t.me/Kaizen_sensi"
DEFAULT_VPN_LINK = "https://t.me/Kaizen_sensi"
DEFAULT_PANEL_LINK = "https://t.me/Kaizen_sensi"
DEFAULT_VIDEO_LINK = "https://t.me/Kaizen_sensi"
DEFAULT_INSTRUCTIONS = "Suivez la vidéo d'installation et activez votre accès avec attention."
DAILY_BACKUP_SECONDS = 86400

BASE_DIR = Path(__file__).parent
DB_PATH = BASE_DIR / "shadow_pass.db"
MEDIA_DIR = BASE_DIR / "uploads"
MEDIA_DIR.mkdir(exist_ok=True)


def resolve_html_path() -> Path | None:
    for p in (BASE_DIR / "web-app" / "index.html", BASE_DIR / "webapp" / "index.html", BASE_DIR / "index.html"):
        if p.exists():
            return p
    return None


bot: Bot | None = Bot(token=BOT_TOKEN) if BOT_TOKEN else None
dp = Dispatcher()

ADMIN_WIZARDS: dict[int, dict] = {}
PENDING_PANEL_KEY: dict[int, dict] = {}
PENDING_RESTORE_ADMIN: set[int] = set()
REVIEW_SPAM_GUARD: dict[str, int] = {}

OFFICIAL_CATALOG = [
    {
        "category": "PASS ANDROID PANEL",
        "kind": "panel",
        "device_group": "android",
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
        "device_group": "iphone",
        "plans": [
            {"id": "iphone_1j", "duration": "1 jour", "price_htg": 701, "profit_htg": 200, "supplier_htg": 501},
            {"id": "iphone_7j", "duration": "7 jours", "price_htg": 1178, "profit_htg": 350, "supplier_htg": 828},
            {"id": "iphone_perm", "duration": "Permanent", "price_htg": 14310, "profit_htg": 2500, "supplier_htg": 11810},
        ],
    },
    {
        "category": "PASS ÉMULATEUR PANEL",
        "kind": "panel",
        "device_group": "emulator",
        "plans": [
            {"id": "emu_1j", "duration": "1 jour", "price_htg": 701, "profit_htg": 200, "supplier_htg": 501},
            {"id": "emu_15j", "duration": "15 jours", "price_htg": 1404, "profit_htg": 400, "supplier_htg": 1004},
            {"id": "emu_30j", "duration": "30 jours", "price_htg": 2584, "profit_htg": 750, "supplier_htg": 1834},
            {"id": "emu_perm", "duration": "Permanent", "price_htg": 14331, "profit_htg": 2500, "supplier_htg": 11831},
        ],
    },
    {
        "category": "VPN",
        "kind": "vpn",
        "device_group": "vpn",
        "plans": [
            {"id": "vpn_std_android_1j", "label": "Standard Android", "duration": "1 jour", "price_htg": 405, "profit_htg": 120, "supplier_htg": 285},
            {"id": "vpn_std_android_7j", "label": "Standard Android", "duration": "7 jours", "price_htg": 405, "profit_htg": 120, "supplier_htg": 285},
            {"id": "vpn_std_iphone_1j", "label": "Standard iPhone", "duration": "1 jour", "price_htg": 450, "profit_htg": 130, "supplier_htg": 320},
            {"id": "vpn_std_iphone_7j", "label": "Standard iPhone", "duration": "7 jours", "price_htg": 450, "profit_htg": 130, "supplier_htg": 320},
            {"id": "vpn_vip_android_1j", "label": "VIP Pro Android", "duration": "1 jour", "price_htg": 600, "profit_htg": 180, "supplier_htg": 420},
            {"id": "vpn_vip_android_7j", "label": "VIP Pro Android", "duration": "7 jours", "price_htg": 600, "profit_htg": 180, "supplier_htg": 420},
            {"id": "vpn_vip_iphone_1j", "label": "VIP Pro iPhone", "duration": "1 jour", "price_htg": 650, "profit_htg": 200, "supplier_htg": 450},
            {"id": "vpn_vip_iphone_7j", "label": "VIP Pro iPhone", "duration": "7 jours", "price_htg": 650, "profit_htg": 200, "supplier_htg": 450},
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
                        provider TEXT DEFAULT 'email',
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
                        proof_path TEXT DEFAULT '',
                        status TEXT NOT NULL,
                        delivered_once INTEGER DEFAULT 0,
                        delivery_json TEXT DEFAULT '',
                        created_at BIGINT NOT NULL
                    );
                    CREATE TABLE IF NOT EXISTS notifications (
                        id SERIAL PRIMARY KEY,
                        user_id INTEGER NOT NULL,
                        title TEXT NOT NULL,
                        message TEXT NOT NULL,
                        delivery_json TEXT DEFAULT '',
                        created_at BIGINT NOT NULL
                    );
                    CREATE TABLE IF NOT EXISTS gifts (
                        id SERIAL PRIMARY KEY,
                        title TEXT NOT NULL,
                        code TEXT NOT NULL,
                        validity TEXT DEFAULT 'Actif',
                        created_at BIGINT NOT NULL
                    );
                    CREATE TABLE IF NOT EXISTS reviews (
                        id SERIAL PRIMARY KEY,
                        author TEXT NOT NULL,
                        stars INTEGER NOT NULL,
                        comment TEXT NOT NULL,
                        approved INTEGER DEFAULT 1,
                        created_at BIGINT NOT NULL
                    );
                    CREATE TABLE IF NOT EXISTS site_config (
                        key TEXT PRIMARY KEY,
                        value TEXT NOT NULL
                    );
                """)
                await conn.execute("ALTER TABLE users ADD COLUMN IF NOT EXISTS provider TEXT DEFAULT 'email'")
                await conn.execute("ALTER TABLE orders ADD COLUMN IF NOT EXISTS proof_path TEXT DEFAULT ''")
                await conn.execute("ALTER TABLE gifts ADD COLUMN IF NOT EXISTS validity TEXT DEFAULT 'Actif'")
                await conn.execute("ALTER TABLE reviews ADD COLUMN IF NOT EXISTS approved INTEGER DEFAULT 1")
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
                provider TEXT DEFAULT 'email',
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
                proof_path TEXT DEFAULT '',
                status TEXT NOT NULL,
                delivered_once INTEGER DEFAULT 0,
                delivery_json TEXT DEFAULT '',
                created_at INTEGER NOT NULL
            );
            CREATE TABLE IF NOT EXISTS notifications (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                title TEXT NOT NULL,
                message TEXT NOT NULL,
                delivery_json TEXT DEFAULT '',
                created_at INTEGER NOT NULL
            );
            CREATE TABLE IF NOT EXISTS gifts (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                title TEXT NOT NULL,
                code TEXT NOT NULL,
                validity TEXT DEFAULT 'Actif',
                created_at INTEGER NOT NULL
            );
            CREATE TABLE IF NOT EXISTS reviews (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                author TEXT NOT NULL,
                stars INTEGER NOT NULL,
                comment TEXT NOT NULL,
                approved INTEGER DEFAULT 1,
                created_at INTEGER NOT NULL
            );
            CREATE TABLE IF NOT EXISTS site_config (
                key TEXT PRIMARY KEY,
                value TEXT NOT NULL
            );
        """)


def _to_pg(sql: str) -> str:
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
            row = await conn.fetchrow(_to_pg(sql), *params)
            return dict(row) if row else None
    with get_sqlite() as conn:
        row = conn.execute(sql, params).fetchone()
        return dict(row) if row else None


async def db_fetchall(sql: str, params: tuple = ()) -> list[dict]:
    if pg_pool:
        async with pg_pool.acquire() as conn:
            rows = await conn.fetch(_to_pg(sql), *params)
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
            row = await conn.fetchrow(_to_pg(q), *params)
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
    return OFFICIAL_CATALOG


def find_plan(catalog: list[dict], plan_id: str, category: str, duration: str) -> tuple[dict | None, dict | None]:
    for cat in catalog:
        if cat.get("category") == category:
            for p in cat.get("plans", []):
                if plan_id and p.get("id") == plan_id:
                    return p, cat
                if p.get("duration") == duration and not plan_id:
                    return p, cat
            for p in cat.get("plans", []):
                if p.get("duration") == duration:
                    return p, cat
    return None, None


def get_authorized_admin() -> str | None:
    return ENV_ALLOWED_ADMINS[0] if ENV_ALLOWED_ADMINS else None


def is_admin(chat_id: int) -> bool:
    adm = get_authorized_admin()
    return adm is not None and str(chat_id) == adm


def admin_reply_keyboard() -> ReplyKeyboardMarkup:
    return ReplyKeyboardMarkup(
        keyboard=[
            [KeyboardButton(text="🎁 Cadeau Pass"), KeyboardButton(text="🔗 Lien / Vidéo")],
            [KeyboardButton(text="📢 Annonce"), KeyboardButton(text="📊 Finances")],
            [KeyboardButton(text="📦 Commandes"), KeyboardButton(text="💾 Sauvegarde")],
        ],
        resize_keyboard=True,
        is_persistent=True,
    )


def save_restore_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(text="📤 Export", callback_data="bkp:export"),
                InlineKeyboardButton(text="📥 Restore", callback_data="bkp:restore"),
            ]
        ]
    )


async def build_full_backup_dict() -> dict:
    return {
        "exported_at": int(time.time()),
        "users": await db_fetchall("SELECT * FROM users"),
        "orders": await db_fetchall("SELECT * FROM orders"),
        "notifications": await db_fetchall("SELECT * FROM notifications"),
        "gifts": await db_fetchall("SELECT * FROM gifts"),
        "reviews": await db_fetchall("SELECT * FROM reviews"),
        "site_config": await db_fetchall("SELECT * FROM site_config"),
    }


async def restore_full_backup_dict(raw: dict) -> tuple[int, int, int, int]:
    if not isinstance(raw, dict):
        raise ValueError("Format de sauvegarde invalide.")

    for c in raw.get("site_config", []):
        k = str(c.get("key") or "").strip()
        if k:
            await set_cfg(k, str(c.get("value") or ""))

    users_count = 0
    for u in raw.get("users", []):
        email = str(u.get("email") or "").strip().lower()
        name = str(u.get("name") or "").strip()
        token = str(u.get("token") or "").strip() or secrets.token_urlsafe(24)
        pw_hash = str(u.get("password_hash") or "").strip() or hash_password(secrets.token_hex(8))
        provider = str(u.get("provider") or "email").strip()
        created_at = int(u.get("created_at") or time.time())
        if email and name:
            existing = await db_fetchrow("SELECT id FROM users WHERE email = ?", (email,))
            if existing:
                await db_execute("UPDATE users SET name = ? WHERE id = ?", (name, existing["id"]))
            else:
                await db_execute(
                    "INSERT INTO users (email, name, password_hash, provider, token, created_at) VALUES (?, ?, ?, ?, ?, ?)",
                    (email, name, pw_hash, provider, token, created_at),
                )
            users_count += 1

    email_to_uid = {
        str(r["email"]).strip().lower(): int(r["id"])
        for r in await db_fetchall("SELECT id, email FROM users")
    }
    old_uid_to_email = {
        int(u["id"]): str(u.get("email") or "").strip().lower()
        for u in raw.get("users", [])
        if u.get("id") is not None and u.get("email")
    }

    orders_count = 0
    for o in raw.get("orders", []):
        em = old_uid_to_email.get(int(o.get("user_id") or 0))
        uid = email_to_uid.get(em) if em else None
        if not uid:
            continue
        transcode = str(o.get("transcode") or "")
        if await db_fetchrow("SELECT id FROM orders WHERE user_id = ? AND transcode = ?", (uid, transcode)):
            continue
        await db_execute(
            """
            INSERT INTO orders (user_id, client_name, phone, summary, items_json, total_htg, profit_htg, supplier_htg, transcode, proof_path, status, delivered_once, delivery_json, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                uid,
                str(o.get("client_name") or ""),
                str(o.get("phone") or ""),
                str(o.get("summary") or ""),
                str(o.get("items_json") or "[]"),
                float(o.get("total_htg") or 0),
                float(o.get("profit_htg") or 0),
                float(o.get("supplier_htg") or 0),
                transcode,
                str(o.get("proof_path") or ""),
                str(o.get("status") or "En attente"),
                int(o.get("delivered_once") or 0),
                str(o.get("delivery_json") or ""),
                int(o.get("created_at") or time.time()),
            ),
        )
        orders_count += 1

    gifts_count = 0
    existing_gifts = {(str(g["title"]), str(g["code"])) for g in await db_fetchall("SELECT title, code FROM gifts")}
    for g in raw.get("gifts", []):
        title = str(g.get("title") or "").strip()
        code = str(g.get("code") or "").strip()
        if title and code and (title, code) not in existing_gifts:
            await db_execute(
                "INSERT INTO gifts (title, code, validity, created_at) VALUES (?, ?, ?, ?)",
                (title, code, str(g.get("validity") or "Actif"), int(g.get("created_at") or time.time())),
            )
            existing_gifts.add((title, code))
            gifts_count += 1

    reviews_count = 0
    existing_reviews = {(str(r["author"]), str(r["comment"])) for r in await db_fetchall("SELECT author, comment FROM reviews")}
    for rv in raw.get("reviews", []):
        author = str(rv.get("author") or "").strip()
        comment = str(rv.get("comment") or "").strip()
        if author and comment and (author, comment) not in existing_reviews:
            await db_execute(
                "INSERT INTO reviews (author, stars, comment, approved, created_at) VALUES (?, ?, ?, ?, ?)",
                (author, max(1, min(5, int(rv.get("stars") or 5))), comment, int(rv.get("approved") if rv.get("approved") is not None else 1), int(rv.get("created_at") or time.time())),
            )
            existing_reviews.add((author, comment))
            reviews_count += 1

    return users_count, orders_count, gifts_count, reviews_count


async def run_export_and_send(chat_id: int, label: str = "📤 Export SHADOW PASS"):
    if not bot:
        return
    data = await build_full_backup_dict()
    raw = json.dumps(data, ensure_ascii=False, indent=2).encode("utf-8")
    doc = BufferedInputFile(raw, filename="shadow_pass_backup.json")
    caption = (
        f"{label}\n"
        f"• Utilisateurs : {len(data.get('users', []))}\n"
        f"• Commandes : {len(data.get('orders', []))}\n"
        f"• Cadeaux : {len(data.get('gifts', []))}\n"
        f"• Avis : {len(data.get('reviews', []))}"
    )
    await bot.send_document(chat_id=chat_id, document=doc, caption=caption, reply_markup=admin_reply_keyboard())


async def auto_daily_backup_worker():
    while True:
        try:
            await asyncio.sleep(60)
            if not bot or await get_cfg("auto_backup_daily", "off") != "on":
                continue
            adm = get_authorized_admin()
            if not adm:
                continue
            now = int(time.time())
            last_ts = int(await get_cfg("last_backup_at", "0") or "0")
            if now - last_ts >= DAILY_BACKUP_SECONDS:
                await set_cfg("last_backup_at", str(now))
                await run_export_and_send(int(adm), "🕒 Sauvegarde automatique (24h)")
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            log.warning("Erreur boucle sauvegarde auto : %s", exc)


def build_delivery_obj(kind: str, order_id: int, duration: str, main_link: str, video_link: str, instructions: str, panel_key: str = "") -> dict:
    if kind == "vpn":
        return {
            "kind": "vpn",
            "order_id": order_id,
            "link_title": "LIEN DU VPN",
            "link_url": main_link,
            "video_title": "VIDÉO D'INSTALLATION",
            "video_url": video_link,
            "duration": duration,
            "instructions": instructions,
        }
    return {
        "kind": "panel",
        "order_id": order_id,
        "key_title": "KEY DU PANEL",
        "panel_key": panel_key,
        "duration": duration,
        "timer_info": f"Durée : {duration} · Chronomètre actif dès activation",
        "link_title": "LIEN DU PANEL",
        "link_url": main_link,
        "video_title": "VIDÉO D'INSTALLATION",
        "video_url": video_link,
        "instructions": instructions,
    }


def format_panel_telegram_text(order_id: int, panel_key: str, duration: str, panel_link: str, video_link: str) -> str:
    return (
        f"🔑 **KEY DU PANEL** (Commande #{order_id})\n"
        f"`{panel_key}`\n"
        f"⏱️ Durée / Chronomètre : {duration}\n\n"
        f"🔗 **LIEN DU PANEL** : {panel_link}\n"
        f"🎬 **VIDÉO D'INSTALLATION** : {video_link}"
    )


async def notify_admin_order(order_id: int, client_name: str, phone: str, summary: str, total_htg: float, transcode: str, date_label: str, photo_bytes: bytes | None, photo_name: str):
    if not bot:
        return
    adm = get_authorized_admin()
    if not adm:
        return
    natcash = await get_cfg("merchant_natcash", MERCHANT_NATCASH)
    kb = InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(text="Approuver", callback_data=f"ord:ok:{order_id}"),
                InlineKeyboardButton(text="Refuser", callback_data=f"ord:no:{order_id}"),
            ]
        ]
    )
    txt = (
        f"🆕 Commande #{order_id}\n"
        f"• Date & heure : {date_label}\n"
        f"• Client : {client_name}\n"
        f"• Numéro NatCash : {phone} (vers {natcash})\n"
        f"• Offres : {summary}\n"
        f"• Montant : {total_htg:.0f} HTG\n"
        f"• Transcode (12 chiffres) : {transcode}"
    )
    try:
        if photo_bytes:
            await bot.send_photo(chat_id=int(adm), photo=BufferedInputFile(photo_bytes, filename=photo_name), caption=txt[:1020], reply_markup=kb)
        else:
            await bot.send_message(chat_id=int(adm), text=txt, reply_markup=kb)
    except Exception as exc:
        log.warning("Erreur notification admin : %s", exc)


async def handle_index(request: web.Request):
    html_file = resolve_html_path()
    if html_file:
        return web.FileResponse(html_file)
    return web.Response(text="SHADOW PASS actif", status=200)


async def handle_health(request: web.Request):
    return web.Response(text="OK", status=200)


async def api_register(request: web.Request):
    data = await request.json()
    email = (data.get("email") or "").strip().lower()
    name = (data.get("name") or "").strip()
    password = data.get("password") or ""
    if "@" not in email or len(name) < 2 or len(password) < 4:
        return web.json_response({"ok": False, "error": "E-mail, nom/identifiant et mot de passe (4+ caractères) requis."}, status=400)
    if await db_fetchrow("SELECT id FROM users WHERE email = ?", (email,)):
        return web.json_response({"ok": False, "error": "Cet e-mail est déjà enregistré."}, status=400)
    token = secrets.token_urlsafe(24)
    uid = await db_execute(
        "INSERT INTO users (email, name, password_hash, provider, token, created_at) VALUES (?, ?, ?, 'email', ?, ?)",
        (email, name, hash_password(password), token, int(time.time())),
    )
    return web.json_response({"ok": True, "token": token, "user": {"id": uid, "email": email, "name": name, "status": "Actif"}})


async def api_login(request: web.Request):
    data = await request.json()
    email = (data.get("email") or "").strip().lower()
    password = data.get("password") or ""
    row = await db_fetchrow("SELECT id, email, name, password_hash, token FROM users WHERE email = ?", (email,))
    if not row or row["password_hash"] != hash_password(password):
        return web.json_response({"ok": False, "error": "E-mail ou mot de passe incorrect."}, status=401)
    return web.json_response({"ok": True, "token": row["token"], "user": {"id": row["id"], "email": row["email"], "name": row["name"], "status": "Actif"}})


async def api_google_auth(request: web.Request):
    data = await request.json()
    id_token = (data.get("id_token") or "").strip()
    if not id_token:
        return web.json_response({"ok": False, "error": "Jeton Google manquant."}, status=400)
    try:
        url = "https://oauth2.googleapis.com/tokeninfo?" + urlencode({"id_token": id_token})
        with urlopen(url, timeout=8) as resp:
            info = json.loads(resp.read().decode("utf-8"))
        if GOOGLE_CLIENT_ID and info.get("aud") != GOOGLE_CLIENT_ID:
            return web.json_response({"ok": False, "error": "Audience Google invalide."}, status=401)
        if str(info.get("email_verified", "")).lower() != "true":
            return web.json_response({"ok": False, "error": "E-mail Google non vérifié."}, status=401)
        email = (info.get("email") or "").strip().lower()
        name = (info.get("name") or email.split("@")[0]).strip()
    except Exception as exc:
        return web.json_response({"ok": False, "error": f"Vérification Google échouée : {exc}"}, status=401)

    existing = await db_fetchrow("SELECT id, email, name, token FROM users WHERE email = ?", (email,))
    if existing:
        return web.json_response({"ok": True, "token": existing["token"], "user": {"id": existing["id"], "email": existing["email"], "name": existing["name"], "status": "Google Vérifié"}})

    token = secrets.token_urlsafe(24)
    uid = await db_execute(
        "INSERT INTO users (email, name, password_hash, provider, token, created_at) VALUES (?, ?, ?, 'google', ?, ?)",
        (email, name, hash_password(secrets.token_hex(16)), token, int(time.time())),
    )
    return web.json_response({"ok": True, "token": token, "user": {"id": uid, "email": email, "name": name, "status": "Google Vérifié"}})


async def api_me(request: web.Request):
    token = request.headers.get("Authorization", "").replace("Bearer ", "").strip()
    row = await db_fetchrow("SELECT id, email, name, provider FROM users WHERE token = ?", (token,)) if token else None
    if not row:
        return web.json_response({"ok": False}, status=401)
    return web.json_response({"ok": True, "user": {"id": row["id"], "email": row["email"], "name": row["name"], "status": "Google Vérifié" if row.get("provider") == "google" else "Actif"}})


async def api_state(request: web.Request):
    catalog = await get_catalog()
    public_catalog = [
        {
            "category": cat["category"],
            "kind": cat.get("kind", "panel"),
            "plans": [
                {
                    "id": p["id"],
                    "label": p.get("label", p["duration"]),
                    "duration": p["duration"],
                    "price_htg": p["price_htg"],
                }
                for p in cat.get("plans", [])
            ],
        }
        for cat in catalog
    ]
    gifts = await db_fetchall("SELECT id, title, code, validity FROM gifts ORDER BY id DESC")
    reviews = await db_fetchall("SELECT id, author, stars, comment, created_at FROM reviews WHERE COALESCE(approved, 1) = 1 ORDER BY id DESC LIMIT 100")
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
    return web.json_response({
        "ok": True,
        "googleClientId": GOOGLE_CLIENT_ID,
        "announcement": await get_cfg("announcement", "SHADOW PASS — Pass Android Panel, Pass iPhone Panel, Pass Émulateur Panel & VPN · NatCash +509 56466804."),
        "merchantNatcash": await get_cfg("merchant_natcash", MERCHANT_NATCASH),
        "telegramUrl": await get_cfg("telegram_url", DEFAULT_TELEGRAM_URL),
        "catalog": public_catalog,
        "gifts": gifts,
        "reviews": rev_formatted,
        "totalStars": sum(int(r["stars"]) for r in reviews),
        "totalReviews": len(reviews),
    })


async def api_create_order(request: web.Request):
    token = request.headers.get("Authorization", "").replace("Bearer ", "").strip()
    user = await db_fetchrow("SELECT id, name FROM users WHERE token = ?", (token,)) if token else None
    if not user:
        return web.json_response({"ok": False, "error": "Veuillez vous connecter."}, status=401)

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
        return web.json_response({"ok": False, "error": "Le transcode NatCash doit contenir exactement 12 chiffres."}, status=400)
    if not isinstance(items, list) or not items:
        return web.json_response({"ok": False, "error": "Panier vide."}, status=400)

    catalog = await get_catalog()
    total_htg = 0.0
    profit_htg = 0.0
    supplier_htg = 0.0
    parts = []

    for it in items:
        plan_id = str(it.get("id") or "")
        cat = str(it.get("category") or "")
        dur = str(it.get("duration") or "")
        qty = max(1, int(it.get("qty") or 1))
        plan, _ = find_plan(catalog, plan_id, cat, dur)
        if not plan:
            return web.json_response({"ok": False, "error": f"Offre invalide : {cat} ({dur})."}, status=400)
        total_htg += float(plan["price_htg"]) * qty
        profit_htg += float(plan.get("profit_htg", 0)) * qty
        supplier_htg += float(plan.get("supplier_htg", 0)) * qty
        lbl = plan.get("label") or dur
        parts.append(f"{cat} — {lbl} ({dur}) x{qty}")

    now = int(time.time())
    date_label = time.strftime("%d/%m/%Y %H:%M", time.localtime(now))
    summary = ", ".join(parts)

    proof_rel = ""
    if photo_bytes:
        ext = Path(photo_name).suffix.lower() or ".jpg"
        safe_name = f"proof_{now}_{secrets.token_hex(4)}{ext[:8]}"
        (MEDIA_DIR / safe_name).write_bytes(photo_bytes)
        proof_rel = f"uploads/{safe_name}"

    order_id = await db_execute(
        """
        INSERT INTO orders (user_id, client_name, phone, summary, items_json, total_htg, profit_htg, supplier_htg, transcode, proof_path, status, delivered_once, delivery_json, created_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'En attente', 0, '', ?)
        """,
        (user["id"], client_name, phone, summary, json.dumps(items, ensure_ascii=False), total_htg, profit_htg, supplier_htg, transcode, proof_rel, now),
    )

    asyncio.create_task(notify_admin_order(order_id, client_name, phone, summary, total_htg, transcode, date_label, photo_bytes, photo_name))
    return web.json_response({"ok": True, "orderId": order_id, "createdAtLabel": date_label})


async def api_client_orders(request: web.Request):
    token = request.headers.get("Authorization", "").replace("Bearer ", "").strip()
    user = await db_fetchrow("SELECT id FROM users WHERE token = ?", (token,)) if token else None
    if not user:
        return web.json_response({"ok": False}, status=401)

    rows = await db_fetchall("SELECT * FROM orders WHERE user_id = ? ORDER BY id DESC", (user["id"],))
    notifs = await db_fetchall("SELECT * FROM notifications WHERE user_id = ? ORDER BY id DESC LIMIT 40", (user["id"],))

    orders_out = []
    for r in rows:
        deliv_obj = None
        if r["status"] in ("Approuvé", "Livré") and r["delivery_json"]:
            try:
                deliv_obj = json.loads(r["delivery_json"])
            except Exception:
                deliv_obj = None
        orders_out.append({
            "id": r["id"],
            "summary": r["summary"],
            "total_htg": r["total_htg"],
            "transcode": r["transcode"],
            "status": r["status"],
            "waitingMessage": "Paiement validé — votre livraison arrive, veuillez patienter quelques instants." if r["status"] == "Approuvé" else "",
            "delivery": deliv_obj,
            "date": time.strftime("%d/%m/%Y %H:%M", time.localtime(int(r["created_at"]))),
        })

    notifs_out = []
    for n in notifs:
        d_obj = None
        if n["delivery_json"]:
            try:
                d_obj = json.loads(n["delivery_json"])
            except Exception:
                d_obj = None
        notifs_out.append({
            "id": n["id"],
            "title": n["title"],
            "message": n["message"],
            "delivery": d_obj,
            "date": time.strftime("%d/%m/%Y %H:%M", time.localtime(int(n["created_at"]))),
        })

    return web.json_response({"ok": True, "orders": orders_out, "notifications": notifs_out})


async def api_create_review(request: web.Request):
    ip = request.remote or "anon"
    now = int(time.time())
    if now - REVIEW_SPAM_GUARD.get(ip, 0) < 15:
        return web.json_response({"ok": False, "error": "Patientez quelques secondes avant de publier un nouvel avis."}, status=429)

    data = await request.json()
    author = (data.get("author") or "").strip()
    comment = (data.get("comment") or "").strip()
    stars = int(data.get("stars") or 5)
    if len(author) < 2 or len(comment) < 3 or stars < 1 or stars > 5:
        return web.json_response({"ok": False, "error": "Pseudonyme, commentaire et note de 1 à 5 étoiles requis."}, status=400)

    REVIEW_SPAM_GUARD[ip] = now
    await db_execute("INSERT INTO reviews (author, stars, comment, approved, created_at) VALUES (?, ?, ?, 1, ?)", (author[:50], stars, comment[:400], now))
    reviews = await db_fetchall("SELECT id, author, stars, comment, created_at FROM reviews WHERE COALESCE(approved, 1) = 1 ORDER BY id DESC LIMIT 100")
    rev_formatted = [
        {"id": r["id"], "author": r["author"], "stars": int(r["stars"]), "comment": r["comment"], "date": time.strftime("%d/%m/%Y %H:%M", time.localtime(int(r["created_at"])))}
        for r in reviews
    ]
    return web.json_response({"ok": True, "reviews": rev_formatted, "totalStars": sum(int(r["stars"]) for r in reviews), "totalReviews": len(reviews)})


@dp.message(CommandStart())
@dp.message(Command("menu"))
async def cmd_menu(message: Message):
    if not is_admin(message.chat.id):
        await message.answer("🔒 Accès réservé à l'administrateur.")
        return
    await message.answer("🎛️ Menu Administrateur SHADOW PASS :", reply_markup=admin_reply_keyboard())


@dp.message(Command("admin"))
async def cmd_admin(message: Message):
    code = (message.text or "")[len("/admin"):].strip().lower()
    if code != ADMIN_PIN:
        await message.answer("🔒 Code PIN invalide.")
        return
    await message.answer("✅ Accès administrateur confirmé.", reply_markup=admin_reply_keyboard())


async def build_finances_report() -> str:
    rows = await db_fetchall("SELECT * FROM orders WHERE status IN ('Approuvé', 'Livré') ORDER BY id DESC")
    today_key = time.strftime("%Y-%m-%d", time.localtime(int(time.time())))

    today_orders = 0
    today_users = set()
    sales_android = 0.0
    sales_iphone = 0.0
    sales_emulator = 0.0
    sales_vpn = 0.0
    total_collected = 0.0
    total_supplier = 0.0
    total_profit = 0.0
    by_day: dict[str, float] = {}

    for r in rows:
        ts = int(r["created_at"])
        day_str = time.strftime("%Y-%m-%d", time.localtime(ts))
        amt = float(r["total_htg"] or 0)
        sup = float(r["supplier_htg"] or 0)
        prof = float(r["profit_htg"] or 0)
        summ = (r["summary"] or "").upper()

        total_collected += amt
        total_supplier += sup
        total_profit += prof
        by_day[day_str] = by_day.get(day_str, 0.0) + amt

        if day_str == today_key:
            today_orders += 1
            today_users.add(r["user_id"])

        if "ANDROID" in summ and "VPN" not in summ:
            sales_android += amt
        elif "IPHONE" in summ and "VPN" not in summ:
            sales_iphone += amt
        elif "ÉMULATEUR" in summ or "EMULATEUR" in summ:
            sales_emulator += amt
        if "VPN" in summ:
            sales_vpn += amt

    history_lines = [f"  • {d} : {val:.0f} HTG" for d, val in sorted(by_day.items(), reverse=True)[:10]] or ["  • Aucune vente"]
    return (
        "📊 **FINANCES SHADOW PASS** (Commandes approuvées/payées)\n"
        f"• Commandes aujourd'hui : {today_orders}\n"
        f"• Clients ayant commandé aujourd'hui : {len(today_users)}\n"
        f"• Ventes Android : {sales_android:.0f} HTG\n"
        f"• Ventes iPhone : {sales_iphone:.0f} HTG\n"
        f"• Ventes Émulateur : {sales_emulator:.0f} HTG\n"
        f"• Ventes VPN : {sales_vpn:.0f} HTG\n"
        f"• Total réellement encaissé : {total_collected:.0f} HTG\n"
        f"• Coût total fournisseur : {total_supplier:.0f} HTG\n"
        f"• Bénéfice net privé admin : {total_profit:.0f} HTG\n"
        "📅 Historique quotidien :\n" + "\n".join(history_lines)
    )


@dp.callback_query(F.data.startswith("bkp:"))
async def cb_backup_actions(callback: CallbackQuery):
    if not is_admin(callback.message.chat.id):
        await callback.answer("Accès refusé.", show_alert=True)
        return
    cid = callback.message.chat.id
    action = callback.data.split(":", 1)[1]
    await callback.answer()

    if action == "export":
        PENDING_RESTORE_ADMIN.discard(cid)
        await run_export_and_send(cid, "📤 Export SHADOW PASS")
    elif action == "restore":
        PENDING_RESTORE_ADMIN.add(cid)
        await callback.message.answer(
            "📥 Envoie maintenant le fichier de sauvegarde ici dans Telegram pour lancer la restauration.",
            reply_markup=admin_reply_keyboard(),
        )


@dp.callback_query(F.data.startswith("ord:"))
async def cb_order_decision(callback: CallbackQuery):
    if not is_admin(callback.message.chat.id):
        await callback.answer("Accès refusé.", show_alert=True)
        return
    _, decision, order_id_str = callback.data.split(":", 2)
    order_id = int(order_id_str)
    order = await db_fetchrow("SELECT * FROM orders WHERE id = ?", (order_id,))
    if not order:
        await callback.answer("Commande introuvable.")
        return
    if int(order["delivered_once"] or 0) == 1:
        await callback.answer("Commande déjà livrée.", show_alert=True)
        return

    now = int(time.time())
    if decision == "no":
        await db_execute("UPDATE orders SET status = 'Refusé' WHERE id = ?", (order_id,))
        await db_execute(
            "INSERT INTO notifications (user_id, title, message, delivery_json, created_at) VALUES (?, ?, ?, '', ?)",
            (order["user_id"], f"Commande #{order_id} refusée", "Votre paiement n'a pas été validé.", now),
        )
        await callback.answer("Commande refusée.")
        return

    await db_execute("UPDATE orders SET status = 'Approuvé' WHERE id = ?", (order_id,))
    await db_execute(
        "INSERT INTO notifications (user_id, title, message, delivery_json, created_at) VALUES (?, ?, ?, '', ?)",
        (order["user_id"], f"Commande #{order_id} approuvée", "Paiement validé — votre livraison arrive, veuillez patienter quelques instants.", now),
    )

    summ = (order["summary"] or "").upper()
    is_vpn_only = "VPN" in summ and "PANEL" not in summ
    if is_vpn_only:
        vpn_link = await get_cfg("default_vpn_link", DEFAULT_VPN_LINK)
        video_link = await get_cfg("default_video_link", DEFAULT_VIDEO_LINK)
        instr = await get_cfg("default_instructions", DEFAULT_INSTRUCTIONS)
        dur = "7 jours" if "7 JOURS" in summ else ("1 jour" if "1 JOUR" in summ else "Standard")
        deliv = build_delivery_obj("vpn", order_id, dur, vpn_link, video_link, instr)
        await db_execute("UPDATE orders SET status = 'Livré', delivered_once = 1, delivery_json = ? WHERE id = ?", (json.dumps(deliv, ensure_ascii=False), order_id))
        await db_execute(
            "INSERT INTO notifications (user_id, title, message, delivery_json, created_at) VALUES (?, ?, ?, ?, ?)",
            (order["user_id"], f"Livraison VPN — Commande #{order_id}", "Votre lien VPN et votre vidéo d'installation sont prêts.", json.dumps(deliv, ensure_ascii=False), now),
        )
        await callback.answer("VPN approuvé et livré.")
        await callback.message.answer(f"✅ Commande VPN #{order_id} approuvée et livrée au client.", reply_markup=admin_reply_keyboard())
    else:
        PENDING_PANEL_KEY[callback.message.chat.id] = {"order_id": order_id, "step": "key", "key": ""}
        await callback.answer("Approuvé — saisissez la Key du Panel.")
        await callback.message.answer(f"🔑 Commande Panel #{order_id} approuvée. Veuillez saisir la **Key du Panel** :")


@dp.message(F.document)
async def handle_backup_document(message: Message):
    if not is_admin(message.chat.id):
        return
    cid = message.chat.id
    if cid not in PENDING_RESTORE_ADMIN:
        return
    if not bot or not message.document:
        return

    PENDING_RESTORE_ADMIN.discard(cid)
    try:
        tg_file = await bot.get_file(message.document.file_id)
        buf = await bot.download_file(tg_file.file_path)
        content = buf.read().decode("utf-8", errors="replace")
        parsed = json.loads(content)
        u_c, o_c, g_c, r_c = await restore_full_backup_dict(parsed)
        await message.answer(
            f"✅ Restauration terminée !\n"
            f"• Utilisateurs : {u_c}\n"
            f"• Commandes : {o_c}\n"
            f"• Cadeaux : {g_c}\n"
            f"• Avis : {r_c}",
            reply_markup=admin_reply_keyboard(),
        )
    except Exception as exc:
        await message.answer(f"❌ Erreur lors de la restauration : {exc}", reply_markup=admin_reply_keyboard())


@dp.message()
async def handle_admin_messages(message: Message):
    if not is_admin(message.chat.id):
        return
    cid = message.chat.id
    txt = (message.text or "").strip()
    now = int(time.time())

    if cid in PENDING_PANEL_KEY:
        pending = PENDING_PANEL_KEY[cid]
        order_id = pending["order_id"]
        order = await db_fetchrow("SELECT * FROM orders WHERE id = ?", (order_id,))
        if not order or int(order["delivered_once"] or 0) == 1:
            PENDING_PANEL_KEY.pop(cid, None)
            return

        if pending["step"] == "key":
            pending["key"] = txt
            pending["step"] = "link"
            await message.answer("🔗 Envoyez le lien du Panel (ou tapez `defaut` pour utiliser le lien configuré) :")
            return

        panel_key = pending["key"]
        panel_link = (await get_cfg("default_panel_link", DEFAULT_PANEL_LINK)) if txt.lower() == "defaut" else txt
        PENDING_PANEL_KEY.pop(cid, None)

        dur = "Permanent"
        for d_lbl in ("1 jour", "2 jours", "7 jours", "15 jours", "30 jours", "Permanent"):
            if d_lbl in (order["summary"] or ""):
                dur = d_lbl
                break
        video_link = await get_cfg("default_video_link", DEFAULT_VIDEO_LINK)
        instr = await get_cfg("default_instructions", DEFAULT_INSTRUCTIONS)
        deliv = build_delivery_obj("panel", order_id, dur, panel_link, video_link, instr, panel_key=panel_key)

        await db_execute("UPDATE orders SET status = 'Livré', delivered_once = 1, delivery_json = ? WHERE id = ?", (json.dumps(deliv, ensure_ascii=False), order_id))
        await db_execute(
            "INSERT INTO notifications (user_id, title, message, delivery_json, created_at) VALUES (?, ?, ?, ?, ?)",
            (order["user_id"], f"KEY DU PANEL — Commande #{order_id}", f"Durée : {dur} · Votre Key est disponible.", json.dumps(deliv, ensure_ascii=False), now),
        )
        await message.answer(
            format_panel_telegram_text(order_id, panel_key, dur, panel_link, video_link),
            reply_markup=admin_reply_keyboard(),
        )
        return

    wiz = ADMIN_WIZARDS.get(cid)
    if wiz:
        mode = wiz["mode"]
        step = wiz["step"]
        data = wiz["data"]
        if mode == "gift":
            if step == "title":
                data["title"] = txt
                wiz["step"] = "code"
                await message.answer("🔑 Envoyez le code / clé cadeau :")
                return
            if step == "code":
                data["code"] = txt
                wiz["step"] = "validity"
                await message.answer("⏳ Envoyez la validité (ex: 24h, 7 jours, Actif) :")
                return
            ADMIN_WIZARDS.pop(cid, None)
            await db_execute("INSERT INTO gifts (title, code, validity, created_at) VALUES (?, ?, ?, ?)", (data["title"], data["code"], txt or "Actif", now))
            await message.answer("🎁 Cadeau Pass publié dans l'onglet Cadeau Pass.", reply_markup=admin_reply_keyboard())
            return

        if mode == "links":
            if step == "main":
                data["main"] = txt
                wiz["step"] = "video"
                await message.answer("🎬 Envoyez maintenant le lien de la vidéo d'installation :")
                return
            ADMIN_WIZARDS.pop(cid, None)
            await set_cfg("default_panel_link", data["main"])
            await set_cfg("default_vpn_link", data["main"])
            await set_cfg("default_video_link", txt)
            await message.answer("✅ Liens mis à jour dans la base de données.", reply_markup=admin_reply_keyboard())
            return

        if mode == "annonce":
            ADMIN_WIZARDS.pop(cid, None)
            await set_cfg("announcement", txt)
            await message.answer("📢 Annonce mise à jour.", reply_markup=admin_reply_keyboard())
            return

    if txt == "🎁 Cadeau Pass":
        ADMIN_WIZARDS[cid] = {"mode": "gift", "step": "title", "data": {}}
        await message.answer("🎁 Titre du Cadeau Pass :")
    elif txt == "🔗 Lien / Vidéo":
        ADMIN_WIZARDS[cid] = {"mode": "links", "step": "main", "data": {}}
        await message.answer("🔗 Envoyez le lien du Panel / VPN :")
    elif txt == "📢 Annonce":
        ADMIN_WIZARDS[cid] = {"mode": "annonce", "step": "text", "data": {}}
        await message.answer("📢 Envoyez le texte de l'annonce :")
    elif txt == "📊 Finances":
        await message.answer(await build_finances_report(), reply_markup=admin_reply_keyboard())
    elif txt == "📦 Commandes":
        rows = await db_fetchall("SELECT id, client_name, phone, summary, total_htg, transcode, status FROM orders ORDER BY id DESC LIMIT 12")
        lines = [f"• #{r['id']} {r['client_name']} (+509 {r['phone']}) — {r['summary']} ({float(r['total_htg']):.0f} HTG) [{r['transcode']}] → {r['status']}" for r in rows]
        await message.answer("📦 Commandes récentes :\n" + ("\n".join(lines) or "Aucune"), reply_markup=admin_reply_keyboard())
    elif txt == "💾 Sauvegarde":
        await message.answer("💾 Choisis une action de sauvegarde :", reply_markup=save_restore_kb())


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
    app = web.Application(client_max_size=12 * 1024 * 1024)
    app.router.add_get("/", handle_index)
    app.router.add_get("/health", handle_health)
    app.router.add_static("/uploads", str(MEDIA_DIR), show_index=False)
    app.router.add_post("/api/auth/register", api_register)
    app.router.add_post("/api/auth/login", api_login)
    app.router.add_post("/api/auth/google", api_google_auth)
    app.router.add_get("/api/auth/me", api_me)
    app.router.add_get("/api/state", api_state)
    app.router.add_post("/api/orders", api_create_order)
    app.router.add_get("/api/client/orders", api_client_orders)
    app.router.add_post("/api/reviews", api_create_review)

    runner = web.AppRunner(app)
    await runner.setup()
    await web.TCPSite(runner, "0.0.0.0", PORT).start()
    log.info("SHADOW PASS démarré sur le port %s", PORT)
    asyncio.create_task(auto_daily_backup_worker())
    await run_bot()


if __name__ == "__main__":
    asyncio.run(main())

import io
import json
import os
import secrets
import sqlite3
import threading
import time
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

import requests
from flask import Flask, jsonify, request, send_from_directory
from werkzeug.security import check_password_hash, generate_password_hash

try:
    import psycopg2
    import psycopg2.extras

    HAS_PG = True
except ImportError:
    HAS_PG = False

HAITI_TZ = ZoneInfo("America/Port-au-Prince")

APP_NAME = "SHADOW PASS"
TELEGRAM_TOKEN = os.environ.get("TELEGRAM_TOKEN", "").strip()
ADMIN_CHAT_ID = str(os.environ.get("ADMIN_CHAT_ID", "")).strip()
TELEGRAM_CONTACT = os.environ.get("TELEGRAM_CONTACT", "@Kaizen_sensi").strip()
NATCASH_NUMBER = os.environ.get("NATCASH_NUMBER", "+509 56466804").strip()
NATCASH_ACCOUNT_HOLDER = os.environ.get("NATCASH_ACCOUNT_HOLDER", "Nom du compte NatCash inconnu").strip()
DATABASE_URL = os.environ.get("DATABASE_URL", "").strip()
GOOGLE_CLIENT_ID = os.environ.get("GOOGLE_CLIENT_ID", "").strip()

DEFAULT_CATALOG = {
    "Pass Android Panel": {
        "2 jours": {"price": 701, "cost": 451, "category": "android", "is_panel": 1},
        "7 jours": {"price": 1178, "cost": 678, "category": "android", "is_panel": 1},
        "30 jours": {"price": 2244, "cost": 1244, "category": "android", "is_panel": 1},
        "Permanent": {"price": 14331, "cost": 11331, "category": "android", "is_panel": 1},
    },
    "Pass iPhone Panel": {
        "1 jour": {"price": 701, "cost": 451, "category": "iphone", "is_panel": 1},
        "7 jours": {"price": 1178, "cost": 678, "category": "iphone", "is_panel": 1},
        "Permanent": {"price": 14310, "cost": 11310, "category": "iphone", "is_panel": 1},
    },
    "Pass Émulateur Panel": {
        "1 jour": {"price": 701, "cost": 451, "category": "emulateur", "is_panel": 1},
        "15 jours": {"price": 1404, "cost": 904, "category": "emulateur", "is_panel": 1},
        "30 jours": {"price": 2584, "cost": 1584, "category": "emulateur", "is_panel": 1},
        "Permanent": {"price": 14331, "cost": 11331, "category": "emulateur", "is_panel": 1},
    },
    "VPN Standard Android": {
        "1 jour": {"price": 405, "cost": 155, "category": "vpn_android", "is_panel": 0},
        "7 jours": {"price": 750, "cost": 450, "category": "vpn_android", "is_panel": 0},
    },
    "VPN Standard iPhone": {
        "1 jour": {"price": 450, "cost": 200, "category": "vpn_iphone", "is_panel": 0},
        "7 jours": {"price": 800, "cost": 500, "category": "vpn_iphone", "is_panel": 0},
    },
    "VPN VIP Pro Android": {
        "1 jour": {"price": 600, "cost": 350, "category": "vpn_android", "is_panel": 0},
        "7 jours": {"price": 1050, "cost": 650, "category": "vpn_android", "is_panel": 0},
    },
    "VPN VIP Pro iPhone": {
        "1 jour": {"price": 650, "cost": 400, "category": "vpn_iphone", "is_panel": 0},
        "7 jours": {"price": 1100, "cost": 700, "category": "vpn_iphone", "is_panel": 0},
    },
}

DEFAULT_ANNOUNCEMENT = (
    "💎 Les personnes qui achètent les VPN VIP Pro seront invitées dans notre canal privé "
    "pour recevoir les nouvelles fonctionnalités et les nouveaux bonus !"
)

STATIC_DIR = "webapp"
for candidate in ("webapp", "web-app", "."):
    if os.path.isfile(os.path.join(candidate, "index.html")):
        STATIC_DIR = candidate
        break

app = Flask(__name__, static_folder=STATIC_DIR, static_url_path="")
db_lock = threading.Lock()
admin_wizards = {}
pending_deliveries = {}


def now_haiti() -> datetime:
    return datetime.now(timezone.utc).astimezone(HAITI_TZ)


def now_haiti_str() -> str:
    return now_haiti().strftime("%d/%m/%Y %H:%M")


def today_haiti_str() -> str:
    return now_haiti().strftime("%Y-%m-%d")


def is_pg() -> bool:
    return bool(DATABASE_URL and HAS_PG)


def get_conn():
    if is_pg():
        return psycopg2.connect(DATABASE_URL, sslmode="require")
    conn = sqlite3.connect("shadow_pass.db", check_same_thread=False)
    conn.row_factory = sqlite3.Row
    return conn


def q(sql: str) -> str:
    return sql.replace("?", "%s") if is_pg() else sql


def exec_sql(sql: str, params=(), fetchone=False, fetchall=False, returning_id=False):
    with db_lock:
        conn = get_conn()
        try:
            cur = conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor) if is_pg() else conn.cursor()
            stmt = q(sql)
            if returning_id and is_pg() and "returning" not in stmt.lower():
                stmt = stmt.rstrip().rstrip(";") + " RETURNING id"
            cur.execute(stmt, params)
            result = None
            if fetchone:
                row = cur.fetchone()
                result = dict(row) if row else None
            elif fetchall:
                rows = cur.fetchall()
                result = [dict(r) for r in rows]
            elif returning_id:
                if is_pg():
                    row = cur.fetchone()
                    result = row["id"] if row else None
                else:
                    result = cur.lastrowid
            conn.commit()
            return result
        finally:
            cur.close()
            conn.close()


def init_db():
    id_col = "SERIAL PRIMARY KEY" if is_pg() else "INTEGER PRIMARY KEY AUTOINCREMENT"
    exec_sql(
        f"""
        CREATE TABLE IF NOT EXISTS users (
            id {id_col},
            username TEXT NOT NULL,
            email TEXT UNIQUE,
            password_hash TEXT,
            google_sub TEXT UNIQUE,
            avatar_url TEXT DEFAULT '',
            balance_htg INTEGER DEFAULT 0,
            tg_chat_id TEXT DEFAULT '',
            created_at TEXT NOT NULL
        )
        """
    )
    exec_sql(
        f"""
        CREATE TABLE IF NOT EXISTS sessions (
            token TEXT PRIMARY KEY,
            user_id INTEGER NOT NULL,
            device_fp TEXT DEFAULT '',
            last_seen TEXT NOT NULL
        )
        """
    )
    exec_sql(
        f"""
        CREATE TABLE IF NOT EXISTS settings (
            key TEXT PRIMARY KEY,
            value TEXT NOT NULL
        )
        """
    )
    exec_sql(
        f"""
        CREATE TABLE IF NOT EXISTS catalog_items (
            id {id_col},
            product_name TEXT NOT NULL,
            duration TEXT NOT NULL,
            price_htg INTEGER NOT NULL,
            cost_htg INTEGER NOT NULL,
            category TEXT NOT NULL,
            is_panel INTEGER DEFAULT 0,
            active INTEGER DEFAULT 1,
            UNIQUE(product_name, duration)
        )
        """
    )
    exec_sql(
        f"""
        CREATE TABLE IF NOT EXISTS orders (
            id {id_col},
            order_code TEXT UNIQUE NOT NULL,
            user_id INTEGER NOT NULL,
            customer_name TEXT NOT NULL,
            natcash_phone TEXT NOT NULL,
            transcode TEXT NOT NULL,
            proof_filename TEXT DEFAULT '',
            items_json TEXT NOT NULL,
            total_htg INTEGER NOT NULL,
            status TEXT DEFAULT 'pending',
            reject_reason TEXT DEFAULT '',
            delivery_link TEXT DEFAULT '',
            delivery_key TEXT DEFAULT '',
            delivery_duration TEXT DEFAULT '',
            delivery_video TEXT DEFAULT '',
            delivered_flag INTEGER DEFAULT 0,
            created_at TEXT NOT NULL,
            order_date TEXT NOT NULL
        )
        """
    )
    exec_sql(
        f"""
        CREATE TABLE IF NOT EXISTS notifications (
            id {id_col},
            user_id INTEGER NOT NULL,
            title TEXT NOT NULL,
            message TEXT NOT NULL,
            link_url TEXT DEFAULT '',
            link_label TEXT DEFAULT '',
            video_url TEXT DEFAULT '',
            key_code TEXT DEFAULT '',
            key_duration TEXT DEFAULT '',
            is_read INTEGER DEFAULT 0,
            created_at TEXT NOT NULL
        )
        """
    )
    exec_sql(
        f"""
        CREATE TABLE IF NOT EXISTS gifts (
            id {id_col},
            title TEXT NOT NULL,
            code TEXT NOT NULL,
            key_code TEXT DEFAULT '',
            link_url TEXT DEFAULT '',
            video_url TEXT DEFAULT '',
            validity TEXT NOT NULL,
            active INTEGER DEFAULT 1,
            created_at TEXT NOT NULL
        )
        """
    )
    for col_def in [
        "ALTER TABLE gifts ADD COLUMN key_code TEXT DEFAULT ''",
        "ALTER TABLE gifts ADD COLUMN link_url TEXT DEFAULT ''",
        "ALTER TABLE gifts ADD COLUMN video_url TEXT DEFAULT ''",
    ]:
        try:
            exec_sql(col_def)
        except Exception:
            pass

    exec_sql(
        f"""
        CREATE TABLE IF NOT EXISTS reviews (
            id {id_col},
            user_id INTEGER NOT NULL,
            author_name TEXT NOT NULL,
            rating INTEGER NOT NULL,
            comment TEXT NOT NULL,
            created_at TEXT NOT NULL
        )
        """
    )

    defaults_settings = {
        "brand_name": APP_NAME,
        "natcash_number": NATCASH_NUMBER,
        "natcash_holder": NATCASH_ACCOUNT_HOLDER,
        "telegram_contact": TELEGRAM_CONTACT,
        "announcement": DEFAULT_ANNOUNCEMENT,
        "default_vpn_link": "",
        "default_panel_link": "",
        "default_video_link": "",
        "instructions": "Suivez la vidéo d'installation et activez votre accès avec attention.",
    }
    for k, v in defaults_settings.items():
        if not exec_sql("SELECT key FROM settings WHERE key = ?", (k,), fetchone=True):
            exec_sql("INSERT INTO settings (key, value) VALUES (?, ?)", (k, v))

    count_row = exec_sql("SELECT COUNT(*) AS cnt FROM catalog_items", fetchone=True)
    if (count_row or {}).get("cnt", 0) == 0:
        for prod, durations in DEFAULT_CATALOG.items():
            for dur, meta in durations.items():
                exec_sql(
                    """
                    INSERT INTO catalog_items (product_name, duration, price_htg, cost_htg, category, is_panel, active)
                    VALUES (?, ?, ?, ?, ?, ?, 1)
                    """,
                    (prod, dur, meta["price"], meta["cost"], meta["category"], meta["is_panel"]),
                )


def get_setting(key: str, default: str = "") -> str:
    row = exec_sql("SELECT value FROM settings WHERE key = ?", (key,), fetchone=True)
    return row["value"] if row else default


def set_setting(key: str, value: str):
    if exec_sql("SELECT key FROM settings WHERE key = ?", (key,), fetchone=True):
        exec_sql("UPDATE settings SET value = ? WHERE key = ?", (value, key))
    else:
        exec_sql("INSERT INTO settings (key, value) VALUES (?, ?)", (key, value))


def tg_api(method: str, payload: dict = None, files: dict = None):
    if not TELEGRAM_TOKEN:
        return None
    url = f"https://api.telegram.org/bot{TELEGRAM_TOKEN}/{method}"
    try:
        if files:
            resp = requests.post(url, data=payload or {}, files=files, timeout=20)
        else:
            resp = requests.post(url, json=payload or {}, timeout=15)
        return resp.json()
    except Exception as exc:
        print(f"[TG API ERROR] {method}: {exc}")
        return None


def admin_keyboard():
    return {
        "keyboard": [
            [{"text": "🎁 Cadeau Pass"}, {"text": "🔗 Lien / Vidéo"}],
            [{"text": "📢 Annonce"}, {"text": "📊 Finances"}],
            [{"text": "📦 Commandes"}, {"text": "💾 Sauvegarde"}],
            [{"text": "💳 NatCash"}],
        ],
        "resize_keyboard": True,
    }


def send_tg_message(chat_id: str, text: str, reply_markup: dict = None):
    if not chat_id:
        return
    body = {"chat_id": str(chat_id), "text": text, "parse_mode": "HTML"}
    if reply_markup:
        body["reply_markup"] = reply_markup
    tg_api("sendMessage", body)


def add_user_notification(
    user_id: int,
    title: str,
    message: str,
    link_url: str = "",
    link_label: str = "Ouvrir le lien",
    video_url: str = "",
    key_code: str = "",
    key_duration: str = "",
):
    exec_sql(
        """
        INSERT INTO notifications (
            user_id, title, message, link_url, link_label, video_url, key_code, key_duration, is_read, created_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 0, ?)
        """,
        (user_id, title, message, link_url, link_label, video_url, key_code, key_duration, now_haiti_str()),
    )
    user = exec_sql("SELECT tg_chat_id FROM users WHERE id = ?", (user_id,), fetchone=True)
    if user and user.get("tg_chat_id"):
        lines = [
            f"🔔 <b>{title}</b>",
            f"🕒 <i>{now_haiti_str()} (Haïti)</i>",
            "",
            message,
        ]
        if key_code:
            lines.extend(
                [
                    "",
                    "🔑 <b>KEY DU PANEL</b>",
                    f"<code>{key_code}</code>",
                    f"⏳ <b>Durée / Chronomètre :</b> {key_duration or 'Non précisée'}",
                ]
            )
        if link_url:
            lines.extend(["", f"🔗 <b>{link_label} :</b> {link_url}"])
        if video_url:
            lines.extend(["", f"🎬 <b>Vidéo d'installation :</b> {video_url}"])
        send_tg_message(user["tg_chat_id"], "\n".join(lines))


def current_user():
    auth = request.headers.get("Authorization", "")
    token = auth.replace("Bearer ", "").strip() if auth.startswith("Bearer ") else ""
    if not token:
        return None
    sess = exec_sql("SELECT * FROM sessions WHERE token = ?", (token,), fetchone=True)
    if not sess:
        return None
    exec_sql("UPDATE sessions SET last_seen = ? WHERE token = ?", (now_haiti_str(), token))
    return exec_sql("SELECT * FROM users WHERE id = ?", (sess["user_id"],), fetchone=True)


@app.route("/")
def index():
    return send_from_directory(app.static_folder, "index.html")


@app.route("/<path:path>")
def static_proxy(path):
    full = os.path.join(app.static_folder, path)
    if os.path.exists(full):
        return send_from_directory(app.static_folder, path)
    return send_from_directory(app.static_folder, "index.html")


@app.route("/api/config")
def api_config():
    items = exec_sql("SELECT * FROM catalog_items WHERE active = 1 ORDER BY id ASC", fetchall=True) or []
    grouped = {}
    for it in items:
        prod = it["product_name"]
        grouped.setdefault(
            prod,
            {
                "name": prod,
                "category": it["category"],
                "is_panel": bool(it["is_panel"]),
                "durations": [],
            },
        )
        grouped[prod]["durations"].append({"duration": it["duration"], "price_htg": it["price_htg"]})
    return jsonify(
        {
            "ok": True,
            "brand_name": get_setting("brand_name", APP_NAME),
            "natcash_number": get_setting("natcash_number", NATCASH_NUMBER),
            "natcash_holder": get_setting("natcash_holder", NATCASH_ACCOUNT_HOLDER),
            "telegram_contact": get_setting("telegram_contact", TELEGRAM_CONTACT),
            "announcement": get_setting("announcement", DEFAULT_ANNOUNCEMENT),
            "google_client_id": GOOGLE_CLIENT_ID,
            "timezone": "America/Port-au-Prince (UTC-5)",
            "now_haiti": now_haiti_str(),
            "catalog": list(grouped.values()),
            "faq": [
                {
                    "q": "Ma commande a été refusée, pourquoi ?",
                    "a": "À cause d'informations mal renseignées ou incomplètes (par exemple un transcode incorrect, un numéro ou une capture de paiement non conforme ou illisible).",
                },
                {
                    "q": "Dans combien de temps vais-je recevoir ma clé ?",
                    "a": "Si c'est un Panel, vous le recevrez dans environ 20 minutes ; si c'est un VPN, vous le recevrez dans environ 5 minutes.",
                },
                {
                    "q": "Comment payer ?",
                    "a": "Envoyez le montant exact en HTG sur le numéro NatCash officiel, puis saisissez votre transcode à 12 chiffres et votre capture d'écran dans le formulaire de commande.",
                },
                {
                    "q": "Où je retrouve ma clé et mes notifications ?",
                    "a": "Dans la cloche de notification en haut ainsi que dans l'onglet Commandes de votre espace client.",
                },
            ],
        }
    )


@app.route("/api/auth/register", methods=["POST"])
def api_register():
    data = request.get_json(force=True) or {}
    username = (data.get("username") or data.get("name") or "").strip()
    email = (data.get("email") or "").strip().lower()
    password = data.get("password") or ""
    if len(username) < 3 or len(username) > 32:
        return jsonify({"ok": False, "error": "Pseudo requis (3 à 32 caractères)."}), 400
    if "@" not in email or "." not in email:
        return jsonify({"ok": False, "error": "Adresse e-mail valide requise."}), 400
    if len(password) < 4:
        return jsonify({"ok": False, "error": "Mot de passe trop court (min. 4 caractères)."}), 400
    if exec_sql("SELECT id FROM users WHERE email = ?", (email,), fetchone=True):
        return jsonify({"ok": False, "error": "Cet e-mail est déjà utilisé."}), 400

    user_id = exec_sql(
        "INSERT INTO users (username, email, password_hash, created_at) VALUES (?, ?, ?, ?)",
        (username, email, generate_password_hash(password), now_haiti_str()),
        returning_id=True,
    )
    token = secrets.token_hex(24)
    exec_sql(
        "INSERT INTO sessions (token, user_id, device_fp, last_seen) VALUES (?, ?, ?, ?)",
        (token, user_id, request.headers.get("X-Device-Id", ""), now_haiti_str()),
    )
    user = exec_sql("SELECT id, username, email, avatar_url, balance_htg FROM users WHERE id = ?", (user_id,), fetchone=True)
    user["name"] = user["username"]
    user["status"] = "Actif"
    return jsonify({"ok": True, "token": token, "user": user})


@app.route("/api/auth/login", methods=["POST"])
def api_login():
    data = request.get_json(force=True) or {}
    email = (data.get("email") or "").strip().lower()
    password = data.get("password") or ""
    user = exec_sql("SELECT * FROM users WHERE email = ?", (email,), fetchone=True)
    if not user or not user.get("password_hash") or not check_password_hash(user["password_hash"], password):
        return jsonify({"ok": False, "error": "E-mail ou mot de passe incorrect."}), 401
    token = secrets.token_hex(24)
    exec_sql(
        "INSERT INTO sessions (token, user_id, device_fp, last_seen) VALUES (?, ?, ?, ?)",
        (token, user["id"], request.headers.get("X-Device-Id", ""), now_haiti_str()),
    )
    return jsonify(
        {
            "ok": True,
            "token": token,
            "user": {
                "id": user["id"],
                "username": user["username"],
                "name": user["username"],
                "email": user["email"],
                "avatar_url": user.get("avatar_url", ""),
                "balance_htg": user.get("balance_htg", 0),
                "status": "Actif",
            },
        }
    )


@app.route("/api/auth/google", methods=["POST"])
def api_auth_google():
    data = request.get_json(force=True) or {}
    id_token = (data.get("credential") or data.get("id_token") or "").strip()
    email = (data.get("email") or "").strip().lower()
    name = (data.get("name") or "").strip()
    google_sub = (data.get("sub") or "").strip()
    picture = (data.get("picture") or "").strip()

    if id_token:
        try:
            resp = requests.get(f"https://oauth2.googleapis.com/tokeninfo?id_token={id_token}", timeout=10)
            if resp.status_code == 200:
                info = resp.json()
                email = (info.get("email") or email).lower()
                name = info.get("name") or name or (email.split("@")[0] if email else "Client Google")
                google_sub = info.get("sub") or google_sub
                picture = info.get("picture") or picture
        except Exception as exc:
            print(f"[GOOGLE OAUTH WARN] {exc}")

    if not email and not google_sub:
        return jsonify({"ok": False, "error": "Authentification Google incomplète."}), 400

    user = None
    if google_sub:
        user = exec_sql("SELECT * FROM users WHERE google_sub = ?", (google_sub,), fetchone=True)
    if not user and email:
        user = exec_sql("SELECT * FROM users WHERE email = ?", (email,), fetchone=True)

    if not user:
        base_name = name or (email.split("@")[0] if email else "Client")
        user_id = exec_sql(
            "INSERT INTO users (username, email, google_sub, avatar_url, created_at) VALUES (?, ?, ?, ?, ?)",
            (base_name[:32], email, google_sub or None, picture, now_haiti_str()),
            returning_id=True,
        )
        user = exec_sql("SELECT * FROM users WHERE id = ?", (user_id,), fetchone=True)
    else:
        exec_sql(
            "UPDATE users SET google_sub = COALESCE(google_sub, ?), avatar_url = CASE WHEN ? != '' THEN ? ELSE avatar_url END WHERE id = ?",
            (google_sub or None, picture, picture, user["id"]),
        )
        user = exec_sql("SELECT * FROM users WHERE id = ?", (user["id"],), fetchone=True)

    token = secrets.token_hex(24)
    exec_sql(
        "INSERT INTO sessions (token, user_id, device_fp, last_seen) VALUES (?, ?, ?, ?)",
        (token, user["id"], request.headers.get("X-Device-Id", ""), now_haiti_str()),
    )
    return jsonify(
        {
            "ok": True,
            "token": token,
            "user": {
                "id": user["id"],
                "username": user["username"],
                "name": user["username"],
                "email": user["email"],
                "avatar_url": user.get("avatar_url", ""),
                "balance_htg": user.get("balance_htg", 0),
                "status": "Actif",
            },
        }
    )


@app.route("/api/auth/me", methods=["GET", "POST"])
def api_me():
    user = current_user()
    if not user:
        return jsonify({"ok": False, "error": "Non connecté."}), 401
    if request.method == "POST":
        data = request.get_json(force=True) or {}
        avatar_url = (data.get("avatar_url") or "").strip()
        username = (data.get("username") or data.get("name") or "").strip()
        if avatar_url:
            exec_sql("UPDATE users SET avatar_url = ? WHERE id = ?", (avatar_url[:500], user["id"]))
        if username and 3 <= len(username) <= 32:
            exec_sql("UPDATE users SET username = ? WHERE id = ?", (username, user["id"]))
        user = exec_sql("SELECT * FROM users WHERE id = ?", (user["id"],), fetchone=True)
    return jsonify(
        {
            "ok": True,
            "user": {
                "id": user["id"],
                "username": user["username"],
                "name": user["username"],
                "email": user["email"],
                "avatar_url": user.get("avatar_url", ""),
                "balance_htg": user.get("balance_htg", 0),
                "status": "Actif",
            },
        }
    )


@app.route("/api/orders", methods=["GET", "POST"])
def api_orders():
    user = current_user()
    if not user:
        return jsonify({"ok": False, "error": "Connexion requise."}), 401

    if request.method == "GET":
        orders = exec_sql("SELECT * FROM orders WHERE user_id = ? ORDER BY id DESC", (user["id"],), fetchall=True) or []
        for o in orders:
            try:
                o["items"] = json.loads(o["items_json"])
            except Exception:
                o["items"] = []
        notifs = exec_sql("SELECT * FROM notifications WHERE user_id = ? ORDER BY id DESC", (user["id"],), fetchall=True) or []
        unread = sum(1 for n in notifs if not n.get("is_read"))
        return jsonify({"ok": True, "orders": orders, "notifications": notifs, "unread_count": unread})

    if request.content_type and "multipart/form-data" in request.content_type:
        form = request.form
        proof_file = request.files.get("proof")
    else:
        form = request.get_json(force=True) or {}
        proof_file = None

    customer_name = (form.get("customer_name") or user["username"]).strip()
    natcash_phone = (form.get("natcash_phone") or "").strip()
    transcode = "".join(ch for ch in (form.get("transcode") or "") if ch.isdigit())
    items_raw = form.get("items") or "[]"
    items = json.loads(items_raw) if isinstance(items_raw, str) else items_raw

    if len(transcode) != 12:
        return jsonify({"ok": False, "error": "Le transcode NatCash doit contenir exactement 12 chiffres."}), 400
    if not items:
        return jsonify({"ok": False, "error": "Votre panier est vide."}), 400

    total_htg = 0
    has_panel = False
    for it in items:
        row = exec_sql(
            "SELECT price_htg, is_panel FROM catalog_items WHERE product_name = ? AND duration = ?",
            (it.get("product_name"), it.get("duration")),
            fetchone=True,
        )
        unit_price = int(row["price_htg"]) if row else int(it.get("price_htg", 0))
        if row and row.get("is_panel"):
            has_panel = True
        qty = max(1, int(it.get("qty", 1)))
        total_htg += unit_price * qty

    ts_code = now_haiti().strftime("%m%d%H%M")
    order_code = f"SP-{ts_code}-{secrets.token_hex(2).upper()}"
    proof_name = proof_file.filename if proof_file and proof_file.filename else "capture_fournie.jpg"

    order_id = exec_sql(
        """
        INSERT INTO orders (
            order_code, user_id, customer_name, natcash_phone, transcode, proof_filename,
            items_json, total_htg, status, created_at, order_date
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'pending', ?, ?)
        """,
        (
            order_code,
            user["id"],
            customer_name,
            natcash_phone,
            transcode,
            proof_name,
            json.dumps(items, ensure_ascii=False),
            total_htg,
            now_haiti_str(),
            today_haiti_str(),
        ),
        returning_id=True,
    )

    items_lines = "\n".join(
        f"• <b>{it.get('product_name')}</b> — <i>{it.get('duration')}</i> (x{it.get('qty', 1)})" for it in items
    )
    tg_text = (
        f"🆕 <b>NOUVELLE COMMANDE SHADOW PASS</b>\n"
        f"━━━━━━━━━━━━━━━━━━━━\n"
        f"🔢 <b>N° Commande :</b> <code>{order_code}</code>\n"
        f"🕒 <b>Heure d'Haïti :</b> {now_haiti_str()}\n"
        f"👤 <b>Client :</b> {customer_name}\n"
        f"📱 <b>NatCash Client :</b> {natcash_phone}\n"
        f"🧾 <b>Transcode (12 chiffres) :</b> <code>{transcode}</code>\n"
        f"💰 <b>Montant :</b> <b>{total_htg} HTG</b>\n"
        f"📦 <b>Articles commandés :</b>\n{items_lines}"
    )
    markup = {
        "inline_keyboard": [
            [
                {"text": "✅ Approuver", "callback_data": f"approve:{order_id}"},
                {"text": "❌ Refuser", "callback_data": f"reject:{order_id}"},
            ]
        ]
    }
    if ADMIN_CHAT_ID:
        if proof_file:
            proof_file.stream.seek(0)
            res = tg_api(
                "sendPhoto",
                {"chat_id": ADMIN_CHAT_ID, "caption": tg_text, "parse_mode": "HTML", "reply_markup": json.dumps(markup)},
                files={"photo": (proof_name, proof_file.stream.read())},
            )
            if not (res and res.get("ok")):
                send_tg_message(ADMIN_CHAT_ID, tg_text, reply_markup=markup)
        else:
            send_tg_message(ADMIN_CHAT_ID, tg_text, reply_markup=markup)

    return jsonify({"ok": True, "id": order_id, "order_code": order_code, "total_htg": total_htg, "has_panel": has_panel})


@app.route("/api/notifications/read", methods=["POST"])
def api_mark_read():
    user = current_user()
    if not user:
        return jsonify({"ok": False, "error": "Connexion requise."}), 401
    exec_sql("UPDATE notifications SET is_read = 1 WHERE user_id = ?", (user["id"],))
    return jsonify({"ok": True})


@app.route("/api/gifts")
def api_gifts():
    gifts = exec_sql("SELECT * FROM gifts WHERE active = 1 ORDER BY id DESC", fetchall=True) or []
    return jsonify({"ok": True, "gifts": gifts})


@app.route("/api/reviews", methods=["GET", "POST"])
def api_reviews():
    if request.method == "GET":
        rows = exec_sql("SELECT * FROM reviews ORDER BY id DESC", fetchall=True) or []
        total_count = len(rows)
        avg_rating = round(sum(int(r["rating"]) for r in rows) / total_count, 1) if total_count else 0.0
        return jsonify({"ok": True, "reviews": rows, "total_count": total_count, "avg_rating": avg_rating})

    user = current_user()
    if not user:
        return jsonify({"ok": False, "error": "Connectez-vous pour publier un avis."}), 401
    data = request.get_json(force=True) or {}
    rating = int(data.get("rating", 5))
    comment = (data.get("comment") or "").strip()
    if rating < 1 or rating > 5:
        return jsonify({"ok": False, "error": "La note doit être entre 1 et 5 étoiles."}), 400
    if len(comment) < 3 or len(comment) > 500:
        return jsonify({"ok": False, "error": "Le commentaire doit contenir entre 3 et 500 caractères."}), 400

    exec_sql(
        "INSERT INTO reviews (user_id, author_name, rating, comment, created_at) VALUES (?, ?, ?, ?, ?)",
        (user["id"], user["username"], rating, comment, now_haiti_str()),
    )
    return jsonify({"ok": True})


def compute_finances_report() -> str:
    orders = exec_sql("SELECT * FROM orders WHERE status = 'approved'", fetchall=True) or []
    today = today_haiti_str()
    today_orders = [o for o in orders if o.get("order_date") == today]
    today_clients = {o.get("user_id") for o in today_orders}

    vpn_counts = {}
    panel_counts = {}
    sales_android = 0
    sales_iphone = 0
    sales_emu = 0
    sales_vpn = 0
    total_revenue = 0
    total_cost = 0
    by_day = {}

    for o in orders:
        rev = int(o.get("total_htg", 0))
        total_revenue += rev
        d = o.get("order_date") or "Inconnu"
        by_day[d] = by_day.get(d, 0) + rev
        try:
            items = json.loads(o.get("items_json") or "[]")
        except Exception:
            items = []
        for it in items:
            prod = it.get("product_name", "")
            dur = it.get("duration", "")
            qty = max(1, int(it.get("qty", 1)))
            unit_p = int(it.get("price_htg", 0))
            row = exec_sql(
                "SELECT cost_htg, category, is_panel FROM catalog_items WHERE product_name = ? AND duration = ?",
                (prod, dur),
                fetchone=True,
            )
            cost_u = int(row["cost_htg"]) if row else 0
            cat = (row["category"] if row else "").lower()
            is_panel = bool(row["is_panel"]) if row else ("panel" in prod.lower())

            total_cost += cost_u * qty
            line_amt = unit_p * qty
            label = f"{prod} ({dur})" if dur else prod
            if is_panel:
                panel_counts[label] = panel_counts.get(label, 0) + qty
            else:
                vpn_counts[label] = vpn_counts.get(label, 0) + qty

            if "android" in prod.lower() or "android" in cat:
                sales_android += line_amt
            if "iphone" in prod.lower() or "iphone" in cat:
                sales_iphone += line_amt
            if "émulateur" in prod.lower() or "emulateur" in prod.lower() or "emulateur" in cat:
                sales_emu += line_amt
            if "vpn" in prod.lower() or "vpn" in cat:
                sales_vpn += line_amt

    net_profit = total_revenue - total_cost
    vpn_txt = "\n".join(f"  • {k} : <b>{v}</b>" for k, v in vpn_counts.items()) or "  • Aucun VPN vendu"
    panel_txt = "\n".join(f"  • {k} : <b>{v}</b>" for k, v in panel_counts.items()) or "  • Aucun Panel vendu"
    hist_lines = "\n".join(f"• {day} : <b>{amt} HTG</b>" for day, amt in sorted(by_day.items(), reverse=True)[:7]) or "• Aucune vente"

    return (
        f"📊 <b>FINANCES SHADOW PASS</b> <i>(Commandes approuvées uniquement)</i>\n"
        f"━━━━━━━━━━━━━━━━━━━━\n"
        f"👥 <b>Clients de la journée :</b> {len(today_clients)}\n"
        f"📦 <b>Commandes de la journée :</b> {len(today_orders)}\n\n"
        f"🛡️ <b>Types de VPN vendus :</b>\n{vpn_txt}\n\n"
        f"🎛️ <b>Types de Panels vendus :</b>\n{panel_txt}\n\n"
        f"🤖 <b>Ventes Android :</b> {sales_android} HTG\n"
        f"🍎 <b>Ventes iPhone :</b> {sales_iphone} HTG\n"
        f"💻 <b>Ventes Émulateur :</b> {sales_emu} HTG\n"
        f"🛡️ <b>Ventes VPN :</b> {sales_vpn} HTG\n"
        f"━━━━━━━━━━━━━━━━━━━━\n"
        f"💵 <b>Total encaissé :</b> <b>{total_revenue} HTG</b>\n"
        f"🏭 <b>Coût de revente / fournisseur :</b> {total_cost} HTG\n"
        f"💎 <b>Bénéfice net :</b> <b>{net_profit} HTG</b>\n\n"
        f"📅 <b>Historique quotidien :</b>\n{hist_lines}"
    )


def finalize_delivery(chat_id: str, draft: dict):
    order = exec_sql("SELECT * FROM orders WHERE id = ?", (draft["order_id"],), fetchone=True)
    if not order:
        send_tg_message(chat_id, "❌ <b>Commande introuvable.</b>", reply_markup=admin_keyboard())
        return
    if order.get("delivered_flag"):
        send_tg_message(chat_id, "⚠️ <b>Cette commande a déjà été livrée.</b>", reply_markup=admin_keyboard())
        return

    exec_sql(
        """
        UPDATE orders
        SET status = 'approved', delivered_flag = 1, delivery_link = ?, delivery_key = ?, delivery_duration = ?, delivery_video = ?
        WHERE id = ?
        """,
        (draft.get("link", ""), draft.get("key", ""), draft.get("duration", ""), draft.get("video", ""), order["id"]),
    )

    if draft.get("is_panel"):
        add_user_notification(
            user_id=order["user_id"],
            title=f"Livraison Panel — Commande {order['order_code']}",
            message=f"Votre panel est prêt ({now_haiti_str()}). {get_setting('instructions')}",
            link_url=draft.get("link", ""),
            link_label="Lien du Panel",
            video_url=draft.get("video", ""),
            key_code=draft.get("key", ""),
            key_duration=draft.get("duration", ""),
        )
    else:
        add_user_notification(
            user_id=order["user_id"],
            title=f"Livraison VPN — Commande {order['order_code']}",
            message=f"Votre VPN est prêt ({now_haiti_str()}). {get_setting('instructions')}",
            link_url=draft.get("link", ""),
            link_label="Lien du VPN",
            video_url=draft.get("video", ""),
        )

    pending_deliveries.pop(chat_id, None)
    send_tg_message(
        chat_id,
        f"✅ <b>Livraison confirmée et envoyée</b> dans la cloche de notification du client pour la commande <code>{order['order_code']}</code> !",
        reply_markup=admin_keyboard(),
    )


def handle_admin_text(chat_id: str, text: str):
    if chat_id in pending_deliveries and text == "✅ Confirmer la livraison":
        finalize_delivery(chat_id, pending_deliveries[chat_id])
        return

    wiz = admin_wizards.get(chat_id)
    if wiz:
        step = wiz["step"]
        mode = wiz["mode"]

        if mode == "deliver_panel":
            if step == "link":
                wiz["data"]["link"] = text.strip()
                wiz["step"] = "key"
                send_tg_message(
                    chat_id,
                    "🔑 <b>Envoyez maintenant la Key du Panel</b> (et sa durée / chronomètre si besoin, ex. : <code>KEY-123 | 24h</code>) :",
                )
                return
            if step == "key":
                raw_k = text.strip()
                if "|" in raw_k:
                    k_part, d_part = [p.strip() for p in raw_k.split("|", 1)]
                else:
                    k_part, d_part = raw_k, wiz["data"].get("default_duration", "Durée selon achat")
                wiz["data"]["key"] = k_part
                wiz["data"]["duration"] = d_part
                wiz["step"] = "video"
                send_tg_message(chat_id, "🎬 <b>Envoyez maintenant le lien de la vidéo d'installation</b> :")
                return
            if step == "video":
                wiz["data"]["video"] = text.strip()
                admin_wizards.pop(chat_id, None)
                pending_deliveries[chat_id] = wiz["data"]
                send_tg_message(
                    chat_id,
                    "📋 <b>Vérifiez les informations avant envoi au client :</b>\n"
                    f"• <b>Lien du Panel :</b> {wiz['data']['link']}\n"
                    f"• <b>Key du Panel :</b> <code>{wiz['data']['key']}</code>\n"
                    f"• <b>Durée :</b> {wiz['data']['duration']}\n"
                    f"• <b>Vidéo d'installation :</b> {wiz['data']['video']}\n\n"
                    "Appuyez sur <b>✅ Confirmer la livraison</b> pour envoyer au client.",
                    reply_markup={"keyboard": [[{"text": "✅ Confirmer la livraison"}]], "resize_keyboard": True},
                )
                return

        elif mode == "deliver_vpn":
            if step == "link":
                wiz["data"]["link"] = text.strip()
                wiz["step"] = "video"
                send_tg_message(chat_id, "🎬 <b>Envoyez maintenant le lien de la vidéo d'installation</b> :")
                return
            if step == "video":
                wiz["data"]["video"] = text.strip()
                admin_wizards.pop(chat_id, None)
                pending_deliveries[chat_id] = wiz["data"]
                send_tg_message(
                    chat_id,
                    "📋 <b>Vérifiez les informations avant envoi au client :</b>\n"
                    f"• <b>Lien du VPN :</b> {wiz['data']['link']}\n"
                    f"• <b>Vidéo d'installation :</b> {wiz['data']['video']}\n\n"
                    "Appuyez sur <b>✅ Confirmer la livraison</b> pour envoyer au client.",
                    reply_markup={"keyboard": [[{"text": "✅ Confirmer la livraison"}]], "resize_keyboard": True},
                )
                return

        elif mode == "announce":
            set_setting("announcement", text.strip())
            admin_wizards.pop(chat_id, None)
            send_tg_message(chat_id, "📢 <b>Annonce publiée sur le site</b> pour tous les utilisateurs !", reply_markup=admin_keyboard())
            return

        elif mode == "gift":
            if step == "title":
                wiz["data"]["title"] = text.strip()
                wiz["step"] = "code"
                send_tg_message(chat_id, "🎟️ <b>Envoyez le code du Cadeau Pass</b> :")
                return
            if step == "code":
                wiz["data"]["code"] = text.strip()
                wiz["step"] = "key"
                send_tg_message(
                    chat_id,
                    "🔑 <b>Envoyez la clé</b> (ou répondez <b>non</b> s'il n'y a pas de clé, juste le lien et la vidéo d'installation) :",
                )
                return
            if step == "key":
                val = text.strip()
                wiz["data"]["key"] = "" if val.lower() in {"non", "no", "aucune", "-"} else val
                wiz["step"] = "link"
                send_tg_message(chat_id, "🔗 <b>Envoyez maintenant le lien</b> (du panel ou du cadeau) :")
                return
            if step == "link":
                wiz["data"]["link"] = text.strip()
                wiz["step"] = "video"
                send_tg_message(chat_id, "🎬 <b>Envoyez maintenant le lien de la vidéo d'installation</b> :")
                return
            if step == "video":
                video_url = text.strip()
                key_val = wiz["data"].get("key", "")
                validity_txt = f"Clé : {key_val}" if key_val else "Sans clé • Lien & Vidéo"
                exec_sql(
                    """
                    INSERT INTO gifts (title, code, key_code, link_url, video_url, validity, active, created_at)
                    VALUES (?, ?, ?, ?, ?, ?, 1, ?)
                    """,
                    (
                        wiz["data"]["title"],
                        wiz["data"]["code"],
                        key_val,
                        wiz["data"].get("link", ""),
                        video_url,
                        validity_txt,
                        now_haiti_str(),
                    ),
                )
                admin_wizards.pop(chat_id, None)
                send_tg_message(
                    chat_id,
                    "🎁 <b>Cadeau Pass publié</b> pour tous les utilisateurs sur le site !",
                    reply_markup=admin_keyboard(),
                )
                return

        elif mode == "links":
            parts = [p.strip() for p in text.split("|", 1)]
            if len(parts) == 2:
                set_setting("default_panel_link", parts[0])
                set_setting("default_video_link", parts[1])
            else:
                set_setting("default_video_link", text.strip())
            admin_wizards.pop(chat_id, None)
            send_tg_message(chat_id, "🔗 <b>Liens enregistrés</b>.", reply_markup=admin_keyboard())
            return

        elif mode == "natcash":
            parts = [p.strip() for p in text.split("|", 1)]
            set_setting("natcash_number", parts[0])
            if len(parts) == 2 and parts[1]:
                set_setting("natcash_holder", parts[1])
            admin_wizards.pop(chat_id, None)
            send_tg_message(chat_id, "💳 <b>Informations NatCash mises à jour</b>.", reply_markup=admin_keyboard())
            return

    if text == "📊 Finances":
        send_tg_message(chat_id, compute_finances_report(), reply_markup=admin_keyboard())
    elif text == "📢 Annonce":
        admin_wizards[chat_id] = {"mode": "announce", "step": "text", "data": {}}
        send_tg_message(chat_id, "📢 <b>Envoyez le texte de l'annonce</b> à publier sur le site :", reply_markup=admin_keyboard())
    elif text == "🎁 Cadeau Pass":
        admin_wizards[chat_id] = {"mode": "gift", "step": "title", "data": {}}
        send_tg_message(chat_id, "🎁 <b>Envoyez le titre du Cadeau Pass</b> :", reply_markup=admin_keyboard())
    elif text == "🔗 Lien / Vidéo":
        admin_wizards[chat_id] = {"mode": "links", "step": "links_pair", "data": {}}
        send_tg_message(
            chat_id,
            "🔗 <b>Envoyez le lien et le lien vidéo</b> séparés par <code>|</code> (ou juste le lien vidéo) :",
            reply_markup=admin_keyboard(),
        )
    elif text == "💳 NatCash":
        admin_wizards[chat_id] = {"mode": "natcash", "step": "info", "data": {}}
        send_tg_message(
            chat_id,
            "💳 <b>Envoyez le numéro NatCash</b> (optionnel : <code>+509 ... | Nom du compte</code>) :",
            reply_markup=admin_keyboard(),
        )
    elif text == "📦 Commandes":
        recent = exec_sql("SELECT * FROM orders ORDER BY id DESC LIMIT 8", fetchall=True) or []
        if not recent:
            send_tg_message(chat_id, "📦 <b>Aucune commande enregistrée.</b>", reply_markup=admin_keyboard())
        else:
            lines = ["📦 <b>DERNIÈRES COMMANDES (HAÏTI)</b>", ""]
            for o in recent:
                lines.append(
                    f"• <code>{o['order_code']}</code> — <b>{o['customer_name']}</b> — <b>{o['total_htg']} HTG</b> [<i>{o['status']}</i>] ({o['created_at']})"
                )
            send_tg_message(chat_id, "\n".join(lines), reply_markup=admin_keyboard())
    elif text == "💾 Sauvegarde":
        snapshot = {
            "exported_at_haiti": now_haiti_str(),
            "settings": exec_sql("SELECT * FROM settings", fetchall=True),
            "catalog_items": exec_sql("SELECT * FROM catalog_items", fetchall=True),
            "orders": exec_sql("SELECT * FROM orders", fetchall=True),
            "gifts": exec_sql("SELECT * FROM gifts", fetchall=True),
            "reviews": exec_sql("SELECT * FROM reviews", fetchall=True),
        }
        buf = io.BytesIO(json.dumps(snapshot, ensure_ascii=False, indent=2).encode("utf-8"))
        tg_api(
            "sendDocument",
            {"chat_id": chat_id, "caption": f"💾 Sauvegarde SHADOW PASS ({now_haiti_str()})"},
            files={"document": ("shadow_pass_backup.json", buf)},
        )
    else:
        send_tg_message(chat_id, "⚙️ <b>Menu administrateur SHADOW PASS prêt.</b>", reply_markup=admin_keyboard())


def handle_callback(cb: dict):
    chat_id = str(cb.get("message", {}).get("chat", {}).get("id", ""))
    if ADMIN_CHAT_ID and chat_id != ADMIN_CHAT_ID:
        return
    data = cb.get("data", "")
    tg_api("answerCallbackQuery", {"callback_query_id": cb.get("id")})

    if data.startswith("approve:"):
        order_id = int(data.split(":", 1)[1])
        order = exec_sql("SELECT * FROM orders WHERE id = ?", (order_id,), fetchone=True)
        if not order:
            send_tg_message(chat_id, "❌ <b>Commande introuvable.</b>")
            return
        exec_sql("UPDATE orders SET status = 'approved' WHERE id = ?", (order_id,))

        add_user_notification(
            user_id=order["user_id"],
            title=f"Paiement approuvé — Commande {order['order_code']}",
            message="Votre commande a été approuvée et votre paiement a bien été validé. Veuillez patienter en attente de votre livraison.",
        )

        items = json.loads(order.get("items_json") or "[]")
        is_panel = any("panel" in (it.get("product_name") or "").lower() for it in items)
        durations_txt = ", ".join(it.get("duration", "") for it in items if it.get("duration")) or "Durée achat"

        if is_panel:
            admin_wizards[chat_id] = {
                "mode": "deliver_panel",
                "step": "link",
                "data": {"order_id": order_id, "is_panel": True, "default_duration": durations_txt},
            }
            send_tg_message(
                chat_id,
                f"✅ <b>Commande {order['order_code']} approuvée</b> (Client : <b>{order['customer_name']}</b> — <b>{order['total_htg']} HTG</b>).\n"
                "Le client a reçu le message d'attente dans sa cloche de notification.\n\n"
                "🔗 <b>Envoyez maintenant le lien du Panel</b> :",
            )
        else:
            admin_wizards[chat_id] = {
                "mode": "deliver_vpn",
                "step": "link",
                "data": {"order_id": order_id, "is_panel": False, "default_duration": durations_txt},
            }
            send_tg_message(
                chat_id,
                f"✅ <b>Commande {order['order_code']} approuvée</b> (Client : <b>{order['customer_name']}</b> — <b>{order['total_htg']} HTG</b>).\n"
                "Le client a reçu le message d'attente dans sa cloche de notification.\n\n"
                "🔗 <b>Envoyez maintenant le lien du VPN</b> :",
            )

    elif data.startswith("reject:"):
        order_id = int(data.split(":", 1)[1])
        order = exec_sql("SELECT * FROM orders WHERE id = ?", (order_id,), fetchone=True)
        if not order:
            return
        reason = "Informations mal renseignées ou preuve de paiement non conforme."
        exec_sql("UPDATE orders SET status = 'rejected', reject_reason = ? WHERE id = ?", (reason, order_id))
        add_user_notification(
            user_id=order["user_id"],
            title=f"Commande refusée — {order['order_code']}",
            message=f"Votre commande a été refusée : {reason}",
        )
        send_tg_message(chat_id, f"❌ <b>Commande</b> <code>{order['order_code']}</code> <b>refusée</b> et client notifié.", reply_markup=admin_keyboard())


def poll_telegram():
    offset = None
    while True:
        if not TELEGRAM_TOKEN:
            time.sleep(10)
            continue
        params = {"timeout": 25}
        if offset is not None:
            params["offset"] = offset
        try:
            resp = requests.get(f"https://api.telegram.org/bot{TELEGRAM_TOKEN}/getUpdates", params=params, timeout=30).json()
            if resp.get("ok"):
                for upd in resp.get("result", []):
                    offset = upd["update_id"] + 1
                    if "callback_query" in upd:
                        handle_callback(upd["callback_query"])
                    elif "message" in upd and "text" in upd["message"]:
                        msg = upd["message"]
                        chat_id = str(msg["chat"]["id"])
                        text = msg["text"].strip()
                        if ADMIN_CHAT_ID and chat_id == ADMIN_CHAT_ID:
                            handle_admin_text(chat_id, text)
                        elif text.startswith("/start"):
                            send_tg_message(chat_id, f"Bienvenue sur <b>{APP_NAME}</b> !")
        except Exception as exc:
            print(f"[TG POLL ERROR] {exc}")
            time.sleep(5)


init_db()
threading.Thread(target=poll_telegram, daemon=True).start()

if __name__ == "__main__":
    port = int(os.environ.get("PORT", 5000))
    app.run(host="0.0.0.0", port=port)

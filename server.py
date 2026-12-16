import asyncio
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
log = logging.getLogger("shadow_pass_server")

BOT_TOKEN = os.getenv("BOT_TOKEN", "").strip()
PORT = int(os.getenv("PORT", "10000"))
ADMIN_PIN = os.getenv("ADMIN_PIN", "shadow 2026").strip().lower()
MAX_ADMINS = 1

ENV_ALLOWED_ADMINS = [
    x.strip() for x in os.getenv("ALLOWED_ADMIN_IDS", "").split(",") if x.strip().isdigit()
][:MAX_ADMINS]

MERCHANT_NATCASH = "+509 56466804"
DEFAULT_DELIVERY_LINK = "https://t.me/shadow_pass_support"
DAILY_BACKUP_SECONDS = 86400

BASE_DIR = Path(__file__).parent
DB_PATH = BASE_DIR / "shadow_pass.db"

bot: Bot | None = Bot(token=BOT_TOKEN) if BOT_TOKEN else None
dp = Dispatcher()

ADMIN_WIZARDS: dict[int, dict] = {}

OFFICIAL_CATALOG = [
    {
        "category": "PASS ANDROID",
        "subtitle": "Appareils Android — Accès rapide & stable",
        "plans": [
            {"id": "android_2d", "duration": "2 jours", "price_htg": 701, "profit_htg": 250, "supplier_htg": 451},
            {"id": "android_7d", "duration": "7 jours", "price_htg": 1178, "profit_htg": 500, "supplier_htg": 678},
            {"id": "android_30d", "duration": "30 jours", "price_htg": 2244, "profit_htg": 1000, "supplier_htg": 1244},
            {"id": "android_perm", "duration": "Permanent", "price_htg": 14331, "profit_htg": 3000, "supplier_htg": 11331},
        ],
    },
    {
        "category": "PASS IPHONE",
        "subtitle": "Appareils iPhone / iOS — Connexion dédiée",
        "plans": [
            {"id": "iphone_1d", "duration": "1 jour", "price_htg": 701, "profit_htg": 250, "supplier_htg": 451},
            {"id": "iphone_7d", "duration": "7 jours", "price_htg": 1178, "profit_htg": 500, "supplier_htg": 678},
            {"id": "iphone_perm", "duration": "Permanent", "price_htg": 14310, "profit_htg": 3000, "supplier_htg": 11310},
        ],
    },
    {
        "category": "PASS ÉMULATEUR",
        "subtitle": "Émulateurs PC — Haute fluidité",
        "plans": [
            {"id": "emu_1d", "duration": "1 jour", "price_htg": 701, "profit_htg": 250, "supplier_htg": 451},
            {"id": "emu_15d", "duration": "15 jours", "price_htg": 1404, "profit_htg": 500, "supplier_htg": 904},
            {"id": "emu_30d", "duration": "30 jours", "price_htg": 2584, "profit_htg": 1000, "supplier_htg": 1584},
            {"id": "emu_perm", "duration": "Permanent", "price_htg": 14331, "profit_htg": 3000, "supplier_htg": 11331},
        ],
    },
]

HTML_PAGE = """<!DOCTYPE html>
<html lang="fr">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>SHADOW PASS — Noir & Or</title>
  <style>
    :root {
      --bg: #08090c;
      --surface: #11131a;
      --surface-2: #171a24;
      --gold: #f5c451;
      --gold-dark: #c99222;
      --text: #f7f4eb;
      --muted: #a6a093;
      --border: rgba(245, 196, 81, 0.22);
    }
    * { box-sizing: border-box; margin: 0; padding: 0; font-family: system-ui, -apple-system, sans-serif; }
    body { background: var(--bg); color: var(--text); padding: 16px 14px 56px; }
    .wrap { max-width: 980px; margin: 0 auto; }
    .card {
      background: var(--surface);
      border: 1px solid var(--border);
      border-radius: 16px;
      padding: 18px;
      margin-bottom: 16px;
    }
    .header {
      display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: 12px;
      border-bottom: 2px solid var(--gold-dark);
    }
    .logo-row { display: flex; align-items: center; gap: 12px; }
    .logo-box {
      width: 44px; height: 44px; border-radius: 12px;
      background: linear-gradient(135deg, var(--gold), var(--gold-dark));
      color: #08090c; font-weight: 900; display: grid; place-items: center; font-size: 1.05rem;
    }
    .title { font-size: 1.3rem; font-weight: 800; letter-spacing: 1px; color: var(--gold); }
    .sub { font-size: 0.85rem; color: var(--muted); }
    .badge {
      background: var(--surface-2); border: 1px solid var(--border);
      padding: 8px 12px; border-radius: 10px; font-size: 0.84rem; color: var(--gold);
    }
    .banner {
      background: linear-gradient(90deg, rgba(245,196,81,0.14), rgba(201,146,34,0.05));
      border: 1px solid var(--border); border-left: 4px solid var(--gold);
      border-radius: 12px; padding: 12px 16px; margin-bottom: 16px; font-size: 0.92rem;
    }
    .tabs { display: flex; flex-wrap: wrap; gap: 8px; margin-bottom: 16px; }
    .tab {
      padding: 10px 16px; border-radius: 10px; border: 1px solid var(--border);
      background: var(--surface); color: var(--text); font-weight: 700; cursor: pointer; font-size: 0.9rem;
    }
    .tab.active {
      background: linear-gradient(135deg, var(--gold), var(--gold-dark));
      color: #08090c; border-color: var(--gold);
    }
    .grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(210px, 1fr)); gap: 12px; margin-bottom: 18px; }
    .plan {
      background: var(--surface); border: 1px solid var(--border); border-radius: 14px;
      padding: 16px; display: flex; flex-direction: column; justify-content: space-between; gap: 14px;
    }
    .plan-cat { font-size: 0.72rem; font-weight: 800; color: var(--gold); letter-spacing: 0.8px; text-transform: uppercase; }
    .plan-dur { font-size: 1.2rem; font-weight: 800; margin-top: 4px; }
    .plan-price { font-size: 1.4rem; font-weight: 900; color: var(--gold); margin-top: 8px; }
    .btn {
      width: 100%; padding: 11px 14px; border: none; border-radius: 10px;
      background: linear-gradient(135deg, var(--gold), var(--gold-dark));
      color: #08090c; font-weight: 800; font-size: 0.92rem; cursor: pointer;
    }
    .split { display: grid; grid-template-columns: repeat(auto-fit, minmax(300px, 1fr)); gap: 16px; }
    h2 { font-size: 1.05rem; color: var(--gold); margin-bottom: 12px; }
    .natcash-info {
      background: var(--surface-2); border: 1px solid var(--border); border-radius: 10px;
      padding: 12px; margin-bottom: 12px; font-size: 0.9rem; line-height: 1.5;
    }
    .field { margin-bottom: 11px; }
    label { display: block; font-size: 0.82rem; color: var(--muted); margin-bottom: 4px; }
    input, select {
      width: 100%; padding: 10px 12px; border-radius: 10px;
      border: 1px solid var(--border); background: var(--bg); color: var(--text); font-size: 0.94rem;
    }
    .msg { margin-top: 10px; padding: 10px 12px; border-radius: 10px; font-size: 0.88rem; display: none; }
    .msg.ok { display: block; background: rgba(245,196,81,0.14); border: 1px solid var(--gold); color: var(--gold); }
    .msg.err { display: block; background: rgba(220,60,60,0.18); border: 1px solid #e05252; color: #ffb5b5; }
    .order-box {
      background: var(--surface-2); border: 1px solid var(--border); border-radius: 10px;
      padding: 11px 12px; margin-bottom: 10px; font-size: 0.88rem;
    }
    .order-top { display: flex; justify-content: space-between; font-weight: 800; margin-bottom: 4px; }
    .st { color: var(--gold); }
    .small-btn {
      padding: 8px 12px; border-radius: 8px; border: 1px solid var(--border);
      background: var(--surface-2); color: var(--gold); font-weight: 700; cursor: pointer; margin-bottom: 10px;
    }
  </style>
</head>
<body>
  <div class="wrap">
    <div class="card header">
      <div class="logo-row">
        <div class="logo-box">SP</div>
        <div>
          <div class="title">SHADOW PASS</div>
          <div class="sub">Pass VPN · Android, iPhone & Émulateur</div>
        </div>
      </div>
      <div id="clientBadge" class="badge">Client : non connecté</div>
    </div>

    <div id="announcementBox" class="banner">Chargement...</div>

    <div id="categoryTabs" class="tabs"></div>
    <div id="plansGrid" class="grid"></div>

    <div class="split">
      <div class="card">
        <h2>Commander via NatCash</h2>
        <div class="natcash-info">
          Numéro officiel NatCash : <strong>+509 56466804</strong><br />
          Envoyez le montant exact puis saisissez votre transcode.
        </div>
        <form id="orderForm">
          <div class="field">
            <label for="clientName">Nom complet</label>
            <input id="clientName" type="text" placeholder="Ex : Marc Antoine" required />
          </div>
          <div class="field">
            <label for="clientPhone">Numéro NatCash (8 chiffres)</label>
            <input id="clientPhone" type="text" placeholder="Ex : 56466804" required />
          </div>
          <div class="field">
            <label for="orderCategory">Catégorie</label>
            <select id="orderCategory"></select>
          </div>
          <div class="field">
            <label for="orderDuration">Durée</label>
            <select id="orderDuration"></select>
          </div>
          <div class="field">
            <label for="orderTranscode">Transcode NatCash</label>
            <input id="orderTranscode" type="text" placeholder="Ex : NC784512" required />
          </div>
          <button type="submit" class="btn">Valider la commande</button>
        </form>
        <div id="formMsg" class="msg"></div>
      </div>

      <div class="card">
        <h2>Mes commandes</h2>
        <button id="refreshBtn" type="button" class="small-btn">Actualiser</button>
        <div id="ordersList"><div class="sub">Aucune commande affichée.</div></div>
      </div>
    </div>
  </div>

  <script>
    let CATALOG = [];
    let ACTIVE_CAT = "PASS ANDROID";
    let TOKEN = localStorage.getItem("sp_token") || "";

    function showMsg(txt, err = false) {
      const el = document.getElementById("formMsg");
      el.textContent = txt;
      el.className = "msg " + (err ? "err" : "ok");
    }

    function fillSelects(catName = null, durName = null) {
      const catSel = document.getElementById("orderCategory");
      const durSel = document.getElementById("orderDuration");
      catSel.innerHTML = CATALOG.map(c => `<option value="${c.category}">${c.category}</option>`).join("");
      const chosenCat = catName || ACTIVE_CAT || (CATALOG[0] && CATALOG[0].category) || "";
      catSel.value = chosenCat;

      const cObj = CATALOG.find(c => c.category === chosenCat) || CATALOG[0];
      const plans = cObj ? cObj.plans : [];
      durSel.innerHTML = plans.map(p => `<option value="${p.duration}">${p.duration} — ${Number(p.price_htg).toLocaleString("fr-FR")} HTG</option>`).join("");
      if (durName && plans.some(p => p.duration === durName)) {
        durSel.value = durName;
      }
    }

    function renderUI() {
      const tabs = document.getElementById("categoryTabs");
      const grid = document.getElementById("plansGrid");

      tabs.innerHTML = CATALOG.map(c =>
        `<button type="button" class="tab ${c.category === ACTIVE_CAT ? "active" : ""}" data-cat="${c.category}">${c.category}</button>`
      ).join("");

      tabs.querySelectorAll(".tab").forEach(b => {
        b.onclick = () => {
          ACTIVE_CAT = b.dataset.cat;
          renderUI();
          fillSelects(ACTIVE_CAT);
        };
      });

      const cObj = CATALOG.find(c => c.category === ACTIVE_CAT) || CATALOG[0];
      if (!cObj) return;

      grid.innerHTML = cObj.plans.map(p => `
        <div class="plan">
          <div>
            <div class="plan-cat">${cObj.category}</div>
            <div class="plan-dur">${p.duration}</div>
            <div class="plan-price">${Number(p.price_htg).toLocaleString("fr-FR")} HTG</div>
          </div>
          <button type="button" class="btn pick-btn" data-cat="${cObj.category}" data-dur="${p.duration}">Choisir</button>
        </div>
      `).join("");

      grid.querySelectorAll(".pick-btn").forEach(b => {
        b.onclick = () => {
          ACTIVE_CAT = b.dataset.cat;
          renderUI();
          fillSelects(b.dataset.cat, b.dataset.dur);
          document.getElementById("orderTranscode").focus();
          showMsg(`Sélection : ${b.dataset.cat} (${b.dataset.dur})`);
        };
      });
    }

    async function loadCatalog() {
      const r = await fetch("/api/catalog");
      const d = await r.json();
      CATALOG = d.catalog || [];
      document.getElementById("announcementBox").textContent = d.announcement || "SHADOW PASS";
      if (CATALOG.length && !CATALOG.some(c => c.category === ACTIVE_CAT)) {
        ACTIVE_CAT = CATALOG[0].category;
      }
      renderUI();
      fillSelects(ACTIVE_CAT);
    }

    async function loadOrders() {
      if (!TOKEN) return;
      const r = await fetch("/api/client/orders", { headers: { Authorization: "Bearer " + TOKEN } });
      const d = await r.json();
      if (!d.ok) return;
      document.getElementById("clientBadge").textContent =
        `${d.client.name} (${d.client.phone}) · Bonus : ${Number(d.client.bonus_htg).toLocaleString("fr-FR")} HTG`;

      const box = document.getElementById("ordersList");
      if (!d.orders.length) {
        box.innerHTML = `<div class="sub">Aucune commande.</div>`;
        return;
      }
      box.innerHTML = d.orders.map(o => `
        <div class="order-box">
          <div class="order-top">
            <span>#${o.id} · ${o.category} (${o.duration})</span>
            <span class="st">${o.status}</span>
          </div>
          <div class="sub">${Number(o.price_htg).toLocaleString("fr-FR")} HTG · Transcode : ${o.transcode} · ${o.date}</div>
          ${o.deliveryInfo ? `<div style="margin-top:5px;color:#f5c451;font-weight:700;">${o.deliveryInfo}</div>` : ""}
        </div>
      `).join("");
    }

    document.getElementById("orderCategory").onchange = e => fillSelects(e.target.value);

    document.getElementById("orderForm").onsubmit = async e => {
      e.preventDefault();
      const body = {
        name: document.getElementById("clientName").value.trim(),
        phone: document.getElementById("clientPhone").value.trim(),
        category: document.getElementById("orderCategory").value,
        duration: document.getElementById("orderDuration").value,
        transcode: document.getElementById("orderTranscode").value.trim()
      };
      const r = await fetch("/api/orders", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(body)
      });
      const d = await r.json();
      if (!d.ok) {
        showMsg(d.error || "Erreur", true);
        return;
      }
      if (d.token) {
        TOKEN = d.token;
        localStorage.setItem("sp_token", TOKEN);
      }
      document.getElementById("orderTranscode").value = "";
      showMsg(`Commande #${d.orderId} envoyée. Vérification NatCash +509 56466804 en cours.`);
      await loadOrders();
    };

    document.getElementById("refreshBtn").onclick = loadOrders;

    (async () => {
      await loadCatalog();
      await loadOrders();
    })();
  </script>
</body>
</html>
"""


# ───────────────────────────── Base SQLite ─────────────────────────────
def get_db() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def init_db():
    with get_db() as conn:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS clients (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL,
                phone TEXT UNIQUE NOT NULL,
                token TEXT UNIQUE NOT NULL,
                bonus_htg REAL DEFAULT 0,
                created_at INTEGER NOT NULL
            );

            CREATE TABLE IF NOT EXISTS orders (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                client_id INTEGER NOT NULL,
                category TEXT NOT NULL,
                duration TEXT NOT NULL,
                price_htg REAL NOT NULL,
                profit_htg REAL NOT NULL,
                supplier_htg REAL NOT NULL,
                transcode TEXT NOT NULL,
                status TEXT NOT NULL,
                delivery_info TEXT DEFAULT '',
                created_at INTEGER NOT NULL
            );

            CREATE TABLE IF NOT EXISTS site_config (
                key TEXT PRIMARY KEY,
                value TEXT NOT NULL
            );
            """
        )

        defaults = {
            "announcement": "SHADOW PASS — Pass VPN Android, iPhone & Émulateur · NatCash +509 56466804.",
            "merchant_natcash": MERCHANT_NATCASH,
            "delivery_link": DEFAULT_DELIVERY_LINK,
            "catalog_json": json.dumps(OFFICIAL_CATALOG, ensure_ascii=False),
            "authorized_admins": json.dumps(ENV_ALLOWED_ADMINS),
            "auto_backup_daily": "off",
            "last_backup_at": "0",
        }
        for k, v in defaults.items():
            conn.execute("INSERT OR IGNORE INTO site_config (key, value) VALUES (?, ?)", (k, v))


def get_cfg(key: str, default: str = "") -> str:
    with get_db() as conn:
        row = conn.execute("SELECT value FROM site_config WHERE key = ?", (key,)).fetchone()
        return row["value"] if row else default


def set_cfg(key: str, value: str):
    with get_db() as conn:
        conn.execute(
            "INSERT INTO site_config (key, value) VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
            (key, value),
        )


def get_catalog() -> list[dict]:
    raw = get_cfg("catalog_json", "")
    if raw:
        try:
            data = json.loads(raw)
            if isinstance(data, list) and data:
                return data
        except Exception:
            pass
    return OFFICIAL_CATALOG


def find_plan(category: str, duration: str) -> dict | None:
    for cat in get_catalog():
        if cat.get("category") == category:
            for p in cat.get("plans", []):
                if p.get("duration") == duration:
                    return p
    return None


def normalize_phone(phone: str) -> str:
    digits = "".join(ch for ch in phone if ch.isdigit())
    if digits.startswith("509") and len(digits) == 11:
        digits = digits[3:]
    return digits


# ───────────────────────────── Admin Unique (1 seul compte) ─────────────────────────────
def get_authorized_admin() -> str | None:
    if ENV_ALLOWED_ADMINS:
        return ENV_ALLOWED_ADMINS[0]
    try:
        raw = json.loads(get_cfg("authorized_admins", "[]") or "[]")
        ids = [str(x).strip() for x in raw if str(x).strip().isdigit()]
        return ids[0] if ids else None
    except Exception:
        return None


def is_authorized_admin(chat_id: int) -> bool:
    adm = get_authorized_admin()
    return adm is not None and str(chat_id) == adm


def set_single_authorized_admin(chat_id_str: str) -> tuple[bool, str]:
    clean_id = "".join(ch for ch in chat_id_str if ch.isdigit())
    if not clean_id:
        return False, "ID Telegram invalide."
    current = get_authorized_admin()
    if current and current != clean_id:
        return False, "Un seul compte Telegram est autorisé sur ce bot."
    set_cfg("authorized_admins", json.dumps([clean_id]))
    return True, f"Compte admin unique activé ({clean_id})."


def admin_menu_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(text="🎁 Bonus", callback_data="sp_menu:bonus"),
                InlineKeyboardButton(text="🔗 Lien", callback_data="sp_menu:link"),
            ],
            [
                InlineKeyboardButton(text="📢 Annonce", callback_data="sp_menu:annonce"),
                InlineKeyboardButton(text="📊 Finances", callback_data="sp_menu:stats"),
            ],
            [
                InlineKeyboardButton(text="📦 Commandes", callback_data="sp_menu:orders"),
                InlineKeyboardButton(text="💾 Sauvegarde", callback_data="sp_menu:backup"),
            ],
        ]
    )


async def notify_admin_order(order_id: int, client_name: str, phone: str, category: str, duration: str, price_htg: float, transcode: str):
    if not bot:
        return
    adm = get_authorized_admin()
    if not adm:
        log.warning("Aucun admin connecté. Envoyez '/admin <PIN>' au bot.")
        return

    kb = InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(text="Oui", callback_data=f"sp_ord:yes:{order_id}"),
                InlineKeyboardButton(text="Non", callback_data=f"sp_ord:no:{order_id}"),
            ]
        ]
    )
    txt = (
        f"🆕 Commande SHADOW PASS #{order_id}\n"
        f"• Client : {client_name} (+509 {phone})\n"
        f"• Produit : {category} — {duration}\n"
        f"• Montant : {price_htg:.0f} HTG\n"
        f"• NatCash : {MERCHANT_NATCASH}\n"
        f"• Transcode : {transcode}\n\n"
        f"Valider ce paiement ?"
    )
    try:
        await bot.send_message(chat_id=int(adm), text=txt, reply_markup=kb)
    except Exception as exc:
        log.warning("Erreur notification admin : %s", exc)


# ───────────────────────────── Export & Restauration JSON ─────────────────────────────
def build_backup_payload() -> dict:
    with get_db() as conn:
        return {
            "clients": [dict(r) for r in conn.execute("SELECT * FROM clients").fetchall()],
            "orders": [dict(r) for r in conn.execute("SELECT * FROM orders").fetchall()],
            "site_config": [dict(r) for r in conn.execute("SELECT * FROM site_config").fetchall()],
        }


def apply_backup_payload(raw: dict) -> tuple[int, int]:
    if not isinstance(raw, dict):
        raise ValueError("JSON invalide.")

    with get_db() as conn:
        for cfg in raw.get("site_config", []):
            if "key" in cfg and "value" in cfg:
                if str(cfg["key"]) == "authorized_admins" and ENV_ALLOWED_ADMINS:
                    continue
                conn.execute(
                    "INSERT INTO site_config (key, value) VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                    (str(cfg["key"]), str(cfg["value"])),
                )

        clients_list = raw.get("clients", [])
        for c in clients_list:
            phone = normalize_phone(str(c.get("phone", "")))
            if len(phone) != 8 or not c.get("name"):
                continue
            existing = conn.execute("SELECT id FROM clients WHERE phone = ?", (phone,)).fetchone()
            if existing:
                conn.execute(
                    "UPDATE clients SET name = ?, bonus_htg = ? WHERE phone = ?",
                    (str(c["name"]), float(c.get("bonus_htg", 0)), phone),
                )
            else:
                conn.execute(
                    "INSERT INTO clients (name, phone, token, bonus_htg, created_at) VALUES (?, ?, ?, ?, ?)",
                    (
                        str(c["name"]),
                        phone,
                        str(c.get("token") or secrets.token_urlsafe(24)),
                        float(c.get("bonus_htg", 0)),
                        int(c.get("created_at") or time.time()),
                    ),
                )

        phone_to_id = {r["phone"]: r["id"] for r in conn.execute("SELECT id, phone FROM clients").fetchall()}
        old_id_to_phone = {
            c["id"]: normalize_phone(str(c.get("phone", "")))
            for c in clients_list
            if "id" in c and c.get("phone")
        }

        orders_list = raw.get("orders", [])
        restored_orders = 0
        if orders_list:
            conn.execute("DELETE FROM orders")
            for o in orders_list:
                ph = old_id_to_phone.get(o.get("client_id"))
                cid = phone_to_id.get(ph) if ph else None
                if cid:
                    conn.execute(
                        """
                        INSERT INTO orders (client_id, category, duration, price_htg, profit_htg, supplier_htg, transcode, status, delivery_info, created_at)
                        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                        """,
                        (
                            cid,
                            str(o.get("category", "")),
                            str(o.get("duration", "")),
                            float(o.get("price_htg", 0)),
                            float(o.get("profit_htg", 0)),
                            float(o.get("supplier_htg", 0)),
                            str(o.get("transcode", "")),
                            str(o.get("status", "En attente")),
                            str(o.get("delivery_info", "")),
                            int(o.get("created_at") or time.time()),
                        ),
                    )
                    restored_orders += 1

        return len(phone_to_id), restored_orders


async def send_backup_to_admin(label: str = "📦 Sauvegarde SHADOW PASS"):
    if not bot:
        return
    adm = get_authorized_admin()
    if not adm:
        return
    payload = build_backup_payload()
    raw_json = json.dumps(payload, ensure_ascii=False, indent=2)
    doc = BufferedInputFile(raw_json.encode("utf-8"), filename="shadow_pass_backup.json")
    caption = (
        f"{label} ({len(payload['clients'])} clients, {len(payload['orders'])} commandes).\n"
        f"Gardez ce fichier en lieu sûr."
    )
    try:
        await bot.send_document(chat_id=int(adm), document=doc, caption=caption)
    except Exception as exc:
        log.warning("Erreur envoi sauvegarde : %s", exc)


async def daily_backup_loop():
    while True:
        try:
            await asyncio.sleep(60)
            if not bot or get_cfg("auto_backup_daily", "off") != "on":
                continue
            now = int(time.time())
            last_at = int(get_cfg("last_backup_at", "0") or "0")
            if now - last_at >= DAILY_BACKUP_SECONDS:
                set_cfg("last_backup_at", str(now))
                await send_backup_to_admin("🕒 Sauvegarde quotidienne SHADOW PASS")
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            log.warning("Erreur boucle sauvegarde : %s", exc)


# ───────────────────────────── Routes HTTP & API ─────────────────────────────
async def handle_index(request: web.Request):
    return web.Response(text=HTML_PAGE, content_type="text/html")


async def handle_health(request: web.Request):
    return web.Response(text="OK", status=200)


async def api_catalog(request: web.Request):
    public_catalog = []
    for cat in get_catalog():
        public_plans = [
            {
                "id": p["id"],
                "duration": p["duration"],
                "price_htg": p["price_htg"],
            }
            for p in cat.get("plans", [])
        ]
        public_catalog.append(
            {
                "category": cat["category"],
                "subtitle": cat.get("subtitle", ""),
                "plans": public_plans,
            }
        )

    return web.json_response(
        {
            "brand": "SHADOW PASS",
            "announcement": get_cfg("announcement"),
            "merchantNatcash": get_cfg("merchant_natcash", MERCHANT_NATCASH),
            "catalog": public_catalog,
        }
    )


async def api_client_orders(request: web.Request):
    token = request.headers.get("Authorization", "").replace("Bearer ", "").strip()
    if not token:
        return web.json_response({"ok": False, "error": "Session requise."}, status=401)
    with get_db() as conn:
        client = conn.execute("SELECT * FROM clients WHERE token = ?", (token,)).fetchone()
        if not client:
            return web.json_response({"ok": False, "error": "Session invalide."}, status=401)
        rows = conn.execute(
            "SELECT id, category, duration, price_htg, transcode, status, delivery_info, created_at FROM orders WHERE client_id = ? ORDER BY id DESC",
            (client["id"],),
        ).fetchall()
        orders = [
            {
                "id": r["id"],
                "category": r["category"],
                "duration": r["duration"],
                "price_htg": r["price_htg"],
                "transcode": r["transcode"],
                "status": r["status"],
                "deliveryInfo": r["delivery_info"] if r["status"] == "Validé" else "",
                "date": time.strftime("%d/%m/%Y %H:%M", time.localtime(int(r["created_at"]))),
            }
            for r in rows
        ]
        return web.json_response(
            {
                "ok": True,
                "client": {
                    "name": client["name"],
                    "phone": "+509 " + client["phone"],
                    "bonus_htg": float(client["bonus_htg"]),
                },
                "orders": orders,
            }
        )


async def api_create_order(request: web.Request):
    data = await request.json()
    name = (data.get("name") or "").strip()
    phone = normalize_phone(data.get("phone") or "")
    category = (data.get("category") or "").strip()
    duration = (data.get("duration") or "").strip()
    transcode = "".join(ch for ch in (data.get("transcode") or "") if ch.isalnum()).upper()

    if len(name) < 2 or len(phone) != 8:
        return web.json_response({"ok": False, "error": "Nom complet et numéro NatCash (8 chiffres) requis."}, status=400)

    plan = find_plan(category, duration)
    if not plan:
        return web.json_response({"ok": False, "error": "Offre ou durée invalide pour cette catégorie."}, status=400)

    if len(transcode) < 5:
        return web.json_response({"ok": False, "error": "Entrez un transcode NatCash valide (min. 5 caractères)."}, status=400)

    now = int(time.time())
    with get_db() as conn:
        client = conn.execute("SELECT * FROM clients WHERE phone = ?", (phone,)).fetchone()
        if client:
            token = client["token"]
            conn.execute("UPDATE clients SET name = ? WHERE id = ?", (name, client["id"]))
            client_id = client["id"]
            bonus_htg = float(client["bonus_htg"])
        else:
            token = secrets.token_urlsafe(24)
            cur_c = conn.execute(
                "INSERT INTO clients (name, phone, token, bonus_htg, created_at) VALUES (?, ?, ?, 0, ?)",
                (name, phone, token, now),
            )
            client_id = cur_c.lastrowid
            bonus_htg = 0.0

        price_htg = float(plan["price_htg"])
        profit_htg = float(plan["profit_htg"])
        supplier_htg = float(plan["supplier_htg"])

        cur_o = conn.execute(
            """
            INSERT INTO orders (client_id, category, duration, price_htg, profit_htg, supplier_htg, transcode, status, delivery_info, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, 'En attente', '', ?)
            """,
            (client_id, category, duration, price_htg, profit_htg, supplier_htg, transcode, now),
        )
        order_id = cur_o.lastrowid

    asyncio.create_task(notify_admin_order(order_id, name, phone, category, duration, price_htg, transcode))
    return web.json_response(
        {
            "ok": True,
            "orderId": order_id,
            "status": "En attente",
            "token": token,
            "client": {"name": name, "phone": "+509 " + phone, "bonus_htg": bonus_htg},
        }
    )


# ───────────────────────────── Commandes & Menu Bot Telegram ─────────────────────────────
@dp.message(CommandStart())
async def cmd_start(message: Message):
    if not is_authorized_admin(message.chat.id):
        await message.answer("🔒 SHADOW PASS — accès réservé à l'administrateur unique.")
        return
    await message.answer("🎛️ Menu SHADOW PASS :", reply_markup=admin_menu_keyboard())


@dp.message(Command("admin"))
async def cmd_admin(message: Message):
    raw = (message.text or "").strip()
    code = raw[len("/admin") :].strip().lower()
    if code != ADMIN_PIN:
        await message.answer("🔒 PIN invalide.")
        return
    ok, msg = set_single_authorized_admin(str(message.chat.id))
    await message.answer(("✅ " if ok else "🔒 ") + msg, reply_markup=admin_menu_keyboard() if ok else None)


@dp.message(Command("menu"))
async def cmd_menu(message: Message):
    if not is_authorized_admin(message.chat.id):
        return
    await message.answer("🎛️ Menu SHADOW PASS :", reply_markup=admin_menu_keyboard())


@dp.message(Command("sauvegarde"))
async def cmd_sauvegarde(message: Message):
    if not is_authorized_admin(message.chat.id):
        return
    arg = (message.text or "")[len("/sauvegarde") :].strip().lower()
    cur = get_cfg("auto_backup_daily", "off")
    if arg in ("on", "1", "activer"):
        nxt = "on"
    elif arg in ("off", "0", "desactiver", "désactiver"):
        nxt = "off"
    else:
        nxt = "off" if cur == "on" else "on"

    set_cfg("auto_backup_daily", nxt)
    if nxt == "on":
        set_cfg("last_backup_at", str(int(time.time())))
        await message.answer("💾 Sauvegarde quotidienne ACTIVÉE (toutes les 24h).", reply_markup=admin_menu_keyboard())
        await send_backup_to_admin("💾 Sauvegarde SHADOW PASS (activation)")
    else:
        await message.answer("💾 Sauvegarde quotidienne DÉSACTIVÉE.", reply_markup=admin_menu_keyboard())


@dp.message(Command("exportjson"))
async def cmd_exportjson(message: Message):
    if not is_authorized_admin(message.chat.id):
        return
    await send_backup_to_admin("📦 Export manuel SHADOW PASS")


@dp.message(Command("restorejson"))
async def cmd_restorejson(message: Message):
    if not is_authorized_admin(message.chat.id):
        return

    json_text = ""
    reply = message.reply_to_message
    if reply and reply.document and bot:
        file_info = await bot.get_file(reply.document.file_id)
        buf = await bot.download_file(file_info.file_path)
        json_text = buf.read().decode("utf-8", errors="replace")
    elif reply and reply.text:
        json_text = reply.text.strip()
    else:
        json_text = (message.text or "")[len("/restorejson") :].strip()

    if not json_text:
        await message.answer("Répondez avec /restorejson à un fichier ou message JSON.", reply_markup=admin_menu_keyboard())
        return

    try:
        parsed = json.loads(json_text)
        c_cnt, o_cnt = apply_backup_payload(parsed)
    except Exception as exc:
        await message.answer(f"❌ Erreur restauration : {exc}", reply_markup=admin_menu_keyboard())
        return

    await message.answer(f"✅ Restauration réussie : {c_cnt} clients, {o_cnt} commandes.", reply_markup=admin_menu_keyboard())


@dp.callback_query(F.data.startswith("sp_menu:"))
async def cb_sp_menu(callback: CallbackQuery):
    if not is_authorized_admin(callback.message.chat.id):
        await callback.answer("Non autorisé", show_alert=True)
        return

    action = callback.data.split(":", 1)[1]
    cid = callback.message.chat.id
    await callback.answer()

    if action == "bonus":
        ADMIN_WIZARDS[cid] = {"mode": "bonus", "step": "phone", "data": {}}
        await callback.message.answer("🎁 Entrez le numéro NatCash du client (8 chiffres) :")
    elif action == "link":
        ADMIN_WIZARDS[cid] = {"mode": "link", "step": "url", "data": {}}
        await callback.message.answer("🔗 Envoyez le nouveau lien de livraison / contact :")
    elif action == "annonce":
        ADMIN_WIZARDS[cid] = {"mode": "annonce", "step": "text", "data": {}}
        await callback.message.answer("📢 Écrivez la nouvelle annonce du site :")
    elif action == "stats":
        with get_db() as conn:
            row = conn.execute(
                """
                SELECT
                    COUNT(*) AS nb_orders,
                    COALESCE(SUM(price_htg), 0) AS ca_htg,
                    COALESCE(SUM(profit_htg), 0) AS benef_htg,
                    COALESCE(SUM(supplier_htg), 0) AS four_htg
                FROM orders
                WHERE status = 'Validé'
                """
            ).fetchone()
        txt = (
            "📊 Finances SHADOW PASS (commandes validées)\n"
            f"• Commandes validées : {int(row['nb_orders'])}\n"
            f"• Chiffre d'affaires encaissé : {float(row['ca_htg']):.0f} HTG\n"
            f"• Bénéfices nets réalisés : {float(row['benef_htg']):.0f} HTG\n"
            f"• Montant fournisseur : {float(row['four_htg']):.0f} HTG"
        )
        await callback.message.answer(txt, reply_markup=admin_menu_keyboard())
    elif action == "orders":
        with get_db() as conn:
            rows = conn.execute(
                """
                SELECT o.id, o.category, o.duration, o.price_htg, o.transcode, o.status, c.name, c.phone
                FROM orders o
                JOIN clients c ON c.id = o.client_id
                ORDER BY o.id DESC LIMIT 12
                """
            ).fetchall()
        if not rows:
            await callback.message.answer("📦 Aucune commande enregistrée.", reply_markup=admin_menu_keyboard())
            return
        lines = ["📦 Dernières commandes :\n"] + [
            f"• #{r['id']} {r['name']} (+509 {r['phone']}) — {r['category']} {r['duration']} ({float(r['price_htg']):.0f} HTG) [{r['transcode']}] → {r['status']}"
            for r in rows
        ]
        await callback.message.answer("\n".join(lines)[:4000], reply_markup=admin_menu_keyboard())
    elif action == "backup":
        await send_backup_to_admin("📦 Sauvegarde rapide SHADOW PASS")


@dp.message()
async def handle_admin_wizards(message: Message):
    if not is_authorized_admin(message.chat.id):
        return
    wiz = ADMIN_WIZARDS.get(message.chat.id)
    if not wiz:
        return

    txt = (message.text or "").strip()
    mode = wiz["mode"]
    step = wiz["step"]
    data = wiz["data"]

    if mode == "annonce":
        ADMIN_WIZARDS.pop(message.chat.id, None)
        set_cfg("announcement", txt)
        await message.answer(f"📢 Annonce mise à jour :\n{txt}", reply_markup=admin_menu_keyboard())
        return

    if mode == "link":
        ADMIN_WIZARDS.pop(message.chat.id, None)
        set_cfg("delivery_link", txt)
        await message.answer(f"🔗 Lien de livraison enregistré :\n{txt}", reply_markup=admin_menu_keyboard())
        return

    if mode == "bonus":
        if step == "phone":
            ph = normalize_phone(txt)
            if len(ph) != 8:
                await message.answer("❌ Entrez un numéro NatCash valide à 8 chiffres.")
                return
            data["phone"] = ph
            wiz["step"] = "amount"
            await message.answer("💵 Entrez le montant du bonus en HTG (ex: 100) :")
            return
        if step == "amount":
            ADMIN_WIZARDS.pop(message.chat.id, None)
            try:
                amt = float("".join(ch for ch in txt if ch.isdigit() or ch == ".") or "0")
            except ValueError:
                amt = 0.0
            with get_db() as conn:
                client = conn.execute("SELECT * FROM clients WHERE phone = ?", (data["phone"],)).fetchone()
                if not client:
                    now = int(time.time())
                    conn.execute(
                        "INSERT INTO clients (name, phone, token, bonus_htg, created_at) VALUES (?, ?, ?, ?, ?)",
                        ("Client", data["phone"], secrets.token_urlsafe(24), amt, now),
                    )
                else:
                    conn.execute("UPDATE clients SET bonus_htg = bonus_htg + ? WHERE id = ?", (amt, client["id"]))
            await message.answer(f"🎁 Bonus de {amt:.0f} HTG ajouté au +509 {data['phone']}.", reply_markup=admin_menu_keyboard())
            return


@dp.callback_query(F.data.startswith("sp_ord:"))
async def cb_order_decision(callback: CallbackQuery):
    if not is_authorized_admin(callback.message.chat.id):
        await callback.answer("Non autorisé", show_alert=True)
        return

    _, decision, order_id_str = callback.data.split(":", 2)
    order_id = int(order_id_str)
    delivery_link = get_cfg("delivery_link", DEFAULT_DELIVERY_LINK)

    with get_db() as conn:
        order = conn.execute("SELECT * FROM orders WHERE id = ?", (order_id,)).fetchone()
        if not order:
            await callback.answer("Commande introuvable.")
            return
        if order["status"] in ("Validé", "Refusé"):
            await callback.answer("Déjà traité.")
            return

        if decision == "yes":
            info_txt = f"Accès / Livraison : {delivery_link}"
            conn.execute(
                "UPDATE orders SET status = 'Validé', delivery_info = ? WHERE id = ?",
                (info_txt, order_id),
            )
            status_label = "Oui (Validé)"
        else:
            conn.execute("UPDATE orders SET status = 'Refusé' WHERE id = ?", (order_id,))
            status_label = "Non (Refusé)"

    await callback.answer(status_label)
    base_txt = callback.message.text or ""
    await callback.message.edit_text(text=f"{base_txt}\n\nDécision admin : {status_label}")


# ───────────────────────────── Démarrage ─────────────────────────────
async def run_bot():
    if not bot:
        log.warning("BOT_TOKEN absent : serveur web actif seul.")
        return
    asyncio.create_task(daily_backup_loop())
    while True:
        try:
            await dp.start_polling(bot, drop_pending_updates=True)
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            log.warning("Reconnexion bot dans 4s : %s", exc)
            await asyncio.sleep(4)


async def main():
    init_db()
    app = web.Application()
    app.router.add_get("/", handle_index)
    app.router.add_get("/health", handle_health)
    app.router.add_get("/api/catalog", api_catalog)
    app.router.add_get("/api/client/orders", api_client_orders)
    app.router.add_post("/api/orders", api_create_order)

    runner = web.AppRunner(app)
    await runner.setup()
    await web.TCPSite(runner, "0.0.0.0", PORT).start()
    log.info("SHADOW PASS démarré sur le port %s", PORT)
    await run_bot()


if __name__ == "__main__":
    asyncio.run(main())

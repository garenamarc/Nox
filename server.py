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
DEFAULT_TELEGRAM_URL = "https://t.me/Kaizen_sensi"
DEFAULT_PANEL_LINK = "https://t.me/Kaizen_sensi"
DEFAULT_VIDEO_LINK = "https://t.me/Kaizen_sensi"
DAILY_BACKUP_SECONDS = 86400

BASE_DIR = Path(__file__).parent
DB_PATH = BASE_DIR / "shadow_pass.db"
HTML_PATH = BASE_DIR / "webapp" / "index.html"

bot: Bot | None = Bot(token=BOT_TOKEN) if BOT_TOKEN else None
dp = Dispatcher()

ADMIN_WIZARDS: dict[int, dict] = {}
PENDING_DELIVERY: dict[int, int] = {}

OFFICIAL_CATALOG = [
    {
        "category": "VPN",
        "subtitle": "VPN — Accès Permanent (sans durée limitée)",
        "fixed_duration": "Permanent",
        "plans": [
            {"id": "vpn_android_std", "label": "VPN Standard Android", "duration": "Permanent", "price_htg": 405, "profit_htg": 150, "supplier_htg": 255},
            {"id": "vpn_iphone_std", "label": "VPN Standard iPhone", "duration": "Permanent", "price_htg": 450, "profit_htg": 150, "supplier_htg": 300},
            {"id": "vpn_android_vip", "label": "VPN VIP Pro Android", "duration": "Permanent", "price_htg": 600, "profit_htg": 250, "supplier_htg": 350},
            {"id": "vpn_iphone_vip", "label": "VPN VIP Pro iPhone", "duration": "Permanent", "price_htg": 650, "profit_htg": 250, "supplier_htg": 400},
        ],
    },
    {
        "category": "PANEL",
        "subtitle": "Panel — Choisissez votre durée (1 jour à Permanent)",
        "fixed_duration": None,
        "plans": [
            {"id": "panel_1d", "label": "Panel 1 jour", "duration": "1 jour", "price_htg": 701, "profit_htg": 250, "supplier_htg": 451},
            {"id": "panel_2d", "label": "Panel 2 jours", "duration": "2 jours", "price_htg": 950, "profit_htg": 350, "supplier_htg": 600},
            {"id": "panel_7d", "label": "Panel 7 jours", "duration": "7 jours", "price_htg": 1178, "profit_htg": 500, "supplier_htg": 678},
            {"id": "panel_1m", "label": "Panel 1 mois", "duration": "1 mois", "price_htg": 2244, "profit_htg": 1000, "supplier_htg": 1244},
            {"id": "panel_perm", "label": "Panel Permanent", "duration": "Permanent", "price_htg": 14331, "profit_htg": 3000, "supplier_htg": 11331},
        ],
    },
]

HTML_PAGE = """<!DOCTYPE html>
<html lang="fr">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>SHADOW PASS</title>
  <style>
    :root {
      --bg: #07080b;
      --card: #10131a;
      --card-2: #171b25;
      --gold: #f4c24e;
      --gold-2: #c68d1e;
      --text: #f6f3ea;
      --muted: #a49e90;
      --line: rgba(244, 194, 78, 0.24);
    }
    * { box-sizing: border-box; margin: 0; padding: 0; font-family: system-ui, -apple-system, sans-serif; }
    body { background: var(--bg); color: var(--text); padding: 14px 12px 72px; }
    .container { max-width: 980px; margin: 0 auto; }

    .topbar {
      background: var(--card); border: 1px solid var(--line); border-radius: 16px;
      padding: 14px 16px; display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: 10px;
      margin-bottom: 12px;
    }
    .brand { display: flex; align-items: center; gap: 11px; }
    .logo {
      width: 42px; height: 42px; border-radius: 11px;
      background: linear-gradient(135deg, var(--gold), var(--gold-2));
      color: #07080b; font-weight: 900; display: grid; place-items: center;
    }
    .brand-name { font-size: 1.18rem; font-weight: 900; color: var(--gold); letter-spacing: 0.8px; }
    .brand-sub { font-size: 0.8rem; color: var(--muted); }

    .top-actions { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; }
    .pill-btn {
      background: var(--card-2); color: var(--text); border: 1px solid var(--line);
      border-radius: 10px; padding: 8px 12px; font-size: 0.84rem; font-weight: 700;
      cursor: pointer; text-decoration: none; display: inline-flex; align-items: center; gap: 6px;
    }
    .pill-btn.gold {
      background: linear-gradient(135deg, var(--gold), var(--gold-2)); color: #07080b; border-color: var(--gold);
    }
    .bell-badge {
      background: var(--gold); color: #07080b; border-radius: 999px;
      padding: 1px 6px; font-size: 0.74rem; font-weight: 900;
    }

    .nav-tabs { display: flex; gap: 6px; overflow-x: auto; padding-bottom: 4px; margin-bottom: 14px; }
    .nav-tab {
      background: var(--card); color: var(--text); border: 1px solid var(--line);
      border-radius: 10px; padding: 10px 14px; font-size: 0.84rem; font-weight: 800;
      cursor: pointer; white-space: nowrap;
    }
    .nav-tab.active {
      background: linear-gradient(135deg, var(--gold), var(--gold-2)); color: #07080b; border-color: var(--gold);
    }

    .banner {
      background: var(--card); border: 1px solid var(--line); border-left: 4px solid var(--gold);
      border-radius: 12px; padding: 11px 14px; margin-bottom: 14px; font-size: 0.88rem;
    }

    .page { display: none; }
    .page.active { display: block; }

    .cat-tabs { display: flex; gap: 8px; flex-wrap: wrap; margin-bottom: 14px; }
    .cat-btn {
      background: var(--card); color: var(--text); border: 1px solid var(--line);
      border-radius: 10px; padding: 10px 16px; font-size: 0.86rem; font-weight: 800; cursor: pointer;
    }
    .cat-btn.active { background: var(--gold); color: #07080b; }

    .grid {
      display: grid; grid-template-columns: repeat(auto-fit, minmax(215px, 1fr));
      gap: 12px; margin-bottom: 16px;
    }
    .offer-card {
      background: var(--card); border: 1px solid var(--line); border-radius: 14px;
      padding: 15px; display: flex; flex-direction: column; justify-content: space-between; gap: 12px;
    }
    .offer-cat { font-size: 0.72rem; font-weight: 800; color: var(--gold); text-transform: uppercase; }
    .offer-title { font-size: 1.05rem; font-weight: 800; margin-top: 3px; }
    .offer-dur { font-size: 0.82rem; color: var(--muted); margin-top: 2px; }
    .offer-price { font-size: 1.35rem; font-weight: 900; color: var(--gold); margin-top: 6px; }

    .btn-gold {
      width: 100%; padding: 10px 14px; border: none; border-radius: 10px;
      background: linear-gradient(135deg, var(--gold), var(--gold-2));
      color: #07080b; font-weight: 800; font-size: 0.88rem; cursor: pointer;
    }

    .panel {
      background: var(--card); border: 1px solid var(--line); border-radius: 14px;
      padding: 16px; margin-bottom: 14px;
    }
    .panel h2 { font-size: 1.02rem; color: var(--gold); margin-bottom: 10px; }
    .natcash-box {
      background: var(--card-2); border: 1px solid var(--line); border-radius: 10px;
      padding: 11px 13px; margin-bottom: 12px; font-size: 0.88rem; line-height: 1.45;
    }
    .cart-box {
      background: var(--card-2); border: 1px solid var(--gold); border-radius: 10px;
      padding: 11px 13px; margin-bottom: 12px; font-size: 0.88rem;
    }
    .field { margin-bottom: 10px; }
    label { display: block; font-size: 0.8rem; color: var(--muted); margin-bottom: 4px; }
    input, select, textarea {
      width: 100%; padding: 10px 12px; border-radius: 10px;
      border: 1px solid var(--line); background: var(--bg); color: var(--text); font-size: 0.9rem;
    }
    .msg { margin-top: 10px; padding: 10px 12px; border-radius: 10px; font-size: 0.86rem; display: none; }
    .msg.ok { display: block; background: rgba(244,194,78,0.14); border: 1px solid var(--gold); color: var(--gold); }
    .msg.err { display: block; background: rgba(220,60,60,0.18); border: 1px solid #e05252; color: #ffb4b4; }

    .item-box {
      background: var(--card-2); border: 1px solid var(--line); border-radius: 10px;
      padding: 11px 12px; margin-bottom: 10px; font-size: 0.86rem;
    }
    .item-top { display: flex; justify-content: space-between; font-weight: 800; margin-bottom: 4px; }

    .stars-counter-box {
      background: var(--card-2); border: 1px solid var(--gold); border-radius: 12px;
      padding: 12px 14px; margin-bottom: 12px; display: flex; justify-content: space-between; align-items: center;
    }
    .star-picker { display: flex; gap: 6px; margin-bottom: 10px; }
    .star-btn {
      background: var(--card-2); border: 1px solid var(--line); color: var(--muted);
      border-radius: 8px; padding: 8px 11px; font-size: 1rem; cursor: pointer; font-weight: 800;
    }
    .star-btn.active { background: var(--gold); color: #07080b; border-color: var(--gold); }

    .footer-note {
      background: var(--card); border: 1px solid var(--line); border-radius: 14px;
      padding: 14px 16px; margin-top: 20px; font-size: 0.84rem; color: var(--muted); line-height: 1.5;
    }
    .footer-note strong { color: var(--gold); }

    .notif-dropdown {
      display: none; background: var(--card); border: 1px solid var(--gold);
      border-radius: 14px; padding: 14px; margin-bottom: 14px;
    }
    .notif-dropdown.open { display: block; }
  </style>
</head>
<body>
  <div class="container">
    <div class="topbar">
      <div class="brand">
        <div class="logo">SP</div>
        <div>
          <div class="brand-name">SHADOW PASS</div>
          <div class="brand-sub" id="clientStatus">Espace Client</div>
        </div>
      </div>
      <div class="top-actions">
        <button type="button" class="pill-btn" id="bellBtn">
          🔔 <span class="bell-badge" id="bellCount">0</span>
        </button>
        <a class="pill-btn gold" id="tgTopLink" href="https://t.me/Kaizen_sensi" target="_blank">Telegram</a>
      </div>
    </div>

    <div id="notifPanel" class="notif-dropdown">
      <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:8px;">
        <strong style="color:var(--gold);">🔔 Clé de notification</strong>
        <button type="button" class="pill-btn" id="closeBellBtn">Fermer</button>
      </div>
      <div id="notifList" class="brand-sub">Aucune notification pour le moment.</div>
    </div>

    <div class="nav-tabs">
      <button type="button" class="nav-tab active" data-page="accueil">ACCUEIL</button>
      <button type="button" class="nav-tab" data-page="commandes">COMMANDES</button>
      <button type="button" class="nav-tab" data-page="cadeau">CADEAU PASS</button>
      <button type="button" class="nav-tab" data-page="avis">AVIS</button>
      <button type="button" class="nav-tab" data-page="support">SUPPORT</button>
    </div>

    <div id="announcementBar" class="banner">Chargement...</div>

    <!-- PAGE ACCUEIL -->
    <section id="page-accueil" class="page active">
      <div id="catTabs" class="cat-tabs"></div>
      <div id="offersGrid" class="grid"></div>

      <div class="panel">
        <h2>Panier & Commande NatCash</h2>
        <div id="cartSummary" class="cart-box">
          Panier : sélectionnez un <strong>VPN</strong> (Permanent) ou un <strong>PANEL</strong> (choisissez votre durée).
        </div>
        <div class="natcash-box">
          Numéro NatCash officiel : <strong>+509 56466804</strong><br />
          Envoyez le montant exact, puis entrez votre transcode et votre capture d'écran.
        </div>
        <form id="orderForm">
          <div class="field">
            <label for="cName">Nom du client</label>
            <input id="cName" type="text" placeholder="Ex : Junior Pierre" required />
          </div>
          <div class="field">
            <label for="cPhone">Numéro NatCash (8 chiffres)</label>
            <input id="cPhone" type="text" placeholder="Ex : 56466804" required />
          </div>
          <div class="field">
            <label for="oCat">Catégorie (VPN ou PANEL)</label>
            <select id="oCat"></select>
          </div>
          <div class="field" id="durationField">
            <label for="oDur">Choisissez votre durée</label>
            <select id="oDur"></select>
          </div>
          <div class="field">
            <label for="oCode">Transcode NatCash</label>
            <input id="oCode" type="text" placeholder="Ex : TRX994812" required />
          </div>
          <div class="field">
            <label for="oProof">Capture d'écran du paiement (optionnel)</label>
            <input id="oProof" type="file" accept="image/*" />
          </div>
          <button type="submit" class="btn-gold">Envoyer la commande</button>
        </form>
        <div id="orderMsg" class="msg"></div>
      </div>
    </section>

    <!-- PAGE COMMANDES -->
    <section id="page-commandes" class="page">
      <div class="panel">
        <h2>Mes commandes & livraisons</h2>
        <button type="button" class="pill-btn" id="refreshOrdersBtn" style="margin-bottom:10px;">Actualiser</button>
        <div id="ordersContainer"><div class="brand-sub">Aucune commande pour l'instant.</div></div>
      </div>
    </section>

    <!-- PAGE CADEAU PASS -->
    <section id="page-cadeau" class="page">
      <div class="panel">
        <h2>🎁 Cadeau Pass — VPN gratuits</h2>
        <p class="brand-sub" style="margin-bottom:12px;">
          Les accès VPN gratuits offerts par l'administrateur apparaissent ici.
        </p>
        <div id="giftsContainer"></div>
      </div>
    </section>

    <!-- PAGE AVIS -->
    <section id="page-avis" class="page">
      <div class="stars-counter-box">
        <div>
          <div style="font-size:0.8rem;color:var(--muted);">Compteur d'étoiles clients</div>
          <div id="starsSummary" style="font-size:1.15rem;font-weight:900;color:var(--gold);">★ 0 étoile (0 avis)</div>
        </div>
        <div style="font-size:1rem;font-weight:800;color:var(--gold);">★★★★★</div>
      </div>

      <div class="panel">
        <h2>Laisser un avis</h2>
        <div class="star-picker" id="starPicker">
          <button type="button" class="star-btn" data-val="1">1 ★</button>
          <button type="button" class="star-btn" data-val="2">2 ★</button>
          <button type="button" class="star-btn" data-val="3">3 ★</button>
          <button type="button" class="star-btn" data-val="4">4 ★</button>
          <button type="button" class="star-btn active" data-val="5">5 ★</button>
        </div>
        <form id="reviewForm">
          <div class="field">
            <label for="rAuthor">Nom / Pseudo</label>
            <input id="rAuthor" type="text" placeholder="Ex : ClientShadow" required />
          </div>
          <div class="field">
            <label for="rComment">Commentaire</label>
            <textarea id="rComment" rows="2" placeholder="Votre avis..." required></textarea>
          </div>
          <button type="submit" class="btn-gold">Publier l'avis</button>
        </form>
        <div id="reviewMsg" class="msg"></div>
      </div>

      <div class="panel">
        <h2>Avis des clients</h2>
        <div id="reviewsList"></div>
      </div>
    </section>

    <!-- PAGE SUPPORT -->
    <section id="page-support" class="page">
      <div class="panel">
        <h2>Support SHADOW PASS</h2>
        <p class="brand-sub" style="margin-bottom:12px;">
          Contactez l'administrateur sur Telegram pour toute question ou validation de paiement NatCash (+509 56466804).
        </p>
        <a class="pill-btn gold" id="supportTgBtn" href="https://t.me/Kaizen_sensi" target="_blank">Contacter l'admin sur Telegram (@Kaizen_sensi)</a>
      </div>
    </section>

    <div class="footer-note">
      <strong>SHADOW PASS</strong> — Les personnes qui achètent les VPN, VPN Pro et VPN VIP Pro sont invitées via le lien spécial pour recevoir les panels spéciaux.
    </div>
  </div>

  <script>
    let CATALOG = [];
    let ACTIVE_CAT = "VPN";
    let SELECTED_STARS = 5;
    let TOKEN = localStorage.getItem("sp_token") || "";

    function showBoxMsg(id, text, isErr = false) {
      const el = document.getElementById(id);
      el.textContent = text;
      el.className = "msg " + (isErr ? "err" : "ok");
    }

    function switchPage(pageName) {
      document.querySelectorAll(".nav-tab").forEach(t => t.classList.toggle("active", t.dataset.page === pageName));
      document.querySelectorAll(".page").forEach(p => p.classList.toggle("active", p.id === "page-" + pageName));
    }

    document.querySelectorAll(".nav-tab").forEach(tab => {
      tab.onclick = () => switchPage(tab.dataset.page);
    });

    document.getElementById("bellBtn").onclick = () => {
      document.getElementById("notifPanel").classList.toggle("open");
    };
    document.getElementById("closeBellBtn").onclick = () => {
      document.getElementById("notifPanel").classList.remove("open");
    };

    document.querySelectorAll(".star-btn").forEach(btn => {
      btn.onclick = () => {
        SELECTED_STARS = Number(btn.dataset.val);
        document.querySelectorAll(".star-btn").forEach(b => b.classList.toggle("active", Number(b.dataset.val) <= SELECTED_STARS));
      };
    });

    function updateCartBox() {
      const cat = document.getElementById("oCat").value;
      const dur = document.getElementById("oDur").value;
      const cObj = CATALOG.find(c => c.category === cat);
      const plan = cObj ? (cObj.plans.find(p => p.duration === dur) || cObj.plans[0]) : null;
      if (!plan) return;
      const label = plan.label || plan.duration;
      const durText = cat === "VPN" ? "Permanent" : plan.duration;
      document.getElementById("cartSummary").innerHTML =
        `Ajouté au panier : <strong>${cat}</strong> — ${label} (${durText}) · <strong>${Number(plan.price_htg).toLocaleString("fr-FR")} HTG</strong>`;
    }

    function fillOrderSelects(catName = null, durName = null) {
      const catSel = document.getElementById("oCat");
      const durSel = document.getElementById("oDur");
      const durField = document.getElementById("durationField");

      catSel.innerHTML = CATALOG.map(c => `<option value="${c.category}">${c.category}</option>`).join("");
      const chosenCat = catName || ACTIVE_CAT || (CATALOG[0] && CATALOG[0].category) || "VPN";
      catSel.value = chosenCat;

      const cObj = CATALOG.find(c => c.category === chosenCat) || CATALOG[0];
      const plans = cObj ? cObj.plans : [];

      if (chosenCat === "VPN") {
        durSel.innerHTML = plans.map(p =>
          `<option value="${p.duration}">${p.label || p.duration} — Permanent (${Number(p.price_htg).toLocaleString("fr-FR")} HTG)</option>`
        ).join("");
        durField.style.display = "none";
      } else {
        durField.style.display = "block";
        durSel.innerHTML = plans.map(p =>
          `<option value="${p.duration}">Choisissez votre durée : ${p.duration} — ${Number(p.price_htg).toLocaleString("fr-FR")} HTG</option>`
        ).join("");
        if (durName && plans.some(p => p.duration === durName)) {
          durSel.value = durName;
        }
      }
      updateCartBox();
    }

    function renderCatalog() {
      const catTabs = document.getElementById("catTabs");
      const grid = document.getElementById("offersGrid");

      catTabs.innerHTML = CATALOG.map(c =>
        `<button type="button" class="cat-btn ${c.category === ACTIVE_CAT ? "active" : ""}" data-cat="${c.category}">${c.category}</button>`
      ).join("");

      catTabs.querySelectorAll(".cat-btn").forEach(b => {
        b.onclick = () => {
          ACTIVE_CAT = b.dataset.cat;
          renderCatalog();
          fillOrderSelects(ACTIVE_CAT);
        };
      });

      const cObj = CATALOG.find(c => c.category === ACTIVE_CAT) || CATALOG[0];
      if (!cObj) return;

      grid.innerHTML = cObj.plans.map(p => {
        const durLine = cObj.category === "VPN" ? "Permanent" : `Durée : ${p.duration}`;
        return `
          <div class="offer-card">
            <div>
              <div class="offer-cat">${cObj.category}</div>
              <div class="offer-title">${p.label || p.duration}</div>
              <div class="offer-dur">${durLine}</div>
              <div class="offer-price">${Number(p.price_htg).toLocaleString("fr-FR")} HTG</div>
            </div>
            <button type="button" class="btn-gold pick-offer" data-cat="${cObj.category}" data-dur="${p.duration}">Ajouter au panier</button>
          </div>
        `;
      }).join("");

      grid.querySelectorAll(".pick-offer").forEach(b => {
        b.onclick = () => {
          ACTIVE_CAT = b.dataset.cat;
          renderCatalog();
          fillOrderSelects(b.dataset.cat, b.dataset.dur);
          showBoxMsg("orderMsg", `Ajouté au panier : ${b.dataset.cat} (${b.dataset.dur}). Remplissez vos infos NatCash ci-dessous.`);
        };
      });
    }

    function renderGifts(gifts) {
      const box = document.getElementById("giftsContainer");
      if (!gifts || !gifts.length) {
        box.innerHTML = `<div class="brand-sub">Aucun cadeau pass disponible pour le moment.</div>`;
        return;
      }
      box.innerHTML = gifts.map(g => `
        <div class="item-box">
          <div class="item-top"><span style="color:var(--gold);">${g.title}</span><span>GRATUIT</span></div>
          <div style="margin-top:4px;">${g.code_or_link}</div>
        </div>
      `).join("");
    }

    function renderReviews(reviews, totalStars) {
      const count = reviews ? reviews.length : 0;
      const sumStars = totalStars || 0;
      const avg = count ? (sumStars / count).toFixed(1) : "0.0";
      document.getElementById("starsSummary").textContent = `★ ${sumStars} étoile(s) · Moyenne ${avg}/5 (${count} avis)`;

      const list = document.getElementById("reviewsList");
      if (!count) {
        list.innerHTML = `<div class="brand-sub">Aucun avis publié pour l'instant.</div>`;
        return;
      }
      list.innerHTML = reviews.map(r => `
        <div class="item-box">
          <div class="item-top"><span>${r.author}</span><span style="color:var(--gold);">${"★".repeat(Number(r.stars))}</span></div>
          <div>${r.comment}</div>
          <div class="brand-sub" style="margin-top:4px;">${r.date}</div>
        </div>
      `).join("");
    }

    async function loadPublicData() {
      const r = await fetch("/api/state");
      const d = await r.json();
      CATALOG = d.catalog || [];
      document.getElementById("announcementBar").textContent = d.announcement || "SHADOW PASS";
      const tgUrl = d.telegramUrl || "https://t.me/Kaizen_sensi";
      document.getElementById("tgTopLink").href = tgUrl;
      document.getElementById("supportTgBtn").href = tgUrl;
      if (CATALOG.length && !CATALOG.some(c => c.category === ACTIVE_CAT)) ACTIVE_CAT = CATALOG[0].category;
      renderCatalog();
      fillOrderSelects(ACTIVE_CAT);
      renderGifts(d.gifts || []);
      renderReviews(d.reviews || [], d.totalStars || 0);
    }

    async function loadClientOrders() {
      if (!TOKEN) return;
      const r = await fetch("/api/client/orders", { headers: { Authorization: "Bearer " + TOKEN } });
      const d = await r.json();
      if (!d.ok) return;

      document.getElementById("clientStatus").textContent = `${d.client.name} (${d.client.phone})`;
      const orders = d.orders || [];

      const notifs = orders.filter(o => o.status !== "En attente");
      document.getElementById("bellCount").textContent = String(notifs.length);
      document.getElementById("notifList").innerHTML = notifs.length
        ? notifs.map(n => `
            <div class="item-box">
              <div class="item-top"><span>Commande #${n.id} (${n.category} — ${n.duration})</span><span style="color:var(--gold);">${n.status}</span></div>
              ${n.deliveryLink ? `<div>Lien : <strong>${n.deliveryLink}</strong></div>` : ""}
              ${n.videoLink ? `<div>Vidéo : <strong>${n.videoLink}</strong></div>` : ""}
            </div>
          `).join("")
        : `<div class="brand-sub">Aucune notification de validation pour l'instant.</div>`;

      const box = document.getElementById("ordersContainer");
      if (!orders.length) {
        box.innerHTML = `<div class="brand-sub">Aucune commande.</div>`;
        return;
      }
      box.innerHTML = orders.map(o => `
        <div class="item-box">
          <div class="item-top"><span>#${o.id} · ${o.category} — ${o.duration}</span><span style="color:var(--gold);">${o.status}</span></div>
          <div class="brand-sub">${Number(o.price_htg).toLocaleString("fr-FR")} HTG · Transcode : ${o.transcode} · ${o.date}</div>
          ${o.deliveryLink ? `<div style="margin-top:6px;color:var(--gold);">Lien VPN / Panel : ${o.deliveryLink}</div>` : ""}
          ${o.videoLink ? `<div style="margin-top:4px;color:var(--gold);">Vidéo : ${o.videoLink}</div>` : ""}
        </div>
      `).join("");
    }

    document.getElementById("oCat").onchange = e => fillOrderSelects(e.target.value);
    document.getElementById("oDur").onchange = updateCartBox;

    document.getElementById("orderForm").onsubmit = async e => {
      e.preventDefault();
      const fd = new FormData();
      fd.append("name", document.getElementById("cName").value.trim());
      fd.append("phone", document.getElementById("cPhone").value.trim());
      fd.append("category", document.getElementById("oCat").value);
      fd.append("duration", document.getElementById("oDur").value);
      fd.append("transcode", document.getElementById("oCode").value.trim());
      const fileInput = document.getElementById("oProof");
      if (fileInput.files && fileInput.files[0]) {
        fd.append("proof", fileInput.files[0]);
      }

      const r = await fetch("/api/orders", { method: "POST", body: fd });
      const d = await r.json();
      if (!d.ok) {
        showBoxMsg("orderMsg", d.error || "Erreur d'envoi", true);
        return;
      }
      if (d.token) {
        TOKEN = d.token;
        localStorage.setItem("sp_token", TOKEN);
      }
      document.getElementById("oCode").value = "";
      fileInput.value = "";
      showBoxMsg("orderMsg", `Commande #${d.orderId} envoyée. Vérification NatCash (+509 56466804) en cours.`);
      await loadClientOrders();
    };

    document.getElementById("reviewForm").onsubmit = async e => {
      e.preventDefault();
      const r = await fetch("/api/reviews", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          author: document.getElementById("rAuthor").value.trim(),
          stars: SELECTED_STARS,
          comment: document.getElementById("rComment").value.trim()
        })
      });
      const d = await r.json();
      if (!d.ok) {
        showBoxMsg("reviewMsg", d.error || "Erreur", true);
        return;
      }
      document.getElementById("rComment").value = "";
      showBoxMsg("reviewMsg", "Merci ! Votre avis et vos étoiles sont publiés.");
      renderReviews(d.reviews, d.totalStars);
    };

    document.getElementById("refreshOrdersBtn").onclick = loadClientOrders;

    (async () => {
      await loadPublicData();
      await loadClientOrders();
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
                delivery_link TEXT DEFAULT '',
                video_link TEXT DEFAULT '',
                created_at INTEGER NOT NULL
            );

            CREATE TABLE IF NOT EXISTS gifts (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                title TEXT NOT NULL,
                code_or_link TEXT NOT NULL,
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
            """
        )

        defaults = {
            "announcement": "SHADOW PASS — VPN Permanent & Panels (1 jour à Permanent) · NatCash +509 56466804.",
            "merchant_natcash": MERCHANT_NATCASH,
            "telegram_url": DEFAULT_TELEGRAM_URL,
            "default_panel_link": DEFAULT_PANEL_LINK,
            "default_video_link": DEFAULT_VIDEO_LINK,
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
            if category == "VPN":
                return cat["plans"][0] if cat.get("plans") else None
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
                InlineKeyboardButton(text="🎁 Cadeau Pass", callback_data="sp_menu:gift"),
                InlineKeyboardButton(text="🔗 Lien / Vidéo", callback_data="sp_menu:links"),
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


async def notify_admin_order(
    order_id: int,
    client_name: str,
    phone: str,
    category: str,
    duration: str,
    price_htg: float,
    transcode: str,
    photo_bytes: bytes | None = None,
    photo_name: str = "preuve.jpg",
):
    if not bot:
        return
    adm = get_authorized_admin()
    if not adm:
        return

    kb = InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(text="Approuver (Oui)", callback_data=f"sp_ord:yes:{order_id}"),
                InlineKeyboardButton(text="Refuser (Non)", callback_data=f"sp_ord:no:{order_id}"),
            ]
        ]
    )
    txt = (
        f"🆕 Commande SHADOW PASS #{order_id}\n"
        f"• Client : {client_name} (+509 {phone})\n"
        f"• Catégorie : {category} — {duration}\n"
        f"• Prix : {price_htg:.0f} HTG\n"
        f"• NatCash : {MERCHANT_NATCASH}\n"
        f"• Transcode : {transcode}"
    )
    try:
        if photo_bytes:
            await bot.send_photo(
                chat_id=int(adm),
                photo=BufferedInputFile(photo_bytes, filename=photo_name),
                caption=txt[:1020],
                reply_markup=kb,
            )
        else:
            await bot.send_message(chat_id=int(adm), text=txt, reply_markup=kb)
    except Exception as exc:
        log.warning("Erreur notification admin : %s", exc)


# ───────────────────────────── Export & Restauration JSON ─────────────────────────────
def build_backup_payload() -> dict:
    with get_db() as conn:
        return {
            "clients": [dict(r) for r in conn.execute("SELECT * FROM clients").fetchall()],
            "orders": [dict(r) for r in conn.execute("SELECT * FROM orders").fetchall()],
            "gifts": [dict(r) for r in conn.execute("SELECT * FROM gifts").fetchall()],
            "reviews": [dict(r) for r in conn.execute("SELECT * FROM reviews").fetchall()],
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
                conn.execute("UPDATE clients SET name = ? WHERE phone = ?", (str(c["name"]), phone))
            else:
                conn.execute(
                    "INSERT INTO clients (name, phone, token, created_at) VALUES (?, ?, ?, ?)",
                    (
                        str(c["name"]),
                        phone,
                        str(c.get("token") or secrets.token_urlsafe(24)),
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
                        INSERT INTO orders (client_id, category, duration, price_htg, profit_htg, supplier_htg, transcode, status, delivery_link, video_link, created_at)
                        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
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
                            str(o.get("delivery_link", "")),
                            str(o.get("video_link", "")),
                            int(o.get("created_at") or time.time()),
                        ),
                    )
                    restored_orders += 1

        if raw.get("gifts"):
            conn.execute("DELETE FROM gifts")
            for g in raw["gifts"]:
                conn.execute(
                    "INSERT INTO gifts (title, code_or_link, created_at) VALUES (?, ?, ?)",
                    (str(g.get("title", "Cadeau Pass")), str(g.get("code_or_link", "")), int(g.get("created_at") or time.time())),
                )

        if raw.get("reviews"):
            conn.execute("DELETE FROM reviews")
            for rv in raw["reviews"]:
                conn.execute(
                    "INSERT INTO reviews (author, stars, comment, created_at) VALUES (?, ?, ?, ?)",
                    (
                        str(rv.get("author", "Client")),
                        max(1, min(5, int(rv.get("stars", 5)))),
                        str(rv.get("comment", "")),
                        int(rv.get("created_at") or time.time()),
                    ),
                )

        return len(phone_to_id), restored_orders


def autoload_local_backup_if_empty():
    with get_db() as conn:
        cnt = conn.execute("SELECT COUNT(*) FROM clients").fetchone()[0]
    if cnt > 0:
        return
    for candidate in (BASE_DIR / "shadow_pass_backup.json", BASE_DIR / "backup_b2k.json"):
        if candidate.exists():
            try:
                data = json.loads(candidate.read_text(encoding="utf-8"))
                apply_backup_payload(data)
                log.info("Sauvegarde locale chargée depuis %s", candidate.name)
                return
            except Exception as exc:
                log.warning("Impossible de charger %s : %s", candidate.name, exc)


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
    if HTML_PATH.exists():
        return web.FileResponse(HTML_PATH)
    return web.Response(text=HTML_PAGE, content_type="text/html")


async def handle_health(request: web.Request):
    return web.Response(text="OK", status=200)


async def api_state(request: web.Request):
    public_catalog = [
        {
            "category": cat["category"],
            "subtitle": cat.get("subtitle", ""),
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
        for cat in get_catalog()
    ]

    with get_db() as conn:
        gifts = [
            {"id": r["id"], "title": r["title"], "code_or_link": r["code_or_link"]}
            for r in conn.execute("SELECT id, title, code_or_link FROM gifts ORDER BY id DESC").fetchall()
        ]
        rev_rows = conn.execute("SELECT id, author, stars, comment, created_at FROM reviews ORDER BY id DESC LIMIT 40").fetchall()
        reviews = [
            {
                "id": r["id"],
                "author": r["author"],
                "stars": int(r["stars"]),
                "comment": r["comment"],
                "date": time.strftime("%d/%m/%Y %H:%M", time.localtime(int(r["created_at"]))),
            }
            for r in rev_rows
        ]
        total_stars = sum(int(r["stars"]) for r in rev_rows)

    return web.json_response(
        {
            "brand": "SHADOW PASS",
            "announcement": get_cfg("announcement"),
            "merchantNatcash": get_cfg("merchant_natcash", MERCHANT_NATCASH),
            "telegramUrl": get_cfg("telegram_url", DEFAULT_TELEGRAM_URL),
            "catalog": public_catalog,
            "gifts": gifts,
            "reviews": reviews,
            "totalStars": total_stars,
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
            "SELECT id, category, duration, price_htg, transcode, status, delivery_link, video_link, created_at FROM orders WHERE client_id = ? ORDER BY id DESC",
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
                "deliveryLink": r["delivery_link"] if r["status"] == "Approuvé" else "",
                "videoLink": r["video_link"] if r["status"] == "Approuvé" else "",
                "date": time.strftime("%d/%m/%Y %H:%M", time.localtime(int(r["created_at"]))),
            }
            for r in rows
        ]
        return web.json_response(
            {
                "ok": True,
                "client": {"name": client["name"], "phone": "+509 " + client["phone"]},
                "orders": orders,
            }
        )


async def api_create_order(request: web.Request):
    photo_bytes: bytes | None = None
    photo_name: str = "preuve.jpg"

    if request.content_type.startswith("multipart/"):
        reader = await request.multipart()
        fields: dict[str, str] = {}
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
        data = fields
    else:
        data = await request.json()

    name = (data.get("name") or "").strip()
    phone = normalize_phone(data.get("phone") or "")
    category = (data.get("category") or "").strip()
    duration = "Permanent" if category == "VPN" else (data.get("duration") or "").strip()
    transcode = "".join(ch for ch in (data.get("transcode") or "") if ch.isalnum()).upper()

    if len(name) < 2 or len(phone) != 8:
        return web.json_response({"ok": False, "error": "Nom complet et numéro NatCash (8 chiffres) requis."}, status=400)

    plan = find_plan(category, duration)
    if not plan:
        return web.json_response({"ok": False, "error": "Catégorie ou durée invalide."}, status=400)

    if len(transcode) < 5:
        return web.json_response({"ok": False, "error": "Transcode NatCash requis (min. 5 caractères)."}, status=400)

    now = int(time.time())
    with get_db() as conn:
        client = conn.execute("SELECT * FROM clients WHERE phone = ?", (phone,)).fetchone()
        if client:
            token = client["token"]
            conn.execute("UPDATE clients SET name = ? WHERE id = ?", (name, client["id"]))
            client_id = client["id"]
        else:
            token = secrets.token_urlsafe(24)
            cur_c = conn.execute(
                "INSERT INTO clients (name, phone, token, created_at) VALUES (?, ?, ?, ?)",
                (name, phone, token, now),
            )
            client_id = cur_c.lastrowid

        cur_o = conn.execute(
            """
            INSERT INTO orders (client_id, category, duration, price_htg, profit_htg, supplier_htg, transcode, status, delivery_link, video_link, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, 'En attente', '', '', ?)
            """,
            (
                client_id,
                category,
                duration,
                float(plan["price_htg"]),
                float(plan["profit_htg"]),
                float(plan["supplier_htg"]),
                transcode,
                now,
            ),
        )
        order_id = cur_o.lastrowid

    asyncio.create_task(
        notify_admin_order(
            order_id,
            name,
            phone,
            category,
            duration,
            float(plan["price_htg"]),
            transcode,
            photo_bytes=photo_bytes,
            photo_name=photo_name,
        )
    )
    return web.json_response({"ok": True, "orderId": order_id, "token": token})


async def api_create_review(request: web.Request):
    data = await request.json()
    author = (data.get("author") or "").strip()
    comment = (data.get("comment") or "").strip()
    try:
        stars = int(data.get("stars", 5))
    except ValueError:
        stars = 5

    if len(author) < 1 or len(comment) < 2 or stars < 1 or stars > 5:
        return web.json_response({"ok": False, "error": "Entrez un nom, un commentaire et une note de 1 à 5 étoiles."}, status=400)

    now = int(time.time())
    with get_db() as conn:
        conn.execute(
            "INSERT INTO reviews (author, stars, comment, created_at) VALUES (?, ?, ?, ?)",
            (author[:40], stars, comment[:400], now),
        )
        rev_rows = conn.execute("SELECT id, author, stars, comment, created_at FROM reviews ORDER BY id DESC LIMIT 40").fetchall()
        reviews = [
            {
                "id": r["id"],
                "author": r["author"],
                "stars": int(r["stars"]),
                "comment": r["comment"],
                "date": time.strftime("%d/%m/%Y %H:%M", time.localtime(int(r["created_at"]))),
            }
            for r in rev_rows
        ]
        total_stars = sum(int(r["stars"]) for r in rev_rows)

    return web.json_response({"ok": True, "reviews": reviews, "totalStars": total_stars})


# ───────────────────────────── Commandes & Menu Bot Telegram ─────────────────────────────
@dp.message(CommandStart())
async def cmd_start(message: Message):
    if not is_authorized_admin(message.chat.id):
        await message.answer("🔒 SHADOW PASS — accès réservé.")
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
    await send_backup_to_admin("📦 Export SHADOW PASS")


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

    if action == "gift":
        ADMIN_WIZARDS[cid] = {"mode": "gift", "step": "title", "data": {}}
        await callback.message.answer("🎁 Titre du Cadeau Pass gratuit :")
    elif action == "links":
        ADMIN_WIZARDS[cid] = {"mode": "links", "step": "panel", "data": {}}
        await callback.message.answer("🔗 Envoyez le lien du VPN / Panel :")
    elif action == "annonce":
        ADMIN_WIZARDS[cid] = {"mode": "annonce", "step": "text", "data": {}}
        await callback.message.answer("📢 Écrivez la nouvelle annonce :")
    elif action == "stats":
        with get_db() as conn:
            row = conn.execute(
                """
                SELECT
                    COUNT(*) AS nb,
                    COALESCE(SUM(price_htg), 0) AS ca,
                    COALESCE(SUM(profit_htg), 0) AS benef,
                    COALESCE(SUM(supplier_htg), 0) AS four
                FROM orders WHERE status = 'Approuvé'
                """
            ).fetchone()
        await callback.message.answer(
            "📊 Finances SHADOW PASS (commandes approuvées)\n"
            f"• Commandes : {int(row['nb'])}\n"
            f"• Chiffre d'affaires : {float(row['ca']):.0f} HTG\n"
            f"• Bénéfices nets : {float(row['benef']):.0f} HTG\n"
            f"• Montant fournisseur : {float(row['four']):.0f} HTG",
            reply_markup=admin_menu_keyboard(),
        )
    elif action == "orders":
        with get_db() as conn:
            rows = conn.execute(
                """
                SELECT o.id, o.category, o.duration, o.price_htg, o.transcode, o.status, c.name, c.phone
                FROM orders o JOIN clients c ON c.id = o.client_id
                ORDER BY o.id DESC LIMIT 12
                """
            ).fetchall()
        if not rows:
            await callback.message.answer("📦 Aucune commande.", reply_markup=admin_menu_keyboard())
            return
        lines = ["📦 Commandes :\n"] + [
            f"• #{r['id']} {r['name']} (+509 {r['phone']}) — {r['category']} {r['duration']} ({float(r['price_htg']):.0f} HTG) [{r['transcode']}] → {r['status']}"
            for r in rows
        ]
        await callback.message.answer("\n".join(lines)[:4000], reply_markup=admin_menu_keyboard())
    elif action == "backup":
        await send_backup_to_admin("📦 Sauvegarde SHADOW PASS")


@dp.message()
async def handle_admin_messages(message: Message):
    if not is_authorized_admin(message.chat.id):
        return
    cid = message.chat.id
    txt = (message.text or "").strip()

    if cid in PENDING_DELIVERY:
        order_id = PENDING_DELIVERY.pop(cid)
        parts = txt.split()
        d_link = parts[0] if parts else get_cfg("default_panel_link", DEFAULT_PANEL_LINK)
        v_link = parts[1] if len(parts) > 1 else get_cfg("default_video_link", DEFAULT_VIDEO_LINK)
        with get_db() as conn:
            conn.execute(
                "UPDATE orders SET status = 'Approuvé', delivery_link = ?, video_link = ? WHERE id = ?",
                (d_link, v_link, order_id),
            )
        await message.answer(
            f"✅ Commande #{order_id} approuvée et livrée !\n• Lien : {d_link}\n• Vidéo : {v_link}",
            reply_markup=admin_menu_keyboard(),
        )
        return

    wiz = ADMIN_WIZARDS.get(cid)
    if not wiz:
        return

    mode = wiz["mode"]
    step = wiz["step"]
    data = wiz["data"]

    if mode == "annonce":
        ADMIN_WIZARDS.pop(cid, None)
        set_cfg("announcement", txt)
        await message.answer(f"📢 Annonce mise à jour :\n{txt}", reply_markup=admin_menu_keyboard())
        return

    if mode == "links":
        if step == "panel":
            data["panel"] = txt
            wiz["step"] = "video"
            await message.answer("🎬 Envoyez maintenant le lien de la vidéo :")
            return
        if step == "video":
            ADMIN_WIZARDS.pop(cid, None)
            set_cfg("default_panel_link", data["panel"])
            set_cfg("default_video_link", txt)
            await message.answer(
                f"✅ Liens enregistrés :\n• Panel/VPN : {data['panel']}\n• Vidéo : {txt}",
                reply_markup=admin_menu_keyboard(),
            )
            return

    if mode == "gift":
        if step == "title":
            data["title"] = txt
            wiz["step"] = "code"
            await message.answer("🔑 Envoyez le lien ou code du VPN gratuit :")
            return
        if step == "code":
            ADMIN_WIZARDS.pop(cid, None)
            with get_db() as conn:
                conn.execute(
                    "INSERT INTO gifts (title, code_or_link, created_at) VALUES (?, ?, ?)",
                    (data["title"], txt, int(time.time())),
                )
            await message.answer(f"🎁 Cadeau Pass ajouté : {data['title']}", reply_markup=admin_menu_keyboard())
            return


@dp.callback_query(F.data.startswith("sp_ord:"))
async def cb_order_decision(callback: CallbackQuery):
    if not is_authorized_admin(callback.message.chat.id):
        await callback.answer("Non autorisé", show_alert=True)
        return

    _, decision, order_id_str = callback.data.split(":", 2)
    order_id = int(order_id_str)
    cid = callback.message.chat.id

    with get_db() as conn:
        order = conn.execute("SELECT * FROM orders WHERE id = ?", (order_id,)).fetchone()
        if not order:
            await callback.answer("Commande introuvable.")
            return

        if decision == "yes":
            PENDING_DELIVERY[cid] = order_id
            await callback.answer("Approuvé — envoyez lien + vidéo")
            await callback.message.answer(
                f"✅ Commande #{order_id} approuvée.\n"
                f"Envoyez maintenant le lien du VPN/Panel et le lien de la vidéo :"
            )
        else:
            conn.execute("UPDATE orders SET status = 'Refusé' WHERE id = ?", (order_id,))
            await callback.answer("Refusé")
            base = callback.message.caption or callback.message.text or ""
            if callback.message.caption is not None:
                await callback.message.edit_caption(caption=base + "\n\nStatut : Refusé (Non)")
            else:
                await callback.message.edit_text(text=base + "\n\nStatut : Refusé (Non)")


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
    autoload_local_backup_if_empty()
    app = web.Application(client_max_size=10 * 1024 * 1024)
    app.router.add_get("/", handle_index)
    app.router.add_get("/health", handle_health)
    app.router.add_get("/api/state", api_state)
    app.router.add_get("/api/client/orders", api_client_orders)
    app.router.add_post("/api/orders", api_create_order)
    app.router.add_post("/api/reviews", api_create_review)

    runner = web.AppRunner(app)
    await runner.setup()
    await web.TCPSite(runner, "0.0.0.0", PORT).start()
    log.info("SHADOW PASS démarré sur le port %s", PORT)
    await run_bot()


if __name__ == "__main__":
    asyncio.run(main())

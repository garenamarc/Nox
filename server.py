import io
import json
import os
import secrets
import sqlite3
import threading
import time
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import requests
from flask import Flask, Response, jsonify, request
from werkzeug.security import check_password_hash, generate_password_hash

try:
    import psycopg2
    import psycopg2.extras

    HAS_PG = True
except ImportError:
    HAS_PG = False

HAITI_TZ = ZoneInfo("America/Port-au-Prince")

APP_NAME = "SHADOW PASS"
TELEGRAM_TOKEN = (
    os.environ.get("TELEGRAM_TOKEN")
    or os.environ.get("BOT_TOKEN")
    or ""
).strip()
ADMIN_CHAT_ID = str(
    os.environ.get("ADMIN_CHAT_ID")
    or os.environ.get("ALLOWED_ADMIN_IDS")
    or os.environ.get("ALLOWED_ADMIN_ID")
    or ""
).split(",")[0].strip()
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
        "35 jours": {"price": 405, "cost": 0, "category": "vpn_android", "is_panel": 0},
    },
    "VPN VIP Pro Android": {
        "45 jours": {"price": 600, "cost": 0, "category": "vpn_android", "is_panel": 0},
    },
    "VPN Standard iPhone": {
        "35 jours": {"price": 450, "cost": 0, "category": "vpn_iphone", "is_panel": 0},
    },
    "VPN VIP Pro iPhone": {
        "45 jours": {"price": 650, "cost": 0, "category": "vpn_iphone", "is_panel": 0},
    },
}

DEFAULT_ANNOUNCEMENT = (
    "Les personnes qui achètent les VPN VIP Pro seront invitées dans notre canal privé "
    "pour recevoir les nouvelles fonctionnalités et les nouveaux bonus !"
)

HTML_PAGE = r"""<!DOCTYPE html>
<html lang="fr">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>SHADOW PASS</title>
  <style>
    :root {
      --bg: #07080c;
      --card: #141720;
      --card-2: #1c202c;
      --gold: #f5c451;
      --gold-2: #c58c1d;
      --text: #f6f3ea;
      --muted: #a7a193;
      --line: rgba(245, 196, 81, 0.25);
      --danger: #e53935;
    }
    * { box-sizing: border-box; margin: 0; padding: 0; font-family: system-ui, -apple-system, sans-serif; }
    body { background: var(--bg); color: var(--text); padding: 14px 14px 98px; line-height: 1.5; }
    .container { max-width: 980px; margin: 0 auto; }

    .topbar {
      background: rgba(20, 23, 32, 0.94);
      border: 1px solid var(--line);
      border-radius: 18px;
      padding: 14px 16px;
      display: flex;
      flex-wrap: wrap;
      align-items: center;
      justify-content: space-between;
      gap: 12px;
      margin-bottom: 14px;
    }
    .brand { display: flex; align-items: center; gap: 12px; }
    .avatar-ring {
      width: 52px; height: 52px; border-radius: 50%;
      padding: 2px;
      background: linear-gradient(135deg, var(--gold), var(--gold-2));
      display: grid; place-items: center; cursor: pointer; flex-shrink: 0;
    }
    .avatar-inner {
      width: 100%; height: 100%; border-radius: 50%;
      background: #0d0f15; color: var(--gold);
      font-weight: 900; font-size: 0.95rem;
      display: grid; place-items: center; overflow: hidden;
    }
    .avatar-inner img { width: 100%; height: 100%; object-fit: cover; }
    .brand-name { font-size: 1.15rem; font-weight: 900; color: var(--gold); letter-spacing: 0.7px; }
    .brand-sub { font-size: 0.84rem; color: var(--muted); }

    .top-actions { display: flex; align-items: center; gap: 10px; flex-wrap: wrap; }
    .pill-btn {
      background: var(--card-2); color: var(--text); border: 1px solid var(--line);
      border-radius: 11px; padding: 8px 13px; font-size: 0.84rem; font-weight: 700;
      cursor: pointer; text-decoration: none; display: inline-flex; align-items: center; gap: 6px;
    }
    .pill-btn.gold {
      background: linear-gradient(135deg, var(--gold), var(--gold-2));
      color: #07080c; border-color: var(--gold);
    }
    .bell-btn {
      position: relative;
      background: rgba(245, 196, 81, 0.14);
      color: var(--gold);
      border: 1px solid rgba(245, 196, 81, 0.45);
      border-radius: 50%;
      width: 42px; height: 42px;
      display: inline-grid; place-items: center;
      font-size: 1.1rem; cursor: pointer;
    }
    .bell-badge {
      position: absolute; top: -4px; right: -4px;
      background: var(--danger); color: #ffffff;
      border-radius: 999px; min-width: 20px; height: 20px;
      padding: 0 5px; font-size: 0.72rem; font-weight: 900;
      display: inline-flex; align-items: center; justify-content: center;
      border: 1px solid #07080c;
    }

    .panel {
      background: var(--card); border: 1px solid var(--line); border-radius: 16px;
      padding: 18px; margin-bottom: 16px;
    }
    .panel h2 { font-size: 1.08rem; color: var(--gold); margin-bottom: 12px; font-weight: 800; }
    .box-soft {
      background: rgba(28, 32, 44, 0.72); border: 1px solid var(--line); border-radius: 12px;
      padding: 13px 15px; margin-bottom: 12px; font-size: 0.9rem;
    }
    .field { margin-bottom: 12px; }
    label { display: block; font-size: 0.84rem; color: var(--muted); margin-bottom: 6px; font-weight: 600; }
    input, select, textarea {
      width: 100%; padding: 11px 13px; border-radius: 10px;
      border: 1px solid var(--line); background: var(--bg); color: var(--text); font-size: 0.93rem;
    }
    .btn-gold {
      width: 100%; padding: 12px 14px; border: none; border-radius: 11px;
      background: linear-gradient(135deg, var(--gold), var(--gold-2));
      color: #07080b; font-weight: 800; font-size: 0.92rem; cursor: pointer;
      display: inline-flex; align-items: center; justify-content: center; gap: 7px;
      text-decoration: none;
    }
    .msg { margin-top: 10px; padding: 11px 13px; border-radius: 10px; font-size: 0.88rem; display: none; }
    .msg.ok { display: block; background: rgba(245,196,81,0.14); border: 1px solid var(--gold); color: var(--gold); }
    .msg.err { display: block; background: rgba(229,57,53,0.18); border: 1px solid #e53935; color: #ffc2c2; }

    .welcome-card {
      background: linear-gradient(145deg, rgba(245,196,81,0.12), rgba(20,23,32,0.95));
      border: 1px solid rgba(245,196,81,0.4); border-radius: 16px;
      padding: 16px; margin-bottom: 14px;
    }
    .welcome-title { font-size: 1.15rem; font-weight: 900; color: var(--gold); margin-bottom: 6px; }
    .banner {
      background: rgba(20, 23, 32, 0.85); border: 1px solid var(--line); border-left: 4px solid var(--gold);
      border-radius: 12px; padding: 13px 15px; margin-bottom: 14px; font-size: 0.9rem;
    }
    .banner.highlight {
      box-shadow: 0 0 0 2px rgba(245, 196, 81, 0.75);
      background: rgba(245, 196, 81, 0.14);
    }
    .section-heading {
      font-size: 1rem; font-weight: 900; color: var(--gold);
      margin: 16px 0 10px; text-transform: uppercase; letter-spacing: 0.5px;
    }
    .page { display: none; }
    .page.active { display: block; }

    .grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(255px, 1fr)); gap: 14px; margin-bottom: 16px; }
    .offer-card {
      background: var(--card); border: 1px solid var(--line); border-radius: 16px;
      padding: 16px; display: flex; flex-direction: column; justify-content: space-between; gap: 12px;
    }
    .offer-title { font-size: 0.98rem; font-weight: 900; color: var(--gold); margin-bottom: 4px; }
    .offer-price { font-size: 1rem; font-weight: 900; color: #ffffff; margin-bottom: 8px; }

    .key-card {
      background: #0d0f15; border: 1px solid rgba(245, 196, 81, 0.55); border-radius: 14px;
      padding: 16px; margin-top: 10px;
    }
    .key-label { font-size: 0.82rem; font-weight: 900; color: var(--gold); letter-spacing: 0.8px; text-transform: uppercase; }
    .key-value {
      font-size: 1.2rem; font-weight: 900; color: #ffffff;
      font-family: ui-monospace, SFMono-Regular, Menlo, monospace;
      margin: 8px 0; word-break: break-all;
    }

    .item-box {
      background: rgba(28, 32, 44, 0.58);
      border: 1px solid rgba(245, 196, 81, 0.22);
      border-radius: 14px; padding: 13px 15px; margin-bottom: 10px; font-size: 0.9rem;
    }
    .item-top { display: flex; justify-content: space-between; gap: 8px; font-weight: 800; margin-bottom: 5px; }

    .star-picker { display: flex; gap: 6px; margin-bottom: 10px; flex-wrap: wrap; }
    .star-btn { background: var(--card-2); border: 1px solid var(--line); color: var(--muted); border-radius: 8px; padding: 8px 11px; font-weight: 800; cursor: pointer; }
    .star-btn.active { background: var(--gold); color: #07080b; border-color: var(--gold); }

    .notif-dropdown { display: none; background: rgba(20, 23, 32, 0.98); border: 1px solid var(--gold); border-radius: 14px; padding: 14px; margin-bottom: 14px; }
    .notif-dropdown.open { display: block; }

    .faq-item {
      background: rgba(28, 32, 44, 0.62); border: 1px solid var(--line);
      border-radius: 12px; padding: 12px 14px; margin-bottom: 10px;
    }
    .faq-q { font-weight: 800; color: var(--gold); margin-bottom: 4px; font-size: 0.92rem; }
    .faq-a { color: var(--text); font-size: 0.88rem; }

    .bottom-nav {
      position: fixed; left: 0; right: 0; bottom: 0;
      background: rgba(14, 17, 25, 0.96); border-top: 1px solid var(--line);
      display: flex; justify-content: space-around; align-items: center;
      padding: 8px 6px; z-index: 50;
    }
    .bnav-btn {
      background: transparent; border: none; color: var(--muted);
      font-size: 0.72rem; font-weight: 800; cursor: pointer;
      display: flex; flex-direction: column; align-items: center; gap: 4px;
      padding: 2px 6px;
    }
    .nav-circle {
      width: 34px; height: 34px; border-radius: 50%;
      background: var(--card-2); border: 1px solid var(--line);
      color: var(--text); display: grid; place-items: center;
      font-size: 0.85rem; transition: 0.15s ease;
    }
    .bnav-btn.active .nav-circle {
      background: linear-gradient(135deg, var(--gold), var(--gold-2));
      color: #07080c; border-color: var(--gold);
    }
    .bnav-btn.active { color: var(--gold); }
  </style>
</head>
<body>
  <div class="container">
    <div class="topbar">
      <div class="brand">
        <div class="avatar-ring" id="profileCircleBtn" title="Profil & photo">
          <div class="avatar-inner" id="avatarInner">SP</div>
        </div>
        <div>
          <div class="brand-name">SHADOW PASS</div>
          <div class="brand-sub" id="profileBar">Déconnecté</div>
        </div>
      </div>
      <div class="top-actions">
        <button type="button" class="bell-btn" id="bellBtn" aria-label="Notifications">
          🔔 <span class="bell-badge" id="bellBadge">0</span>
        </button>
        <a class="pill-btn gold" id="tgLinkTop" href="https://t.me/Kaizen_sensi" target="_blank" rel="noopener noreferrer">Telegram</a>
        <button type="button" class="pill-btn" id="logoutBtn" style="display:none;">Déconnexion</button>
      </div>
    </div>

    <div id="notifPanel" class="notif-dropdown">
      <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:8px;">
        <strong style="color:var(--gold);">🔔 Notifications</strong>
        <button type="button" class="pill-btn" id="closeBellBtn">Fermer</button>
      </div>
      <div id="notifList" class="brand-sub">Aucune notification.</div>
    </div>

    <section id="authSection" class="panel">
      <h2>Connexion / Inscription</h2>
      <div style="display:flex;gap:8px;margin-bottom:12px;flex-wrap:wrap;">
        <button type="button" class="pill-btn gold" id="btnShowLogin">Connexion</button>
        <button type="button" class="pill-btn" id="btnShowRegister">Inscription</button>
      </div>
      <form id="authForm">
        <div class="field">
          <label for="authEmail">E-mail</label>
          <input id="authEmail" type="email" required />
        </div>
        <div class="field" id="registerNameRow" style="display:none;">
          <label for="authName">Nom / Identifiant</label>
          <input id="authName" type="text" />
        </div>
        <div class="field">
          <label for="authPass">Mot de passe</label>
          <input id="authPass" type="password" required />
        </div>
        <button type="submit" class="btn-gold" id="authSubmit">Se connecter</button>
      </form>
      <div id="googleBtnWrap" style="margin-top:12px;"></div>
      <div id="authMsg" class="msg"></div>
    </section>

    <div id="mainApp" style="display:none;">
      <div class="welcome-card">
        <div class="welcome-title">Bienvenue sur SHADOW PASS</div>
        <div class="brand-sub">Accès rapide, clair et sécurisé — Panels & VPN en HTG.</div>
      </div>

      <div id="announcementBox" class="banner">
        📢 <strong>Annonce :</strong> Les personnes qui achètent les <strong>VPN VIP Pro</strong> seront invitées dans notre canal privé pour recevoir les nouvelles fonctionnalités et les nouveaux bonus !
      </div>

      <div style="margin-bottom:14px;">
        <button type="button" class="pill-btn" id="btnAnnouncementFocus">📢 Voir l'annonce</button>
      </div>

      <section id="page-accueil" class="page active">
        <div class="section-heading">🎛️ Pass Android Panel</div>
        <div id="panelAndroidGrid" class="grid"></div>

        <div class="section-heading">🍎 Pass iPhone Panel & 💻 Émulateur</div>
        <div id="panelIosEmuGrid" class="grid"></div>

        <div class="section-heading">🤖 VPN Android</div>
        <div id="vpnAndroidGrid" class="grid"></div>

        <div class="section-heading">📱 VPN iPhone</div>
        <div id="vpnIosGrid" class="grid"></div>

        <div id="homeMsg" class="msg"></div>
      </section>

      <section id="page-panier" class="page">
        <div class="panel">
          <h2>🛒 Chariot / Panier (<span id="cartBadge">0</span>)</h2>
          <div id="cartList"></div>
          <div id="cartTotal" class="box-soft" style="margin-top:10px;">Total : <strong>0 HTG</strong></div>
          <button type="button" class="btn-gold" id="btnValidateCart">Valider la commande</button>
        </div>

        <div class="panel" id="natcashSection" style="display:none;">
          <h2>Paiement NatCash</h2>
          <div class="box-soft">
            Numéro NatCash officiel : <strong id="ncOfficialNum">+509 56466804</strong><br />
            Nom du compte : <strong id="ncOfficialHolder">Nom du compte NatCash inconnu</strong><br />
            Montant exact : <strong id="natcashExactAmount">0 HTG</strong>
          </div>
          <form id="natcashForm">
            <div class="field">
              <label for="ncName">Nom du client</label>
              <input id="ncName" type="text" required />
            </div>
            <div class="field">
              <label for="ncPhone">Numéro NatCash (8 chiffres)</label>
              <input id="ncPhone" type="text" required />
            </div>
            <div class="field">
              <label for="ncCode">Transcode NatCash (12 chiffres)</label>
              <input id="ncCode" type="text" maxlength="12" required />
            </div>
            <div class="field">
              <label for="ncProof">Capture d'écran du paiement</label>
              <input id="ncProof" type="file" accept="image/*" required />
            </div>
            <button type="submit" class="btn-gold">Envoyer la commande</button>
          </form>
          <div id="orderMsg" class="msg"></div>
        </div>
      </section>

      <section id="page-commandes" class="page">
        <div class="panel">
          <h2>Mes commandes</h2>
          <button type="button" class="pill-btn" id="refreshOrdersBtn" style="margin-bottom:10px;">Actualiser</button>
          <div id="ordersList"><div class="brand-sub">Aucune commande.</div></div>
        </div>
      </section>

      <section id="page-cadeau" class="page">
        <div class="panel">
          <h2>🎁 Cadeau Pass</h2>
          <div id="giftsList"><div class="brand-sub">Aucun cadeau disponible.</div></div>
        </div>
      </section>

      <section id="page-avis" class="page">
        <div class="panel">
          <h2>Avis & Étoiles</h2>
          <div id="reviewsStats" class="box-soft">★ 0 étoile · 0 avis</div>
          <div class="star-picker" id="starPicker">
            <button type="button" class="star-btn" data-s="1">1 ★</button>
            <button type="button" class="star-btn" data-s="2">2 ★</button>
            <button type="button" class="star-btn" data-s="3">3 ★</button>
            <button type="button" class="star-btn" data-s="4">4 ★</button>
            <button type="button" class="star-btn active" data-s="5">5 ★</button>
          </div>
          <form id="reviewForm">
            <div class="field">
              <label for="revAuthor">Pseudonyme</label>
              <input id="revAuthor" type="text" required />
            </div>
            <div class="field">
              <label for="revComment">Commentaire</label>
              <textarea id="revComment" rows="2" required></textarea>
            </div>
            <button type="submit" class="btn-gold">Publier l'avis</button>
          </form>
          <div id="reviewMsg" class="msg"></div>
        </div>
        <div class="panel">
          <h2>Tous les avis</h2>
          <div id="reviewsFeed"></div>
        </div>
      </section>

      <section id="page-support" class="page">
        <div class="panel">
          <h2>Profil & Photo</h2>
          <div id="profileDetailBox" class="box-soft"></div>
          <div class="field">
            <label for="avatarInput">Photo de profil (fichier image)</label>
            <input id="avatarInput" type="file" accept="image/*" />
          </div>
        </div>

        <div class="panel">
          <h2>Support & FAQ</h2>
          <div class="faq-item">
            <div class="faq-q">Ma commande a été refusée, pourquoi ?</div>
            <div class="faq-a">À cause d'informations mal renseignées ou incomplètes (par exemple un transcode incorrect, un numéro ou une capture de paiement non conforme ou illisible).</div>
          </div>
          <div class="faq-item">
            <div class="faq-q">Dans combien de temps vais-je recevoir ma clé ?</div>
            <div class="faq-a">Si c'est un Panel, vous le recevrez dans environ 20 minutes ; si c'est un VPN, vous le recevrez dans environ 5 minutes.</div>
          </div>
          <div class="faq-item">
            <div class="faq-q">Comment payer ?</div>
            <div class="faq-a">Envoyez le montant exact en HTG sur le numéro NatCash officiel, puis renseignez votre transcode à 12 chiffres et votre capture d'écran.</div>
          </div>
          <div class="faq-item">
            <div class="faq-q">Où je retrouve ma clé et mes notifications ?</div>
            <div class="faq-a">Dans la cloche de notification en haut ainsi que dans l'onglet Commandes de votre compte.</div>
          </div>
          <a class="pill-btn gold" id="tgLinkSupport" href="https://t.me/Kaizen_sensi" target="_blank" rel="noopener noreferrer">Contacter sur Telegram</a>
        </div>
      </section>
    </div>
  </div>

  <nav class="bottom-nav">
    <button type="button" class="bnav-btn active" data-tab="accueil"><span class="nav-circle">🏠</span><span>Accueil</span></button>
    <button type="button" class="bnav-btn" data-tab="panier"><span class="nav-circle">🛒</span><span>Panier</span></button>
    <button type="button" class="bnav-btn" data-tab="commandes"><span class="nav-circle">📦</span><span>Commandes</span></button>
    <button type="button" class="bnav-btn" data-tab="cadeau"><span class="nav-circle">🎁</span><span>Cadeau</span></button>
    <button type="button" class="bnav-btn" data-tab="avis"><span class="nav-circle">⭐</span><span>Avis</span></button>
    <button type="button" class="bnav-btn" data-tab="support"><span class="nav-circle">💬</span><span>Support</span></button>
  </nav>

  <script>
    let CATALOG = [];
    let AUTH_MODE = "login";
    let TOKEN = localStorage.getItem("sp_token") || "";
    let USER = null;
    let CART = JSON.parse(localStorage.getItem("sp_cart") || "[]");
    let STARS = 5;

    function fmt(n) { return Number(n || 0).toLocaleString("fr-FR") + " HTG"; }
    function showMsg(id, t, err = false) {
      const el = document.getElementById(id);
      if (!el) return;
      el.textContent = t;
      el.className = "msg " + (err ? "err" : "ok");
    }

    function setTab(tab) {
      document.querySelectorAll(".bnav-btn").forEach(b => b.classList.toggle("active", b.dataset.tab === tab));
      document.querySelectorAll(".page").forEach(p => p.classList.toggle("active", p.id === "page-" + tab));
      if (tab === "cadeau") loadGifts();
      if (tab === "avis") loadReviews();
      if (tab === "commandes") loadOrders();
    }
    document.querySelectorAll(".bnav-btn").forEach(b => b.onclick = () => setTab(b.dataset.tab));

    document.getElementById("bellBtn").onclick = async () => {
      const panel = document.getElementById("notifPanel");
      panel.classList.toggle("open");
      if (panel.classList.contains("open") && TOKEN) {
        await fetch("/api/notifications/read", { method: "POST", headers: { Authorization: "Bearer " + TOKEN } });
        document.getElementById("bellBadge").textContent = "0";
      }
    };
    document.getElementById("closeBellBtn").onclick = () => document.getElementById("notifPanel").classList.remove("open");
    document.getElementById("profileCircleBtn").onclick = () => { if (TOKEN && USER) setTab("support"); };
    document.getElementById("btnAnnouncementFocus").onclick = () => {
      const box = document.getElementById("announcementBox");
      box.scrollIntoView({ behavior: "smooth" });
      box.classList.add("highlight");
      setTimeout(() => box.classList.remove("highlight"), 1800);
    };

    function renderAvatar() {
      const inner = document.getElementById("avatarInner");
      const savedImg = localStorage.getItem("sp_avatar_" + (USER?.email || "guest")) || USER?.avatar_url;
      if (savedImg) {
        inner.innerHTML = `<img src="${savedImg}" alt="Profil" />`;
      } else {
        const displayName = USER?.username || USER?.name || "SP";
        inner.textContent = displayName.slice(0, 2).toUpperCase();
      }
    }

    document.getElementById("avatarInput").onchange = e => {
      const file = e.target.files[0];
      if (!file) return;
      const reader = new FileReader();
      reader.onload = async () => {
        localStorage.setItem("sp_avatar_" + (USER?.email || "guest"), reader.result);
        renderAvatar();
        if (TOKEN) {
          await fetch("/api/auth/me", {
            method: "POST",
            headers: { "Content-Type": "application/json", Authorization: "Bearer " + TOKEN },
            body: JSON.stringify({ avatar_url: reader.result.slice(0, 480) })
          });
        }
      };
      reader.readAsDataURL(file);
    };

    function renderAuth() {
      const ok = Boolean(TOKEN && USER);
      document.getElementById("authSection").style.display = ok ? "none" : "block";
      document.getElementById("mainApp").style.display = ok ? "block" : "none";
      document.getElementById("logoutBtn").style.display = ok ? "inline-flex" : "none";
      if (ok) {
        const uName = USER.username || USER.name || "Membre";
        const balance = fmt(USER.balance_htg || 0);
        document.getElementById("profileBar").textContent = `${uName} · ${USER.email} · ${USER.status || "Actif"} · Solde : ${balance}`;
        document.getElementById("profileDetailBox").innerHTML = `<strong>Pseudo :</strong> ${uName}<br><strong>E-mail :</strong> ${USER.email}<br><strong>Statut :</strong> ${USER.status || "Actif"}<br><strong>Solde :</strong> ${balance}`;
        if (!document.getElementById("ncName").value) document.getElementById("ncName").value = uName;
        if (!document.getElementById("revAuthor").value) document.getElementById("revAuthor").value = uName;
      } else {
        document.getElementById("profileBar").textContent = "Déconnecté";
      }
      renderAvatar();
    }

    document.getElementById("btnShowLogin").onclick = () => {
      AUTH_MODE = "login";
      document.getElementById("btnShowLogin").className = "pill-btn gold";
      document.getElementById("btnShowRegister").className = "pill-btn";
      document.getElementById("registerNameRow").style.display = "none";
      document.getElementById("authSubmit").textContent = "Se connecter";
    };
    document.getElementById("btnShowRegister").onclick = () => {
      AUTH_MODE = "register";
      document.getElementById("btnShowRegister").className = "pill-btn gold";
      document.getElementById("btnShowLogin").className = "pill-btn";
      document.getElementById("registerNameRow").style.display = "block";
      document.getElementById("authSubmit").textContent = "Créer un compte";
    };

    document.getElementById("authForm").onsubmit = async e => {
      e.preventDefault();
      const url = AUTH_MODE === "register" ? "/api/auth/register" : "/api/auth/login";
      const r = await fetch(url, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          email: document.getElementById("authEmail").value.trim(),
          username: document.getElementById("authName").value.trim(),
          name: document.getElementById("authName").value.trim(),
          password: document.getElementById("authPass").value
        })
      });
      const d = await r.json();
      if (!r.ok || d.error || !d.token) {
        showMsg("authMsg", d.error || "Erreur d'authentification", true);
        return;
      }
      TOKEN = d.token;
      USER = d.user;
      localStorage.setItem("sp_token", TOKEN);
      renderAuth();
      await loadOrders();
    };

    window.handleGoogleCredentialResponse = async response => {
      const r = await fetch("/api/auth/google", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ credential: response.credential })
      });
      const d = await r.json();
      if (!r.ok || d.error || !d.token) {
        showMsg("authMsg", d.error || "Connexion Google échouée", true);
        return;
      }
      TOKEN = d.token;
      USER = d.user;
      localStorage.setItem("sp_token", TOKEN);
      renderAuth();
      await loadOrders();
    };

    document.getElementById("logoutBtn").onclick = () => {
      TOKEN = ""; USER = null;
      localStorage.removeItem("sp_token");
      renderAuth();
    };

    function renderCatalog() {
      const pAndroid = document.getElementById("panelAndroidGrid");
      const pIosEmu = document.getElementById("panelIosEmuGrid");
      const vAndroid = document.getElementById("vpnAndroidGrid");
      const vIos = document.getElementById("vpnIosGrid");

      const buildCard = (prod, idx) => {
        const durs = prod.durations || [];
        const firstPrice = durs[0] ? fmt(durs[0].price_htg) : "";
        const opts = durs.map((d, i) => `<option value="${i}">${d.duration} — ${fmt(d.price_htg)}</option>`).join("");
        return `
          <div class="offer-card">
            <div>
              <div class="offer-title"><strong>${prod.name}</strong></div>
              <div class="offer-price" id="pricePreview_${idx}">${firstPrice}</div>
              <div class="field">
                <label>Choisir la durée</label>
                <select class="plan-sel" data-idx="${idx}" id="planSel_${idx}">${opts}</select>
              </div>
            </div>
            <button type="button" class="btn-gold add-btn" data-idx="${idx}">🛒 Ajouter au panier</button>
          </div>
        `;
      };

      const aPanels = [], bPanels = [], aVpns = [], bVpns = [];
      CATALOG.forEach((prod, idx) => {
        const card = buildCard(prod, idx);
        const cat = (prod.category || "").toLowerCase();
        const name = (prod.name || "").toLowerCase();
        if (prod.is_panel) {
          if (cat === "android" && name.includes("android")) aPanels.push(card);
          else bPanels.push(card);
        } else {
          if (cat.includes("android") || name.includes("android")) aVpns.push(card);
          else bVpns.push(card);
        }
      });

      pAndroid.innerHTML = aPanels.join("") || `<div class="brand-sub">Aucun Pass Android Panel disponible.</div>`;
      pIosEmu.innerHTML = bPanels.join("") || `<div class="brand-sub">Aucun autre Panel disponible.</div>`;
      vAndroid.innerHTML = aVpns.join("") || `<div class="brand-sub">Aucun VPN Android disponible.</div>`;
      vIos.innerHTML = bVpns.join("") || `<div class="brand-sub">Aucun VPN iPhone disponible.</div>`;

      document.querySelectorAll(".plan-sel").forEach(sel => {
        sel.onchange = () => {
          const idx = Number(sel.dataset.idx);
          const d = CATALOG[idx]?.durations?.[Number(sel.value) || 0];
          const prev = document.getElementById("pricePreview_" + idx);
          if (prev && d) prev.textContent = fmt(d.price_htg);
        };
      });

      document.querySelectorAll(".add-btn").forEach(btn => {
        btn.onclick = () => {
          const idx = Number(btn.dataset.idx);
          const prod = CATALOG[idx];
          const sel = document.getElementById("planSel_" + idx);
          const plan = prod.durations[Number(sel.value) || 0];
          const uid = `${prod.name}__${plan.duration}`;
          const found = CART.find(x => x.id === uid);
          if (found) found.qty += 1;
          else CART.push({
            id: uid,
            product_name: prod.name,
            category: prod.name,
            duration: plan.duration,
            price_htg: plan.price_htg,
            qty: 1
          });
          localStorage.setItem("sp_cart", JSON.stringify(CART));
          renderCart();
          showMsg("homeMsg", `Ajouté au panier : ${prod.name} (${plan.duration}) — ${fmt(plan.price_htg)}`);
        };
      });
    }

    function renderCart() {
      const count = CART.reduce((a, b) => a + b.qty, 0);
      const total = CART.reduce((a, b) => a + b.qty * b.price_htg, 0);
      document.getElementById("cartBadge").textContent = String(count);
      document.getElementById("cartTotal").innerHTML = `Total : <strong>${fmt(total)}</strong>`;
      document.getElementById("natcashExactAmount").textContent = fmt(total);

      const box = document.getElementById("cartList");
      if (!CART.length) {
        box.innerHTML = `<div class="brand-sub">Votre panier est vide.</div>`;
        document.getElementById("natcashSection").style.display = "none";
        return;
      }
      box.innerHTML = CART.map((it, i) => `
        <div class="item-box">
          <div class="item-top"><span><strong>${it.product_name || it.category}</strong></span><span>${fmt(it.price_htg * it.qty)}</span></div>
          <div class="brand-sub">Durée : ${it.duration} · Quantité : ${it.qty}</div>
          <div style="margin-top:8px;display:flex;gap:6px;">
            <button type="button" class="pill-btn c-dec" data-i="${i}">-</button>
            <button type="button" class="pill-btn c-inc" data-i="${i}">+</button>
            <button type="button" class="pill-btn c-del" data-i="${i}">Retirer</button>
          </div>
        </div>
      `).join("");

      box.querySelectorAll(".c-dec").forEach(b => b.onclick = () => {
        const i = Number(b.dataset.i);
        if (CART[i].qty > 1) CART[i].qty -= 1; else CART.splice(i, 1);
        localStorage.setItem("sp_cart", JSON.stringify(CART)); renderCart();
      });
      box.querySelectorAll(".c-inc").forEach(b => b.onclick = () => {
        CART[Number(b.dataset.i)].qty += 1;
        localStorage.setItem("sp_cart", JSON.stringify(CART)); renderCart();
      });
      box.querySelectorAll(".c-del").forEach(b => b.onclick = () => {
        CART.splice(Number(b.dataset.i), 1);
        localStorage.setItem("sp_cart", JSON.stringify(CART)); renderCart();
      });
    }

    document.getElementById("btnValidateCart").onclick = () => {
      if (!CART.length) return;
      document.getElementById("natcashSection").style.display = "block";
      document.getElementById("natcashSection").scrollIntoView({ behavior: "smooth" });
    };

    document.getElementById("natcashForm").onsubmit = async e => {
      e.preventDefault();
      const code = document.getElementById("ncCode").value.trim();
      if (!/^\d{12}$/.test(code)) {
        showMsg("orderMsg", "Le transcode NatCash doit comporter exactement 12 chiffres.", true);
        return;
      }
      const fd = new FormData();
      fd.append("customer_name", document.getElementById("ncName").value.trim());
      fd.append("natcash_phone", document.getElementById("ncPhone").value.trim());
      fd.append("transcode", code);
      fd.append("items", JSON.stringify(CART));
      const f = document.getElementById("ncProof").files[0];
      if (f) fd.append("proof", f);

      const r = await fetch("/api/orders", { method: "POST", headers: { Authorization: "Bearer " + TOKEN }, body: fd });
      const d = await r.json();
      if (!r.ok || d.error) { showMsg("orderMsg", d.error || "Erreur commande", true); return; }
      CART = [];
      localStorage.setItem("sp_cart", "[]");
      renderCart();
      document.getElementById("natcashSection").style.display = "none";
      document.getElementById("ncCode").value = "";
      document.getElementById("ncProof").value = "";
      showMsg("orderMsg", `Commande ${d.order_code} envoyée (${fmt(d.total_htg)}).`);
      await loadOrders();
      setTab("commandes");
    };

    function renderActionButtons({ key_code, key_duration, link_url, link_label, video_url }) {
      if (!key_code && !link_url && !video_url) return "";
      let html = `<div class="key-card">`;
      if (key_code) {
        html += `
          <div class="key-label">🔑 CLÉ D'ACTIVATION</div>
          <div class="key-value">${key_code}</div>
          ${key_duration ? `<div class="brand-sub" style="margin-bottom:8px;">⏳ Durée : ${key_duration}</div>` : ""}
          <button type="button" class="pill-btn gold copy-key-btn" data-key="${key_code}">📋 Copier la clé</button>
        `;
      }
      if (link_url) {
        html += `
          <div style="margin-top:${key_code ? '12px' : '0'};">
            <div class="key-label">🔗 ${link_label || "LIEN D'ACCÈS"}</div>
            <div style="margin:6px 0;"><a href="${link_url}" target="_blank" rel="noopener noreferrer" style="color:#f5c451;font-weight:800;word-break:break-all;">${link_url}</a></div>
            <a class="pill-btn gold" href="${link_url}" target="_blank" rel="noopener noreferrer">🚀 Ouvrir le lien</a>
          </div>
        `;
      }
      if (video_url) {
        html += `
          <div style="margin-top:${(key_code || link_url) ? '12px' : '0'};">
            <div class="key-label">🎬 VIDÉO D'INSTALLATION</div>
            <div style="margin:6px 0;"><a href="${video_url}" target="_blank" rel="noopener noreferrer" style="color:#f5c451;word-break:break-all;">${video_url}</a></div>
            <a class="pill-btn" href="${video_url}" target="_blank" rel="noopener noreferrer">▶️ Regarder la vidéo</a>
          </div>
        `;
      }
      html += `</div>`;
      return html;
    }

    function bindCopyButtons() {
      document.querySelectorAll(".copy-key-btn").forEach(btn => {
        btn.onclick = async () => {
          try { await navigator.clipboard.writeText(btn.dataset.key || ""); btn.textContent = "✅ Clé copiée"; } catch (_) {}
        };
      });
    }

    async function loadOrders() {
      if (!TOKEN) return;
      const r = await fetch("/api/orders", { headers: { Authorization: "Bearer " + TOKEN } });
      const d = await r.json();
      if (!r.ok || d.error) return;

      const notifs = d.notifications || [];
      document.getElementById("bellBadge").textContent = String(d.unread_count || 0);
      document.getElementById("notifList").innerHTML = notifs.length
        ? notifs.map(n => {
            const hasMedia = n.key_code || n.link_url || n.video_url;
            return `
              <div class="item-box">
                <div class="item-top"><span style="color:var(--gold);">${n.title}</span><span class="brand-sub">${n.created_at}</span></div>
                <div>${n.message}</div>
                ${hasMedia ? renderActionButtons({
                  key_code: n.key_code,
                  key_duration: n.key_duration,
                  link_url: n.link_url,
                  link_label: n.link_label,
                  video_url: n.video_url
                }) : ""}
              </div>
            `;
          }).join("")
        : `<div class="brand-sub">Aucune notification.</div>`;

      const orders = d.orders || [];
      document.getElementById("ordersList").innerHTML = orders.length
        ? orders.map(o => {
            const summary = (o.items || []).map(it => `${it.product_name || it.category} (${it.duration}) x${it.qty || 1}`).join(", ") || "Commande";
            const hasDeliv = o.delivered_flag && (o.delivery_key || o.delivery_link || o.delivery_video);
            return `
              <div class="item-box">
                <div class="item-top"><span><code>${o.order_code}</code> · <strong>${summary}</strong></span><span style="color:var(--gold);">${o.status}</span></div>
                <div class="brand-sub">${fmt(o.total_htg)} · Transcode : ${o.transcode} · ${o.created_at}</div>
                ${o.reject_reason ? `<div style="margin-top:6px;color:#ffc2c2;">Motif : ${o.reject_reason}</div>` : ""}
                ${hasDeliv ? renderActionButtons({
                  key_code: o.delivery_key,
                  key_duration: o.delivery_duration,
                  link_url: o.delivery_link,
                  link_label: "Lien de livraison",
                  video_url: o.delivery_video
                }) : ""}
              </div>
            `;
          }).join("")
        : `<div class="brand-sub">Aucune commande.</div>`;
      bindCopyButtons();
    }

    async function loadGifts() {
      const r = await fetch("/api/gifts");
      const d = await r.json();
      const gifts = d.gifts || [];
      document.getElementById("giftsList").innerHTML = gifts.length
        ? gifts.map(g => `
            <div class="item-box">
              <div class="item-top"><span style="color:var(--gold);">🎁 ${g.title ? `<strong>${g.title}</strong>` : "<strong>Cadeau Pass</strong>"}</span><span class="brand-sub">⏳ Expire : ${g.expires_at_label}</span></div>
              ${g.code ? `<div style="margin-bottom:6px;">Code : <strong>${g.code}</strong></div>` : ""}
              ${renderActionButtons({
                key_code: g.key_code,
                key_duration: g.validity,
                link_url: g.link_url,
                link_label: "Lien du Cadeau",
                video_url: g.video_url
              })}
            </div>
          `).join("")
        : `<div class="brand-sub">Aucun cadeau actif pour le moment.</div>`;
      bindCopyButtons();
    }

    document.querySelectorAll(".star-btn").forEach(b => b.onclick = () => {
      STARS = Number(b.dataset.s);
      document.querySelectorAll(".star-btn").forEach(x => x.classList.toggle("active", Number(x.dataset.s) <= STARS));
    });

    document.getElementById("reviewForm").onsubmit = async e => {
      e.preventDefault();
      const r = await fetch("/api/reviews", {
        method: "POST",
        headers: { "Content-Type": "application/json", Authorization: "Bearer " + TOKEN },
        body: JSON.stringify({ rating: STARS, comment: document.getElementById("revComment").value.trim() })
      });
      const d = await r.json();
      if (!r.ok || d.error) { showMsg("reviewMsg", d.error || "Erreur avis", true); return; }
      document.getElementById("revComment").value = "";
      showMsg("reviewMsg", "Avis publié.");
      await loadReviews();
    };

    function renderReviews(reviews, avgRating, totalCount) {
      document.getElementById("reviewsStats").textContent = `★ ${avgRating || 0} / 5 · ${totalCount || 0} avis`;
      document.getElementById("reviewsFeed").innerHTML = (reviews && reviews.length)
        ? reviews.map(rv => `<div class="item-box"><div class="item-top"><span><strong>${rv.author_name}</strong></span><span style="color:var(--gold);">${"★".repeat(rv.rating)}</span></div><div>${rv.comment}</div><div class="brand-sub" style="margin-top:6px;">${rv.created_at}</div></div>`).join("")
        : `<div class="brand-sub">Aucun avis pour l'instant.</div>`;
    }

    async function loadReviews() {
      const r = await fetch("/api/reviews");
      const d = await r.json();
      renderReviews(d.reviews, d.avg_rating, d.total_count);
    }

    async function initApp() {
      const cfgResp = await fetch("/api/config");
      const cfg = await cfgResp.json();
      CATALOG = cfg.catalog || [];
      if (cfg.announcement) {
        document.getElementById("announcementBox").innerHTML = `📢 <strong>Annonce :</strong> ${cfg.announcement}`;
      }
      if (cfg.natcash_number) document.getElementById("ncOfficialNum").textContent = cfg.natcash_number;
      if (cfg.natcash_holder) document.getElementById("ncOfficialHolder").textContent = cfg.natcash_holder;
      const tgHandle = (cfg.telegram_contact || "@Kaizen_sensi").replace(/^@/, "");
      const tgUrl = `https://t.me/${tgHandle}`;
      document.getElementById("tgLinkTop").href = tgUrl;
      document.getElementById("tgLinkSupport").href = tgUrl;

      renderCatalog();
      renderCart();
      await loadGifts();
      await loadReviews();

      if (cfg.google_client_id) {
        const s = document.createElement("script");
        s.src = "https://accounts.google.com/gsi/client";
        s.async = true; s.defer = true;
        s.onload = () => {
          if (window.google && window.google.accounts && window.google.accounts.id) {
            window.google.accounts.id.initialize({ client_id: cfg.google_client_id, callback: handleGoogleCredentialResponse });
            window.google.accounts.id.renderButton(document.getElementById("googleBtnWrap"), { theme: "filled_black", size: "large", text: "continue_with" });
          }
        };
        document.body.appendChild(s);
      }

      if (TOKEN) {
        const me = await fetch("/api/auth/me", { headers: { Authorization: "Bearer " + TOKEN } });
        const md = await me.json();
        if (me.ok && md.user) {
          USER = md.user;
          renderAuth();
          await loadOrders();
          return;
        }
      }
      renderAuth();
    }

    document.getElementById("refreshOrdersBtn").onclick = loadOrders;
    initApp();
  </script>
</body>
</html>
"""

app = Flask(__name__)
db_lock = threading.Lock()
admin_wizards = {}
pending_deliveries = {}


def is_no(val: str) -> bool:
    return (val or "").strip().lower() in {"non", "nn", "no", "aucun", "aucune", "-"}


def now_haiti() -> datetime:
    return datetime.now(timezone.utc).astimezone(HAITI_TZ)


def now_haiti_str() -> str:
    return now_haiti().strftime("%d/%m/%Y %H:%M")


def today_haiti_str() -> str:
    return now_haiti().strftime("%Y-%m-%d")


def parse_duration_seconds(raw_dur: str) -> int:
    s = (raw_dur or "").strip().lower()
    if not s:
        return 24 * 3600
    if "30" in s and ("jour" in s or "j" in s or "day" in s):
        return 30 * 86400
    if "24" in s and "h" in s:
        return 24 * 3600
    if "1" in s and ("jour" in s or "day" in s):
        return 24 * 3600
    digits = "".join(ch for ch in s if ch.isdigit())
    num = int(digits) if digits else 24
    if "jour" in s or "day" in s or s.endswith("j") or s.endswith("d"):
        return max(1, num) * 86400
    if "min" in s:
        return max(1, num) * 60
    return max(1, num) * 3600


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
            title TEXT DEFAULT '',
            code TEXT DEFAULT '',
            key_code TEXT DEFAULT '',
            link_url TEXT DEFAULT '',
            video_url TEXT DEFAULT '',
            validity TEXT NOT NULL,
            expires_at_ts REAL DEFAULT 0,
            expires_at_label TEXT DEFAULT '',
            active INTEGER DEFAULT 1,
            created_at TEXT NOT NULL
        )
        """
    )
    for col_def in [
        "ALTER TABLE gifts ADD COLUMN key_code TEXT DEFAULT ''",
        "ALTER TABLE gifts ADD COLUMN link_url TEXT DEFAULT ''",
        "ALTER TABLE gifts ADD COLUMN video_url TEXT DEFAULT ''",
        "ALTER TABLE gifts ADD COLUMN expires_at_ts REAL DEFAULT 0",
        "ALTER TABLE gifts ADD COLUMN expires_at_label TEXT DEFAULT ''",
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
        "instructions": "Suivez la vidéo d'installation et activez votre accès avec attention.",
    }
    for k, v in defaults_settings.items():
        if not exec_sql("SELECT key FROM settings WHERE key = ?", (k,), fetchone=True):
            exec_sql("INSERT INTO settings (key, value) VALUES (?, ?)", (k, v))

    # Nettoie les anciennes durées VPN obsolètes si présentes
    exec_sql("DELETE FROM catalog_items WHERE is_panel = 0")

    for prod, durations in DEFAULT_CATALOG.items():
        for dur, meta in durations.items():
            existing = exec_sql(
                "SELECT id FROM catalog_items WHERE product_name = ? AND duration = ?",
                (prod, dur),
                fetchone=True,
            )
            if existing:
                exec_sql(
                    "UPDATE catalog_items SET price_htg = ?, cost_htg = ?, category = ?, is_panel = ?, active = 1 WHERE id = ?",
                    (meta["price"], meta["cost"], meta["category"], meta["is_panel"], existing["id"]),
                )
            else:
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
        print("[TG WARN] Aucun token Telegram défini (TELEGRAM_TOKEN / BOT_TOKEN).")
        return None
    url = f"https://api.telegram.org/bot{TELEGRAM_TOKEN}/{method}"
    try:
        if files:
            resp = requests.post(url, data=payload or {}, files=files, timeout=20)
        else:
            resp = requests.post(url, json=payload or {}, timeout=15)
        data = resp.json()
        if not data.get("ok"):
            print(f"[TG API {method} NOT OK] {data}")
        return data
    except Exception as exc:
        print(f"[TG API ERROR] {method}: {exc}")
        return None


def admin_keyboard():
    return {
        "keyboard": [
            [{"text": "🎁 Cadeau Pass"}, {"text": "📢 Annonce"}],
            [{"text": "📊 Finances"}, {"text": "📦 Commandes"}],
            [{"text": "🔗 Lien / Vidéo"}, {"text": "💬 Support"}],
            [{"text": "💳 NatCash"}, {"text": "💾 Sauvegarde"}],
        ],
        "resize_keyboard": True,
    }


def send_tg_message(chat_id: str, text: str, reply_markup: dict = None):
    if not chat_id:
        return None
    body = {"chat_id": str(chat_id), "text": text, "parse_mode": "HTML"}
    if reply_markup:
        body["reply_markup"] = reply_markup
    return tg_api("sendMessage", body)


def add_user_notification(
    user_id: int,
    title: str,
    message: str,
    link_url: str = "",
    link_label: str = "Lien d'accès",
    video_url: str = "",
    key_code: str = "",
    key_duration: str = "",
):
    clean_key = "" if is_no(key_code) else (key_code or "").strip()
    clean_link = "" if is_no(link_url) else (link_url or "").strip()
    clean_video = "" if is_no(video_url) else (video_url or "").strip()
    clean_dur = "" if is_no(key_duration) else (key_duration or "").strip()

    exec_sql(
        """
        INSERT INTO notifications (
            user_id, title, message, link_url, link_label, video_url, key_code, key_duration, is_read, created_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 0, ?)
        """,
        (user_id, title, message, clean_link, link_label, clean_video, clean_key, clean_dur, now_haiti_str()),
    )
    user = exec_sql("SELECT tg_chat_id FROM users WHERE id = ?", (user_id,), fetchone=True)
    if user and user.get("tg_chat_id"):
        lines = [
            f"🔔 <b>{title}</b>",
            f"🕒 <i>{now_haiti_str()} (Heure d'Haïti)</i>",
            "",
            message,
        ]
        if clean_key:
            lines.extend(
                [
                    "",
                    "🔑 <b>Clé d'activation :</b>",
                    f"<code>{clean_key}</code>",
                    f"⏳ <b>Durée :</b> {clean_dur or 'Non précisée'}",
                ]
            )
        if clean_link:
            lines.extend(["", f"🔗 <b>{link_label} :</b> {clean_link}"])
        if clean_video:
            lines.extend(["", f"🎬 <b>Vidéo d'installation :</b> {clean_video}"])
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
    return Response(HTML_PAGE, mimetype="text/html; charset=utf-8")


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
        prod_name = it.get("product_name") or it.get("category") or ""
        dur_name = it.get("duration") or ""
        row = exec_sql(
            "SELECT price_htg, is_panel FROM catalog_items WHERE product_name = ? AND duration = ?",
            (prod_name, dur_name),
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
        f"• <b>{it.get('product_name') or it.get('category')}</b> — <i>{it.get('duration')}</i> (x{it.get('qty', 1)})"
        for it in items
    )
    order_type_label = "🎛️ <b>PANEL</b>" if has_panel else "🛡️ <b>VPN</b>"
    tg_text = (
        f"🆕 <b>NOUVELLE COMMANDE SHADOW PASS</b> ({order_type_label})\n"
        f"━━━━━━━━━━━━━━━━━━━━\n"
        f"👤 <b>Client :</b> <b>{customer_name}</b>\n"
        f"🔢 <b>Commande :</b> <code>{order_code}</code>\n"
        f"💰 <b>Montant :</b> <b>{total_htg} HTG</b>\n"
        f"🕒 <b>Heure d'Haïti :</b> <b>{now_haiti_str()}</b>\n"
        f"📱 <b>NatCash Client :</b> <code>{natcash_phone}</code>\n"
        f"🧾 <b>Transcode (12 chiffres) :</b> <code>{transcode}</code>\n"
        f"📦 <b>Articles :</b>\n{items_lines}"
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
    now_ts = time.time()
    all_gifts = exec_sql("SELECT * FROM gifts WHERE active = 1 ORDER BY id DESC", fetchall=True) or []
    active_gifts = []
    for g in all_gifts:
        exp_ts = float(g.get("expires_at_ts") or 0)
        if exp_ts > 0 and now_ts >= exp_ts:
            exec_sql("UPDATE gifts SET active = 0 WHERE id = ?", (g["id"],))
            continue
        if not g.get("expires_at_label"):
            g["expires_at_label"] = g.get("validity") or "Actif"
        active_gifts.append(g)
    return jsonify({"ok": True, "gifts": active_gifts})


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

    vpn_android_count = 0
    vpn_iphone_count = 0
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
            prod = it.get("product_name") or it.get("category") or ""
            dur = it.get("duration") or ""
            qty = max(1, int(it.get("qty", 1)))
            unit_p = int(it.get("price_htg", 0))
            row = exec_sql(
                "SELECT cost_htg, category, is_panel FROM catalog_items WHERE product_name = ? AND duration = ?",
                (prod, dur),
                fetchone=True,
            )
            is_panel = bool(row["is_panel"]) if row else ("panel" in prod.lower())
            cost_u = int(row["cost_htg"]) if (row and is_panel) else 0
            cat = (row["category"] if row else "").lower()

            total_cost += cost_u * qty
            line_amt = unit_p * qty
            label = f"{prod} ({dur})" if dur else prod
            if is_panel:
                panel_counts[label] = panel_counts.get(label, 0) + qty
            else:
                vpn_counts[label] = vpn_counts.get(label, 0) + qty
                if "iphone" in prod.lower() or "iphone" in cat:
                    vpn_iphone_count += qty
                else:
                    vpn_android_count += qty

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
        f"🕒 <b>Date & Heure d'Haïti :</b> <b>{now_haiti_str()}</b>\n"
        f"━━━━━━━━━━━━━━━━━━━━\n"
        f"👥 <b>Clients de la journée :</b> <b>{len(today_clients)}</b>\n"
        f"📦 <b>Commandes de la journée :</b> <b>{len(today_orders)}</b>\n\n"
        f"🤖 <b>VPN Android vendus :</b> <b>{vpn_android_count}</b>\n"
        f"📱 <b>VPN iPhone vendus :</b> <b>{vpn_iphone_count}</b>\n"
        f"🛡️ <b>Détail VPN vendus :</b>\n{vpn_txt}\n\n"
        f"🎛️ <b>Détail Panels vendus :</b>\n{panel_txt}\n\n"
        f"🤖 <b>Ventes Android :</b> <b>{sales_android} HTG</b>\n"
        f"🍎 <b>Ventes iPhone :</b> <b>{sales_iphone} HTG</b>\n"
        f"💻 <b>Ventes Émulateur :</b> <b>{sales_emu} HTG</b>\n"
        f"🛡️ <b>Ventes VPN :</b> <b>{sales_vpn} HTG</b>\n"
        f"━━━━━━━━━━━━━━━━━━━━\n"
        f"💵 <b>Total encaissé (Prix de vente) :</b> <b>{total_revenue} HTG</b>\n"
        f"🏭 <b>Coût vendeur / fournisseur (Panels) :</b> <b>{total_cost} HTG</b>\n"
        f"💎 <b>Bénéfice net :</b> <b>{net_profit} HTG</b>\n\n"
        f"📅 <b>Historique quotidien :</b>\n{hist_lines}"
    )


def finalize_delivery(chat_id: str, draft: dict):
    order = exec_sql("SELECT * FROM orders WHERE id = ?", (draft["order_id"],), fetchone=True)
    if not order:
        send_tg_message(chat_id, "❌ <b>Erreur : commande introuvable, l'envoi n'a pas été effectué.</b>", reply_markup=admin_keyboard())
        return
    if order.get("delivered_flag"):
        send_tg_message(chat_id, "⚠️ <b>Cette commande a déjà été envoyée avec succès.</b>", reply_markup=admin_keyboard())
        return

    clean_link = "" if is_no(draft.get("link", "")) else (draft.get("link") or "").strip()
    clean_key = "" if is_no(draft.get("key", "")) else (draft.get("key") or "").strip()
    clean_dur = "" if is_no(draft.get("duration", "")) else (draft.get("duration") or "").strip()
    clean_video = "" if is_no(draft.get("video", "")) else (draft.get("video") or "").strip()

    try:
        exec_sql(
            """
            UPDATE orders
            SET status = 'approved', delivered_flag = 1, delivery_link = ?, delivery_key = ?, delivery_duration = ?, delivery_video = ?
            WHERE id = ?
            """,
            (clean_link, clean_key, clean_dur, clean_video, order["id"]),
        )

        if draft.get("is_panel"):
            add_user_notification(
                user_id=order["user_id"],
                title=f"🎛️ Livraison Panel — {order['order_code']}",
                message=f"Votre panel est prêt ({now_haiti_str()}). {get_setting('instructions')}",
                link_url=clean_link,
                link_label="Lien du Panel",
                video_url=clean_video,
                key_code=clean_key,
                key_duration=clean_dur,
            )
        else:
            add_user_notification(
                user_id=order["user_id"],
                title=f"🛡️ Livraison VPN — {order['order_code']}",
                message=f"Votre VPN est prêt ({now_haiti_str()}). {get_setting('instructions')}",
                link_url=clean_link,
                link_label="Lien d'activation VPN",
                video_url=clean_video,
            )

        pending_deliveries.pop(chat_id, None)
        send_tg_message(
            chat_id,
            f"✅ <b>Envoyé avec succès</b> dans la cloche de notification du client pour la commande <code>{order['order_code']}</code> !",
            reply_markup=admin_keyboard(),
        )
    except Exception as exc:
        print(f"[DELIVERY ERROR] {exc}")
        send_tg_message(
            chat_id,
            "❌ <b>Erreur : l'envoi au client n'a pas pu aboutir.</b> Veuillez réessayer.",
            reply_markup=admin_keyboard(),
        )


def publish_gift_draft(chat_id: str, draft: dict):
    dur_lbl = draft.get("duration_label", "24 heures")
    exp_lbl = draft.get("expires_at_label", "")
    title_val = "" if is_no(draft.get("title", "")) else (draft.get("title") or "").strip()
    code_val = "" if is_no(draft.get("code", "")) else (draft.get("code") or "").strip()
    key_val = "" if is_no(draft.get("key", "")) else (draft.get("key") or "").strip()
    link_val = "" if is_no(draft.get("link", "")) else (draft.get("link") or "").strip()
    video_val = "" if is_no(draft.get("video", "")) else (draft.get("video") or "").strip()

    try:
        exec_sql(
            """
            INSERT INTO gifts (title, code, key_code, link_url, video_url, validity, expires_at_ts, expires_at_label, active, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, 1, ?)
            """,
            (
                title_val,
                code_val,
                key_val,
                link_val,
                video_val,
                dur_lbl,
                draft.get("expires_at_ts", 0),
                f"{dur_lbl} (jusqu'au {exp_lbl})" if exp_lbl else dur_lbl,
                now_haiti_str(),
            ),
        )
        pending_deliveries.pop(chat_id, None)
        send_tg_message(
            chat_id,
            f"✅ <b>Cadeau Pass envoyé avec succès</b> pour <b>{dur_lbl}</b> (expire le <b>{exp_lbl}</b>, heure d'Haïti).",
            reply_markup=admin_keyboard(),
        )
    except Exception as exc:
        print(f"[GIFT PUBLISH ERROR] {exc}")
        send_tg_message(
            chat_id,
            "❌ <b>Erreur : le Cadeau Pass n'a pas été envoyé.</b> Veuillez réessayer.",
            reply_markup=admin_keyboard(),
        )


def handle_admin_text(chat_id: str, text: str):
    pending = pending_deliveries.get(chat_id)
    if pending:
        if text == "✅ Confirmer la livraison":
            if pending.get("kind") == "gift":
                publish_gift_draft(chat_id, pending)
            else:
                finalize_delivery(chat_id, pending)
            return
        if text == "❌ Annuler":
            pending_deliveries.pop(chat_id, None)
            send_tg_message(chat_id, "❌ <b>Envoi annulé : rien n'a été envoyé.</b>", reply_markup=admin_keyboard())
            return

    wiz = admin_wizards.get(chat_id)
    if wiz:
        step = wiz["step"]
        mode = wiz["mode"]

        if mode == "deliver_vpn":
            if step == "link":
                wiz["data"]["link"] = "" if is_no(text) else text.strip()
                wiz["step"] = "video"
                send_tg_message(chat_id, "🎬 <b>Envoyez maintenant le lien de la vidéo d'installation</b> (ou <code>non</code>) :")
                return
            if step == "video":
                wiz["data"]["video"] = "" if is_no(text) else text.strip()
                admin_wizards.pop(chat_id, None)
                pending_deliveries[chat_id] = wiz["data"]
                recap_lines = ["📋 <b>Récapitulatif livraison VPN :</b>"]
                if wiz["data"]["link"]:
                    recap_lines.append(f"• <b>Lien d'activation :</b> {wiz['data']['link']}")
                if wiz["data"]["video"]:
                    recap_lines.append(f"• <b>Vidéo d'installation :</b> {wiz['data']['video']}")
                recap_lines.append("\nCliquez sur <b>✅ Confirmer la livraison</b> pour envoyer dans la cloche du client.")
                send_tg_message(
                    chat_id,
                    "\n".join(recap_lines),
                    reply_markup={"keyboard": [[{"text": "✅ Confirmer la livraison"}, {"text": "❌ Annuler"}]], "resize_keyboard": True},
                )
                return

        if mode == "deliver_panel":
            if step == "link":
                wiz["data"]["link"] = "" if is_no(text) else text.strip()
                wiz["step"] = "key"
                send_tg_message(chat_id, "🔑 <b>Envoyez maintenant la clé d'activation du Panel</b> (ou <code>non</code>) :")
                return
            if step == "key":
                wiz["data"]["key"] = "" if is_no(text) else text.strip()
                wiz["data"]["duration"] = wiz["data"].get("default_duration", "Durée achat")
                wiz["step"] = "video"
                send_tg_message(chat_id, "🎬 <b>Envoyez maintenant le lien de la vidéo d'installation</b> (ou <code>non</code>) :")
                return
            if step == "video":
                wiz["data"]["video"] = "" if is_no(text) else text.strip()
                admin_wizards.pop(chat_id, None)
                pending_deliveries[chat_id] = wiz["data"]
                recap_lines = ["📋 <b>Récapitulatif livraison Panel :</b>"]
                if wiz["data"]["link"]:
                    recap_lines.append(f"• <b>Lien du Panel :</b> {wiz['data']['link']}")
                if wiz["data"]["key"]:
                    recap_lines.append(f"• <b>Clé d'activation :</b> <code>{wiz['data']['key']}</code>")
                if wiz["data"]["video"]:
                    recap_lines.append(f"• <b>Vidéo d'installation :</b> {wiz['data']['video']}")
                recap_lines.append("\nCliquez sur <b>✅ Confirmer la livraison</b> pour envoyer dans la cloche du client.")
                send_tg_message(
                    chat_id,
                    "\n".join(recap_lines),
                    reply_markup={"keyboard": [[{"text": "✅ Confirmer la livraison"}, {"text": "❌ Annuler"}]], "resize_keyboard": True},
                )
                return

        elif mode == "announce":
            set_setting("announcement", text.strip())
            admin_wizards.pop(chat_id, None)
            send_tg_message(chat_id, "📢 <b>Nouvelle annonce envoyée avec succès</b> sur SHADOW PASS !", reply_markup=admin_keyboard())
            return

        elif mode == "gift":
            if step == "title":
                wiz["data"]["title"] = "" if is_no(text) else text.strip()
                wiz["step"] = "duration"
                send_tg_message(
                    chat_id,
                    "⏳ <b>Pendant combien de temps ce cadeau est-il disponible ?</b>\n"
                    "Exemples : <code>2 heures</code>, <code>24 heures</code>, <code>30 jours</code>",
                )
                return
            if step == "duration":
                dur_txt = text.strip()
                secs = parse_duration_seconds(dur_txt)
                exp_dt = now_haiti() + timedelta(seconds=secs)
                wiz["data"]["duration_label"] = dur_txt
                wiz["data"]["expires_at_ts"] = time.time() + secs
                wiz["data"]["expires_at_label"] = exp_dt.strftime("%d/%m/%Y %H:%M")
                wiz["step"] = "code"
                send_tg_message(chat_id, "🎟️ <b>Envoyez le code du cadeau</b> (ou répondez <code>non</code>) :")
                return
            if step == "code":
                wiz["data"]["code"] = "" if is_no(text) else text.strip()
                wiz["step"] = "link"
                send_tg_message(chat_id, "🔗 <b>Envoyez maintenant le lien du cadeau</b> (ou répondez <code>non</code>) :")
                return
            if step == "link":
                wiz["data"]["link"] = "" if is_no(text) else text.strip()
                wiz["step"] = "key"
                send_tg_message(
                    chat_id,
                    "🔑 <b>Envoyez la clé</b> (ou répondez <code>non</code> pour ne rien envoyer) :",
                )
                return
            if step == "key":
                wiz["data"]["key"] = "" if is_no(text) else text.strip()
                wiz["step"] = "video"
                send_tg_message(chat_id, "🎬 <b>Envoyez maintenant le lien de la vidéo d'installation</b> (ou répondez <code>non</code>) :")
                return
            if step == "video":
                wiz["data"]["video"] = "" if is_no(text) else text.strip()
                wiz["data"]["kind"] = "gift"
                admin_wizards.pop(chat_id, None)
                pending_deliveries[chat_id] = wiz["data"]
                d = wiz["data"]
                recap_lines = [
                    "📋 <b>Récapitulatif Cadeau Pass :</b>",
                    f"• <b>Durée :</b> {d['duration_label']} (expire le <b>{d['expires_at_label']}</b>)",
                ]
                if d["title"]:
                    recap_lines.append(f"• <b>Titre :</b> {d['title']}")
                if d["code"]:
                    recap_lines.append(f"• <b>Code :</b> {d['code']}")
                if d["link"]:
                    recap_lines.append(f"• <b>Lien :</b> {d['link']}")
                if d["key"]:
                    recap_lines.append(f"• <b>Clé :</b> <code>{d['key']}</code>")
                if d["video"]:
                    recap_lines.append(f"• <b>Vidéo :</b> {d['video']}")
                recap_lines.append("\nCliquez sur <b>✅ Confirmer la livraison</b> pour publier.")
                send_tg_message(
                    chat_id,
                    "\n".join(recap_lines),
                    reply_markup={"keyboard": [[{"text": "✅ Confirmer la livraison"}, {"text": "❌ Annuler"}]], "resize_keyboard": True},
                )
                return

        elif mode == "links":
            parts = [p.strip() for p in text.split("|", 1)]
            if len(parts) == 2:
                if not is_no(parts[0]):
                    set_setting("default_link", parts[0])
                if not is_no(parts[1]):
                    set_setting("default_video", parts[1])
            else:
                if not is_no(text):
                    set_setting("default_video", text.strip())
            admin_wizards.pop(chat_id, None)
            send_tg_message(chat_id, "🔗 <b>Liens enregistrés avec succès</b>.", reply_markup=admin_keyboard())
            return

        elif mode == "natcash":
            parts = [p.strip() for p in text.split("|", 1)]
            if not is_no(parts[0]):
                set_setting("natcash_number", parts[0])
            if len(parts) == 2 and parts[1] and not is_no(parts[1]):
                set_setting("natcash_holder", parts[1])
            admin_wizards.pop(chat_id, None)
            send_tg_message(chat_id, "💳 <b>Informations NatCash mises à jour avec succès</b>.", reply_markup=admin_keyboard())
            return

    if text == "📊 Finances":
        send_tg_message(chat_id, compute_finances_report(), reply_markup=admin_keyboard())
    elif text == "📢 Annonce":
        admin_wizards[chat_id] = {"mode": "announce", "step": "text", "data": {}}
        send_tg_message(chat_id, "📢 <b>Envoyez le texte de la nouvelle annonce</b> :", reply_markup=admin_keyboard())
    elif text == "🎁 Cadeau Pass":
        admin_wizards[chat_id] = {"mode": "gift", "step": "title", "data": {}}
        send_tg_message(chat_id, "🎁 <b>Envoyez le titre du Cadeau Pass</b> (ou répondez <code>non</code>) :", reply_markup=admin_keyboard())
    elif text == "🔗 Lien / Vidéo":
        admin_wizards[chat_id] = {"mode": "links", "step": "pair", "data": {}}
        send_tg_message(
            chat_id,
            "🔗 <b>Envoyez le lien et le lien vidéo</b> séparés par <code>|</code> (ou juste le lien vidéo) :",
            reply_markup=admin_keyboard(),
        )
    elif text == "💬 Support":
        send_tg_message(
            chat_id,
            f"💬 <b>SUPPORT SHADOW PASS</b>\n"
            f"━━━━━━━━━━━━━━━━━━━━\n"
            f"🕒 <b>Heure d'Haïti :</b> <b>{now_haiti_str()}</b>\n"
            f"📞 <b>Contact Telegram :</b> <b>{get_setting('telegram_contact', TELEGRAM_CONTACT)}</b>\n"
            f"💳 <b>NatCash :</b> <code>{get_setting('natcash_number', NATCASH_NUMBER)}</code>\n"
            f"📌 <b>Statut :</b> <b>En ligne</b>",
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
                    f"• <code>{o['order_code']}</code> — <b>{o['customer_name']}</b> — <b>{o['total_htg']} HTG</b> [<i>{o['status']}</i>] — <b>{o['created_at']}</b>"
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

        items = json.loads(order.get("items_json") or "[]")
        is_panel = any("panel" in ((it.get("product_name") or it.get("category") or "")).lower() for it in items)
        durations_txt = ", ".join(it.get("duration", "") for it in items if it.get("duration")) or "Durée achat"

        if is_panel:
            add_user_notification(
                user_id=order["user_id"],
                title=f"✅ Commande approuvée — {order['order_code']}",
                message="Votre commande est réussie, approuvée par l'administrateur, en attente de votre panel.",
            )
            admin_wizards[chat_id] = {
                "mode": "deliver_panel",
                "step": "link",
                "data": {"order_id": order_id, "is_panel": True, "default_duration": durations_txt},
            }
            send_tg_message(
                chat_id,
                f"✅ <b>Commande {order['order_code']} approuvée</b>\n"
                f"👤 <b>Client :</b> <b>{order['customer_name']}</b> — <b>{order['total_htg']} HTG</b>\n"
                "Notification envoyée au client.\n\n"
                "🔗 <b>Envoyez maintenant le lien du Panel</b> :",
            )
        else:
            add_user_notification(
                user_id=order["user_id"],
                title=f"✅ Commande approuvée — {order['order_code']}",
                message="Votre commande est réussie, approuvée par l'administrateur, en attente de votre VPN.",
            )
            admin_wizards[chat_id] = {
                "mode": "deliver_vpn",
                "step": "link",
                "data": {"order_id": order_id, "is_panel": False, "default_duration": durations_txt},
            }
            send_tg_message(
                chat_id,
                f"✅ <b>Commande {order['order_code']} approuvée</b>\n"
                f"👤 <b>Client :</b> <b>{order['customer_name']}</b> — <b>{order['total_htg']} HTG</b>\n"
                "Notification envoyée au client.\n\n"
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
            title=f"❌ Commande refusée — {order['order_code']}",
            message=f"Votre commande a été refusée : {reason}",
        )
        send_tg_message(chat_id, f"❌ <b>Commande</b> <code>{order['order_code']}</code> <b>refusée</b> et client notifié.", reply_markup=admin_keyboard())


def poll_telegram():
    if not TELEGRAM_TOKEN:
        print("[TG POLL] Arrêté : token Telegram manquant.")
        return
    tg_api("deleteWebhook", {"drop_pending_updates": False})
    offset = None
    while True:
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
                            send_tg_message(
                                chat_id,
                                f"Bienvenue sur <b>{APP_NAME}</b> !\n🆔 <b>Votre Chat ID :</b> <code>{chat_id}</code>",
                            )
            else:
                print(f"[TG GETUPDATES] {resp}")
                time.sleep(5)
        except Exception as exc:
            print(f"[TG POLL ERROR] {exc}")
            time.sleep(5)


init_db()
threading.Thread(target=poll_telegram, daemon=True).start()

if __name__ == "__main__":
    port = int(os.environ.get("PORT", 5000))
    app.run(host="0.0.0.0", port=port)

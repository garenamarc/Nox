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
    "VPN VIP Pro Android": {
        "1 jour": {"price": 600, "cost": 350, "category": "vpn_android", "is_panel": 0},
        "7 jours": {"price": 1050, "cost": 650, "category": "vpn_android", "is_panel": 0},
    },
    "VPN Standard iPhone": {
        "1 jour": {"price": 450, "cost": 200, "category": "vpn_iphone", "is_panel": 0},
        "7 jours": {"price": 800, "cost": 500, "category": "vpn_iphone", "is_panel": 0},
    },
    "VPN VIP Pro iPhone": {
        "1 jour": {"price": 650, "cost": 400, "category": "vpn_iphone", "is_panel": 0},
        "7 jours": {"price": 1100, "cost": 700, "category": "vpn_iphone", "is_panel": 0},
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
          <div style="margin-top:12px;">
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
              <div class="item-top"><span style="color:var(--gold);">🎁 <strong>${g.title}</strong></span><span class="brand-sub">⏳ Expire : ${g.expires_at_label}</span></div>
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

# ⚡ Insta-Likez (`armada`)

> **Open-sourced on December 21, 2026** — left TG networking, so instead of letting ~9,000 lines of battle-tested Python collect digital dust, we dropped the whole source. No gatekeeping, no cap. 🫡

![Python](https://img.shields.io/badge/Python-3.10.12-3776AB?style=for-the-badge&logo=python&logoColor=white)
![Pyrogram](https://img.shields.io/badge/Pyrogram-MTProto-2CA5E0?style=for-the-badge&logo=telegram&logoColor=white)
![MongoDB](https://img.shields.io/badge/MongoDB-Motor%20Async-47A248?style=for-the-badge&logo=mongodb&logoColor=white)
![aiohttp](https://img.shields.io/badge/aiohttp-SMM%20API-2C5BB4?style=for-the-badge&logo=aiohttp&logoColor=white)
![License](https://img.shields.io/badge/License-GPL--3.0-blue?style=for-the-badge)
![Status](https://img.shields.io/badge/Dropped-Dec%2021%2C%202026-ff69b4?style=for-the-badge)

**Insta-Likez** is a full-stack, async Telegram reward & SMM-panel automation bot built on the modular **`armada`** plugin runtime. It wraps an external SMM panel API inside a gamified dual-currency Telegram ecosystem — complete with join-request-aware force-sub gating, anti-farming referral tiers, animated dice streaks, atomic giveaway keys, live order reconciliation, a pause/resume broadcast engine, and an Emperor ops dashboard.

Most open-source SMM/referral bots on GitHub are a single 300-line `bot.py` glued together with `sqlite3` and vibes. **This one actually cooks.**

---

## ✨ Why This Hits Different

- **Real async architecture, zero monolith spaghetti**: **~9,400 LOC** cleanly split across **37 Python files** (`database/`, `utils/`, `plugins/`, `resources/`) with deterministic dynamic auto-loading via `armada/__loader__.py`.
- **Money-safe SMM order settlement**: Atomic MongoDB balance deduction (`$gte` guard) *before* calling the provider, plus a **3-branch outcome state machine**:
  1. **Order accepted** → records order, upgrades user tier, posts to proof channel.
  2. **Explicit API rejection** → instant atomic refund.
  3. **Ambiguous network / HTTP failure** → holds order in `VerificationRequired` (no blind double-refund exploits!).
- **Self-healing background sync engine**: Singleton `asyncio` worker polls active orders every 60s via `multiStatus` (with automatic fallback to single `status`), normalizes provider states, sends completion DMs + proof-channel logs, times out stale orders (>8h, exempting large orders), and pings admins when panel balance dips below **₹5**.
- **Join-request-aware Force-Sub gate**: Checks *both* live membership (`get_chat_member`) **and** cached `on_chat_join_request` evidence — crucial for private approval-gated channels. Dynamic MongoDB channel registry + ENV fallback + 24h invite-link cache + 45s prompt anti-spam edits.
- **Anti-sybil referral & retention loop**: Referrals only finalize *post-verification* using atomic `find_one_and_update` claims and unique indexes. Includes welcome bonuses, milestone payouts, Tier 1 → Tier 2 upgrades, and a **daily-bonus farmer gate** (subsequent withdrawals require ≥3 referrals if the user farms daily bonuses).
- **Broadcast System v2 (actually usable at scale)**: Audience segmentation (All / Normal / Active 24h, 7d, 30d / Targeted User), reply-to-message or interactive capture, live preview, persistent MongoDB state, **Pause / Resume / Cancel mid-run** (even waking up every 1s during `FloodWait` sleeps!), throttled status panel updates, and automatic blocked/deactivated user detection.
- **Polished, cohesive UX**: Custom small-caps `⌈ ... ⌋` UI chrome, 15 bundled visual banners, typing/upload action pacing (`pulse_ui`), and `FloodWait`-resilient media/text fallback helpers (`message_safe.py`).

---

## 🏗️ Architecture

```mermaid
flowchart TD
    TG["Telegram (MTProto via Pyrogram + TgCrypto)"] --> LOADER["armada/__loader__.py\nDynamic Loader: resources → database → utils → plugins"]
    LOADER --> GATE["Access Gate & Middleware\naccess_gate.py · force_sub.py · command_cooldown.py · auth.py"]
    GATE --> PLUGINS["Plugins Layer (11 modules)\nstart · navigation · withdraw · orders · gifts\nforce_sub · stats · emperor · broadcast · dashboard · help"]
    PLUGINS --> DB[("MongoDB (Motor Async + PyMongo)\nusers · active_users · referrals · pending_referrals\norders · giveaway_keys · gift_logs · required_channels\njoin_requests · invite_link_cache · user_states\nbroadcast_state · system · prompt_rules")]
    PLUGINS --> PANEL["SMM Panel Client (aiohttp)\nadd · status · multiStatus · services · balance"]
    SYNC["Background Sync Worker (sync.py)\n60s singleton loop · balance alerts · order reconciliation"] --> PANEL
    SYNC --> DB
    SYNC --> PROOFS["Proofs Channel & User DMs"]
```

### Module Layout

```text
Insta-Likez/
├── armada/
│   ├── __init__.py          # Env validation, MongoDB clients, Pyrogram client, startup hook
│   ├── __loader__.py        # Ordered dynamic importer (resources → database → utils → plugins)
│   ├── __main__.py          # Entrypoint: load modules + run bot
│   ├── database/            # 7 async MongoDB repositories (users, referrals, daily_bonus, etc.)
│   ├── plugins/             # 11 Telegram handler modules (user flows + Emperor ops suite)
│   ├── utils/               # 15 shared helpers (panel client, sync worker, force-sub, broadcast, UI)
│   └── resources/
│       ├── images/          # 15 bundled PNG/JPG banners (17 MB)
│       └── texts/others.py  # Shared text templates & milestone constants
├── requirements.txt
├── runtime.txt              # python-3.10.12
└── LICENSE                  # GPL-3.0
```

---

## 🎮 Full Feature Breakdown

### User Features
| Feature | Details |
| --- | --- |
| **Dual-Currency Wallet** | Tracks **❤️ Likes (`hearts`)** and **👀 Views (`eyes`)** independently with Tier 1 / Tier 2 withdrawal thresholds (`50 / 500` first withdrawal → `100 / 1,000` subsequent). |
| **Daily Bonus (`🎲`)** | Sends an animated Telegram dice roll every 24h with a 3.5s suspense pause and jackpot reaction (`🎉`). Rewards scale `1 → 6` (`(1, 25)` up to `(15, 250)`), plus **3 / 7 / 14 / 30-day streak bonuses** (48h grace window). |
| **Referral Program** | Deep-link tracking (`/start <referrer_id>`) finalized only after Force-Sub verification. Base reward: `+10❤️ / +100👀` (Tier 1) → `+15❤️ / +150👀` (Tier 2 after withdrawal milestone). Referred users claim a `+20❤️ / +200👀` starter bonus. |
| **Referral Milestones** | Auto-awarded at **5** (`+25/+500`), **10** (`+75/+1,500`), **25** (`+250/+5,000`), and **50** (`+750/+15,000`) referrals. |
| **Withdrawal Wizard** | Multi-step FSM (`select asset → paste URL → enter qty → review → confirm`). Auto-fetches panel min/max limits (10-min cache), rounds quantities to nearest 50, blocks daily-bonus farmers (<3 referrals on repeat withdrawals), and posts logs to the proof channel. |
| **Orders Tracker (`/orders`)** | Paginated history (10/page) with status counts, IST timestamps, relative age, latest status-history entry, and manual reload. |
| **Giveaway Redeem (`/redeem`)** | Claim single-use `ARMADA-XXXX-XXXX` codes with 7-day expiry and atomic anti-double-spend updates. |
| **Public Stats (`/stats`)** | Community users, referrals, distributed Likes/Views, and total bonus claims. |

### Emperor (Admin) Ops Suite
| Feature | Details |
| --- | --- |
| **Emperor Panel (`/dashboard`)** | Unified inline admin menu for Force-Sub, Broadcasts, Gifts, and Order Inspection. |
| **Force-Sub Manager** | Add (with live admin-rights check) or remove required channels straight from Telegram — no restart or `.env` edit required. Supports `FORCE_SUB_CHANNELS` env fallback. |
| **Broadcast v2 (`/broadcast`)** | Target All / Normal / Active (24h, 7d, 30d) / Single User. Reply-to-message quick mode or interactive input, preview copy, live progress panel (5s throttle), Pause / Resume / Cancel, and blocked-user tracking. |
| **Gifts & Giveaways (`/gift`, `/gifts`)** | Send **Targeted Gifts** (by User ID or `@username`) for Likes, Views, or Both — or mint **Giveaway Keys** capped by `MAX_GIVEAWAY_HEARTS` / `MAX_GIVEAWAY_EYES` with full `gift_logs` auditing. |
| **Targeted Order Lookup** | Inspect any user's paginated order history by `@username` or User ID directly from the admin panel. |
| **Live Bot + Panel Stats** | Split Emperor view showing community metrics, active-user conversion, live SMM panel balance (INR display), configured service rates/min/max, order status breakdown, and **total outstanding user-balance liabilities**. |

---

## ⚔️ How It Stacks Up vs. Other OSS Bots

Here's the honest breakdown against common open-source Telegram bot architectures on GitHub in the SMM / referral / force-sub space:

| Dimension | **Insta-Likez (`armada`)** | Single-file SMM Bots (e.g. `KaranCoder1/smm-view-bot`) | Paid SMM Shop Bots (e.g. `TegroTON/SMMPanel-SMOService`, `awhite0030/smm-shop-bot`) | Pyrogram Force-Sub Bots (e.g. `CodeXBotz/File-Sharing-Bot`, `Unrated-LinkShare-Bot`) | No-Code Templates (e.g. `bots-business/ReferAndEarnBot`) |
| --- | --- | --- | --- | --- | --- |
| **Transport & Stack** | Pyrogram (MTProto) + Motor Async MongoDB + aiohttp | Bot API / single `bot.py` | aiogram 3.x / Python + SQLite or PostgreSQL | Pyrogram/Pyrofork + MongoDB | Hosted JS (`Bots.Business`) |
| **Code Organization** | 36-module dynamic plugin loader (`armada`) | 1 file | Layered / modular | Modular small/medium | Command-script slots |
| **Force-Sub Engine** | Live member + **join-request evidence** + DB manager | Usually missing or 1 static channel | Basic or absent | Strong (dynamic + join-request) | Dynamic, basic member check |
| **Referral Anti-Abuse** | Post-FSub finalize, atomic claim, tiers, milestones, farmer gate | Naive instant credit | Basic reseller/referral | N/A | Basic invite counter |
| **Order Reliability** | Atomic debit + 3-branch error hold + 60s `multiStatus` sync | Fire-and-forget | Good (wallet/commerce focus) | N/A | Manual admin approval |
| **Broadcast Engine** | Segmented + preview + live pause/resume + `FloodWait` safe | Absent or basic loop | Basic loop | Simple sequential broadcast | Platform-dependent |
| **Gifts / Redeem Keys** | Targeted + `ARMADA-XXXX-XXXX` atomic keys + audit logs | Absent | Checks/coupons (some repos) | N/A | Rare |
| **Multi-Currency / Payments** | Dual free currencies (Hearts/Eyes), no payment gateway | Single free balance | Crypto / Stars / fiat checkout | N/A | Single reward currency |

**TL;DR:**
- If you want a **free-to-earn viral growth / referral / SMM reward engine**, Insta-Likez washes 95% of open-source repos on GitHub in depth, UX, and order-settlement safety.
- If you want a **paid e-commerce SMM reseller storefront** (crypto/Stars top-ups, multi-language catalog), an `aiogram 3` + PostgreSQL shop bot (like `awhite0030/smm-shop-bot` or `DeFiTON/telegram-smm-services-bot-urlgo`) is a better starting point.

---

## 🛠️ Setup & Configuration

### Prerequisites
- Python **3.10+** (`runtime.txt` pins `3.10.12`)
- MongoDB instance (Atlas or self-hosted)
- Telegram Bot Token (`@BotFather`) + `API_ID` / `API_HASH` ([my.telegram.org](https://my.telegram.org))
- SMM Panel API endpoint & key *(optional — withdrawals auto-disable cleanly if service IDs are omitted)*

### Install & Run

```bash
git clone https://github.com/DISAPPOINTED-GUY/Insta-Likez.git
cd Insta-Likez
pip install -r requirements.txt
cp .env.example .env
# Edit .env with your credentials (see table below)
python -m armada
```

### Environment Variables

| Variable | Required | Default | Description |
| --- | :---: | --- | --- |
| `EMPERORS` | ✅ | — | Comma-separated Telegram user IDs with full admin access |
| `BOTTOKEN` | ✅ | — | Telegram bot token from `@BotFather` |
| `MONGO_URI` | ✅ | — | MongoDB connection string (`bot_database`) |
| `API_ID` | ✅ | — | Telegram API ID (integer) |
| `API_HASH` | ✅ | — | Telegram API hash |
| `PANEL_URI` | ➖ | `None` | Standard SMM panel v2 API URL |
| `PANEL_API_KEY` | ➖ | `None` | SMM panel API key |
| `LIKES_SERVICE_ID` | ➖ | `None` | Panel service ID for Likes *(disables withdrawals if missing)* |
| `VIEWS_SERVICE_ID` | ➖ | `None` | Panel service ID for Views *(disables withdrawals if missing)* |
| `PROOFS_CHANNEL_ID` | ➖ | `None` | Channel ID/username for order logs & proof button |
| `PROOFS_CHANNEL_URL` / `WITHDRAWAL_PROOFS_URL` / `PROOFS_URL` | ➖ | `""` | Fallback proof channel URL aliases |
| `FORCE_SUB_CHANNELS` | ➖ | `""` | Comma-separated channel IDs (fallback when DB list is empty) |
| `MAX_GIVEAWAY_HEARTS` | ➖ | `100000` | Safety cap per targeted gift / giveaway key (Likes) |
| `MAX_GIVEAWAY_EYES` | ➖ | `1000000` | Safety cap per targeted gift / giveaway key (Views) |
| `USD_TO_INR_RATE` | ➖ | `83.0` | Conversion multiplier when the SMM panel reports USD balance |

---

## 🛡️ Hardened & Patched

Before calling it a wrap on the open-source drop, we actually squashed the spicy bugs across the codebase:

- **TLS & HTTP client safety (`armada/utils/panel_client.py`)**: Enabled proper TLS verification (removed `ssl=False`), switched to a reusable event-loop-aware `aiohttp.ClientSession` with a 30s timeout, and replaced the ancient IE 5.01 User-Agent.
- **Double-tap withdrawal lock (`armada/plugins/withdraw.py`)**: Confirm and Cancel now atomically claim `confirming_withdraw` (`confirming_withdraw → processing_withdraw`) via MongoDB `find_one_and_update` / `find_one_and_delete` so spamming Confirm can't fire duplicate panel orders.
- **Strict Instagram URL validation & HTML escaping (`withdraw.py`, `sync.py`, `orders.py`, `emperor.py`)**: `URL_REGEX` now allows Instagram post/reel/tv/share URLs only (no `localhost` or raw IPs), and external errors/links/names are HTML-escaped cleanly.
- **Atomic daily bonus & referral milestones (`daily_bonus.py`, `referrals.py`)**: Daily bonus cooldown is now enforced atomically inside MongoDB (supporting both legacy `datetime` and `int` timestamps), `_BONUS_LOCKS` refcounts and evicts idle locks, and milestone awards use `$nin` + `$addToSet`.
- **Crypto-safe giveaway keys (`gifts.py`)**: Switched `ARMADA-XXXX-XXXX` generation from `random.choices` to `secrets.choice` and removed a duplicate callback answer.
- **Performance & index hygiene (`message_safe.py`, `forcesub_channels.py`, `broadcast_helper.py`, `broadcast.py`, `__init__.py`)**:
  - Added mtime-aware Telegram `file_id` caching for all 15 local banners (with auto-eviction and disk re-upload fallback).
  - Guarded `create_index` calls in `forcesub_channels.py` behind module flags and initialized missing `users` / `orders` / `active_users` / `user_states` indexes on startup.
  - Batched `record_broadcast_outcomes` writes (10x fewer MongoDB writes) and throttled `update_broadcast_progress` to 5s.
  - Resets stale `broadcast_state.running = True` on boot (and on outer task crashes).
- **Bug fixes & clean copy (`emperor.py`, `start.py`, `stats.py`, `stats_helper.py`, `sync.py`, `others.py`)**:
  - Fixed missing `return` after `continue_propagation()` in `emperor.py` and excluded slash commands from stateful text handlers.
  - Registered the missing `cooldown:refresh` callback handler in `start.py`.
  - Fixed `conversion_rate` (`active_users / total_users_count * 100`), added configurable `USD_TO_INR_RATE`, preserved non-USD/INR panel currency labels, fixed Unicode button typos, and updated `others.py` `/help` copy from legacy Markdown to valid Insta-Likez HTML.
  - Restricted `.env` loading in `armada/__init__.py` to the project root with `override=False`.

### Roadmap / Good First PRs
- Swap unmaintained `pyrogram` for **[Kurigram](https://github.com/KurimuzonAkuma/kurigram)** (active drop-in MTProto fork; note Pyrofork was archived in Sept 2026) and pin versions in `requirements.txt`.
- Move `command_cooldown.py` from in-memory state to Redis/MongoDB for multi-replica deployments.
- Add controlled concurrency (`asyncio.Semaphore`) to `broadcast_helper.py` for ultra-large userbases.

---

## 📜 License & Credits

- Built by **[Rishisuperyo](https://t.me/Rishi_Legit)** (`DISAPPOINTED-GUY`).
- Open-sourced on **December 21, 2026** under the **[GNU GPL v3.0](LICENSE)** license.

> *Use responsibly, fork freely, star if this saved your weekend.* ⭐

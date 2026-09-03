# Freeloader-bot

Telegram bot for downloading premium assets from **Envato Elements** and
**Freepik / Magnific**. Users send a link; the bot fetches the file automatically
through the [Downora](https://downora.app) API and delivers it. Falls back to
manual admin fulfilment when no Downora credential is configured.

## Features

- Automatic download via Downora — two auth modes:
  - `DOWNORA_API_KEY` — official paid API (`api.downora.app`)
  - `DOWNORA_SESSION_TOKEN` — free web session JWT (`api-v2.downora.app`), ~3 day lifetime
- Credit system (welcome bonus, per-download cost, card / crypto top-up with admin review)
- **Admin panel** — admins download for free (unlimited); runtime settings without redeploy:
  - `/token` — swap the Downora session token in one command (auto-reminds 48/24/6 h before expiry)
  - `/setcard` `/addcard` `/delcard` `/cards` — card details
  - `/setwallet` `/setnetwork` `/setrate` — TON wallet, network label, exchange rates
  - `/config` — show current settings
  - `/stats` `/addbalance` `/setbalance` `/checkbalance` `/post`
- Magnific `premium-video` links are rejected (images / graphics only)
- Multi-language: Uzbek, Russian, English
- SQLite storage, APScheduler SLA reminders

## Setup

```bash
python -m venv .venv
.venv/bin/pip install -r requirements.txt
cp .env.example .env      # then fill in the values
.venv/bin/python main.py
```

Requires **Python 3.11+**.

## Configuration

All secrets live in `.env` (git-ignored). See `.env.example` for every key.
Runtime values (Downora token, card, wallet, rates) can also be changed live
through the admin bot commands above — they are stored in `bot.db` and survive
restarts, overriding the `.env` defaults.

## Deploy

`deploy.py` uploads the project over SSH/SFTP and (re)starts a systemd service.
Server credentials come from `.env` (`DEPLOY_HOST`, `DEPLOY_PORT`, `DEPLOY_USER`,
`DEPLOY_PASSWORD`, `DEPLOY_REMOTE_DIR`):

```bash
.venv/bin/python deploy.py
```

## Tests

```bash
.venv/bin/python test_acceptance.py
```

Full documentation (Uzbek): [`QOLLANMA.txt`](QOLLANMA.txt).

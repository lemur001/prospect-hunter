# Prospect Hunter

Find local service businesses for any trade in any place (deck builders, fence contractors, dentists, lawyers...),
collect facts on every one (website, reviews, agency, lead-gen or real, weak spots), then filter and track outreach in a
local web app.

Nothing is charged until you press Run: every search and paid check shows its cost first. How it works:
[docs/HOW_IT_WORKS.md](docs/HOW_IT_WORKS.md).

## What you need

- Python 3.11+ and [`uv`](https://docs.astral.sh/uv/) (`curl -LsSf https://astral.sh/uv/install.sh | sh`)
- A [DataForSEO](https://dataforseo.com) account (Google Maps listings, reviews, profile posts, ads). Required.
- An [Apify](https://apify.com) token (state business records, to tell lead-gen listings from real businesses). Optional.
- A [MillionVerifier](https://millionverifier.com) key (email checks). Optional.

## Setup (5 minutes)

```bash
git clone https://github.com/lemur001/prospect-hunter.git
cd prospect-hunter
python3 -m unittest discover tests        # should say OK (some skip until your DataForSEO key is in)

# 1. App password (the app always asks for a login)
mkdir -p ~/.config/prospect-hunter
echo "password: pick-a-long-password" > ~/.config/prospect-hunter/app-login
chmod 600 ~/.config/prospect-hunter/app-login

# 2. Start it
python3 -m prospect_hunter.server
```

Open http://127.0.0.1:8787, log in as `admin` with your password, go to **Settings** and paste your API keys.
Keys are saved in `~/.config/prospect-hunter/keys.json` (only you can read it) and never shown again in full.

### Optional: your own address, port or username

Create `config.local.json` in the project folder (it is git-ignored, and anything in it overrides `config.json`):

```json
{"server": {"bind": "192.168.1.50", "port": 8787, "user": "admin"}}
```

Use your computer's LAN address to reach the app from other devices on your network. Binding to every interface
(`0.0.0.0`) is refused on purpose: don't put this app on the open internet.

### Optional: run it in the background (Linux)

```bash
cp deploy/prospect-hunter.service ~/.config/systemd/user/
# edit WorkingDirectory if the project is not at ~/prospect-hunter
systemctl --user daemon-reload && systemctl --user enable --now prospect-hunter
```

## Your data

Searches go in `runs/`, outreach tracking and paid-check results in `records/`, and lookups in `cache/`. All three are
git-ignored and stay on your machine. Copy them along if you move computers, so you don't pay for the same data twice.

## Command line

```bash
python3 -m prospect_hunter run '<json>'   # input schema: tool.json
```

Trade profiles live in `niches/<trade>.json`; a new trade gets a draft profile from Google's category list.

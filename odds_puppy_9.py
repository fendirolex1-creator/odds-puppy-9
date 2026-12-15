"""
Odds Puppy 9 - kontrollfunktion for FIFA/eSoccer Battle (8-minuters matcher)
- Listar sporter, turneringar och matcher som hittas i OddsPapi
- Visar vilka bokmakare som har odds, och om Pinnacle eller Betfair finns med
- Skickar en sammanfattning till Telegram. Ändrar inget annat.
"""

import json
import os
import re
import time
import urllib.parse
import urllib.request
import urllib.error

API_KEY = os.environ.get("ODDSPAPI_KEY", "")
TG_TOKEN = os.environ.get("TELEGRAM_TOKEN", "")
TG_CHAT = os.environ.get("TELEGRAM_CHAT_ID", "")

# v4 = gamla nyckeln (samma som value-bot), v5 = nya nyckeln
API_VERSION = os.environ.get("API_VERSION", "v4")
if API_VERSION == "v5":
    BASE = "https://v5.oddspapi.io/en"
else:
    BASE = "https://api.oddspapi.io/v4"
# Ord vi letar efter i sport-, turnerings- och matchnamn
KEYWORDS = re.compile(r"fifa|e-?soccer|esoccer|ea sports|battle", re.I)
REFERENCE_BOOKS = ("pinnacle", "betfair")


class ApiError(Exception):
    pass


def http_get(path, params=None):
    params = dict(params or {})
    headers = {"User-Agent": "odds-puppy-9/1.0"}
    if API_VERSION == "v5":
        headers["X-API-Key"] = API_KEY
    else:
        params["apiKey"] = API_KEY
    url = f"{BASE}{path}?{urllib.parse.urlencode(params)}"
    req = urllib.request.Request(url, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return json.loads(r.read().decode())
    except urllib.error.HTTPError as e:
        body = e.read().decode(errors="replace")[:300]
        raise ApiError(f"HTTP {e.code} on {path}: {body}")
    finally:
        time.sleep(1.5)  # API cooldown


def as_list(data):
    if isinstance(data, dict):
        for key in ("data", "items", "results"):
            if isinstance(data.get(key), list):
                return data[key]
        return [data]
    return data if isinstance(data, list) else []


def name_of(item):
    for key in ("sportName", "tournamentName", "name", "slug", "title"):
        if isinstance(item, dict) and item.get(key):
            return str(item[key])
    return ""


def send_telegram(text):
    url = f"https://api.telegram.org/bot{TG_TOKEN}/sendMessage"
    data = urllib.parse.urlencode(
        {"chat_id": TG_CHAT, "text": text[:3900], "disable_web_page_preview": "true"}
    ).encode()
    urllib.request.urlopen(urllib.request.Request(url, data=data), timeout=30)


def main():
    lines = ["🧪 Odds Puppy 9 – FIFA/eSoccer-test"]

    # 1. Sporter: hitta de som matchar FIFA/eSoccer
    try:
        sports = as_list(http_get("/sports"))
        hits = [s for s in sports if KEYWORDS.search(name_of(s))]
        lines.append(f"Sporter totalt: {len(sports)}. Träffar på FIFA/eSoccer: {len(hits)}")
        for s in hits[:5]:
            lines.append(f"• {name_of(s)} (id {s.get('sportId', s.get('id', '?'))})")
    except ApiError as e:
        lines.append(f"❌ /sports: {e}")
        send_telegram("\n".join(lines))
        raise SystemExit(1)

    if not hits:
        lines.append("⚠️ Hittade ingen FIFA/eSoccer-sport. Då finns den troligen inte i OddsPapi.")
        send_telegram("\n".join(lines))
        return

    # 2. Turneringar och matcher för varje träff
    for s in hits[:3]:
        sid = s.get("sportId", s.get("id"))
        try:
            tours = [t for t in as_list(http_get("/tournaments", {"sportId": sid}))
                     if KEYWORDS.search(name_of(t))]
            lines.append(f"Turneringar ({name_of(s)}): {len(tours)} som matchar")
            for t in tours[:3]:
                lines.append(f"  – {name_of(t)} (id {t.get('tournamentId', t.get('id', '?'))})")
        except ApiError as e:
            lines.append(f"❌ /tournaments: {e}")
            continue

        try:
            fixtures = as_list(http_get("/fixtures", {"sportId": sid}))
            lines.append(f"Matcher hittade: {len(fixtures)}")
        except ApiError as e:
            lines.append(f"❌ /fixtures: {e}")
            continue

        # 3. Vilka bokmakare har odds för de första matcherna
        books_seen = set()
        for fx in fixtures[:3]:
            fid = fx.get("fixtureId", fx.get("id"))
            if not fid:
                continue
            try:
                odds = http_get("/fixtures/odds", {"fixtureId": fid})
                if isinstance(odds, dict):
                    books_seen.update(str(k).lower() for k in odds.get("bookmakerOdds", {}).keys())
            except ApiError as e:
                lines.append(f"❌ /odds för {fid}: {e}")
        ref = sorted(b for b in books_seen if b.startswith(REFERENCE_BOOKS))
        lines.append(f"Bokmakare med odds (första 3 matcherna): {', '.join(sorted(books_seen)) or 'inga'}")
        lines.append(f"Referens (Pinnacle/Betfair): {', '.join(ref) if ref else 'INGEN – behöver annan källa'}")

    send_telegram("\n".join(lines))


if __name__ == "__main__":
    main()

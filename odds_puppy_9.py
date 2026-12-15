"""
Odds Puppy 9 - eSoccer Battle (8-10 min matcher) i OddsPapi
- Hittar eSports Battle-turneringen (id 38797, sport eSoccer id 54)
- Tar med matcher som startar inom de närmaste 30 minuterna
- Skickar odds per bokmakare till Telegram
- Ingen value-beräkning än
"""

import json
import os
import time
import urllib.parse
import urllib.request
import urllib.error
from datetime import datetime, timedelta, timezone

API_KEY = os.environ.get("ODDSPAPI_KEY", "")
TG_TOKEN = os.environ.get("TELEGRAM_TOKEN", "")
TG_CHAT = os.environ.get("TELEGRAM_CHAT_ID", "")

# v4 = gamla nyckeln (samma som value-bot), v5 = nya nyckeln
API_VERSION = os.environ.get("API_VERSION", "v4")
if API_VERSION == "v5":
    BASE = "https://v5.oddspapi.io/en"
else:
    BASE = "https://api.oddspapi.io/v4"

ESOCCER_SPORT_ID = 54
ESOCCER_TOURNAMENT_IDS = [38797]   # eSports Battle
WINDOW_MIN = 30                    # visa matcher som startar inom 30 min
TEST_WINDOW_DAYS = 3               # TILLFÄLLIGT för test: visa matcher inom 3 dagar
USE_TEST_WINDOW = True             # sätt till False när testet är klart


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
        for key in ("data", "items", "results", "fixtures"):
            if isinstance(data.get(key), list):
                return data[key]
        return [data]
    return data if isinstance(data, list) else []


def parse_time(value):
    """Tolkar starttid från API:t (ISO-text eller epoch i sekunder/millisekunder)."""
    if value is None:
        return None
    try:
        if isinstance(value, (int, float)):
            ts = value / 1000 if value > 1e11 else value
            return datetime.fromtimestamp(ts, tz=timezone.utc)
        text = str(value).replace("Z", "+00:00")
        dt = datetime.fromisoformat(text)
        return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
    except (ValueError, OSError):
        return None


def start_of(fx):
    for key in ("startTime", "startDate", "date", "startsAt", "start"):
        if key in fx:
            return parse_time(fx[key])
    return None


def send_telegram(text):
    url = f"https://api.telegram.org/bot{TG_TOKEN}/sendMessage"
    data = urllib.parse.urlencode(
        {"chat_id": TG_CHAT, "text": text[:3900], "disable_web_page_preview": "true"}
    ).encode()
    urllib.request.urlopen(urllib.request.Request(url, data=data), timeout=30)


def outcome_prices(bookmaker_entry):
    """Plockar ut 1X2-priser (market 101) om de finns, annars det som finns."""
    try:
        outs = bookmaker_entry["markets"]["101"]["outcomes"]
        prices = []
        for oid, label in (("101", "1"), ("102", "X"), ("103", "2")):
            p = outs[oid]["players"]["0"]["price"]
            prices.append(f"{label}={float(p):.2f}")
        return " ".join(prices)
    except (KeyError, TypeError, ValueError):
        return "odds finns men format okänt"


def main():
    now = datetime.now(timezone.utc)
    if USE_TEST_WINDOW:
        soon = now + timedelta(days=TEST_WINDOW_DAYS)
        label = f"inom {TEST_WINDOW_DAYS} dagar (TEST)"
    else:
        soon = now + timedelta(minutes=WINDOW_MIN)
        label = f"som startar inom {WINDOW_MIN} min"
    lines = [f"🎮 eSports Battle – matcher {label}"]

    # 1. Matcher i fönstret (API:t kräver from/to, max 10 dagar)
    try:
        fixtures = []
        for tid in ESOCCER_TOURNAMENT_IDS:
            data = http_get("/fixtures", {
                "sportId": ESOCCER_SPORT_ID,
                "tournamentId": tid,
                "from": now.strftime("%Y-%m-%dT%H:%M:%SZ"),
                "to": soon.strftime("%Y-%m-%dT%H:%M:%SZ"),
            })
            fixtures += as_list(data)
    except ApiError as e:
        # 404 FIXTURE_NOT_FOUND betyder bara att inga matcher finns i fönstret
        if "FIXTURE_NOT_FOUND" not in str(e):
            lines.append(f"❌ /fixtures: {e}")
            send_telegram("\n".join(lines))
            raise SystemExit(1)
        fixtures = []

    # 2. Bara matcher som startar inom fönstret
    upcoming = []
    for fx in fixtures:
        start = start_of(fx)
        if start and now <= start <= soon:
            upcoming.append((start, fx))
    upcoming.sort(key=lambda x: x[0])

    if not fixtures:
        lines.append("Inga matcher hittades de närmaste 2 dagarna.")
        send_telegram("\n".join(lines))
        return
    if not upcoming:
        lines.append(f"Inga matcher startar inom {WINDOW_MIN} min just nu. ({len(fixtures)} matcher i listan)")
        send_telegram("\n".join(lines))
        return

    # 3. Odds per match
    for start, fx in upcoming:
        fid = fx.get("fixtureId", fx.get("id"))
        name = fx.get("name") or f"{fx.get('participant1Name', '?')} vs {fx.get('participant2Name', '?')}"
        local = start.astimezone().strftime("%H:%M")
        lines.append(f"\n⚽ {name}\n🕒 startar {local}")
        try:
            odds = http_get("/fixtures/odds" if API_VERSION == "v5" else "/odds", {"fixtureId": fid})
            books = odds.get("bookmakerOdds", {}) if isinstance(odds, dict) else {}
            if not books:
                lines.append("Inga odds hittades för matchen.")
            for slug in sorted(books):
                lines.append(f"• {slug}: {outcome_prices(books[slug])}")
        except ApiError as e:
            lines.append(f"❌ odds: {e}")

    send_telegram("\n".join(lines))


if __name__ == "__main__":
    main()

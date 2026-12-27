"""Prueft neue Releases der Kuenstler aus kuenstler.json und schickt Nachrichten ueber einen Telegram-Bot."""
import json, os, re, sys, time, urllib.error, urllib.parse, urllib.request
from datetime import date, datetime, time as dtime, timedelta
from zoneinfo import ZoneInfo

API = os.environ.get("DEEZER_API", "https://api.deezer.com")
TG = os.environ.get("TELEGRAM_API", "https://api.telegram.org")
TOKEN = os.environ.get("TELEGRAM_TOKEN", "").strip()
CHAT = os.environ.get("TELEGRAM_CHAT", "").strip()
ZONE = ZoneInfo("Europe/Berlin")
JETZT = (datetime.fromisoformat(os.environ["TEST_JETZT"]) if os.environ.get("TEST_JETZT")
         else datetime.now(ZONE)).astimezone(ZONE)
HEUTE = JETZT.date()
MELDEN_TAGE = 30     # aeltere Neueintraege sind meist nur Re-Uploads
ZEIGEN_TAGE = 365
ZEITEN = ["00:05", "18:00"]
ART = {"album": "Album", "single": "Single", "ep": "EP", "compile": "Compilation"}


def lade(pfad, leer):
    try:
        with open(pfad, encoding="utf-8") as f:
            return json.load(f)
    except FileNotFoundError:
        return leer


def speichere(pfad, daten):
    with open(pfad, "w", encoding="utf-8") as f:
        json.dump(daten, f, ensure_ascii=False, indent=1)
        f.write("\n")


def hole(url):
    for versuch in range(3):
        try:
            with urllib.request.urlopen(url, timeout=25) as r:
                d = json.load(r)
            if "error" in d:
                raise RuntimeError(d["error"])
            return d
        except Exception:
            if versuch == 2:
                raise
            time.sleep(6 * (versuch + 1))


def finde_id(name):
    d = hole(f"{API}/search/artist?limit=50&q={urllib.parse.quote(name)}")
    treffer = [a for a in d["data"] if a["name"].casefold() == name.casefold()]
    if not treffer:
        raise RuntimeError("kein genauer Treffer")
    a = max(treffer, key=lambda x: x.get("nb_fan", 0))
    return a["id"], a["name"]


def alben(kid):
    url, alle = f"{API}/artist/{kid}/albums?limit=100", []
    while url and len(alle) < 1000:
        d = hole(url)
        alle += d["data"]
        url = d.get("next")
    return alle


def tag(a):
    try:
        return date.fromisoformat(a.get("release_date") or "")
    except ValueError:
        return None


def telegram(methode, daten):
    req = urllib.request.Request(f"{TG}/bot{TOKEN}/{methode}", json.dumps(daten).encode(),
                                 {"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=25) as r:
        return json.load(r)["result"]


def push(r):
    if not (TOKEN and CHAT):
        return
    text = f"Neu von {' & '.join(r['kuenstler'])}\n{r['titel']} ({r['art']})"
    knopf = {"inline_keyboard": [[{"text": "In Spotify öffnen", "url": r["spotify"]}]]}
    if r["cover"]:
        try:
            telegram("sendPhoto", {"chat_id": CHAT, "photo": r["cover"],
                                   "caption": text[:1000], "reply_markup": knopf})
            return
        except urllib.error.HTTPError:
            pass        # Cover nicht ladbar, dann eben nur Text
    telegram("sendMessage", {"chat_id": CHAT, "text": text[:4000], "reply_markup": knopf})


def koppeln():
    """Antwortet jedem, der dem Bot geschrieben hat, mit seiner eigenen Chat-Nummer."""
    w = telegram("getWebhookInfo", {})
    print(f"Webhook aktiv: {bool(w.get('url'))}, wartend: {w.get('pending_update_count')}")
    updates = telegram("getUpdates", {"timeout": 20, "offset": -10, "allowed_updates": ["message"]})
    print(f"{len(updates)} Eingang")
    chats = {u["message"]["chat"]["id"] for u in updates
             if u.get("message", {}).get("chat", {}).get("type") == "private"}
    for c in chats:
        telegram("sendMessage", {"chat_id": c, "text": str(c)})
        telegram("sendMessage", {"chat_id": c, "text":
                 "Das ist deine Chat-Nummer. Trag sie bei GitHub als Secret TELEGRAM_CHAT ein."})
    print(f"Kopplung: {len(chats)} Chat(s) beantwortet")
    if not chats:
        sys.exit("Noch keine Nachricht an den Bot gefunden")


def auftraege(liste, zeiten):
    """Wendet alle offenen Issues des Besitzers an, die aelteste zuerst."""
    for i in sorted(lade(os.environ.get("ISSUES_DATEI", ""), []), key=lambda x: x["number"]):
        titel = i["title"].strip()
        if m := re.fullmatch(r"(\+|-) (.{1,100}) \[(\d{1,15})\]", titel):
            kid = int(m[3])
            liste = [k for k in liste if k["id"] != kid]
            if m[1] == "+":
                liste.append({"id": kid, "name": m[2]})
        elif m := re.fullmatch(r"Uhrzeit (\+|-) ((?:[01]\d|2[0-3]):[0-5]\d)", titel):
            neu = set(zeiten) - {m[2]} if m[1] == "-" else set(zeiten) | {m[2]}
            if neu and len(neu) <= 24:      # die letzte Uhrzeit bleibt stehen
                zeiten = sorted(neu)
    return liste, zeiten


def faellig():
    """Ist seit der letzten Pruefung eine der eingestellten Uhrzeiten vergangen?"""
    stand = lade("releases.json", {}).get("stand")
    if not stand:
        return True
    letzte = datetime.fromisoformat(stand)
    for z in lade("zeiten.json", ZEITEN):
        h, m = map(int, z.split(":"))
        for tage in (0, 1):
            t = datetime.combine(HEUTE - timedelta(days=tage), dtime(h, m), JETZT.tzinfo)
            if letzte < t <= JETZT:
                return True
    return False


def main():
    liste, zeiten = auftraege(lade("kuenstler.json", []), lade("zeiten.json", ZEITEN))
    alt = lade("releases.json", {})
    bekannt_alt = alt.get("bekannt", {})
    bekannt, gefunden, neu, fehler = {}, {}, [], []

    for k in liste:
        try:
            if not k.get("id"):
                k["id"], k["name"] = finde_id(k["name"])
            eigene = alben(k["id"])
        except Exception as e:
            print(f"FEHLER {k['name']}: {e}")
            fehler.append(k["name"])
            if k.get("id") and str(k["id"]) in bekannt_alt:
                bekannt[str(k["id"])] = bekannt_alt[str(k["id"])]
            for r in alt.get("releases", []):
                if k.get("id") in r["kuenstler_ids"]:
                    gefunden.setdefault(r["id"], r)
            continue
        schl = str(k["id"])
        erster_lauf = schl not in bekannt_alt
        vorher = set(bekannt_alt.get(schl, []))
        # Ein leeres Ergebnis nie als "alles weg" werten, sonst kaeme spaeter alles als neu
        erschienen = [a for a in eigene if tag(a) and tag(a) <= HEUTE]
        bekannt[schl] = sorted(vorher | {a["id"] for a in erschienen})
        erschienen.sort(key=tag, reverse=True)
        gesehen = set()
        for i, a in enumerate(erschienen):
            doppelt = (a["title"].casefold(), a["release_date"])
            if doppelt in gesehen:      # Explicit- und Clean-Version
                continue
            gesehen.add(doppelt)
            alter = (HEUTE - tag(a)).days
            if alter > ZEIGEN_TAGE and i > 0:
                continue
            r = gefunden.get(a["id"])
            if r:
                if k["id"] not in r["kuenstler_ids"]:
                    r["kuenstler"].append(k["name"])
                    r["kuenstler_ids"].append(k["id"])
            else:
                such = urllib.parse.quote(f"{k['name']} {a['title']}", safe="")
                r = gefunden[a["id"]] = {
                    "id": a["id"], "titel": a["title"], "kuenstler": [k["name"]],
                    "kuenstler_ids": [k["id"]], "datum": a["release_date"],
                    "art": ART.get(a.get("record_type"), "Release"),
                    "cover": a.get("cover_medium") or "",
                    "spotify": f"https://open.spotify.com/search/{such}"}
            if not erster_lauf and a["id"] not in vorher and alter <= MELDEN_TAGE and r not in neu:
                neu.append(r)
        print(f"{k['name']}: {len(eigene)} Releases")
        time.sleep(0.3)

    push_fehler = 0
    for r in neu:
        try:
            push(r)
            print("NEU:", r["kuenstler"], r["titel"])
        except Exception as e:
            push_fehler += 1
            print("Push fehlgeschlagen, naechster Lauf versucht es erneut:", e)
            for kid in r["kuenstler_ids"]:
                if str(kid) in bekannt:
                    bekannt[str(kid)] = [x for x in bekannt[str(kid)] if x != r["id"]]

    speichere("kuenstler.json", liste)
    speichere("zeiten.json", zeiten)
    speichere("releases.json", {
        "stand": JETZT.isoformat(timespec="minutes"), "fehler": fehler,
        "releases": sorted(gefunden.values(), key=lambda r: r["datum"], reverse=True),
        "bekannt": bekannt})
    if os.environ.get("TEST_PUSH") == "true":
        if not TOKEN:
            sys.exit("TELEGRAM_TOKEN fehlt unter Settings > Secrets and variables > Actions")
        if not CHAT:
            return koppeln()
        probe = max(gefunden.values(), key=lambda r: r["datum"], default=None)
        if probe:
            push({**probe, "art": f"{probe['art']}, Testnachricht"})
            print("Testnachricht verschickt")
    if liste and len(fehler) == len(liste) or push_fehler:
        # Speichern passiert trotzdem, GitHub meldet den Fehler per Mail
        open(os.environ.get("FEHLER_DATEI", "/tmp/fehler"), "w").write("1")


if "--faellig" in sys.argv:
    print("ja" if faellig() else "nein")
else:
    main()

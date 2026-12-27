"""Prueft neue Releases der Kuenstler aus kuenstler.json und schickt Nachrichten ueber einen Telegram-Bot."""
import json, os, re, sys, time, urllib.error, urllib.parse, urllib.request
from datetime import date, datetime, time as dtime, timedelta
from zoneinfo import ZoneInfo

API = os.environ.get("DEEZER_API", "https://api.deezer.com")
APPLE = os.environ.get("APPLE_API", "https://itunes.apple.com")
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


def alben_apple(kid):
    """Wie alben(), aber aus Apples Katalog. Fuer Namen, die Deezer vermischt."""
    d = hole(f"{APPLE}/lookup?id={kid}&entity=album&country=DE&limit=200&sort=recent")["results"]
    if not d:
        raise RuntimeError("Apple kennt die Nummer nicht")
    alle = []
    for a in d:
        if a.get("wrapperType") != "collection":
            continue
        titel, art = a["collectionName"], "album"
        for ende, typ in ((" - Single", "single"), (" - EP", "ep")):
            if titel.endswith(ende):
                titel, art = titel[:-len(ende)], typ
        alle.append({"id": f"a{a['collectionId']}", "title": titel, "record_type": art,
                     "release_date": a.get("releaseDate", "")[:10],
                     "cover_medium": a.get("artworkUrl100", "").replace("100x100", "500x500")})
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


BESITZER, _, REPO = os.environ.get("GITHUB_REPOSITORY", "").partition("/")
SEITE = f"https://{BESITZER.lower()}.github.io/{REPO}/" if REPO else ""
BEFEHLE = [
    ("seite", "Deine Seite öffnen"),
    ("songs", "Die neuesten Songs anzeigen"),
    ("liste", "Deine Künstler und Uhrzeiten anzeigen"),
    ("neu", "Künstler hinzufügen, z. B. /neu Pashanim"),
    ("weg", "Künstler entfernen, z. B. /weg Pashanim"),
    ("zeit", "Uhrzeit hinzufügen, z. B. /zeit 14:30"),
    ("zeitweg", "Uhrzeit entfernen, z. B. /zeitweg 14:30"),
    ("pruefen", "Jetzt sofort nach neuen Songs suchen"),
    ("help", "Alle Befehle anzeigen"),
]


def einrichten():
    """Befehlsliste und Menue-Knopf in Telegram. Beides klappt dort sofort, ohne Wartezeit."""
    telegram("setMyCommands", {"commands": [{"command": b, "description": t} for b, t in BEFEHLE]})
    if SEITE and CHAT:
        telegram("setChatMenuButton", {"chat_id": int(CHAT), "menu_button": {
            "type": "web_app", "text": "Seite", "web_app": {"url": SEITE}}})


def zahl(n):
    return f"{n:,}".replace(",", ".")


def sage(text, **mehr):
    telegram("sendMessage", {"chat_id": CHAT, "text": text[:4000],
                             "link_preview_options": {"is_disabled": True}, **mehr})


def kuenstler_neu(arg, liste):
    m = re.search(r"deezer\.com/(?:\w+/)?artist/(\d{1,15})", arg) or re.fullmatch(r"id:(\d{1,15})", arg)
    andere = []
    if m:
        try:
            a = hole(f"{API}/artist/{m[1]}")
        except RuntimeError:
            return sage("Diesen Künstler gibt es bei Deezer nicht.")
    else:
        treffer = hole(f"{API}/search/artist?limit=25&q={urllib.parse.quote(arg)}")["data"]
        genau = sorted((t for t in treffer if t["name"].casefold() == arg.casefold()),
                       key=lambda t: -t.get("nb_fan", 0))
        if not genau:
            if not treffer:
                return sage(f"Zu „{arg}“ habe ich niemanden gefunden.")
            return sage(f"„{arg}“ gibt es nicht genau so. Meinst du:\n\n" + "\n".join(
                f"{t['name']} ({zahl(t.get('nb_fan', 0))} Fans)\n/neu_{t['id']}" for t in treffer[:5]))
        a, andere = genau[0], genau[1:4]
    if any(k.get("id") == a["id"] for k in liste):
        return sage(f"{a['name']} ist schon auf deiner Liste.")
    liste.append({"id": a["id"], "name": a["name"]})
    text = f"{a['name']} ist jetzt dabei ({zahl(a.get('nb_fan', 0))} Fans).\nFalsch? /weg_{a['id']}"
    if andere:
        text += "\n\nAndere mit dem Namen:\n" + "\n".join(
            f"{zahl(t.get('nb_fan', 0))} Fans: /neu_{t['id']}" for t in andere)
    try:
        telegram("sendPhoto", {"chat_id": CHAT, "photo": a["picture_medium"], "caption": text})
    except (KeyError, urllib.error.HTTPError):
        sage(text)


def befehl(text, liste, zeiten):
    """Fuehrt einen Befehl aus, gibt True zurueck, wenn danach gesucht werden soll."""
    wort, _, arg = text.strip().partition(" ")
    wort, arg = wort.casefold().split("@")[0], arg.strip()[:100]
    if m := re.fullmatch(r"/(neu|weg)_(\d{1,15})", wort):
        wort, arg = "/" + m[1], "id:" + m[2]
    if wort == "/seite":
        sage(f"Hier ist deine Seite:\n{SEITE}", reply_markup={"inline_keyboard": [
            [{"text": "Seite öffnen", "url": SEITE}]]})
    elif wort == "/songs":
        r = lade("releases.json", {}).get("releases", [])[:10]
        sage("Die neuesten Songs:\n\n" + "\n".join(
            f"{date.fromisoformat(x['datum']):%d.%m.} {', '.join(x['kuenstler'])}: {x['titel']}" for x in r)
            if r else "Noch keine Songs gefunden.")
    elif wort == "/liste":
        sage("Deine Künstler:\n" + "\n".join(f"{k['name']}  /weg_{k['id']}" for k in liste)
             + "\n\nGeprüft wird um: " + ", ".join(zeiten))
    elif wort == "/neu":
        if not arg:
            sage("Schreib den Namen dazu, zum Beispiel: /neu Pashanim")
        else:
            vorher = len(liste)
            kuenstler_neu(arg, liste)
            return len(liste) != vorher
    elif wort == "/weg":
        weg = [k for k in liste if f"id:{k['id']}" == arg or k["name"].casefold() == arg.casefold()]
        if not weg:
            sage("Den habe ich nicht auf deiner Liste. Mit /liste siehst du alle.")
        else:
            for k in weg:
                liste.remove(k)
            sage(f"{weg[0]['name']} ist entfernt.")
            return True
    elif wort in ("/zeit", "/zeitweg"):
        m = re.fullmatch(r"(\d{1,2})[:.](\d{2})(?: ?uhr)?", arg.casefold())
        if not m or int(m[1]) > 23 or int(m[2]) > 59:
            sage(f"Schreib die Uhrzeit so dazu: {wort} 14:30")
            return False
        z = f"{int(m[1]):02}:{m[2]}"
        if wort == "/zeit" and z not in zeiten and len(zeiten) < 24:
            zeiten.append(z)
            zeiten.sort()
        elif wort == "/zeitweg" and z not in zeiten:
            sage(f"{z} ist nicht eingestellt. Geprüft wird um: {', '.join(zeiten)}")
            return False
        elif wort == "/zeitweg" and len(zeiten) == 1:
            sage("Das ist deine letzte Uhrzeit. Füge erst eine andere hinzu, z. B. /zeit 14:30")
            return False
        elif wort == "/zeitweg":
            zeiten.remove(z)
        sage(f"Geprüft wird jetzt um: {', '.join(zeiten)}")
        return True
    elif wort == "/pruefen":
        sage("Ich suche jetzt. Gibt es etwas Neues, bekommst du gleich eine Nachricht. Sonst bleibt es still.")
        return True
    else:
        sage("Das kann ich:\n\n" + "\n".join(f"/{b}: {t}" for b, t in BEFEHLE)
             + "\n\nIch lese deine Nachrichten nur ab und zu, die Antwort kann bis zu einer Stunde"
               " dauern, selten länger. Der Knopf „Seite“ unten links geht sofort.")
    return False


def befehle():
    if not (TOKEN and CHAT):
        return False
    try:
        updates = telegram("getUpdates", {"allowed_updates": ["message"]})
    except urllib.error.HTTPError as e:
        if e.code == 409:       # Cloudflare beantwortet die Befehle, siehe cloudflare/worker.js
            return False
        raise
    liste, zeiten = lade("kuenstler.json", []), lade("zeiten.json", ZEITEN)
    suchen = False
    for u in updates:
        n = u.get("message", {})
        # Nur der Besitzer darf etwas steuern
        if str(n.get("chat", {}).get("id")) != CHAT or not n.get("text"):
            continue
        try:
            suchen |= bool(befehl(n["text"], liste, zeiten))
        except Exception as e:
            print("Befehl fehlgeschlagen:", type(e).__name__, file=sys.stderr)
            try:
                sage("Das hat gerade nicht geklappt. Probier es bitte noch mal.")
            except Exception:
                pass
    if suchen:
        speichere("kuenstler.json", liste)
        speichere("zeiten.json", zeiten)
    if updates:     # erst jetzt als gelesen markieren
        telegram("getUpdates", {"offset": updates[-1]["update_id"] + 1, "limit": 1})
    return suchen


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
    bekannt, gefunden, neu, fehler, offen = {}, {}, [], [], {}
    schon = {x for l in bekannt_alt.values() for x in l}    # bei einem anderen Kuenstler schon gemeldet

    for k in liste:
        try:
            if not k.get("id"):
                k["id"], k["name"] = finde_id(k["name"])
            eigene = (alben_apple if k.get("quelle") == "apple" else alben)(k["id"])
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
            r = gefunden.get(a["id"]) or next((    # dasselbe Release aus der anderen Quelle
                x for x in gefunden.values() if x["titel"].casefold() == a["title"].casefold()
                and x["datum"] == a["release_date"]
                and str(x["id"]).startswith("a") != str(a["id"]).startswith("a")), None)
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
            if not erster_lauf and a["id"] not in vorher and alter <= MELDEN_TAGE and r["id"] not in schon:
                if r not in neu:
                    neu.append(r)
                offen.setdefault(r["id"], []).append((schl, a["id"]))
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
            for kid, rid in offen[r["id"]]:
                bekannt[kid] = [x for x in bekannt[kid] if x != rid]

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
elif "--befehle" in sys.argv:
    print("ja" if befehle() else "nein")
elif "--einrichten" in sys.argv:
    einrichten()
else:
    main()

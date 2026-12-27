"""Prueft neue Releases der Kuenstler aus kuenstler.json und schickt Push ueber ntfy."""
import json, os, re, sys, time, urllib.parse, urllib.request
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

API = os.environ.get("DEEZER_API", "https://api.deezer.com")
NTFY = os.environ.get("NTFY_URL", "https://ntfy.sh")
TOPIC = os.environ.get("NTFY_TOPIC", "").strip()
ISSUE = os.environ.get("ISSUE_TITLE", "").strip()
JETZT = datetime.now(ZoneInfo("Europe/Berlin"))
HEUTE = JETZT.date()
MELDEN_TAGE = 30     # aeltere Neueintraege sind meist nur Re-Uploads
ZEIGEN_TAGE = 365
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


def push(r):
    if not TOPIC:
        return
    text = f"{r['titel']} ({r['art']})"
    daten = {"topic": TOPIC, "title": f"Neu von {' & '.join(r['kuenstler'])}",
             "message": text, "tags": ["musical_note"], "click": r["spotify"]}
    if r["cover"]:
        daten["attach"] = r["cover"]
    req = urllib.request.Request(NTFY, json.dumps(daten).encode(),
                                 {"Content-Type": "application/json"})
    urllib.request.urlopen(req, timeout=25).read()


def issue_anwenden(liste):
    m = re.fullmatch(r"(\+|-) (.{1,100}) \[(\d{1,15})\]", ISSUE)
    if not m:
        return liste
    plus, name, kid = m[1] == "+", m[2], int(m[3])
    liste = [k for k in liste if k["id"] != kid]
    if plus:
        liste.append({"id": kid, "name": name})
    return liste


def main():
    liste = issue_anwenden(lade("kuenstler.json", []))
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
    speichere("releases.json", {
        "stand": JETZT.isoformat(timespec="minutes"), "fehler": fehler,
        "releases": sorted(gefunden.values(), key=lambda r: r["datum"], reverse=True),
        "bekannt": bekannt})
    if os.environ.get("TEST_PUSH") == "true":
        if not TOPIC:
            sys.exit("NTFY_TOPIC fehlt unter Settings > Secrets and variables > Actions")
        push({"titel": "Test, alles klappt", "art": "Probe", "kuenstler": ["Neu da"],
              "cover": "", "spotify": "https://open.spotify.com"})
    if liste and len(fehler) == len(liste) or push_fehler:
        # Speichern passiert trotzdem, GitHub meldet den Fehler per Mail
        open(os.environ.get("FEHLER_DATEI", "/tmp/fehler"), "w").write("1")


main()

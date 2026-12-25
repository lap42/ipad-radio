#!/usr/bin/env python3
"""Holt die Programmpläne der vier Sender und schreibt sie nach programm.json.

Die Radioseite liest nur diese Datei. Direkt darf sie die Senderseiten nicht
lesen, weil die Deutschlandfunk-Seiten den Zugriff aus fremden Webseiten sperren.

Aufbau: {"stand": ms, "sender": {"dlf": [[beginn_ms, ende_ms, "Name"], ...], ...}}
Benötigt nur die Python-Standardbibliothek.
"""
import datetime as dt
import html
import json
import pathlib
import re
import sys
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from zoneinfo import ZoneInfo

ZIEL = pathlib.Path(__file__).with_name("programm.json")
BERLIN = ZoneInfo("Europe/Berlin")
TAGE = 3
# Inforadio nennt nur Anfangszeiten. Folgt lange nichts, ist der Plan lückenhaft;
# dann wird nach dieser Dauer lieber nichts als etwas Falsches angezeigt.
INFORADIO_MAX_MIN = 90

# rbb 88.8 veröffentlicht keinen Tagesplan, nur ein Wochenschema:
# https://www.rbb888.de/programm/sendeschema.html (abgelesen am 25.12.2026)
WERKTAG = [("05:00", "10:00", "Guten Morgen Berlin"),
           ("10:00", "14:00", "Deine Hits. Dein Berlin."),
           ("14:00", "17:30", "Hallo Berlin"),
           ("17:30", "20:00", "Guten Abend Berlin")]
POP = [("22:00", "24:00", "Pop – Die Abendshow")]
RBB888 = {
    0: WERKTAG + [("20:00", "22:00", "Pop-Smoothies")] + POP,
    1: WERKTAG + [("20:00", "22:00", "Dein Jahr")] + POP,
    2: WERKTAG + [("20:00", "22:00", "Made in Germany")] + POP,
    3: WERKTAG + [("20:00", "22:00", "Lass rocken")] + POP,
    4: WERKTAG + [("20:00", "22:00", "Feierabend in Berlin")] + POP,
    5: [("06:00", "10:00", "Guten Morgen Berlin"),
        ("10:00", "15:00", "Unser Wochenende in Berlin"),
        ("15:00", "17:00", "Die Experten"),
        ("17:00", "19:00", "Hey Music"),
        ("20:00", "22:00", "Dein Partymix")] + POP,
    6: [("06:00", "10:00", "Guten Morgen Berlin"),
        ("10:00", "13:00", "Die 80er/90er-Show"),
        ("13:00", "17:00", "Deine Hits. Dein Berlin."),
        ("17:00", "19:00", "100 % Promi"),
        ("19:00", "22:00", "Deine Hits. Dein Berlin.")] + POP,
}


def lade(url):
    anfrage = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (programmplan)"})
    with urllib.request.urlopen(anfrage, timeout=25) as antwort:
        return antwort.read().decode("utf-8", "replace")


def klartext(stueck):
    return " ".join(html.unescape(re.sub(r"<[^>]+>", "", stueck)).split())


def ms(zeit):
    return int(zeit.timestamp() * 1000)


def deutschlandfunk(basis, tag):
    seite = lade(f"{basis}/programm?drsearch:date={tag.isoformat()}")
    plan = []
    for block in seite.split('<section class="b-schedule-item')[1:]:
        block = block.split("</section>")[0]
        name = re.search(r'schedule-item-heading-title[^>]*>([\s\S]*?)</h3>', block)
        zeit = re.search(r'data-start-date="(\d+)" data-end-date="(\d+)"', block)
        if name and zeit:
            beginn = int(zeit[1])
            if dt.datetime.fromtimestamp(beginn / 1000, BERLIN).date() == tag:
                plan.append([beginn, int(zeit[2]), klartext(name[1])])
    return plan


def inforadio(tag):
    morgen = tag + dt.timedelta(days=1)
    seite = lade("https://www.inforadio.de/programm/index.htm/"
                 f"from={tag:%d-%m-%Y}_00-00/to={morgen:%d-%m-%Y}_00-00.html")
    adressen = re.findall(r'data-url="(https://www\.inforadio\.de/programm/[^"]+)"', seite)
    with ThreadPoolExecutor(4) as pool:
        teile = [seite] + list(pool.map(lade, adressen))
    funde = {}
    for teil in teile:
        for artikel in teil.split("<article")[1:]:
            zeit = re.search(r'class="programme_hour" datetime="([\d-]+T\d\d:\d\d)', artikel)
            name = re.search(r'class="manualteasertitle[^"]*"[^>]*>([\s\S]*?)</span>', artikel)
            if zeit and name:
                beginn = dt.datetime.fromisoformat(zeit[1]).replace(tzinfo=BERLIN)
                if beginn.date() == tag:
                    funde[ms(beginn)] = klartext(name[1])
    zeiten = sorted(funde)
    plan = []
    for i, beginn in enumerate(zeiten):
        ende = beginn + INFORADIO_MAX_MIN * 60000
        if i + 1 < len(zeiten):
            ende = min(ende, zeiten[i + 1])
        plan.append([beginn, ende, funde[beginn]])
    return plan


def rbb888(tag):
    def um(uhr):
        stunde, minute = map(int, uhr.split(":"))
        if stunde == 24:
            return ms(dt.datetime.combine(tag + dt.timedelta(days=1), dt.time(), BERLIN))
        return ms(dt.datetime.combine(tag, dt.time(stunde, minute), BERLIN))
    return [[um(a), um(b), name] for a, b, name in RBB888[tag.weekday()]]


QUELLEN = {
    "dlf": lambda tag: deutschlandfunk("https://www.deutschlandfunk.de", tag),
    "dlfkultur": lambda tag: deutschlandfunk("https://www.deutschlandfunkkultur.de", tag),
    "inforadio": inforadio,
    "rbb888": rbb888,
}


def main():
    heute = dt.datetime.now(BERLIN).date()
    tage = [heute + dt.timedelta(days=i) for i in range(TAGE)]
    try:
        alt = json.loads(ZIEL.read_text(encoding="utf-8"))["sender"]
    except (OSError, ValueError, KeyError):
        alt = {}

    def hole(auftrag):
        sender, tag = auftrag
        try:
            plan = QUELLEN[sender](tag)
            fehler = "" if plan else "keine Sendungen gefunden"
        except Exception as e:  # ein Sender darf die anderen nicht aufhalten
            plan, fehler = [], f"{type(e).__name__}: {e}"
        if not plan:  # dann den früher geholten Plan dieses Tages behalten
            plan = [s for s in alt.get(sender, [])
                    if dt.datetime.fromtimestamp(s[0] / 1000, BERLIN).date() == tag]
        return sender, tag, plan, fehler

    auftraege = [(s, t) for s in QUELLEN for t in tage]
    neu = {s: [] for s in QUELLEN}
    fehlerzahl = 0
    with ThreadPoolExecutor(6) as pool:
        for sender, tag, plan, fehler in pool.map(hole, auftraege):
            neu[sender] += plan
            fehlerzahl += bool(fehler)
            print(f"{sender:10} {tag} {len(plan):3} Sendungen {fehler}")

    inhalt = {"stand": ms(dt.datetime.now(BERLIN)), "sender": neu}
    ZIEL.write_text(json.dumps(inhalt, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    return 1 if fehlerzahl == len(auftraege) else 0


if __name__ == "__main__":
    sys.exit(main())

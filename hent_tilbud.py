#!/usr/bin/env python3
"""Henter undervisningstilbud fra Skoletjenesten (Aabenraa Kommune) og skriver tilbud.json.

Kun standardbiblioteket. Ved valideringsfejl afsluttes med kode 1, og den
eksisterende tilbud.json bliver ikke rørt.
"""
import json
import os
import re
import sys
import tempfile
import time
import urllib.error
import urllib.request
from datetime import date
from html.parser import HTMLParser
from urllib.parse import urljoin

BASE = "https://www.skoletjenesten.dk"
KILDE = BASE + "/aabenraakommune"
USER_AGENT = "PUC-Aabenraa-tilbudskarrusel/1.0 (+https://pucaabenraa.dk/overblik)"
PAUSE = 1.5
TIMEOUT = 30
GENFORSOEG = 2
MIN_TILBUD = 20
MAX_SIDER = 40  # sikkerhedsgrænse mod løbske sidetal
UD = os.path.join(os.path.dirname(os.path.abspath(__file__)), "tilbud.json")

VOID = {"img", "br", "hr", "input", "meta", "link", "source", "wbr", "area", "col", "embed", "param", "track"}


class ValideringsFejl(Exception):
    pass


class SideParser(HTMLParser):
    """Udtrækker kort, sidste sidenummer og samlet antal fra én listeside."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.kort = []
        self.sidste_side = None
        self.total_tekst = ""
        self._stak = []      # (tag, klasser)
        self._kort = None
        self._kort_dybde = None
        self._fanger = None  # (felt, dybde)
        self._buf = []

    def _i_kort(self):
        return self._kort is not None

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        klasser = (a.get("class") or "").split()
        dybde = len(self._stak)

        if tag == "a" and a.get("aria-label") == "Gå til sidste side":
            m = re.search(r"[?&]page=(\d+)", a.get("href") or "")
            if m:
                self.sidste_side = int(m.group(1))

        if tag == "strong" and "total-label" in klasser:
            self._fanger = ("total", dybde)
            self._buf = []

        if tag == "a" and "link-card" in klasser and self._kort is None:
            self._kort = {"url": a.get("href"), "titel": "", "billede": None, "alt": "",
                          "udbyder": "", "maalgruppe": "", "tider": []}
            self._kort_dybde = dybde

        if self._kort is not None:
            k = self._kort
            if tag == "img" and k["billede"] is None and a.get("src"):
                k["billede"] = a["src"]
                k["alt"] = a.get("alt") or ""
            elif tag == "h2" and not k["titel"] and self._fanger is None:
                self._fanger = ("titel", dybde)
                self._buf = []
            elif tag == "div" and "parent__title" in klasser:
                self._fanger = ("udbyder", dybde)
                self._buf = []
            elif tag == "div" and "field--targetgroup" in klasser:
                self._fanger = ("maalgruppe", dybde)
                self._buf = []
            elif tag == "time" and a.get("datetime"):
                k["tider"].append(a["datetime"])

        if tag not in VOID:
            self._stak.append((tag, klasser))

    def handle_startendtag(self, tag, attrs):
        # <img ... /> : kald starttag uden at lægge på stakken
        self.handle_starttag(tag, attrs)
        if tag not in VOID and self._stak:
            self._stak.pop()

    def handle_endtag(self, tag):
        if tag in VOID:
            return
        # find nærmeste matchende åbne tag (tolerant over for skæv HTML)
        for i in range(len(self._stak) - 1, -1, -1):
            if self._stak[i][0] == tag:
                del self._stak[i:]
                break
        else:
            return
        dybde = len(self._stak)
        if self._fanger and dybde <= self._fanger[1]:
            felt, _ = self._fanger
            tekst = re.sub(r"\s+", " ", "".join(self._buf)).strip()
            if felt == "total":
                self.total_tekst = tekst
            elif self._kort is not None:
                if felt == "maalgruppe":
                    tekst = re.sub(r"^M[åa]lgruppe:\s*", "", tekst)
                self._kort[felt] = tekst
            self._fanger = None
            self._buf = []
        if self._kort is not None and dybde <= self._kort_dybde:
            self.kort.append(self._kort)
            self._kort = None

    def handle_data(self, data):
        if self._fanger:
            self._buf.append(data)


def parse_side(html):
    p = SideParser()
    p.feed(html)
    p.close()
    return p


def total_fra_tekst(tekst):
    m = re.search(r"(\d+)", (tekst or "").replace(".", ""))
    return int(m.group(1)) if m else None


def lav_tilbud(k):
    """Rå kort -> tilbud-dict (absolutte URL'er). Returnerer også slutdato (ISO) eller None."""
    t = {
        "titel": k["titel"],
        "url": urljoin(BASE + "/", k["url"]) if k["url"] else "",
        "billede": urljoin(BASE + "/", k["billede"]) if k["billede"] else "",
        "alt": k["alt"],
        "udbyder": k["udbyder"],
        "maalgruppe": k["maalgruppe"],
    }
    tider = [x[:10] for x in k["tider"] if re.match(r"\d{4}-\d{2}-\d{2}", x)]
    # to tider = start og slut; én tid = endagstilbud (start = slut)
    t["slut"] = tider[1] if len(tider) >= 2 else (tider[0] if tider else None)
    return t


def hent(url):
    sidste = None
    for forsoeg in range(GENFORSOEG + 1):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": "text/html"})
            with urllib.request.urlopen(req, timeout=TIMEOUT) as r:
                return r.read().decode("utf-8")
        except (urllib.error.URLError, TimeoutError, OSError) as e:
            sidste = e
            if forsoeg < GENFORSOEG:
                print(f"Advarsel: {url} fejlede ({e}); prøver igen", file=sys.stderr)
                time.sleep(PAUSE * 2)
    raise ValideringsFejl(f"Kunne ikke hente {url}: {sidste}")


def hent_alle_kort(hent_fn=hent, pause=PAUSE):
    """Returnerer (rå kort i listens rækkefølge, samlet antal ifølge .total-label)."""
    p0 = parse_side(hent_fn(f"{KILDE}?page=0"))
    total = total_fra_tekst(p0.total_tekst)
    if p0.sidste_side is None:
        sidste = 0 if p0.kort else None
    else:
        sidste = p0.sidste_side
    if sidste is None:
        raise ValideringsFejl("Fandt hverken kort eller link til sidste side på side 0")
    if sidste > MAX_SIDER:
        raise ValideringsFejl(f"Urimeligt højt sidste sidenummer ({sidste})")
    kort = list(p0.kort)
    for n in range(1, sidste + 1):
        time.sleep(pause)
        kort.extend(parse_side(hent_fn(f"{KILDE}?page={n}")).kort)
    return kort, total


def byg_liste(raa_kort, total, idag=None):
    """Validerer og bygger den endelige liste. Returnerer (liste, antal_hentet, antal_frasorteret_dato)."""
    idag = (idag or date.today()).isoformat()
    if total is None:
        raise ValideringsFejl("Kunne ikke læse samlet antal fra .total-label")
    if len(raa_kort) != total:
        raise ValideringsFejl(f"Antal hentede kort ({len(raa_kort)}) svarer ikke til .total-label ({total})")
    set_url, alle = set(), []
    for k in raa_kort:
        t = lav_tilbud(k)
        for felt in ("titel", "url", "billede"):
            if not t[felt]:
                raise ValideringsFejl(f"Tilbud uden {felt}: {k.get('url') or k.get('titel') or k}")
        if "&amp;" in t["billede"] or "&amp;" in t["url"]:
            raise ValideringsFejl(f"Uafkodet &amp; i URL: {t['url']}")
        if t["url"] in set_url:
            continue
        set_url.add(t["url"])
        alle.append(t)
    if len(alle) < MIN_TILBUD:
        raise ValideringsFejl(f"Kun {len(alle)} tilbud (kræver mindst {MIN_TILBUD})")
    liste = [t for t in alle if not (t["slut"] and t["slut"] < idag)]
    if len(liste) < MIN_TILBUD:
        raise ValideringsFejl(f"Kun {len(liste)} tilbud efter datofilter (kræver mindst {MIN_TILBUD})")
    for t in liste:
        if t["slut"] is None:
            del t["slut"]
    return liste, len(raa_kort), len(alle) - len(liste)


def skriv(liste, sti=UD, idag=None):
    """Skriver tilbud.json atomisk. 'opdateret' ændres kun, hvis listen er ændret."""
    opdateret = (idag or date.today()).isoformat()
    try:
        with open(sti, encoding="utf-8") as f:
            gammel = json.load(f)
        if gammel.get("tilbud") == liste and gammel.get("opdateret"):
            opdateret = gammel["opdateret"]
    except (OSError, ValueError):
        pass
    data = {"kilde": KILDE, "opdateret": opdateret, "antal": len(liste), "tilbud": liste}
    tekst = json.dumps(data, ensure_ascii=False, indent=2) + "\n"
    fd, tmp = tempfile.mkstemp(dir=os.path.dirname(sti), suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(tekst)
        os.replace(tmp, sti)
    except BaseException:
        if os.path.exists(tmp):
            os.unlink(tmp)
        raise


def main():
    try:
        raa, total = hent_alle_kort()
        liste, hentet, fra = byg_liste(raa, total)
    except ValideringsFejl as e:
        print(f"FEJL: {e}", file=sys.stderr)
        print("tilbud.json er ikke ændret.", file=sys.stderr)
        return 1
    skriv(liste)
    print(f"OK: {hentet} kort hentet, {fra} frasorteret (udløbet), {len(liste)} gemt i {UD}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

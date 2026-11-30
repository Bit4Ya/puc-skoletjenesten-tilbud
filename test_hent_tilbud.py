"""Offline-enhedstest: python3 -m unittest test_hent_tilbud"""
import json, os, tempfile, unittest
from datetime import date
import hent_tilbud as h

def kort(i, slut="2099-01-01"):
    return {"url": f"/tilbud/x{i}", "titel": f"T{i}", "billede": f"/img{i}.jpg?a=1&itok=z", "alt": "a",
            "udbyder": "U", "maalgruppe": "Grundskolen", "tider": ["2020-01-01T12:00:00Z", slut + "T12:00:00Z"] if slut else []}

class T(unittest.TestCase):
    def test_tom_html(self):
        p = h.parse_side("")
        self.assertEqual(p.kort, [])
        with self.assertRaises(h.ValideringsFejl):
            h.byg_liste([], None)
    def test_for_faa(self):
        with self.assertRaises(h.ValideringsFejl):
            h.byg_liste([kort(i) for i in range(5)], 5)
    def test_antal_matcher_ikke(self):
        with self.assertRaises(h.ValideringsFejl):
            h.byg_liste([kort(i) for i in range(30)], 31)
    def test_manglende_billede(self):
        k = [kort(i) for i in range(30)]; k[3]["billede"] = None
        with self.assertRaises(h.ValideringsFejl):
            h.byg_liste(k, 30)
    def test_datofilter_og_dubletter(self):
        k = [kort(i) for i in range(30)] + [kort(0)]
        k.append(kort(99, "2020-01-01")); k.append(kort(100, None))
        liste, hentet, fra = h.byg_liste(k, len(k), idag=date(2026, 11, 30))
        self.assertEqual((hentet, fra, len(liste)), (33, 1, 31))
        self.assertNotIn("slut", liste[-1])
    def test_opdateret_og_urort_fil(self):
        d = tempfile.mkdtemp(); sti = os.path.join(d, "tilbud.json")
        liste, *_ = h.byg_liste([kort(i) for i in range(30)], 30)
        h.skriv(liste, sti, idag=date(2026, 1, 1))
        h.skriv(liste, sti, idag=date(2026, 2, 2))
        self.assertEqual(json.load(open(sti))["opdateret"], "2026-01-01")
        liste[0]["titel"] = "Ny"
        h.skriv(liste, sti, idag=date(2026, 2, 2))
        self.assertEqual(json.load(open(sti))["opdateret"], "2026-02-02")
    def test_main_fejl_roerer_ikke_fil(self):
        d = tempfile.mkdtemp(); sti = os.path.join(d, "tilbud.json")
        open(sti, "w").write("ORIGINAL")
        h.UD = sti; h.hent = lambda u: "<html></html>"
        orig = h.hent_alle_kort
        h.hent_alle_kort = lambda: orig(hent_fn=lambda u: "<html></html>", pause=0)
        self.assertEqual(h.main(), 1)
        self.assertEqual(open(sti).read(), "ORIGINAL")

if __name__ == "__main__":
    unittest.main()

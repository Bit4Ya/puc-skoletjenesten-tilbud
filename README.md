# PUC Aabenraa – tilbudsdata til karrusel

Repoet henter en gang om måneden undervisningstilbud fra Skoletjenesten og gemmer dem i `tilbud.json`. Filen serveres via GitHub Pages (fra `main`, rodmappen), så et script på <https://pucaabenraa.dk/overblik> kan læse den med `fetch()`. Browseren kan ikke hente fra Skoletjenesten direkte (ingen CORS), derfor mellemleddet.

## Kilde
<https://www.skoletjenesten.dk/aabenraakommune> (listesiderne `?page=0`, `?page=1` …). Jobbet sender kun ca. 11 forespørgsler om måneden med 1,5 sekunds pause og identificerer sig med en User-Agent, der peger på pucaabenraa.dk.

Tekster og billeder tilhører Skoletjenesten og de enkelte udbydere (PUC Aabenraa, Kulturhuse & Biblioteker Aabenraa, Museum Sønderjylland m.fl.). De vises kun som genvej til tilbuddene og linker til originalsiden.

## Indhold
`tilbud.json`: `kilde`, `opdateret` (ændres kun når listen ændres), `antal` og `tilbud` med `titel`, `url`, `billede`, `alt`, `udbyder`, `maalgruppe` og evt. `slut`. Tilbud med slutdato før i dag udelades.

## Kør manuelt
Lokalt (Python 3, kun standardbiblioteket):

    python3 hent_tilbud.py
    python3 -m unittest test_hent_tilbud   # offline-tests

På GitHub: fanen Actions → "Hent tilbud" → Run workflow. Workflowen kører også den 1. i hver måned kl. 04:17 UTC og laver en lille keepalive-commit (`sidst-tjekket.txt`), hvis seneste commit er over 20 dage gammel, så GitHub ikke slår tidsplanen fra.

## Hvis det fejler
Scriptet validerer (mindst 20 tilbud, titel/url/billede på alle, antal = tallet i `.total-label`). Ved fejl står årsagen i loggen, kørslen bliver rød, og den eksisterende `tilbud.json` er uændret, så karrusellen bruger blot de seneste gode data. Typisk årsag er, at Skoletjenestens HTML er ændret: ret vælgerne i `hent_tilbud.py` (klasserne `views-row`, `link-card`, `parent__title`, `field--targetgroup`, `total-label`). Hold også øje med mails om fejlede workflows.

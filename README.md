# Powder & Lawine Tirol

Mobile Web-App (PWA) für 13 Skigebiete rund um Innsbruck, in Tirol und am Arlberg. Sie zeigt den Schneezuwachs, Wind, Temperatur und die Lawinenlage.
Es werden **nur offizielle Messdaten und Lageberichte** verwendet. Fehlt ein Wert, steht „keine Daten“ da.

Stand: **Phase 3** – Übersicht, Gebietsseiten mit Schneezuwachs, Wind/Temperatur, Lawinenlage (Stufen, Probleme, Expositionsrose, Texte), 72-h-Diagramme, Powder-Ampel, Hangkarte (Neigung, Kernzone, Kernzone × Steilheit), Schneeverteilung mit Stationen, Triebschnee-Ableitung, SNOWGRID (Modell) Schneefall-Prognose aus dem GeoSphere-Ensemble (Modell, Probebetrieb), Saisonverlauf der Schneehöhe und Favoriten.

## Aufbau

```
config/gebiete.json     Einzige Konfigurationsdatei: Gebiete, Stationen, Schwellen
job/powderjob/          Daten-Job (Python 3.9+, nur Standardbibliothek, keine Pakete nötig)
job/tests/              Tests (unittest)
tools/gelaende.py       Einmalige Geländeberechnung für die Hangkarte (braucht numpy/rasterio)
web/gelaende/           Ergebnis davon: Neigung/Exposition/Höhe je Gebiet (PNG) + Pisten (GeoJSON), im Repo eingecheckt
web/vendor/             MapLibre GL JS 4.7.1 (BSD-3-Clause)
web/                    Statische PWA (HTML/CSS/JS ohne Build-Schritt)
web/data/               Vom Job erzeugt: uebersicht.json, gebiete/<id>.json, qualitaet.json
docs/datenquellen.md    Geprüfte Datenquellen, Einheiten, Abweichungen
.github/workflows/      Daten-Job + Veröffentlichung auf GitHub Pages
```

So fließen die Daten: Die GitHub Action läuft alle 15 Minuten (im Sommer stündlich). Sie lädt die Stationsdatei, die SMET-Zeitreihen und die Lageberichte, berechnet die JSONs und veröffentlicht `web/` direkt auf GitHub Pages.

Weil GitHub den eingebauten Zeitplan bei diesem Repository nicht zuverlässig startet, stößt zusätzlich ein externer Zeitgeber (cron-job.org) den Ablauf alle 15 Minuten an. Er schickt einen POST an `https://api.github.com/repos/vkwtktdk7h-spec/powder-app/actions/workflows/daten.yml/dispatches` mit dem Body `{"ref":"main"}`. Dafür nutzt er einen fein eingeschränkten Zugangsschlüssel: nur dieses Repository, nur „Actions: Read and write“, gültig bis 9. 12. 2027. Läuft der Schlüssel ab, auf GitHub unter Settings → Developer settings → Fine-grained tokens „Regenerate token“ wählen und den neuen Wert bei cron-job.org im Header `Authorization: Bearer …` eintragen.
Dabei wird **nichts ins Repository committet**, das Repo bläht sich also nicht auf. Rohdaten werden nicht gespeichert, denn die 7-Tage-Dateien der Betreiber werden bei jedem Lauf neu gelesen.

## Lokal ausprobieren

```bash
cd job
```

```bash
python3 -m powderjob.build --config ../config/gebiete.json --out ../web/data
```

```bash
python3 -m http.server 8765 --directory ../web
```

Danach im Browser `http://localhost:8765` öffnen.

Tests:

```bash
python3 -m unittest discover -s tests -t .
```

## Veröffentlichen auf GitHub Pages

1. Neues Repository auf GitHub anlegen (öffentlich, sonst braucht Pages ein kostenpflichtiges Konto) und diesen Ordner hochladen (Branch `main`).
2. Im Repository: **Settings → Pages → Build and deployment → Source: „GitHub Actions“**.
3. Unter **Actions** den Workflow „Daten aktualisieren und veröffentlichen“ einmal von Hand starten („Run workflow“).
4. Die Adresse steht danach unter Settings → Pages (z. B. `https://<name>.github.io/<repo>/`). Auf dem Handy öffnen und „Zum Home-Bildschirm hinzufügen“ wählen.

Hinweise:
- GitHub führt geplante Läufe oft ein paar Minuten verspätet aus. Die App warnt, wenn Daten älter als 60 Minuten sind.
- In öffentlichen Repositories **pausiert GitHub geplante Workflows nach 60 Tagen ohne Commit**. Dann einen kleinen Commit machen oder den Workflow unter Actions wieder aktivieren.

## Stationen und Schwellen ändern

Alles steht in `config/gebiete.json`.

**Station hinzufügen:** Im Gebiet unter `stationen` einen Eintrag ergänzen:

```json
{ "ref": "NSGE2", "rolle": "schnee", "hinweis": "optionaler Text" }
```

- `ref` ist entweder die Feature-`id` aus `linea.geojson` oder das **SMET-Kürzel**. Das Kürzel ist der Dateiname aus `dataURLs` ohne `.smet.gz`, z. B. `GALZ1` für `https://lawinen.at/smet/tir/woche/GALZ1.smet.gz`.
- Kürzel sind nicht überall eindeutig (`OBER1` gibt es fünfmal). Dann den Landesordner davorschreiben: `tir/OBER1`. Ist eine Angabe mehrdeutig, lehnt der Job sie ab und schreibt einen Hinweis nach `web/data/qualitaet.json`.
- `rolle`:
  - `schnee`: Station im Gebiet mit Schneehöhe
  - `tal`: Talstation
  - `wind`: Gipfel- bzw. Windstation
  - `nachbar`: liegt außerhalb des Gebiets und wird überall als „Nachbarstation“ gekennzeichnet

  Für die Zuordnung zu den Lawinenregionen zählen nur der `bezugspunkt` sowie die Stationen mit `schnee` und `tal`.
- Stationen in der Nähe findet man in der Karte auf lawinen.report (Wetterstationen) oder direkt in `linea.geojson`.

**Schwellen:**
- `neuschnee`: Glättungsfenster, Ausreißer-Schwelle, Rauschgrenze (2 cm), Toleranz für den Abgleich mit `HSD_*`
- `plausibilitaet`: zulässige Temperatur und Wind; nach wie vielen Stunden konstant 0 km/h der Windsensor als vereist gilt
- `aktualitaet`: ab wann Daten als veraltet markiert werden
- `powder_ampel`: Schwellen der Ampel. Die Regel steht in `job/powderjob/ampel.py` und auf der Info-Seite der App; jede Ampel zeigt ihre Gründe an.
- `waldgrenze_m` pro Gebiet: Annahme, wenn der Bericht „Waldgrenze“ statt Metern nennt (wird in der App offengelegt)

## Gelände neu berechnen (nur nötig bei neuen Gebieten oder geändertem Kartenausschnitt)

Die Hangkarte braucht pro Gebiet vorberechnete Dateien in `web/gelaende/`. Sie ändern sich nicht täglich und sind deshalb im Repository.
Neu berechnen, z. B. nach Ändern von `bezugspunkt` oder `karte_radius_km`:

```bash
python3 -m venv .venv-gelaende
```

```bash
.venv-gelaende/bin/pip install -r tools/requirements.txt
```

```bash
.venv-gelaende/bin/python tools/gelaende.py --config config/gebiete.json --out web/gelaende --nur kappl
```

Ohne `--nur` werden alle Gebiete berechnet (ca. 10 min, vor allem wegen der Pisten-Abfrage bei OpenStreetMap).
Einstellungen der Karte: `karte_radius_km` und `waldgrenze_m` pro Gebiet, `hangkarte.richtwerte_grad` (Faustregel je Warnstufe),
`triebschnee` (Mindestwind, Bündelung) und `snowgrid` in `config/gebiete.json`.

## Wie der Schneezuwachs berechnet wird

1. Die Schneehöhe wird in cm umgerechnet. Fehlwerte bleiben leer.
2. Als Ausreißer **markiert** (nicht ersetzt) werden: negative Werte, Werte über 1200 cm und Werte, die mehr als 15 cm vom Median der Nachbarwerte (±30 min) abweichen.
3. Die Schneehöhe zu einem Zeitpunkt ist der Median der gültigen Werte der vorangehenden 60 Minuten (mindestens 2 Werte).
4. Zuwachs x h = Schneehöhe jetzt − Schneehöhe vor x h. Liegt er unter 2 cm, zeigt die App „≈ 0“.
5. Fehlen Werte am Anfang oder Ende eines Zeitraums, gibt es keinen Wert. Es wird nichts geschätzt.
6. Gibt es für denselben Zeitpunkt `HSD_6/24/48/72` in der Stationsdatei, wird verglichen. Abweichungen über 3 cm landen in `qualitaet.json`.

## Lizenzen und Quellen

- Messdaten: Lizenz je Station laut `linea.geojson` (oft CC BY 4.0). Die App zeigt sie auf der Gebietsseite.
- Lagebericht Tirol: Euregio / LWD Tirol, CC BY 4.0. Lagebericht Vorarlberg: LWD Vorarlberg über avalanche.report.
- Regionsgrenzen: EAWS (regions.avalanches.org).
- Gelände: BEV Digitales Geländehöhenmodell (CC BY 4.0). Grundkarte: basemap.at (CC BY 4.0). Pisten/Lifte: © OpenStreetMap-Mitwirkende (ODbL). SNOWGRID und Ensemble-Prognose: GeoSphere Austria (CC BY 4.0). MapLibre GL JS: BSD-3-Clause.

Keine Gewähr. Die App ersetzt keine Beurteilung vor Ort, keine Ausbildung und keine Ausrüstung.

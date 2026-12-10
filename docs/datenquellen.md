# Datenquellen – geprüft am 9. Dezember 2026, ca. 22:40 Uhr

Alle Angaben unten habe ich an echten Abrufen geprüft. Wo sie vom Auftrag abweichen, steht **Abweichung** dabei.

## A) Stationsliste `linea.geojson`

`https://lawinen.report/eaws_weather_stations/linea.geojson`

- GeoJSON FeatureCollection, ca. 1,8 MB. `generator`: `@albina-euregio/linea v9.4.0` (Lizenz des Programms: LGPL-3.0).
- **Abweichung: Die Zahl der Stationen schwankt zwischen den Abrufen.** Um 22:39 Uhr waren es 1894, um 22:46 Uhr 1813 und um 22:51 Uhr wieder 1894. Dabei fehlte zeitweise z. B. die Station Linderspitze Nordflanke (LINDN). Der Job meldet fehlende Stationen deshalb als Qualitätshinweis und lässt sie aus, statt abzubrechen.
- `geometry.coordinates` = [lon, lat, Seehöhe]. **Abweichung:** Bei manchen Stationen fehlt die Seehöhe (nur 2 Koordinaten). Sie steht dann in `properties.altitude`.
- Einheiten, geprüft am Vergleich mit den SMET-Zeitreihen:
  - `HS`, `HSD_*`: Meter
  - `TA`, `TA_MAX`, `TA_MIN`, `TD`: Kelvin
  - `VW`, `VW_MAX`: **m/s**. Bestätigt: Galzig hat `VW = 12`, und die SMET-Datei derselben Station gibt 11,8 m/s mit der Einheit „m/s“ im Header an.
  - `DW`: Grad. `RH`: Anteil 0–1. `PSUM_*`: mm.
- `microRegionID` ist **nicht einheitlich**: mal „AT-07-09 Grieskogelgruppe“, mal nur „AT-07-21“, und bei 411 Stationen fehlt sie ganz. Deshalb ordnet die App die Regionen über die Polygone zu (siehe F). `microRegionID` dient nur zum Gegencheck.
- **Abweichung bei der Lizenz:** Nur 791 von 1894 Stationen haben `operatorLicense` (= „CC BY 4.0“). Bei den übrigen fehlt eine Lizenzangabe. Die App zeigt die Lizenz deshalb pro Station an.
- **Abweichung:** GeoSphere-Stationen kommen **doppelt** vor: einmal mit UUID und SMET über lawinen.at, einmal mit der TAWES-Nummer (z. B. `11110` = Galzig) und einem Link auf die GeoSphere Data Hub API. Die App nutzt die SMET-Variante.
- **Abweichung:** Manche Stationen gibt es zusätzlich doppelt mit verschiedenen Betreibernamen, z. B. „Äußere Rendlalpe“ (LWD Tirol/ÖBB, SAAU2) und „St. Anton Schnee (Äussere Rendlalpe)“ (ÖBB INFRA-SAE, STAN2).

### Stations-IDs

**Abweichung:** 5 von 27 IDs aus dem Auftrag gibt es nicht mehr. Betroffen sind alle Stationen von GeoSphere und Vorarlberg:

| Auftrag | Station | heute in der Datei |
|---|---|---|
| `15260716-…` | Seefeld (GeoSphere) | `37e0e241-b14d-4151-a014-710a6438c295`, SMET `tir/SEEF1` |
| `b2e7a794-…` | Obergurgl (GeoSphere) | `5b6c782b-5643-4442-b4ac-4f3da7bd3331`, SMET `tir/OBER1` |
| `5d5dc670-…` | Albona (Bergbahnen Stuben) | `99061d92-471f-4036-a954-0fec615865f9`, SMET `ALBO2` |
| `7068471d-…` | Langen Blasegg (ÖBB) | `147cbe50-2d06-43e4-80e3-fb6906c44b8e`, SMET `vor/LANG1` |
| `435146ce-…` | Galzig (GeoSphere) | `d394f6fb-61c5-4d8e-a369-50e5c9843fd8`, SMET `GALZ1` |

Ob sich diese UUIDs regelmäßig ändern, kann ich aus einem Tag Beobachtung nicht sagen. Die Konfiguration verwendet deshalb wo möglich das **SMET-Kürzel**, denn das steckt in der Datei-URL und ist erfahrungsgemäß stabiler.

**Achtung: Die Kürzel sind nicht eindeutig.** Es gibt 26 doppelte Kürzel. `OBER1` gibt es z. B. in 5 Bundesländern (Obergurgl, Obervellach, Obertauern, Oberwölz, Oberndorf), `LANG1` zweimal (Langen Blasegg, Langenlois). Der Job lehnt mehrdeutige Kürzel ab. In der Konfiguration steht dann der Landesordner davor, z. B. `tir/OBER1`.

## B) Zeitreihen (SMET, 7 Tage)

| Host | Beispiel | Format | nodata | Intervall | aus dem Browser (CORS) |
|---|---|---|---|---|---|
| wiski.tirol.gv.at (LWD Tirol) | `NSGE2` Eissee | SMET 1.2, Einheiten nur als Kommentar `#units` | -777 | 10 min | **Abweichung: abrufbar**, der Server sendet `Access-Control-Allow-Origin: *` |
| wiski.tirol.gv.at (HD Tirol) | `81500c11-…` Dresdner Hütte | SMET 1.2 | -777 | **15 min** | abrufbar |
| wiski.tirol.gv.at (TIWAG) | `KUET2` Kühtai | SMET 1.2, **Feld PSUM dreifach** | -777 | 15 min | abrufbar |
| lawinen.at (GeoSphere, `/tir/`) | `GALZ1` | SMET 1.1, `units` im Header | -999 | 10 min | abrufbar |
| lawinen.at (Vorarlberg, `/vor/`) | `ALBO2` | SMET 1.1 | -999 | 10 min | abrufbar |
| oebb.infra.tbbm.at | `BLAS2`, `STAN1` | SMET 1.2, Feuchte als `LF` in %, Bodentemperaturen teils unplausibel (−223 °C) | -777 | 10 min | **blockiert** |

- Die Dateinamen sind entweder UUIDs (HD Tirol, BFW) oder Kürzel (LWD Tirol, GeoSphere, ÖBB). Maßgeblich ist die URL in `dataURLs`.
- **Abweichung:** Bei 2 Stationen aus dem Auftrag ergibt die selbst gebaute URL `…/woche/<id>.smet.gz` einen 404, nämlich Eissee und Kühtai Längental. Die richtige Datei heißt `NSGE2` bzw. `KUET2` und steht in `dataURLs`.
- Einheiten: HS in m, TA in K, VW/VW_MAX in m/s, DW in Grad. Der Parser liest die Einheit aus `units` bzw. `#units` und verwirft eine Spalte mit unbekannter Einheit, statt zu raten.
- **Befund:** Die ÖBB-Windstation St. Anton Hochkar (STAN1) liefert seit Tagen konstant 0 m/s, der Sensor ist vermutlich vereist. Der Job erkennt „Wind ≥ 6 h konstant 0“ und blendet die Werte aus. STAN1 ist nicht konfiguriert. Die LWD-Station am selben Ort (SAAU1) lieferte am Abend stundenlang keine Daten und danach zweimal exakt 0 (zu kurz für die Regel).

Da der Daten-Job serverseitig läuft, spielt CORS für die App keine Rolle.

## C) Lawinenlagebericht

### Tirol (Euregio)
`https://static.avalanche.report/bulletins/latest/EUREGIO_de_CAAMLv6.json`
- **Abweichung:** Die Adresse antwortet mit **301** und leitet auf `https://avalanche.report/bulletins/latest/EUREGIO_de_CAAMLv6.json` weiter. Der Job folgt der Weiterleitung.
- Struktur wie beschrieben: `bulletins[]` mit `regions[].regionID`, `dangerRatings[]` (`mainValue`, `elevation.lowerBound/upperBound` = „treeline“ oder Meter als String, `validTimePeriod` = all_day/earlier/later), `avalancheProblems[]`, `highlights`, `avalancheActivity.{highlights,comment}`, `snowpackStructure.comment`, `tendency[]`. Die Texte enthalten `<br/>`.
- Enthält Tirol, Südtirol und Trentino (90 Regionen), **nicht Vorarlberg**.
- Gültigkeit am Prüfabend: 9.12. 17:00 bis 10.12. 17:00 (MEZ), veröffentlicht 9.12. 17:00.

### Vorarlberg
`https://static.avalanche.report/eaws_bulletins/<Datum>/<Datum>-AT-08.json`
- **Wichtig:** Das Datum im Pfad ist der **Gültigkeitstag**. `2026-12-09-AT-08.json` gilt vom 8.12. 17:00 bis 9.12. 17:00. Der neue Bericht (abends veröffentlicht) liegt schon unter dem Datum von morgen. Der Job lädt „morgen“ und „heute“ und nimmt den Bericht, der gerade gültig ist.
- Texte auf Englisch (`lang: en`), zusätzlich gibt es `weatherForecast`.
- `…-AT-08.ratings.json` enthält wie beschrieben `maxDangerRatings` mit `:high/:low/:am/:pm`. Die App braucht die Datei nicht, weil sie alles aus dem vollständigen Bericht ableitet.
- Auch für Tirol gibt es `…/<Datum>-AT-07.json`. Die App nutzt für Tirol trotzdem den deutschen Euregio-Bericht.

## D) Gelände (geprüft für Phase 3)
- **Verwendet:** BEV – Digitales Geländehöhenmodell, Höhenraster 5 m, `https://data.bev.gv.at/download/DGM/Hoehenraster/DGM_R5.tif`.
  Cloud Optimized GeoTIFF (BigTIFF, 18,7 GB, EPSG:31287, float32, Übersichtsstufen 2–511). CORS offen, HTTP-Range unterstützt.
  Lizenz CC BY 4.0 („Datenquelle: BEV“). **Hinweis:** photogrammetrisch erstellt, Datenstand bis 2020, nicht mehr aktualisiert.
- Es werden nur die Ausschnitte der 13 Gebiete gelesen (Übersichtsstufe 2 = 10 m), etwa 1 s pro Gebiet.
- Kontrolle: Die Geländehöhe an 32 Stationen weicht im Median 7,5 m von der offiziellen Stationshöhe ab (max. 60 m bei „Dias“, vermutlich Stationskoordinate am Steilhang). Die Lage passt also.
- Nicht verwendet: Land Tirol bietet ein genaueres Laserscan-DGM (WCS „Gelände Tirol“, 1 m/5 m), das deckt aber Stuben (Vorarlberg) nicht ab. Das BEV-Modell deckt alle 13 Gebiete einheitlich ab.
- Pisten/Lifte: OpenStreetMap über die Overpass-API (einmalig, ODbL). Der Hauptserver antwortete beim ersten Versuch mit 502, deshalb gibt es Wiederholungen und einen Ausweichserver.
- Grundkarte: basemap.at (offizielle Verwaltungsgrundkarte Österreichs, CC BY 4.0), Kacheln `https://mapsneu.wien.gv.at/basemap/...`, CORS offen.
  **Abweichung:** statt OSM-Kacheln, weil die Nutzungsregeln von tile.openstreetmap.org Apps abraten und basemap.at amtlich ist.

## E) SNOWGRID (eingebaut als Modell-Ebene)
- GeoSphere Data Hub: `https://dataset.api.hub.geosphere.at/v1/grid/historical/snowgrid_cl-v2-1d-1km`
- Frei abrufbar, ohne Konto, CORS offen. Tageswerte, 1-km-Raster, `snow_depth` (m), als GeoJSON-Punkte pro Gebiets-Ausschnitt.
- **Nicht tagesaktuell:** am 9.12. abends Stand 8.12. Die App zeigt das Datum und kennzeichnet die Ebene als Modell.

## F) Regionsgrenzen (zusätzlich gefunden)
- Polygone: `https://regions.avalanches.org/micro-regions/AT-07_micro-regions.geojson.json` (514 KB) und `…/AT-08_…` (72 KB). CORS ist offen.
- Jedes Polygon hat `start_date`/`end_date`, auch alte Regionen (z. B. AT-07-14 bis 2022) sind noch enthalten. Der Job nimmt nur die aktiven.
- Namen: `https://regions.avalanches.org/micro-regions_names/de.json`.
- **Befund:** Die Ulmerhütte (SAUL2) liegt laut Polygon in **AT-08-03-01 (Vorarlberg)**, laut `microRegionID` in AT-07-07 (Tirol). Sie steht praktisch auf der Landesgrenze. Der Job protokolliert solche Abweichungen.


## F) Schneefall-Prognose (eingebaut als Modell, Probebetrieb seit 10.12.2026)

- Quelle: GeoSphere Austria, Ensemble-Vorhersage `ensemble-v2-1h-1km` über die Data-Hub-API (`/v1/timeseries/forecast/ensemble-v2-1h-1km`), Lizenz CC BY 4.0.
- Parameter: `sf_p10`, `sf_p50`, `sf_p90` (Schneefall je Stunde in kg/m² = mm Wasseräquivalent) und `snowlmt_p50` (Schneefallgrenze).
- Auflösung 1 km, neuer Modelllauf alle 3 h, Vorhersage bis 61 h. Die API liefert nur künftige Stunden; ein Rückvergleich mit Messungen ist nur möglich, wenn man Prognosen selbst aufhebt.
- Punkt je Gebiet: höchste eigene Schneestation (Rolle `schnee`), sonst der Bezugspunkt.
- Summen über 12/24/48 h; fehlt eine Stunde, ist der Zeitraum „keine Daten“ (nicht aufgefüllt). Die Spanne ist die Summe der stündlichen Perzentile (Näherung).
- cm-Angabe nur als gekennzeichnete Ableitung mit der Faustregel `ableitung_cm_pro_mm` aus der Konfiguration.
- Fällt die Quelle aus, steht im Qualitätsbericht „Prognose nicht abrufbar“ und in der App „Keine Prognose verfügbar“.

## G) Saisonverlauf der Schneehöhe (eingebaut seit 10.12.2026)

- Quelle: die langen Zeitreihen, die die Stationsdatei je Station nennt (`dataURLs`): LWD Tirol `…/smet/winter/…` (ca. 12 Monate, täglich aktualisiert), GeoSphere-Stationen `lawinen.at/smet/<land>/jahr/…`. Nur Hosts aus `erlaubte_smet_hosts`.
- Tageswert = Median aller gültigen Messungen des Kalendertags (Ortszeit) nach dem Ausreißerfilter; weniger als `min_messungen_pro_tag` Werte → Tag leer.
- Saisonbeginn laut Konfiguration (1. Oktober). Führende leere Tage werden weggelassen (Station misst noch keine Schneehöhe).
- Die Dateien sind groß (bis ca. 0,9 MB je Station) und ändern sich nur einmal täglich. Der Daten-Job lädt sie deshalb nur beim ersten Lauf des Tages und legt das Ergebnis im GitHub-Actions-Cache ab (Schlüssel `saison-JJJJ-MM-TT`).

"""Powder-Ampel: einfache, transparente Regel. Schwellen aus config -> "powder_ampel".

Regel (Werte aus der Konfiguration, hier mit Standardwerten):
- grau  : kein Schneezuwachs 24 h an einer eigenen Schneestation messbar
- weiss : Zuwachs 24 h < 10 cm
- gruen : Zuwachs 24 h >= 20 cm UND Wind max. 24 h < 40 km/h UND Temperatur deutlich unter 0 °C
          ("deutlich" = unter 0 °C minus Toleranzband "um 0 °C", Standard: unter -1 °C)
- gelb  : alles dazwischen (10–20 cm, starker Wind, Temperatur um/über 0 °C, Wind/Temperatur unbekannt)

Zusätzlich unabhängig: Warnstufe >= lawinen_hinweis_ab_stufe -> Lawinenhinweis.
Die Ampel bewertet nur den Schnee, nie die Sicherheit des Geländes.
"""
from __future__ import annotations

from typing import Dict, List, Optional


def _station_txt(s: dict) -> str:
    return f"{s['name']} ({s['seehoehe_m']} m)" if s.get("seehoehe_m") is not None else s["name"]


def compute(stations: List[dict], lawine_max: Optional[int], cfg: dict) -> Dict:
    gruen_cm = cfg["gruen_zuwachs_24h_cm"]
    gelb_cm = cfg["gelb_zuwachs_24h_cm"]
    wind_max = cfg["wind_max_24h_kmh"]
    t_max = cfg["temperatur_max_c"]
    t_band = cfg["temperatur_um_null_c"]

    gruende: List[Dict] = []

    # 1) Schneezuwachs: beste eigene Schneestation (Rolle "schnee"), keine Tal- oder Nachbarstationen
    snow = []
    for s in stations:
        if s.get("rolle") != "schnee":
            continue
        z = ((s.get("schnee") or {}).get("zuwachs") or {}).get("24") or {}
        if z.get("wert_cm") is not None:
            snow.append((round(z["wert_cm"]), s))  # in ganzen cm vergleichen, wie angezeigt
    best = max(snow, key=lambda x: x[0]) if snow else None

    # 2) Wind: höchstes 10-min-Mittel der letzten 24 h an Wind- und Schneestationen im Gebiet
    winds = [(s["wind"]["max_24h_kmh"], s) for s in stations
             if s.get("rolle") in ("wind", "schnee") and (s.get("wind") or {}).get("max_24h_kmh") is not None]
    wind = max(winds, key=lambda x: x[0]) if winds else None

    # 3) Temperatur: aktuell an der Station mit dem höchsten Zuwachs, sonst an der höchsten eigenen Station
    temp = None
    if best and (best[1].get("temperatur") or {}).get("aktuell_c") is not None:
        temp = (best[1]["temperatur"]["aktuell_c"], best[1])
    else:
        cands = [s for s in stations if s.get("rolle") in ("schnee", "wind")
                 and (s.get("temperatur") or {}).get("aktuell_c") is not None]
        if cands:
            s = max(cands, key=lambda x: x.get("seehoehe_m") or 0)
            temp = (s["temperatur"]["aktuell_c"], s)

    if best is None:
        stufe = "grau"
        gruende.append({"kriterium": "schnee", "ok": None,
                        "text": "Kein Schneezuwachs 24 h an einer eigenen Schneestation im Gebiet messbar"})
    else:
        z, s = best
        ok = z >= gruen_cm
        gruende.append({"kriterium": "schnee", "ok": ok, "kurz": f"{z:.0f} cm Neuschnee",
                        "text": f"Schneezuwachs 24 h max. {z:.0f} cm ({_station_txt(s)}) – grün ab {gruen_cm} cm, gelb ab {gelb_cm} cm"})

    if wind is None:
        gruende.append({"kriterium": "wind", "ok": None, "text": "Wind max. 24 h: keine Daten"})
    else:
        w, s = wind
        gruende.append({"kriterium": "wind", "ok": w < wind_max, "kurz": f"Wind bis {w:.0f} km/h",
                        "text": f"Wind max. 24 h {w:.0f} km/h (10-min-Mittel, {_station_txt(s)}) – Grenze {wind_max} km/h"})

    if temp is None:
        gruende.append({"kriterium": "temperatur", "ok": None, "text": "Temperatur: keine Daten"})
    else:
        t, s = temp
        if t < t_max - t_band:
            txt, ok = "unter 0 °C", True
        elif t <= t_max + t_band:
            txt, ok = "um 0 °C", False
        else:
            txt, ok = "über 0 °C", False
        gruende.append({"kriterium": "temperatur", "ok": ok, "kurz": f"{t:.0f} °C ({txt})",
                        "text": f"Temperatur jetzt {t:.1f} °C ({_station_txt(s)}) – {txt}"})

    if best is not None:
        z = best[0]
        if z < gelb_cm:
            stufe = "weiss"
        elif z >= gruen_cm and all(g["ok"] for g in gruende):
            stufe = "gruen"
        else:
            stufe = "gelb"

    hinweis = None
    ab = cfg["lawinen_hinweis_ab_stufe"]
    if lawine_max is not None and lawine_max >= ab:
        hinweis = (f"Warnstufe {lawine_max}: Viel Neuschnee heißt hier auch erhöhte Lawinengefahr abseits der Piste. "
                   "Die Ampel bewertet nur den Schnee, nicht die Sicherheit des Geländes.")
    return {"stufe": stufe, "gruende": gruende, "lawinen_hinweis": hinweis}

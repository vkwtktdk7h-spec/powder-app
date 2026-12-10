"""Schneefall-Prognose aus dem Ensemble-Modell von GeoSphere Austria.

Das ist ein MODELL, keine Messung. Das Modell liefert Schneefall als Wasseräquivalent
(kg/m² = mm), nicht als Neuschneehöhe. Eine cm-Angabe ist nur eine grobe Ableitung
mit einer Faustregel aus der Konfiguration und wird im Frontend so gekennzeichnet.
"""
from __future__ import annotations

import urllib.parse
from typing import Dict, List, Optional

PARAMETER = ["sf_p10", "sf_p50", "sf_p90", "snowlmt_p50"]


def url(cfg: dict, punkte: List[dict]) -> str:
    q = [("parameters", p) for p in PARAMETER]
    q += [("lat_lon", f"{p['lat']},{p['lon']}") for p in punkte]
    return cfg["url"] + "?" + urllib.parse.urlencode(q)


def _summe(werte: List[Optional[float]], n: int) -> Optional[float]:
    """Summe der ersten n Stunden; None, wenn Werte fehlen."""
    teil = werte[:n]
    if len(teil) < n or any(v is None for v in teil):
        return None
    return round(sum(teil), 1)


def zusammenfassen(feature: dict, timestamps: List[str], stunden: List[int]) -> Optional[dict]:
    """Summen p10/p50/p90 für die ersten x Stunden ab der ersten Zeitmarke.

    Die API liefert nur künftige Stunden; jede Zeitmarke steht für den Schneefall der
    Stunde davor. Fehlt ein Wert im Zeitraum, ist der Zeitraum None (nicht geschätzt).
    """
    par = (feature.get("properties") or {}).get("parameters") or {}
    if not all(k in par for k in PARAMETER) or not timestamps:
        return None
    zr = {}
    for h in stunden:
        p10, p50, p90 = (_summe(par[k]["data"], h) for k in ("sf_p10", "sf_p50", "sf_p90"))
        if p50 is None:
            zr[str(h)] = None
            continue
        # Perzentile werden pro Stunde gebildet; die Summe ist eine Näherung der Spannweite.
        zr[str(h)] = {"p10_mm": p10, "p50_mm": p50, "p90_mm": p90,
                      "bis": timestamps[h - 1] if len(timestamps) >= h else None}
    grenze = [v for v in par["snowlmt_p50"]["data"][:24] if v is not None]
    lon, lat = (feature.get("geometry") or {}).get("coordinates", [None, None])[:2]
    return {
        "von": timestamps[0],
        "zeitraeume": zr,
        "schneefallgrenze_24h_m": [round(min(grenze)), round(max(grenze))] if grenze else None,
        "gitterpunkt": {"lat": lat, "lon": lon},
    }


def lade(cfg: dict, gebiete: List[dict], fetch_json, qc: List[dict],
         punkte: Optional[Dict[str, dict]] = None) -> Dict[str, Optional[dict]]:
    """Eine Anfrage für alle Gebiete. Bei Fehler: alle None + Qualitätshinweis."""
    punkte = punkte or {a["id"]: a["bezugspunkt"] for a in gebiete}
    liste = [punkte[a["id"]] for a in gebiete]
    try:
        d = fetch_json(url(cfg, liste))
        feats = d["features"]
        ts = d["timestamps"]
        ref = d.get("reference_time")
    except Exception as e:  # noqa: BLE001 – Quelle ausgefallen → melden, nicht improvisieren
        qc.append({"station": None, "art": "quelle", "text": f"Prognose (GeoSphere Ensemble) nicht abrufbar: {e}"})
        return {a["id"]: None for a in gebiete}
    if len(feats) != len(gebiete):
        qc.append({"station": None, "art": "quelle", "text": "Prognose: Anzahl Punkte passt nicht zur Anfrage"})
        return {a["id"]: None for a in gebiete}
    out = {}
    for a, f in zip(gebiete, feats):
        z = zusammenfassen(f, ts, cfg["stunden"])
        if z:
            pk = punkte[a["id"]]
            z["punkt"] = {"station": pk.get("name"), "seehoehe_m": pk.get("seehoehe_m")}
            z.update({"modelllauf": ref, "quelle": cfg["quelle"], "quelle_url": cfg["quelle_url"],
                      "lizenz": cfg["lizenz"], "cm_pro_mm": cfg["ableitung_cm_pro_mm"]})
        out[a["id"]] = z
    return out

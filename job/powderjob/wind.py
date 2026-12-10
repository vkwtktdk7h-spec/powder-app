"""Ableitung: vorherrschende Windrichtung der letzten 24 h -> vermutliche Leehänge (Triebschnee).

Das ist KEINE Messung, sondern eine einfache Ableitung und wird in der App so gekennzeichnet.
- Es zählen nur 10-min-Mittel ab `mindestwind_kmh` (darunter wird kaum Schnee verfrachtet).
- Richtungen werden vektoriell gemittelt (gewichtet mit der Windgeschwindigkeit).
- Bündelung R (0..1): Länge des mittleren Einheitsvektors. Unter `min_buendelung` gilt der Wind als wechselhaft.
- Leeseite = Richtung, in die der Wind weht (Windrichtung + 180°).
"""
from __future__ import annotations

import math
from datetime import datetime, timedelta
from typing import Dict, List, Optional, Sequence

SEKTOREN = ["N", "NO", "O", "SO", "S", "SW", "W", "NW"]
CAAML = ["N", "NE", "E", "SE", "S", "SW", "W", "NW"]


def sektor(grad: float) -> int:
    return int(((grad % 360) + 22.5) // 45) % 8


def mittel_richtung(paare: Sequence[tuple]) -> Optional[Dict]:
    """paare: (geschwindigkeit_kmh, richtung_grad). -> {'grad', 'buendelung', 'n'}"""
    if not paare:
        return None
    sx = sy = sw = 0.0
    ux = uy = 0.0
    for v, d in paare:
        r = math.radians(d)
        sx += v * math.sin(r)
        sy += v * math.cos(r)
        sw += v
        ux += math.sin(r)
        uy += math.cos(r)
    grad = (math.degrees(math.atan2(sx, sy)) + 360) % 360
    buendelung = math.hypot(ux, uy) / len(paare)
    return {"grad": round(grad), "buendelung": round(buendelung, 2), "n": len(paare)}


def station_24h(times: Sequence[datetime], vw_kmh: Optional[Sequence[Optional[float]]],
                dw: Optional[Sequence[Optional[float]]], end: datetime, cfg: dict) -> Optional[Dict]:
    if not vw_kmh or not dw:
        return None
    start = end - timedelta(hours=24)
    alle = [(v, d) for t, v, d in zip(times, vw_kmh, dw) if start < t <= end and v is not None and d is not None]
    stark = [(v, d) for v, d in alle if v >= cfg["mindestwind_kmh"]]
    res = mittel_richtung(stark) or {"grad": None, "buendelung": None, "n": 0}
    res["n_gesamt"] = len(alle)
    return res


def ableitung(stationen: List[dict], cfg: dict) -> Dict:
    """Fasst die Windstationen eines Gebiets zusammen und leitet die vermutliche Leeseite ab."""
    quellen = []
    paare = []
    for s in stationen:
        w24 = (s.get("wind") or {}).get("richtung_24h")
        if s.get("rolle") not in ("wind", "schnee") or not w24 or not w24.get("n"):
            continue
        quellen.append({"station": s["name"], "seehoehe_m": s.get("seehoehe_m"), "grad": w24["grad"],
                        "buendelung": w24["buendelung"], "n": w24["n"]})
        # Jede Station gleich gewichtet: ihr Mittel als ein Vektor (Länge = Bündelung)
        paare.append((w24["buendelung"] or 0, w24["grad"]))
    basis = {"art": "ableitung", "quellen": quellen, "mindestwind_kmh": cfg["mindestwind_kmh"]}
    if not any(s.get("rolle") in ("wind", "schnee") and (s.get("wind") or {}).get("richtung_24h") for s in stationen):
        return {**basis, "status": "keine_daten", "text": "Keine Windmessung im Gebiet – keine Ableitung möglich."}
    n_stark = sum(q["n"] for q in quellen)
    if n_stark < cfg["min_werte"]:
        return {**basis, "status": "kaum_wind",
                "text": f"In den letzten 24 h kaum transportfähiger Wind (10-min-Mittel ≥ {cfg['mindestwind_kmh']} km/h) gemessen."}
    sx = sum(b * math.sin(math.radians(d)) for b, d in paare)
    sy = sum(b * math.cos(math.radians(d)) for b, d in paare)
    grad = (math.degrees(math.atan2(sx, sy)) + 360) % 360
    buendelung = math.hypot(sx, sy) / len(paare)
    if buendelung < cfg["min_buendelung"]:
        return {**basis, "status": "wechselhaft", "grad": round(grad), "buendelung": round(buendelung, 2),
                "text": "Windrichtung in den letzten 24 h wechselhaft – keine eindeutige Leeseite ableitbar."}
    aus = sektor(grad)
    lee = (aus + 4) % 8
    lee_bereich = [SEKTOREN[(lee - 1) % 8], SEKTOREN[lee], SEKTOREN[(lee + 1) % 8]]
    return {**basis, "status": "ok", "grad": round(grad), "buendelung": round(buendelung, 2),
            "aus": SEKTOREN[aus], "lee": SEKTOREN[lee], "lee_bereich": lee_bereich,
            "lee_caaml": [CAAML[(lee - 1) % 8], CAAML[lee], CAAML[(lee + 1) % 8]],
            "text": f"Wind der letzten 24 h vorwiegend aus {SEKTOREN[aus]} → Triebschnee vermutlich in Leehängen "
                    f"Richtung {SEKTOREN[lee]} ({', '.join(lee_bereich)}). Ableitung aus Windmessungen, keine Beobachtung."}

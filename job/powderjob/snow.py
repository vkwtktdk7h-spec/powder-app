"""Schneehöhen-Zuwachs aus Zeitreihen der Gesamtschneehöhe.

Vorgehen (alle Schwellen aus config/gebiete.json -> "neuschnee"):
1. Rohwerte in cm. Fehlwerte (nodata) bleiben Fehlwerte.
2. Ausreißer markieren (nicht ersetzen):
   - negativ  -> Schneehöhe < 0
   - zu_hoch  -> Schneehöhe > max_schneehoehe_cm
   - sprung   -> Wert weicht um mehr als ausreisser_schwelle_cm vom Median der
                 übrigen Werte im Fenster ±ausreisser_fenster_min/2 ab
                 (fängt einzelne Spitzen ab, ohne echte Stufen dauerhaft zu verwerfen).
3. Geglättete Schneehöhe:
   - "jetzt" (letzter Messzeitpunkt T): Median der gültigen Werte in (T - glaettung_jetzt_fenster_min, T].
     Kurzes Fenster, damit der Wert bei starkem Schneefall nicht hinterherhinkt (Verzug ca. 1/2 Fenster).
   - "vor x h": Median der gültigen Werte im zentrierten Fenster T-x ± glaettung_fenster_min/2 (kein Verzug).
   Jeweils mindestens glaettung_min_werte Werte, sonst kein Wert.
4. Zuwachs x h = geglättet(T_jetzt) - geglättet(T_jetzt - x h).
   T_jetzt = Zeitpunkt des letzten gültigen Werts.
5. |Zuwachs| < rauschen_cm -> Status "rauschen" (≈ 0, im Messrauschen).
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta
from statistics import median
from typing import Dict, List, Optional, Sequence


@dataclass
class Flag:
    time: datetime
    value: Optional[float]
    reason: str


def mark_outliers(times: Sequence[datetime], values_cm: Sequence[Optional[float]], cfg: dict) -> List[Optional[str]]:
    """Gibt pro Wert None (ok) oder einen Grund zurück."""
    n = len(values_cm)
    reasons: List[Optional[str]] = [None] * n
    max_hs = cfg["max_schneehoehe_cm"]
    for k, v in enumerate(values_cm):
        if v is None:
            continue
        if v < 0:
            reasons[k] = "negativ"
        elif v > max_hs:
            reasons[k] = "zu_hoch"

    half = timedelta(minutes=cfg["ausreisser_fenster_min"] / 2)
    thr = cfg["ausreisser_schwelle_cm"]
    lo = 0
    hi = 0
    for k in range(n):
        v = values_cm[k]
        if v is None or reasons[k] is not None:
            continue
        t = times[k]
        while times[lo] < t - half:
            lo += 1
        if hi < k:
            hi = k
        while hi + 1 < n and times[hi + 1] <= t + half:
            hi += 1
        neigh = [values_cm[j] for j in range(lo, hi + 1)
                 if j != k and values_cm[j] is not None and reasons[j] not in ("negativ", "zu_hoch")]
        if len(neigh) < 2:
            continue
        if abs(v - median(neigh)) > thr:
            reasons[k] = "sprung"
    return reasons


def smoothed_at(times: Sequence[datetime], values: Sequence[Optional[float]], reasons: Sequence[Optional[str]],
                t: datetime, window_min: float, min_count: int, centered: bool = False) -> Optional[float]:
    if centered:
        start, end = t - timedelta(minutes=window_min / 2), t + timedelta(minutes=window_min / 2)
        vals = [v for tt, v, r in zip(times, values, reasons) if start <= tt <= end and v is not None and r is None]
    else:
        start = t - timedelta(minutes=window_min)
        vals = [v for tt, v, r in zip(times, values, reasons) if start < tt <= t and v is not None and r is None]
    if len(vals) < min_count:
        return None
    return median(vals)


def increments(times: Sequence[datetime], values_cm: Sequence[Optional[float]], cfg: dict) -> Dict:
    """Berechnet aktuelle geglättete Schneehöhe und Zuwächse."""
    reasons = mark_outliers(times, values_cm, cfg)
    valid_idx = [k for k, (v, r) in enumerate(zip(values_cm, reasons)) if v is not None and r is None]
    flags = [{"t": times[k].isoformat().replace("+00:00", "Z"), "wert_cm": round(values_cm[k], 1), "grund": reasons[k]}
             for k in range(len(times)) if reasons[k] is not None]
    result: Dict = {"hs_cm": None, "measured_at": None, "zuwachs": {}, "ausreisser": flags}
    if not valid_idx:
        for h in cfg["zeitraeume_h"]:
            result["zuwachs"][str(h)] = {"wert_cm": None, "status": "keine_daten"}
        return result

    t_now = times[valid_idx[-1]]
    w = cfg["glaettung_fenster_min"]
    mc = cfg["glaettung_min_werte"]
    hs_now = smoothed_at(times, values_cm, reasons, t_now, cfg.get("glaettung_jetzt_fenster_min", w), mc)
    result["hs_cm"] = None if hs_now is None else round(hs_now, 1)
    result["measured_at"] = t_now.isoformat().replace("+00:00", "Z")
    first_t = times[0]
    for h in cfg["zeitraeume_h"]:
        t_then = t_now - timedelta(hours=h)
        entry: Dict = {"wert_cm": None, "status": "keine_daten", "von": t_then.isoformat().replace("+00:00", "Z")}
        if t_then - timedelta(minutes=w / 2) < first_t:
            entry["status"] = "zeitreihe_zu_kurz"
            result["zuwachs"][str(h)] = entry
            continue
        if hs_now is None:
            result["zuwachs"][str(h)] = entry
            continue
        hs_then = smoothed_at(times, values_cm, reasons, t_then, w, mc, centered=True)
        if hs_then is None:
            result["zuwachs"][str(h)] = entry
            continue
        d = hs_now - hs_then
        n_flag = sum(1 for tt, r in zip(times, reasons) if r is not None and t_then - timedelta(minutes=w / 2) <= tt <= t_now)
        entry.update({
            "wert_cm": round(d, 1),
            "status": "rauschen" if abs(d) < cfg["rauschen_cm"] else "ok",
            "ausreisser_im_zeitraum": n_flag,
        })
        result["zuwachs"][str(h)] = entry
    return result

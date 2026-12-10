"""Saisonverlauf der Schneehöhe: ein Wert pro Tag und Station.

Quelle ist die lange Zeitreihe aus der Stationsdatei (LWD Tirol „winter“, sonst „jahr“), die einmal am
Tag aktualisiert wird. Damit der Server nicht alle 15 Minuten große Dateien liefern muss, wird das
Ergebnis pro Tag zwischengespeichert (GitHub-Actions-Cache, siehe Workflow).

Tageswert = Median aller gültigen Messungen des Kalendertags (Ortszeit), nach Ausreißerfilter.
Tage mit zu wenigen Messungen bleiben leer (None) – es wird nichts aufgefüllt.
"""
from __future__ import annotations

import json
from datetime import date, datetime
from pathlib import Path
from statistics import median
from typing import Dict, List, Optional, Sequence
from zoneinfo import ZoneInfo

from . import snow


def saison_url(feature: dict, allowed_hosts: Sequence[str]) -> Optional[str]:
    """Längere Zeitreihe laut Stationsdatei: LWD Tirol „…/winter/…“ (ca. 12 Monate),
    GeoSphere-Stationen über lawinen.at „…/jahr/…“. Nur erlaubte Hosts."""
    urls = [u for u in (feature.get("properties", {}).get("dataURLs") or [])
            if "://" in u and u.split("/")[2] in allowed_hosts]
    for teil in ("/winter/", "/jahr/"):
        for u in urls:
            if teil in u and u.endswith((".smet", ".smet.gz")):
                return u
    return None


def saisonstart(heute: date, monat: int, tag: int) -> date:
    """Beginn der laufenden Saison: z. B. 1. Oktober; im Frühjahr der Oktober des Vorjahres."""
    s = date(heute.year, monat, tag)
    return s if heute >= s else date(heute.year - 1, monat, tag)


def tageswerte(times: Sequence[datetime], hs_cm: Sequence[Optional[float]], reasons: Sequence[Optional[str]],
               start: date, bis: date, tz: ZoneInfo, min_werte: int) -> List[list]:
    """[[JJJJ-MM-TT, cm oder None], …] für jeden Tag von start bis bis (inklusive)."""
    tage: Dict[date, List[float]] = {}
    for t, v, r in zip(times, hs_cm, reasons):
        if v is None or r is not None:
            continue
        d = t.astimezone(tz).date()
        if start <= d <= bis:
            tage.setdefault(d, []).append(v)
    out = []
    d = start
    while d <= bis:
        w = tage.get(d, [])
        out.append([d.isoformat(), round(median(w), 1) if len(w) >= min_werte else None])
        d = date.fromordinal(d.toordinal() + 1)
    # führende leere Tage (Station noch nicht in Betrieb / vor Saisonbeginn ohne Schnee-Messung) kürzen
    while out and out[0][1] is None:
        out.pop(0)
    return out


def berechne(sm, hs_series, cfg_saison: dict, cfg_neuschnee: dict, heute: date, tz: ZoneInfo) -> Optional[List[list]]:
    if sm is None or hs_series is None or not sm.times:
        return None
    reasons = snow.mark_outliers(sm.times, hs_series, cfg_neuschnee)
    start = saisonstart(heute, cfg_saison["beginn_monat"], cfg_saison["beginn_tag"])
    bis = date.fromordinal(heute.toordinal() - 1)  # die Jahresdatei endet um Mitternacht
    werte = tageswerte(sm.times, hs_series, reasons, start, bis, tz, cfg_saison["min_messungen_pro_tag"])
    return werte or None


def cache_lesen(cache_dir: Optional[Path], heute: date) -> Optional[Dict[str, list]]:
    if not cache_dir:
        return None
    f = cache_dir / f"saison-{heute.isoformat()}.json"
    if f.exists():
        try:
            return json.loads(f.read_text(encoding="utf-8"))
        except ValueError:
            return None
    return None


def cache_schreiben(cache_dir: Optional[Path], heute: date, daten: Dict[str, list]) -> None:
    if not cache_dir:
        return
    cache_dir.mkdir(parents=True, exist_ok=True)
    for alt in cache_dir.glob("saison-*.json"):
        alt.unlink()
    (cache_dir / f"saison-{heute.isoformat()}.json").write_text(
        json.dumps(daten, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")

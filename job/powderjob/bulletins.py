"""Lawinenlagebericht (CAAML v6 JSON) -> kompakte Darstellung pro Mikroregion."""
from __future__ import annotations

import re
from datetime import datetime, timezone
from typing import Dict, List, Optional, Tuple

STUFEN = {"low": 1, "moderate": 2, "considerable": 3, "high": 4, "very_high": 5}


def _t(s: Optional[str]) -> Optional[datetime]:
    if not s:
        return None
    s = s.replace("Z", "+00:00")
    return datetime.fromisoformat(s).astimezone(timezone.utc)


def _iso(t: Optional[datetime]) -> Optional[str]:
    return None if t is None else t.isoformat().replace("+00:00", "Z")


def clean_text(s) -> Optional[str]:
    if s is None:
        return None
    if isinstance(s, dict):
        s = s.get("comment") or s.get("highlights")
    if not isinstance(s, str):
        return None
    s = re.sub(r"<br\s*/?>", "\n", s, flags=re.I)
    s = re.sub(r"<[^>]+>", "", s)
    s = re.sub(r"\n\s*\n+", "\n\n", s)
    return s.strip() or None


def _bound(elev: Optional[dict], key: str) -> Optional[str]:
    if not elev:
        return None
    v = elev.get(key)
    return None if v is None else str(v)


def summarize_ratings(ratings: List[dict]) -> Dict:
    """Stufe oberhalb/unterhalb der Höhengrenze, getrennt nach Tageszeit."""
    rows = []
    for r in ratings:
        lvl = STUFEN.get(r.get("mainValue"))
        rows.append({
            "stufe": lvl,
            "wert": r.get("mainValue"),
            "hoehe_unten": _bound(r.get("elevation"), "lowerBound"),
            "hoehe_oben": _bound(r.get("elevation"), "upperBound"),
            "zeitraum": r.get("validTimePeriod") or "all_day",
        })

    def band(period_rows: List[dict]) -> Dict:
        ob = [x["stufe"] for x in period_rows if x["stufe"] and (x["hoehe_unten"] or not x["hoehe_oben"])]
        un = [x["stufe"] for x in period_rows if x["stufe"] and (x["hoehe_oben"] or not x["hoehe_unten"])]
        grenzen = {x["hoehe_unten"] for x in period_rows if x["hoehe_unten"]} | {x["hoehe_oben"] for x in period_rows if x["hoehe_oben"]}
        return {
            "oben": max(ob) if ob else None,
            "unten": max(un) if un else None,
            "grenze": sorted(grenzen)[0] if len(grenzen) == 1 else (sorted(grenzen) if grenzen else None),
            "max": max([x for x in ob + un if x], default=None),
        }

    periods = {x["zeitraum"] for x in rows}
    has_split = bool(periods & {"earlier", "later"})
    out: Dict = {"eintraege": rows, "tageszeit_unterschiedlich": False}
    if has_split:
        early = [x for x in rows if x["zeitraum"] in ("all_day", "earlier")]
        late = [x for x in rows if x["zeitraum"] in ("all_day", "later")]
        out["vormittag"] = band(early)
        out["nachmittag"] = band(late)
        out["tageszeit_unterschiedlich"] = out["vormittag"] != out["nachmittag"]
        total = band(rows)
    else:
        total = band(rows)
    out.update(total)
    return out


def summarize_bulletin(b: dict, region_id: str, region_name: Optional[str], quelle: str, now: datetime) -> Dict:
    vt = b.get("validTime") or {}
    start, end = _t(vt.get("startTime")), _t(vt.get("endTime"))
    problems = []
    for p in b.get("avalancheProblems") or []:
        problems.append({
            "typ": p.get("problemType"),
            "expositionen": p.get("aspects") or [],
            "hoehe_unten": _bound(p.get("elevation"), "lowerBound"),
            "hoehe_oben": _bound(p.get("elevation"), "upperBound"),
            "zeitraum": p.get("validTimePeriod") or "all_day",
            "stabilitaet": p.get("snowpackStability"),
            "haeufigkeit": p.get("frequency"),
            "groesse": p.get("avalancheSize"),
            "stufe": STUFEN.get(p.get("dangerRatingValue")),
            "kommentar": clean_text(p.get("comment")),
        })
    tendency = []
    for t in b.get("tendency") or []:
        tvt = t.get("validTime") or {}
        tendency.append({
            "typ": t.get("tendencyType"),
            "text": clean_text(t.get("highlights") or t.get("comment")),
            "gueltig_von": _iso(_t(tvt.get("startTime"))),
            "gueltig_bis": _iso(_t(tvt.get("endTime"))),
        })
    act = b.get("avalancheActivity") or {}
    texte = {
        "highlights": clean_text(b.get("highlights")),
        "lawinenaktivitaet_titel": clean_text(act.get("highlights")),
        "lawinenaktivitaet": clean_text(act.get("comment")),
        "schneedecke": clean_text(b.get("snowpackStructure")),
        "wetter": clean_text(b.get("weatherForecast")),
    }
    return {
        "region_id": region_id,
        "region_name": region_name,
        "quelle": quelle,
        "sprache": b.get("lang"),
        "bulletin_id": b.get("bulletinID"),
        "veroeffentlicht": _iso(_t(b.get("publicationTime"))),
        "gueltig_von": _iso(start),
        "gueltig_bis": _iso(end),
        "abgelaufen": bool(end and now >= end),
        "noch_nicht_gueltig": bool(start and now < start),
        "ausserplanmaessig": bool(b.get("unscheduled")),
        "gefahr": summarize_ratings(b.get("dangerRatings") or []),
        "probleme": problems,
        "tendenz": tendency,
        "texte": texte,
    }


def find_bulletin(docs: List[Tuple[str, dict]], region_id: str, now: datetime) -> Optional[Tuple[str, dict]]:
    """Sucht in allen geladenen Berichten den, der die Region enthält.
    Bevorzugt einen jetzt gültigen, sonst den zuletzt veröffentlichten."""
    cands = []
    for quelle, doc in docs:
        for b in doc.get("bulletins") or []:
            if any(r.get("regionID") == region_id for r in b.get("regions") or []):
                cands.append((quelle, b))
    if not cands:
        return None

    def key(qb):
        b = qb[1]
        vt = b.get("validTime") or {}
        s, e = _t(vt.get("startTime")), _t(vt.get("endTime"))
        valid_now = bool(s and e and s <= now < e)
        pub = _t(b.get("publicationTime")) or datetime.min.replace(tzinfo=timezone.utc)
        return (valid_now, pub)

    return max(cands, key=key)

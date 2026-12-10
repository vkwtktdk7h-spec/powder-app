"""Aufbereitung einer Station: Stationsdatei (linea.geojson) + SMET-Zeitreihe."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from statistics import median
from typing import Dict, List, Optional, Sequence

from . import snow, wind as windmod
from .smet import Smet

KMH = 3.6


def iso(t: Optional[datetime]) -> Optional[str]:
    return None if t is None else t.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


def smet_basename(url: str) -> str:
    name = url.rstrip("/").split("/")[-1]
    for suf in (".smet.gz", ".smet"):
        if name.endswith(suf):
            return name[: -len(suf)]
    return name


def smet_keys(url: str) -> List[str]:
    """Schlüssel einer Wochen-URL: Kürzel ("OBER1") und Kürzel mit Landesordner ("tir/OBER1").
    Beispiel: https://lawinen.at/smet/tir/woche/OBER1.smet.gz -> ["OBER1", "tir/OBER1"]."""
    parts = url.rstrip("/").split("/")
    base = smet_basename(url)
    keys = [base]
    if len(parts) >= 3 and parts[-2] == "woche":
        keys.append(f"{parts[-3]}/{base}")
    return keys


class Resolver:
    """Findet Stationen über Feature-ID oder SMET-Schlüssel. Mehrdeutige Schlüssel werden abgelehnt."""

    def __init__(self, linea: dict):
        self.by_id: Dict[str, dict] = {}
        self.by_key: Dict[str, List[dict]] = {}
        for f in linea.get("features", []):
            if f.get("id") is not None:
                self.by_id[str(f["id"])] = f
            for u in f.get("properties", {}).get("dataURLs") or []:
                if "/woche/" in u:
                    for k in smet_keys(u):
                        lst = self.by_key.setdefault(k, [])
                        if f not in lst:
                            lst.append(f)

    def resolve(self, ref: str):
        """-> (feature, None) oder (None, Fehlertext)"""
        if ref in self.by_id:
            return self.by_id[ref], None
        c = self.by_key.get(ref) or []
        if len(c) == 1:
            return c[0], None
        if not c:
            return None, f"Station '{ref}' nicht in der Stationsdatei gefunden"
        opts = ", ".join(f"{f['properties'].get('name')} ({[k for u in f['properties']['dataURLs'] if '/woche/' in u for k in smet_keys(u)][-1]})" for f in c)
        return None, f"Station '{ref}' ist mehrdeutig: {opts}. Bitte in der Konfiguration eindeutig angeben."


def week_url(feature: dict, allowed_hosts: Sequence[str]) -> Optional[str]:
    for u in feature.get("properties", {}).get("dataURLs") or []:
        host = u.split("/")[2] if "://" in u else ""
        if "/woche/" in u and host in allowed_hosts:
            return u
    return None


def _unit(sm: Smet, field: str) -> Optional[str]:
    return sm.units.get(field)


def hs_cm_series(sm: Smet, qc: List[dict], ref: str) -> Optional[List[Optional[float]]]:
    col = sm.column("HS")
    if col is None:
        return None
    u = _unit(sm, "HS")
    if u in (None, "m"):
        f = 100.0
    elif u == "cm":
        f = 1.0
    else:
        qc.append({"station": ref, "art": "einheit", "text": f"Unbekannte Einheit für HS: {u}; Schneehöhe verworfen"})
        return None
    return [None if v is None else v * f for v in col]


def ta_c_series(sm: Smet, qc: List[dict], ref: str, cfg_p: dict) -> Optional[List[Optional[float]]]:
    col = sm.column("TA")
    if col is None:
        return None
    u = _unit(sm, "TA")
    if u in (None, "K"):
        off = -273.15
    elif u in ("C", "°C", "degC"):
        off = 0.0
    else:
        qc.append({"station": ref, "art": "einheit", "text": f"Unbekannte Einheit für TA: {u}; Temperatur verworfen"})
        return None
    out: List[Optional[float]] = []
    n_bad = 0
    for v in col:
        if v is None:
            out.append(None)
            continue
        c = v + off
        if c < cfg_p["temperatur_min_c"] or c > cfg_p["temperatur_max_c"]:
            n_bad += 1
            out.append(None)
        else:
            out.append(c)
    if n_bad:
        qc.append({"station": ref, "art": "plausibilitaet", "text": f"{n_bad} Temperaturwerte außerhalb [{cfg_p['temperatur_min_c']}, {cfg_p['temperatur_max_c']}] °C verworfen"})
    return out


def wind_kmh_series(sm: Smet, field: str, qc: List[dict], ref: str, cfg_p: dict) -> Optional[List[Optional[float]]]:
    col = sm.column(field)
    if col is None:
        return None
    u = _unit(sm, field)
    if u not in (None, "m/s"):
        qc.append({"station": ref, "art": "einheit", "text": f"Unbekannte Einheit für {field}: {u}; Wind verworfen"})
        return None
    out: List[Optional[float]] = []
    n_bad = 0
    for v in col:
        if v is None:
            out.append(None)
            continue
        k = v * KMH
        if k < 0 or k > cfg_p["wind_max_kmh"]:
            n_bad += 1
            out.append(None)
        else:
            out.append(k)
    if n_bad:
        qc.append({"station": ref, "art": "plausibilitaet", "text": f"{n_bad} Werte {field} unplausibel, verworfen"})
    return out


def _last(times: Sequence[datetime], vals: Optional[Sequence[Optional[float]]]):
    if not vals:
        return None, None
    for t, v in zip(reversed(times), reversed(vals)):
        if v is not None:
            return v, t
    return None, None


def _window(times, vals, start: datetime, end: datetime) -> List[float]:
    if not vals:
        return []
    return [v for t, v in zip(times, vals) if start < t <= end and v is not None]


def _r(v: Optional[float], nd: int = 1) -> Optional[float]:
    return None if v is None else round(v, nd)


def hourly_series(times, cols: Dict[str, Optional[List[Optional[float]]]], end: datetime, hours: int = 72) -> Dict:
    """Stundenmedian der letzten `hours` Stunden (nur zur Darstellung im Diagramm)."""
    end_h = end.replace(minute=0, second=0, microsecond=0)
    start_h = end_h - timedelta(hours=hours)
    buckets: Dict[datetime, Dict[str, List[float]]] = {}
    for k, t in enumerate(times):
        if t <= start_h or t > end_h + timedelta(hours=1):
            continue
        h = (t - timedelta(microseconds=1)).replace(minute=0, second=0, microsecond=0) + timedelta(hours=1)
        b = buckets.setdefault(h, {})
        for name, col in cols.items():
            if col is not None and col[k] is not None:
                b.setdefault(name, []).append(col[k])
    hrs = sorted(buckets)
    out: Dict = {"t": [iso(h) for h in hrs]}
    for name, col in cols.items():
        if col is None:
            continue
        out[name] = [_r(median(buckets[h][name])) if buckets[h].get(name) else None for h in hrs]
    return out


def frozen_wind(times, vw, vw_max, now_t: datetime, hours: float) -> bool:
    """True, wenn Wind (und Böe) über `hours` Stunden konstant 0 ist (Sensor vermutlich vereist/defekt)."""
    start = now_t - timedelta(hours=hours)
    w = _window(times, vw, start, now_t)
    if len(w) < 6:
        return False
    if any(v > 0 for v in w):
        return False
    g = _window(times, vw_max, start, now_t)
    return not any(v > 0 for v in g)


def linea_values(props: dict) -> Dict:
    """Werte direkt aus der Stationsdatei (Einheiten umgerechnet)."""
    def m2cm(x):
        return None if x is None else round(x * 100, 1)

    def k2c(x):
        return None if x is None else round(x - 273.15, 1)

    def ms2kmh(x):
        return None if x is None else round(x * KMH, 1)

    return {
        "measured_at": props.get("date"),
        "hs_cm": m2cm(props.get("HS")),
        "hsd_cm": {h: m2cm(props.get(f"HSD_{h}")) for h in ("6", "24", "48", "72")},
        "ta_c": k2c(props.get("TA")),
        "ta_max_c": k2c(props.get("TA_MAX")),
        "ta_min_c": k2c(props.get("TA_MIN")),
        "vw_kmh": ms2kmh(props.get("VW")),
        "vw_max_kmh": ms2kmh(props.get("VW_MAX")),
        "dw_grad": props.get("DW"),
    }


def process_station(ref: str, feature: dict, sm: Optional[Smet], smet_err: Optional[str], cfg: dict,
                    qc: List[dict]) -> Dict:
    p = feature.get("properties", {})
    coords = feature.get("geometry", {}).get("coordinates") or [None, None]
    alt = coords[2] if len(coords) > 2 else p.get("altitude")
    lv = linea_values(p)
    out: Dict = {
        "ref": ref,
        "id": feature.get("id"),
        "name": p.get("name"),
        "betreiber": p.get("operator"),
        "betreiber_link": p.get("operatorLink"),
        "lizenz": p.get("operatorLicense"),
        "lizenz_link": p.get("operatorLicenseLink"),
        "seehoehe_m": None if alt is None else round(float(alt)),
        "lon": coords[0],
        "lat": coords[1],
        "region_stationsdatei": p.get("microRegionID"),
        "zeitreihe": sm is not None,
        "zeitreihe_fehler": smet_err,
        "stationsdatei": lv,
    }
    ncfg = cfg["neuschnee"]
    pcfg = cfg["plausibilitaet"]

    if sm is None or not sm.times:
        # Nur Werte aus der Stationsdatei; keine Zuwächse berechnen
        out["schnee"] = None if lv["hs_cm"] is None else {
            "hs_cm": lv["hs_cm"], "measured_at": lv["measured_at"], "quelle": "stationsdatei",
            "zuwachs": {str(h): {"wert_cm": None, "status": "keine_zeitreihe"} for h in ncfg["zeitraeume_h"]},
            "hsd_stationsdatei_cm": lv["hsd_cm"], "ausreisser": [],
        }
        out["temperatur"] = None if lv["ta_c"] is None else {
            "aktuell_c": lv["ta_c"], "measured_at": lv["measured_at"], "quelle": "stationsdatei",
            "min_24h_c": None, "max_24h_c": None}
        out["wind"] = None if lv["vw_kmh"] is None else {
            "aktuell_kmh": lv["vw_kmh"], "boe_kmh": lv["vw_max_kmh"], "richtung_grad": lv["dw_grad"],
            "measured_at": lv["measured_at"], "quelle": "stationsdatei", "max_24h_kmh": None, "max_boe_24h_kmh": None}
        out["serie"] = None
        return out

    times = sm.times
    hs = hs_cm_series(sm, qc, ref)
    ta = ta_c_series(sm, qc, ref, pcfg)
    vw = wind_kmh_series(sm, "VW", qc, ref, pcfg)
    vwx = wind_kmh_series(sm, "VW_MAX", qc, ref, pcfg)
    dw = sm.column("DW")

    # Schnee
    if hs is not None and any(v is not None for v in hs):
        inc = snow.increments(times, hs, ncfg)
        if inc["ausreisser"]:
            qc.append({"station": ref, "art": "ausreisser",
                       "text": f"{len(inc['ausreisser'])} Schneehöhenwerte als Ausreißer markiert",
                       "details": inc["ausreisser"][-10:]})
        schnee = {
            "hs_cm": inc["hs_cm"], "measured_at": inc["measured_at"], "quelle": "zeitreihe",
            "zuwachs": inc["zuwachs"], "ausreisser": inc["ausreisser"][-20:],
            "hsd_stationsdatei_cm": lv["hsd_cm"], "abgleich": [],
        }
        # Abgleich mit HSD aus der Stationsdatei, wenn beide denselben Zeitpunkt beschreiben
        if lv["measured_at"] and inc["measured_at"]:
            t_l = datetime.fromisoformat(lv["measured_at"].replace("Z", "+00:00"))
            t_s = datetime.fromisoformat(inc["measured_at"].replace("Z", "+00:00"))
            if abs((t_l - t_s).total_seconds()) <= 15 * 60:
                for h in ("6", "24", "48", "72"):
                    a = lv["hsd_cm"].get(h)
                    b = (inc["zuwachs"].get(h) or {}).get("wert_cm")
                    if a is None or b is None:
                        continue
                    diff = round(b - a, 1)
                    ok = abs(diff) <= ncfg["abgleich_hsd_toleranz_cm"]
                    schnee["abgleich"].append({"stunden": int(h), "eigen_cm": b, "stationsdatei_cm": a, "differenz_cm": diff, "ok": ok})
                    if not ok:
                        qc.append({"station": ref, "art": "abgleich_hsd",
                                   "text": f"Zuwachs {h} h: eigene Berechnung {b} cm, Stationsdatei HSD_{h} {a} cm (Differenz {diff} cm)"})
            else:
                schnee["abgleich_hinweis"] = "Zeitpunkte von Stationsdatei und Zeitreihe weichen ab, kein Abgleich"
        out["schnee"] = schnee
    else:
        out["schnee"] = None

    # Temperatur
    if ta is not None:
        v, t = _last(times, ta)
        if v is not None:
            w = _window(times, ta, t - timedelta(hours=24), t)
            out["temperatur"] = {"aktuell_c": _r(v), "measured_at": iso(t), "quelle": "zeitreihe",
                                 "min_24h_c": _r(min(w)) if w else None, "max_24h_c": _r(max(w)) if w else None}
        else:
            out["temperatur"] = None
    else:
        out["temperatur"] = None

    # Wind
    out["wind"] = None
    if vw is not None:
        v, t = _last(times, vw)
        if v is not None:
            if frozen_wind(times, vw, vwx, t, pcfg["wind_eingefroren_stunden"]):
                qc.append({"station": ref, "art": "plausibilitaet",
                           "text": f"Wind seit mindestens {pcfg['wind_eingefroren_stunden']} h konstant 0 – Sensor vermutlich vereist, Werte ausgeblendet"})
                out["wind"] = {"verdacht": "eingefroren", "measured_at": iso(t),
                               "text": f"Wind seit ≥ {pcfg['wind_eingefroren_stunden']} h konstant 0 km/h – Sensor vermutlich vereist. Werte ausgeblendet."}
                vw = None
                vwx = None
            else:
                g, _ = _last(times, vwx) if vwx else (None, None)
                d, _ = _last(times, dw) if dw else (None, None)
                w = _window(times, vw, t - timedelta(hours=24), t)
                wx = _window(times, vwx, t - timedelta(hours=24), t) if vwx else []
                out["wind"] = {"aktuell_kmh": _r(v, 0), "boe_kmh": _r(g, 0), "richtung_grad": None if d is None else round(d),
                               "measured_at": iso(t), "quelle": "zeitreihe",
                               "max_24h_kmh": _r(max(w), 0) if w else None,
                               "max_boe_24h_kmh": _r(max(wx), 0) if wx else None,
                               "richtung_24h": windmod.station_24h(times, vw, dw, t, cfg["triebschnee"])}

    hs_valid = None
    if hs is not None:
        reasons = snow.mark_outliers(times, hs, ncfg)
        hs_valid = [v if r is None else None for v, r in zip(hs, reasons)]
    out["serie"] = hourly_series(times, {"hs_cm": hs_valid, "ta_c": ta, "vw_kmh": vw}, times[-1])
    return out

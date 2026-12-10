"""Daten-Job: lädt Stationen, Zeitreihen und Lageberichte und schreibt kompakte JSONs.

Aufruf:  python -m powderjob.build --config ../config/gebiete.json --out ../web/data
"""
from __future__ import annotations

import argparse
import json
import sys
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Dict, List, Optional, Tuple
from zoneinfo import ZoneInfo

from . import ampel, bulletins, prognose, regions, saison, smet, stations, wind

UA = "powder-lawinen-app/1.0 (+GitHub Actions; nicht-kommerziell)"
VIENNA = ZoneInfo("Europe/Vienna")


def log(msg: str) -> None:
    print(msg, file=sys.stderr, flush=True)


def fetch(url: str, timeout: int = 30, retries: int = 2) -> bytes:
    last: Optional[Exception] = None
    for attempt in range(retries + 1):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept-Encoding": "identity"})
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return r.read()
        except urllib.error.HTTPError as e:
            if e.code == 404:
                raise
            last = e
        except Exception as e:  # Netzwerkfehler
            last = e
        time.sleep(1.5 * (attempt + 1))
    raise last  # type: ignore[misc]


def fetch_json(url: str) -> dict:
    return json.loads(fetch(url).decode("utf-8"))


def iso(t: datetime) -> str:
    return t.astimezone(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def load_bulletins(cfg: dict, now: datetime, qc: List[dict]) -> List[Tuple[str, dict]]:
    docs: List[Tuple[str, dict]] = []
    q = cfg["quellen"]
    try:
        docs.append(("Lawinenwarndienst Tirol (Euregio, avalanche.report)", fetch_json(q["bericht_euregio"])))
    except Exception as e:
        qc.append({"station": None, "art": "quelle", "text": f"Euregio-Lagebericht nicht ladbar: {e}"})
        log(f"FEHLER Euregio-Bericht: {e}")
    today = now.astimezone(VIENNA).date()
    for reg in cfg["berichte"]["eaws_einzeln"]:
        for d in (today + timedelta(days=1), today):
            ds = d.isoformat()
            url = q["bericht_eaws_vorlage"].format(datum=ds, region=reg)
            try:
                docs.append((f"Lawinenwarndienst {'Vorarlberg' if reg == 'AT-08' else reg} (über avalanche.report)", fetch_json(url)))
            except urllib.error.HTTPError as e:
                if e.code != 404:
                    qc.append({"station": None, "art": "quelle", "text": f"{url}: HTTP {e.code}"})
            except Exception as e:
                qc.append({"station": None, "art": "quelle", "text": f"{url}: {e}"})
    return docs


def load_regions(cfg: dict, now: datetime, qc: List[dict]) -> Tuple[List[dict], Dict[str, str]]:
    feats: List[dict] = []
    lands = sorted({r[:5] for r in cfg["berichte"]["euregio_praefix"] + cfg["berichte"]["eaws_einzeln"]})
    for land in lands:
        url = cfg["quellen"]["regionen_polygone_vorlage"].format(land=land)
        try:
            feats += regions.active_features(fetch_json(url), now.date())
        except Exception as e:
            qc.append({"station": None, "art": "quelle", "text": f"Regionsgrenzen {land} nicht ladbar: {e}"})
    try:
        names = fetch_json(cfg["quellen"]["regionen_namen"])
    except Exception as e:
        names = {}
        qc.append({"station": None, "art": "quelle", "text": f"Regionsnamen nicht ladbar: {e}"})
    return feats, names


def snowgrid_datum(cfg: dict, qc: List[dict]) -> Optional[str]:
    try:
        meta = fetch_json(cfg["snowgrid"]["metadaten"])
        return meta["end_time"][:10]
    except Exception as e:
        qc.append({"station": None, "art": "quelle", "text": f"SNOWGRID-Metadaten nicht ladbar: {e}"})
        return None


def snowgrid_gebiet(cfg: dict, area: dict, datum: str, qc: List[dict]) -> Optional[dict]:
    import math
    bp = area["bezugspunkt"]
    r = area.get("karte_radius_km", 4)
    dlat = r / 111.2
    dlon = r / (111.2 * math.cos(math.radians(bp["lat"])))
    url = cfg["snowgrid"]["url_vorlage"].format(datum=datum, sued=round(bp["lat"] - dlat, 4), nord=round(bp["lat"] + dlat, 4),
                                               west=round(bp["lon"] - dlon, 4), ost=round(bp["lon"] + dlon, 4))
    try:
        fc = fetch_json(url)
    except Exception as e:
        qc.append({"station": None, "art": "quelle", "text": f"SNOWGRID {area['name']}: {e}"})
        return None
    punkte = []
    for f in fc.get("features", []):
        lon, lat = f["geometry"]["coordinates"][:2]
        v = (((f.get("properties") or {}).get("parameters") or {}).get("snow_depth") or {}).get("data", [None])[0]
        if v is None:
            continue
        punkte.append([round(lon, 5), round(lat, 5), round(v * 100)])
    return {"art": "modell", "datum": datum, "zelle_m": 1000, "einheit": "cm", "punkte": punkte,
            "quelle": "GeoSphere Austria, SNOWGRID-CL (modellierte Gesamtschneehöhe, 1 km)",
            "quelle_url": "https://data.hub.geosphere.at/dataset/snowgrid_cl-v2-1d-1km", "lizenz": "CC BY 4.0"}


def lade_saison(cfg: dict, now: datetime, idx: dict, station_data: dict, cache_dir: Optional[Path],
                qc: List[dict]) -> Dict[str, list]:
    sc = cfg.get("saison") or {}
    if not sc.get("aktiv"):
        return {}
    heute = now.astimezone(VIENNA).date()
    daten = saison.cache_lesen(cache_dir, heute)
    if daten is not None:
        log(f"Saisonverlauf aus Zwischenspeicher ({len(daten)} Stationen)")
        return daten
    hosts = cfg["quellen"]["erlaubte_smet_hosts"]
    refs = [r for r, d in station_data.items() if (d.get("schnee") or {}).get("hs_cm") is not None and r in idx]

    def load(ref):
        url = saison.saison_url(idx[ref], hosts)
        if not url:
            return ref, None, "keine lange Zeitreihe in der Stationsdatei"
        try:
            sm = smet.parse(fetch(url, timeout=60))
            hs = stations.hs_cm_series(sm, qc, ref)
            return ref, saison.berechne(sm, hs, sc, cfg["neuschnee"], heute, VIENNA), None
        except Exception as e:  # noqa: BLE001 – melden, nicht improvisieren
            return ref, None, f"Saison-Zeitreihe nicht abrufbar: {e}"

    daten = {}
    with ThreadPoolExecutor(max_workers=4) as ex:
        for ref, werte, err in ex.map(load, refs):
            if err:
                qc.append({"station": ref, "art": "saison", "text": err})
            elif werte:
                daten[ref] = werte
    log(f"Saisonverlauf neu berechnet ({len(daten)} Stationen)")
    if daten:
        saison.cache_schreiben(cache_dir, heute, daten)
    return daten


def saison_gebiet(cfg: dict, now: datetime, sts: List[dict], daten: Dict[str, list]) -> Optional[dict]:
    sc = cfg.get("saison") or {}
    if not sc.get("aktiv"):
        return None
    out = []
    for s in sts:
        w = daten.get(s.get("ref"))
        if w and s.get("rolle") in ("schnee", "nachbar", "tal"):
            out.append({"ref": s["ref"], "name": s.get("name"), "seehoehe_m": s.get("seehoehe_m"),
                        "betreiber": s.get("betreiber"), "rolle": s.get("rolle"), "werte": w})
    out.sort(key=lambda x: -(x["seehoehe_m"] or 0))
    heute = now.astimezone(VIENNA).date()
    return {"beginn": saison.saisonstart(heute, sc["beginn_monat"], sc["beginn_tag"]).isoformat(),
            "stationen": out}


def max_or_none(vals):
    vals = [v for v in vals if v is not None]
    return max(vals) if vals else None


def area_summary(area: dict, sts: List[dict], lawine: List[dict]) -> Dict:
    def pick(key_fn, cands):
        best = None
        for s in cands:
            v = key_fn(s)
            if v is None:
                continue
            if best is None or v > best[0]:
                best = (v, s)
        return best

    own = [s for s in sts if s["rolle"] != "nachbar"]
    nb = [s for s in sts if s["rolle"] == "nachbar"]

    def snow_ref(s):
        return {"station": s["name"], "ref": s["ref"], "seehoehe_m": s["seehoehe_m"], "betreiber": s["betreiber"],
                "measured_at": s["schnee"]["measured_at"], "nachbar": s["rolle"] == "nachbar"}

    def zuw(h):
        def f(s):
            z = (s.get("schnee") or {}).get("zuwachs", {}).get(str(h)) or {}
            return z.get("wert_cm")
        for group in (own, nb):
            b = pick(f, group)
            if b:
                z = b[1]["schnee"]["zuwachs"][str(h)]
                return {**snow_ref(b[1]), "wert_cm": b[0], "status": z["status"]}
        return None

    with_hs = [s for s in own if (s.get("schnee") or {}).get("hs_cm") is not None]
    nachbar_hs = False
    if not with_hs:
        with_hs = [s for s in nb if (s.get("schnee") or {}).get("hs_cm") is not None]
        nachbar_hs = bool(with_hs)
    with_hs.sort(key=lambda s: s["seehoehe_m"] or 0)
    hs_berg = {**snow_ref(with_hs[-1]), "hs_cm": with_hs[-1]["schnee"]["hs_cm"]} if with_hs else None
    hs_tal = None
    if len(with_hs) > 1 and (with_hs[0]["seehoehe_m"] or 0) < (with_hs[-1]["seehoehe_m"] or 0):
        hs_tal = {**snow_ref(with_hs[0]), "hs_cm": with_hs[0]["schnee"]["hs_cm"]}

    wind_c = [s for s in sts if (s.get("wind") or {}).get("aktuell_kmh") is not None]
    pref = [s for s in wind_c if s["rolle"] == "wind"] or [s for s in wind_c if s["rolle"] != "nachbar"] or wind_c
    pref.sort(key=lambda s: s["seehoehe_m"] or 0)
    wind = None
    if pref:
        s = pref[-1]
        w = s["wind"]
        wind = {"station": s["name"], "ref": s["ref"], "seehoehe_m": s["seehoehe_m"], "betreiber": s["betreiber"],
                "measured_at": w["measured_at"], "aktuell_kmh": w["aktuell_kmh"], "boe_kmh": w.get("boe_kmh"),
                "richtung_grad": w.get("richtung_grad"), "max_24h_kmh": w.get("max_24h_kmh"),
                "max_boe_24h_kmh": w.get("max_boe_24h_kmh"), "nachbar": s["rolle"] == "nachbar"}

    lw_ok = [l for l in lawine if l.get("gefahr")]
    lw = None
    if lw_ok:
        lw = {
            "max": max_or_none(l["gefahr"].get("max") for l in lw_ok),
            "oben": max_or_none(l["gefahr"].get("oben") for l in lw_ok),
            "unten": max_or_none(l["gefahr"].get("unten") for l in lw_ok),
            "grenzen": sorted({str(l["gefahr"].get("grenze")) for l in lw_ok if l["gefahr"].get("grenze")}),
            "tageszeit_unterschiedlich": any(l["gefahr"].get("tageszeit_unterschiedlich") for l in lw_ok),
            "gueltig_bis": min(l["gueltig_bis"] for l in lw_ok if l.get("gueltig_bis")),
            "abgelaufen": any(l["abgelaufen"] for l in lw_ok),
            "regionen": [{"id": l["region_id"], "name": l["region_name"], "max": l["gefahr"].get("max")} for l in lw_ok],
        }
    return {
        "id": area["id"], "name": area["name"],
        "zuwachs_24h": zuw(24), "zuwachs_12h": zuw(12), "zuwachs_6h": zuw(6),
        "hs_berg": hs_berg, "hs_tal": hs_tal, "hs_nur_nachbar": nachbar_hs,
        "wind_gipfel": wind, "lawine": lw,
        "hat_eigene_schneestation": any((s.get("schnee") or {}).get("hs_cm") is not None for s in own),
    }


def run(cfg_path: Path, out_dir: Path, cache_dir: Optional[Path] = None) -> int:
    cfg = json.loads(cfg_path.read_text(encoding="utf-8"))
    now = datetime.now(timezone.utc)
    qc: List[dict] = []
    log(f"Start {iso(now)}")

    linea = fetch_json(cfg["quellen"]["stationen"])
    resolver = stations.Resolver(linea)
    log(f"Stationsdatei: {len(linea.get('features', []))} Stationen")

    # Alle benötigten Stationen auflösen
    refs = []
    for a in cfg["gebiete"]:
        for s in a["stationen"]:
            if s["ref"] not in refs:
                refs.append(s["ref"])
    idx: Dict[str, dict] = {}
    ref_errors: Dict[str, str] = {}
    for r in refs:
        f, err = resolver.resolve(r)
        if f is None:
            ref_errors[r] = err
            qc.append({"station": r, "art": "konfiguration", "text": err})
            log(f"WARNUNG: {err}")
        else:
            idx[r] = f

    hosts = cfg["quellen"]["erlaubte_smet_hosts"]

    def load(ref: str):
        f = idx[ref]
        url = stations.week_url(f, hosts)
        if not url:
            return ref, None, "Keine Wochen-Zeitreihe in der Stationsdatei angegeben"
        try:
            return ref, smet.parse(fetch(url)), None
        except urllib.error.HTTPError as e:
            return ref, None, f"Zeitreihe nicht abrufbar (HTTP {e.code})"
        except smet.SmetError as e:
            return ref, None, f"Zeitreihe nicht lesbar: {e}"
        except Exception as e:
            return ref, None, f"Zeitreihe nicht abrufbar: {e}"

    with ThreadPoolExecutor(max_workers=8) as ex:
        loaded = list(ex.map(load, [r for r in refs if r in idx]))
    station_data: Dict[str, dict] = {}
    for ref, sm, err in loaded:
        if err:
            qc.append({"station": ref, "art": "zeitreihe", "text": err})
            log(f"WARNUNG {ref}: {err}")
        station_data[ref] = stations.process_station(ref, idx[ref], sm, err, cfg, qc)

    saison_daten = lade_saison(cfg, now, idx, station_data, cache_dir, qc)

    reg_feats, reg_names = load_regions(cfg, now, qc)
    docs = load_bulletins(cfg, now, qc)

    def region_name(rid: str) -> Optional[str]:
        return reg_names.get(rid)

    sg_datum = snowgrid_datum(cfg, qc) if cfg.get("snowgrid", {}).get("aktiv") else None
    pg = {}
    if cfg.get("prognose", {}).get("aktiv"):
        # Prognosepunkt = höchste eigene Schneestation (direkt mit der Messung vergleichbar),
        # sonst der Bezugspunkt des Gebiets.
        punkte = {}
        for a in cfg["gebiete"]:
            kand = [station_data[s["ref"]] for s in a["stationen"]
                    if s["rolle"] == "schnee" and s["ref"] in station_data
                    and station_data[s["ref"]].get("lat") is not None]
            if kand:
                st = max(kand, key=lambda d: d.get("seehoehe_m") or 0)
                punkte[a["id"]] = {"lat": st["lat"], "lon": st["lon"], "name": st["name"], "seehoehe_m": st["seehoehe_m"]}
            else:
                punkte[a["id"]] = {**a["bezugspunkt"], "name": None, "seehoehe_m": None}
        pg = prognose.lade(cfg["prognose"], cfg["gebiete"], fetch_json, qc, punkte)

    overview = []
    (out_dir / "gebiete").mkdir(parents=True, exist_ok=True)
    for a in cfg["gebiete"]:
        sts = []
        for s in a["stationen"]:
            if s["ref"] not in station_data:
                sts.append({"ref": s["ref"], "rolle": s["rolle"], "hinweis": s.get("hinweis"), "fehlt": True,
                            "fehler": ref_errors.get(s["ref"]),
                            "name": s["ref"], "seehoehe_m": None, "schnee": None, "wind": None, "temperatur": None})
                continue
            d = dict(station_data[s["ref"]])
            d["rolle"] = s["rolle"]
            d["hinweis"] = s.get("hinweis")
            if reg_feats and d.get("lon") is not None:
                rids = regions.regions_for_point(d["lon"], d["lat"], reg_feats)
                d["region_id"] = regions.most_specific(rids)
                rl = (d.get("region_stationsdatei") or "").split(" ")[0]
                if rl and d["region_id"] and rl != d["region_id"]:
                    qc.append({"station": s["ref"], "art": "region",
                               "text": f"Region laut Stationsdatei {rl}, laut Polygon {d['region_id']}"})
            sts.append(d)

        # Regionen des Gebiets: Bezugspunkt + Schnee-/Talstationen (keine Wind- und Nachbarstationen,
        # weil Gipfel-Windstationen oft genau auf Regionsgrenzen stehen)
        rids: List[str] = []
        bp = a["bezugspunkt"]
        main_rid = regions.most_specific(regions.regions_for_point(bp["lon"], bp["lat"], reg_feats)) if reg_feats else None
        if main_rid:
            rids.append(main_rid)
        for s in sts:
            if s["rolle"] in ("schnee", "tal") and s.get("region_id") and s["region_id"] not in rids:
                rids.append(s["region_id"])
        if not rids:
            qc.append({"station": None, "art": "region", "text": f"{a['name']}: keine Region zugeordnet"})

        lawine = []
        for rid in rids:
            fb = bulletins.find_bulletin(docs, rid, now)
            if not fb:
                lawine.append({"region_id": rid, "region_name": region_name(rid), "fehlt": True})
                qc.append({"station": None, "art": "bericht", "text": f"Kein Lagebericht für Region {rid} gefunden"})
                continue
            quelle, b = fb
            lawine.append(bulletins.summarize_bulletin(b, rid, region_name(rid), quelle, now))

        summary = area_summary(a, sts, lawine)
        summary["ampel"] = ampel.compute(sts, (summary.get("lawine") or {}).get("max"), cfg["powder_ampel"])
        summary["triebschnee"] = wind.ableitung(sts, cfg["triebschnee"])
        summary["prognose"] = pg.get(a["id"])
        detail = {
            "generated_at": iso(now),
            "gebiet": {"id": a["id"], "name": a["name"], "bezugspunkt": bp, "waldgrenze_m": a.get("waldgrenze_m"),
                       "haupt_region": main_rid, "regionen": rids,
                       "schneebericht": a.get("schneebericht")},
            "zusammenfassung": summary,
            "stationen": sts,
            "lawine": lawine,
            "saison": saison_gebiet(cfg, now, sts, saison_daten),
            "snowgrid": snowgrid_gebiet(cfg, a, sg_datum, qc) if sg_datum else None,
            "hangkarte": cfg["hangkarte"],
        }
        (out_dir / "gebiete" / f"{a['id']}.json").write_text(
            json.dumps(detail, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
        overview.append(summary)

    meta = {
        "generated_at": iso(now),
        "stationsdatei_generator": linea.get("generator"),
        "einstellungen": {k: cfg[k] for k in ("neuschnee", "aktualitaet", "powder_ampel", "hangkarte", "triebschnee")},
        "quellen": cfg["quellen"],
    }
    (out_dir / "uebersicht.json").write_text(
        json.dumps({**meta, "gebiete": overview}, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    (out_dir / "qualitaet.json").write_text(
        json.dumps({"generated_at": iso(now), "eintraege": qc}, ensure_ascii=False, indent=1), encoding="utf-8")
    log(f"Fertig: {len(overview)} Gebiete, {len(qc)} Qualitätshinweise")
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--config", type=Path, required=True)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--cache", type=Path, default=None, help="Ordner für den Tages-Zwischenspeicher (Saisonverlauf)")
    a = ap.parse_args(argv)
    return run(a.config, a.out, a.cache)


if __name__ == "__main__":
    sys.exit(main())

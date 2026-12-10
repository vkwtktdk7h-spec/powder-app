"""Einmalige Vorberechnung des Geländes für die Hangkarte (nicht Teil des 15-min-Jobs).

Quelle: BEV Digitales Geländehöhenmodell, Höhenraster 5 m (Cloud Optimized GeoTIFF, EPSG:31287),
        https://data.bev.gv.at/download/DGM/Hoehenraster/DGM_R5.tif – Lizenz CC BY 4.0, "Datenquelle: BEV".
        Es werden per HTTP-Range nur die benötigten Ausschnitte gelesen (die Datei hat 18,7 GB).

Ergebnis pro Gebiet (web/gelaende/):
  <id>.png       RGB-Raster in Web Mercator (EPSG:3857), ca. 10 m Bodenauflösung:
                   R = Hangneigung in Grad (0–90), 255 = keine Daten
                   G = Exposition als Sektor 0–7 (N, NO, O, SO, S, SW, W, NW), 254 = eben (< 5°), 255 = keine Daten
                   B = Seehöhe / 20 m (gerundet), 0 = keine Daten
  <id>.json      Ecken (lon/lat), Größe, Kodierung, Quelle
  <id>-pisten.geojson  Pisten und Lifte aus OpenStreetMap (ODbL) – nur zur Orientierung

Aufruf (eigene Umgebung mit numpy/rasterio/pyproj, siehe tools/requirements.txt):
  python tools/gelaende.py --config config/gebiete.json --out web/gelaende [--nur kappl]
"""
from __future__ import annotations

import argparse
import json
import math
import struct
import time
import urllib.parse
import urllib.request
import zlib
from datetime import date
from pathlib import Path

import numpy as np
import rasterio
from pyproj import Transformer
from rasterio.enums import Resampling
from rasterio.transform import from_bounds
from rasterio.warp import reproject
from rasterio.windows import from_bounds as window_from_bounds

DGM_URL = "https://data.bev.gv.at/download/DGM/Hoehenraster/DGM_R5.tif"
OVERPASS = ["https://overpass-api.de/api/interpreter", "https://overpass.kumi.systems/api/interpreter"]
FLACH_GRAD = 5.0
ZELLE_M = 10.0  # Bodenauflösung


def write_png_rgb(path: Path, rgb: np.ndarray) -> None:
    h, w, _ = rgb.shape
    raw = b"".join(b"\x00" + rgb[y].tobytes() for y in range(h))

    def chunk(t, d):
        return struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d) & 0xFFFFFFFF)

    data = (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(raw, 9)) + chunk(b"IEND", b""))
    path.write_bytes(data)


def slope_aspect(dem: np.ndarray, cell: float):
    """Horn-Verfahren. Exposition = Richtung, in die der Hang abfällt (Grad ab Gitter-Nord, im Uhrzeigersinn)."""
    z = np.pad(dem, 1, mode="edge")
    a, b, c = z[:-2, :-2], z[:-2, 1:-1], z[:-2, 2:]
    d, f = z[1:-1, :-2], z[1:-1, 2:]
    g, h, i = z[2:, :-2], z[2:, 1:-1], z[2:, 2:]
    dzdx = ((c + 2 * f + i) - (a + 2 * d + g)) / (8 * cell)       # nach Osten
    dzdy = ((a + 2 * b + c) - (g + 2 * h + i)) / (8 * cell)       # nach Norden (Zeile 0 = Norden)
    slope = np.degrees(np.arctan(np.hypot(dzdx, dzdy)))
    aspect = (np.degrees(np.arctan2(-dzdx, -dzdy)) + 360.0) % 360.0
    return slope, aspect


def overpass_pisten(s, w, n, e) -> dict:
    q = f"""[out:json][timeout:90];
(
  way["piste:type"~"^(downhill|skitour)$"]({s},{w},{n},{e});
  way["aerialway"~"^(cable_car|gondola|mixed_lift|chair_lift|drag_lift|t-bar|j-bar|platter|rope_tow|magic_carpet|zip_line)$"]({s},{w},{n},{e});
);
out geom tags;"""
    data = None
    last = None
    for versuch in range(3):
        for url in OVERPASS:
            try:
                req = urllib.request.Request(url, data=urllib.parse.urlencode({"data": q}).encode(),
                                             headers={"User-Agent": "powder-lawinen-app/1.0 (einmalige Vorberechnung)"})
                with urllib.request.urlopen(req, timeout=180) as r:
                    data = json.loads(r.read().decode())
                break
            except Exception as e:
                last = e
                time.sleep(5 * (versuch + 1))
        if data is not None:
            break
    if data is None:
        raise last
    feats = []
    for el in data.get("elements", []):
        geom = el.get("geometry")
        if not geom or len(geom) < 2:
            continue
        t = el.get("tags", {})
        coords = [[round(p["lon"], 5), round(p["lat"], 5)] for p in geom]
        if "aerialway" in t:
            props = {"art": "lift", "typ": t["aerialway"], "name": t.get("name")}
        else:
            props = {"art": "piste", "typ": t.get("piste:type"), "schwierigkeit": t.get("piste:difficulty"),
                     "name": t.get("piste:name") or t.get("name"), "praeparierung": t.get("piste:grooming")}
            if t.get("area") == "yes" and coords[0] == coords[-1]:
                feats.append({"type": "Feature", "properties": props, "geometry": {"type": "Polygon", "coordinates": [coords]}})
                continue
        feats.append({"type": "Feature", "properties": props, "geometry": {"type": "LineString", "coordinates": coords}})
    return {"type": "FeatureCollection", "features": feats,
            "attribution": "© OpenStreetMap-Mitwirkende (ODbL)", "abgerufen": date.today().isoformat()}


def gebiet(src, g: dict, out: Path) -> None:
    lat0, lon0 = g["bezugspunkt"]["lat"], g["bezugspunkt"]["lon"]
    r_m = g.get("karte_radius_km", 4) * 1000.0
    to_merc = Transformer.from_crs("EPSG:4326", "EPSG:3857", always_xy=True)
    to_ll = Transformer.from_crs("EPSG:3857", "EPSG:4326", always_xy=True)
    to_dgm = Transformer.from_crs("EPSG:3857", src.crs, always_xy=True)

    # Zielraster in Web Mercator: quadratisch, ca. 10 m Bodenauflösung
    k = 1.0 / math.cos(math.radians(lat0))
    cx, cy = to_merc.transform(lon0, lat0)
    half = r_m * k
    n_px = int(round(2 * r_m / ZELLE_M))
    dst_bounds = (cx - half, cy - half, cx + half, cy + half)
    dst_tf = from_bounds(*dst_bounds, n_px, n_px)

    # Quellausschnitt im BEV-Raster (mit Rand), gelesen in 10 m (Übersichtsstufe 2 des COG)
    xs, ys = to_dgm.transform([dst_bounds[0], dst_bounds[2], dst_bounds[0], dst_bounds[2]],
                              [dst_bounds[1], dst_bounds[1], dst_bounds[3], dst_bounds[3]])
    m = 300
    win = window_from_bounds(min(xs) - m, min(ys) - m, max(xs) + m, max(ys) + m, src.transform).round_offsets().round_lengths()
    out_h, out_w = int(win.height // 2), int(win.width // 2)
    t0 = time.time()
    dem = src.read(1, window=win, out_shape=(out_h, out_w), resampling=Resampling.average).astype("float64")
    src_tf = src.window_transform(win) * src.window_transform(win).scale(win.width / out_w, win.height / out_h)
    cell = abs(src_tf.a)
    nodata = (dem <= 0) | ~np.isfinite(dem)
    print(f"  DGM gelesen: {out_w}×{out_h} Zellen à {cell:.1f} m in {time.time() - t0:.0f} s")

    slope, aspect = slope_aspect(dem, cell)
    # Meridiankonvergenz: Richtung von geografisch Nord im Lambert-Gitter bestimmen und Exposition korrigieren
    ll_to_dgm = Transformer.from_crs("EPSG:4326", src.crs, always_xy=True)
    x1, y1 = ll_to_dgm.transform(lon0, lat0)
    x2, y2 = ll_to_dgm.transform(lon0, lat0 + 0.01)
    theta = math.degrees(math.atan2(x2 - x1, y2 - y1))  # Azimut von geografisch Nord im Gitter
    conv = -theta
    aspect = (aspect - theta) % 360.0
    sektor = np.floor(((aspect + 22.5) % 360.0) / 45.0)
    sektor[slope < FLACH_GRAD] = 254
    slope[nodata] = np.nan
    sektor[nodata] = 255
    dem[nodata] = np.nan

    def warp(arr, res, fill):
        dst = np.full((n_px, n_px), fill, dtype="float64")
        reproject(arr, dst, src_transform=src_tf, src_crs=src.crs, dst_transform=dst_tf, dst_crs="EPSG:3857",
                  resampling=res, src_nodata=np.nan if fill != 255 else 255, dst_nodata=fill)
        return dst

    s_m = warp(slope, Resampling.bilinear, np.nan)
    a_m = warp(sektor, Resampling.nearest, 255)
    z_m = warp(dem, Resampling.bilinear, np.nan)

    R = np.where(np.isfinite(s_m), np.clip(np.round(s_m), 0, 90), 255).astype("uint8")
    G = np.clip(a_m, 0, 255).astype("uint8")
    B = np.where(np.isfinite(z_m), np.clip(np.round(z_m / 20.0), 1, 254), 0).astype("uint8")
    rgb = np.dstack([R, G, B])
    write_png_rgb(out / f"{g['id']}.png", rgb)

    west, south = to_ll.transform(dst_bounds[0], dst_bounds[1])
    east, north = to_ll.transform(dst_bounds[2], dst_bounds[3])
    meta = {
        "id": g["id"], "breite": n_px, "hoehe": n_px, "zelle_m": ZELLE_M,
        "ecken": [[west, north], [east, north], [east, south], [west, south]],
        "bbox": [west, south, east, north],
        "kodierung": {"R": "Hangneigung Grad, 255 = keine Daten",
                      "G": "Exposition Sektor 0-7 (N,NO,O,SO,S,SW,W,NW), 254 = eben (<5 Grad), 255 = keine Daten",
                      "B": "Seehöhe/20 m, 0 = keine Daten"},
        "quelle": "BEV – Digitales Geländehöhenmodell, Höhenraster 5 m (Stichtag 31.12.2022, Datenstand bis 2020), gelesen in 10 m",
        "quelle_url": DGM_URL, "lizenz": "CC BY 4.0", "meridiankonvergenz_grad": round(conv, 2),
        "erstellt": date.today().isoformat(),
        "statistik": {"max_neigung": int(np.nanmax(s_m)), "min_hoehe": int(np.nanmin(z_m)), "max_hoehe": int(np.nanmax(z_m))},
    }
    (out / f"{g['id']}.json").write_text(json.dumps(meta, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"  PNG {n_px}×{n_px}, {(out / (g['id'] + '.png')).stat().st_size // 1024} KB, Höhe {meta['statistik']['min_hoehe']}–{meta['statistik']['max_hoehe']} m")

    try:
        pist = overpass_pisten(south, west, north, east)
        (out / f"{g['id']}-pisten.geojson").write_text(json.dumps(pist, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
        print(f"  Pisten/Lifte: {len(pist['features'])}")
    except Exception as e:  # Overpass ist manchmal überlastet
        print(f"  WARNUNG Pisten nicht geladen: {e}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--config", type=Path, required=True)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--nur", nargs="*")
    a = ap.parse_args()
    cfg = json.loads(a.config.read_text(encoding="utf-8"))
    a.out.mkdir(parents=True, exist_ok=True)
    env = rasterio.Env(GDAL_DISABLE_READDIR_ON_OPEN="EMPTY_DIR", GDAL_HTTP_MULTIRANGE="YES",
                       GDAL_HTTP_MERGE_CONSECUTIVE_RANGES="YES", VSI_CACHE="TRUE")
    with env, rasterio.open("/vsicurl/" + DGM_URL) as src:
        for g in cfg["gebiete"]:
            if a.nur and g["id"] not in a.nur:
                continue
            print(g["name"])
            gebiet(src, g, a.out)
            time.sleep(2)  # Overpass schonen


if __name__ == "__main__":
    main()

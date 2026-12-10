"""Zuordnung Punkt -> Lawinen-Mikroregion über die offiziellen EAWS-Regionsgrenzen."""
from __future__ import annotations

from datetime import date
from typing import Dict, Iterable, List, Optional, Sequence, Tuple

Ring = Sequence[Sequence[float]]


def _in_ring(lon: float, lat: float, ring: Ring) -> bool:
    inside = False
    n = len(ring)
    j = n - 1
    for i in range(n):
        xi, yi = ring[i][0], ring[i][1]
        xj, yj = ring[j][0], ring[j][1]
        if (yi > lat) != (yj > lat):
            x_cross = (xj - xi) * (lat - yi) / (yj - yi) + xi
            if lon < x_cross:
                inside = not inside
        j = i
    return inside


def point_in_geometry(lon: float, lat: float, geom: dict) -> bool:
    t = geom.get("type")
    if t == "Polygon":
        polys = [geom["coordinates"]]
    elif t == "MultiPolygon":
        polys = geom["coordinates"]
    else:
        return False
    for poly in polys:
        if not poly:
            continue
        if _in_ring(lon, lat, poly[0]) and not any(_in_ring(lon, lat, hole) for hole in poly[1:]):
            return True
    return False


def active_features(fc: dict, today: date) -> List[dict]:
    out = []
    for f in fc.get("features", []):
        p = f.get("properties", {})
        start = p.get("start_date")
        end = p.get("end_date")
        if start and date.fromisoformat(start[:10]) > today:
            continue
        if end and date.fromisoformat(end[:10]) <= today:
            continue
        out.append(f)
    return out


def regions_for_point(lon: float, lat: float, features: Iterable[dict]) -> List[str]:
    """Alle aktiven Regionen, die den Punkt enthalten (auch übergeordnete, falls vorhanden)."""
    return sorted({f["properties"]["id"] for f in features if point_in_geometry(lon, lat, f["geometry"])})


def most_specific(ids: Sequence[str]) -> Optional[str]:
    """Aus z. B. ['AT-07-14', 'AT-07-14-04'] die feinste Region wählen."""
    if not ids:
        return None
    return max(ids, key=lambda r: (r.count("-"), r))

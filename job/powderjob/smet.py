"""Parser für SMET-Dateien (MeteoIO-Format, Version 1.1 und 1.2).

Beobachtet an echten Dateien (Dez. 2026):
- Header-Zeilen "schluessel = wert", Leerzeichen um "=" variieren.
- nodata ist -777 (LWD/HD Tirol, ÖBB) oder -999 (GeoSphere, Vorarlberg).
- Einheiten stehen bei SMET 1.1 in "units", bei 1.2 nur als Kommentar "#units".
- Feldnamen können doppelt vorkommen (z. B. TIWAG Kühtai: "PSUM PSUM PSUM").
  Doppelte Felder bekommen den Suffix "#2", "#3"; das erste behält den Namen.
- Intervalle: 10 min (meist) oder 15 min (HD Tirol, TIWAG).
- Zeitstempel ISO 8601 in UTC mit "Z".
"""
from __future__ import annotations

import gzip
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Dict, List, Optional


class SmetError(ValueError):
    pass


@dataclass
class Smet:
    header: Dict[str, str]
    fields: List[str]
    units: Dict[str, str]
    times: List[datetime]
    columns: Dict[str, List[Optional[float]]] = field(default_factory=dict)
    skipped_lines: int = 0

    def column(self, name: str) -> Optional[List[Optional[float]]]:
        return self.columns.get(name)


def parse_time(s: str) -> datetime:
    s = s.strip()
    if s.endswith("Z"):
        s = s[:-1] + "+00:00"
    t = datetime.fromisoformat(s)
    if t.tzinfo is None:
        # SMET ohne Zeitzone: laut Header tz; ohne Angabe UTC annehmen ist riskant -> Fehler
        raise SmetError(f"Zeitstempel ohne Zeitzone: {s}")
    return t.astimezone(timezone.utc)


def _dedupe(names: List[str]) -> List[str]:
    seen: Dict[str, int] = {}
    out = []
    for n in names:
        if n in seen:
            seen[n] += 1
            out.append(f"{n}#{seen[n]}")
        else:
            seen[n] = 1
            out.append(n)
    return out


def parse(data: bytes | str) -> Smet:
    if isinstance(data, bytes):
        if data[:2] == b"\x1f\x8b":
            data = gzip.decompress(data)
        text = data.decode("utf-8", errors="replace")
    else:
        text = data

    lines = text.splitlines()
    if not lines or not lines[0].startswith("SMET"):
        raise SmetError("Keine SMET-Datei (erste Zeile beginnt nicht mit 'SMET')")

    header: Dict[str, str] = {}
    comments: Dict[str, str] = {}
    i = 1
    section = None
    while i < len(lines):
        line = lines[i].strip()
        i += 1
        if not line:
            continue
        if line.upper() == "[HEADER]":
            section = "header"
            continue
        if line.upper() == "[DATA]":
            section = "data"
            break
        if section == "header" and "=" in line:
            key, _, value = line.partition("=")
            key = key.strip()
            if key.startswith("#"):
                comments[key[1:].strip()] = value.strip()
            else:
                header[key] = value.strip()
    if section != "data":
        raise SmetError("Kein [DATA]-Abschnitt gefunden")
    if "fields" not in header:
        raise SmetError("Header ohne 'fields'")

    raw_fields = header["fields"].split()
    fields = _dedupe(raw_fields)
    if "timestamp" not in fields:
        raise SmetError("SMET ohne timestamp-Feld wird nicht unterstützt")
    ts_idx = fields.index("timestamp")

    unit_str = header.get("units") or comments.get("units")
    units: Dict[str, str] = {}
    if unit_str:
        us = unit_str.split()
        if len(us) == len(fields):
            units = dict(zip(fields, us))

    try:
        nodata = float(header.get("nodata", "-999"))
    except ValueError:
        raise SmetError("nodata nicht lesbar")

    times: List[datetime] = []
    cols: Dict[str, List[Optional[float]]] = {f: [] for f in fields if f != "timestamp"}
    skipped = 0
    for line in lines[i:]:
        parts = line.split()
        if not parts:
            continue
        if len(parts) != len(fields):
            skipped += 1
            continue
        try:
            t = parse_time(parts[ts_idx])
        except (ValueError, SmetError):
            skipped += 1
            continue
        times.append(t)
        for k, f in enumerate(fields):
            if k == ts_idx:
                continue
            try:
                v = float(parts[k])
            except ValueError:
                v = None
            if v is not None and (v == nodata or v != v):
                v = None
            cols[f].append(v)

    return Smet(header=header, fields=fields, units=units, times=times, columns=cols, skipped_lines=skipped)

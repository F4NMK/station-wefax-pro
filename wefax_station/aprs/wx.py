"""Rapports météo APRS (spécification APRS 1.01, chap. 12) : lecture, conversion en unités métriques, résumé.

Formats reconnus :
* position non compressée avec le symbole météo « _ » (types « ! = / @ », avec ou sans horodatage), vent
  « ddd/sss » derrière le symbole ;
* position compressée (base 91) avec le symbole « _ », vent dans les octets course / vitesse ;
* rapport sans position (type « _ », champs c… s…).
Puis les champs g (rafales, mph), t (°F), r / p / P (pluie 1 h, 24 h, depuis minuit, centièmes de pouce),
h (humidité %, 00 = 100), b (pression, dixièmes d'hPa). Une valeur absente (« ... » ou espaces) reste absente :
rien n'est inventé. Une trame qui n'est pas un rapport météo renvoie None.
"""

import math
import re

_FIELD = re.compile(r"([gtrpPhbLlsc#])(-?\d{1,5}|\.{2,5}| {2,5})")
_FIELD_LEN = {"g": 3, "t": 3, "r": 3, "p": 3, "P": 3, "h": 2, "b": 5, "L": 3, "l": 3, "s": 3, "c": 3, "#": 3}
_POS = re.compile(r"^(\d{2})([\d ]{2}\.[\d ]{2})([NS])(.)(\d{3})([\d ]{2}\.[\d ]{2})([EW])(.)")
MPH_TO_KT = 0.868976
INCH100_TO_MM = 0.254


def _num(s):
    s = s.strip()
    if not s or set(s) <= {"."}:
        return None
    try:
        return int(s)
    except ValueError:
        return None


def _fields(text, out):
    """Champs météo à partir du début de `text` ; s'arrête au premier caractère qui n'en est pas un."""
    pos = 0
    while pos < len(text):
        key = text[pos]
        n = _FIELD_LEN.get(key)
        if n is None:
            break
        raw = text[pos + 1:pos + 1 + n]
        if len(raw) < n or not re.fullmatch(r"-?\d+|\.+| +", raw):
            break
        out[key] = _num(raw)
        pos += 1 + n
    return text[pos:]


def _base91(s):
    v = 0
    for c in s:
        v = v * 91 + (ord(c) - 33)
    return v


def parse_weather(frame):
    """Trame APRS (dict de ax25.parse_frame, ou texte « INFO » seul) -> rapport météo (dict) ou None."""
    info = frame["info"] if isinstance(frame, dict) else str(frame)
    src = frame.get("source", "") if isinstance(frame, dict) else ""
    if not info:
        return None
    dti, rest = info[0], info[1:]
    rep = {"source": src, "lat": None, "lon": None, "time": None}
    raw = {}
    if dti == "_":  # sans position : MMDDHHMM puis c… s… g… t…
        if len(rest) < 8 or not rest[:8].isdigit():
            return None
        rep["time"] = rest[:8]
        tail = _fields(rest[8:], raw)
        raw["dir"], raw["spd"] = raw.pop("c", None), raw.pop("s", None)
    elif dti in "!=/@":
        if dti in "/@":
            if len(rest) < 7:
                return None
            rep["time"], rest = rest[:7], rest[7:]
        m = _POS.match(rest)
        if m:
            if m.group(8) != "_":
                return None
            lat = int(m.group(1)) + float(m.group(2).replace(" ", "0")) / 60.0
            lon = int(m.group(5)) + float(m.group(6).replace(" ", "0")) / 60.0
            rep["lat"] = -lat if m.group(3) == "S" else lat
            rep["lon"] = -lon if m.group(7) == "W" else lon
            rest = rest[m.end():]
            w = re.match(r"(\d{3}|\.{3}| {3})/(\d{3}|\.{3}| {3})", rest)
            if w:
                raw["dir"], raw["spd"] = _num(w.group(1)), _num(w.group(2))
                rest = rest[w.end():]
            tail = _fields(rest, raw)
        elif len(rest) >= 13 and rest[9] == "_":  # position compressée
            rep["lat"] = 90.0 - _base91(rest[1:5]) / 380926.0
            rep["lon"] = -180.0 + _base91(rest[5:9]) / 190463.0
            c, s = rest[10], rest[11]
            if c != " " and "!" <= c <= "z" and s != " ":
                raw["dir"] = (ord(c) - 33) * 4
                raw["spd_kt"] = 1.08 ** (ord(s) - 33) - 1.0
            tail = _fields(rest[13:], raw)
        else:
            return None
    else:
        return None
    if not any(raw.get(k) is not None for k in ("dir", "spd", "spd_kt", "g", "t", "b", "h", "r", "p", "P")):
        return None
    d = raw.get("dir")
    rep["wind_dir_deg"] = None if d is None else (d % 360)
    if raw.get("spd_kt") is not None:
        rep["wind_kt"] = round(raw["spd_kt"], 1)
    else:
        rep["wind_kt"] = None if raw.get("spd") is None else round(raw["spd"] * MPH_TO_KT, 1)
    rep["gust_kt"] = None if raw.get("g") is None else round(raw["g"] * MPH_TO_KT, 1)
    rep["temp_c"] = None if raw.get("t") is None else round((raw["t"] - 32) * 5.0 / 9.0, 1)
    h = raw.get("h")
    rep["humidity_pct"] = None if h is None else (100 if h == 0 else h)
    rep["pressure_hpa"] = None if raw.get("b") is None else round(raw["b"] / 10.0, 1)
    for key, name in (("r", "rain_1h_mm"), ("p", "rain_24h_mm"), ("P", "rain_midnight_mm")):
        rep[name] = None if raw.get(key) is None else round(raw[key] * INCH100_TO_MM, 1)
    rep["comment"] = (tail or "").strip()[:60]
    # valeurs physiquement impossibles (trame mal formée) : écartées, pas corrigées
    if rep["temp_c"] is not None and not -60 <= rep["temp_c"] <= 60:
        rep["temp_c"] = None
    if rep["pressure_hpa"] is not None and not 870 <= rep["pressure_hpa"] <= 1090:
        rep["pressure_hpa"] = None
    if rep["wind_kt"] is not None and rep["wind_kt"] > 200:
        rep["wind_kt"] = None
    return rep


def beaufort(kt):
    if kt is None:
        return None
    limits = (1, 4, 7, 11, 17, 22, 28, 34, 41, 48, 56, 64)
    return next((b for b, lim in enumerate(limits) if kt < lim), 12)


_DIRS = ("N", "NNE", "NE", "ENE", "E", "ESE", "SE", "SSE", "S", "SSO", "SO", "OSO", "O", "ONO", "NO", "NNO")


def distance_km(lat1, lon1, lat2, lon2):
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 6371.0 * 2 * math.asin(min(1.0, math.sqrt(a)))


def summary_fr(rep, qth=None):
    """Une ligne en français : « F4XYZ-13 · 12 km · vent SO 4 Bft (13 kt), rafales 22 kt · 14,2 °C · … »."""
    parts = [rep.get("source") or "station"]
    if qth and rep.get("lat") is not None:
        parts.append(f"{distance_km(qth[0], qth[1], rep['lat'], rep['lon']):.0f} km")
    kt = rep.get("wind_kt")
    if kt is not None:
        d = rep.get("wind_dir_deg")
        dtxt = "" if d is None or kt < 1 else _DIRS[int((d % 360) / 22.5 + 0.5) % 16] + " "
        w = f"vent {dtxt}{beaufort(kt)} Bft ({kt:.0f} kt)"
        if rep.get("gust_kt") is not None:
            w += f", rafales {rep['gust_kt']:.0f} kt"
        parts.append(w)
    if rep.get("temp_c") is not None:
        parts.append(f"{rep['temp_c']:.1f} °C".replace(".", ","))
    if rep.get("pressure_hpa") is not None:
        parts.append(f"{rep['pressure_hpa']:.1f} hPa".replace(".", ","))
    if rep.get("humidity_pct") is not None:
        parts.append(f"{rep['humidity_pct']} %")
    if rep.get("rain_1h_mm"):
        parts.append(f"pluie 1 h {rep['rain_1h_mm']:.1f} mm".replace(".", ","))
    return " · ".join(parts)

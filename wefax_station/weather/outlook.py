"""Le temps sur le secteur de l'opérateur, de maintenant à +12 h, et une fiabilité MESURÉE (2.22.0).

But : en cas de coupure (réseaux, Internet), un opérateur ADRASEC doit pouvoir dire à 3 h, 6 h et 12 h quel
vent et quelle mer attendre près de chez lui, à partir de ce que la station reçoit seule en HF.

Méthode (aucune donnée inventée) :

1. Prévisions par points du DWD reçues en RTTY (vent, rafales, mer, phénomènes, toutes les 6 ou 12 h) :
   chaque point est lu à l'heure voulue par INTERPOLATION DANS LE TEMPS entre ses deux échéances qui
   l'encadrent (le vent comme un vecteur, pour ne pas faire tourner une direction par le mauvais côté) ;
   les phénomènes (averses, orages) sont repris s'ils figurent à l'une des deux échéances (prudence).
2. Les points proches sont combinés par INTERPOLATION DANS L'ESPACE (poids en 1/distance², plafonné sous
   30 km), après avoir gardé, pour chaque point, le bulletin le plus récent. La plus forte valeur d'un point
   proche est signalée à part (« jusqu'à 6 au large »), elle n'est pas lissée.
3. À courte échéance, l'observation la plus fraîche (celle de l'opérateur, sinon un SYNOP / SHIP à moins de
   100 km) PRIME : elle donne « maintenant », puis son poids décroît (50 % à +3 h, 20 % à +6 h).
4. La tendance barométrique sur 3 h corrige à la hausse : une baisse rapide (≥ 3,6 hPa / 3 h) annonce en
   général un renforcement du vent dans les heures qui suivent (+1 force, +2 si ≥ 6 hPa).
5. Fiabilité : d'abord ESTIMÉE (fraîcheur du bulletin, distance des points, accord entre eux, échéance),
   puis MESURÉE dès que le carnet de vérification (ForecastLedger) a assez de contrôles : chaque prévision
   émise est gardée et comparée ensuite à ce qui s'est réellement passé.

Ce n'est pas une prévision officielle : c'est la lecture, au point de l'opérateur, des prévisions officielles
reçues, avec l'indication honnête de ce qu'elles valent chez lui.
"""

import json
import math
from datetime import datetime, timedelta, timezone
from pathlib import Path

from wefax_station.weather.plain_language import distance_km, sea_name, step_datetime

HORIZONS = (0, 3, 6, 9, 12)
RADIUS_KM = 300  # points pris en compte (au moins les 3 plus proches s'il n'y en a pas assez)
MIN_POINTS = 3
NEAR_KM = 200  # « au large » : plus forte valeur d'un point à moins de 200 km
MAX_GAP_H = 6.0  # au-delà de 6 h avant la première ou après la dernière échéance : pas de valeur
OBS_FRESH_H = 3.0
OBS_RADIUS_KM = 100
OBS_BLEND = {0: 1.0, 3: 0.5, 6: 0.2}  # poids de l'observation fraîche selon l'échéance
LEDGER_KEEP_DAYS = 60
MIN_MEASURED = 8  # contrôles nécessaires avant d'afficher une fiabilité mesurée
FULL_MEASURED = 20  # au-delà, la fiabilité mesurée remplace l'estimée

# vitesse moyenne (m/s) au milieu de chaque force Beaufort, et limites hautes en nœuds
_BFT_MID_MS = (0.1, 0.9, 2.4, 4.4, 6.7, 9.3, 12.3, 15.5, 18.9, 22.6, 26.5, 30.6, 34.0)
_BFT_LIM_KN = (1, 4, 7, 11, 17, 22, 28, 34, 41, 48, 56, 64)

_BASE_DEG = {"N": 0.0, "NE": 45.0, "E": 90.0, "SE": 135.0, "S": 180.0, "SO": 225.0, "SW": 225.0,
             "O": 270.0, "W": 270.0, "NO": 315.0, "NW": 315.0,
             "NNE": 22.5, "ENE": 67.5, "ESE": 112.5, "SSE": 157.5, "SSO": 202.5, "SSW": 202.5,
             "OSO": 247.5, "WSW": 247.5, "ONO": 292.5, "WNW": 292.5, "NNO": 337.5, "NNW": 337.5}
_WORD_DEG = {"nord": 0.0, "nord-est": 45.0, "est": 90.0, "sud-est": 135.0, "sud": 180.0, "sud-ouest": 225.0,
             "ouest": 270.0, "nord-ouest": 315.0}
_DIR8 = ("N", "NE", "E", "SE", "S", "SO", "O", "NO")
_DIR8_WORDS = ("nord", "nord-est", "est", "sud-est", "sud", "sud-ouest", "ouest", "nord-ouest")
_ARROWS = ("↓", "↙", "←", "↖", "↑", "↗", "→", "↘")  # flèche dans le sens où le vent SOUFFLE


# ---------------------------------------------------------------------------------------- conversions
def bft_of_ms(ms):
    kn = (ms or 0.0) * 1.94384
    for f, lim in enumerate(_BFT_LIM_KN):
        if kn < lim:
            return f
    return 12


def ms_of_bft(b):
    return _BFT_MID_MS[max(0, min(12, int(b)))]


def dir_deg(d):
    """« SO », « O-NO », « W-NW », « sud-ouest », « NNE » -> degrés (d'où vient le vent) ; None si variable,
    calme ou illisible."""
    if d is None:
        return None
    if isinstance(d, (int, float)):
        return float(d) % 360.0
    s = str(d).strip()
    if not s:
        return None
    low = s.lower()
    if low in _WORD_DEG:
        return _WORD_DEG[low]
    if low.startswith(("var", "calm", "calme")):
        return None
    parts = [p.strip().upper() for p in s.split("-") if p.strip()]
    if not parts or any(p not in _BASE_DEG for p in parts):
        return _WORD_DEG.get(low)
    x = sum(math.sin(math.radians(_BASE_DEG[p])) for p in parts)
    y = sum(math.cos(math.radians(_BASE_DEG[p])) for p in parts)
    return math.degrees(math.atan2(x, y)) % 360.0


def dir_abbr(deg):
    return "" if deg is None else _DIR8[int((deg % 360) / 45.0 + 0.5) % 8]


def dir_words(deg):
    return "variable" if deg is None else _DIR8_WORDS[int((deg % 360) / 45.0 + 0.5) % 8]


def dir_arrow(deg):
    return "" if deg is None else _ARROWS[int((deg % 360) / 45.0 + 0.5) % 8]


def angle_diff(a, b):
    d = abs((a - b) % 360.0)
    return min(d, 360.0 - d)


def _uv(deg, ms):
    r = math.radians(deg)
    return ms * math.sin(r), ms * math.cos(r)


# ---------------------------------------------------------------------------------------- un point
def _steps(p, now):
    out = []
    for s in p.get("steps", ()):
        dt = s.get("_dt") or step_datetime(s["date"], s["hour"], now)
        if dt is not None:
            out.append((dt, s))
    out.sort(key=lambda x: x[0])
    return out


def point_at(p, when, now=None):
    """Valeurs d'un point de prévision à l'heure `when` (interpolation entre les deux échéances qui
    l'encadrent) ; None si `when` est à plus de MAX_GAP_H de toute échéance."""
    now = now or when
    st = _steps(p, now)
    if not st:
        return None
    before = [x for x in st if x[0] <= when]
    after = [x for x in st if x[0] >= when]
    if before and after:
        (t0, s0), (t1, s1) = before[-1], after[0]
        span = (t1 - t0).total_seconds()
        k = 0.0 if span <= 0 else (when - t0).total_seconds() / span
        gap = min((when - t0).total_seconds(), (t1 - when).total_seconds()) / 3600.0
    elif before:
        (t0, s0), (t1, s1), k = before[-1], before[-1], 0.0
        gap = (when - t0).total_seconds() / 3600.0
    else:
        (t0, s0), (t1, s1), k = after[0], after[0], 0.0
        gap = (t0 - when).total_seconds() / 3600.0
    if gap > MAX_GAP_H and not (before and after):
        return None

    def lerp(a, b):
        if a is None:
            return b
        if b is None:
            return a
        return a + (b - a) * k

    lo = lerp(ms_of_bft(s0.get("bft_min", s0["bft_max"])), ms_of_bft(s1.get("bft_min", s1["bft_max"])))
    hi = lerp(ms_of_bft(s0["bft_max"]), ms_of_bft(s1["bft_max"]))
    d0, d1 = dir_deg(s0.get("dir")), dir_deg(s1.get("dir"))
    mid = (lo + hi) / 2.0
    if d0 is not None and d1 is not None:
        u0, v0 = _uv(d0, 1.0)
        u1, v1 = _uv(d1, 1.0)
        u, v = u0 + (u1 - u0) * k, v0 + (v1 - v0) * k
        deg = None if math.hypot(u, v) < 0.25 else math.degrees(math.atan2(u, v)) % 360.0
    else:
        deg = d0 if k < 0.5 else d1
        if deg is None:
            deg = d1 if d0 is None else d0
    gusts = [g for g in (s0.get("gust_max"), s1.get("gust_max")) if g is not None]
    wx = []
    for w in list(s0.get("wx") or ()) + list(s1.get("wx") or ()):
        if w not in wx:
            wx.append(w)
    return {
        "lo_ms": lo, "hi_ms": hi, "mid_ms": mid, "deg": deg,
        "gust": max(gusts) if gusts else None,
        "sea": lerp(s0.get("sea_m"), s1.get("sea_m")),
        "wx": wx, "gap_h": max(0.0, gap), "bft_max": bft_of_ms(hi),
        "issued": min((x for x in (s0.get("_issued"), s1.get("_issued")) if x is not None), default=None),
        "from_dt": t0 if k < 0.5 else t1,
    }


# ---------------------------------------------------------------------------------------- le secteur
def _merged_points(points, now, issued_after=None, max_lead_h=None, max_age_h=36.0):
    """Un point par position, avec les échéances de TOUS les bulletins reçus : pour une même échéance, le
    bulletin le plus récent l'emporte ; un bulletin plus ancien comble les heures que le dernier ne couvre pas
    (le dernier commence souvent à l'échéance suivante) et garde un point qu'il ne cite plus.

    issued_after / max_lead_h : seulement les bulletins émis après cette heure, et leurs échéances à moins de
    max_lead_h de l'émission (contrôle d'une prévision par un bulletin plus récent)."""
    groups = {}
    for p in points or ():
        if p.get("lat") is None or p.get("lon") is None:
            continue
        issued = (p.get("source") or {}).get("time")
        if issued is not None and (now - issued).total_seconds() > max_age_h * 3600:
            continue
        if issued_after is not None and (issued is None or issued <= issued_after):
            continue
        key = (round(p["lat"], 1), round(p["lon"], 1))
        g = groups.setdefault(key, {"point": p["point"], "lat": p["lat"], "lon": p["lon"], "steps": {}, "issued": None})
        for s in p.get("steps", ()):
            dt = step_datetime(s["date"], s["hour"], now)
            if dt is None:
                continue
            if max_lead_h is not None and (issued is None or (dt - issued).total_seconds() > max_lead_h * 3600):
                continue
            old = g["steps"].get(dt)
            if old is None or (issued is not None and (old[0] is None or issued > old[0])):
                g["steps"][dt] = (issued, s)
        if issued is not None and (g["issued"] is None or issued > g["issued"]):
            g["issued"], g["point"] = issued, p["point"]
    out = []
    for g in groups.values():
        if not g["steps"]:
            continue
        steps = [dict(s, _dt=dt, _issued=iss) for dt, (iss, s) in sorted(g["steps"].items())]
        out.append({"point": g["point"], "lat": g["lat"], "lon": g["lon"], "steps": steps,
                    "source": {"time": g["issued"]}})
    return out


def combine_at(points, qth, when, now=None, radius_km=RADIUS_KM, issued_after=None, max_lead_h=None):
    """Valeur au point de l'opérateur, à l'heure `when`, à partir des points de prévision.

    issued_after / max_lead_h : ne garder que les bulletins émis après une heure donnée, et les échéances à
    moins de max_lead_h de leur émission (contrôle d'une ancienne prévision par un bulletin plus récent)."""
    now = now or when
    cands = []
    for p in _merged_points(points, now, issued_after=issued_after, max_lead_h=max_lead_h):
        d = distance_km(qth, (p["lat"], p["lon"]))
        cands.append((d, p))
    cands.sort(key=lambda x: x[0])
    use = [c for c in cands if c[0] <= radius_km]
    if len(use) < MIN_POINTS:
        use = cands[:MIN_POINTS]
    vals = []
    for d, p in use:
        v = point_at(p, when, now)
        if v is None:
            continue
        issued = v.get("issued") or (p.get("source") or {}).get("time")
        age = None if issued is None else (now - issued).total_seconds() / 3600.0
        w_age = 1.0 if age is None or age <= 12 else 0.6 if age <= 24 else 0.3
        w = w_age / max(d, 30.0) ** 2 / (1.0 + v["gap_h"] / 6.0)
        vals.append((w, d, p, v, age))
    if not vals:
        return None
    W = sum(x[0] for x in vals)
    lo = sum(w * v["lo_ms"] for w, _d, _p, v, _a in vals) / W
    hi = sum(w * v["hi_ms"] for w, _d, _p, v, _a in vals) / W
    mid = sum(w * v["mid_ms"] for w, _d, _p, v, _a in vals) / W
    u = sum(w * _uv(v["deg"], v["mid_ms"])[0] for w, _d, _p, v, _a in vals if v["deg"] is not None)
    vv = sum(w * _uv(v["deg"], v["mid_ms"])[1] for w, _d, _p, v, _a in vals if v["deg"] is not None)
    scalar = sum(w * v["mid_ms"] for w, _d, _p, v, _a in vals if v["deg"] is not None)
    deg = math.degrees(math.atan2(u, vv)) % 360.0 if scalar > 0 and math.hypot(u, vv) / scalar >= 0.35 else None
    seas = [(w, v["sea"]) for w, _d, _p, v, _a in vals if v["sea"] is not None]
    sea = sum(w * s for w, s in seas) / sum(w for w, _s in seas) if seas else None
    spread = (sum(w * (bft_of_ms(v["mid_ms"]) - bft_of_ms(mid)) ** 2 for w, _d, _p, v, _a in vals) / W) ** 0.5
    near = [(v, p, d) for _w, d, p, v, _a in vals if d <= NEAR_KM]
    peak = max(near, key=lambda x: x[0]["bft_max"]) if near else None
    gusts = [v["gust"] for v, _p, _d in near if v["gust"] is not None]
    wx = []
    for v, _p, _d in near:
        for x in v["wx"]:
            if x not in wx:
                wx.append(x)
    nearest = min(vals, key=lambda x: x[1])
    wd = sum(w * d for w, d, _p, _v, _a in vals) / W
    ages = [a for _w, _d, _p, _v, a in vals if a is not None]
    return {
        "bft_lo": bft_of_ms(lo), "bft_hi": max(bft_of_ms(hi), bft_of_ms(lo)), "bft_mid": bft_of_ms(mid),
        "deg": deg, "sea": sea, "gust": max(gusts) if gusts else None, "wx": wx,
        "peak_bft": peak[0]["bft_max"] if peak else None,
        "peak_place": (sea_name(peak[1]["lat"], peak[1]["lon"]) or peak[1]["point"]) if peak else "",
        "spread": spread, "n_points": len(vals), "dist_km": wd,
        "nearest": {"point": nearest[2]["point"], "dist": nearest[1],
                    "place": sea_name(nearest[2]["lat"], nearest[2]["lon"]) or nearest[2]["point"]},
        "age_h": min(ages) if ages else None, "gap_h": min(x[3]["gap_h"] for x in vals),
        "from_dt": nearest[3].get("from_dt"),
    }


def _fresh_obs(now, qth, observations=(), operator=None):
    """Observation la plus fraîche près de l'opérateur : la sienne d'abord, sinon un SYNOP / SHIP à moins
    de 100 km et de moins de 3 h. -> {time, bft, deg, sea, source, tendency}"""
    op = operator or {}
    t = op.get("time")
    if op.get("bft") is not None and t is not None and 0 <= (now - t).total_seconds() / 3600.0 <= OBS_FRESH_H:
        return {"time": t, "bft": op["bft"], "deg": dir_deg(op.get("dir")), "sea": op.get("sea_m"),
                "source": "votre observation", "tendency": op.get("tendency_hpa")}
    best = None
    for o in observations or ():
        if o.get("lat") is None or o.get("time") is None or o.get("bft") is None:
            continue
        d = distance_km(qth, (o["lat"], o["lon"]))
        age = (now - o["time"]).total_seconds() / 3600.0
        if d <= OBS_RADIUS_KM and -0.5 <= age <= OBS_FRESH_H and (best is None or age < best[0]):
            best = (age, d, o)
    if best is None:
        return None
    _age, d, o = best
    return {"time": o["time"], "bft": o["bft"], "deg": dir_deg(o.get("wind_dir")), "sea": o.get("wave_m"),
            "source": f"{o.get('name', 'observation')} ({d:.0f} km)", "tendency": o.get("tendency_hpa")}


def _tendency(observations, operator, now, qth):
    op = operator or {}
    if op.get("tendency_hpa") is not None and op.get("time") and (now - op["time"]).total_seconds() <= 4 * 3600:
        return op["tendency_hpa"], "votre baromètre"
    for o in sorted(observations or (), key=lambda o: o.get("time") or now, reverse=True):
        if o.get("tendency_hpa") is None or o.get("lat") is None or o.get("time") is None:
            continue
        if distance_km(qth, (o["lat"], o["lon"])) <= 150 and (now - o["time"]).total_seconds() <= 4 * 3600:
            return o["tendency_hpa"], o.get("name", "observation")
    return None, ""


def estimated_confidence(cell, h, has_obs):
    """0-100 : ce que l'on sait au point de l'opérateur (pas la météo elle-même)."""
    if cell is None:
        return 0
    c = 88.0 if (h == 0 and has_obs) else 78.0
    c -= max(0.0, cell["dist_km"] - 50.0) / 100.0 * 9.0  # éloignement des points
    a = cell.get("age_h")
    if a is not None:
        c -= 0 if a <= 12 else 8 if a <= 24 else 18
    c -= min(15.0, cell["spread"] * 8.0)  # désaccord entre points voisins
    c -= h * 1.6  # l'échéance
    if has_obs and h <= 3:
        c += 6
    return int(max(5, min(95, round(c))))


def grade(c):
    return "A" if c >= 80 else "B" if c >= 65 else "C" if c >= 50 else "D"


def build_outlook(now=None, qth=None, points=(), observations=(), operator=None, ledger=None,
                  horizons=HORIZONS, radius_km=RADIUS_KM, place=""):
    """Frise 0 → 12 h au point de l'opérateur. -> {"cells": [...], "obs": ..., "tendency": ..., ...}

    2.22.1 — qth=None (position non renseignée) : frise vide marquée « no_position », rien n'est calculé ni
    enregistré ; aucune position par défaut n'est supposée."""
    now = now or datetime.now(timezone.utc)
    if qth is None:
        return {"now": now, "qth": None, "place": place, "no_position": True, "obs": None, "tendency": None,
                "tendency_src": "", "nearest": None, "age_h": None,
                "cells": [{"h": h, "time": now + timedelta(hours=h), "cell": None, "notes": [], "conf": 0,
                           "conf_kind": "estimée", "estimated": 0, "measured": None} for h in horizons]}
    obs = _fresh_obs(now, qth, observations, operator)
    tend, tend_src = _tendency(observations, operator, now, qth)
    bump = 0
    if tend is not None and tend <= -6.0:
        bump = 2
    elif tend is not None and tend <= -3.6:
        bump = 1
    cells = []
    for h in horizons:
        when = now + timedelta(hours=h)
        cell = combine_at(points, qth, when, now=now, radius_km=radius_km)
        notes = []
        if cell is not None:
            cell = dict(cell)
            if obs is not None and h in OBS_BLEND:
                k = OBS_BLEND[h]
                o_ms = ms_of_bft(obs["bft"])
                f_ms = ms_of_bft(cell["bft_mid"])
                m = o_ms * k + f_ms * (1 - k)
                shift = bft_of_ms(m) - cell["bft_mid"]
                cell["bft_lo"] = max(0, cell["bft_lo"] + shift)
                cell["bft_hi"] = max(cell["bft_lo"], cell["bft_hi"] + shift)
                cell["bft_mid"] = bft_of_ms(m)
                if obs["deg"] is not None and cell["deg"] is not None:
                    ou, ov = _uv(obs["deg"], k)
                    fu, fv = _uv(cell["deg"], 1 - k)
                    cell["deg"] = math.degrees(math.atan2(ou + fu, ov + fv)) % 360.0
                elif obs["deg"] is not None and k >= 0.5:
                    cell["deg"] = obs["deg"]
                if obs.get("sea") is not None and cell.get("sea") is not None:
                    cell["sea"] = obs["sea"] * k + cell["sea"] * (1 - k)
                if h == 0:
                    notes.append(f"d'après {obs['source']} à {obs['time']:%H:%M} UTC")
            if bump and h >= 3:
                cell["bft_lo"] += bump
                cell["bft_hi"] += bump
                cell["bft_mid"] += bump
                if h == 3:
                    notes.append("renforcement probable (pression en baisse rapide)")
        elif obs is not None and h == 0:
            cell = {"bft_lo": obs["bft"], "bft_hi": obs["bft"], "bft_mid": obs["bft"], "deg": obs["deg"],
                    "sea": obs.get("sea"), "gust": None, "wx": [], "peak_bft": None, "peak_place": "",
                    "spread": 0.0, "n_points": 0, "dist_km": 0.0, "nearest": None, "age_h": None}
            notes.append(f"d'après {obs['source']} à {obs['time']:%H:%M} UTC")
        est = estimated_confidence(cell, h, obs is not None) if cell is not None else 0
        measured = None
        if ledger is not None:  # contrôles par de vraies observations d'abord, bulletins plus récents à défaut
            measured = ledger.skill(h, now=now, kinds=("op", "obs"))
            if measured is None or measured["n"] < MIN_MEASURED:
                measured = ledger.skill(h, now=now)
        conf, conf_kind = est, "estimée"
        if measured is not None and measured["n"] >= MIN_MEASURED:
            k = min(1.0, (measured["n"] - MIN_MEASURED) / float(FULL_MEASURED - MIN_MEASURED)) * 0.5 + 0.5
            conf = int(round(measured["pct"] * k + est * (1 - k)))
            conf_kind = "mesurée"
        cells.append({"h": h, "time": when, "cell": cell, "notes": notes, "conf": conf, "conf_kind": conf_kind,
                      "estimated": est, "measured": measured})
    nearest = next((c["cell"]["nearest"] for c in cells if c["cell"] and c["cell"].get("nearest")), None)
    ages = [c["cell"]["age_h"] for c in cells if c["cell"] and c["cell"].get("age_h") is not None]
    return {"now": now, "qth": qth, "place": place, "cells": cells, "obs": obs, "tendency": tend,
            "tendency_src": tend_src, "nearest": nearest, "age_h": min(ages) if ages else None}


# ---------------------------------------------------------------------------------------- mise en forme
def _force(cell):
    lo, hi = cell["bft_lo"], cell["bft_hi"]
    return f"{lo}" if lo == hi else f"{lo}-{hi}"


def _num(x):
    return f"{x:.1f}".rstrip("0").rstrip(".").replace(".", ",")


def hpa(x):
    """« -2,5 » / « +1 » : tendance en hPa, signe toujours écrit, virgule décimale."""
    return ("+" if x > 0 else "−" if x < 0 else "") + _num(abs(x))


def cell_words(cell):
    """« sud-ouest force 4-5, rafales 7, mer 1,5 m, averses »"""
    if cell is None:
        return "pas de prévision reçue pour cette heure"
    w = f"{dir_words(cell['deg'])} force {_force(cell)}"
    if cell.get("gust") and cell["gust"] > cell["bft_hi"]:
        w += f", rafales {cell['gust']}"
    if cell.get("sea") is not None:
        w += f", mer {_num(round(cell['sea'] * 2) / 2)} m"
    if cell.get("wx"):
        w += ", " + ", ".join(cell["wx"])
    if cell.get("peak_bft") is not None and cell["peak_bft"] > cell["bft_hi"]:
        w += f" (jusqu'à {cell['peak_bft']} {('— ' + cell['peak_place']) if cell.get('peak_place') else 'au large'})"
    return w


def _conf_words(c):
    if c["conf_kind"] == "mesurée":
        m = c["measured"]
        return f"fiabilité {grade(c['conf'])} — mesurée : {m['pct']:.0f} % juste sur {m['n']} contrôles"
    return f"fiabilité {grade(c['conf'])} (estimée)"


def outlook_lines(ol):
    """Bloc texte pour le bulletin et le rapport."""
    L = ["LE TEMPS SUR VOTRE SECTEUR, DE MAINTENANT À +12 H"]
    if ol.get("no_position"):
        from wefax_station.weather.position import UNSET_TEXT

        L.append("  " + UNSET_TEXT)
        return L
    if not any(c["cell"] for c in ol["cells"]):
        L.append("  Aucune prévision par points reçue pour votre secteur : rien n'est extrapolé.")
        return L
    for c in ol["cells"]:
        label = "Maintenant" if c["h"] == 0 else f"+{c['h']} h"
        L.append(f"  {label:<11}({c['time']:%H} UTC) {cell_words(c['cell'])} — {_conf_words(c)}"
                 + (f" ; {', '.join(c['notes'])}" if c["notes"] else ""))
    n = ol.get("nearest")
    if n:
        age = ol.get("age_h")
        L.append(f"  Prévisions DWD reçues en RTTY, interpolées à votre position ; point le plus proche : "
                 f"{n['place']} ({n['dist']:.0f} km)" + (f", bulletin d'il y a {age:.0f} h." if age is not None else "."))
    if ol.get("tendency") is not None:
        L.append(f"  Tendance barométrique ({ol['tendency_src']}) : {hpa(ol['tendency'])} hPa / 3 h.")
    L.append("  Valeurs en mer près de chez vous ; à terre, le relief modifie le vent. Pas un avis officiel.")
    return L


def emergency_message(ol, callsign="", place=""):
    """Message court, à lire en phonie ou à envoyer par Winlink (6 lignes au plus)."""
    now = ol["now"]
    if ol.get("no_position"):
        return ("Position de la station non renseignée : message non préparé.\n"
                "Réglages › Plan de réception : indiquez votre locator ou latitude / longitude.")
    head = " ".join(x for x in (callsign.strip().upper(), f"{now:%d/%m %H%M}Z", place or ol.get("place") or "") if x)
    L = [head + " — temps prévu (lecture des bulletins DWD reçus en HF)"]
    by_h = {c["h"]: c for c in ol["cells"]}

    def short(c):
        x = c["cell"]
        if x is None:
            return "non disponible"
        s = f"{dir_abbr(x['deg']) or 'VAR'} {_force(x)}"
        if x.get("gust") and x["gust"] > x["bft_hi"]:
            s += f" raf {x['gust']}"
        if x.get("sea") is not None:
            s += f", mer {_num(round(x['sea'] * 2) / 2)} m"
        if x.get("wx"):
            s += ", " + "/".join(x["wx"])
        return s

    if 0 in by_h:
        L.append("Maintenant : " + short(by_h[0]))
    L.append(" · ".join(f"+{h} h : {short(by_h[h])}" for h in (3, 6, 12) if h in by_h))
    t = ol.get("tendency")
    if t is not None and abs(t) >= 1.6:
        L.append(f"Pression {'en baisse' if t < 0 else 'en hausse'}{' rapide' if abs(t) >= 3.6 else ''} "
                 f"({hpa(t)} hPa/3 h)" + (" : renforcement probable." if t <= -3.6 else "."))
    c6 = by_h.get(6) or by_h.get(3)
    if c6:
        m = c6["measured"]
        L.append(f"Fiabilité à 6 h : {grade(c6['conf'])}"
                 + (f" (mesurée {m['pct']:.0f} % sur {m['n']} contrôles)" if c6["conf_kind"] == "mesurée" else " (estimée)"))
    L.append("Pas un avis officiel.")
    return "\n".join(L)


# ---------------------------------------------------------------------------------------- carnet de vérification
def _iso(t):
    return t.astimezone(timezone.utc).isoformat(timespec="minutes")


def _dt(s):
    try:
        t = datetime.fromisoformat(s)
        return t if t.tzinfo else t.replace(tzinfo=timezone.utc)
    except (TypeError, ValueError):
        return None


def judge(entry, bft, deg):
    """Une prévision est « juste » si la force observée est dans la plage annoncée à ±1, et la direction
    à moins de 45° (direction ignorée par vent faible, force 2 au plus, ou variable)."""
    ok_force = entry["bft_lo"] - 1 <= bft <= entry["bft_hi"] + 1
    ok_dir = True
    if bft > 2 and deg is not None and entry.get("deg") is not None:
        ok_dir = angle_diff(deg, entry["deg"]) <= 45.0
    return ok_force and ok_dir


class ForecastLedger:
    """Carnet : chaque prévision émise (échéances +3, +6, +9, +12 h) est gardée puis comparée à ce qui s'est
    réellement passé :

    1. l'observation de l'opérateur (la meilleure : chez lui) ;
    2. un SYNOP / SHIP reçu à moins de 100 km ;
    3. à défaut, un bulletin émis PLUS TARD, lu à moins de 9 h de son émission (contrôle plus faible : une
       prévision récente n'est pas une observation ; la statistique le dit).
    """

    KINDS = {"op": "vos observations", "obs": "observations reçues", "later": "bulletins plus récents"}

    def __init__(self, path=None):
        self.path = Path(path) if path else None
        self.entries = []
        if self.path and self.path.exists():
            try:
                self.entries = json.loads(self.path.read_text(encoding="utf-8")).get("entries", [])
            except (OSError, ValueError):
                self.entries = []

    def save(self):
        if not self.path:
            return
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.path.with_suffix(".tmp")
            tmp.write_text(json.dumps({"version": 1, "entries": self.entries}, ensure_ascii=False, indent=0),
                           encoding="utf-8")
            tmp.replace(self.path)
        except OSError:
            pass

    RECORD_EVERY_H = 3

    def record(self, ol):
        """Garde les échéances +3 à +12 h d'une frise ; une seule prévision par échéance et par tranche de 3 h
        (la même prévision répétée d'heure en heure gonflerait le nombre de contrôles sans rien apprendre)."""
        if ol.get("no_position"):
            return 0
        now = ol["now"]
        added = 0
        for c in ol["cells"]:
            if c["h"] == 0 or c["cell"] is None or c["cell"].get("n_points", 0) == 0:
                continue
            valid = c["time"].replace(minute=0, second=0, microsecond=0)
            issued = now.replace(hour=now.hour - now.hour % self.RECORD_EVERY_H, minute=0, second=0, microsecond=0)
            key = (_iso(issued), c["h"])
            if any((e["issued"], e["h"]) == key for e in self.entries):
                continue
            x = c["cell"]
            self.entries.append({"issued": key[0], "h": c["h"], "valid": _iso(valid), "bft_lo": x["bft_lo"],
                                 "bft_hi": x["bft_hi"], "deg": None if x["deg"] is None else round(x["deg"]),
                                 "sea": None if x["sea"] is None else round(x["sea"], 1), "check": None})
            added += 1
        self.prune(now)
        return added

    def prune(self, now):
        lim = now - timedelta(days=LEDGER_KEEP_DAYS)
        self.entries = [e for e in self.entries if (_dt(e["valid"]) or now) >= lim]

    def verify(self, now, qth, observations=(), operator=None, points=()):
        """Contrôle des prévisions arrivées à échéance ; renvoie le nombre de nouveaux contrôles."""
        done = 0
        op = operator or {}
        for e in self.entries:
            if e.get("check") is not None:
                continue
            valid = _dt(e["valid"])
            if valid is None or valid > now:
                continue
            truth = None
            t_op = op.get("time")
            if op.get("bft") is not None and t_op is not None and abs((t_op - valid).total_seconds()) <= 5400:
                truth = ("op", op["bft"], dir_deg(op.get("dir")))
            if truth is None:
                best = None
                for o in observations or ():
                    if o.get("bft") is None or o.get("time") is None or o.get("lat") is None:
                        continue
                    if abs((o["time"] - valid).total_seconds()) > 5400:
                        continue
                    d = distance_km(qth, (o["lat"], o["lon"]))
                    if d <= OBS_RADIUS_KM and (best is None or d < best[0]):
                        best = (d, o)
                if best is not None:
                    truth = ("obs", best[1]["bft"], dir_deg(best[1].get("wind_dir")))
            if truth is None and points:
                issued = _dt(e["issued"])
                later = combine_at(points, qth, valid, now=now, issued_after=issued + timedelta(hours=3),
                                   max_lead_h=9.0)
                if later is not None:
                    truth = ("later", later["bft_mid"], later["deg"])
            if truth is None:
                if (now - valid).total_seconds() > 24 * 3600:
                    e["check"] = {"kind": "none"}  # plus rien ne viendra la contrôler
                continue
            kind, bft, deg = truth
            e["check"] = {"kind": kind, "bft": bft, "deg": None if deg is None else round(deg),
                          "ok": bool(judge(e, bft, deg))}
            done += 1
        return done

    def skill(self, h, now=None, days=30, kinds=("op", "obs", "later")):
        """Part des prévisions justes pour l'échéance h sur les `days` derniers jours -> {n, pct, by_kind}."""
        now = now or datetime.now(timezone.utc)
        lim = now - timedelta(days=days)
        sel = [e for e in self.entries
               if e["h"] == h and e.get("check") and e["check"].get("kind") in kinds and (_dt(e["valid"]) or now) >= lim]
        if not sel:
            return None
        by = {}
        for e in sel:
            k = e["check"]["kind"]
            n, ok = by.get(k, (0, 0))
            by[k] = (n + 1, ok + (1 if e["check"]["ok"] else 0))
        n = len(sel)
        ok = sum(1 for e in sel if e["check"]["ok"])
        return {"n": n, "pct": 100.0 * ok / n, "by_kind": by}

    def summary_lines(self, now=None):
        now = now or datetime.now(timezone.utc)
        L = []
        for h in (3, 6, 9, 12):
            s = self.skill(h, now=now)
            if s is None:
                continue
            parts = ", ".join(f"{self.KINDS[k]} {ok}/{n}" for k, (n, ok) in s["by_kind"].items())
            L.append(f"  +{h:>2} h : {s['pct']:.0f} % justes sur {s['n']} contrôles ({parts})")
        if not L:
            L.append("  Pas encore de contrôle : la fiabilité mesurée apparaît après quelques jours de réception.")
        return L

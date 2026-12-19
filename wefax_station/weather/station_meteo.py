"""Station météo de l'opérateur : relevés automatiques pour le bulletin (2.29.0).

Audit du 19/12/2026 : le bulletin ADRASEC ne parlait que de la mer, d'après les bulletins radio ; la pression,
le vent et la pluie mesurés dans le secteur n'y entraient qu'à la main (formulaire « Observations locales »).
Beaucoup d'opérateurs ont une station météo reliée à un PC ou à un Raspberry Pi du réseau local : ses relevés
restent disponibles sans Internet (le réseau local suffit).

Sources lues (Réglages › Météo › « Station météo », adresse http(s) ou chemin d'un fichier) :

* « cumulus » : fichier realtime.txt de Cumulus / CumulusMX (champs séparés par des espaces : date, heure,
  température, humidité, point de rosée, vent moyen, vent instantané, direction, intensité de pluie, pluie du
  jour, pression, …, unités en champs 14 à 17) ;
* « clientraw » : fichier clientraw.txt de Weather Display (vent moyen et rafale en nœuds, direction,
  température °C, humidité, pression hPa, pluie du jour mm) ;
* « json » : document JSON à plat, clés configurables (par défaut temp_c, humidity, pressure_hpa, wind_kmh,
  gust_kmh, wind_dir_deg, rain_mm, rain_rate_mmh).

À vérifier sur chaque installation : l'ordre des champs dépend de la version du logiciel de la station ; le
journal affiche le premier relevé décodé pour contrôle. La tendance de pression sur 3 h est calculée ici,
d'après les relevés conservés (configuration/station_meteo.json), quel que soit le format. Aucune commande
n'est envoyée au poste ni à la station.
"""

from __future__ import annotations

from wefax_station.core.errors import note_swallowed
import json
import time
from datetime import datetime, timezone
from pathlib import Path

POLL_S = 600
STALE_S = 1800
HISTORY_S = 4 * 3600
TIMEOUT_S = 6
DEFAULT_KEYS = {"temp_c": "temp_c", "humidity": "humidity", "pressure_hpa": "pressure_hpa", "wind_kmh": "wind_kmh",
                "gust_kmh": "gust_kmh", "wind_dir_deg": "wind_dir_deg", "rain_mm": "rain_mm",
                "rain_rate_mmh": "rain_rate_mmh"}
DIRS16 = ("N", "NNE", "NE", "ENE", "E", "ESE", "SE", "SSE", "S", "SSO", "SO", "OSO", "O", "ONO", "NO", "NNO")
BFT_KMH = (1, 6, 12, 20, 29, 39, 50, 62, 75, 89, 103, 118)


def bft_of_kmh(kmh):
    for f, lim in enumerate(BFT_KMH):
        if kmh < lim:
            return f
    return 12


def dir_of_deg(deg):
    return DIRS16[int((float(deg) % 360) / 22.5 + 0.5) % 16]


def _f(x):
    return float(str(x).replace(",", "."))


# ------------------------------------------------------------------ lecture des formats
def parse_cumulus(text):
    p = text.split()
    if len(p) < 17:
        raise ValueError("realtime.txt incomplet")
    wind_unit, temp_unit, press_unit, rain_unit = p[13].lower(), p[14].upper(), p[15].lower(), p[16].lower()
    k = {"m/s": 3.6, "mph": 1.609344, "kts": 1.852, "knots": 1.852, "km/h": 1.0, "kmh": 1.0}.get(wind_unit, 1.0)
    out = {"wind_kmh": _f(p[5]) * k, "gust_kmh": _f(p[6]) * k, "wind_dir_deg": _f(p[7]), "humidity": _f(p[3])}
    t = _f(p[2])
    out["temp_c"] = (t - 32.0) * 5.0 / 9.0 if temp_unit == "F" else t
    pr = _f(p[10])
    out["pressure_hpa"] = pr * 33.8639 if press_unit in ("in", "inhg") else pr
    r = 25.4 if rain_unit == "in" else 1.0
    out["rain_rate_mmh"] = _f(p[8]) * r
    out["rain_mm"] = _f(p[9]) * r
    if len(p) > 40:
        try:
            out["gust_kmh"] = max(out["gust_kmh"], _f(p[40]) * k)
        except ValueError:
            pass
    return out


def parse_clientraw(text):
    p = text.split()
    if len(p) < 8 or p[0] != "12345":
        raise ValueError("clientraw.txt non reconnu (doit commencer par 12345)")
    return {"wind_kmh": _f(p[1]) * 1.852, "gust_kmh": _f(p[2]) * 1.852, "wind_dir_deg": _f(p[3]),
            "temp_c": _f(p[4]), "humidity": _f(p[5]), "pressure_hpa": _f(p[6]), "rain_mm": _f(p[7])}


def parse_json(text, keys=None):
    keys = dict(DEFAULT_KEYS, **(keys or {}))
    d = json.loads(text)
    out = {}
    for ours, theirs in keys.items():
        v = d
        for part in str(theirs).split("."):
            v = v.get(part) if isinstance(v, dict) else None
        if v is not None:
            try:
                out[ours] = _f(v)
            except ValueError:
                pass
    if not out:
        raise ValueError("aucune des clés attendues dans le JSON")
    return out


PARSERS = {"cumulus": parse_cumulus, "clientraw": parse_clientraw, "json": parse_json}


def check_reading(r):
    """Écarte les valeurs impossibles (capteur débranché, unité mal lue)."""
    ok = {}
    limits = {"temp_c": (-40, 55), "humidity": (1, 100), "pressure_hpa": (900, 1080), "wind_kmh": (0, 250),
              "gust_kmh": (0, 300), "wind_dir_deg": (0, 360), "rain_mm": (0, 500), "rain_rate_mmh": (0, 500)}
    for k, v in r.items():
        lo, hi = limits.get(k, (-1e9, 1e9))
        if isinstance(v, (int, float)) and lo <= v <= hi:
            ok[k] = float(v)
    return ok


def fetch_text(source):
    src = str(source or "").strip()
    if not src:
        raise ValueError("aucune source")
    if src.lower().startswith(("http://", "https://")):
        import urllib.request

        with urllib.request.urlopen(src, timeout=TIMEOUT_S) as resp:  # noqa: S310 (adresse choisie par l'opérateur)
            return resp.read(200000).decode("utf-8", errors="replace")
    return Path(src).read_text(encoding="utf-8", errors="replace")


# ------------------------------------------------------------------ relevés et tendance
class WeatherStation:
    def __init__(self, store_path=None):
        self.store_path = Path(store_path) if store_path else None
        self.cfg = {"active": False, "source": "", "format": "cumulus", "keys": {}}
        self.history = []  # [(ts, relevé)]
        self.last_error = ""
        self._last_poll = 0.0
        self.load()

    def load(self):
        if self.store_path is None or not self.store_path.is_file():
            return
        try:
            d = json.loads(self.store_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return
        self.cfg.update({k: d[k] for k in ("active", "source", "format", "keys") if k in d})
        now = time.time()
        self.history = [(float(t), r) for t, r in d.get("history", []) if now - float(t) <= HISTORY_S]

    def save(self):
        if self.store_path is None:
            return
        from wefax_station.storage.atomic import atomic_json

        atomic_json(self.store_path, dict(self.cfg, history=[[t, r] for t, r in self.history]))

    def configure(self, active, source, fmt, keys=None):
        if fmt not in PARSERS:
            raise ValueError(f"format inconnu : {fmt}")
        self.cfg.update(active=bool(active), source=str(source).strip(), format=fmt, keys=dict(keys or {}))
        self.save()

    def poll(self, now=None, text=None):
        """Lit la source (text : contenu déjà lu, pour les essais). Renvoie le relevé ou None (last_error dit
        pourquoi). Ne lève jamais d'exception."""
        now = time.time() if now is None else now
        self._last_poll = now
        try:
            raw = text if text is not None else fetch_text(self.cfg["source"])
            fmt = self.cfg.get("format", "cumulus")
            r = PARSERS[fmt](raw, self.cfg.get("keys")) if fmt == "json" else PARSERS[fmt](raw)
            r = check_reading(r)
            if not r:
                raise ValueError("aucune valeur plausible")
        except Exception as exc:
            self.last_error = str(exc) or repr(exc)
            return None
        self.last_error = ""
        self.history = [(t, x) for t, x in self.history if now - t <= HISTORY_S] + [(now, r)]
        try:
            self.save()
        except Exception as _exc:
            note_swallowed("weather.station_meteo:186", _exc)
        return r

    def due(self, now=None):
        now = time.time() if now is None else now
        return bool(self.cfg.get("active") and self.cfg.get("source")) and now - self._last_poll >= POLL_S

    def latest(self, now=None, max_age_s=STALE_S):
        now = time.time() if now is None else now
        if not self.history or now - self.history[-1][0] > max_age_s:
            return None
        return self.history[-1]

    def tendency_3h(self, now=None):
        """Variation de pression (hPa) sur ≈ 3 h, ou None s'il manque des relevés (au moins 2 h 30 d'écart)."""
        now = time.time() if now is None else now
        last = self.latest(now)
        if last is None or "pressure_hpa" not in last[1]:
            return None
        old = [(t, r) for t, r in self.history if "pressure_hpa" in r and 2.5 * 3600 <= last[0] - t <= 3.5 * 3600]
        if not old:
            return None
        t0, r0 = min(old, key=lambda x: abs(last[0] - x[0] - 3 * 3600))
        return round((last[1]["pressure_hpa"] - r0["pressure_hpa"]) * 3 * 3600 / (last[0] - t0), 1)

    def as_observation(self, now=None):
        """Relevé le plus récent au format du formulaire « Observations locales » (weather/nowcast.py), ou {}."""
        from wefax_station.weather.nowcast import OPERATOR_TENDENCY

        last = self.latest(now)
        if last is None:
            return {}
        ts, r = last
        out = {"Date UTC": datetime.fromtimestamp(ts, timezone.utc).strftime("%Y-%m-%d %H:%M UTC"),
               "_source": "station météo"}
        if "pressure_hpa" in r:
            out["Pression hPa"] = f"{r['pressure_hpa']:.1f}"
        tr = self.tendency_3h(now)
        if tr is not None:
            labels = [k for k in OPERATOR_TENDENCY if "(" in k]
            out["Tendance 3 h"] = min(labels, key=lambda k: abs(OPERATOR_TENDENCY[k] - tr))
        if "temp_c" in r:
            out["Température °C"] = f"{r['temp_c']:.1f}"
        if "humidity" in r:
            out["Humidité %"] = f"{r['humidity']:.0f}"
        if "wind_kmh" in r:
            out["Force du vent"] = f"Force {bft_of_kmh(r['wind_kmh'])}"
            if "wind_dir_deg" in r and r["wind_kmh"] >= 2:
                out["Vent"] = dir_of_deg(r["wind_dir_deg"])
        return out

    def summary_line(self, now=None):
        last = self.latest(now)
        if last is None:
            return ""
        ts, r = last
        bits = []
        if "temp_c" in r:
            bits.append(f"{r['temp_c']:.1f} °C")
        if "humidity" in r:
            bits.append(f"{r['humidity']:.0f} %")
        if "pressure_hpa" in r:
            tr = self.tendency_3h(now)
            bits.append(f"{r['pressure_hpa']:.1f} hPa" + (f" ({tr:+.1f} hPa en 3 h)" if tr is not None else ""))
        if "wind_kmh" in r:
            w = f"vent {r['wind_kmh']:.0f} km/h (force {bft_of_kmh(r['wind_kmh'])})"
            if "wind_dir_deg" in r and r["wind_kmh"] >= 2:
                w += f" de {dir_of_deg(r['wind_dir_deg'])}"
            if r.get("gust_kmh"):
                w += f", rafales {r['gust_kmh']:.0f} km/h"
            bits.append(w)
        if r.get("rain_rate_mmh"):
            bits.append(f"pluie {r['rain_rate_mmh']:.1f} mm/h")
        if "rain_mm" in r:
            bits.append(f"{r['rain_mm']:.1f} mm depuis minuit")
        age = int((time.time() - ts) // 60)
        return (f"Station météo de l'opérateur ({datetime.fromtimestamp(ts, timezone.utc):%H:%M} UTC, il y a {age} min) : "
                + ", ".join(bits))

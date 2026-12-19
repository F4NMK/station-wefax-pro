"""Météo de l'espace pour la prévision de propagation (2.26.0) : activité solaire, agitation géomagnétique et
fréquences critiques mesurées par les ionosondes européennes.

Sources (consultées dans un fil séparé, seulement si l'accès Internet n'est pas coupé par l'opérateur) :
* NOAA SWPC, flux solaire à 10,7 cm (f107_cm_flux.json) : moyenne sur 90 jours → nombre de taches R ;
* NOAA SWPC, indice Kp planétaire (noaa-planetary-k-index.json) ;
* prop.kc2g.com (ionosondes GIRO / NOAA, mises à jour toutes les 15 min) : foF2 et MUF(3000) mesurés.

Sans Internet : flux solaire de la prévision officielle du cycle 25 (NOAA SWPC, table ci-dessous, mois
par mois), Kp supposé calme (2), pas de correction par les ionosondes. Le dernier relevé est gardé sur disque
(configuration/meteo_spatiale.json) et resservi tant qu'il n'est pas trop vieux.
"""

from __future__ import annotations

from wefax_station.core.errors import note_swallowed
import json
import math
import time
from datetime import datetime, timezone
from pathlib import Path

URL_FLUX = "https://services.swpc.noaa.gov/json/f107_cm_flux.json"
URL_KP = "https://services.swpc.noaa.gov/products/noaa-planetary-k-index.json"
URL_IONO = "https://prop.kc2g.com/api/stations.json"

# Prévision NOAA SWPC du cycle 25 (predicted-solar-cycle.json, relevée le 12/12/2026) : (année, mois) → flux
# solaire à 10,7 cm prévu (le modèle est réglé sur le nombre de taches équivalent au flux, voir ssn_from_flux)
PREDICTED_F107 = {
    (2026, 6): 128.1, (2026, 7): 125.5, (2026, 8): 123.3, (2026, 9): 122.1, (2026, 10): 121.2, (2026, 11): 120.9,
    (2026, 12): 121.0, (2027, 1): 121.1, (2027, 2): 120.8, (2027, 3): 120.0, (2027, 4): 118.5, (2027, 5): 116.5,
    (2027, 6): 114.0, (2027, 7): 111.5, (2027, 8): 108.8, (2027, 9): 106.3, (2027, 10): 104.0, (2027, 11): 101.8,
    (2027, 12): 99.8, (2028, 1): 97.9, (2028, 2): 96.1, (2028, 3): 94.6, (2028, 4): 93.0, (2028, 5): 91.5,
    (2028, 6): 90.1, (2028, 7): 88.7, (2028, 8): 87.4, (2028, 9): 86.2, (2028, 10): 85.0, (2028, 11): 83.9,
    (2028, 12): 82.9, (2029, 1): 81.9, (2029, 2): 80.9, (2029, 3): 80.1, (2029, 4): 79.3, (2029, 5): 78.5,
    (2029, 6): 77.8, (2029, 7): 77.1, (2029, 8): 76.4, (2029, 9): 75.8, (2029, 10): 75.3, (2029, 11): 74.7,
    (2029, 12): 74.2, (2030, 1): 73.7, (2030, 2): 73.3, (2030, 3): 72.9, (2030, 4): 72.5, (2030, 5): 72.2,
    (2030, 6): 71.9, (2030, 7): 71.6, (2030, 8): 71.3, (2030, 9): 71.0, (2030, 10): 70.7, (2030, 11): 70.5,
    (2030, 12): 70.3,
}

MAX_AGE_FLUX_S = 3 * 86400
MAX_AGE_KP_S = 9 * 3600
MAX_AGE_IONO_S = 2 * 3600
REFRESH_S = 30 * 60


def predicted_flux(when):
    """Flux solaire prévu pour le mois (interpolé entre deux mois) ; hors table : bord le plus proche."""
    keys = sorted(PREDICTED_F107)
    y, m = when.year, when.month
    if (y, m) <= keys[0]:
        return PREDICTED_F107[keys[0]]
    if (y, m) >= keys[-1]:
        return PREDICTED_F107[keys[-1]]
    a = PREDICTED_F107[(y, m)]
    ny, nm = (y + 1, 1) if m == 12 else (y, m + 1)
    b = PREDICTED_F107.get((ny, nm), a)
    return a + (b - a) * (when.day - 1) / 31.0


def predicted_ssn(when):
    return ssn_from_flux(predicted_flux(when))


def ssn_from_flux(f107):
    """Nombre de taches équivalent au flux à 10,7 cm (F = 63,7 + 0,728 R + 0,00089 R²)."""
    f = max(64.0, float(f107))
    a, b, c = 0.00089, 0.728, 63.7 - f
    return max(0.0, (-b + math.sqrt(b * b - 4 * a * c)) / (2 * a))


def _parse_time(s):
    s = str(s).replace("Z", "").replace(" ", "T")
    try:
        t = datetime.fromisoformat(s)
    except ValueError:
        return None
    return t if t.tzinfo else t.replace(tzinfo=timezone.utc)


def parse_flux(data):
    """(F10,7 du jour, moyenne sur 90 jours, instant) depuis f107_cm_flux.json (le plus récent en tête)."""
    recs = json.loads(data) if isinstance(data, (bytes, str)) else data
    day = mean = when = None
    for r in recs:
        if not isinstance(r, dict):
            continue
        if day is None and r.get("flux") is not None:
            day, when = float(r["flux"]), _parse_time(r.get("time_tag"))
        if mean is None and r.get("ninety_day_mean") is not None:
            mean = float(r["ninety_day_mean"])
        if day is not None and mean is not None:
            break
    return day, mean, when


def parse_kp(data):
    """(Kp le plus récent, instant). Accepte la forme objets {time_tag, Kp} et l'ancienne forme tableau."""
    recs = json.loads(data) if isinstance(data, (bytes, str)) else data
    best = None
    for r in recs:
        if isinstance(r, dict):
            t, k = _parse_time(r.get("time_tag")), r.get("Kp", r.get("kp"))
        elif isinstance(r, list) and len(r) >= 2 and r[0] != "time_tag":
            t, k = _parse_time(r[0]), r[1]
        else:
            continue
        try:
            k = float(k)
        except (TypeError, ValueError):
            continue
        if t is not None and (best is None or t > best[1]):
            best = (k, t)
    return best if best else (None, None)


def parse_ionosondes(data, max_age_s=MAX_AGE_IONO_S, now=None):
    """Stations de prop.kc2g.com récentes et fiables : [(code, nom, lat, lon, foF2, mufd, instant)]."""
    now = now or datetime.now(timezone.utc)
    recs = json.loads(data) if isinstance(data, (bytes, str)) else data
    out = []
    for r in recs:
        try:
            st = r.get("station") or {}
            lat, lon = float(st.get("latitude")), float(st.get("longitude"))
            lon = lon - 360.0 if lon > 180.0 else lon
            fo = r.get("fof2")
            t = _parse_time(r.get("time"))
            cs = r.get("cs")
            if fo is None or t is None:
                continue
            if cs is not None and float(cs) < 50.0:  # confiance du dépouillement automatique
                continue
            if (now - t).total_seconds() > max_age_s:
                continue
            mufd = r.get("mufd")
            out.append((str(st.get("code", "")), str(st.get("name", "")), lat, lon, float(fo),
                        float(mufd) if mufd is not None else None, t))
        except Exception:
            continue
    return out


class SpaceWeather:
    """État courant de la météo de l'espace, tenu à jour en arrière-plan et gardé sur disque."""

    def __init__(self, cache_path=None):
        self.cache_path = Path(cache_path) if cache_path else None
        self.data = {}
        self.last_attempt = 0.0
        self.last_error = ""
        if self.cache_path is not None:
            try:
                self.data = json.loads(self.cache_path.read_text(encoding="utf-8"))
            except Exception:
                self.data = {}

    # ------------------------------------------------------------------ valeurs utilisées
    def _age(self, key, now):
        t = _parse_time(self.data.get(key + "_utc")) if self.data.get(key + "_utc") else None
        return (now - t).total_seconds() if t else None

    def ssn(self, now=None):
        """(R utilisé, origine)."""
        now = now or datetime.now(timezone.utc)
        age = self._age("flux", now)
        f = self.data.get("flux_90j") or self.data.get("flux")
        if f and age is not None and age <= MAX_AGE_FLUX_S:
            what = "flux 10,7 cm moyen sur 90 j" if self.data.get("flux_90j") else "flux 10,7 cm du jour"
            return ssn_from_flux(f), f"mesuré ({what} {f:.0f})"
        return predicted_ssn(now), f"prévision NOAA du cycle solaire (flux {predicted_flux(now):.0f}, hors ligne)"

    def kp(self, now=None):
        now = now or datetime.now(timezone.utc)
        age = self._age("kp", now)
        if self.data.get("kp") is not None and age is not None and age <= MAX_AGE_KP_S:
            return float(self.data["kp"]), "mesuré"
        return 2.0, "supposé calme (hors ligne)"

    def ionosondes(self, now=None):
        now = now or datetime.now(timezone.utc)
        return parse_ionosondes(self.data.get("iono", []), now=now)

    # ------------------------------------------------------------------ téléchargement
    def due(self, now_s=None):
        return (now_s or time.time()) - self.last_attempt >= REFRESH_S

    def refresh(self, fetch, now=None):
        """Télécharge les trois sources avec `fetch(url) -> bytes` (dans un fil séparé). Renvoie la liste des
        sources obtenues ; une source en échec garde sa dernière valeur."""
        self.last_attempt = time.time()
        now = now or datetime.now(timezone.utc)
        got, errors = [], []
        try:
            day, mean, t = parse_flux(fetch(URL_FLUX))
            if day is not None:
                self.data.update(flux=day, flux_90j=mean, flux_utc=(t or now).isoformat())
                got.append("flux solaire")
        except Exception as exc:
            errors.append(f"flux solaire : {exc!r}"[:120])
        try:
            k, t = parse_kp(fetch(URL_KP))
            if k is not None:
                self.data.update(kp=k, kp_utc=t.isoformat())
                got.append("Kp")
        except Exception as exc:
            errors.append(f"Kp : {exc!r}"[:120])
        try:
            raw = json.loads(fetch(URL_IONO))
            keep = [r for r in raw if isinstance(r, dict)]
            # on ne garde que l'Europe élargie (cache léger)
            small = []
            for r in keep:
                try:
                    st = r.get("station") or {}
                    lat, lon = float(st.get("latitude")), float(st.get("longitude"))
                    lon = lon - 360.0 if lon > 180.0 else lon
                except Exception:
                    continue
                if 25.0 <= lat <= 72.0 and -25.0 <= lon <= 45.0:
                    small.append({k: r.get(k) for k in ("fof2", "mufd", "md", "time", "cs", "source")}
                                 | {"station": {k: st.get(k) for k in ("name", "code", "latitude", "longitude")}})
            self.data.update(iono=small, iono_utc=now.isoformat())
            got.append(f"ionosondes ({len(parse_ionosondes(small, now=now))} récentes)")
        except Exception as exc:
            errors.append(f"ionosondes : {exc!r}"[:120])
        self.last_error = " ; ".join(errors)
        if got:
            self.data["fetched_utc"] = now.isoformat()
            self.save()
        return got

    def save(self):
        if self.cache_path is None:
            return
        try:
            self.cache_path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.cache_path.with_suffix(".tmp")
            tmp.write_text(json.dumps(self.data, ensure_ascii=False), encoding="utf-8")
            tmp.replace(self.cache_path)
        except Exception as _exc:
            note_swallowed("propagation.space_weather:241", _exc)

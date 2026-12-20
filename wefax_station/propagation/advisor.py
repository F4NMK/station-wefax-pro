"""Conseil de fréquence par la prévision de propagation (2.26.0).

Rassemble la position de l'opérateur, le modèle (model.py) et la météo de l'espace (space_weather.py) :

* prévision pour chaque station (émetteur connu, fréquence HF) à un instant donné : MUF du trajet, absorption,
  probabilité que la fréquence passe, score en dB ;
* correction par les ionosondes : rapport foF2 mesuré / foF2 du modèle, à l'endroit et à l'heure des mesures
  récentes les plus proches du milieu du trajet (pondérées par la distance) ; appliquée en totalité dans
  l'heure qui suit la mesure puis de moins en moins (demi-vie 3 h) pour une prévision plus lointaine ;
* classement d'une famille (DWD, GYA…) et plan des 24 h (quelle fréquence à quelle heure).

Le conseil ne remplace pas les mesures : l'arbitre garde, dans l'ordre, la mesure récente, le spectre du poste,
l'historique des cartes de l'opérateur, puis seulement cette prévision (qui remplace la règle fixe « nuit de
17 à 7 h UTC »).
"""

from __future__ import annotations

from wefax_station.core.errors import note_swallowed
from datetime import datetime, timedelta, timezone

from wefax_station.propagation import model
from wefax_station.propagation.space_weather import SpaceWeather

_CURRENT = None


def current():
    """Conseiller de l'application (None tant que la station ne l'a pas créé)."""
    return _CURRENT


def install(advisor):
    global _CURRENT
    _CURRENT = advisor
    return advisor


def site_of(station):
    fam = str((station or {}).get("family", ""))
    if fam in model.SITES:
        return model.SITES[fam]
    if fam.startswith("DWD"):
        return model.SITES["DWD"]
    return None


def is_hf_sky(station):
    """Fréquence HF portée par l'ionosphère (les ondes longues et moyennes, DDH47 147 kHz et NAVTEX 490/518 kHz,
    passent par onde de sol : le modèle ne s'y applique pas)."""
    try:
        return float(station.get("freq", 0.0)) >= 1600.0 and site_of(station) is not None
    except Exception:
        return False


class PropagationAdvisor:
    IONO_RADIUS_KM = 1300.0
    IONO_HALF_LIFE_H = 3.0

    def __init__(self, cache_path=None, qth=None):
        self.sw = SpaceWeather(cache_path)
        self.qth = tuple(qth) if qth else None
        self.qth_label = ""
        self.calibration = None  # 2.29.0 — propagation/calibration.ForecastCalibration (cartes de l'opérateur)

    def set_qth(self, qth):
        self.qth = (float(qth[0]), float(qth[1])) if qth else None

    # ------------------------------------------------------------------ corrections
    def _iono_ratio(self, mid_lat, mid_lon, ssn, kp, now):
        """(rapport foF2 mesuré / modèle près du point, âge de la mesure en h, stations) ou (1, None, [])."""
        num = den = 0.0
        ages, used = [], []
        for code, name, lat, lon, fo, _mufd, t in self.sw.ionosondes(now):
            d, _, _ = model.great_circle(mid_lat, mid_lon, lat, lon)
            if d > self.IONO_RADIUS_KM:
                continue
            m = model.fof2_mhz(lat, lon, t, ssn, kp)
            if m <= 0.5:
                continue
            w = 1.0 / (d + 150.0)
            num += w * max(0.6, min(1.6, fo / m))
            den += w
            ages.append((now - t).total_seconds() / 3600.0)
            used.append(f"{name} {fo:.1f} MHz")
        if den == 0.0:
            return 1.0, None, []
        return num / den, min(ages), used

    def conditions(self, now=None):
        now = now or datetime.now(timezone.utc)
        ssn, ssn_src = self.sw.ssn(now)
        kp, kp_src = self.sw.kp(now)
        return ssn, ssn_src, kp, kp_src

    # ------------------------------------------------------------------ prévisions
    def forecast(self, station, when=None, now=None):
        """Prévision pour une station à l'instant `when` (None : pas de position, ou fréquence hors modèle)."""
        if self.qth is None or not is_hf_sky(station):
            return None
        now = now or datetime.now(timezone.utc)
        when = when or now
        tx = site_of(station)
        ssn, _s, kp, _k = self.conditions(now)
        _, mlat, mlon = model.great_circle(tx[0], tx[1], self.qth[0], self.qth[1])
        ratio, age_h, used = self._iono_ratio(mlat, mlon, ssn, kp, now)
        if age_h is not None:
            lead = max(0.0, (when - now).total_seconds() / 3600.0) + age_h
            ratio = 1.0 + (ratio - 1.0) * (1.0 if lead <= 1.0 else 0.5 ** ((lead - 1.0) / self.IONO_HALF_LIFE_H))
        fc = model.path_forecast(tx, self.qth, float(station["freq"]) / 1000.0, when, ssn, kp, fof2_ratio=ratio)
        fc.update(station=station.get("id"), site=tx[2], when=when, iono_ratio=ratio, iono_used=used)
        if self.calibration is not None:
            try:
                self.calibration.adjust(fc, station.get("id"), when)
            except Exception as _exc:
                note_swallowed("propagation.advisor:115", _exc)
        return fc

    def rank(self, stations, when=None, now=None):
        """[(station, prévision)] du plus favorable au moins favorable ; stations hors modèle exclues."""
        out = []
        for st in stations:
            fc = self.forecast(st, when, now)
            if fc is not None:
                out.append((st, fc))
        out.sort(key=lambda p: -p[1]["score_db"])
        return out

    def best(self, stations, when=None, now=None):
        r = self.rank(stations, when, now)
        return r[0] if r else None

    def decisive(self, stations, when=None, now=None, margin_db=3.0):
        """Meilleure station si elle devance nettement la suivante (≥ margin_db), sinon None."""
        r = self.rank(stations, when, now)
        if not r:
            return None
        if len(r) == 1 or r[0][1]["score_db"] - r[1][1]["score_db"] >= margin_db:
            return r[0]
        return None

    def bonus_db(self, freq_khz, utc_hour=None, stations=()):
        """Bonus (dB, ≈ −8 … +6) pour une fréquence, compatible avec l'ancienne règle fixe jour / nuit.
        None si la prévision ne s'applique pas (pas de position, fréquence hors modèle)."""
        st = next((s for s in stations if abs(float(s.get("freq", 0)) - float(freq_khz)) < 0.8), None)
        if st is None:
            return None
        now = datetime.now(timezone.utc)
        when = now
        if utc_hour is not None and int(utc_hour) != now.hour:
            when = now.replace(hour=int(utc_hour) % 24, minute=30, second=0, microsecond=0)
            if when < now - timedelta(hours=1):
                when += timedelta(days=1)
        fc = self.forecast(st, when, now)
        if fc is None:
            return None
        return max(-8.0, min(6.0, 5.0 + fc["score_db"] / 4.0))

    def plan(self, stations, start=None, hours=24, step_min=20):
        """Plan des prochaines heures pour une famille : [(début, fin, station, prévision au début)]."""
        start = start or datetime.now(timezone.utc)
        segs = []
        n = int(hours * 60 // step_min)
        for k in range(n + 1):
            t = start + timedelta(minutes=k * step_min)
            b = self.best(stations, t, now=start)
            if b is None:
                return []
            sid = b[0]["id"]
            if segs and segs[-1][2] == sid:
                segs[-1][1] = t
            else:
                segs.append([t, t, sid, b[1]])
        return [tuple(s) for s in segs]

    def curves(self, stations, start=None, hours=24, step_min=15, now=None):
        """Courbes pour l'affichage : temps, MUF, FOT (MHz) et score de chaque station. 2.33.0 — `now` : instant de
        la consultation (corrections des ionosondes), distinct du début des courbes (quelques heures avant)."""
        start = start or datetime.now(timezone.utc)
        now = now or start
        times, muf, fot, luf, scores = [], [], [], [], {s["id"]: [] for s in stations}
        for k in range(int(hours * 60 // step_min) + 1):
            t = start + timedelta(minutes=k * step_min)
            fcs = [(s, self.forecast(s, t, now=now)) for s in stations]
            fcs = [(s, f) for s, f in fcs if f is not None]
            if not fcs:
                return None
            times.append(t)
            muf.append(fcs[0][1]["muf"])
            fot.append(fcs[0][1]["fot"])
            luf.append(fcs[0][1]["luf"])
            for s, f in fcs:
                scores[s["id"]].append(f["score_db"])
        return {"times": times, "muf": muf, "fot": fot, "luf": luf, "scores": scores}

    # ------------------------------------------------------------------ texte
    def describe(self, fc):
        txt = (f"{fc['station']} {fc['verdict']} — MUF {fc['muf']:.1f} MHz, absorption {fc['absorption_db']:.0f} dB "
               f"({fc['site']} → opérateur, {fc['distance_km']:.0f} km)")
        c = fc.get("calibration")
        if c:
            txt += (f", corrigée par vos {c['n']} cartes de {c['slot']} ({c['good']} bonne(s), "
                    f"{c['mean_pct']:.0f} % en moyenne)")
        return txt

    def summary(self, families, now=None):
        """Lignes de texte : conditions puis, pour chaque famille, fréquence conseillée et changements prévus."""
        now = now or datetime.now(timezone.utc)
        if self.qth is None:
            return ["Prévision de propagation : position de la station inconnue (Réglages › Plan de réception, "
                    "ou locator dans Winlink Express)."]
        ssn, ssn_src, kp, kp_src = self.conditions(now)
        lines = [f"Activité solaire R ≈ {ssn:.0f} ({ssn_src}) · Kp {kp:.1f} ({kp_src})"
                 + (f" · réception : {self.qth_label}" if self.qth_label else "")]
        any_fc = None
        for fam, stations in families.items():
            segs = self.plan(stations, now, hours=24)
            if not segs:
                continue
            any_fc = any_fc or segs[0][3]
            cur = segs[0]
            txt = f"{fam} : {cur[2]} maintenant ({cur[3]['verdict']}, MUF {cur[3]['muf']:.1f} MHz)"
            nxt = [f"{s[2]} à {s[0]:%H:%M}" for s in segs[1:4]]
            if nxt:
                txt += " · puis " + ", ".join(nxt) + " UTC"
            lines.append(txt)
        if any_fc and any_fc.get("iono_used"):
            lines.append("Corrigé par les ionosondes : " + ", ".join(any_fc["iono_used"][:3])
                         + f" (× {any_fc['iono_ratio']:.2f})")
        elif any_fc:
            lines.append("Sans mesure d'ionosonde récente : modèle seul.")
        return lines


def scorecard(path, last=60):
    """Bilan de la prévision sur les cartes reçues (configuration/propagation_bilan.json) : texte ou ""."""
    import json
    from pathlib import Path

    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))[-last:]
    except Exception:
        return ""
    if not data:
        return ""
    same = [d for d in data if d.get("station") == d.get("conseillee")]
    other = [d for d in data if d.get("station") != d.get("conseillee")]

    def mean(rows):
        return sum(float(r.get("pixels_fiables_pct") or 0) for r in rows) / len(rows) if rows else None

    txt = (f"Bilan sur les {len(data)} dernières cartes reçues : {len(same)} sur la fréquence conseillée par la "
           "prévision")
    if same:
        txt += f" ({mean(same):.0f} % de pixels fiables en moyenne)"
    if other:
        txt += f", {len(other)} sur une autre ({mean(other):.0f} %)"
    return txt + "."

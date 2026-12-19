"""Choix de la fréquence d'une famille (2.30.0) : sorti de hybrid/arbiter.py pour être lu et testé à part.

Audit du 19/12/2026 : arbiter.py faisait 2 600 lignes et mêlait le programme, les bulletins texte, la veille et le
choix des fréquences. Ce module regroupe les décisions « quelle fréquence de la famille écouter » :

* best_family_station : mesure récente, spectre du poste, historique des cartes, prévision ;
* suited_family_station, forecast_time, forecast_pick : prévision de propagation (étalonnée sur vos cartes) ;
* _forecast_closed, observed_open : la prévision n'écarte jamais une fréquence réellement entendue ;
* quiet_scan_choice : scan sans aucune émission reconnue.

FrequencyChoiceMixin est une classe de base de HybridModeArbiter : les méthodes gardent leur nom et leur
comportement (autotest inchangé). Elles lisent l'arbitre (self.prop, self.app, self.plan) comme avant.
"""


import time

from wefax_station.core.errors import note_swallowed
from wefax_station.core.stations import RTTY_WEATHER_STATIONS, WEFAX_STATIONS
from wefax_station.weather.reliability import WeatherReliabilityEstimator


class FrequencyChoiceMixin:
    def best_family_station(self, fam, now_ts=None):
        """2.9.2 — meilleure fréquence d'une famille WEFAX : mesure de propagation (≤ 30 min) ET spectre du
        poste (≤ 5 min). Une observation spectrale plus récente que la mesure retenue, ou une mesure qui
        n'a pas reconnu d'émission, cède la place à la station vue forte sur le spectre. Le 19/11 à 06:33,
        au retour du RTTY, le poste est allé sur DDK6 (ancienne mesure) alors que DDK3 était fort."""
        ids = [s["id"] for s in WEFAX_STATIONS if s.get("family") == fam]
        best = self.prop.best(ids, max_age_s=1800)
        reason = f"mesure de propagation ({best})" if best else ""
        hint = None
        if hasattr(self.app, "spectral_best"):
            try:
                hint = self.app.spectral_best(ids)
            except Exception:
                hint = None
        if hint is not None and self._forecast_closed(hint[0]):
            # 2.27.11 — le 13/12 à 18:01, DDK6 (13 882,5 kHz) « vu net » sur le spectre (pic de bruit, +14) alors
            # que la prévision le donnait fermé (probabilité 0) : le poste y est retourné après un bulletin RTTY
            hint = None
        if hint is not None:
            sid, r = hint
            e = self.prop.get(best) if best else None
            if e is None or not e.active or float(r.get("ts", 0)) >= float(e.measured or 0) or sid == best:
                if sid != best:
                    reason = f"{sid} vu fort sur le spectre ({r.get('label', '')}, {r.get('contrast', 0):+.0f}) " + (
                        f"plus récemment que la mesure de {best}" if best else ""
                    )
                best = sid
        e = self.prop.get(best) if best else None
        if hint is None and (e is None or not e.active):
            # 2.10.0 — aucune émission reconnue dans la famille : la mesure la plus récente n'est pas un
            # critère (le 19/11 à 20:01 UTC, retour sur DDK6 13 882,5 kHz, fréquence de jour, parce que
            # c'était la dernière mesurée). On prend la fréquence adaptée à l'heure (jour / nuit).
            suited = self.suited_family_station(ids, now_ts=now_ts)
            if suited and suited != best:
                reason = f"{suited} : aucune émission reconnue récemment, " + (
                    getattr(self, "last_history_reason", "") or "fréquence adaptée à l'heure"
                )
                best = suited
        st = next((s for s in WEFAX_STATIONS if s["id"] == best), None) if best else None
        self.last_family_choice_reason = reason.strip()
        return st

    SPECTRAL_MIN_P_OPEN = 0.05

    def _forecast_closed(self, sid, now=None):
        """Fréquence que la prévision de propagation donne fermée (probabilité d'ouverture < 5 %), ou False sans
        prévision. Sert à écarter un pic de bruit vu sur le spectre, pas à interdire une fréquence entendue."""
        try:
            from wefax_station.propagation.advisor import current

            adv = current()
            st = next((s for s in WEFAX_STATIONS if s["id"] == sid), None)
            fc = adv.forecast(st, now) if (adv is not None and st is not None) else None
        except Exception:
            return False
        if fc is None or float(fc.get("p_open", 1.0)) >= self.SPECTRAL_MIN_P_OPEN:
            return False
        # l'observation l'emporte sur le modèle : le 13/12 au soir, DDK3 (7 880 kHz) prévu fermé (MUF 5,0 MHz)
        # portait à +38 sur le spectre et a donné 17 à 23 dB de SNR
        return not self.observed_open(sid)

    OBSERVED_OPEN_S = 3600

    def observed_open(self, sid, max_age_s=None, charts=False):
        """2.27.13 — station réellement entendue dans l'heure : porteuse « forte » (+20) sur la veille spectrale,
        émission WEFAX reconnue par un scan, ou (charts=True) carte reçue à 50 % de pixels fiables au moins.
        La prévision de propagation peut se tromper d'une bande entière (13/12 au soir : « MUF 5,0 MHz » alors que
        7 880 kHz portait) ; ce qui a été entendu prime."""
        max_age_s = self.OBSERVED_OPEN_S if max_age_s is None else max_age_s
        try:
            peak = self.app.spectral_peak(sid, max_age_s=max_age_s) if hasattr(self.app, "spectral_peak") else None
        except Exception:
            peak = None
        if peak is not None and peak >= 20.0:
            return True
        e = self.prop.get(sid) if getattr(self, "prop", None) is not None else None
        if e is not None and e.active and e.age_s() <= max_age_s:
            return True
        if charts:
            try:
                for c in self.recent_charts(hours=max_age_s / 3600.0):
                    if c.get("station") == sid and float(c.get("rel") or 0) >= 50.0:
                        return True
            except Exception as _exc:
                note_swallowed("hybrid.arbiter:2142", _exc)
        return False

    def suited_family_station(self, ids, now_ts=None):
        """Station de la famille la mieux adaptée à l'heure UTC.

        2.15.3 — d'abord l'historique des cartes de l'opérateur à cette heure (core/reception_history), s'il
        départage nettement les fréquences ; sinon période JOUR / NUIT et bonus de propagation généraux."""
        from datetime import datetime, timezone

        when = datetime.fromtimestamp(now_ts, timezone.utc) if now_ts else datetime.now(timezone.utc)
        self.last_history_reason = ""
        try:
            sid, why = self.reception_history().advice(ids, when.hour + when.minute / 60.0, now=when)
        except Exception:
            sid, why = None, ""
        if sid is not None:
            self.last_history_reason = why
            return sid
        # 2.26.0 — prévision de propagation (position, saison, heure, cycle solaire, ionosondes), évaluée au
        # milieu de la prochaine carte si elle commence dans les 30 min : on se cale pour la carte, pas pour
        # l'instant présent (au crépuscule, la bonne fréquence change en cours de route)
        pick = self.forecast_pick(ids, when)
        if pick is not None:
            sid, why = pick
            self.last_history_reason = why
            return sid
        is_day = 7 <= when.hour <= 17
        current = getattr(self, "wefax_return_freq_khz", None)

        def score(st):
            period = str(st.get("period", "")).upper()
            fits = ("JOUR" in period) if is_day else ("NUIT" in period)
            e = self.prop.get(st["id"])
            q = e.quality if (e is not None and e.age_s() <= 1800) else 0
            return (
                not self._forecast_closed(st["id"], when),  # 2.27.11 : jamais une fréquence prévue fermée
                fits,
                WeatherReliabilityEstimator.propagation_bonus_db(st["freq"], when.hour),
                q,
                current is not None and abs(float(st["freq"]) - float(current)) < 1.0,
            )

        cands = [s for s in WEFAX_STATIONS if s["id"] in ids]
        return max(cands, key=score)["id"] if cands else None

    def forecast_time(self, ids, when):
        """Instant pour lequel choisir la fréquence : milieu de la prochaine carte de la famille si elle commence
        dans les 30 min, sinon `when`."""
        from datetime import timedelta

        try:
            from wefax_station.core.schedules import upcoming_charts

            fam = next((s.get("family") for s in WEFAX_STATIONS if s["id"] in ids), None)
            slots = self.effective_slots(fam) if fam else []
            nxt = upcoming_charts(slots, when, horizon_min=30, n=1) if slots else []
            if nxt:
                return nxt[0][0] + timedelta(minutes=10)
        except Exception as _exc:
            note_swallowed("hybrid.arbiter:2227", _exc)
        return when

    def forecast_pick(self, ids, when=None, margin_db=3.0):
        """(id, raison) d'après la prévision de propagation si elle départage nettement les stations, sinon None."""
        from datetime import datetime, timezone

        try:
            from wefax_station.propagation.advisor import current

            adv = current()
            if adv is None:
                return None
            now = datetime.now(timezone.utc)
            when = when or now
            t = self.forecast_time(ids, when)
            stations = [s for s in list(WEFAX_STATIONS) + list(RTTY_WEATHER_STATIONS) if s["id"] in ids]
            d = adv.decisive(stations, t, now=now, margin_db=margin_db)
        except Exception:
            return None
        if d is None:
            return None
        st, fc = d
        at = "" if abs((t - when).total_seconds()) < 300 else f" pour {t:%H:%M} UTC"
        return st["id"], f"prévision de propagation{at} : {adv.describe(fc)}"

    def quiet_scan_choice(self, ids):
        """2.15.9 — contrôle de fréquences sans aucune émission reconnue (porteuse coupée entre deux cartes) :
        fréquence à garder pour la carte suivante. Ordre : station de la dernière carte reçue dans cette famille
        (moins de 1 h 30), puis historique / jour-nuit (suited_family_station). Avant : la mesure de bruit la plus
        haute décidait, au hasard des parasites — le 29/11 à 21:55 et le 30/11 à 04:28 le poste est parti sur
        DDK3 (7 880 kHz) en pleine nuit, et les analyses de 22:00 et 04:30 sur DDH3 ont été manquées.
        Renvoie (id, raison) ou (None, "")."""
        ids = list(ids)
        if not ids:
            return None, ""
        last = getattr(self, "last_chart_station", None)
        if last and last[0] in ids and time.monotonic() - last[1] < self.LAST_CHART_KEEP_S:
            return last[0], f"dernière carte reçue sur {last[0]}"
        try:
            sid = self.suited_family_station(ids)
        except Exception:
            sid = None
        if sid in ids:
            why = getattr(self, "last_history_reason", "") or "fréquence adaptée à l'heure"
            return sid, why
        return None, ""

    # ------------------------------------------------------------------ 2.15.6 : mesure rapide d'une fréquence

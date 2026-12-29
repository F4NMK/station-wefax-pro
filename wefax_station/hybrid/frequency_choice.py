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
from datetime import timedelta

from wefax_station.core.errors import note_swallowed
from wefax_station.core.stations import RTTY_WEATHER_STATIONS, WEFAX_STATIONS
from wefax_station.weather.reliability import WeatherReliabilityEstimator


class FrequencyChoiceMixin:
    # 2.47.0 — durée pendant laquelle une écoute dit encore quelque chose de la carte à venir (30 min auparavant). Journaux
    # de F4NMK du 25 au 28/12/2026, S/N moyen de 3 min d'écoute contre S/N moyen des 10 min d'une carte : corrélation 0,52
    # tout de suite, 0,46 à 5 min, 0,62 à 15 min, 0,15 à 30 min, 0,12 à une heure. Au-delà, l'historique et la prévision
    # de propagation valent mieux qu'une vieille mesure.
    MEASURE_VALID_S = 900.0

    def best_family_station(self, fam, now_ts=None):
        """2.9.2 — meilleure fréquence d'une famille WEFAX : mesure de propagation (≤ 15 min) ET spectre du
        poste (≤ 5 min). Une observation spectrale plus récente que la mesure retenue, ou une mesure qui
        n'a pas reconnu d'émission, cède la place à la station vue forte sur le spectre. Le 19/11 à 06:33,
        au retour du RTTY, le poste est allé sur DDK6 (ancienne mesure) alors que DDK3 était fort."""
        ids = [s["id"] for s in WEFAX_STATIONS if s.get("family") == fam]
        best = self.prop.best(ids, max_age_s=self.MEASURE_VALID_S)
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
            q = e.quality if (e is not None and e.age_s() <= self.MEASURE_VALID_S) else 0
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

    # ------------------------------------------------------------------ comparaison avant carte (2.33.0, 2.34.0)
    # Demandes de F4NMK du 20/12 (« un contrôle davantage dynamique pour optimiser la fréquence ») et du 22/12 (« un test
    # de fading pour déterminer la meilleure fréquence »). Les fréquences plausibles d'une famille à diffusion
    # simultanée (DWD) sont écoutées à tour de rôle, en plusieurs passages courts : le fading se juge sur des instants
    # espacés, pas sur 12 s d'affilée. L'estimation (hybrid/stability) tient compte des mesures des dernières minutes.
    PRECHART_FAMILIES = ("DWD",)
    PRECHART_LEAD_MIN_S = 120.0  # comparaison commencée entre 4 min 30 et 2 min avant la carte…
    PRECHART_LEAD_MAX_S = 270.0  # … (≈ 1 min pour trois fréquences : finie avant le START)
    PRECHART_ROUNDS = 3
    PRECHART_LISTEN_S = 5.0  # par passage
    FADING_CHECK_SHARE = 0.60  # en attente : part utile des 5 dernières minutes qui déclenche un contrôle
    FADING_CHECK_MIN_S = 150.0  # durée de mesure exigée
    FADING_CHECK_EVERY_S = 480.0
    FADING_CHECK_AFTER_S = 180.0  # ni dans les 3 min qui suivent l'heure d'une carte (2.34.1)
    FADING_CHECK_CLEAR_S = 300.0  # jamais à moins de 5 min d'une carte (la comparaison avant carte s'en charge)…
    MUTE_CHECK_S = 48.0  # … sauf fréquence muette depuis ce temps : rien à perdre (2.34.2)
    MUTE_CHECK_MAX = 2  # essais par carte
    MUTE_CHECK_EVERY_S = 75.0

    @property
    def stability(self):
        book = self.__dict__.get("_stability_book")
        if book is None:
            from wefax_station.hybrid.stability import StabilityBook

            book = self.__dict__["_stability_book"] = StabilityBook()
        return book

    def note_stability(self, now=None):
        """Mesure de la fréquence écoutée (toutes les 4 s, sans coupure) : alimente le test de fading."""
        app = self.app
        if (
            self.active_pipeline != "WEFAX"
            or self.veille_active
            or getattr(app, "carrier_scan_active", False)
            or getattr(app, "connection_busy", False)
            or getattr(app, "replay_active", False)
            or getattr(app, "aprs_session_active", False)
            or getattr(app, "_relief_probe", None) is not None
            or not getattr(app, "audio_live_connected", False)
        ):
            self._stability_station = None
            return None
        cur = next((s for s in WEFAX_STATIONS if abs(s["freq"] - float(app.radio.actual_freq_khz)) < 0.8), None)
        sid = cur["id"] if cur else None
        if sid != self.__dict__.get("_stability_station"):
            self._stability_station = sid  # QSY : la mesure suivante attend que l'audio soit celui de la station
            return None
        if sid is None:
            return None
        from wefax_station.dsp.scan_diagnostics import assess_scan_audio

        db = assess_scan_audio(app.audio_ring.copy(), app.audio_fs).get("proxy_db")
        if db is None:
            return None
        if db < 5.0 and callable(getattr(app, "station_silence", None)) and app.station_silence() == "muette":
            return None  # 2.49.1 — station qui n'émet pas : ce silence n'est pas un creux de fading
        self.stability.add(sid, db, now)
        return db

    def _comparison_allowed(self, chart_drawing):
        app = self.app
        return not (
            chart_drawing
            or self.active_pipeline != "WEFAX"
            or self.requested_mode in ("MANUEL", "RELECTURE")
            or getattr(self, "operator_choice", None) is not None
            or getattr(self, "manual_hold", False)
            or self.veille_active
            or getattr(app, "carrier_scan_active", False)
            or getattr(app, "connection_busy", False)
            or getattr(app, "aprs_session_active", False)
            or getattr(app, "winlink_session_active", False)
            or getattr(app, "replay_active", False)
            or not getattr(app.radio, "handshake_ok", False)
            or not getattr(app, "audio_live_connected", False)
        )

    def _comparison_ids(self, now):
        """Fréquence écoutée puis ses sœurs plausibles, ou []."""
        cur = next((s for s in WEFAX_STATIONS if abs(s["freq"] - float(self.app.radio.actual_freq_khz)) < 0.8), None)
        if cur is None or cur.get("family") not in self.PRECHART_FAMILIES:
            return []
        ids = [cur["id"]] + [
            s["id"] for s in WEFAX_STATIONS
            if s["family"] == cur["family"] and s["id"] != cur["id"] and not self._forecast_closed(s["id"], now)
        ]
        return ids if len(ids) >= 2 else []

    def maybe_prechart(self, now, chart_drawing=False):
        """À appeler à chaque tour de l'automatisme (STAY, cartes) : lance la comparaison si une carte de la famille
        est prévue dans 2 min à 4 min 30 et que rien ne s'y oppose. Rend True si elle est lancée."""
        if not self._comparison_allowed(chart_drawing):
            return False
        cur = next((s for s in WEFAX_STATIONS if abs(s["freq"] - float(self.app.radio.actual_freq_khz)) < 0.8), None)
        if cur is None or cur.get("family") not in self.PRECHART_FAMILIES:
            return False
        nxt = self._next_family_slot(cur["family"], now)
        if nxt is None:
            return False
        lead = (nxt - now).total_seconds()
        if not self.PRECHART_LEAD_MIN_S <= lead <= self.PRECHART_LEAD_MAX_S:
            return False
        key = (cur["family"], nxt.strftime("%Y%m%d%H%M"))
        if getattr(self, "_prechart_key", None) == key:
            return False
        self._prechart_key = key
        ids = self._comparison_ids(now)
        if not ids:
            return False
        self.run_prechart(ids, nxt)
        return True

    def maybe_fading_check(self, now, chart_drawing=False, mono=None):
        """2.34.0 — en attente de carte, fréquence écoutée rayée par le fading (part utile des 5 dernières minutes sous
        60 %) : comparaison avec ses sœurs, au plus toutes les 8 min, jamais à moins de 5 min d'une carte."""
        mono = time.monotonic() if mono is None else float(mono)
        if not self._comparison_allowed(chart_drawing):
            return False
        ids = self._comparison_ids(now)
        if not ids:
            return False
        if self._mute_check(ids, now, mono):
            return True
        if mono - float(self.__dict__.get("_fading_check_mono", -1e9)) < self.FADING_CHECK_EVERY_S:
            return False
        s = self.stability.summary(ids[0], mono, 300.0)
        if s is None or s["seconds"] < self.FADING_CHECK_MIN_S or s["share"] >= self.FADING_CHECK_SHARE:
            return False
        fam = next(x["family"] for x in WEFAX_STATIONS if x["id"] == ids[0])
        nxt = self._next_family_slot(fam, now)
        if nxt is None or not self.FADING_CHECK_CLEAR_S <= (nxt - now).total_seconds() <= 3600.0:
            return False
        # 2.34.1 — ni dans les 3 min qui suivent l'heure d'une carte : son START peut arriver d'un instant à l'autre. Le
        # 22/12 à 11:23:14, test lancé 14 s après l'heure de la carte de 11:23
        begun = self._next_family_slot(fam, now - timedelta(seconds=self.FADING_CHECK_AFTER_S))
        if begun is not None and begun <= now:
            return False
        self._fading_check_mono = mono
        self.app.log_event(
            f"🌊 Fading sur {ids[0]} en attente de carte : part utile {s['share'] * 100:.0f} %, "
            f"{s['low'] * 100:.0f} % des mesures dans un creux depuis {s['seconds'] / 60:.0f} min."
        )
        self.run_prechart(ids, nxt, rounds=2)
        return True

    def _mute_check(self, ids, now, mono):
        """2.34.2 — fréquence devenue muette autour de l'heure d'une carte (5 min avant à 3 min après) : le START n'y
        sera pas entendu, les sœurs sont essayées tout de suite. Le 22/12, DDK6 (67 % utile à 11:31) muet à partir de
        11:33 ; la carte de 11:35 n'a été reprise sur DDK3 qu'à 11:36:46, sans son haut. Le DWD émet sa porteuse
        blanche entre deux cartes : un silence y est bien une perte de propagation."""
        from wefax_station.hybrid.stability import SILENT

        s = self.stability.summary(ids[0], mono, self.MUTE_CHECK_S + 8.0)
        if s is None or s["seconds"] < self.MUTE_CHECK_S - 8.0 or s["share"] >= SILENT:
            return False
        fam = next(x["family"] for x in WEFAX_STATIONS if x["id"] == ids[0])
        slot = self._next_family_slot(fam, now - timedelta(seconds=self.FADING_CHECK_AFTER_S))
        if slot is None or (slot - now).total_seconds() > self.FADING_CHECK_CLEAR_S:
            return False
        key = (fam, slot.strftime("%Y%m%d%H%M"))
        last, n, at = self.__dict__.get("_mute_check_state", (None, 0, -1e9))
        n = n if last == key else 0
        if n >= self.MUTE_CHECK_MAX or mono - at < self.MUTE_CHECK_EVERY_S:
            return False
        self._mute_check_state = (key, n + 1, mono)
        self.app.log_event(
            f"🌊 {ids[0]} muet depuis {s['seconds']:.0f} s à l'approche de la carte de {slot:%H:%M} UTC : essai immédiat "
            f"des fréquences sœurs ({n + 1}/{self.MUTE_CHECK_MAX})."
        )
        self.run_prechart(ids, slot, rounds=1, window_s=45.0)
        return True

    ECHO_MEMORY_S = 5400.0

    def note_echo(self, sid, px, now=None):
        """2.41.0 — tremblement des traits mesuré sur la carte en cours (dsp/echo.py), retenu 1 h 30 par fréquence."""
        now = time.monotonic() if now is None else float(now)
        self.__dict__.setdefault("_echo_book", {})[sid] = (now, float(px))

    def echo_px(self, sid, now=None):
        now = time.monotonic() if now is None else float(now)
        t, px = self.__dict__.get("_echo_book", {}).get(sid, (-1e9, None))
        return px if now - t <= self.ECHO_MEMORY_S else None

    def pick_steadiest(self, ids, origin, now=None, window_s=180.0):
        """(station retenue, {id: part utile estimée}) d'après les mesures récentes. On ne quitte `origin` que pour
        4 points de mieux, et jamais vers une fréquence où rien n'est exploitable."""
        from wefax_station.dsp.echo import penalty
        from wefax_station.hybrid.stability import MIN_GAIN, SILENT, useful_share

        now = time.monotonic() if now is None else float(now)
        est = {}
        for sid in ids:
            rec = self.stability.recent(sid, now, window_s)
            if not rec:
                continue
            est[sid] = self.stability.estimate(sid, now)[0]
            if useful_share([v for _t, v in rec]) < SILENT:
                est[sid] = min(est[sid], SILENT)
            else:  # 2.41.0 — échos mesurés sur les dernières cartes : signal fort mais petits chiffres illisibles
                est[sid] = max(SILENT, est[sid] - penalty(self.echo_px(sid, now)))
        if not est:
            return origin, est
        best = max(est, key=est.get)
        if best != origin and est[best] > SILENT and est[best] >= est.get(origin, 0.0) + MIN_GAIN:
            return best, est
        return origin, est

    def run_prechart(self, ids, chart_time, rounds=None, window_s=180.0):
        from wefax_station.dsp.scan_diagnostics import assess_scan_audio
        from wefax_station.hybrid.stability import LOW_DB, expected_reliable_pct, low_share

        app = self.app
        by_id = {s["id"]: s for s in WEFAX_STATIONS}
        origin = ids[0]
        rounds = self.PRECHART_ROUNDS if rounds is None else int(rounds)
        heard = {sid: [] for sid in ids}
        self.veille_active = True
        app.carrier_scan_active = True
        self.scan_started_mono = time.monotonic()
        app.log_event(f"🎯 Avant la carte de {chart_time:%H:%M} UTC : test de fading sur {', '.join(ids)} "
                      + (f"({rounds} passages alternés de {self.PRECHART_LISTEN_S:.0f} s)." if rounds > 1
                         else f"(un passage de {self.PRECHART_LISTEN_S:.0f} s)."))
        todo = list(ids) * rounds

        def listen(sid, t_end):
            try:
                db = float(assess_scan_audio(app.audio_ring.copy(), app.audio_fs).get("proxy_db") or 0.0)
                heard[sid].append(db)
                self.stability.add(sid, db)
            except Exception as _exc:
                note_swallowed("hybrid.frequency_choice:prechart", _exc)
            if time.monotonic() < t_end and not getattr(app, "closing", False):
                app.call_later(800, lambda: listen(sid, t_end))
                return
            step()

        def step():
            if not todo or getattr(app, "closing", False):
                finish()
                return
            sid = todo.pop(0)
            self.scan_started_mono = time.monotonic()  # le chien de garde du scan (70 s) ne coupe pas la comparaison
            try:
                if abs(float(app.radio.actual_freq_khz) - float(by_id[sid]["freq"])) > 0.5:
                    app.radio.set_wefax_frequency(by_id[sid]["freq"], apply_usb_offset=True)
                    self.flush_audio_backlogs()
            except Exception as _exc:
                note_swallowed("hybrid.frequency_choice:prechart_qsy", _exc)
            app.call_later(1500, lambda: listen(sid, time.monotonic() + self.PRECHART_LISTEN_S))

        def finish():
            keep, est = self.pick_steadiest(ids, origin, window_s=window_s)
            try:
                if abs(float(app.radio.actual_freq_khz) - float(by_id[keep]["freq"])) > 0.5:
                    app.radio.set_wefax_frequency(by_id[keep]["freq"], apply_usb_offset=True)
                app.radio.update_station_metadata_by_freq(float(by_id[keep]["freq"]))
                app.sync_radio_view()
            except Exception as _exc:
                note_swallowed("hybrid.frequency_choice:prechart_final", _exc)
            for sid, share in est.items():
                vals = sorted(heard[sid]) or [0.0]
                med = vals[len(vals) // 2]
                try:
                    self.prop.update(sid, by_id[sid]["freq"], "WEFAX", int(max(5, min(95, 100 * share))), med >= LOW_DB,
                                     f"test de fading · {med:+.1f} dB · creux {low_share(vals) * 100:.0f} %",
                                     source="veille")
                except Exception as _exc:
                    note_swallowed("hybrid.frequency_choice:prechart_prop", _exc)
            if keep != origin:
                self.wefax_return_freq_khz, self.wefax_return_station = float(by_id[keep]["freq"]), keep
            self.flush_audio_backlogs()
            try:
                app.dsp.reset_filter_states()
            except Exception as _exc:
                note_swallowed("hybrid.frequency_choice:prechart_reset", _exc)
            self._stability_station = None
            self.veille_active = False
            app.carrier_scan_active = False
            app.set_busy_state(False)
            detail = " · ".join(
                f"{s} {est[s] * 100:.0f} % utile (creux {low_share(heard[s]) * 100:.0f} %)" for s in ids if s in est
            )
            app.log_event(
                f"🎯 Avant la carte de {chart_time:%H:%M} UTC : {detail} → "
                + (f"{keep} retenu (plus stable)" if keep != origin else f"{origin} gardé")
                + (f", ≈ {expected_reliable_pct(est[keep]):.0f} % de pixels fiables attendus." if keep in est else ".")
            )
            if hasattr(app, "refresh_propagation_views"):
                app.refresh_propagation_views()

        step()

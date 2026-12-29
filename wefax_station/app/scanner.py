"""Scan des fréquences WEFAX : QSY, préparation RF vérifiée, mesures, sélection finale.

Séquence : _trigger_carrier_scan → _start_scan → [_scan_next → (thread) QSY + RFVerified705
→ _rf_prepared → _rf_begin_measure → _scan_measure ×6] × stations → _finish_scan
→ (thread) QSY final → _rf_final_complete → _rf_final_resume.

2.15.14 — sans interface : minuteries, questions et affichage par les services de l'application
(INTERFACE.md, section 2).
"""

from wefax_station.core.errors import note_swallowed
import queue
import threading
import time
from datetime import datetime, timezone
import numpy as np
from wefax_station.core.stations import WEFAX_STATIONS
from wefax_station.dsp.scan_diagnostics import assess_scan_audio
from wefax_station.radio.rf_verify import RFVerified705

SCAN_REFERENCE_PAMP = 1  # 2.9.0 : P.AMP de référence pendant les mesures du scan
# 2.16.3 — familles dont les fréquences diffusent le même programme au même moment. Vérifié dans les
# journaux F4NMK du 01/12 : DDH3 et DDK3 « WEFAX probable » ensemble à 07:08 et 16:45, DDK3 et DDK6 à 10:45
# et 11:16. Pour ces familles, entre deux fréquences sœurs, la plus forte donne la même carte, plus propre.
SIMULCAST_FAMILIES = ("DWD",)
SISTER_MARGIN_DB = 8.0  # écart de niveau (proxy, dB) qui justifie de préférer la sœur la plus forte
CARRIER_MIN_CONTRAST_DB = 30.0  # porteuse blanche de la station : raie nette au-dessus du bruit
CARRIER_TOL_HZ = 40.0


# 2.17.2 — relève par une fréquence sœur EN COURS DE CARTE (DWD : même carte, même instant sur DDH3 / DDK3 / DDK6).
# Le 01/12 à 18:00, DDK3 (+22 dB à 17:45) s'est effondré au crépuscule : SNR à 0 dB pendant 5 min, carte perdue,
# alors que DDH3 recevait la même carte à +21 dB. La carte n'est pas coupée : le poste essaie la sœur quelques
# secondes, le tracé continue (même émetteur, même cadence de lignes), puis il reste sur la sœur si elle est
# nettement meilleure, sinon il revient. Seulement si la réception est durablement mauvaise (fiabilité faible).
RELIEF_TICK_MS = 2000
RELIEF_WINDOW_S = 60.0  # durée de l'effondrement avant d'essayer une sœur
RELIEF_BAD_MEDIAN_DB = 3.0
RELIEF_BAD_P80_DB = 6.0
RELIEF_SETTLE_S = 2.0  # après le QSY : CAT, AGC et filtres établis
RELIEF_PROBE_S = 8.0  # mesure sur la sœur
RELIEF_GAIN_DB = 6.0  # la sœur doit être meilleure d'au moins 6 dB…
RELIEF_MIN_DB = 8.0  # … et dépasser 8 dB
RELIEF_COOLDOWN_S = 240.0
RELIEF_MAX_PER_CHART = 3
RELIEF_MIN_P_OPEN = 0.2  # 2.27.6 — sœur prévue fermée : pas essayée (sauf entendue depuis 15 min)
RELIEF_MAX_SCORE_GAP_DB = 15.0  # 2.27.6 — ni une sœur prévue 15 dB sous la fréquence d'origine
# 2.33.0 — relève sur fading profond (essai demandé par F4NMK le 20/12) : le 20/12 à 08:04, carte DDK3 rayée par un
# fading rapide (SNR de 0 à 29 dB plusieurs fois par minute) sans jamais « s'effondrer » au sens ci-dessus
RELIEF_FADE_WINDOW_S = 120.0
RELIEF_FADE_LOW_DB = 5.0  # une mesure sous 5 dB = ligne dans un creux
RELIEF_FADE_FRACTION = 1.0 / 3.0  # plus d'un tiers des mesures dans un creux
RELIEF_FADE_PROBE_S = 16.0  # mesure plus longue sur la sœur : le fading se juge sur une durée
RELIEF_FADE_COOLDOWN_S = 300.0  # au plus un essai toutes les 5 min…
RELIEF_MUTE_DB = 3.0  # 2.36.0 — sœur muette : toutes ses mesures sous ce SNR…
RELIEF_MUTE_SAMPLES = 3  # … sur 3 mesures (≈ 5 s) : essai abandonné sans attendre la fin
RELIEF_MUTE_MEMORY_S = 600.0  # une sœur mesurée muette n'est pas réessayée pendant 10 min
RELIEF_FADE_MAX_PER_CHART = 2  # … et deux par carte (2.34.0 : le tracé n'est pas coupé, l'essai ne coûte rien)
from wefax_station.dsp.echo import too_noisy, tremble
from wefax_station.dsp.wefax_signature import wefax_signature
from wefax_station.hybrid.stability import MIN_GAIN_DRAWING, SILENT, estimate, useful_share

# 2.41.0 — relève sur échos : signal fort mais traits dédoublés (dsp/echo.py). Plus la fréquence est basse sous la MUF, plus
# les trajets sont nombreux : on n'essaie qu'une fréquence plus haute.
RELIEF_ECHO_PX = 1.3
RELIEF_ECHO_LINES = 240  # 2 min
RELIEF_ECHO_PROBE_S = 24.0
RELIEF_ECHO_GAIN = 0.8  # la sœur est gardée si le tremblement tombe à 80 % ou moins
RELIEF_ECHO_MIN_DB = 8.0
# 2.49.0 — retour après une relève : le 29/12 à 08:12:45, la carte H+84 a quitté DDK3 (28 à 33 dB, aucun creux) pour DDK6, bon
# pendant l'essai de 24 s puis muet 40 s plus tard ; rien ne ramenait le poste et la carte a perdu ses 200 dernières lignes
RELIEF_BACK_S = 14.0  # nouvelle fréquence muette depuis 14 s…
RELIEF_BACK_MIN_DB = 8.0  # … alors que l'ancienne portait au moins 8 dB quand on l'a quittée : on y retourne


class ScannerMixin:
    # ------------------------------------------------------------ lancement
    def _trigger_carrier_scan(self):
        if self.connection_busy:
            return
        if self.carrier_scan_active:
            return
        if not self.radio.handshake_ok or not self.audio_live_connected:
            self.notify_warning(
                "Scan impossible", "Une liaison CAT vérifiée et un flux audio réel sont nécessaires."
            )
            return
        if self.rx_current_line > 25:
            if not self.ask_yes_no(
                "Interruption de réception",
                "Un seul récepteur : le scan interrompt la carte. Archiver le fragment puis tester toutes les fréquences ?",
            ):
                return
            self.finish_current_chart("Fragment avant scan")
        self._start_scan()

    def _start_scan(self):
        arb = getattr(self, "hybrid_arbiter", None)
        if arb is not None:
            # Si une carte est déjà en train de se dessiner (L >= 15) avec un vrai signal, on interdit de la couper
            lines = int(getattr(self, "rx_current_line", 0))
            if (
                lines >= 15
                and not getattr(self, "waiting_after_stop", False)
                and float(getattr(self, "current_snr_db", 0.0)) >= 6.0
            ):
                arb.disarm_base_periodic_scan_timers()
                self.log_event(
                    f"🛡️ [Protection Carte Active] Scan ignoré : carte en cours à L.{lines} sur {self.radio.active_station_id}."
                )
                return None
            arb.deliberate_wefax_scan_authorized = True
            arb.scan_started_mono = time.monotonic()
            arb.flush_audio_backlogs()
        self.waiting_after_stop = False
        self.scan_origin = self.radio.actual_freq_khz
        self.scan_offset = bool(self.apply_usb_offset.get())
        self.scan_candidates = self._band_ordered_scan_list(arb)
        self.scan_results = []
        self.rx_current_line = 0
        self.rx_sheet_initialized_for_live = False
        self.carrier_scan_active = True
        self.last_periodic_scan_ts = time.monotonic()
        self.set_busy_state(True, "SCAN : toutes les fréquences, plusieurs mesures par fréquence")
        self.log_event("Debut scan integral ; reception image suspendue")
        self._log_scan_order(self.scan_candidates)
        self._scan_next()

    def _band_ordered_scan_list(self, arb):
        """2.15.6 — WEFAX, plus les fréquences RTTY du programme, une bande après l'autre (F4NMK, 29/11 :
        « tout tester sur une même bande avant de passer à une autre », pour ménager le poste)."""
        from wefax_station.core.band_order import order_by_band

        cands = [dict(s) for s in WEFAX_STATIONS]
        if arb is not None and arb.plan.get("rtty_enabled"):
            try:
                for sid in arb.program_station_ids(programs=(1, 2)):
                    st = arb._rtty_station(sid)
                    if st is not None:
                        cands.append(dict(st, _quick="RTTY"))
            except Exception as _exc:
                note_swallowed("app.scanner:115", _exc)
        start = float(getattr(self.radio, "actual_freq_khz", 0.0) or 0.0)
        return order_by_band(cands, lambda s: s["freq"], start)

    def _log_scan_order(self, cands):
        from wefax_station.core.band_order import band_changes

        start = float(getattr(self.radio, "actual_freq_khz", 0.0) or 0.0)
        freqs = ([start] if start else []) + [s["freq"] for s in cands]
        self.log_event(
            "SCAN_ORDER " + " → ".join(f"{s['id']}{'(RTTY)' if s.get('_quick') else ''}" for s in cands)
            + f" ; {band_changes(freqs)} changements de bande"
        )

    # ------------------------------------------------- station suivante
    def _scan_next(self):
        """Garde-fou anti-scission : un scan non autorisé ne coupe jamais une carte en cours."""
        arb = getattr(self, "hybrid_arbiter", None)
        if arb is not None and not arb.deliberate_wefax_scan_authorized:
            lines = int(getattr(self, "rx_current_line", 0))
            if lines >= 15 and not getattr(self, "waiting_after_stop", False):
                self.carrier_scan_active = False
                self.set_busy_state(False)
                arb.disarm_base_periodic_scan_timers()
                self.log_event(
                    f"🛡️ [ANTI-SCISSION WEFAX] Scan périodique bloqué à L.{lines} sur {self.radio.active_station_id} "
                    "— La carte continue sans interruption jusqu'au signal APT STOP !"
                )
                return None
        if not getattr(self, "scan_candidates", None):
            if arb is not None:
                arb.deliberate_wefax_scan_authorized = False
        if self.closing:
            return
        try:
            self._scan_next_station()
        except Exception as exc:
            self.carrier_scan_active = False
            self.set_busy_state(False)
            self.log_event("ECHEC SCAN : " + repr(exc))

    def _scan_next_station(self):
        if not self.scan_candidates:
            self._finish_scan()
            return
        self.scan_station = self.scan_candidates.pop(0)
        if self.scan_station.get("_quick"):
            # 2.15.6 — fréquence RTTY de la même bande : mesure rapide (table de propagation), sans profil RF
            arb = getattr(self, "hybrid_arbiter", None)
            if arb is not None:
                arb.startup_survey_pending = False
                arb.measure_quick(self.scan_station["id"], self._scan_next, label="SCAN")
            else:
                self.call_later(10, self._scan_next)
            return
        self.set_busy_state(True, "SCAN : QSY / verification RF")
        auto = bool(self.auto_rf_loop_active)
        station = self.scan_station.copy()
        offset = self.scan_offset
        self._rf_phase = "preparation"

        def worker():
            error = None
            try:
                if not self.radio.set_wefax_frequency(station["freq"], offset):
                    raise RuntimeError("QSY non confirme")
                self._prepare_rf(auto)
            except Exception as exc:
                error = repr(exc)
            self.run_on_ui_thread(lambda e=error: self._rf_prepared(e))

        threading.Thread(target=worker, daemon=True).start()

    def _prepare_rf(self, auto):
        """IC-705 : profil RF écrit puis relu (RFVerified705). Yaesu : profil CAT réception appliqué au QSY."""
        if "ICOM" in self.radio.protocol:
            # 2.9.0 — P.AMP 1 comme référence de toutes les mesures du scan
            RFVerified705(self.radio).prepare(auto, reference_pamp=SCAN_REFERENCE_PAMP)
        else:
            self.radio.apply_optimal_wefax_rx_profile(filter_idx=1)

    def _rf_prepared(self, error):
        if getattr(self, "closing", False):
            return
        if error:
            self.log_event("RF_REJECT " + self.scan_station["id"] + " : " + error)
            self._rf_phase = "rejet"
            self.call_later(50, self._scan_next)
            return
        self._sync_ui_from_hardware()
        self.scan_values = []
        self._scan_diag_samples = []
        self._wefax_scan_samples = []
        now = time.monotonic()
        self._scan_diag_after = now
        self._scan_diag_last = now
        self._wefax_scan_after = now
        self._wefax_scan_last = now
        self._rf_phase = "stabilisation"
        self.set_busy_state(True, "SCAN : RF relu conforme / stabilisation 1.8 s")
        self.call_later(1800, lambda: self._rf_begin_measure())

    def _rf_begin_measure(self):
        if getattr(self, "closing", False):
            return
        self._rf_phase = "mesure"
        self.log_event("RF_FREEZE parametres fixes pendant les mesures du scan")
        self.set_busy_state(True, "SCAN : mesure / AUTO RF suspendu")
        self._scan_measure()

    # --------------------------------------------------------- mesures
    def _scan_measure(self):
        if self.closing:
            return
        try:
            if self.last_audio_callback and time.monotonic() - self.last_audio_callback > 3:
                raise RuntimeError("Flux audio interrompu")
            self._scan_measure_window()
        except Exception as exc:
            self.carrier_scan_active = False
            self.set_busy_state(False)
            self.log_event("ECHEC MESURE : " + repr(exc))

    def _scan_measure_window(self):
        now = time.monotonic()
        cb = getattr(self, "last_audio_callback", 0)
        age = now - cb if cb else None
        fresh = bool(
            self.audio_live_connected
            and cb > self._scan_diag_after
            and cb > self._scan_diag_last
            and age is not None
            and 0 <= age < 1
        )
        if fresh:
            r = assess_scan_audio(self.audio_ring.copy(), self.audio_fs)
            self._scan_diag_last = cb
        else:
            r = dict(
                candidate=False, center_candidate=False, reasons=["stale_or_missing_audio"], proxy_db=None
            )
        self._scan_diag_samples.append(r)
        self.scan_values.append(r.get("proxy_db") if r.get("proxy_db") is not None else 0.0)

        def fmt(value):
            return "nd" if value is None else f"{value:.2f}"

        self.log_event(
            f"SCAN_DETAIL {self.scan_station['id']} window={len(self.scan_values)}/6 fresh={fresh} "
            f"proxy_db={fmt(r.get('proxy_db'))} peak_hz={fmt(r.get('peak_hz'))} "
            f"peak_db={fmt(r.get('peak_contrast_db'))} center_hz={fmt(r.get('center_hz'))} "
            f"center_prominence_db={fmt(r.get('center_prominence_db'))} "
            f"center_fraction={fmt(r.get('center_fraction'))} occupancy={fmt(r.get('occupancy'))} "
            f"span_hz={fmt(r.get('span_hz'))} rms_dbfs={fmt(r.get('rms_dbfs'))} "
            f"clip_ratio={fmt(r.get('clip_ratio'))} modulation={r.get('candidate',False)} "
            f"center_candidate={r.get('center_candidate',False)} reasons={','.join(r.get('reasons',[])) or 'none'}"
        )
        if len(self.scan_values) < 6:
            self.call_later(700, self._scan_measure)
            return
        samples = self._scan_diag_samples
        mod = [v for v in samples if v.get("candidate")]
        tones = [v for v in samples if v.get("center_candidate")]
        stable_center = len(tones) >= 4 and float(np.std([v["center_hz"] for v in tones])) <= 12
        tier = 2 if len(mod) >= 4 else (1 if stable_center else 0)
        score = (
            float(np.median([v["proxy_db"] for v in mod]))
            if tier == 2
            else float(np.median([v["center_prominence_db"] for v in tones])) if tier == 1 else float("-inf")
        )
        # 2.16.3 — porteuse blanche de la station (entre deux cartes, l'émetteur reste sur le blanc,
        # 1900 Hz + demi-shift) : la station est sur l'air, même sans modulation à cet instant. Le 01/12 à
        # 17:03, DDK3 (S9+, raie à 2320 Hz à +48 dB) était classé « rien » et le scan a pris DDH3, faible.
        carrier = self._scan_station_carrier(samples)
        if tier == 0 and len(carrier) >= 4:
            tier = 1
            score = float(np.median([v["proxy_db"] for v in carrier]))
        # Niveau 3 : structure WEFAX reconnue selon la spécification (continuité de ligne à 120 l/min,
        # START/STOP/phasage) sur les 4 dernières secondes. Une raie fixe ou un brouilleur n'y parvient pas.
        sig = self._scan_wefax_signature()
        if sig is not None:
            self.log_event(
                f"SCAN_SIGNATURE {self.scan_station['id']} {sig['verdict']} ; corr_ligne={sig['line_corr']:+.2f} "
                f"occupation={sig['occupancy']:.2f} ecart_video={sig['video_std']:.0f} apt={sig['apt']}"
            )
            if sig["confirmed"]:
                tier = 3
                score = 20.0 + 10.0 * sig["line_corr"] + 5.0 * sig["occupancy"]
        ranks = getattr(self, "_scan_signal_ranks", {})
        ranks[self.scan_station["id"]] = tier
        self._scan_signal_ranks = ranks
        self.scan_results.append((score, self.scan_station.copy()))
        status = {0: "non confirme", 1: "1900 a confirmer", 2: "modulation compatible?", 3: "WEFAX reconnu"}[
            tier
        ]
        if tier == 1 and len(carrier) >= 4:
            status = "porteuse de la station"
        valid = [v["proxy_db"] for v in samples if v.get("proxy_db") is not None]
        proxy = float(np.median(valid)) if valid else None
        levels = getattr(self, "_scan_levels", {})
        levels[self.scan_station["id"]] = proxy
        self._scan_levels = levels
        self.station_snr_map[self.scan_station["id"]] = (
            f"{proxy:+.1f} / {status}" if proxy is not None else "audio indisponible"
        )
        arb = getattr(self, "hybrid_arbiter", None)
        if arb is not None:
            arb.record_wefax_scan(self.scan_station, tier, score if np.isfinite(score) else 0.0, proxy)
        self.refresh_station_table()
        self.log_event(
            f"SCAN {self.scan_station['id']} tier={tier} modulation={len(mod)}/6 "
            f"center={len(tones)}/6 stable_center={stable_center} status={status}"
            + ("" if tier == 3 else " ; WEFAX non identifie")
        )
        self.call_later(50, self._scan_next)

    def _scan_station_carrier(self, samples):
        """Mesures où une raie fixe et nette se trouve sur le blanc de la station (1900 Hz + demi-shift)."""
        shift = 850.0 if self.scan_station.get("family") == "DWD" else 800.0
        white = 1900.0 + shift / 2.0
        return [
            v
            for v in samples
            if v.get("peak_hz") is not None
            and v.get("proxy_db") is not None
            and abs(float(v["peak_hz"]) - white) <= CARRIER_TOL_HZ
            and float(v.get("peak_contrast_db") or 0.0) >= CARRIER_MIN_CONTRAST_DB
            and float(v.get("clip_ratio") or 0.0) <= 0.01
        ]

    def _strongest_sister(self, best, eligible, ranks):
        """2.16.3 — même programme sur plusieurs fréquences : la sœur nettement plus forte, sinon None."""
        if best is None or ranks.get(best[1]["id"], 0) >= 3:
            return None  # structure WEFAX reconnue : on ne quitte pas une carte identifiée
        fam = best[1].get("family")
        if fam not in SIMULCAST_FAMILIES:
            return None
        levels = getattr(self, "_scan_levels", {})
        ref = levels.get(best[1]["id"])
        if ref is None:
            return None
        sisters = [
            r
            for r in eligible
            if r is not best
            and r[1].get("family") == fam
            and ranks.get(r[1]["id"], 0) >= 1
            and levels.get(r[1]["id"]) is not None
        ]
        if not sisters:
            return None
        top = max(sisters, key=lambda r: levels[r[1]["id"]])
        return top if levels[top[1]["id"]] >= ref + SISTER_MARGIN_DB else None

    QUIET_KEEP_PEAK_DB = 20.0  # « fort » sur la veille spectrale
    QUIET_KEEP_PEAK_AGE_S = 900

    # ------------------------------------------------- 2.27.7 : sœur choisie d'après les cartes reçues
    HISTORY_HOURS = 2.5
    HISTORY_MARGIN = 8.0  # points de « pixels fiables » d'avance exigés
    HISTORY_ALONE_MIN = 65.0  # sœur seule à avoir un historique : il doit être bon

    def _hours_label(self):
        h = float(self.HISTORY_HOURS)
        return f"{int(h)} h {int(round((h % 1) * 60)):02d}" if h % 1 else f"{int(h)} h"

    def _sister_by_history(self, best, eligible, ranks, now=None):
        """Même programme sur plusieurs fréquences : la sœur dont les cartes des 2 h 30 précédentes sont nettement
        meilleures, plutôt que celle qu'une écoute de 5 s a préférée. Renvoie (ligne du scan, raison) ou None.

        Le 13/12 à 11:31, DDK6 (13 882,5 kHz, près de la MUF) passait de « rien » à « fort » toutes les 2 min :
        une écoute de 5 s le trouve ou non selon l'instant. Une structure WEFAX reconnue (rang 3) reste décisive ;
        la sœur doit aussi être prévue ouverte (probabilité ≥ 0,5) si la prévision est disponible."""
        arb = getattr(self, "hybrid_arbiter", None)
        if best is None or arb is None or ranks.get(best[1]["id"], 0) >= 3:
            return None
        fam = best[1].get("family")
        if fam not in SIMULCAST_FAMILIES or not hasattr(arb, "recent_charts"):
            return None
        try:
            charts = arb.recent_charts(hours=self.HISTORY_HOURS, now=now)
        except Exception:
            return None
        # 2.29.0 — indice de lisibilité quand toutes les cartes comparées l'ont (ce que voit l'œil), sinon % de
        # pixels fiables (cartes reçues avant la 2.29.0)
        use_lis = all(c.get("lis") is not None for c in charts if c.get("rel") is not None)
        key, unit = ("lis", "de lisibilité") if use_lis else ("rel", "de pixels fiables")
        by_station = {}
        for c in charts:
            if c.get(key) is not None:
                by_station.setdefault(c.get("station"), []).append(float(c[key]))
        if not by_station:
            return None
        q = {sid: float(np.median(v)) for sid, v in by_station.items()}
        q_best = q.get(best[1]["id"])
        p_open = {}
        try:
            from wefax_station.propagation.advisor import current

            adv = current()
            if adv is not None:
                p_open = {s["id"]: fc.get("p_open", 1.0) for s, fc in adv.rank([r[1] for r in eligible], now)}
        except Exception:
            p_open = {}
        rows = [r for r in eligible if r is not best and r[1].get("family") == fam and r[1]["id"] in q
                and p_open.get(r[1]["id"], 1.0) >= 0.5]
        if not rows:
            return None
        top = max(rows, key=lambda r: q[r[1]["id"]])
        qt = q[top[1]["id"]]
        n = len(by_station[top[1]["id"]])
        if q_best is None:
            if qt < self.HISTORY_ALONE_MIN:
                return None
            why = (f"{n} carte(s) reçue(s) sur {top[1]['id']} en {self._hours_label()} à {qt:.0f} % {unit}, "
                   f"aucune sur {best[1]['id']} (écoute de 5 s seulement)")
        else:
            if qt < q_best + self.HISTORY_MARGIN:
                return None
            why = (f"cartes des dernières {self._hours_label()} : {top[1]['id']} {qt:.0f} % {unit} "
                   f"contre {q_best:.0f} % sur {best[1]['id']} (l'écoute de 5 s ne départage pas un signal qui fade)")
        return top, why

    # ------------------------------------------------- 2.17.2 : relève par une sœur en cours de carte
    def _relief_conditions(self):
        """Carte WEFAX en cours de tracé sur une famille à diffusion simultanée, automatisme aux commandes."""
        arb = getattr(self, "hybrid_arbiter", None)
        st = next((s for s in WEFAX_STATIONS if abs(s["freq"] - float(self.radio.actual_freq_khz)) < 0.8), None)
        return bool(
            arb is not None
            and st is not None
            and st.get("family") in SIMULCAST_FAMILIES
            and arb.active_pipeline == "WEFAX"
            and arb.requested_mode not in ("MANUEL", "RELECTURE")
            and getattr(arb, "operator_choice", None) is None
            and not getattr(arb, "manual_hold", False)
            and self.rx_decoding_active
            and int(self.rx_current_line) >= 40
            and not getattr(self, "waiting_after_stop", False)
            and not self.carrier_scan_active
            and not self.connection_busy
            and not getattr(self, "replay_active", False)
            and not getattr(self, "winlink_session_active", False)
            and self.radio.port_open
            and self.radio.handshake_ok
        ), st

    def _relief_candidates(self, st, now_utc=None):
        """Sœurs de la station, la plus prometteuse d'abord : mesure récente, historique des cartes, puis jour / nuit
        (DDH3 3855 kHz la nuit, DDK6 13882,5 kHz le jour)."""
        fam = st.get("family")
        sisters = [s for s in WEFAX_STATIONS if s.get("family") == fam and s["id"] != st["id"]]
        arb = getattr(self, "hybrid_arbiter", None)
        hour = (now_utc or datetime.now(timezone.utc)).hour
        night = hour >= 17 or hour < 7

        # 2.26.0 — à défaut de mesure récente, la prévision de propagation classe les sœurs (sinon jour / nuit)
        pred, p_open, origin_score = {}, {}, None
        try:
            from wefax_station.propagation.advisor import current

            adv = current()
            if adv is not None:
                for s, fc in adv.rank(sisters + [st], now_utc):
                    pred[s["id"]] = fc["score_db"]
                    p_open[s["id"]] = fc.get("p_open", 1.0)
                origin_score = pred.pop(st["id"], None)
                p_open.pop(st["id"], None)
        except Exception:
            pred, p_open, origin_score = {}, {}, None

        # 2.27.6 — sœurs inutiles écartées. Le 13/12 chez F4NMK, sur 21 relèves en deux jours, une seule réussie :
        # DDK3 (7 880 kHz) essayé à 04:32, 04:37, 05:29 et 05:33 UTC alors que la prévision le donnait fermé
        # (probabilité d'ouverture 0,06), et la même sœur réessayée dans la même carte après un échec. Sont
        # écartées : une sœur déjà essayée sans gain pendant cette carte, et une sœur prévue fermée (probabilité
        # d'ouverture < 0,2) ou prévue à plus de 15 dB sous la fréquence d'origine (DDH3 à midi, −25,6 dB contre
        # −2,5 dB pour DDK6), que rien n'a entendue depuis 15 min.
        failed = getattr(self, "_relief_failed", set())

        def heard_recently(s):
            e = arb.prop.get(s["id"]) if arb is not None else None
            return e is not None and e.active and e.age_s() < 900

        def known_mute(s):
            # 2.36.0 — sœur mesurée muette dans les 10 min par le test de fading, une comparaison ou une relève. Du 12
            # au 22/12 chez F4NMK, 30 relèves sans gain sur 40 : 23 vers une sœur muette, dont 8 qu'on venait de
            # mesurer muette ; chaque essai coûte une quarantaine de lignes à la carte
            if arb is None:
                return False
            rec = arb.stability.recent(s["id"], time.monotonic(), RELIEF_MUTE_MEMORY_S)
            return len(rec) >= RELIEF_MUTE_SAMPLES and useful_share([v for _t, v in rec]) < SILENT

        def plausible(s):
            if known_mute(s):
                return False
            if heard_recently(s):
                return True
            # 2.27.13 — entendue dans l'heure (porteuse forte, scan, carte) : essayée même si la prévision la dit
            # fermée. Le 13/12 de 21:04 à 21:16, DDH3 s'effondrait (SNR 0 à 9 dB) et la relève refusait DDK3,
            # « prévu fermé », alors qu'il portait à +38 à 20:35 avec 22,8 dB de SNR à 20:47
            try:
                if arb is not None and arb.observed_open(s["id"], charts=True):
                    return True
            except Exception as _exc:
                note_swallowed("app.scanner:508", _exc)
            if p_open.get(s["id"], 1.0) < RELIEF_MIN_P_OPEN:
                return False  # prévue fermée
            # très en dessous de la fréquence d'origine (DDH3 en plein jour : absorption de la couche D)
            return origin_score is None or pred.get(s["id"], origin_score) >= origin_score - RELIEF_MAX_SCORE_GAP_DB

        sisters = [s for s in sisters if s["id"] not in failed and plausible(s)]

        def key(s):
            e = arb.prop.get(s["id"]) if arb is not None else None
            recent = e.quality if (e is not None and e.age_s() < 3600 and e.active) else -1
            band_pref = pred.get(s["id"], (-s["freq"] if night else s["freq"]) / 1e6)
            return (recent, band_pref)

        return sorted(sisters, key=key, reverse=True)

    def _sister_relief_loop(self):
        try:
            if not getattr(self, "closing", False):
                self._sister_relief_tick()
                self._stability_turn = not getattr(self, "_stability_turn", False)
                arb = getattr(self, "hybrid_arbiter", None)
                if self._stability_turn and arb is not None:  # 2.34.0 — test de fading : une mesure toutes les 4 s
                    arb.note_stability()
        except Exception as exc:
            self.report_loop_error("relève par une fréquence sœur", exc)
        if not getattr(self, "closing", False):
            self.call_later(RELIEF_TICK_MS, self._sister_relief_loop)

    def _sister_relief_tick(self, now=None):
        now = time.monotonic() if now is None else float(now)
        probe = getattr(self, "_relief_probe", None)
        gen = getattr(self, "generation", None)
        if getattr(self, "_relief_gen", None) != gen:  # nouvelle carte : compteurs remis à zéro
            self._relief_gen, self._relief_count, self._relief_snr = gen, 0, []
            self._relief_failed, self._relief_none_logged = set(), False
            self._relief_fade_count, self._relief_fade_hist = 0, []
        snr = float(getattr(self, "current_snr_db", 0.0) or 0.0)
        if probe is not None:
            if probe.get("qsy_done") and now - probe["t0"] >= RELIEF_SETTLE_S:
                probe["samples"].append(snr)
            vals = probe["samples"]
            if probe.get("qsy_done") and len(vals) >= RELIEF_MUTE_SAMPLES and max(vals) < RELIEF_MUTE_DB:
                probe["mute"] = True  # 2.36.0 — rien sur la sœur : retour tout de suite
                self._relief_decide(probe)
            elif probe.get("qsy_done") and now - probe["t0"] >= RELIEF_SETTLE_S + probe.get("dur", RELIEF_PROBE_S):
                self._relief_decide(probe)
            elif now - probe["t0"] > 30.0:  # QSY sans réponse : abandon, retour à l'origine
                self._relief_probe = None
                self.log_event(f"🛟 Relève abandonnée : pas de réponse du poste en 30 s — retour sur {probe['origin']['id']}.")
                self._relief_qsy(probe["origin"], None)
            return None
        if getattr(self, "antenna_cut", False):  # 2.39.3 — antenne coupée : aucune autre fréquence ne fera mieux
            return None
        ok, st = self._relief_conditions()
        hist = self.__dict__.setdefault("_relief_snr", [])
        fhist = self.__dict__.setdefault("_relief_fade_hist", [])
        if not ok:
            hist.clear()
            fhist.clear()
            return None
        if self._relief_back_tick(now, st, snr):
            hist.clear()
            fhist.clear()
            return None
        fhist.append((now, snr))
        while fhist and now - fhist[0][0] > RELIEF_FADE_WINDOW_S:
            fhist.pop(0)
        hist.append((now, snr))
        while hist and now - hist[0][0] > RELIEF_WINDOW_S:
            hist.pop(0)
        if len(hist) < RELIEF_WINDOW_S / (RELIEF_TICK_MS / 1000.0) * 0.8 or now - hist[0][0] < RELIEF_WINDOW_S - 3:
            return None
        vals = np.array([v for _t, v in hist])
        if not (np.median(vals) < RELIEF_BAD_MEDIAN_DB and np.percentile(vals, 80) < RELIEF_BAD_P80_DB):
            return self._fading_relief(now, st, fhist) or self._echo_relief(now, st, fhist)
        if getattr(self, "_relief_count", 0) >= RELIEF_MAX_PER_CHART:
            return None
        if now - getattr(self, "_relief_last", -1e9) < RELIEF_COOLDOWN_S:
            return None
        cands = self._relief_candidates(st)
        if not cands:
            if not getattr(self, "_relief_none_logged", False):
                self._relief_none_logged = True
                self.log_event(
                    f"🛟 {st['id']} effondré depuis {int(RELIEF_WINDOW_S)} s, mais aucune autre fréquence n'est "
                    "ouverte d'après la prévision (ou toutes ont déjà été essayées) : la carte continue ici."
                )
            return None
        sister = cands[0]
        self._relief_last = now
        self._relief_count = getattr(self, "_relief_count", 0) + 1
        baseline = float(np.median(vals))
        self._relief_probe = {"t0": now, "origin": st, "sister": sister, "baseline": baseline, "samples": [],
                              "qsy_done": False}
        self.log_event(
            f"🛟 Relève en cours de carte (L.{int(self.rx_current_line)}) : {st['id']} effondré depuis "
            f"{int(RELIEF_WINDOW_S)} s (SNR médian {baseline:+.1f} dB) → essai de {sister['id']} "
            f"({sister['freq']:.1f} kHz), même carte au même instant ; le tracé continue."
        )
        self._relief_qsy(sister, self._relief_probe)
        hist.clear()
        return sister["id"]

    def _relief_kept(self, probe):
        """2.49.0 — relève gardée : on retient d'où l'on vient, tant que la carte dure."""
        base = probe.get("origin_snr", probe.get("baseline"))
        self._relief_back = {"gen": getattr(self, "generation", None), "origin": probe["origin"], "sister": probe["sister"],
                             "snr": float(base or 0.0), "low": []}

    def _relief_back_tick(self, now, st, snr):
        """2.49.0 — la fréquence choisie par la relève devient muette alors que la précédente portait : retour. Une fois."""
        back = getattr(self, "_relief_back", None)
        if back is None:
            return False
        if back["gen"] != getattr(self, "generation", None) or st["id"] != back["sister"]["id"]:
            self._relief_back = None
            return False
        if back["snr"] < RELIEF_BACK_MIN_DB:
            return False
        back["low"] = back["low"] + [now] if snr < RELIEF_MUTE_DB else []
        if len(back["low"]) < 4 or now - back["low"][0] < RELIEF_BACK_S:
            return False
        self._relief_back = None
        origin = back["origin"]
        self.__dict__.setdefault("_relief_failed", set()).add(st["id"])
        self._relief_last = self._relief_fade_last = now
        arb = getattr(self, "hybrid_arbiter", None)
        if arb is not None:
            arb.wefax_return_freq_khz, arb.wefax_return_station = float(origin["freq"]), origin["id"]
        self.log_event(f"🛟 {st['id']} muet depuis {RELIEF_BACK_S:.0f} s après la relève (L.{int(self.rx_current_line)}) : retour sur "
                       f"{origin['id']} ({origin['freq']:.1f} kHz), qui portait à {back['snr']:+.1f} dB ; le tracé continue.")
        self._relief_qsy(origin, None)
        return True

    def _fading_relief(self, now, st, fhist):
        """2.33.0 — fading profond sans effondrement : plus d'un tiers des mesures des 2 dernières minutes sous 5 dB.
        Une seule sœur essayée 16 s, au plus deux fois par carte et toutes les 5 min ; gardée seulement si sa part
        utile estimée dépasse d'au moins 8 points celle de la fréquence quittée (2.34.0)."""
        need = RELIEF_FADE_WINDOW_S / (RELIEF_TICK_MS / 1000.0) * 0.8
        if len(fhist) < need or now - fhist[0][0] < RELIEF_FADE_WINDOW_S - 3:
            return None
        vals = np.array([v for _t, v in fhist])
        low = float(np.mean(vals < RELIEF_FADE_LOW_DB))
        if low <= RELIEF_FADE_FRACTION:
            return None
        if getattr(self, "_relief_fade_count", 0) >= RELIEF_FADE_MAX_PER_CHART:
            return None
        if getattr(self, "_relief_count", 0) >= RELIEF_MAX_PER_CHART:
            return None
        if now - getattr(self, "_relief_fade_last", -1e9) < RELIEF_FADE_COOLDOWN_S:
            return None
        if now - getattr(self, "_relief_last", -1e9) < RELIEF_COOLDOWN_S:
            return None
        cands = self._relief_candidates(st)
        if not cands:
            return None
        sister = cands[0]
        self._relief_last = self._relief_fade_last = now
        self._relief_count = getattr(self, "_relief_count", 0) + 1
        self._relief_fade_count = getattr(self, "_relief_fade_count", 0) + 1
        self._relief_probe = {"t0": now, "origin": st, "sister": sister, "baseline": float(np.median(vals)),
                              "baseline_low": low, "samples": [], "qsy_done": False, "kind": "fading",
                              "baseline_est": estimate(fhist, now)[0],
                              "dur": RELIEF_FADE_PROBE_S}
        self.log_event(
            f"🛟 Fading profond sur {st['id']} (L.{int(self.rx_current_line)}) : {low * 100:.0f} % des mesures des "
            f"2 dernières minutes sous {RELIEF_FADE_LOW_DB:.0f} dB (SNR médian {float(np.median(vals)):+.1f} dB) → "
            f"essai de {sister['id']} ({sister['freq']:.1f} kHz) pendant {RELIEF_FADE_PROBE_S:.0f} s, même carte au "
            "même instant ; le tracé continue."
        )
        self._relief_qsy(sister, self._relief_probe)
        fhist.clear()
        return sister["id"]

    def _echo_relief(self, now, st, fhist):
        """2.41.0 — traits dédoublés par les échos depuis 2 min : essai d'une fréquence plus haute (même carte au même
        instant), gardée si les traits y sont plus nets. Le tracé continue."""
        line = int(self.rx_current_line)
        since = max(int(getattr(self, "_echo_from_line", 0)) if getattr(self, "_echo_gen", None) == self._relief_gen else 0, 60)
        if line - since < RELIEF_ECHO_LINES or now - getattr(self, "_echo_last_check", -1e9) < 20.0:
            return None
        self._echo_last_check = now
        px, n = tremble(self.raw_wefax_img[line - RELIEF_ECHO_LINES : line])
        arb = getattr(self, "hybrid_arbiter", None)
        if px is None or n < 150 or too_noisy(getattr(self.dsp.stream, "snr_env_db", None)):
            return None  # 2.42.0 — sous 4 dB, c'est le bruit qui fait trembler les traits
        if arb is not None:
            arb.note_echo(st["id"], px)
        if px < RELIEF_ECHO_PX or self._relief_fade_count >= RELIEF_FADE_MAX_PER_CHART or self._relief_count >= RELIEF_MAX_PER_CHART:
            return None
        if now - getattr(self, "_relief_last", -1e9) < RELIEF_COOLDOWN_S:
            return None
        cands = [s for s in self._relief_candidates(st) if s["freq"] > st["freq"]]
        if not cands:
            return None
        sister = cands[0]
        self._relief_last = self._relief_fade_last = now
        self._relief_count += 1
        self._relief_fade_count += 1
        self._relief_probe = {"t0": now, "origin": st, "sister": sister, "baseline": 0.0, "samples": [], "qsy_done": False,
                              "kind": "echo", "baseline_px": px, "dur": RELIEF_ECHO_PROBE_S,
                              "origin_snr": float(np.median([v for _t, v in fhist])) if fhist else 0.0}
        self.log_event(
            f"👥 Échos sur {st['id']} (L.{line}) : traits dédoublés (tremblement {px:.1f} px) malgré un signal suffisant → "
            f"essai de {sister['id']} ({sister['freq']:.1f} kHz) pendant {RELIEF_ECHO_PROBE_S:.0f} s, même carte au même "
            "instant ; le tracé continue."
        )
        self._relief_qsy(sister, self._relief_probe)
        fhist.clear()
        return sister["id"]

    def _echo_decide(self, probe, vals):
        sister, origin, base = probe["sister"], probe["origin"], float(probe["baseline_px"])
        line = int(self.rx_current_line)
        got = float(np.median(vals))
        low = float(np.mean(np.asarray(vals) < RELIEF_FADE_LOW_DB))
        px, n = tremble(self.raw_wefax_img[max(0, line - int(2 * (RELIEF_ECHO_PROBE_S - 2.0))) : line])
        strong = got >= RELIEF_ECHO_MIN_DB and low <= RELIEF_FADE_FRACTION
        arb = getattr(self, "hybrid_arbiter", None)
        seen = f"tremblement {px:.1f} px contre {base:.1f}" if px is not None else "trop peu de traits pour juger"
        self._echo_gen, self._echo_from_line = self._relief_gen, line
        if strong and px is not None and px <= RELIEF_ECHO_GAIN * base:
            if arb is not None:
                arb.wefax_return_freq_khz, arb.wefax_return_station = float(sister["freq"]), sister["id"]
                arb.note_echo(sister["id"], px)
            self.log_event(f"👥 Relève sur échos réussie : {sister['id']} {seen}, SNR médian {got:+.1f} dB — la carte continue "
                           f"sur {sister['id']} ({sister['freq']:.1f} kHz).")
            self._relief_kept(probe)
            return True
        self.__dict__.setdefault("_relief_failed", set()).add(sister["id"])
        self.log_event(f"👥 Relève sur échos sans gain : {sister['id']} {seen}, SNR médian {got:+.1f} dB, {low * 100:.0f} % de "
                       f"creux — retour sur {origin['id']} ({origin['freq']:.1f} kHz).")
        self._relief_qsy(origin, None)
        return False

    def _relief_qsy(self, station, probe):
        """QSY sans couper la réception (pas de « connexion occupée » : l'audio continue d'arriver, la cadence des
        lignes est conservée), sur un fil de travail ; le poste est relu par le chien de garde habituel."""
        offset = bool(self.apply_usb_offset.get())  # lu sur le fil de l'interface (variable Tk dans cette version)

        def worker():
            ok = False
            try:
                ok = bool(self.radio.set_wefax_frequency(station["freq"], offset))
            except Exception as exc:
                self.run_on_ui_thread(lambda e=exc: self.log_event(f"⚠️ Relève : QSY {station['id']} impossible : {e!r}"))

            def done():
                if probe is not None and getattr(self, "_relief_probe", None) is probe:
                    probe["qsy_done"] = ok
                    probe["t0"] = time.monotonic()
                self.sync_radio_view()

            self.run_on_ui_thread(done)

        threading.Thread(target=worker, daemon=True).start()

    def _relief_decide(self, probe):
        self._relief_probe = None
        vals = probe["samples"] or [0.0]
        got = float(np.median(vals))
        sister, origin = probe["sister"], probe["origin"]
        if probe.get("mute"):
            self.__dict__.setdefault("_relief_failed", set()).add(sister["id"])
            arb = getattr(self, "hybrid_arbiter", None)
            if arb is not None:
                t_now = time.monotonic()
                for i, v in enumerate(vals):
                    arb.stability.add(sister["id"], v, t_now - 2.0 * (len(vals) - 1 - i))
            self.log_event(
                f"🛟 Relève sans gain : {sister['id']} muet, essai abandonné après {2 * len(vals)} s — retour sur "
                f"{origin['id']} ({origin['freq']:.1f} kHz)."
            )
            self._relief_qsy(origin, None)
            return False
        if probe.get("kind") == "echo":
            return self._echo_decide(probe, vals)
        if probe.get("kind") == "fading":
            low = float(np.mean(np.asarray(vals) < RELIEF_FADE_LOW_DB))
            base_low = float(probe.get("baseline_low", 1.0))
            # 2.34.0 — comparaison des parts utiles estimées (hybrid/stability). Avant, il fallait deux fois moins de
            # creux ET une médiane au moins égale : le 21/12 à 11:44, DDK3 (+17,9 dB, 22 % de creux) refusé au profit
            # de DDK6 (+10,6 dB, 35 % de creux)
            est = estimate([(2.0 * i, v) for i, v in enumerate(vals)], 2.0 * len(vals))[0]
            if est >= float(probe.get("baseline_est", 0.5)) + MIN_GAIN_DRAWING:
                arb = getattr(self, "hybrid_arbiter", None)
                if arb is not None:
                    arb.wefax_return_freq_khz, arb.wefax_return_station = float(sister["freq"]), sister["id"]
                self.log_event(
                    f"🛟 Relève sur fading réussie : {sister['id']} {low * 100:.0f} % de creux (SNR médian {got:+.1f} dB) "
                    f"contre {base_low * 100:.0f} % ({probe['baseline']:+.1f} dB) sur {origin['id']} — la carte continue "
                    f"sur {sister['id']} ({sister['freq']:.1f} kHz)."
                )
                self._relief_kept(probe)
                return True
            self.__dict__.setdefault("_relief_failed", set()).add(sister["id"])
            self.log_event(
                f"🛟 Relève sur fading sans gain : {sister['id']} {low * 100:.0f} % de creux (SNR médian {got:+.1f} dB) "
                f"contre {base_low * 100:.0f} % ({probe['baseline']:+.1f} dB) — retour sur {origin['id']} "
                f"({origin['freq']:.1f} kHz)."
            )
            self._relief_qsy(origin, None)
            return False
        if got >= RELIEF_MIN_DB and got >= probe["baseline"] + RELIEF_GAIN_DB:
            arb = getattr(self, "hybrid_arbiter", None)
            if arb is not None:
                arb.wefax_return_freq_khz, arb.wefax_return_station = float(sister["freq"]), sister["id"]
            self.log_event(
                f"🛟 Relève réussie : {sister['id']} {got:+.1f} dB contre {probe['baseline']:+.1f} dB sur {origin['id']} "
                f"— la carte continue sur {sister['id']} ({sister['freq']:.1f} kHz)."
            )
            return True
        self.__dict__.setdefault("_relief_failed", set()).add(sister["id"])
        self.log_event(
            f"🛟 Relève sans gain : {sister['id']} {got:+.1f} dB (il faut {max(RELIEF_MIN_DB, probe['baseline'] + RELIEF_GAIN_DB):+.1f} dB) "
            f"— retour sur {origin['id']} ({origin['freq']:.1f} kHz)."
        )
        self._relief_qsy(origin, None)
        return False

    def _scan_wefax_signature(self):
        ring = getattr(self, "audio_long_ring", None)
        cb = getattr(self, "last_audio_callback", 0.0)
        if ring is None or not self.audio_live_connected or not cb or time.monotonic() - cb > 1.0:
            return None
        n = int(4.0 * self.audio_fs)
        if len(ring) < n:
            return None
        shift = 850.0 if self.scan_station.get("family") == "DWD" else 800.0
        try:
            return wefax_signature(ring[-n:].copy(), self.audio_fs, shift_hz=shift)
        except Exception as exc:
            self.log_event("Signature WEFAX : " + repr(exc))
            return None

    # ------------------------------------------------- sélection finale
    def _finish_scan(self):
        eligible = [r for r in self.scan_results if np.isfinite(r[0])]
        _arb = getattr(self, "hybrid_arbiter", None)
        if _arb is not None:
            try:
                _arb.prop.save()  # 2.15.6 : mesures RTTY faites pendant le scan
            except Exception as _exc:
                note_swallowed("app.scanner:658", _exc)
        ranks = getattr(self, "_scan_signal_ranks", {})
        best = max(eligible, key=lambda r: (ranks.get(r[1]["id"], 0), r[0])) if eligible else None
        # 2.9.1 — aucune modulation WEFAX reconnue nulle part (rang < 2 : au mieux une porteuse fixe à 1900 Hz) :
        # on ne quitte pas la famille de référence (DWD) pour cette porteuse si une carte DWD est en cours ou
        # prévue dans les 30 min. Le 18/11 à 20:44, une porteuse fixe sur 8040 kHz a envoyé le poste sur
        # Northwood pour la soirée.
        arb = getattr(self, "hybrid_arbiter", None)
        if best is not None and ranks.get(best[1]["id"], 0) < 2 and arb is not None:
            pref = arb.preferred_family()
            pref_rows = [r for r in eligible if r[1].get("family") == pref]
            if pref_rows and best[1].get("family") != pref and arb.preferred_chart_soon() is not None:
                old_best = best
                best = max(pref_rows, key=lambda r: (ranks.get(r[1]["id"], 0), r[0]))
                self.log_event(
                    f"SCAN_PREFERENCE {old_best[1]['id']} (rang {ranks.get(old_best[1]['id'], 0)}, sans modulation WEFAX) "
                    f"écarté : carte {pref} au programme, retour sur {best[1]['id']}"
                )
        sister = self._strongest_sister(best, eligible, ranks)
        if sister is not None:
            lv = getattr(self, "_scan_levels", {})
            self.log_event(
                f"SCAN_SISTER {sister[1]['id']} ({lv[sister[1]['id']]:+.1f} dB, rang {ranks.get(sister[1]['id'], 0)}) "
                f"retenu au lieu de {best[1]['id']} ({lv[best[1]['id']]:+.1f} dB, rang {ranks.get(best[1]['id'], 0)}) : "
                "même programme, signal nettement plus fort"
            )
            best = sister
        # 2.9.3 — contrôle limité à une famille (Athènes) : l'arbitre en tient compte
        # 2.33.2 — rang 0 partout : `eligible` est vide (mesures à −∞, voir 2.27.11) et Athènes n'était jamais
        # déclarée « non identifiée ». Le 20/12 chez F4NMK, poste resté sur SVJ4 de 09:08 à 09:40 sans rien entendre
        # (contrôles de 09:16 et 09:34), cartes DWD perdues alors que DDK3 portait
        fams = {r[1].get("family") for r in (eligible or self.scan_results or [])}
        if arb is not None and len(fams) == 1 and hasattr(arb, "note_family_scan"):
            try:
                arb.note_family_scan(fams.pop(), ranks.get(best[1]["id"], 0) if best else 0)
            except Exception as _exc:
                note_swallowed("app.scanner:691", _exc)
        # 2.15.9 — aucune émission reconnue nulle part (rang 0) : la mesure de bruit ne dit rien de la carte
        # suivante ; on garde la fréquence de la dernière carte, sinon l'historique ou la règle jour / nuit.
        if arb is not None and eligible and (best is None or ranks.get(best[1]["id"], 0) == 0):
            fam = best[1].get("family") if best else None
            ids = [r[1]["id"] for r in eligible if r[1].get("family") == fam]
            sid, why = arb.quiet_scan_choice(ids)
            row = next((r for r in eligible if r[1]["id"] == sid), None)
            if row is not None and row is not best:
                self.log_event(f"SCAN_QUIET aucune émission reconnue : {sid} retenu ({why}) au lieu de {best[1]['id']}")
                best = row
        # 2.27.11 — rang 0 partout : chaque mesure vaut −∞ et `eligible` est vide, si bien que le choix ci-dessus
        # (2.15.9) ne s'appliquait jamais : le poste revenait simplement sur la fréquence de départ du scan. Le 13/12
        # chez F4NMK, à 17:58 puis au redémarrage de 18:12, il est resté sur DDK6 (13 882,5 kHz, fermé la nuit)
        # pour la carte de 18:00. On choisit désormais dans la famille de la fréquence de départ, si elle a été
        # écoutée (un contrôle d'une autre famille sans résultat ramène toujours sur la famille de départ).
        quiet_rows = []
        if arb is not None and best is None and self.scan_results:
            origin = next((s for s in WEFAX_STATIONS if abs(float(s["freq"]) - float(self.scan_origin or 0)) < 0.5), None)
            fam = origin.get("family") if origin else None
            quiet_rows = [r for r in self.scan_results if fam and r[1].get("family") == fam]
            peak = None
            if origin is not None and hasattr(self, "spectral_peak"):
                try:
                    peak = self.spectral_peak(origin["id"], max_age_s=self.QUIET_KEEP_PEAK_AGE_S)
                except Exception:
                    peak = None
            if quiet_rows and peak is not None and peak >= self.QUIET_KEEP_PEAK_DB:
                # la fréquence de départ porte (porteuse vue forte sur le spectre) : on y reste. Le 13/12 à 20:50,
                # DDK3 (7 880 kHz, porteuse à +38) a été quitté pour DDH3 sur la seule prévision (MUF 5,0 MHz) :
                # SNR 22,8 dB sur DDK3, 5,5 dB sur DDH3
                row = next((r for r in quiet_rows if r[1]["id"] == origin["id"]), None)
                if row is not None:
                    self.log_event(
                        f"SCAN_QUIET aucune émission reconnue : {origin['id']} gardé, porteuse vue forte sur le spectre "
                        f"dans les {self.QUIET_KEEP_PEAK_AGE_S // 60} dernières minutes ({peak:+.0f})"
                    )
                    best = row
                    quiet_rows = []
            if quiet_rows:
                try:
                    sid, why = arb.quiet_scan_choice([r[1]["id"] for r in quiet_rows])
                except Exception:
                    sid, why = None, ""
                row = next((r for r in quiet_rows if r[1]["id"] == sid), None)
                if row is not None:
                    if abs(float(row[1]["freq"]) - float(self.scan_origin)) >= 0.5:
                        self.log_event(
                            f"SCAN_QUIET aucune émission reconnue : {sid} retenu ({why}) au lieu de "
                            f"{origin['id']}, fréquence de départ du scan"
                        )
                    best = row
        hist_pick = self._sister_by_history(best, eligible or quiet_rows, ranks)
        if hist_pick is not None:
            row, why = hist_pick
            self.log_event(f"SCAN_HISTORY {row[1]['id']} retenu au lieu de {best[1]['id']} : {why}")
            best = row
        target = best[1]["freq"] if best else self.scan_origin
        auto = bool(self.auto_rf_loop_active)
        self.connection_busy = True
        self.carrier_scan_active = True
        self.set_busy_state(True, "QSY final : verification RF")
        # 2.33.4 — carte reconnue sur la fréquence retenue : un bulletin ne passe pas devant (voir bulletin_blocked_by_chart)
        if best is not None and ranks.get(best[1]["id"], 0) >= 3 and getattr(self, "hybrid_arbiter", None) is not None:
            self.hybrid_arbiter.chart_signal_seen_mono = time.monotonic()
        self.log_event(
            f"SCAN_SELECTION target_khz={target} tier={ranks.get(best[1]['id'],0) if best else 0} "
            "(3=structure WEFAX reconnue, 2=modulation compatible, 1=1900 persistant, 0=retour)"
        )

        def worker():
            error = None
            try:
                if not self.radio.set_wefax_frequency(target, self.scan_offset):
                    raise RuntimeError("QSY final non confirme")
                self._prepare_rf(auto)
            except Exception as exc:
                error = repr(exc)
            self.run_on_ui_thread(lambda e=error: self._rf_final_complete(best, e))

        threading.Thread(target=worker, daemon=True).start()

    def _rf_final_complete(self, best, error):
        if self.closing:
            return
        self.scan_reference = None
        self.scan_wefax_reference = best[0] if (best and np.isfinite(best[0])) else None
        self.rx_sample_accumulator = np.zeros(0, np.float32)
        self.dsp.reset_filter_states()
        self._sync_ui_from_hardware()
        if error:
            self.log_event("RF_FINAL_REJECT : " + error)
            self.rx_decoding_active = False
            self.show_decoding_state()
            self.connection_busy = False
            self.carrier_scan_active = False
            self.last_scan_request = time.monotonic()
            self.set_busy_state(False)
            return
        self.log_event("RF_FINAL_READY stabilisation 1.8s")
        self.call_later(1800, lambda: self._rf_final_resume())

    def _rf_final_resume(self):
        if self.closing:
            return
        self.rx_sample_accumulator = np.zeros(0, np.float32)
        while True:
            try:
                self.rx_audio_queue.get_nowait()
            except queue.Empty:
                break
        if hasattr(self, "clear_audio_gap"):
            self.clear_audio_gap()
        self.dsp.reset_filter_states()
        self.connection_busy = False
        self.carrier_scan_active = False
        self.last_scan_request = time.monotonic()
        self.set_busy_state(False)
        self.log_event("RF_FINAL_RESUME profil verifie ; attente confirmation WEFAX")
        self.call_later(1500, lambda: self._check_audio_passband("WEFAX"))

    # ------------------------------------------------ choix d'une station par l'opérateur
    def select_wefax_station(self, station_id):
        """QSY demandé par l'opérateur (clic dans la table des stations). Une carte en cours est d'abord
        archivée, avec son accord."""
        if self.connection_busy or self.carrier_scan_active:
            return
        if self.rx_current_line > 25:
            if not self.ask_yes_no("Changement de fréquence", "Archiver la carte partielle avant le changement ?"):
                return
            self.finish_current_chart("QSY manuel")
            self.rx_current_line = 0
            self.rx_sheet_initialized_for_live = False
        for st in WEFAX_STATIONS:
            if st["id"] == station_id:
                self.radio.set_wefax_frequency(st["freq"], self.apply_usb_offset.get())
                self._sync_ui_from_hardware()
                self.refresh_image_view()
                break

    def continue_scan(self):
        """Passe à la fréquence suivante du scan en cours (contrat INTERFACE.md)."""
        return self._scan_next()

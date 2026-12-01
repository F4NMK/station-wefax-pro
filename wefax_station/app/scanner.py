"""Scan des fréquences WEFAX : QSY, préparation RF vérifiée, mesures, sélection finale.

Séquence : _trigger_carrier_scan → _start_scan → [_scan_next → (thread) QSY + RFVerified705
→ _rf_prepared → _rf_begin_measure → _scan_measure ×6] × stations → _finish_scan
→ (thread) QSY final → _rf_final_complete → _rf_final_resume.

2.15.14 — sans interface : minuteries, questions et affichage par les services de l'application
(INTERFACE.md, section 2).
"""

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
from wefax_station.dsp.wefax_signature import wefax_signature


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
            except Exception:
                pass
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
            except Exception:
                pass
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
        fams = {r[1].get("family") for r in eligible}
        if arb is not None and len(fams) == 1 and hasattr(arb, "note_family_scan"):
            try:
                arb.note_family_scan(fams.pop(), ranks.get(best[1]["id"], 0) if best else 0)
            except Exception:
                pass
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
        target = best[1]["freq"] if best else self.scan_origin
        auto = bool(self.auto_rf_loop_active)
        self.connection_busy = True
        self.carrier_scan_active = True
        self.set_busy_state(True, "QSY final : verification RF")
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
        self.scan_wefax_reference = best[0] if best else None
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

"""Chaîne de réception WEFAX : boucle temps réel, feuille de réception, START/PHASE/STOP, fin de carte.

Le cœur du décodage (_rx_decode_step) est le code historique de la version 2.0, inchangé.
Les étapes qui l'entourent sont appliquées dans l'ordre historique :
  boucle : pré-traitement socle hybride/RTTY → décodage → bandeau → masquage overlays
  fin de carte : préparation dossier portable → bandeau → géométrie 2.4 → sauvegarde 2.3 → bandeau → indexation
"""

from wefax_station.core.errors import note_swallowed
import json
import queue
import time
from datetime import datetime, timezone
from pathlib import Path
import numpy as np
import cv2
from wefax_station.core.stations import is_rtty_frequency
from wefax_station.storage.atomic import atomic_json
from wefax_station.storage import layout
from wefax_station.version import SOFTWARE_VERSION
from wefax_station.weather.geometry import estimate_geometry
from wefax_station.weather.reliability import WeatherReliabilityEstimator
from wefax_station.dsp.chart_restore import find_wrap_cut
from wefax_station.core.chart_sheet import ChartSheet
from wefax_station.core.wefax_receiver import (
    ARRIVAL_GRACE_S,
    EV_END,
    EV_IMAGE_START,
    EV_IMAGE_STOP,
    EV_PHASE_HEADER,
    EV_PHASE_SPLIT,
    EV_SEQUENCE,
    EV_START,
    EV_STOP,
    EV_STOP_UNFOLLOWED,
    EV_WAIT_START,
    ChartProtocol,
    LineSlicer,
    NoiseSheetDetector,
    ListeningClock,
    chart_is_fragment,
    end_by_flat_carrier,
    end_by_silence,
    end_by_structure,
)
from wefax_station.core.chart_archive import finalize_sheet_geometry, realign_sheet, reliable_pixels_pct, write_chart_files
from wefax_station.core.apt_protocol import AptTracker, phasing_offset
from wefax_station.dsp.wefax_signature import is_chart_structure, line_structure
from wefax_station.dsp.chart_end import ChartEndDetector


class ReceptionMixin:

    # ------------------------------------------------ feuille de réception (2.15.0 : core/chart_sheet.py)
    # La carte en cours vit dans un objet sans interface (self.sheet). Les anciens noms restent valables
    # pour tout le reste de l'application : ce sont des raccourcis vers la feuille.
    def _keep_line_audio(self, line_audio):
        """2.25.0 — audio de la ligne décimé à ~11 kHz (continu d'une ligne à l'autre), gardé par la feuille
        pour la seconde passe. None si la seconde passe est coupée ou en cas d'erreur (la réception continue)."""
        if not getattr(self, "second_pass_active", True) or not self.rx_decoding_active:
            return None
        try:
            fs = int(getattr(self.dsp, "fs", 0) or getattr(self, "audio_fs", 0) or 0)
            dec = self.__dict__.get("_line_decimator")
            if dec is None or dec.fs != fs:
                from wefax_station.dsp.second_pass import LineDecimator

                dec = self.__dict__["_line_decimator"] = LineDecimator(fs)
            return dec.push(line_audio)
        except Exception as exc:
            self.report_loop_error("audio de la seconde passe", exc)
            return None

    def _sheet_obj(self):
        s = self.__dict__.get("sheet")
        if s is None:
            s = self.__dict__["sheet"] = ChartSheet()
        return s

    def _sheet_alias(attr):  # noqa: N805 — fabrique de propriétés, utilisée dans le corps de la classe
        return property(
            lambda self: getattr(self._sheet_obj(), attr),
            lambda self, v: setattr(self._sheet_obj(), attr, v),
        )

    def _apt_obj(self):
        a = self.__dict__.get("apt")
        if a is None:
            a = self.__dict__["apt"] = AptTracker()
        return a

    def _apt_alias(attr):  # noqa: N805
        return property(
            lambda self: getattr(self._apt_obj(), attr),
            lambda self, v: setattr(self._apt_obj(), attr, v),
        )

    def _slicer(self):
        sl = self.__dict__.get("slicer")
        if sl is None:
            sl = self.__dict__["slicer"] = LineSlicer()
        return sl

    # 2.15.7 — découpe de l'audio en lignes : core/wefax_receiver.LineSlicer (anciens noms conservés)
    rx_sample_accumulator = property(
        lambda self: self._slicer().acc, lambda self, v: setattr(self._slicer(), "acc", np.asarray(v, np.float32))
    )
    rx_fractional_rem = property(
        lambda self: self._slicer().frac, lambda self, v: setattr(self._slicer(), "frac", float(v))
    )

    apt_start_hits = _apt_alias("start_hits")
    apt_stop_hits = _apt_alias("stop_hits")
    _start_window = _apt_alias("start_window")
    _stop_window = _apt_alias("stop_window")
    _phase_run = _apt_alias("phase_run")
    _phase_run_pos = _apt_alias("phase_run_pos")
    del _apt_alias

    raw_wefax_img = _sheet_alias("raw")
    processed_wefax_img = _sheet_alias("processed")
    rx_confidence_img = _sheet_alias("conf")
    rx_current_line = _sheet_alias("line")
    line_phase_offset_px = _sheet_alias("phase_offset_px")
    line_jumps_fixed = _sheet_alias("jumps_fixed")
    del _sheet_alias

    # ------------------------------------------------- boucle temps réel
    def _realtime_rx_and_spectrum_loop(self):
        cur_h = datetime.now(timezone.utc).hour
        self.current_day_period_state = 6 <= cur_h < 18
        if hasattr(self, "audio_gap_report"):
            self.audio_gap_report()  # 2.26.2 — trous d'audio comblés (journal)

        # Continuité du flux : aucun échantillon n'est jeté après un ralentissement de l'interface
        # (sauvegarde d'une carte, fenêtre ouverte…). Jeter de l'audio décalerait toutes les lignes
        # suivantes de la carte. Garde-fou mémoire uniquement au-delà de 30 s de retard.
        if hasattr(self, "rx_audio_queue") and self.rx_audio_queue.qsize() > 300:
            while self.rx_audio_queue.qsize() > 200:
                try:
                    self.rx_audio_queue.get_nowait()
                except Exception:
                    break
            self.log_event("⚠️ Retard de traitement > 30 s : audio le plus ancien abandonné")
        self._slicer().cap(int(self.audio_fs * 30.0))

        arb = getattr(self, "hybrid_arbiter", None)
        if arb is not None:
            arb.disarm_base_periodic_scan_timers()

        self.hide_roi_overlays()

        if getattr(self, "aprs_session_active", False):  # 2.30.0 — veille APRS : l'audio va au décodeur AFSK
            chunks = []
            while not self.rx_audio_queue.empty():
                try:
                    chunks.append(self.rx_audio_queue.get_nowait())
                except queue.Empty:
                    break
            if chunks:
                try:
                    self.aprs_feed(np.concatenate([np.asarray(c, dtype=np.float64).ravel() for c in chunks]))
                except Exception as exc:
                    self.log_event(f"Veille APRS : {exc!r}")
            # 2.31.2 — le spectre BF et le bandeau suivent l'audio VHF (avant : figés sur la dernière carte HF)
            try:
                if self.audio_live_connected:
                    self.last_spectrum_info = self.dsp.analyze_live_audio_spectrum(
                        self.audio_ring, auto_afc_enabled=False
                    )
                self.show_reception_counter(self.aprs_counter_text())
                self.refresh_signal_views()
            except Exception as exc:
                note_swallowed("app.reception:aprs_view", exc)
            self.call_later(180, self._realtime_rx_and_spectrum_loop)
            return

        if arb is not None and arb.active_pipeline == "RTTY":
            try:
                if not self.carrier_scan_active and not getattr(self, "connection_busy", False):
                    if self.rtty_decoder.fs != self.audio_fs:
                        self.rtty_decoder.configure(sample_rate=self.audio_fs)
                    chunks = []
                    while not self.rx_audio_queue.empty():
                        try:
                            chunks.append(self.rx_audio_queue.get_nowait())
                        except queue.Empty:
                            break
                    if chunks:
                        # tout le flux est transmis au décodeur (aucune troncature : pas de caractère perdu)
                        audio_block = np.concatenate(chunks)
                        decoded_txt, metrics = self.rtty_decoder.feed_audio(
                            audio_block, ring_buffer_2s=self.audio_ring
                        )
                        self._log_new_navtex_messages()
                        if decoded_txt:
                            self.append_bulletin_text(decoded_txt)
                    if self.audio_live_connected and self.rtty_decoder.spectral_eval_decim == 1:
                        spec_info = self.dsp.analyze_live_audio_spectrum(
                            self.audio_ring, auto_afc_enabled=False
                        )
                        self.last_spectrum_info = spec_info
                        m = self.rtty_decoder.last_metrics
                        self.current_snr_db = max(
                            float(m.get("mark_snr_db", 0.0)), float(m.get("space_snr_db", 0.0))
                        )
                    m = self.rtty_decoder.last_metrics
                    rel_rt = WeatherReliabilityEstimator.compute_rtty_reliability(
                        self.rtty_decoder, arb.rtty_raw_buffer
                    )
                    self.show_reception_counter(
                        f"📠 ÉCOUTE RTTY : {arb.active_rtty_station['id']} ({arb.active_rtty_station['freq']:.1f} kHz) | "
                        f"Squelch:{'OUVERT' if m.get('signal_compatible') else 'FERMÉ'} | "
                        f"Car.:{self.rtty_decoder.accepted_chars} | {rel_rt['badge_text']}"
                    )
                    self.refresh_signal_views()
                    self.refresh_bulletins_view()
            except Exception as exc:
                self.report_loop_error("boucle RTTY", exc)
            # 2.8.5 — en mode bulletins, le bandeau ne parle plus de carte (« WEFAX non identifié ») : il dit
            # ce que fait réellement le poste.
            b = getattr(self, "rx_step_banner", None)
            if b is not None:
                try:
                    st = self.hybrid_arbiter.active_rtty_station
                    n = len(self.hybrid_arbiter.rtty_raw_buffer)
                    b.set_step("AUDIO", "confirmed", "Flux recent", log_transition=False)
                    b.set_step(
                        "SIGNAL",
                        "confirmed" if n else "candidate",
                        f"Bulletin texte {st['id']} : {n} car. (Telescripteur)",
                        log_transition=False,
                    )
                except Exception as _exc:
                    note_swallowed("app.reception:222", _exc)
            self.call_later(180, self._realtime_rx_and_spectrum_loop)
            return

        # 2.9.0 — archive consultée et NOUVELLE carte commencée depuis (START) : retour à la vue en direct
        # après 5 lignes. Une carte déjà en cours au moment d'ouvrir l'archive ne la referme pas.
        if (
            getattr(self, "viewing_archived_file", None)
            and getattr(self, "_live_return_pending", False)
            and int(getattr(self, "rx_current_line", 0)) >= 5
            and not getattr(self, "waiting_after_stop", False)
        ):
            self._live_return_pending = False
            self.return_to_live_view()
        else:
            # 2.9.2 — consultation (archive ou « Dernière carte ») oubliée pendant une réception
            try:
                self.view_idle_check()
            except Exception as _exc:
                note_swallowed("app.reception:241", _exc)

        res = self._rx_loop_with_banner()
        self.hide_roi_overlays()
        return res

    def _rx_loop_with_banner(self):
        res = self._rx_decode_step()
        b = getattr(self, "rx_step_banner", None)
        if b is not None:
            aud_ok = bool(getattr(self, "audio_live_connected", False))
            b.set_step(
                "AUDIO",
                "confirmed" if aud_ok else "idle",
                "Flux recent" if aud_ok else "Inactif",
                log_transition=False,
            )
            lines = int(getattr(self, "rx_current_line", 0))
            snr = float(getattr(self, "current_snr_db", 0.0))
            snr_shown = float(getattr(self, "raw_snr_db", snr))
            if lines >= 1 and not getattr(self, "waiting_after_stop", False):
                b.set_step("IMAGE", "active", f"{lines} lignes tracees", log_transition=(lines == 1))
                b.set_step("SIGNAL", "confirmed", f"SNR {snr_shown:+.1f} dB", log_transition=False)
            elif snr >= 6.0:
                b.set_step("SIGNAL", "candidate", "Candidat radio, WEFAX non identifie")
            else:
                b.set_step("SIGNAL", "idle", "Pas de candidat actuel")
        return res

    def _rx_decode_step(self):
        """
        Boucle temps réel :
        1. Détecte START (300.0 ± 3.5 Hz) : exige 5 lignes consécutives si une carte est déjà en cours (>90 lignes)
           afin d'empêcher toute coupure (split) sur des traits d'isobares.
        2. Détecte PHASE : cale automatiquement l'offset de marge (`line_phase_offset_px`) sur l'impulsion de synchro.
        3. Détecte STOP (450.0 ± 4.5 Hz) : sauvegarde la carte, prépare une nouvelle feuille vierge et met le tracé
           en attente (`waiting_after_stop = True`) jusqu'au prochain vrai START/PHASE pour ne jamais empiler deux cartes.
        """
        try:
            self._tick_listening_clock()
            self._poll_live_restore()
            # 2.16.0 — pendant une relecture, l'audio ne vient pas du poste : une connexion CAT en cours ne le
            # jette plus (le START d'un enregistrement rejoué au démarrage, poste absent, était perdu)
            if (self.carrier_scan_active or getattr(self, "connection_busy", False)) and not getattr(
                self, "replay_active", False
            ):
                while not self.rx_audio_queue.empty():
                    try:
                        self.rx_audio_queue.get_nowait()
                    except queue.Empty:
                        break
                self.rx_sample_accumulator = np.zeros(0, np.float32)
                if hasattr(self, "clear_audio_gap"):
                    self.clear_audio_gap()
                self.call_later(180, self._realtime_rx_and_spectrum_loop)
                return

            # durée de ligne exacte, corrigée de l'erreur d'horloge de la carte son mesurée au phasage
            exact_samples_per_line = self.dsp.samples_per_line()

            if self.audio_live_connected:
                chunks = []
                while not self.rx_audio_queue.empty():
                    try:
                        chunks.append(self.rx_audio_queue.get_nowait())
                    except queue.Empty:
                        break
                if chunks:
                    new_audio = np.concatenate(chunks)
                    self._slicer().push(new_audio)
            elif getattr(self, "demo_enabled", False):
                if self.rx_decoding_active and self.rx_sheet_initialized_for_live:
                    ref_h = self.reference_sim_chart.shape[0]
                    sim_line_px = self.reference_sim_chart[self.rx_current_line % ref_h, :]
                    n_gen = int(round(exact_samples_per_line))
                    sim_audio = self.dsp.synthesize_wefax_fm_line(sim_line_px, n_gen)
                    self.audio_ring = sim_audio
                    self._slicer().push(sim_audio)

            if self.audio_live_connected or (self.rx_decoding_active and self.rx_sheet_initialized_for_live):
                spec_info = self.dsp.analyze_live_audio_spectrum(
                    self.audio_ring, auto_afc_enabled=self.upstream_hf_cond_active
                )
                self.last_spectrum_info = spec_info
                self.current_snr_db = spec_info["snr_db"]
                self.raw_snr_db = float(spec_info.get("snr_raw_db", spec_info["snr_db"]))
                verdict = self.dsp.assess_wefax_signal(self.audio_ring)
                self.wefax_signal_verdict = verdict["verdict"]
                self.carrier_locked = verdict["verdict"] == "wefax_synced"
                self.station_snr_map[self.radio.active_station_id] = f"{self.current_snr_db:+.1f} dB"

                if not self.carrier_locked and self.rx_current_line == 0:
                    self._set_wefax_protocol_stage("PORTEUSE")
                elif spec_info.get("carrier_2300") and self.rx_current_line < 15:
                    self._set_wefax_protocol_stage("TEST_BLANC")
                elif spec_info.get("carrier_1500") and self.rx_current_line < 15:
                    self._set_wefax_protocol_stage("TEST_NOIR")

            lines_decoded_this_tick = 0
            slicer = self._slicer()
            while slicer.ready(exact_samples_per_line):
                line_audio = slicer.next_line(exact_samples_per_line)
                kept_audio = self._keep_line_audio(line_audio)  # 2.25.0 — pour la seconde passe

                signal_above_squelch = (self.current_snr_db >= self.snr_squelch_threshold_db) or (
                    not self.audio_live_connected
                )
                if not signal_above_squelch and self.rx_current_line < 25:
                    self._set_wefax_protocol_stage("PORTEUSE")

                if self.rx_decoding_active and not self.carrier_scan_active:
                    self.dsp.fm_center_hz = 1900.0
                    self.dsp.fm_shift_hz = float(
                        getattr(
                            self,
                            "wefax_shift_override_hz",
                            850.0 if self.radio.active_station_family == "DWD" else 800.0,
                        )
                    )
                    px_row, apt_tone = self.dsp.demodulate_line_fm(
                        line_audio,
                        line_width=1809,
                        qrn_blanker=self.qrn_blanker_var.get(),
                        upstream_conditioner=self.upstream_hf_cond_active,
                    )
                    self._track_clock_calibration()
                    image_evidence = self._update_image_evidence(px_row, apt_tone)

                    observation = getattr(self.dsp, "protocol_observation", {})
                    protocol_state = apt_tone or "NONE"
                    if protocol_state != getattr(self, "_last_protocol_state", None):
                        self._last_protocol_state = protocol_state
                        self.log_event(
                            f"WEFAX_OBSERVE state={protocol_state} "
                            f"valid={observation.get('valid')} shift={self.dsp.fm_shift_hz} "
                            f"mod_hz={observation.get('apt_modulation_hz')} "
                            f"phase_stable={observation.get('phase_stable')} synchronized={observation.get('synchronized', False)}"
                        )

                    if apt_tone == "START_576":
                        self._set_wefax_protocol_stage("START")
                        self._note_start_glimpse()
                    elif apt_tone == "PHASE":
                        self._set_wefax_protocol_stage("PHASE")
                    elif apt_tone == "TEST_BLANC":
                        self._set_wefax_protocol_stage("TEST_BLANC")
                    elif apt_tone == "TEST_NOIR":
                        self._set_wefax_protocol_stage("TEST_NOIR")
                    elif apt_tone == "STOP":
                        self._set_wefax_protocol_stage("STOP")

                    if self.apt_auto_start_active:
                        # 1. Gestion de START : 3 lignes sur 4 en début/veille, mais 5 lignes consécutives exigées
                        # si une carte est déjà en cours (>90 lignes) pour interdire tout split intempestif !
                        # (règles : core/apt_protocol.py)
                        flow = None
                        for ev, data in self._chart_protocol().step(
                            apt_tone,
                            self.rx_current_line,
                            getattr(self, "waiting_after_stop", False),
                            self.rx_decoding_active,
                            observation.get("phase_position"),
                            self.PHASE_SPLIT_LINES,
                            bool(getattr(self, "phase_locked_from_header", False)),
                        ):
                            flow = self._apply_protocol_event(ev, data)
                        if flow == "continue":
                            continue
                        if flow == "break":
                            break

                    # Tant que waiting_after_stop est actif, on n'empile aucune ligne parasite avant le prochain
                    # START/PHASE — sauf si une vraie carte est déjà en cours (START manqué pendant un fading) :
                    # 8 lignes consécutives avec la structure d'une carte.
                    if getattr(self, "waiting_after_stop", False):
                        # 2.15.7 — salve START lue sur l'image pendant l'attente (démodulateur trop gêné par le
                        # fading pour la confirmer) : la carte suivante est prise avec son haut.
                        if self.rx_decoding_active:
                            flow = None
                            for ev, data in self._chart_protocol().waiting_line(px_row):
                                flow = self._apply_protocol_event(ev, data)
                            if flow == "continue":
                                continue
                        if image_evidence and self.rx_decoding_active and signal_above_squelch:
                            self.waiting_after_stop = False
                            self.pin_completed = False
                            self._reset_blank_rx_sheet()
                            self.rx_image_armed = True
                            self.rx_sheet_had_evidence = True
                            self.log_event(
                                "🖼️ Carte en cours détectée sans START (structure WEFAX sur 8 lignes) : "
                                "tracé repris en cours de route."
                            )
                            self._apply_start_glimpse()
                        else:
                            continue

                    # Le reste de la salve START (5 s = 10 lignes) n'est pas de l'image : il n'est plus tracé
                    # en haut de carte (bande hachurée observée sur la carte DDK6 du 15/11 07:54).
                    if apt_tone == "START_576" and self.rx_current_line < 30:
                        continue

                    if self.rx_decoding_active and (
                        signal_above_squelch
                        or self.rx_current_line >= 25
                        or getattr(self, "rx_image_armed", False)
                    ):
                        # Rien n'est tracé tant qu'aucune carte n'est identifiée : START, phasage, ou structure de
                        # carte (lignes successives corrélées). Une porteuse non modulée (repos entre deux cartes),
                        # du bruit ou un signal RTTY ne remplissent plus la feuille.
                        if not getattr(self, "rx_image_armed", False):
                            if image_evidence and signal_above_squelch:
                                self.rx_image_armed = True
                                self.rx_sheet_had_evidence = True
                                self.log_event(
                                    "🖼️ Carte en cours détectée (structure WEFAX sur 8 lignes) : tracé en cours de route."
                                )
                                self._apply_start_glimpse()
                            else:
                                self._set_wefax_protocol_stage("PORTEUSE")
                                continue
                        end = end_by_flat_carrier(
                            self._flat_carrier_lines, self.FLAT_CARRIER_END_LINES, self.rx_current_line
                        )
                        if end is not None and self._apply_protocol_event(*end) == "break":
                            break
                        if self.rx_current_line > 0 and getattr(self, "saved_generation", -1) == getattr(
                            self, "generation", 0
                        ):
                            # 2.31.2 — feuille déjà archivée (QSY opérateur, mesure, scan, passage RTTY…) sans remise
                            # à neuf : la suite était tracée dessus puis jamais archivée. Le 19/12 à 14:47, la carte
                            # DDK6 choisie par l'opérateur (≈ 1 300 lignes, SNR jusqu'à 36 dB) a été perdue ainsi.
                            self.log_event(
                                f"🆕 Carte précédente déjà archivée ({self.rx_current_line} lignes) : nouvelle feuille "
                                "pour la suite, prise en cours de route."
                            )
                            self._reset_blank_rx_sheet()
                            continue
                        if not self.rx_sheet_initialized_for_live and self.audio_live_connected:
                            self.pin_completed = False
                            flags = (
                                getattr(self, "rx_sheet_had_start", False),
                                getattr(self, "rx_sheet_had_evidence", False),
                            )
                            self._reset_blank_rx_sheet()
                            self.rx_image_armed = True
                            self.rx_sheet_had_start, self.rx_sheet_had_evidence = flags

                        if self.raw_wefax_img.shape[1] != 1809:
                            self._reset_blank_rx_sheet()

                        # Filet de sécurité si le STOP a été manqué : 1 min sans signal exploitable (station
                        # perdue), ou hauteur maximale. Une zone blanche DANS la carte ne la coupe plus
                        # (carte « Sea Surface Temperatures » du 15/11 coupée à L.1496 avant son cartouche).
                        if not (signal_above_squelch or image_evidence):
                            self._low_snr_tail_lines = getattr(self, "_low_snr_tail_lines", 0) + 1
                        else:
                            self._low_snr_tail_lines = 0
                        # 2.8.6 — une carte commencée par un START n'est plus coupée par un évanouissement
                        # avant sa durée normale (≈ 1 300 lignes à Northwood) : 4 min de silence sont tolérées
                        # au lieu de 80 s. La nuit du 16-17/11, cinq cartes ont été coupées en deux morceaux
                        # (le premier jeté s'il faisait moins de 200 lignes) alors que l'enregistrement,
                        # décodé d'un trait, donne la carte entière.
                        end = end_by_silence(
                            self._low_snr_tail_lines,
                            self.rx_current_line,
                            getattr(self, "rx_sheet_had_start", False) or getattr(self, "rx_sheet_had_evidence", False),
                            self.MAX_CHART_LINES,
                            self.EXPECTED_CHART_LINES,
                        )
                        if end is not None and self._apply_protocol_event(*end) == "break":
                            break

                        # 2.8.3 — Une ligne démodulée n'est PLUS JAMAIS remplacée par du gris. L'indicateur
                        # de squelch (SNR spectral moins pénalité de fading) passait sous le seuil sur un
                        # tiers des lignes d'une carte reçue S9 (15/11, GYA3 19:36 UTC : 404 lignes sur 1250
                        # effacées alors que le démodulateur les avait décodées). La confiance par pixel du
                        # démodulateur renseigne déjà la restauration et la carte de confiance.
                        self._chart_snr_sum = getattr(self, "_chart_snr_sum", 0.0) + float(
                            getattr(self, "raw_snr_db", self.current_snr_db)
                        )
                        self._chart_traced_lines = getattr(self, "_chart_traced_lines", 0) + 1
                        if observation.get("valid"):
                            self._chart_valid_lines = getattr(self, "_chart_valid_lines", 0) + 1
                        if apt_tone is None and self.current_wefax_stage != "IMAGE":
                            self._set_wefax_protocol_stage("IMAGE")
                        # ligne calée sur l'origine et écrite dans la feuille (core/chart_sheet.py)
                        px_row, _conf = self._sheet_obj().add_line(
                            px_row, getattr(self.dsp, "last_row_confidence", None), kept_audio,
                            getattr(self.__dict__.get("_line_decimator"), "out_fs", None),
                        )
                        self._listening_clock().line_traced()
                        lines_decoded_this_tick += 1

                        # 2.11.0 — STOP manqué : fin de carte quand la structure disparaît (bruit seul
                        # pendant 1 min, au-delà de 60 % de la durée normale). La queue de bruit est
                        # retirée avant l'archivage (cartes DDK3 du 20/11 : 1 000 lignes de bruit).
                        # 2.14.5 — audio perdu en cours de carte : la suite est décalée d'un bloc ; on la remet en place
                        self._check_line_jump()

                        # 2.15.1 — phasage non reconnu par le démodulateur : origine lue sur l'image à L.100
                        if self.rx_current_line == 100:
                            self._lock_phase_from_image()

                        # 2.15.1 — START / STOP non reconnus par le démodulateur, mais nets sur l'image
                        flow = None
                        if not getattr(self, "waiting_after_stop", False):
                            for ev, data in self._chart_protocol().traced_line(px_row, self.rx_current_line):
                                flow = self._apply_protocol_event(ev, data)
                        if flow == "continue":
                            continue
                        if flow == "break":
                            break

                        det = getattr(self, "_chart_end_det", None)
                        if det is None:
                            det = self._chart_end_det = ChartEndDetector()
                        det.update(self.rx_current_line, px_row)
                        end = end_by_structure(det, self.rx_current_line, self.EXPECTED_CHART_LINES)
                        if end is not None and self._apply_protocol_event(*end) == "break":
                            break
                        # 2.15.11 — feuille de bruit (ronflement, porteuse coupée, station perdue sous le bruit)
                        noise_det = self.__dict__.get("_noise_sheet_det")
                        if noise_det is None:
                            noise_det = self._noise_sheet_det = NoiseSheetDetector()
                        fresh = getattr(self, "_structure_fresh", None)
                        if fresh is not None:
                            noise_det.update(self.rx_current_line, *fresh)
                        end = noise_det.end_event(self.rx_current_line, getattr(self, "rx_sheet_had_start", False))
                        if end is not None and self._apply_protocol_event(*end) == "break":
                            break

                        # RECADRAGE EN COURS DE CARTE (cartes prises en cours de route, sans phasage) :
                        # coupe au milieu de la bande blanche verticale (voir dsp/chart_restore.find_wrap_cut).
                        # Avec phasage reçu, le début de ligne est déjà exact : rien n'est déplacé.
                        if (
                            self.auto_margin_once_active
                            and not self.auto_margin_locked_for_chart
                            and self.rx_current_line in (300, 600, 900)
                        ):
                            self._live_recenter_chart()
                        # Restauration 2D temps réel toutes les 25 lignes (par bande, 2.15.2)
                        if self.rx_current_line >= 25 and (self.rx_current_line % 25 == 0):
                            self._live_restore()
                else:
                    slicer.trim_backlog(exact_samples_per_line)
                    break

            if lines_decoded_this_tick > 0:
                total_h = self.raw_wefax_img.shape[0]
                gate_tag = "Brute gardée" if self.dsp.kept_raw_fallback else "Retraitée OK"
                mrg_tag = (
                    f"Marge:{self.last_margin_confidence_pct:.0f}%"
                    if self.last_margin_confidence_pct > 0
                    else "Marge:Veille"
                )
                self.show_reception_counter(
                    f"🟢 RX L.{self.rx_current_line}/{total_h} | AFC:{self.dsp.afc_white_freq_hz:.0f}Hz | {mrg_tag} | {gate_tag}"
                )
                self.show_busy_badge(f"📡 RX LIGNE {self.rx_current_line}", "#0284c7", "#ffffff")
                self.refresh_image_view()
            else:
                if getattr(self, "waiting_after_stop", False):
                    self.show_reception_counter(
                        f"🏁 Carte terminée et archivée — En attente du prochain signal START (300 Hz) | AFC:{self.dsp.afc_white_freq_hz:.0f}Hz"
                    )
                elif self.rx_decoding_active and self.rx_current_line == 0:
                    sq_state = (
                        "🟢 Signal OK"
                        if self.current_snr_db >= self.snr_squelch_threshold_db
                        else f"⏳ Attente SNR >= {self.snr_squelch_threshold_db}dB"
                    )
                    if self.station_silence():  # 2.49.1
                        sq_state = "⏳ Station muette entre deux cartes" if self.station_silence() == "muette" else "⏳ Carte attendue, rien entendu"
                    self.show_reception_counter(
                        f"{sq_state} (SNR:{self.current_snr_db:+.1f}dB) | AFC:{self.dsp.afc_white_freq_hz:.0f}Hz"
                    )

            self.refresh_signal_views()
        except Exception as exc:
            self.report_loop_error("boucle réception", exc)

        self.call_later(180, self._realtime_rx_and_spectrum_loop)

    # ------------------------------------------------ 2.15.8 : séquence APT (core/wefax_receiver.ChartProtocol)
    def _chart_protocol(self):
        p = self.__dict__.get("_chart_protocol_obj")
        if p is None or p.apt is not self._apt_obj():
            p = self.__dict__["_chart_protocol_obj"] = ChartProtocol(self._apt_obj())
        return p

    def _apply_protocol_event(self, ev, data):
        """Exécute un événement de la séquence APT. Renvoie "continue" (ligne suivante), "break" (fin du
        passage de boucle) ou None (la ligne continue son traitement)."""
        if ev == EV_START:
            # START : 3 lignes sur 4 au repos (4 sur 8 après un STOP), 5 consécutives en pleine carte
            self.log_event("🔔 APT START : commutation FM 300 Hz confirmée ; nouvelle feuille initialisée.")
            try:
                arb_ = getattr(self, "hybrid_arbiter", None)
                if arb_ is not None and hasattr(arb_, "note_chart_start"):
                    arb_.note_chart_start()
            except Exception as _exc:
                note_swallowed("app.reception:629", _exc)
            if data.get("finalize_previous"):
                self._finalize_completed_wefax_chart("Nouveau START ; carte précédente archivée")
            self.waiting_after_stop = False
            self.pin_completed = False
            self._reset_blank_rx_sheet()
            self.rx_image_armed = True
            self.rx_sheet_had_start = True
            self.recording_chart_started()
            if not self.rx_decoding_active:
                self.rx_decoding_active = True
                self.show_decoding_state()
            self._set_wefax_protocol_stage("START")
            self._mark_banner_step("START", "START 300 Hz recu")
            return "continue"
        if ev == EV_PHASE_SPLIT:
            # 2.8.3 / 2.11.0 — phasage de la carte suivante en pleine carte (STOP et START manqués) : 40 lignes
            # de phasage dont l'impulsion ne bouge pas ; la carte en cours est close sans ses lignes de fin.
            n_before = int(data["line"])
            drop = int(data["phase_run"]) + 3 + int(getattr(self, "_low_snr_tail_lines", 0))
            self.log_event(
                f"🔔 Phasage de la carte suivante reçu à L.{n_before} (STOP et START non reçus) : "
                "carte en cours archivée, nouvelle feuille calée sur ce phasage."
            )
            self._crop_sheet_rows(0, max(1, n_before - drop))
            if self.rx_current_line >= 200:
                self._finalize_completed_wefax_chart("Phasage de la carte suivante (fin de carte non reçue)")
            self.pin_completed = False
            self._reset_blank_rx_sheet()
            self.rx_image_armed = True
            self.rx_sheet_had_start = True
            self.recording_chart_started()
            self._phase_run = 0
            return None
        if ev == EV_SEQUENCE:
            self.log_event(
                f"🔔 Fin de carte aperçue à L.{data['keep']}, puis START et phasage de la suivante (aucun confirmé, signal faible) : "
                "carte en cours archivée, nouvelle feuille prise depuis son phasage."
            )
            arb_ = getattr(self, "hybrid_arbiter", None)
            if arb_ is not None and hasattr(arb_, "note_chart_start"):
                try:
                    arb_.note_chart_start()
                except Exception as _exc:
                    note_swallowed("app.reception:sequence", _exc)
            self._crop_sheet_rows(0, data["keep"])
            self._finalize_completed_wefax_chart("STOP aperçu, début de la carte suivante reconnu")
            self.waiting_after_stop = False
            self.pin_completed = False
            self._reset_blank_rx_sheet()
            self.rx_image_armed = True
            self.rx_sheet_had_start = True
            self.recording_chart_started()
            return None
        if ev == EV_PHASE_HEADER:
            if data.get("was_waiting") and getattr(self, "waiting_after_stop", False):
                self.waiting_after_stop = False
                self.pin_completed = False
                self._reset_blank_rx_sheet()
            self.rx_image_armed = True  # phasage = début de carte normalisé
            self.rx_sheet_had_start = True  # 2.9.5 — carte prise depuis son début
            px = data.get("phase_px")
            if px is not None and not getattr(self, "phase_locked_from_header", False):
                self.line_phase_offset_px = px
                self.phase_locked_from_header = True
                self.last_margin_confidence_pct = 96.0
                self.log_event(
                    f"🎯 [Synchro Phasage WEFAX] Origine de ligne verrouillée sur l'impulsion de phase (offset={px} px)."
                )
                self._mark_banner_step("PHASE", f"Cale a {px} px")
            return "continue"
        if ev == EV_IMAGE_STOP:
            self._crop_sheet_rows(0, data["keep"])
            self.log_event(
                f"🏁 APT STOP repéré sur l'image à L.{data['line']} (non reconnu par le démodulateur) : "
                "sauvegarde et attente de la carte suivante."
            )
            self._finalize_completed_wefax_chart(trigger_reason="APT STOP (repéré sur l'image)")
            self._reset_blank_rx_sheet()
            self.rx_sheet_initialized_for_live = False
            self.waiting_after_stop = True
            self.pin_completed = False
            return "break"
        if ev == EV_IMAGE_START:
            self._crop_sheet_rows(0, data["keep"])
            self.log_event(
                f"🔔 APT START de la carte suivante repéré sur l'image à L.{data['line']} (STOP non reçu) : "
                "carte en cours archivée, nouvelle feuille."
            )
            self._finalize_completed_wefax_chart(
                trigger_reason="Nouveau START (repéré sur l'image) ; carte précédente archivée"
            )
            self.pin_completed = False
            self._reset_blank_rx_sheet()
            self.rx_image_armed = True
            self.rx_sheet_had_start = True
            self.recording_chart_started()
            return "continue"
        if ev == EV_WAIT_START:
            # 2.15.9 — la même salve confirmée ensuite par le démodulateur ne rouvre pas une 2e feuille
            # (29/11 21:15:02 puis 21:15:03 : deux « nouvelle feuille » pour un seul START)
            self._apt_obj().start_burst_handled = True
            self.log_event(
                "🔔 APT START repéré sur l'image pendant l'attente (non confirmé par le démodulateur) : nouvelle feuille."
            )
            self.waiting_after_stop = False
            self.pin_completed = False
            self._reset_blank_rx_sheet()
            self.rx_image_armed = True
            self.rx_sheet_had_start = True
            self.recording_chart_started()
            self._mark_banner_step("START", "START repere sur l'image")
            return "continue"
        if ev == EV_END:
            # 2.15.10 — fin de carte sans STOP (porteuse non modulée, signal perdu, hauteur maximale, structure
            # perdue) : règles dans core/wefax_receiver.end_by_*
            self.log_event(data["log"])
            if data.get("keep") is not None:
                self._crop_sheet_rows(0, data["keep"])
            if self.rx_current_line >= 200:
                self._finalize_completed_wefax_chart(trigger_reason=data["reason"])
            self._reset_blank_rx_sheet()
            self.rx_sheet_initialized_for_live = False
            self.waiting_after_stop = True
            self.pin_completed = False
            return "break"
        if ev == EV_STOP_UNFOLLOWED:
            self.log_event(
                "🏁 APT STOP d'une carte non suivie (feuille de "
                f"{self.rx_current_line} lignes non archivée) : attente du prochain START."
            )
            self._reset_blank_rx_sheet()
            self.rx_sheet_initialized_for_live = False
            self.waiting_after_stop = True
            return "continue"
        if ev == EV_STOP:
            self.log_event("🏁 APT STOP : commutation FM 450 Hz confirmée ; sauvegarde et attente de la carte suivante.")
            self._finalize_completed_wefax_chart(trigger_reason="APT STOP 450Hz")
            self._reset_blank_rx_sheet()
            self.rx_sheet_initialized_for_live = False
            self.waiting_after_stop = True
            self.pin_completed = False
            return "break"
        return None

    # ------------------------------------------------ feuille de réception
    # 2.17.1 — salve START aperçue mais non confirmée (fading). Le 01/12 à 18:00:05 sur DDK3, la salve n'a été vue
    # que sur 1 ligne (il en faut 3 sur 4) ; la structure de carte est apparue 6 s plus tard et la carte, prise
    # dès son phasage, a été rangée « prise en cours de route, haut de carte manquant ». Une salve START vue dans
    # les START_GLIMPSE_S secondes qui précèdent la carte suffit à dire que le début a été reçu.
    START_GLIMPSE_S = 45.0

    def _note_start_glimpse(self, now=None):
        self._start_glimpse_mono = time.monotonic() if now is None else float(now)

    def _apply_start_glimpse(self, now=None):
        t = getattr(self, "_start_glimpse_mono", None)
        now = time.monotonic() if now is None else float(now)
        if t is None or not 0.0 <= now - t <= self.START_GLIMPSE_S:
            return False
        self.rx_sheet_had_start = True
        self._start_glimpse_mono = None
        self.log_event(
            f"🔔 Début de carte reçu : salve START aperçue {now - t:.0f} s plus tôt (non confirmée à cause du fading), "
            "carte prise depuis son phasage."
        )
        return True

    def _reset_blank_rx_sheet(self):
        self._listening_clock().sheet_reset()
        self._sheet_generation = self.__dict__.get("_sheet_generation", 0) + 1
        self._noise_sheet_det = NoiseSheetDetector()
        self._chart_protocol().reset_wait()
        self._chart_end_det = ChartEndDetector()
        self.rx_image_armed = False
        self.rx_sheet_had_start = False
        self.rx_sheet_had_evidence = False
        self._evidence_rows = []
        self._flat_carrier_lines = 0
        if hasattr(self, "portable_ws"):
            self.portable_ws.begin_document_reception()
        if getattr(self, "viewing_archived_file", None):
            # 2.9.0 — l'archive reste affichée ; la boucle de réception revient au direct après 5 lignes
            self._live_return_pending = True
        res = self._reset_sheet_with_banner()
        self.hide_roi_overlays()
        return res

    def _reset_sheet_with_banner(self):
        res = self._reset_sheet_counters()
        b = getattr(self, "rx_step_banner", None)
        if b is not None:
            b.set_step(
                "AUDIO",
                "confirmed" if getattr(self, "audio_live_connected", False) else "idle",
                "Flux recent",
            )
            b.set_step("START", "idle", "Attente 300 Hz", log_transition=False)
            b.set_step("PHASE", "idle", "Attente synchro", log_transition=False)
            b.set_step("IMAGE", "idle", "Feuille vierge", log_transition=False)
            b.set_step("STOP", "idle", "Attente 450 Hz", log_transition=False)
        return res

    def _reset_sheet_counters(self):
        self._reset_sheet_keep_pending_audio()
        self.generation += 1
        self.apt_stop_hits = 0
        self.waiting_after_stop = False
        self.rotation_quarters = 0
        self.set_slant_value(0.0)
        self._apply_station_clock()

    # ------------------------------------------------ horloge de l'émetteur (2.55.0, core/station_clock.py)
    def _station_clocks(self):
        c = self.__dict__.get("_station_clock_mem")
        if c is None:
            from wefax_station.core.station_clock import StationClocks

            tag = self.portable_ws.operator_dir() / "receptions"
            c = self._station_clock_mem = StationClocks(self._clock_store_path().with_name("horloge_emetteurs.json"), tag)
        return c

    def _apply_station_clock(self):
        """Nouvelle feuille : l'écart connu de l'émetteur écouté est appliqué dès la première ligne."""
        ppm = 0.0
        try:
            if not getattr(self, "replay_active", False) and hasattr(self, "portable_ws"):
                ppm = self._station_clocks().offset_ppm(getattr(self.radio, "active_station_id", ""))
        except Exception as exc:
            note_swallowed("app.reception:station_clock", exc)
        self.dsp.stream.station_ppm = float(ppm)

    def _learn_station_clock(self, slope, score):
        """Carte terminée : écart de l'émetteur = ce qui était appliqué + la pente restante, si elle est bien mesurée."""
        from wefax_station.core.station_clock import MIN_LINES, slope_to_ppm

        if score < 65.0 or self.rx_current_line < MIN_LINES or getattr(self, "replay_active", False):
            return
        try:
            self._station_clocks().learn(getattr(self.radio, "active_station_id", ""),
                                         float(self.dsp.stream.station_ppm) + slope_to_ppm(slope))
        except Exception as exc:
            note_swallowed("app.reception:station_clock", exc)

    def _reset_sheet_keep_pending_audio(self):
        pending = getattr(self, "rx_sample_accumulator", np.zeros(0, np.float32))
        self._reset_sheet_blank_image()
        self.rx_sample_accumulator = pending
        self.rx_fractional_rem = 0.0
        self.last_quality_line = -1
        self.last_good_audio = time.monotonic()

    def _reset_sheet_blank_image(self):
        self._sheet_obj().reset()  # image, confiance, ligne, origine de ligne, détecteur de saut
        self.auto_margin_locked_for_chart = False
        self.phase_locked_from_header = False
        self.last_margin_confidence_pct = 0.0
        self.rx_sheet_initialized_for_live = True
        self.rx_sample_accumulator = np.zeros(0, dtype=np.float32)
        self._apt_obj().reset_sheet()  # fenêtres START/STOP et compteur de phasage
        self._chart_protocol().reset_sheet()
        self._low_snr_tail_lines = 0
        self._chart_snr_sum = 0.0
        self._chart_traced_lines = 0
        self._chart_valid_lines = 0
        self.dsp.reset_filter_states()
        self.refresh_roi()
        self._set_wefax_protocol_stage("PORTEUSE")
        self.refresh_image_view()
        self.log_event("🆕 Feuille de réception WEFAX vierge (1809x1200 px) prête.")

    # ------------------------------------------------ marche / arrêt
    def _toggle_rx_decoding(self):
        res = self._toggle_rx_decoding_base()
        if hasattr(self, "hybrid_arbiter"):
            self.hybrid_arbiter._style_wefax_toggle_button()
            if not self.rx_decoding_active:
                self.hybrid_arbiter.notify_manual_stop()
            else:
                self.hybrid_arbiter.resume_automation()
        return res

    def _toggle_rx_decoding_base(self):
        self.rx_decoding_active = not self.rx_decoding_active
        self.show_decoding_state()

        if self.rx_decoding_active:
            self.waiting_after_stop = False
            with self.rx_audio_queue.mutex:
                self.rx_audio_queue.queue.clear()
            if hasattr(self, "clear_audio_gap"):
                self.clear_audio_gap()
            self.rx_sample_accumulator = np.zeros(0, dtype=np.float32)
            self.dsp.reset_filter_states()
            src_name = self.audio_device_selection() if self.audio_live_connected else "Synthétiseur FM Simulation"
            self.log_event(
                f"📡 DÉCODAGE WEFAX 120 RPM ARMÉ sur [{src_name}] (Squelch SNR >= {self.snr_squelch_threshold_db} dB)."
            )
        else:
            if 20 < self.rx_current_line < 1100:
                self.warn_operator(
                    "Vous avez coupé le Décodage 120 RPM alors qu'une carte est en cours de réception !"
                )
            self.log_event(f"⏹️ Décodage WEFAX mis en pause à la ligne {self.rx_current_line}.")
            if self.rx_current_line > 20:
                self._finalize_completed_wefax_chart(trigger_reason="Arrêt Manuel")

    def _resume_midchart(self):
        if self.carrier_scan_active or self.connection_busy:
            return
        if self.rx_current_line > 25 and not self.waiting_after_stop:
            if not self.ask_yes_no("Reprendre", "Archiver le fragment actuel ?"):
                return
            self._finalize_completed_wefax_chart("Reprise operateur")
        self.rx_sample_accumulator = np.zeros(0, np.float32)
        self.waiting_after_stop = False
        self.pin_completed = False
        self._reset_blank_rx_sheet()
        self.rx_decoding_active = True
        self.show_decoding_state()
        self.show_live_view()

    def _mark_banner_step(self, step, detail):
        """Étape du bandeau acquise pour la carte en cours (reste affichée jusqu'à la feuille suivante)."""
        b = getattr(self, "rx_step_banner", None)
        if b is not None:
            stamp = datetime.now(timezone.utc).strftime("%H:%M")
            b.set_step(step, "confirmed", f"{detail} - {stamp} UTC")

    def chart_quality(self):
        """Qualité de la carte en cours, mesurée sur TOUTES ses lignes tracées (et non à l'instant présent).

        Retourne (SNR spectral moyen en dB, part des lignes exploitables 0..1, nombre de lignes mesurées).
        """
        n = int(getattr(self, "_chart_traced_lines", 0))
        if n <= 0:
            return float(getattr(self, "raw_snr_db", getattr(self, "current_snr_db", 0.0))), 0.0, 0
        return (
            float(self._chart_snr_sum) / n,
            float(getattr(self, "_chart_valid_lines", 0)) / n,
            n,
        )

    def _set_wefax_protocol_stage(self, stage_code: str):
        self.current_wefax_stage = stage_code
        self.show_protocol_stage(stage_code)

    def _toggle_apt_auto(self):
        self.apt_auto_start_active = not self.apt_auto_start_active
        self.show_option_states()
        if not self.apt_auto_start_active:
            self.warn_operator(
                "Auto-Start/Stop APT désactivé : la détection automatique des tonalités 300 Hz / 450 Hz est coupée."
            )

    def _toggle_upstream_hf_cond(self):
        self.upstream_hf_cond_active = not self.upstream_hf_cond_active
        self.show_option_states()
        if not self.upstream_hf_cond_active:
            self.warn_operator(
                "Conditionneur HF & Anti-QSB 2D désactivé : risque de stries noires sur fading et dérive AFC !"
            )
        else:
            self.log_event("🛡️ Conditionneur HF Live en amont (AGC/AFC/Anti-QSB 2D) : ACTIVÉ.")

    def _toggle_qrn_blanker(self):
        self.qrn_blanker_var.set(not self.qrn_blanker_var.get())
        self.show_option_states()
        if not self.qrn_blanker_var.get():
            self.warn_operator(
                "Blanker QRN amont coupé : les impulsions atmosphériques (orages/statiques) ne seront plus écrêtées."
            )

    def _toggle_auto_save_png(self):
        self.auto_save_png_active = not self.auto_save_png_active
        self.show_option_states()
        self.log_event(
            f"💾 Auto-Save PNG en fin de carte ({self.archive_dir}) : "
            f"{'ACTIVÉ' if self.auto_save_png_active else 'DÉSACTIVÉ'}."
        )

    def _toggle_auto_margin_once(self):
        self.auto_margin_once_active = not self.auto_margin_once_active
        self.show_option_states()
        self.log_event(
            f"📐 Auto-Marge unique en début de carte : "
            f"{'ACTIVÉE' if self.auto_margin_once_active else 'DÉSACTIVÉE'}."
        )

    # ------------------------------------------------------- fin de carte
    def _finalize_completed_wefax_chart(self, trigger_reason="Fin de carte"):
        if not self._sheet_has_wefax_content():
            self.log_event(
                f"Feuille de {self.rx_current_line} lignes sans carte WEFAX identifiable (ni START, ni structure "
                f"de carte sur 1 min) : non archivée ({trigger_reason})."
            )
            self.recording_chart_ended(trigger_reason)
            return None
        # 2.9.5 — carte prise en cours de route (sans START) et trop courte : ce n'est qu'un fragment. Le 19/11,
        # la carte de 07:04 (505 lignes, reprise à 07:11 après le NAVTEX) et celle de Northwood vue à 11:57
        # (arrivée au milieu de la carte) étaient rangées parmi les cartes : l'opérateur les a crues tronquées.
        # Les fragments sont gardés à part (cartes_partielles) et « Dernière carte » reste la dernière complète.
        fragment = self._is_chart_fragment()
        frag_heard = self._listening_clock().heard_before_trace_s()
        frag_had_start = bool(getattr(self, "rx_sheet_had_start", False))
        if hasattr(self, "portable_ws"):
            start_utc = self.portable_ws.active_rx_start_utc or datetime.now(timezone.utc)
            day_dir = self.portable_ws.reception_day_dir(start_utc)
            # 2.11.0 — cartes/partielles (au lieu d'un dossier cartes_partielles à côté de cartes)
            self.archive_dir = str(layout.partial_dir(day_dir) if fragment else layout.cards_dir(day_dir))
            Path(self.archive_dir).mkdir(parents=True, exist_ok=True)
        else:
            start_utc = datetime.now(timezone.utc)

        rel_wf = WeatherReliabilityEstimator.compute_wefax_reliability(self)
        before_path = getattr(self, "last_saved_path", None)
        prev_completed = (getattr(self, "completed_rgb", None), getattr(self, "completed_raw", None))
        n_lines = int(self.rx_current_line)
        res = self._finalize_with_banner(trigger_reason=trigger_reason)
        after_path = getattr(self, "last_saved_path", None)
        if fragment:
            if prev_completed[0] is not None:
                self.completed_rgb, self.completed_raw = prev_completed
            heard = frag_heard if not frag_had_start else None
            why = (
                f"tracé commencé {heard:.0f} s après l'arrivée sur la fréquence, sans START : haut de carte manquant"
                if heard is not None and heard < ARRIVAL_GRACE_S
                else ("signal perdu avant la moitié de la carte" if frag_had_start
                      else "sans START : haut de carte manquant")
            )
            self.log_event(
                f"🧩 {'Carte incomplète' if frag_had_start else 'Carte prise en cours de route'} "
                f"({n_lines} lignes sur ≈ {self.EXPECTED_CHART_LINES}, {why}) : rangée dans "
                "cartes/partielles, pas parmi les cartes ; « Dernière carte » reste la dernière carte complète. "
                "La carte suivante sera prise dès son START."
            )
            if hasattr(self, "portable_ws"):
                self.archive_dir = str(layout.cards_dir(day_dir))
            self.recording_chart_ended(trigger_reason)
            if getattr(self, "saved_generation", -1) == getattr(self, "generation", 0):
                self.clear_safety_checkpoint()
            return res

        if hasattr(self, "portable_ws") and after_path and str(after_path) != str(before_path):
            try:
                meta_p = getattr(self, "current_metadata_path", None)
                meta = (
                    json.loads(Path(meta_p).read_text(encoding="utf-8"))
                    if meta_p and Path(meta_p).is_file()
                    else {}
                )
                files = [Path(after_path).parent / fn for fn in meta.get("files", [])]
                sources = [p for p in files if "_decodee" in p.name]
                derived = [p for p in files if "_decodee" not in p.name]
                st_id = (
                    self.hybrid_arbiter.wefax_return_station
                    if is_rtty_frequency(self.radio.actual_freq_khz)
                    else self.radio.active_station_id
                )
                f_khz = (
                    self.hybrid_arbiter.wefax_return_freq_khz
                    if is_rtty_frequency(self.radio.actual_freq_khz)
                    else self.radio.actual_freq_khz
                )
                doc_id = f"WEFAX_{st_id}_{start_utc.strftime('%Y%m%d_%H%M%SZ')}"
                self.portable_ws.register_document_record(
                    category="cartes",
                    doc_id=doc_id,
                    start_utc=start_utc,
                    end_utc=datetime.now(timezone.utc),
                    station=st_id,
                    freq_khz=f_khz,
                    params={"filter": self.radio.actual_filter_str, "mode": self.radio.actual_mode_str},
                    quality={
                        "snr_proxy_db": round(self.chart_quality()[0], 1),
                        "lines": int(meta.get("lines", 0)),
                        "reliability_pct": rel_wf["score_pct"],
                        "reliability_grade": rel_wf["grade"],
                    },
                    source_files=sources,
                    derived_files=derived,
                    status="COMPLET" if "STOP" in str(trigger_reason).upper() else "PARTIEL",
                )
            except Exception as exc:
                self.log_event("Indexation document : " + repr(exc))
        self.recording_chart_ended(trigger_reason)
        if getattr(self, "saved_generation", -1) == getattr(self, "generation", 0):
            self.clear_safety_checkpoint()
        return res

    # 2.9.5 — sans START, moins de 55 % d'une carte : fragment.
    # 2.9.8 — décision F4NMK du 19/11 (« les cartes doivent être complètes ») : sans START ni phasage, une carte
    # n'est rangée parmi les cartes que si elle a au moins 92 % de la longueur d'une carte (START manqué par
    # fading alors que le poste écoutait déjà). La carte GYA H+48 de 17:24, reprise à 17:26:49 (1 016 lignes, haut
    # manquant), était rangée parmi les cartes.
    FRAGMENT_MAX_FRACTION = 0.92

    def readability_calibration(self):
        """2.29.0 — étalonnage de l'indice de lisibilité (configuration/lisibilite.json), créé au premier appel."""
        cal = self.__dict__.get("_readability_cal")
        if cal is None:
            from wefax_station.core.readability import ReadabilityCalibration

            base = Path(getattr(self, "base_root_dir", ".") or ".") / "configuration"
            cal = self.__dict__["_readability_cal"] = ReadabilityCalibration(base / "lisibilite.json")
        return cal

    def refit_readability(self):
        """Après un avis de l'opérateur : nouvel étalonnage de l'indice de lisibilité. Renvoie un texte court."""
        from wefax_station.core.readability import AVIS_MIN, chart_opinions

        try:
            root = Path(self.portable_ws.operator_dir()) / "receptions"
            rows = chart_opinions(root)
            res = self.readability_calibration().fit(rows)
        except Exception as exc:
            return f"Étalonnage de la lisibilité impossible : {exc!r}"
        if res is None:
            usable = [r for r in rows if r[0] is not None and r[1]]
            if len(usable) >= AVIS_MIN:  # 2.31.2 — assez d'avis, mais tous identiques
                return (f"Avis enregistré ({len(usable)} cartes notées, toutes « {usable[0][2]} ») : il faut des avis "
                        "différents pour étalonner l'indice de lisibilité.")
            return (f"Avis enregistré ({len(usable)} cartes utilisables sur {AVIS_MIN} nécessaires pour étalonner "
                    "l'indice de lisibilité).")
        k, conc = res
        # 2.33.1 — journal seulement quand le coefficient change (le 20/12, 24 lignes en 4 min pendant la notation)
        if getattr(self, "_readability_logged_k", None) != k:
            self._readability_logged_k = k
            self.log_event(f"👁 Indice de lisibilité étalonné sur {len(rows)} avis : coefficient {k:g}, "
                           f"{conc * 100:.0f} % des cartes rangées comme vous.")
        return f"Indice de lisibilité étalonné ({len(rows)} avis, {conc * 100:.0f} % d'accord)."

    def _readability_meta(self, img, pixels_pct):
        """{"bruit": {...}, "lisibilite_pct": x} pour la fiche d'une carte (2.29.0) ; {} si impossible."""
        try:
            from wefax_station.core.readability import noise_metrics, readability_pct

            m = noise_metrics(img)
            if m is None:
                return {}
            return {"bruit": m, "lisibilite_pct": readability_pct(pixels_pct, m, self.readability_calibration().k)}
        except Exception as exc:
            self.log_event(f"Indice de lisibilité non calculé : {exc!r}")
            return {}

    def _chart_programme_meta(self, stamp, n_lines):
        """{"utc_debut", "programme_code", "programme"} d'après l'heure de fin, le nombre de lignes et la cadence."""
        try:
            from datetime import timedelta as _td

            from wefax_station.core.schedules import programme_of_chart
            from wefax_station.core.stations import get_wefax_station_by_freq

            lpm = 120.0
            start = stamp - _td(seconds=60.0 * float(n_lines) / lpm)
            st = get_wefax_station_by_freq(float(self.radio.actual_freq_khz))
            fam = st["family"] if st else ""
            arb = getattr(self, "hybrid_arbiter", None)
            # 2.28.0 — créneaux recalés sur les START observés (carte du 13/12 commencée à 18:51 : non nommée)
            slots = arb.effective_slots(fam) if (arb is not None and fam) else None
            prog = programme_of_chart(fam, start, slots=slots)
            if prog is None and slots is not None:
                prog = programme_of_chart(fam, start)
            out = {"utc_debut": start.isoformat()}
            if prog:
                out.update({"programme_code": prog[0], "programme": prog[1]})
            return out
        except Exception:
            return {}

    START_FRAGMENT_FRACTION = 0.5

    def _is_chart_fragment(self):
        """Carte incomplète ? Règles : core/wefax_receiver.chart_is_fragment (2.15.7 : arrivée en cours de carte
        repérée d'après la durée d'écoute avant le tracé, plus seulement d'après la longueur)."""
        clock = self.__dict__.get("_listen_clock") if hasattr(self, "__dict__") else None
        heard = clock.heard_before_trace_s() if clock is not None else None
        return chart_is_fragment(
            int(self.rx_current_line), bool(getattr(self, "rx_sheet_had_start", False)), heard, self.EXPECTED_CHART_LINES
        )

    def _listening_clock(self):
        c = self.__dict__.get("_listen_clock")
        if c is None:
            c = self._listen_clock = ListeningClock()
        return c

    def _tick_listening_clock(self):
        """Écoute continue de la fréquence ? (scan, QSY, décodage arrêté ou audio absent : non)."""
        replay = bool(getattr(self, "replay_active", False) or getattr(self, "demo_enabled", False))
        listening = bool(
            self.rx_decoding_active
            and (self.audio_live_connected or replay)
            and not self.carrier_scan_active
            and not getattr(self, "connection_busy", False)
        )
        self._listening_clock().tick(listening, getattr(self.radio, "actual_freq_khz", None))

    FLAT_CARRIER_END_LINES = 240  # 2 min de porteuse uniforme : repos entre deux cartes
    # 2.15.9 — 2 800 lignes (23 min 20 s). 2 400 était trop court : la carte des glaces DWD de 21:15 le 29/11
    # (START 21:15:03, START suivant 21:36:01) a été coupée à 2 400 lignes avant sa fin ; l'analyse ASXX de
    # 05:25 fait 2 317 lignes. Les cartes fusionnées sont désormais séparées par les salves lues sur l'image.
    MAX_CHART_LINES = 2800
    PHASE_SPLIT_LINES = 40  # 2.11.0 — 20 s de phasage stable pour clore une carte en cours (vrai phasage : 30 s)
    EXPECTED_CHART_LINES = 1250  # durée habituelle d'une carte (Northwood ≈ 1 300 lignes, DWD ≈ 1 200)

    def _crop_sheet_rows(self, top, bottom):
        """Ne garde que les lignes [top, bottom) de la feuille en cours (image, image traitée, confiance)."""
        self._sheet_obj().crop(top, bottom)

    def _live_recenter_chart(self):
        n = int(self.rx_current_line)
        if getattr(self, "phase_locked_from_header", False):
            self.auto_margin_locked_for_chart = True
            return
        conf = self.rx_confidence_img[:n] if hasattr(self, "rx_confidence_img") else None
        cut, width, score = find_wrap_cut(self.raw_wefax_img[:n], conf)
        self.last_margin_confidence_pct = max(self.last_margin_confidence_pct, score)
        if cut is None or score < 70.0:
            if n >= 900:
                self.auto_margin_locked_for_chart = True
                self.log_event(
                    "📐 Recadrage automatique non appliqué (pas de bande blanche verticale nette) : "
                    "carte laissée telle que reçue, réglable à la main."
                )
            return
        self.auto_margin_locked_for_chart = True
        if min(cut, 1809 - cut) <= 10:
            return
        self._sheet_obj().recenter(cut)
        self.log_event(
            f"📐 Recadrage automatique : coupe au milieu d'une bande blanche de {width} px "
            f"(décalage {cut} px, confiance {score:.0f} %)."
        )

    def _finalize_with_banner(self, trigger_reason="Fin de carte"):
        b = getattr(self, "rx_step_banner", None)
        if b is not None:
            if "STOP" in str(trigger_reason).upper():
                b.set_step("STOP", "confirmed", "STOP 450 Hz valide")
            b.set_step("SAVED", "active", "Verification fichier...")
        res = self._finalize_geometry_and_save(trigger_reason=trigger_reason)
        if b is not None and getattr(self, "last_saved_path", None):
            b.set_step("SAVED", "confirmed", str(self.last_saved_path).split("\\")[-1])
        return res

    SLANT_MIN_PX_PER_LINE = 0.008  # en dessous (< 10 px sur une carte) : pente non corrigée
    SLANT_MIN_LINES = 400

    def _live_restore(self):
        """Aperçu restauré en direct : seule la fin de la carte est retraitée (même découpage que
        dsp/chart_restore.restore_live_band). 2.15.12 — le calcul tourne dans un fil de travail
        (core/background.LatestJob) ; le résultat est recopié dans l'aperçu au passage suivant de la boucle,
        si la feuille n'a pas changé entre-temps."""
        from wefax_station.core.background import LatestJob
        from wefax_station.dsp.chart_restore import LIVE_CONTEXT

        job = self.__dict__.get("_live_job")
        if job is None:
            job = self._live_job = LatestJob("apercu")
        line = int(min(self.rx_current_line, len(self.raw_wefax_img), len(self.processed_wefax_img)))
        if line <= 0:
            return
        step = 25
        s0 = max(0, line - step - LIVE_CONTEXT)
        p0 = max(0, line - step - LIVE_CONTEXT // 2)
        sl = float(self.slant_value())
        raw = self.raw_wefax_img[s0:line].copy()
        conf = None
        if abs(sl) <= 1e-6 and hasattr(self, "rx_confidence_img"):
            conf = self.rx_confidence_img[s0:line].copy()
        opts = dict(
            use_fft_notch=self.fft_notch_var.get(),
            use_structure_tensor=self.tensor_var.get(),
            use_adaptive_bin=self.adapt_bin_var.get(),
        )
        token = self._sheet_token()
        dsp = self.dsp

        def work():
            sub = raw
            if abs(sl) > 1e-6:
                sub = sub.copy()
                for k in range(len(sub)):
                    sub[k] = np.roll(sub[k], -int(round((s0 + k) * sl * 25.0)))
            return dsp.restore_image_v1_9(sub, conf=conf, **opts)

        def apply(out):
            if self._sheet_token() != token or len(self.processed_wefax_img) < line:
                return  # feuille remise à neuf, recadrée ou recalée pendant le calcul : résultat périmé
            self.processed_wefax_img[p0:line] = np.asarray(out)[p0 - s0 :]

        if not job.submit(work, apply) and getattr(self, "live_restore_sync", False):
            job.wait()
            job.submit(work, apply)
        if getattr(self, "live_restore_sync", False):
            job.wait()

    def _poll_live_restore(self):
        job = self.__dict__.get("_live_job")
        if job is not None:
            try:
                job.poll()
            except Exception as exc:
                self.report_loop_error("aperçu restauré", exc)

    def _sheet_token(self):
        sh = self._sheet_obj()
        return (self.__dict__.get("_sheet_generation", 0), int(sh.phase_offset_px), int(sh.jumps_fixed))

    def _finalize_geometry_and_save(self, trigger_reason="Fin de carte"):
        # Pente : mesurée sur toute la hauteur de la carte. L'horloge est déjà suivie par le démodulateur ;
        # on ne corrige l'image que si une pente nette et fiable subsiste.
        for msg in realign_sheet(self._sheet_obj()):  # 2.55.0
            self.log_event(msg)
        if self.rx_current_line >= self.SLANT_MIN_LINES:
            _m, slope_full, score_full = estimate_geometry(self.raw_wefax_img[: self.rx_current_line])
            self._learn_station_clock(slope_full, score_full)
            if score_full >= 65.0 and abs(slope_full) >= self.SLANT_MIN_PX_PER_LINE:
                self.apply_auto_slant(slope_full, score_full)
            else:
                self.log_event(
                    f"Pente résiduelle {slope_full:+.4f} px/ligne (score {score_full:.0f}/100) : "
                    "carte laissée droite."
                )
        # 2.15.6 — nettoyage de la géométrie : core/chart_archive.finalize_sheet_geometry (sans interface)
        for msg in finalize_sheet_geometry(
            self._sheet_obj(),
            phase_locked_from_header=bool(getattr(self, "phase_locked_from_header", False)),
            slant_px_per_line=float(self.slant_value()) * 25.0,
            dwd=str(getattr(self.radio, "active_station_id", "") or "").startswith("DD"),
        ):
            self.log_event(msg)
        self.auto_margin_locked_for_chart = True
        self._save_completed_chart(trigger_reason)

    def _save_completed_chart(self, trigger_reason="Fin de carte"):
        n = self.rx_current_line
        if n < 1 or self.saved_generation == self.generation:
            return
        raw = self.raw_wefax_img[:n].copy()
        work = raw.copy()
        slope = float(self.slant_value()) * 25.0
        for i in range(n):
            shift = int(round(i * slope))
            if shift:
                work[i] = np.roll(work[i], -shift)
        conf_work = None
        if hasattr(self, "rx_confidence_img") and len(self.rx_confidence_img) >= n:
            conf_work = self.rx_confidence_img[:n].copy()
            for i in range(n):
                shift = int(round(i * slope))
                if shift:
                    conf_work[i] = np.roll(conf_work[i], -shift)
        processed = self.dsp.restore_image_v1_9(
            work,
            use_fft_notch=self.fft_notch_var.get(),
            use_structure_tensor=self.tensor_var.get(),
            use_adaptive_bin=self.adapt_bin_var.get(),
            conf=conf_work,
        )
        body = np.rot90(processed, k=-self.rotation_quarters) if self.rotation_quarters else processed
        stamp = datetime.now(timezone.utc)
        signed = self.signed_chart(body, stamp, trigger_reason)
        self.completed_rgb = signed
        self.completed_raw = raw
        self.pin_completed = trigger_reason == "Arrêt Manuel"
        self.raw_wefax_img = raw
        self.processed_wefax_img = processed
        try:
            if self.auto_save_png_active:
                stem = Path(self.archive_dir) / (
                    stamp.strftime("%Y%m%d_%H%M%S_%f") + "_" + self.radio.active_station_id
                )
                confidence = self.rx_confidence_img[:n].copy() if hasattr(self, "rx_confidence_img") else None
                compact_var = getattr(self, "winlink_copy_var", None)
                compact_mode = str(compact_var.get()) if compact_var is not None else "OFF"
                meta = {
                    "version": SOFTWARE_VERSION,
                    "station": self.radio.active_station_id,
                    "carrier_khz": self.radio.actual_freq_khz,
                    "dial_khz": self.radio.actual_dial_khz,
                    "utc_reception_fin": stamp.isoformat(),
                    "validite_meteo": None,
                    "lines": n,
                    "width_px": int(raw.shape[1]),
                    "reason": trigger_reason,
                    # 2.9.8 — START ou phasage reçu : la carte a son haut
                    "debut_recu": bool(getattr(self, "rx_sheet_had_start", False)),
                    # 2.10.0 — carte du programme reconnue d'après l'heure de début
                    **self._chart_programme_meta(stamp, n),
                    "snr_proxy_db": round(self.chart_quality()[0], 1),
                    "lignes_exploitables_pct": round(self.chart_quality()[1] * 100.0, 1),
                    "nettete": str(getattr(self.dsp.stream, "SHARPNESS", "AUTO")),
                    "snr_enveloppe_db": round(float(getattr(self.dsp.stream, "snr_env_db", 0.0) or 0.0), 1),
                    "profil_filtre_fin_de_carte": int(getattr(self.dsp.stream, "bw_index", 0)),
                    "agc": str(getattr(self.radio, "actual_agc_str", "")),  # 2.40.0 — comparer MID et FAST sur l'air
                    "audio_drops": self.audio_drop_count,
                    "sauts_de_ligne_corriges": int(getattr(self, "line_jumps_fixed", 0)),
                    "audio_status_count": self.audio_status_count,
                    "slant_px_per_line": slope,
                    "margin_px": self.line_phase_offset_px,
                    "rotation_quarters": self.rotation_quarters,
                    "weather_confidence": None,
                    "pixels_fiables_pct": reliable_pixels_pct(confidence),
                    **self._readability_meta(raw, reliable_pixels_pct(confidence)),
                    "tremblement_px": self._chart_tremble(raw),  # 2.41.0 — échos de propagation
                    "ioc": getattr(self, "rx_detected_ioc", 576),
                    "horloge_audio_ppm": round(float(self.dsp.clock_ppm), 2),
                    "horloge_emetteur_ppm": round(float(self.dsp.stream.station_ppm), 2),
                    "afc_hz": round(float(getattr(self.dsp.stream, "afc_hz", 0.0)), 1),
                    "source": "image demodulee/corrigee ; non audio brut",
                }
                # 2.15.6 — écriture des fichiers : core/chart_archive.write_chart_files (sans interface)
                files, compact_path = write_chart_files(
                    stem, raw, confidence, signed, body.shape[0], compact_mode, meta, on_warning=self.log_event
                )
                arb = getattr(self, "hybrid_arbiter", None)
                if arb is not None and not getattr(self, "replay_active", False):
                    arb.record_chart_received(
                        self.radio.active_station_id, self.radio.actual_freq_khz, meta["pixels_fiables_pct"]
                    )
                self.last_saved_path = files[-1]
                self._completed_stem = str(stem)
                self.current_metadata_path = Path(str(stem) + ".json")
                self.log_event("SAUVEGARDE VERIFIEE : " + str(files[-1]))
                self._keep_chart_audio(stem)
                self._launch_second_pass(stem, raw, slope, meta, stamp, trigger_reason, confidence=confidence)
                if compact_path:
                    self.log_event(
                        f"Copie compacte Winlink : {Path(compact_path).name} "
                        f"({Path(compact_path).stat().st_size / 1024:.0f} ko)"
                    )
                self.show_archive_state("Enregistrée : " + files[-1].name)
            else:
                self.show_archive_state("Carte en mémoire ; sauvegarde automatique désactivée")
            self.saved_generation = self.generation
        except Exception as exc:
            self.log_event("ECHEC SAUVEGARDE : " + repr(exc))
            self.notify_error("Sauvegarde", str(exc) + "\nCarte conservée en mémoire : Exporter PNG.")
        self._set_wefax_protocol_stage("FIN")
        self.refresh_image_view()

    # ----------------------------------------------- échos et audio gardé (2.41.0)
    def _chart_tremble(self, raw):
        from wefax_station.dsp.echo import too_noisy, tremble

        px, n = tremble(raw)
        if px is None:
            return None
        # 2.42.0 — le bruit fait trembler les traits comme les échos : sous 4 dB, on ne parle plus d'échos (cartes GYA3 du
        # 27/12 à −0,2 et 1,8 dB : 3,0 et 1,9 px, signal trop faible ; DDH3 à 3,8 et 7,3 dB : 0,5 à 0,7 px)
        weak = too_noisy(getattr(self.dsp.stream, "snr_env_db", None))
        word = ("nets" if px < 0.8 else "un peu dédoublés" if px < 1.3 else
                "brouillés par le bruit : signal trop faible" if weak else "dédoublés : échos de propagation")
        self.log_event(f"👥 Traits de la carte {word} (tremblement {px:.1f} px, {n} mesures ; 0,5 = net, 1,3 et plus = "
                       "petits chiffres illisibles).")
        return round(px, 2)

    KEPT_AUDIO = 12  # 2.41.1 (6 auparavant : une soirée effaçait la journée) — dernières cartes dont l'audio est gardé (11 kHz, 13 Mo pour 10 min) : redécodage et mise au point

    def _keep_chart_audio(self, stem):
        """Audio de la carte en WAV dans « audio » du jour ; seules les KEPT_AUDIO dernières sont gardées.

        2.52.0 — à la demande seulement (F4NMK : « désactive la génération automatique de fichiers audio tout en laissant le
        choix ») : menu Réception › Enregistrement audio. La seconde passe travaille en mémoire, elle n'en a pas besoin."""
        if getattr(self, "replay_active", False) or not self._opt("chart_audio_var", False):
            return None
        try:
            sheet = self._sheet_obj()
            audio = sheet.chart_audio()
            if audio is None or not sheet.audio_fs or len(audio) < self.SECOND_PASS_MIN_LINES:
                return None
            day = next((p.parent for p in Path(stem).parents if p.name == "cartes"), None)
            if day is None:
                return None
            import wave

            folder = day / "audio"
            folder.mkdir(parents=True, exist_ok=True)
            path = folder / (Path(stem).name + "_audio.wav")
            with wave.open(str(path), "wb") as w:
                w.setnchannels(1)
                w.setsampwidth(2)
                w.setframerate(int(round(float(sheet.audio_fs))))
                w.writeframes(np.concatenate([np.asarray(a, np.int16) for a in audio]).tobytes())
            for old in sorted(day.parent.glob("*/audio/*_audio.wav"), key=lambda p: p.name)[: -self.KEPT_AUDIO]:
                old.unlink()
            return path
        except Exception as exc:
            self.log_event("Audio de la carte non gardé : " + repr(exc))
            return None

    # ----------------------------------------------- seconde passe (2.25.0)
    SECOND_PASS_MIN_LINES = 200
    SECOND_PASS_WORSE_PCT = 3.0  # recul de confiance au-delà duquel la première version est gardée (2.52.1)

    def _launch_second_pass(self, stem, raw, slope, meta, stamp, reason, confidence=None):
        """Redémodule la carte qui vient d'être archivée à partir de son audio (dsp/second_pass.py), dans un
        fil séparé ; le résultat est archivé à côté (…_2e_passe_carte.png, visible dans l'historique).
        2.27.0 — ensuite (ou à défaut), la meilleure version est fusionnée avec les rediffusions déjà reçues."""
        fusion_args = dict(stem=stem, slope=slope, meta=meta, stamp=stamp, reason=reason)
        key = str(stem)
        pend = getattr(self, "_pending_fusions", None)
        if pend is None:
            pend = self._pending_fusions = {}
        pend[key] = dict(fusion_args, decodee=np.asarray(raw).copy(),
                         confiance=None if confidence is None else np.asarray(confidence).copy())
        try:  # 2.30.0 — copie simultanée du second récepteur (SDR), fusionnée comme une rediffusion
            sdr = self.second_rx_take_copy() if hasattr(self, "second_rx_take_copy") else None
        except Exception as exc:
            sdr = None
            self.log_event(f"📻 Copie du second récepteur perdue : {exc!r}")
        if sdr is not None:
            pend[key]["sdr"] = sdr
        if not getattr(self, "second_pass_active", True):
            self._launch_fusion(key)
            return
        sheet = self._sheet_obj()
        audio = sheet.chart_audio()
        n = len(raw)
        if n < self.SECOND_PASS_MIN_LINES:
            self._launch_fusion(key)
            return
        if audio is None or len(audio) != n or not sheet.audio_fs:
            self.log_event("🔁 Seconde passe non faite : audio de la carte incomplet (ligne tracée sans audio).")
            self._launch_fusion(key)
            return
        import threading

        from wefax_station.core import chart_job
        from wefax_station.dsp.wefax_demod import WefaxStreamDemodulator

        params = dict(
            raw=np.asarray(raw).copy(),
            audio=audio,
            fs=float(sheet.audio_fs),
            shift=float(getattr(self.dsp, "fm_shift_hz", 800.0)),
            afc_hz=float(getattr(self.dsp.stream, "afc_hz", 0.0)),
            slope_px_per_line=float(slope),
            rotation_quarters=int(self.rotation_quarters or 0),
            qrn_blanker=bool(self.qrn_blanker_var.get()),
            conditioner=bool(self.upstream_hf_cond_active),
            sharpness=str(WefaxStreamDemodulator.SHARPNESS),
            restore=(bool(self.fft_notch_var.get()), bool(self.tensor_var.get()), bool(self.adapt_bin_var.get())),
            cancel=lambda: bool(getattr(self, "closing", False)),
        )
        self.log_event(f"🔁 Seconde passe lancée ({n} lignes, en arrière-plan) : recherche d'échos, accord et suivi de "
                       "fréquence affinés sur toute la carte.")

        def work():
            try:
                res = chart_job.run(params)  # 2.44.0 — programme séparé : la réception et l'interface ne sont pas ralenties
            except Exception as exc:
                self.log_event("🔁 Seconde passe impossible : " + repr(exc))
                self.run_on_ui_thread(lambda: self._launch_fusion(key))
                return
            if res is not None:
                self.run_on_ui_thread(lambda: self._second_pass_done(stem, res, meta, stamp, reason))

        threading.Thread(target=work, name="seconde_passe", daemon=True).start()

    def _second_pass_done(self, stem, res, meta, stamp, reason):
        from wefax_station.dsp.second_pass import CLICKS_PREFER_PCT

        try:
            b = res["bilan"]
            self._note_qrm(b.get("qrm"), meta)
            if not b.get("retenue", True):
                self.log_event(
                    f"🔁 Seconde passe non archivée : signal au-dessus du seuil FM (clics {b.get('clics_pct', 0):.2f} % "
                    "par ligne) — la première passe est la plus nette."
                )
                self._launch_fusion(str(stem))
                return
            pct = reliable_pixels_pct(res["confiance"])
            sequence = bool(b.get("methode"))  # 2.52.0 — décodeur à deux dimensions : sa confiance est celle de ses preuves
            first = (meta or {}).get("pixels_fiables_pct")
            if sequence and first is not None and pct < float(first) - self.SECOND_PASS_WORSE_PCT:
                # 2.52.1 — il fait mieux sur toute carte normale ; un recul veut dire que ce qu'il suppose est faux ici
                self.log_event(f"🔎 Carte redécodée moins nette que la première version (pixels fiables {float(first):.0f} → {pct:.0f} %) : "
                               "première version gardée.")
                self._launch_fusion(str(stem))
                return
            body = res["corps"]
            signed = self.signed_chart(body, stamp, reason, meta)
            stem2 = Path(str(stem) + "_2e_passe")
            meta2 = dict(meta or {})
            if b.get("qrm_corrige") and not sequence and meta2.get("pixels_fiables_pct") is not None:
                pct = meta2["pixels_fiables_pct"]  # 2.45.0 — même signal reçu : corriger l'image ne le rend pas plus fiable
            meta2.update(
                {
                    "seconde_passe": b,
                    "pixels_fiables_pct": pct,
                    **self._readability_meta(res["decodee"], pct),
                    "lines": int(len(res["decodee"])),
                    "source": ("échos séparés, puis " if b.get("echos") else "")
                    + "décodeur à deux dimensions : phase de l'onde suivie, aidée des lignes voisines"
                    if sequence
                    else "échos séparés : les trajets reçus ont été isolés, remis à l'heure et additionnés, puis redécodés"
                    if b.get("echos")
                    else "parasite du secteur corrigé : instants bruités peu crus, puis remplis par leurs voisins sûrs"
                    if b.get("qrm_corrige")
                    else "seconde passe : audio de la carte redémodulé (accord final, boucle avant + arrière)",
                }
            )
            files, _ = write_chart_files(
                stem2, res["decodee"], res["confiance"], signed, body.shape[0], "OFF", meta2,
                on_warning=self.log_event, llr=res.get("llr"),
            )
            self.last_second_pass_path = files[-1]
            if sequence:
                self._show_better_version(stem, signed, res["decodee"])
            echo = b.get("echos")
            if sequence:
                self.log_event(
                    f"🔎 Carte redécodée en {b.get('duree_s', 0):.0f} s (phase de l'onde et lignes voisines"
                    + (f", échos séparés : {echo['retard_ms']:.2f} ms, {echo['part_echo'] * 100:.0f} % de la puissance" if echo else "")
                    + (", bouffées du secteur écartées" if b.get("qrm_corrige") else "")
                    + (f", accord suivi : {b['accord_suivi']['lignes']} lignes remises en place" if b.get("accord_suivi") else "")
                    + f") : pixels fiables {float((meta or {}).get('pixels_fiables_pct') or 0):.0f} → {pct:.0f} %. {files[-1].name}."
                )
            elif echo:
                self.log_event(
                    f"👥 Échos séparés en {b.get('duree_s', 0):.0f} s : second trajet {echo['retard_ms']:.2f} ms après le premier, "
                    f"{echo['part_echo'] * 100:.0f} % de la puissance. Les deux ont été remis ensemble et la carte redécodée : "
                    f"{files[-1].name} (historique, à comparer avec la première)."
                )
            elif b.get("qrm_corrige"):
                self.log_event(f"🔌 Carte redécodée en se méfiant du parasite du secteur ({b.get('duree_s', 0):.0f} s) : "
                               f"{files[-1].name} (historique, à comparer avec la première).")
            else:
                self.log_event(
                    f"🔁 Seconde passe terminée en {b.get('duree_s', 0):.0f} s : bruit du fond de carte "
                    f"{b.get('bruit_fond_passe1', 0):.1f} → {b.get('bruit_fond_passe2', 0):.1f} (plus bas = plus propre), "
                    f"{b.get('lignes_boucle', 0)} lignes sur {b.get('lignes', 0)} suivies par la boucle"
                    + (f", {b['lignes_reprises_passe1']} reprises de la première passe" if b.get("lignes_reprises_passe1") else "")
                    + f". Carte : {files[-1].name} (historique)."
                )
            pend = (getattr(self, "_pending_fusions", None) or {}).get(str(stem))
            if pend is not None and (sequence or echo or b.get("qrm_corrige") or float(b.get("clics_pct", 0.0)) >= CLICKS_PREFER_PCT):
                pend["decodee"], pend["confiance"] = res["decodee"], res["confiance"]
                pend["seconde_passe"], pend["llr"] = True, res.get("llr")
        except Exception as exc:
            self.log_event("🔁 Seconde passe non enregistrée : " + repr(exc))
        self._launch_fusion(str(stem))

    def _show_better_version(self, stem, signed, decoded):
        """2.52.0 — la carte terminée encore à l'écran est remplacée par sa meilleure version ; une carte ouverte dans
        l'historique, ou une réception en cours, n'est pas touchée."""
        if str(getattr(self, "_completed_stem", "")) != str(stem) or getattr(self, "viewing_archived_file", None):
            return
        self.completed_rgb, self.completed_raw = signed, np.asarray(decoded)
        self.refresh_image_view()

    def _note_qrm(self, qrm, meta):
        """2.44.0 — recherche de QRM : une ligne au journal et une dans qrm_station.csv (évolution par heure et par fréquence)."""
        if not qrm:
            return
        from wefax_station.dsp.mains_noise import describe

        text = describe(qrm)
        if text:
            self.log_event("🔌 QRM reconnu : " + text + ".")
        if getattr(self, "replay_active", False):
            return
        try:
            from wefax_station.launcher import _diagnostic_dir

            path = _diagnostic_dir() / "qrm_station.csv"
            m, info = qrm.get("secteur") or {}, meta or {}
            new = not path.exists()
            with path.open("a", encoding="utf-8") as f:
                if new:
                    f.write("date_utc;station;frequence_khz;bouffee_db;duree_ms;part_du_bruit;gain_possible_db;rythmes_hz;porteuses_hz\n")
                f.write(";".join(str(x) for x in (
                    datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M"), info.get("station", ""), info.get("carrier_khz", ""),
                    m.get("bouffee_db", 0), m.get("duree_ms", 0), m.get("part_bruit", 0), m.get("gain_possible_db", 0),
                    " ".join(map(str, qrm.get("rythmes_hz") or [])), " ".join(map(str, qrm.get("porteuses_hz") or [])))) + "\n")
        except (OSError, ValueError) as exc:
            self.log_event("🔌 Relevé de QRM non écrit : " + repr(exc))

    # ----------------------------------------------- fusion des rediffusions (2.27.0)
    def _launch_fusion(self, key):
        """Fusionne la carte qui vient d'être archivée (sa seconde passe si elle a été gardée) avec les
        réceptions précédentes de la même carte (rediffusions, dsp/chart_fusion.py), dans un fil séparé.
        Résultat rangé à côté : « …_fusion_carte.png », visible dans l'historique."""
        job = (getattr(self, "_pending_fusions", None) or {}).pop(str(key), None)
        if job is None or not getattr(self, "fusion_active", True):
            return
        if len(job["decodee"]) < self.SECOND_PASS_MIN_LINES:
            return
        import threading

        from wefax_station.core.chart_copies import find_copies, load_gray
        from wefax_station.dsp.chart_fusion import fuse
        from wefax_station.dsp.chart_repeat import fuse_llr
        from wefax_station.dsp.sequence2d import certainty, from_u8, ink, render
        from wefax_station.dsp.chart_restore import fused_ink
        from wefax_station.dsp.second_pass import render_body

        restore = (bool(self.fft_notch_var.get()), bool(self.tensor_var.get()), bool(self.adapt_bin_var.get()))
        rotation = int(self.rotation_quarters or 0)

        def work():
            try:
                copies = find_copies(job["stem"], job["meta"])
                sdr_piece = self._sdr_piece(job) if job.get("sdr") else None
                if sdr_piece is not None:
                    copies = [sdr_piece] + list(copies)
                if not copies:
                    return
                current = {"stem": job["stem"], "meta": job["meta"], "seconde_passe": bool(job.get("seconde_passe")),
                           "quand": None, "partielle": Path(str(job["stem"])).parent.name == "partielles",
                           "img": np.asarray(job["decodee"], np.uint8), "conf": job.get("confiance"), "llr": job.get("llr"),
                           "slope": float(job["slope"])}
                pieces = [current]
                for c in copies:
                    if c.get("img") is not None:  # 2.30.0 — copie du second récepteur, déjà en mémoire
                        if c["img"].shape[1] == current["img"].shape[1]:
                            pieces.append(c)
                        continue
                    other = load_gray(c["decodee"])
                    if other is None or other.shape[1] != current["img"].shape[1]:
                        continue
                    c = dict(c, img=other, conf=load_gray(c["confiance"]), llr=load_gray(c.get("llr")),
                             slope=float(c["meta"].get("slant_px_per_line") or 0.0))
                    pieces.append(c)
                # 2.27.2 — base : la copie la plus complète. Une carte prise en cours de route (ou interrompue)
                # est ainsi complétée par une réception entière de la même carte, et non l'inverse.
                base = current
                longest = max(pieces, key=lambda d: len(d["img"]))
                if longest is not current and len(longest["img"]) >= 1.2 * len(current["img"]):
                    base = longest
                img, conf = base["img"], base["conf"]
                used, refused, summed = [], [], None
                # 2.52.0 — réceptions passées par le décodeur à deux dimensions : leurs preuves s'additionnent
                proofs = [] if base.get("llr") is None else [c for c in pieces if c is not base and c.get("llr") is not None]
                if proofs:
                    sure = [True] + [(c.get("meme_produit") if c is not current else base.get("meme_produit")) is not None for c in proofs]
                    summed, notes = fuse_llr([from_u8(c["llr"]) for c in [base] + proofs], sure)
                    for c, b in zip(proofs, notes):
                        (used if b["meme_carte"] else refused).append((c, b))
                    if summed is not None:
                        img, conf = render(summed), certainty(summed)
                for c in pieces:
                    if c is base or any(c is p for p in proofs):
                        continue
                    if summed is not None and not c.get("sdr"):
                        continue  # ancienne copie en niveaux de gris : elle n'apporterait que du bruit
                    if getattr(self, "closing", False):
                        return
                    other = c["img"]
                    # le programme dit « même carte » (rediffusion) ou ne dit rien : l'image décide alors seule,
                    # avec une marge plus large
                    unsure = (c.get("meme_produit") if c is not current else base.get("meme_produit")) is None
                    res = fuse(img, other, conf, c["conf"], strict=unsure)
                    if res is None:
                        continue
                    if res["image"] is None:
                        refused.append((c, res["bilan"]))
                        continue
                    img, conf = res["image"], res["confiance"]
                    used.append((c, res["bilan"]))
                if not used:
                    if refused:
                        c, b = refused[0]
                        self.log_event(
                            "🧩 Pas de fusion : la carte de "
                            + (f"{c['quand']:%H:%M} UTC" if c.get("quand") else "cette réception")
                            + f" ({c['meta'].get('station', '?')}) "
                            f"porte le même code ({job['meta'].get('programme_code')}) mais n'est pas la même carte "
                            f"({b.get('blocs_ressemblants_pct', 0):.0f} % de blocs ressemblants)."
                        )
                    return
                if summed is not None:
                    body = render_body(ink(img), conf, base["slope"], rotation, (False, False, False))
                else:
                    body = fused_ink(render_body(img, conf, base["slope"], rotation, restore))
                where = None
                if current["partielle"] and not base.get("partielle"):
                    where = Path(str(job["stem"])).parent.parent  # carte complétée : parmi les cartes
                self.run_on_ui_thread(lambda: self._fusion_done(job, img, conf, body, used, base, where))
            except Exception as exc:
                self.log_event("🧩 Fusion des rediffusions impossible : " + repr(exc))

        threading.Thread(target=work, name="fusion_rediffusions", daemon=True).start()

    def _sdr_piece(self, job):
        """2.30.0 — copie du second récepteur décodée (fil de la fusion), au format des copies d'archive."""
        from wefax_station.core.readability import noise_metrics
        from wefax_station.radio.second_rx import decode_wefax

        sdr = job["sdr"]
        img, conf = decode_wefax(sdr["audio"], sdr["fs"])
        if img is None:
            self.log_event(f"📻 Copie du second récepteur ({sdr['station']}) : aucun tracé exploitable.")
            return None
        stem = Path(str(job["stem"]))
        det = (stem.parent.parent if stem.parent.name == "partielles" else stem.parent) / "details"
        try:
            det.mkdir(parents=True, exist_ok=True)
            cv2.imwrite(str(det / f"{stem.name}_sdr_decodee.png"), img)
            cv2.imwrite(str(det / f"{stem.name}_sdr_confiance.png"), conf)
        except Exception as _exc:
            note_swallowed("app.reception:1618", _exc)
        pct = round(float(np.mean(conf >= 128)) * 100.0, 1)
        self.log_event(f"📻 Copie du second récepteur ({sdr['station']}) : {len(img)} lignes, {pct:.0f} % de pixels "
                       f"fiables (bruit {noise_metrics(img)}) ; fusion avec la carte du poste.")
        meta = dict(job.get("meta") or {}, station=sdr["station"], pixels_fiables_pct=pct, source="second récepteur")
        return {"stem": stem.with_name(stem.name + "_sdr"), "decodee": None, "confiance": None, "seconde_passe": False,
                "meta": meta, "quand": None, "partielle": False, "meme_produit": True, "img": img, "conf": conf,
                "slope": 0.0, "sdr": True}

    def _fusion_done(self, job, img, conf, body, used, base=None, where=None):
        try:
            signed = self.signed_chart(body, job["stamp"], job["reason"], job["meta"])
            stem0 = Path(str(job["stem"]))
            stem2 = (Path(where) if where else stem0.parent) / (stem0.name + "_fusion")
            meta2 = dict(job["meta"] or {})
            if base is not None and Path(str(base["stem"])) != stem0:
                meta2["fusion_base"] = Path(str(base["stem"])).name
                meta2["lines"] = int(len(img))
                meta2["slant_px_per_line"] = float(base.get("slope", 0.0))
            meta2.update(
                {
                    "fusion": [
                        dict(b, copie=Path(str(c["stem"])).name, seconde_passe_de_la_copie=bool(c["seconde_passe"]))
                        for c, b in used
                    ],
                    "pixels_fiables_pct": reliable_pixels_pct(conf),
                    **self._readability_meta(img, reliable_pixels_pct(conf)),
                    "source": "fusion de rediffusions : preuves de chaque réception additionnées"
                    if any(b.get("methode") for _c, b in used)
                    else "fusion de rediffusions : copies recalées puis moyennées selon le bruit de chaque ligne",
                }
            )
            files, _ = write_chart_files(stem2, img, conf, signed, body.shape[0], "OFF", meta2, on_warning=self.log_event)
            if any(b.get("methode") for _c, b in used):
                self._show_better_version(job["stem"], signed, img)
            desc = ", ".join(
                (f"{c['quand']:%H:%M} UTC" if c.get("quand") else "réception actuelle")
                + f" {c['meta'].get('station', '?')}"
                f" ({b.get('lignes_fusionnees', 0)} lignes, {b.get('lignes_meilleures_dans_l_autre_copie', 0)} meilleures)"
                for c, b in used
            )
            self.log_event(
                f"🧩 Fusion des rediffusions : carte combinée avec {len(used)} réception(s) précédente(s) — {desc}. "
                f"Carte : {files[-1].name} (historique)."
            )
            self.last_fusion_path = files[-1]
        except Exception as exc:
            self.log_event("🧩 Fusion non enregistrée : " + repr(exc))

    # ----------------------------------------------- image de démonstration
    def _update_image_evidence(self, px_row, apt_tone=None):
        """Structure de carte sur les 8 dernières lignes démodulées (voir dsp/wefax_signature.py).

        Met aussi à jour le compteur de lignes « plates » (porteuse non modulée) consécutives.
        """
        self._structure_fresh = None
        if apt_tone is not None:
            # lignes START / phasage / STOP : identiques d'une ligne à l'autre par construction, ce ne sont
            # pas des lignes de carte -> la preuve repart de zéro
            self._evidence_rows = []
            self._flat_carrier_lines = 0
            return False
        conf = np.asarray(getattr(self.dsp, "last_row_confidence", np.ones(len(px_row))))
        if len(conf) != len(px_row):
            conf = np.ones(len(px_row))
        rows = getattr(self, "_evidence_rows", [])
        rows.append((np.asarray(px_row, dtype=np.float64), conf))
        self._evidence_rows = rows[-8:]
        good = conf > 0.5
        flat = bool(np.sum(good) > 900 and float(np.std(np.asarray(px_row, dtype=np.float64)[good])) < 6.0)
        self._flat_carrier_lines = (getattr(self, "_flat_carrier_lines", 0) + 1) if flat else 0
        if len(self._evidence_rows) < 8:
            return False
        corr, std = line_structure([r for r, _ in self._evidence_rows], [c for _, c in self._evidence_rows])
        self.rx_image_structure = (corr, std)
        self._structure_fresh = (corr, std)
        # 2.55.0 — du dessin, c'est de l'encre : le 02/01/2027 de 09:16 à 09:39, le blanc de DDK6 au repos, à peine marbré par les
        # parasites du secteur, a rempli une feuille de 2 800 lignes, archivée « 100 % fiable »
        ink = float(np.mean(np.array([r for r, _ in self._evidence_rows]) < self.INK_LEVEL))
        return is_chart_structure(corr, std) and ink >= self.MIN_INK

    INK_LEVEL = 150  # 0 = noir, 255 = blanc
    MIN_INK = 0.002

    def _sheet_is_blank(self):
        """Feuille sans aucun dessin (points isolés ignorés). Mesuré sur 190 cartes : 3,5 % d'encre au moins ; feuille vide : 0,0 %."""
        n = int(self.rx_current_line)
        if n < 120:
            return False
        import cv2

        return float(np.mean(cv2.medianBlur(np.ascontiguousarray(self.raw_wefax_img[:n]), 3) < 128)) < 0.001

    def _sheet_has_wefax_content(self):
        """Une feuille sans START n'est archivée que si elle contient au moins 1 min de vraie carte."""
        n = int(self.rx_current_line)
        if getattr(self, "rx_sheet_had_start", False):
            return True
        if n < 120 or self._sheet_is_blank():
            return False
        if getattr(self, "rx_sheet_had_evidence", False):
            return True  # structure de carte reconnue en direct (8 lignes) puis ≥ 1 min tracée
        rows = self.raw_wefax_img[:n].astype(np.float64)
        conf = (
            (self.rx_confidence_img[:n].astype(np.float64) / 255.0)
            if hasattr(self, "rx_confidence_img")
            else (np.ones_like(rows))
        )
        idx = np.linspace(0, n - 2, min(60, n - 1)).astype(int)
        corrs, stds = [], []
        for i in idx:
            c, sd = line_structure(rows[i : i + 2], conf[i : i + 2])
            corrs.append(c)
            stds.append(sd)
        return is_chart_structure(float(np.median(corrs)), float(np.median(stds)))

    def _check_line_jump(self):
        """2.14.5 — Saut de phase de ligne (audio perdu) : la suite de la carte est remise d'un seul tenant
        (voir core/chart_sheet.py et dsp/line_jump.py). Ici, seulement le message au journal."""
        lost = time.monotonic() - float(getattr(self, "audio_gap_last_mono", -1e9) or -1e9) < 45.0
        hit = self._sheet_obj().check_line_jump(lost)
        if hit is None:
            return
        b, s = hit
        ms = abs(s) / 1809.0 * 500.0
        self.log_event(
            f"↔️ Saut de ligne à L.{b} : suite de la carte décalée de {s:+d} px (≈ {ms:.0f} ms d'audio perdu), "
            "remise en place."
        )

    def _lock_phase_from_image(self):
        """2.15.1 — Carte commencée par un START mais phasage non reconnu par le démodulateur (signal faible) :
        les lignes de phasage sont pourtant tracées en tête de feuille. L'impulsion blanche y est repérée,
        la feuille est calée dessus et ces lignes (avec le reste de la salve START) sont retirées."""
        if getattr(self, "phase_locked_from_header", False) or not getattr(self, "rx_sheet_had_start", False):
            return
        n = int(self.rx_current_line)
        start, end = phasing_offset(self.raw_wefax_img[:n])
        if start is None or end < 10 or end >= n - 5:
            return
        sheet = self._sheet_obj()
        if min(start, 1809 - start) > 3:
            sheet.recenter(start)
        sheet.crop(end, n)
        self.phase_locked_from_header = True
        self.last_margin_confidence_pct = max(self.last_margin_confidence_pct, 90.0)
        self.log_event(
            f"🎯 Phasage repéré sur l'image ({end} lignes en tête, non reconnu par le démodulateur) : "
            f"origine de ligne calée ({start} px), lignes de phasage retirées."
        )

    def _roll_confidence(self, shift, rows=None):
        self._sheet_obj().roll_conf(shift, rows)

    def _log_new_navtex_messages(self):
        """Journalise chaque message NAVTEX complet (ZCZC … NNNN) avec son taux d'erreur."""
        msgs = getattr(self.rtty_decoder, "navtex_messages", []) or []
        done = getattr(self, "_navtex_logged", 0)
        if len(msgs) < done:
            done = 0
        for m in msgs[done:]:
            self.log_event(
                f"📠 NAVTEX reçu : émetteur {m['b1']} · objet {m['b2']} ({m['subject']}) · n° {m['serial']} · "
                f"erreurs {m['error_rate'] * 100:.1f} %"
                + (" · doublon déjà reçu correctement" if m.get("duplicate") else "")
            )
            self._merge_navtex_copy(m)
        self._navtex_logged = len(msgs)

    def _navtex_store(self):
        st = self.__dict__.get("_navtex_copies")
        if st is None:
            from wefax_station.rtty.navtex_merge import NavtexCopyStore

            ws = getattr(self, "portable_ws", None)
            base = ws.root_dir / "configuration" if ws is not None else Path(self.archive_dir)
            st = self.__dict__["_navtex_copies"] = NavtexCopyStore(Path(base) / "navtex_copies.json")
        return st

    def _merge_navtex_copy(self, m):
        """2.25.0 — rediffusion d'un message NAVTEX déjà reçu : les copies sont combinées (rtty/navtex_merge.py)."""
        try:
            res = self._navtex_store().add(m)
            if res is None or res["illisibles_apres"] >= res["illisibles_avant"]:
                return
            ws = getattr(self, "portable_ws", None)
            day = ws.reception_day_dir() if ws is not None else Path(self.archive_dir).parent
            out = layout.bulletins_dir(day)
            out.mkdir(parents=True, exist_ok=True)
            stamp = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%SZ")
            path = out / f"NAVTEX_{res['cle']}_{stamp}_combine.txt"
            path.write_text(res["texte"], encoding="utf-8")
            self.log_event(
                f"📠 NAVTEX {res['cle']} : {res['copies']} copies combinées, caractères illisibles "
                f"{res['illisibles_avant']} → {res['illisibles_apres']}. Message : {path.name}"
            )
        except Exception as exc:
            self.report_loop_error("combinaison NAVTEX", exc)

    # ------------------------------------------------ horloge de la carte son
    def _clock_store_path(self):
        ws = getattr(self, "portable_ws", None)
        base = ws.root_dir / "configuration" if ws is not None else Path(self.archive_dir)
        return Path(base) / "horloge_audio.json"

    def _audio_device_key(self):
        try:
            return self.audio_device_selection().split(":", 1)[-1].strip() or "defaut"
        except Exception:
            return "defaut"

    def _load_clock_calibration(self):
        """Recharge l'erreur d'horloge mémorisée pour la carte son sélectionnée."""
        try:
            data = json.loads(self._clock_store_path().read_text(encoding="utf-8"))
            known = data.get(self._audio_device_key(), {})
            ppm = float(known.get("ppm", 0.0))
        except (OSError, ValueError, TypeError, AttributeError):
            ppm, known = 0.0, {}
        self.dsp.clock_ppm = ppm
        if known:
            self.dsp.stream.clock_n = int(known.get("mesures", 3) or 3)  # 2.55.0 — mesures déjà moyennées
        self._last_logged_ppm = ppm
        if abs(ppm) > 0.5:
            self.log_event(
                f"Horloge carte son : correction mémorisée {ppm:+.1f} ppm ({self._audio_device_key()})"
            )

    def _track_clock_calibration(self):
        """Journalise et mémorise une nouvelle mesure d'horloge faite pendant le phasage."""
        ppm = float(self.dsp.clock_ppm)
        obs = getattr(self.dsp, "protocol_observation", {}) or {}
        if obs.get("ioc"):
            self.rx_detected_ioc = obs["ioc"]
        if abs(ppm - getattr(self, "_last_logged_ppm", 0.0)) < 0.5:
            return
        self._last_logged_ppm = ppm
        self.log_event(f"⏱️ Horloge carte son mesurée sur le phasage : {ppm:+.1f} ppm (correction appliquée)")
        if getattr(self, "replay_active", False):
            return  # mesure propre à la carte son de l'enregistrement : non mémorisée pour le poste
        try:
            path = self._clock_store_path()
            try:
                data = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                data = {}
            data[self._audio_device_key()] = {
                "ppm": round(ppm, 2),
                "mesures": int(self.dsp.stream.clock_n),
                "fs_nominal": int(self.audio_fs),
                "mesure_utc": datetime.now(timezone.utc).isoformat(),
            }
            atomic_json(path, data)
        except Exception as exc:
            self.log_event("Mémorisation horloge audio impossible : " + repr(exc))

    def _generate_realistic_test_wefax(self, mode: str = "ANA") -> np.ndarray:
        h, w = 1020, 1400
        img = np.full((h, w), 244, dtype=np.uint8)
        img[:, 0:24] = 20
        img[:, 24:46] = 252

        for y in range(120, h - 60, 150):
            for x in range(70, w - 40, 12):
                img[y : y + 2, x : x + 5] = 145
        for x in range(160, w - 50, 170):
            for y in range(70, h - 50, 12):
                img[y : y + 5, x : x + 2] = 145

        coast = [
            np.array(
                [
                    [360, 500],
                    [450, 480],
                    [530, 400],
                    [620, 370],
                    [670, 460],
                    [630, 560],
                    [710, 640],
                    [780, 660],
                    [840, 720],
                    [900, 810],
                    [860, 840],
                    [760, 720],
                    [680, 690],
                    [590, 710],
                    [500, 790],
                    [390, 780],
                    [370, 670],
                    [450, 610],
                ],
                dtype=np.int32,
            )
        ]
        cv2.polylines(img, coast, False, 55, 2, cv2.LINE_AA)
        cv2.ellipse(img, (845, 775), (14, 28), 8, 0, 360, 50, 2)

        shift = 90 if mode == "H24" else (180 if mode in ("H48", "H84") else 0)
        low_c = (420 + shift, 330 + shift // 3)
        for idx, r in enumerate(range(50, 360, 42)):
            cv2.ellipse(img, low_c, (int(r * 1.3), r), -15, 0, 360, 22, 2, cv2.LINE_AA)
            cv2.putText(
                img,
                str(988 + idx * 4),
                (low_c[0] + int(r * 0.75), low_c[1] - int(r * 0.45)),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.5,
                15,
                2,
            )
        cv2.putText(img, "LOW 988", (low_c[0] - 42, low_c[1] + 8), cv2.FONT_HERSHEY_SIMPLEX, 0.72, 10, 2)

        high_c = (830 + shift // 2, 720)
        for idx, r in enumerate(range(60, 330, 52)):
            cv2.ellipse(img, high_c, (int(r * 1.25), r), 12, 0, 360, 30, 2, cv2.LINE_AA)
        cv2.putText(img, "H 1024", (high_c[0] - 38, high_c[1] + 8), cv2.FONT_HERSHEY_SIMPLEX, 0.75, 15, 2)

        front_pts = np.array(
            [[low_c[0], low_c[1]], [510 + shift, 450], [590 + shift, 560], [480 + shift, 660]], dtype=np.int32
        )
        cv2.polylines(img, [front_pts], False, 12, 5, cv2.LINE_AA)

        cv2.rectangle(img, (75, 30), (680, 112), 255, -1)
        cv2.rectangle(img, (75, 30), (680, 112), 15, 2)
        cv2.putText(
            img,
            f"DWD PINNEBERG (DDK3 7880 kHz) - CARTE {mode}",
            (90, 62),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.55,
            10,
            2,
        )
        cv2.putText(
            img,
            f"UTC: {datetime.now(timezone.utc).strftime('%Y-%m-%d %H:00Z')} - IOC 576 / 120 RPM",
            (90, 96),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.5,
            30,
            1,
        )

        rng = np.random.default_rng(42)
        noise = rng.normal(0, 12, size=(h, w)).astype(np.int16)
        for y_s in range(140, h, 65):
            noise[y_s : y_s + 2, :] -= 45
        return np.clip(img.astype(np.int16) + noise, 0, 255).astype(np.uint8)

    # 2.15.10 / 2.15.14 — opérations de réception demandées par l'automatisme (contrat INTERFACE.md)
    def finish_current_chart(self, reason):
        """Archive la carte en cours (si elle a assez de lignes) avec la raison donnée."""
        return self._finalize_completed_wefax_chart(reason)

    def clear_sheet(self):
        """Feuille de réception vierge."""
        return self._reset_blank_rx_sheet()

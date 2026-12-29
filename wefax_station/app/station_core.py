"""Socle commun de la station, sans interface (2.16.0).

Ce que toute interface (Tkinter aujourd'hui, Qt ensuite) partage pour faire tourner la station : état initial
du moteur (poste, démodulateur, feuille de réception), journal, tâches périodiques (file d'événements, entretien
toutes les 15 s, chien de garde du poste, sauvegarde de sécurité, enregistreur de gel), réglages de netteté et
de filtrage, programmes des cartes, et démarrage de toutes les boucles (start_station_loops).

Aucun widget ni Tkinter ici (vérifié par outils/verifier_decoupage.py) : l'affichage passe par les services
publics de l'interface (INTERFACE.md, section 2).
"""

from wefax_station.core.errors import note_swallowed
import csv
import json
import os
import queue
import re
import threading
import time
from datetime import datetime, timezone
from pathlib import Path

import cv2
import numpy as np

from wefax_station.core.options import LOGIC_OPTIONS, Option
from wefax_station.core.schedules import BROADCAST_SCHEDULES_UTC, SCHEDULE_REV, merge_saved_schedules
from wefax_station.core.stations import WEFAX_STATIONS
from wefax_station.core.stations import carrier_between_charts, get_wefax_station_by_freq
from wefax_station.dsp.noise import noise_verdict
from wefax_station.dsp.engine import WefaxSignalAndImageEngine
from wefax_station.dsp.scan_diagnostics import assess_scan_audio
from wefax_station.radio.controller import UnifiedRadioController
from wefax_station.storage import portable as portable_storage
from wefax_station.storage.atomic import atomic_json, atomic_png
from wefax_station.weather.reliability import WeatherReliabilityEstimator
from wefax_station.weather.synoptic import SynopticWeatherAnalysisEngine


class StationCoreMixin:
    # ------------------------------------------------------------------ état initial
    def _init_state_help_and_workspace(self):
        self.help_tips25 = {}
        self.help_window25 = None
        # 2.8.3 — Application entièrement portable : plus rien n'est lu ni écrit dans %LOCALAPPDATA%.
        # Tant que l'espace portable de l'opérateur n'est pas ouvert, les fichiers de démarrage vont dans
        # <dossier de l'application>/StationWEFAXPro/configuration/demarrage.
        self.base_root_dir = str(portable_storage.default_portable_root())
        os.makedirs(os.path.join(self.base_root_dir, "configuration"), exist_ok=True)
        self.global_state_path = Path(self.base_root_dir) / "configuration" / "last_operator.json"
        self._operator_debounce_id = None

    def _init_state_geometry(self):
        self.last_geometry_test = -1

    def _init_state_reception(self):
        self.connection_busy = False
        self.waiting_after_stop = False
        self.completed_rgb = None
        self.completed_raw = None
        self.pin_completed = False
        self.generation = 0
        self.saved_generation = -1
        self.last_saved_path = None
        self.current_metadata_path = None
        self.last_audio_callback = 0.0
        self.audio_status_count = 0
        self.rotation_quarters = 0
        self.power_held = False
        self.tooltip_widgets = set()
        self.fold_sections = []
        self.weather_initialized = False
        self.annotation_cache = []
        self.bulletin_dirty = False
        self.draft_loading = False

    def _init_state_supervision(self):
        self.main_thread = threading.get_ident()
        self.ui_events = queue.Queue()
        self.demo_enabled = False
        self.audio_drop_count = 0
        self.scan_reference = None
        self.degraded_since = None
        self.last_scan_request = 0.0
        self.last_periodic_scan_ts = time.monotonic()
        self.last_day_night_mode = 6 <= datetime.now(timezone.utc).hour < 18
        self.last_quality_line = -1
        self.last_checkpoint = 0.0
        self.last_good_audio = time.monotonic()
        self.csv_path = None
        self.closing = False

    def _init_engine_state(self):
        """Poste, démodulateur, automatismes et feuille de réception. Les options lues par la logique
        (fft_notch_var…) doivent exister avant l'appel : variables Tk ou _init_options()."""
        base_dir = os.path.join(str(portable_storage.default_portable_root()), "configuration")
        self.archive_dir = os.path.join(base_dir, "demarrage")
        try:
            os.makedirs(self.archive_dir, exist_ok=True)
        except Exception:
            self.archive_dir = base_dir

        self.radio = UnifiedRadioController(log_callback=self.log_event)
        self.audio_fs = 44100
        self.dsp = WefaxSignalAndImageEngine(sample_rate=self.audio_fs)
        self.wx_engine = SynopticWeatherAnalysisEngine()

        self.is_busy = False
        self.auto_rf_loop_active = True
        # 2.14.5 — gain RF automatique actif par défaut (réglages par défaut = meilleure image, demande de
        # l'opérateur du 28/11) ; il ne dépasse jamais le réglage de l'opérateur et se désactive dans Réglages
        self.auto_rf_gain_active = True
        self.tuner_bypass_active = True  # 2.48.0 — accordeur en direct à la connexion (Icom)
        self.tuner_was_on = False
        self.wefax_bandpass_active = True  # 2.50.0 — surveillance automatique d'une station voisine (dsp/wefax_demod.py)
        self.auto_day_night_active = True
        self.carrier_scan_active = False
        self.rx_decoding_active = True
        self.snr_squelch_threshold_db = 4.5
        self.apt_auto_start_active = True
        self.upstream_hf_cond_active = True
        self.auto_margin_once_active = True
        self.auto_save_png_active = True

        self.line_phase_offset_px = 0
        self.auto_margin_locked_for_chart = False
        self.phase_locked_from_header = False
        self.last_margin_confidence_pct = 0.0
        self.current_wefax_stage = "PORTEUSE"

        self.audio_stream = None
        self.audio_live_connected = False
        self.rx_audio_queue = queue.Queue(maxsize=400)
        self.rx_sample_accumulator = np.zeros(0, dtype=np.float32)
        self.rx_fractional_rem = 0.0
        self.rx_current_line = 0
        self.rx_sheet_initialized_for_live = False
        self.apt_start_hits = 0
        self.apt_stop_hits = 0
        self._start_window = []
        self._stop_window = []
        self._low_snr_tail_lines = 0
        self.audio_ring = np.zeros(22050, dtype=np.float32)
        self.last_spectrum_info = {
            "snr_db": 0.0,
            "rms_dbfs": -90.0,
            "locked": False,
            "carrier_2300": True,
            "carrier_1500": False,
            "freqs": None,
            "psd_db": None,
        }

        self.display_mode = "PROCESSED"
        self.split_ratio = 0.50


        self.creator_callsign = "F4NMK"
        self.custom_logo_pil = None
        self.custom_logo_path = ""

        self.canvas_tool_mode = "NONE"
        self.pending_margin_x = None
        self.dragging_target = None
        self.qth_rel_pos = [0.585, 0.725]
        self.roi_rel_radius = 0.065
        self.roi_placed = False  # 2.22.1 — vrai dès que l'opérateur a placé la case lui-même
        self.weather_roi_box = None
        self.roi_drag_start = None

        self.zoom_scale = 1.0
        self.pan_offset_x = 0.0
        self.pan_offset_y = 0.0
        self.left_btn_down = False
        self.right_btn_down = False
        self.pan_start_mouse = None
        self.pan_start_offset = None

        self.current_snr_db = 0.0
        self.carrier_locked = False
        self.wefax_signal_verdict = "no_signal"
        self.station_snr_map = {
            "DDH3": "+15.4 dB",
            "DDK3": "+16.5 dB",
            "DDK6": "+12.8 dB",
            "GYA1": "+7.2 dB",
            "GYA2": "+9.8 dB",
            "GYA3": "+14.1 dB",
            "GYA4": "+11.0 dB",
        }
        self.last_weather_result = {"reliability_pct": 0, "alert": "NON ÉVALUÉ"}

        self.reference_sim_chart = cv2.resize(
            self._generate_realistic_test_wefax("ANA"), (1809, 1200), interpolation=cv2.INTER_LINEAR
        )
        self.raw_wefax_img = np.full((1200, 1809), 248, np.uint8)
        self.refresh_roi()
        self.processed_wefax_img = self.dsp.restore_image_v1_9(
            self.raw_wefax_img, use_fft_notch=True, use_structure_tensor=True, use_adaptive_bin=False
        )

    def _init_session_files(self):
        """2.8.5 — journal des toutes premières secondes (avant l'ouverture de l'espace de l'opérateur) : un
        seul fichier, réécrit à chaque lancement, au lieu d'un fichier de plus à chaque démarrage."""
        self.csv_path = Path(self.archive_dir) / "journal_demarrage.csv"
        try:
            self.csv_path.unlink(missing_ok=True)
            for old in Path(self.archive_dir).glob("journal_2*.csv"):
                old.unlink(missing_ok=True)
        except OSError:
            pass
        self.station_snr_map = {s["id"]: "Non mesure" for s in WEFAX_STATIONS}

    def _init_schedules_and_preferences(self):
        """Programmes des cartes (copie locale) et préférences de démarrage."""
        self.config_path = Path(self.archive_dir) / "preferences.json"
        self.schedule_path = Path(self.archive_dir) / "programmes_wefax.json"
        self.schedule_data = {k: list(v) for k, v in BROADCAST_SCHEDULES_UTC.items()}
        if not self.schedule_path.exists():
            try:
                atomic_json(
                    self.schedule_path,
                    {
                        "status": "Programme indicatif hérité ; vérifier auprès de l'émetteur",
                        "stations": self.schedule_data, "schedule_rev": SCHEDULE_REV,
                    },
                )
            except OSError as exc:
                self.log_event("Programme non sauvegarde : " + repr(exc))
        self._reload_schedules()
        self._load_preferences()
        # aucune préférence enregistrée : la valeur par défaut (actif) est appliquée
        if self.auto_rf_gain_active and not self._auto_rf_gain_obj().enabled:
            self._apply_auto_rf_gain(save=False)

    def _init_options(self):
        """Interface sans Tkinter : options manquantes créées en core/options.Option (valeur par défaut)."""
        for name, value in LOGIC_OPTIONS.items():
            if getattr(self, name, None) is None:
                setattr(self, name, Option(value))

    def _opt(self, name, default=None):
        """Valeur d'une option (variable Tk ou Option), ou la valeur par défaut si elle n'existe pas."""
        var = getattr(self, name, None)
        if var is None:
            return default
        try:
            return var.get()
        except Exception:
            return default

    def _init_station_services(self):
        """Espace portable, programmes officiels, décodeur RTTY, traducteur et automatisme cartes / bulletins."""
        from wefax_station.hybrid.arbiter import HybridModeArbiter
        from wefax_station.hybrid.planner import ScheduleSyncAndPlanner
        from wefax_station.rtty.decoder import RTTYITA2Decoder
        from wefax_station.rtty.translator import OfflineWeatherTranslator
        from wefax_station.storage.portable import PortableWorkspaceManager

        self.portable_ws = PortableWorkspaceManager(self)
        self.schedule_planner = ScheduleSyncAndPlanner(self, self.portable_ws)
        self.rtty_decoder = RTTYITA2Decoder(sample_rate=self.audio_fs)
        self.offline_translator = OfflineWeatherTranslator(self.portable_ws.root_dir / "ressources")
        self.hybrid_arbiter = HybridModeArbiter(
            self, self.portable_ws, self.rtty_decoder, self.offline_translator, self.schedule_planner
        )

    # ------------------------------------------------------------------ démarrage des boucles
    # (délai en ms, méthode) : mêmes délais pour toutes les interfaces
    STATION_LOOPS = (
        (100, "_pump_events"),
        (180, "_realtime_rx_and_spectrum_loop"),
        (1000, "_housekeeping"),
        (1500, "_startup_sources_sync"),
        (2000, "_supervisor"),
        (2500, "_startup_cat_autostart"),
        (3000, "_vfo_follow_tick"),
        (5000, "_periodic_watchdog_tick"),
        (9000, "_radio_hotplug_watch"),
        (20000, "_wl_poll_loop"),
        (4000, "_sister_relief_loop"),  # 2.17.2 — relève par une fréquence sœur en cours de carte
        (6000, "_propagation_loop"),  # 2.26.0 — prévision de propagation (météo de l'espace)
        (7000, "_weather_station_loop"),  # 2.29.0 — station météo de l'opérateur (réseau local)
        (8000, "_aprs_loop"),  # 2.30.0 — veille APRS en VHF pendant les silences du programme
        (9500, "_second_rx_loop"),  # 2.30.0 — second récepteur SDR (option)
        (12000, "_signal_guard_loop"),  # 2.39.3 — coupures d'antenne, son du poste à zéro
        (25000, "_signal_log_loop"),  # 2.39.0 — suivi continu du signal (essais de l'installation)
        (90000, "_update_watch_loop"),  # 2.31.2 — voyant « mise à jour disponible »
    )

    def start_station_loops(self):
        """Lance toutes les tâches périodiques de la station (une fois l'interface construite)."""
        self._post_mortem_start()  # 2.23.2 — arrêts brutaux : session précédente, journal de Windows
        self._freeze_watch_start()  # 2.14.7 — enregistreur de gel
        self._spectral_watch_start()  # 2.8.9 — niveau des autres stations lu sur le spectre du poste
        for delay, name in self.STATION_LOOPS:
            fn = getattr(self, name, None)
            if fn is not None:
                self.call_later(delay, fn)

    def _startup_sources_sync(self):
        planner = getattr(self, "schedule_planner", None)
        if planner is not None:
            planner.trigger_web_schedule_sync(manual=False)

    SECTOR_OUTLOOK_PERIOD_S = 600.0  # 2.10.0 — aperçu du secteur à 3-6 h

    # ------------------------------------------------------------- enregistreur de gel
    FREEZE_DUMP_S = 30
    FREEZE_BEAT_MS = 5000

    def _freeze_watch_start(self):
        """2.14.7 — Enregistreur de gel de l'interface (gel du 28/11 à 20:36 UTC, aucun message d'erreur).

        Toutes les 5 s, la boucle de l'interface signale sa présence (core/freeze_watch.py, 2.41.2) : si l'interface ne répond plus pendant 30 s, la pile de TOUS les fils d'exécution est
        écrite dans journaux/blocages_interface.txt (dossier du jour), puis toutes les 30 s tant que le
        blocage dure. Une ligne « vivant » est
        écrite toutes les 10 min pour dater un blocage. Aucun effet sur la réception.
        """
        from wefax_station.core.freeze_watch import FreezeWatch

        self._freeze_fh = FreezeWatch(self.FREEZE_DUMP_S)
        self._freeze_file = None
        self._freeze_path = None
        self._freeze_last_stamp = 0.0
        self._freeze_heartbeat()

    def _post_mortem_start(self):
        """2.23.2 — marqueur de session ; si la session précédente ne s'est pas fermée normalement, sa cause est
        cherchée (trace gardée, journal de Windows lu) dans un fil de travail et écrite au journal."""
        try:
            import wefax_station.app.post_mortem as pm
            from wefax_station.version import SOFTWARE_VERSION

            folder = Path(self.base_root_dir) / "configuration" / "demarrage"
            self._session_marker = pm.SessionMarker(folder, SOFTWARE_VERSION)
            self._health_warned_at = 0.0
            threading.Thread(target=pm.report_previous_session, args=(self._session_marker, folder, self.log_event),
                             daemon=True, name="bilan-session-precedente").start()
            self._restart_cmd = pm.register_windows_restart()  # 2.24.1 — relance par Windows après une mise à jour
            info = os.environ.get("WEFAX_RELANCE_INFO", "")
            if info.count(";") == 2:  # 2.24.0 — relancée par le gardien du lanceur
                n, code, when = info.split(";")
                self.log_event(f"🔁 Relance automatique n° {n} : la station s'était arrêtée brutalement (code {code}, "
                               f"{when[11:16]} UTC). Liaison et scan reprennent d'eux-mêmes.")
        except Exception as exc:
            self._session_marker = None
            self.log_event("Bilan de la session précédente impossible : " + repr(exc))

    # ------------------------------------------------------------- 2.26.0 : prévision de propagation
    PROPAGATION_REPORT_S = 3 * 3600

    def propagation_advisor(self):
        """Conseiller de propagation (propagation/advisor.py), créé au premier appel ; suit la position du plan."""
        adv = self.__dict__.get("propagation")
        if adv is None:
            from wefax_station.propagation import advisor as pa

            base = Path(getattr(self, "base_root_dir", ".") or ".") / "configuration"
            adv = self.__dict__["propagation"] = pa.install(pa.PropagationAdvisor(base / "meteo_spatiale.json"))
            from wefax_station.propagation.calibration import ForecastCalibration

            adv.calibration = ForecastCalibration(base / "propagation_bilan.json")  # 2.29.0
        now = time.monotonic()
        plan = getattr(getattr(self, "hybrid_arbiter", None), "plan", None) or {}
        key = (bool(plan.get("qth_set")), str(plan.get("qth")))  # position du plan changée : relue tout de suite
        cached = self.__dict__.get("_prop_pos")
        if cached is None or cached[3] != key or now - cached[0] > 60.0:
            cached = (now,) + self.propagation_position() + (key,)
            self.__dict__["_prop_pos"] = cached
        adv.set_qth(cached[1])
        adv.qth_label = cached[2]
        return adv

    def propagation_position(self):
        """2.26.1 — (lat, lon) de la station pour la propagation et son origine, comme les autres analyses :
        position du plan de réception, sinon locator de Winlink Express, sinon centre de la zone à couvrir.
        (2.26.0 ne lisait que le plan : chez F4NMK, dont la position vient de Winlink, la prévision restait
        « position non renseignée ».)"""
        arb = getattr(self, "hybrid_arbiter", None)
        plan = getattr(arb, "plan", None) or {}
        try:
            if plan.get("qth_set") and plan.get("qth"):
                lat, lon = (float(v) for v in plan["qth"])
                return (lat, lon), "position du plan de réception"
        except Exception as _exc:
            note_swallowed("app.station_core:381", _exc)
        try:
            grid = self._winlink_grid() if hasattr(self, "_winlink_grid") else None
            if grid:
                from wefax_station.weather.position import locator_to_latlon

                return tuple(float(v) for v in locator_to_latlon(grid)), f"locator {grid} (Winlink Express)"
        except Exception as _exc:
            note_swallowed("app.station_core:389", _exc)
        try:
            z = self.analysis_zone() if hasattr(self, "analysis_zone") else None
            if z and z.get("set"):
                return (float(z["lat"]), float(z["lon"])), "centre de la zone à couvrir"
        except Exception as _exc:
            note_swallowed("app.station_core:395", _exc)
        return None, ""

    def propagation_families(self):
        from wefax_station.core.stations import RTTY_WEATHER_STATIONS, WEFAX_STATIONS

        fams = {}
        for s in WEFAX_STATIONS:
            fams.setdefault(s["family"], []).append(s)
        hf_rtty = [s for s in RTTY_WEATHER_STATIONS if s["family"] == "DWD_RTTY" and s["freq"] > 1600]
        if hf_rtty:
            fams["RTTY DWD"] = hf_rtty
        return fams

    def _propagation_loop(self):
        """Toutes les minutes : position à jour ; toutes les 30 min, météo de l'espace téléchargée (fil séparé,
        seulement si l'accès Internet n'est pas coupé) ; bilan au journal toutes les 3 h."""
        try:
            adv = self.propagation_advisor()
            planner = getattr(self, "schedule_planner", None)
            net_ok = planner is None or not getattr(planner, "network_cut_off_manual", False)
            now = time.time()
            if net_ok and adv.sw.due() and not getattr(self, "_prop_fetching", False):
                self._prop_fetching = True

                def fetch(url):
                    from wefax_station.hybrid.official_sources import download

                    return download(url, deadline_s=30, max_bytes=3 * 1024 * 1024)

                def work():
                    try:
                        got = adv.sw.refresh(fetch)
                    except Exception as exc:
                        got = []
                        adv.sw.last_error = repr(exc)
                    finally:
                        self._prop_fetching = False
                    self.run_on_ui_thread(lambda: self._propagation_report(got))

                threading.Thread(target=work, name="meteo-spatiale", daemon=True).start()
            elif now - (getattr(self, "_prop_reported", None) or -1e9) >= self.PROPAGATION_REPORT_S:
                self._propagation_report(None)
        except Exception as exc:
            self.report_loop_error("prévision de propagation", exc)
        self.call_later(60000, self._propagation_loop)

    def _propagation_report(self, got):
        adv = self.propagation_advisor()
        now = time.time()
        first = getattr(self, "_prop_reported", None) is None
        if got is not None and not got and adv.sw.last_error:
            if now - getattr(self, "_prop_err_logged", -1e9) >= 6 * 3600:
                self._prop_err_logged = now
                self.log_event("🌐 Météo de l'espace non obtenue (prévision faite hors ligne) : " + adv.sw.last_error)
        if first or now - self._prop_reported >= self.PROPAGATION_REPORT_S:
            self._prop_reported = now
            self.log_event("🌐 Propagation — " + " | ".join(adv.summary(self.propagation_families())))
        if hasattr(self, "refresh_propagation_views"):
            self.refresh_propagation_views()

    def _health_beat(self, f, now, stamp_due):
        """Santé du processus : marqueur de session (1 fois par minute), ligne au fichier « vivant » (toutes les
        10 min), alerte au journal si une ressource approche d'une limite (au plus 1 fois par 30 min)."""
        marker = getattr(self, "_session_marker", None)
        if marker is None:
            return ""
        if not stamp_due and now - getattr(self, "_health_last", 0.0) < 60:
            return ""
        self._health_last = now
        import wefax_station.app.post_mortem as pm

        h = pm.process_health()
        marker.alive(h)
        # 2.24.1 — mise à jour de Windows en attente de redémarrage : prévenu une fois toutes les 6 h
        if now - getattr(self, "_reboot_checked_at", -1e9) >= 3600:
            self._reboot_checked_at = now
            if pm.windows_reboot_pending() and now - getattr(self, "_reboot_warned_at", -1e9) >= 6 * 3600:
                self._reboot_warned_at = now
                self.log_event(pm.reboot_pending_message())
        warn = pm.health_warnings(h)
        if warn and now - getattr(self, "_health_warned_at", 0.0) >= 1800:
            self._health_warned_at = now
            self.log_event("⚠️ Ressources du programme : " + " ; ".join(warn) + " — " + pm.health_text(h))
        return pm.health_text(h) if stamp_due else ""

    def _freeze_target(self):
        """Fichier du dossier journaux en cours (il change au choix de l'opérateur et au changement de jour)."""
        path = Path(self.csv_path).parent / "blocages_interface.txt"
        if path != self._freeze_path:
            path.parent.mkdir(parents=True, exist_ok=True)
            old = self._freeze_file
            self._freeze_file = open(path, "a", encoding="utf-8")
            self._freeze_path = path
            self._freeze_last_stamp = 0.0
            if old is not None:
                try:
                    old.close()
                except Exception as _exc:
                    note_swallowed("app.station_core:494", _exc)
        return self._freeze_file

    def _freeze_heartbeat(self):
        if getattr(self, "_freeze_fh", None) is None:
            return
        try:
            f = self._freeze_target()
            now = time.time()
            last = getattr(self, "_freeze_last_beat", None)
            if last is not None and now - last > self.FREEZE_DUMP_S:
                f.write(f"reprise à {datetime.now(timezone.utc):%Y-%m-%d %H:%M:%S} UTC après {now - last:.0f} s sans réponse\n")
                f.flush()
            self._freeze_last_beat = now
            due = now - self._freeze_last_stamp >= 600
            try:
                health = self._health_beat(f, now, due)
            except Exception:
                health = ""
            if due:
                self._freeze_last_stamp = now
                f.write(f"vivant {datetime.now(timezone.utc):%Y-%m-%d %H:%M:%S} UTC"
                        + (f" | {health}" if health else "") + "\n")
                f.flush()
            self._freeze_fh.beat(f)
        except Exception as _exc:
            note_swallowed("app.station_core:521", _exc)
        self.call_later(self.FREEZE_BEAT_MS, self._freeze_heartbeat)

    def log_event(self, text):
        """Journal unique : affichage (service show_log_line), CSV de session, journal tournant.

        Appelable depuis n'importe quel thread : hors thread Tk, l'événement est remis
        à la file d'événements de l'interface (ui_events).
        """
        if threading.get_ident() != self.main_thread:
            self.ui_events.put(lambda t=text: self.log_event(t))
            return
        msg_str = str(text)
        # Anti-spam des messages SIGNAL du bandeau de réception
        if "RX_BANNER SIGNAL status=" in msg_str:
            now_m = time.monotonic()
            last_sig_log = getattr(self, "_last_rx_banner_sig_log_mono", 0.0)
            last_sig_msg = getattr(self, "_last_rx_banner_sig_msg", "")
            if int(getattr(self, "rx_current_line", 0)) >= 3 and not getattr(
                self, "waiting_after_stop", False
            ):
                return
            if msg_str == last_sig_msg or (now_m - last_sig_log) < 12.0:
                return
            self._last_rx_banner_sig_log_mono = now_m
            self._last_rx_banner_sig_msg = msg_str
        self.show_log_line(msg_str)
        self._roll_logs()
        self._append_log_csv(text)
        ws = getattr(self, "portable_ws", None)
        if ws is not None and ws.rotating_logger is not None:
            try:
                stamp = datetime.now(timezone.utc).strftime("%H:%M:%S UTC")
                ws.rotating_logger.info(f"[{stamp}] {msg_str}")
            except Exception as _exc:
                note_swallowed("app.station_core:555", _exc)

    def _roll_logs(self):
        """2.49.0 — à minuit UTC, les journaux passent dans le dossier du nouveau jour. Avant, ceux d'une nuit restaient dans
        le dossier de la veille : absents du dossier du jour envoyé pour analyse (29/12)."""
        ws = getattr(self, "portable_ws", None)
        day = f"{datetime.now(timezone.utc):%Y-%m-%d}"
        old = getattr(self, "_log_day", None)
        self._log_day = day
        if ws is None or old is None or old == day:
            return
        try:
            name = re.sub(r"_\d{8}_\d{6}\.csv$", f"_{day.replace('-', '')}_000000.csv", Path(self.csv_path).name)
            folder = Path(ws.reception_day_dir()) / "journaux"
            folder.mkdir(parents=True, exist_ok=True)
            self.csv_path = folder / name
            ws._init_rotating_file_logger()
        except Exception as _exc:
            note_swallowed("app.station_core:roll_logs", _exc)

    def _append_log_csv(self, text):
        if not self.csv_path:
            return
        try:
            new = not self.csv_path.exists()
            with self.csv_path.open("a", newline="", encoding="utf-8-sig") as f:
                writer = csv.writer(f, delimiter=";")
                if new:
                    writer.writerow(
                        [
                            "utc",
                            "station",
                            "carrier_khz",
                            "dial_khz",
                            "snr_proxy_db",
                            "line",
                            "audio_drops",
                            "event",
                        ]
                    )
                writer.writerow(
                    [
                        datetime.now(timezone.utc).isoformat(),
                        self.radio.active_station_id,
                        self.radio.actual_freq_khz,
                        self.radio.actual_dial_khz,
                        self.current_snr_db,
                        self.rx_current_line,
                        self.audio_drop_count,
                        text,
                    ]
                )
        except OSError as exc:
            self.show_log_line("ERREUR journal disque : " + str(exc))

    def report_loop_error(self, where, exc):
        """Erreur dans une boucle périodique : journal (pile d'appels la 1re fois, puis 1 rappel par minute)."""
        return self._report_loop_error(where, exc)

    # ------------------------------------------------- 2.15.7 : erreurs des boucles
    LOOP_ERROR_REPEAT_S = 60.0

    def _report_loop_error(self, where, exc):
        """Erreur dans une boucle périodique (réception, interface, arbitre). La 1re occurrence est écrite avec
        sa pile d'appels (diagnostic) ; la même erreur répétée n'est rappelée qu'une fois par minute avec son
        nombre d'occurrences, au lieu d'une ligne toutes les 180 ms qui noyait le journal."""
        import traceback

        key = (where, type(exc).__name__, str(exc)[:120])
        seen = self.__dict__.setdefault("_loop_errors", {})
        now = time.monotonic()
        first, last, count = seen.get(key, (None, 0.0, 0))
        count += 1
        if first is None:
            seen[key] = (now, now, count)
            tb = traceback.format_exc().strip().splitlines()
            where_line = next((ln.strip() for ln in reversed(tb) if ln.strip().startswith("File ")), "")
            self.log_event(f"ERREUR {where} : {exc!r} ({where_line})")
        elif now - last >= self.LOOP_ERROR_REPEAT_S:
            seen[key] = (first, now, 0)
            self.log_event(f"ERREUR {where} (répétée {count} fois depuis 1 min) : {exc!r}")
        else:
            seen[key] = (first, last, count)

    def run_on_ui_thread(self, fn):
        """Depuis n'importe quel fil : fn() sera exécutée sur le fil de l'interface (file ui_events, vidée par
        _pump_events toutes les 100 ms, quelle que soit l'interface)."""
        self.ui_events.put(fn)

    def _pump_events(self):
        for _ in range(30):
            try:
                action = self.ui_events.get_nowait()
            except queue.Empty:
                break
            try:
                action()
            except Exception as exc:
                self._report_loop_error("interface", exc)
        if not self.closing:
            self.call_later(100, self._pump_events)

    def _housekeeping(self):
        """Toutes les 15 s : affichage périodique, protection veille, brouillon, puis automatisme (arbitre,
        sources officielles, aperçu du secteur)."""
        arb = getattr(self, "hybrid_arbiter", None)
        if arb is not None:
            arb.disarm_base_periodic_scan_timers()
        if not self.closing:
            self.periodic_view_refresh()
            active = self._opt("prevent_sleep", True) and (
                self.connection_busy
                or self.carrier_scan_active
                or (self.rx_decoding_active and self.audio_live_connected)
            )
            self._set_power(active, active and self._hold_screen_now())
            try:
                self.save_bulletin_draft()
            except OSError as exc:
                self.log_event("Brouillon non sauve : " + repr(exc))
            self.call_later(15000, self._housekeeping)
        if arb is not None and not self.closing:
            self._sector_outlook_tick()
            try:
                arb.evaluate_hybrid_schedule()
                if hasattr(self, "schedule_planner"):
                    self.schedule_planner.trigger_web_schedule_sync(manual=False)
                self.refresh_bulletins_view()
            except Exception as exc:
                self._report_loop_error("arbitre hybride", exc)

    def _sector_outlook_tick(self, force=False):
        """Toutes les 10 min (et après chaque bulletin archivé) : situation et prévision 3-6 h recalculées
        hors de l'interface, puis affichées sur le bouton « Météo & bulletin »."""
        import time as _time

        arb = getattr(self, "hybrid_arbiter", None)
        if arb is None or getattr(self, "_outlook_busy", False):
            return
        now = _time.monotonic()
        if not force and now - getattr(self, "_outlook_ts", -1e9) < self.SECTOR_OUTLOOK_PERIOD_S:
            return
        self._outlook_ts = now
        self._outlook_busy = True
        try:
            inputs = arb.nowcast_inputs()  # options et fichiers texte : lus ici, dans le fil de l'interface
            local_tag = arb.workspace.operator_tag()
        except Exception:
            self._outlook_busy = False
            return

        def work():  # GRIB et calcul : hors de l'interface
            try:
                nc = arb.compute_nowcast(**{k: v for k, v in inputs.items() if k != "place"})
            except Exception as exc:
                nc = exc
            try:  # 2.22.0 — frise 0 → 12 h, contrôle et enregistrement dans le carnet de vérification
                arb.compute_outlook(dossier=inputs.get("dossier"), operator=inputs.get("operator"),
                                    zone=inputs.get("zone"), record=True, place=inputs.get("place", ""))
            except Exception as exc:
                self.run_on_ui_thread(lambda e=exc: self.log_event(f"Frise 12 h non calculée : {e!r}"))
            try:  # 2.38.0 — IA locale : contrôle des prévisions passées, puis nouvelle prévision gardée
                if hasattr(self, "local_forecast"):
                    self.local_forecast(dossier=inputs.get("dossier"), zone=inputs.get("zone"), learn=True, ask=False,
                                        tag=local_tag)
            except Exception as exc:
                self.run_on_ui_thread(lambda e=exc: self.log_event(f"Prévision locale non calculée : {e!r}"))
            self.run_on_ui_thread(lambda: self._sector_outlook_done(nc))

        threading.Thread(target=work, daemon=True, name="apercu-secteur").start()

    def _sector_outlook_done(self, nc):
        self._outlook_busy = False
        if isinstance(nc, Exception):
            return
        self.last_nowcast = nc
        if getattr(self, "hybrid_arbiter", None) is not None:
            self.hybrid_arbiter.last_nowcast = nc
        if nc.get("no_position") and not getattr(self, "_position_warned", False):  # 2.22.1 — dit une fois
            from wefax_station.weather.position import UNSET_TEXT

            self._position_warned = True
            self.log_event("📍 " + UNSET_TEXT)
        self.show_sector_outlook(nc)

    def refresh_sector_outlook(self, force=False):
        """Situation et prévision 3-6 h du secteur recalculées (bouton « Météo & bulletin »)."""
        return self._sector_outlook_tick(force=force)

    def _periodic_watchdog_tick(self):
        if self.connection_busy or self.carrier_scan_active:
            self.call_later(6000, self._periodic_watchdog_tick)
            return
        try:
            self.show_day_night()
            if self.auto_rf_loop_active or (self.radio.port_open and self.radio.handshake_ok):
                self._execute_closed_loop_rf_control()
        except Exception as _exc:
            note_swallowed("app.station_core:728", _exc)
        self.call_later(6000, self._periodic_watchdog_tick)

    def _supervisor(self):
        """Toutes les 10 s.

        * Aucun scan n'est déclenché ici : les scans sont pilotés par HybridModeArbiter (T-120 s avant carte).
        * Sauvegarde de sécurité : toutes les 60 s pendant une carte, l'image décodée est écrite dans
          « reception_en_cours.png » (écriture atomique). En cas de coupure (batterie, plantage), la
          carte n'est pas perdue. Le fichier est supprimé quand la carte est archivée normalement.
        """
        arb = getattr(self, "hybrid_arbiter", None)
        if arb is not None:
            arb.disarm_base_periodic_scan_timers()
        try:
            self._safety_checkpoint()
        except Exception as exc:
            self.log_event("Sauvegarde de sécurité impossible : " + repr(exc))
        if not getattr(self, "closing", False):
            self.call_later(10000, self._supervisor)

    def _checkpoint_path(self):
        return Path(self.archive_dir) / "reception_en_cours.png"

    def _safety_checkpoint(self):
        n = int(getattr(self, "rx_current_line", 0))
        if (
            n < 60
            or getattr(self, "waiting_after_stop", False)
            or getattr(self, "carrier_scan_active", False)
        ):
            return
        now = time.monotonic()
        if now - getattr(self, "last_checkpoint", 0.0) < 60.0:
            return
        self.last_checkpoint = now
        atomic_png(self._checkpoint_path(), self.raw_wefax_img[:n])
        self.log_event(f"💾 Sauvegarde de sécurité : {n} lignes ({self._checkpoint_path().name})")

    def _clear_safety_checkpoint(self):
        try:
            self._checkpoint_path().unlink()
        except OSError:
            pass

    def clear_safety_checkpoint(self):
        """Sauvegarde de sécurité de la carte en cours (reception_en_cours.png) devenue inutile."""
        return self._clear_safety_checkpoint()

    def warn_operator(self, text):
        """Réglage sous-optimal choisi par l'opérateur : journal et ligne d'état."""
        return self._warn_suboptimal_user_action(text)

    def _warn_suboptimal_user_action(self, warning_msg: str):
        self.log_event(f"⚠️ [ALERTE OPTIMUM] {warning_msg}")
        self.show_status(f"⚠️ ATTENTION RÉGLAGE SOUS-OPTIMAL : {warning_msg}", "#fbbf24")

    def windows_session_ending(self):
        """2.24.1 — Windows ferme la session (arrêt, redémarrage pour mise à jour) : fermeture propre au lieu d'un
        arrêt sec (10 et 11/12 : deux redémarrages de Windows Update, la station tuée sans rien enregistrer)."""
        if getattr(self, "closing", False):
            return
        self.log_event("🪟 Windows ferme la session (arrêt ou redémarrage, mise à jour possible) : fermeture propre "
                       "de la station.")
        try:
            if self.rx_current_line > 25 and self.saved_generation != self.generation:
                self.finish_current_chart("Arrêt de Windows ; fragment")
        except Exception as exc:
            self.log_event("Carte en cours non enregistrée : " + repr(exc))
        self.close_station(reason="windows")

    def close_station(self, reason="operateur"):
        """Arrêt propre (après les confirmations de l'interface) : préférences, brouillon, veille, audio, poste."""
        if getattr(self, "aprs_session_active", False) and hasattr(self, "aprs_session_end"):
            self.aprs_session_end("fermeture du programme")  # 2.30.0 — poste rendu sur sa fréquence HF
        rx = self.__dict__.get("_second_rx")
        if rx is not None:
            rx.close_audio()
        try:
            from wefax_station.core.errors import counts, summary

            if counts():
                self.log_event("🧾 " + summary())  # 2.30.0 — erreurs avalées de la session
        except Exception:
            pass
        if getattr(self, "tuner_was_on", False):
            self.log_event("🔀 Accordeur laissé en BYPASS. " + self.TUNER_NOTE)
        self.save_preferences()
        try:
            self.save_bulletin_draft()
        except OSError as exc:
            self.log_event("Brouillon non sauve : " + repr(exc))
        if reason != "mise a jour":  # 2.44.1 — le PC pouvait s'endormir au milieu d'une mise à jour (nuit du 28/12)
            self._set_power(False)
        # 2.21.3 — gain RF baissé par l'automatisme rendu à l'opérateur avant de couper la liaison : sinon le
        # poste reste au palier réduit et, au démarrage suivant, ce palier devient la « référence de
        # l'opérateur » (F4NMK, 03/12 : 100 % la veille, 80 % au matin, plafond abaissé sans le savoir).
        try:
            if hasattr(self, "_restore_operator_rf_gain"):
                self._restore_operator_rf_gain("fermeture du programme")
        except Exception as exc:
            self.log_event("Gain RF non rétabli à la fermeture : " + repr(exc))
        self.closing = True
        if getattr(self, "audio_recorder", None) is not None and self.audio_recorder.active:
            self.audio_recorder.stop("Fermeture du programme")
        self.replay_active = False
        if self.audio_stream is not None:
            try:
                self.audio_stream.stop()
                self.audio_stream.close()
            except Exception as exc:
                self.log_event("Fermeture audio : " + repr(exc))
        self.radio.disconnect()
        try:
            self._freeze_fh.stop()
        except Exception as _exc:
            note_swallowed("app.station_core:834", _exc)
        marker = getattr(self, "_session_marker", None)
        if marker is not None:
            marker.closed(reason)  # 2.23.2 — fermeture normale : rien à chercher au prochain démarrage
        job = self.__dict__.get("_live_job")
        if job is not None:
            job.shutdown()  # 2.15.12 : fil de calcul de l'aperçu

    def vfo_state(self):
        """État affiché par le bandeau du poste (fréquence, station, crans, puces, S-mètre, service, fiabilité)."""
        r = self.radio
        arb = getattr(self, "hybrid_arbiter", None)
        service, detail = "WEFAX", "120 lpm · IOC 576"
        if arb is not None and arb.active_pipeline == "RTTY":
            st = arb.active_rtty_station
            if "NAVTEX" in st.get("protocol", ""):
                service, detail = "NAVTEX", "SITOR-B 100 Bd · 170 Hz"
            else:
                service, detail = "RTTY", f"{st['baud']:.0f} Bd · shift {st['shift_hz']:.0f} Hz"
        if arb is not None and arb.veille_active:
            detail += " · veille de propagation"
        if getattr(self, "aprs_session_active", False):
            service, detail = "APRS", "AFSK 1200 Bd · VHF FM"
        quality = ""
        try:
            from wefax_station.weather.reliability import WeatherReliabilityEstimator

            if service == "APRS":
                rel = None
                quality = (f"{int(getattr(self, '_aprs_frames', 0))} trame(s) · "
                           f"{len({o.get('source') for o in getattr(self, '_aprs_session_wx', [])})} station(s) météo")
            elif service == "WEFAX" and not (int(getattr(self, "rx_current_line", 0) or 0) > 0
                                             and not getattr(self, "waiting_after_stop", False)):
                rel = None  # 2.32.0 — aucune carte en cours : pas de fiabilité (« 8 % [D] » sans signal)
                quality = "Fiabilité —"
            elif service == "WEFAX":
                rel = WeatherReliabilityEstimator.compute_wefax_reliability(self)
            else:
                rel = WeatherReliabilityEstimator.compute_rtty_reliability(
                    self.rtty_decoder, arb.rtty_raw_buffer
                )
            if rel is not None:
                quality = f"Fiabilité {rel['score_pct']} % [{rel['grade']}]"
        except Exception as _exc:
            note_swallowed("app.station_core:867", _exc)
        connected = bool(r.port_open and r.handshake_ok)
        return dict(
            freq_khz=float(r.actual_freq_khz),
            dial_khz=float(r.actual_dial_khz),
            station=str(r.active_station_id),
            name=str(r.active_station_name),
            mode=str(r.actual_mode_str),
            filter=str(r.actual_filter_str),
            agc=str(r.actual_agc_str),
            preamp=int(r.actual_preamp or 0),
            att=bool(r.actual_att),
            nr=bool(getattr(r, "actual_nr", False)),  # 2.31.2 — NR du poste affiché dans le bandeau
            # 2.14.4 — gain RF du poste (Icom) et automatismes de réception de l'application
            rf_gain=(int(r.actual_rf_gain) if (connected and "ICOM" in r.protocol) else None),
            options=self._vfo_options(),
            s_raw=(r.s_meter_raw if (connected and r.s_meter_valid) else None),
            s_label=str(r.s_meter_label),
            service=service,
            service_detail=detail,
            quality=quality,
            cat=connected,
            rx_on=bool(getattr(self, "rx_decoding_active", True)),  # 2.19.0 — voyant RX de la façade
        )

    # ------------------------------------------------------------------ télémétrie (bargraphes, spectre BF)
    SILENT_DB = 5.0  # sous ce S/N (médiane de 15 s), rien ne sort du bruit

    def station_silence(self):
        """2.49.1 — « muette » : la station n'émet pas entre deux cartes, il n'y a rien à juger ; « rien entendu » : une carte
        devrait être en cours ; "" sinon. Le 29/12 à 12:31, Northwood au repos s'affichait « trop de bruit », qualité 8 %,
        stabilité 2 % : le logiciel notait le silence comme une mauvaise réception."""
        arb = getattr(self, "hybrid_arbiter", None)
        if arb is None or getattr(arb, "active_pipeline", "") != "WEFAX":
            return ""
        cur = get_wefax_station_by_freq(float(getattr(self.radio, "actual_freq_khz", 0.0) or 0.0))
        if cur is None or carrier_between_charts(cur.get("family")):
            return ""
        if int(getattr(self, "rx_current_line", 0) or 0) > 0 and not getattr(self, "waiting_after_stop", False):
            return ""
        vals = sorted(v for _t, v in getattr(self, "_noise_hist", None) or ())
        level = vals[len(vals) // 2] if vals else float(getattr(self, "current_snr_db", 0.0) or 0.0)
        if level >= self.SILENT_DB:
            return ""
        try:
            return "rien entendu" if arb.chart_due(cur["family"]) else "muette"
        except Exception as _exc:
            note_swallowed("app.station_core:silence", _exc)
            return "muette"

    def quality_rows(self):
        """Barres de télémétrie : [(titre, proportion 0-1, valeur affichée, couleur, couleur du titre)] pour RF
        brut, bande / réf., pic / réf., qualité WEFAX et qualité RTTY (mesure toutes les 0,7 s au plus)."""
        TEXT_MUTED = "#9fb0c2"
        cb = getattr(self, "last_audio_callback", 0)
        fresh = bool(self.audio_live_connected and cb and 0 <= time.monotonic() - cb < 1)
        now = time.monotonic()
        if fresh and now - getattr(self, "_candidate_dashboard_ts", 0) > 0.7:
            self._candidate_dashboard_info = assess_scan_audio(self.audio_ring.copy(), self.audio_fs)
            self._candidate_dashboard_ts = now
        info = getattr(self, "_candidate_dashboard_info", {}) if fresh else {}
        rf = bool(self.radio.port_open and self.radio.handshake_ok and self.radio.s_meter_valid)
        band = info.get("proxy_db")
        # 2.36.0 — verdict en clair (« bruit faible / moyen / fort / gênant »), sur la médiane des 15 dernières secondes
        noise_word, noise_color = "", "#38bdf8"
        key = (round(float(self.radio.actual_freq_khz), 1), getattr(getattr(self, "hybrid_arbiter", None), "active_pipeline", ""))
        hist = self.__dict__.setdefault("_noise_hist", [])
        if key != getattr(self, "_noise_key", None):
            self._noise_key = key
            hist.clear()
        if band is not None and key[1] == "WEFAX":
            if not hist or hist[-1][0] != self._candidate_dashboard_ts:
                hist.append((self._candidate_dashboard_ts, float(band)))
            while now - hist[0][0] > 15.0:
                hist.pop(0)
            vals = sorted(v for _t, v in hist)
            noise_word, noise_color, _effect = noise_verdict(vals[len(vals) // 2], self.radio.s_meter_dbm if rf else None)
        peak = info.get("peak_contrast_db")
        hz = info.get("peak_hz")
        try:
            rel_wf = WeatherReliabilityEstimator.compute_wefax_reliability(self)
            arb = getattr(self, "hybrid_arbiter", None)
            rel_rt = (
                WeatherReliabilityEstimator.compute_rtty_reliability(self.rtty_decoder, arb.rtty_raw_buffer)
                if (hasattr(self, "rtty_decoder") and arb is not None)
                else WeatherReliabilityEstimator._format_grade(10, "Attente")
            )
        except Exception:
            rel_wf = rel_rt = None
        rows = [
            (
                "RF brut",
                min(1, max(0, self.radio.s_meter_raw / 200)) if rf else 0,
                self.radio.s_meter_label if rf else "n/d",
                "#22c55e",
                TEXT_MUTED,
            ),
            (
                "Bande / réf.",
                min(1, max(0, (band + 5) / 25)) if band is not None else 0,
                (f"{band:+.0f} dB · {noise_word}" if noise_word else f"{band:+.1f} dB") if band is not None else "n/d",
                noise_color,
                TEXT_MUTED,
            ),
            (
                "Pic / réf.",
                min(1, max(0, peak / 40)) if peak is not None else 0,
                f"{peak:+.1f} dB · {hz:.0f} Hz" if peak is not None else "n/d",
                "#f59e0b",
                TEXT_MUTED,
            ),
        ]
        # 2.34.0 — une seule ligne de qualité (celle du mode en cours) ; la place libérée montre le test de fading
        rtty = bool(getattr(getattr(self, "hybrid_arbiter", None), "active_pipeline", "WEFAX") == "RTTY")
        for title, rel in ((("Qualité RTTY", rel_rt),) if rtty else (("Qualité WEFAX", rel_wf),)):
            if rel is not None:
                pct = max(0, min(100, int(rel["score_pct"])))
                rows.append(
                    (
                        title,
                        pct / 100.0,
                        f"{pct} % [{rel.get('grade', '')}]",
                        rel.get("bar_color", "#a3e635"),
                        "#fde68a",
                    )
                )
            else:
                rows.append((title, 0, "n/d", "#a3e635", "#fde68a"))
        silence = self.station_silence()
        if silence:  # 2.49.1 — pas d'émission : seul le S-mètre dit quelque chose, le bruit de fond de l'antenne
            word = "station muette" if silence == "muette" else "rien entendu"
            rows = [("RF brut", rows[0][1], f"{rows[0][2]} · bruit de fond" if rf else rows[0][2], *rows[0][3:]),
                    (rows[1][0], 0, word, "#38bdf8", TEXT_MUTED)] + [(r[0], 0, "—", *r[3:]) for r in rows[2:]]
        s = None if silence else self._stability_summary()
        if s is None:
            rows.append(("Stabilité", 0, "—", "#22c55e", TEXT_MUTED))
        else:
            color = "#22c55e" if s["share"] >= 0.6 else ("#f59e0b" if s["share"] >= 0.35 else "#ef4444")
            rows.append(("Stabilité", s["share"], f"{s['share'] * 100:.0f} % · creux {s['low'] * 100:.0f} %", color,
                         TEXT_MUTED))
        return rows

    def _stability_summary(self):
        """Test de fading de la fréquence de cartes écoutée (5 dernières minutes), ou None."""
        arb = getattr(self, "hybrid_arbiter", None)
        if arb is None or arb.active_pipeline != "WEFAX":
            return None
        try:
            return arb.stability.summary(self.radio.active_station_id, None, 300.0)
        except Exception as _exc:
            note_swallowed("app.station_core:stability", _exc)
            return None

    def spectrum_state(self):
        """Spectre BF affiché : mode, fréquences et niveaux (dB), repères [(Hz, libellé, couleur)], titre."""
        arb = getattr(self, "hybrid_arbiter", None)
        is_rtty = bool(arb is not None and arb.active_pipeline == "RTTY")
        info = getattr(self, "last_spectrum_info", {}) or {}
        src = self.audio_device_selection()[:16] if self.audio_live_connected else "SIMU"
        if getattr(self, "aprs_session_active", False):
            # 2.31.2 — veille APRS : repères AFSK 1 200 bauds (Bell 202 : 1 200 Hz « mark », 2 200 Hz « space »)
            mhz = float(getattr(self.radio, "actual_freq_khz", 144800.0)) / 1000.0
            return {
                "rtty": False,
                "freqs": info.get("freqs"),
                "psd_db": info.get("psd_db"),
                "markers": [(1200.0, "1200", "#22c55e"), (2200.0, "2200", "#f59e0b")],
                "badge": "APRS 1200",
                "header": f"SPECTRE BF [APRS {mhz:.3f} MHz FM · AFSK 1200 / 2200 Hz] ({src})",
            }
        if is_rtty and hasattr(self, "rtty_decoder"):
            d = self.rtty_decoder
            f_c, f_s = float(d.center_hz), float(d.shift_hz)
            f_space, f_mark = f_c - 0.5 * f_s, f_c + 0.5 * f_s
            markers = [(f_space, f"{f_space:.0f} S", "#22c55e"), (f_c, "", "#64748b"), (f_mark, f"{f_mark:.0f} M", "#f59e0b")]
            badge = f"RTTY {d.baud:.0f} Bd"
            header = f"SPECTRE BF [RTTY {d.baud:.0f}Bd · {f_space:.0f}S/{f_mark:.0f}M] ({src})"
        else:
            white = float(self.dsp.afc_white_freq_hz)
            markers = [(1500.0, "1500", "#64748b"), (1900.0, "1900", "#64748b"), (white, f"{white:.0f} B", "#f59e0b")]
            badge = "WEFAX 120"
            header = f"SPECTRE BF [WEFAX 120 RPM · 1500N / 2300B] ({src})"
        return {
            "rtty": is_rtty,
            "freqs": info.get("freqs"),
            "psd_db": info.get("psd_db"),
            "markers": markers,
            "badge": badge,
            "header": header,
        }

    # ------------------------------------------------------------------ puces du bandeau (2.15.12)
    SHARPNESS_CYCLE = ("AUTO", "DETAIL", "ROBUSTE")

    def _vfo_options(self):
        """Puces du bandeau : automatismes d'usage courant, un clic les bascule (les autres réglages restent
        dans les menus). NETTETÉ passe AUTO → DÉTAIL → ROBUSTE → AUTO."""
        sharp = self._sharpness_mode()
        return (
            ("AUTO P.AMP/ATT", bool(getattr(self, "auto_rf_loop_active", False)), "auto_rf"),
            ("AUTO GAIN RF", bool(getattr(self, "auto_rf_gain_active", False)), "auto_gain"),
            ("ANTI-QRM", bool(getattr(self, "wefax_bandpass_active", False)), "anti_qrm"),
            ("NETTETÉ " + {"DETAIL": "DÉTAIL"}.get(sharp, sharp), True, "sharpness"),
        )

    def _sharpness_mode(self):
        var = getattr(self, "sharpness_var", None)
        mode = str(var.get()).upper() if var is not None else "AUTO"
        return mode if mode in self.SHARPNESS_CYCLE else "AUTO"

    def _on_vfo_option(self, key):
        if key == "auto_rf":
            self._toggle_auto_rf_loop()
        elif key == "auto_gain":
            self._toggle_auto_rf_gain(save=False)
        elif key == "anti_qrm":
            self._toggle_wefax_bandpass()
        elif key == "sharpness":
            if getattr(self, "sharpness_var", None) is None:
                self.sharpness_var = Option("AUTO")
            cyc = self.SHARPNESS_CYCLE
            self.sharpness_var.set(cyc[(cyc.index(self._sharpness_mode()) + 1) % len(cyc)])
            self._apply_sharpness(save=False)
        else:
            return
        try:
            self.save_preferences()
        except Exception as _exc:
            note_swallowed("app.station_core:1020", _exc)
        self.show_option_states()

    # ------------------------------------------------------------------ zone d'intérêt, réglages, programmes
    def refresh_roi(self):
        """Zone d'intérêt (QTH) recalculée sur la feuille."""
        self._recompute_roi_from_qth()

    def _recompute_roi_from_qth(self):
        ih, iw = self.raw_wefax_img.shape[:2]
        qx, qy = int(iw * self.qth_rel_pos[0]), int(ih * self.qth_rel_pos[1])
        hw = hh = int(iw * self.roi_rel_radius)  # case carrée en pixels (même échelle que le repérage)
        self.weather_roi_box = (max(0, qx - hw), max(0, qy - hh), min(iw - 1, qx + hw), min(ih - 1, qy + hh))

    def _set_chart_agc(self, value, save=True):
        """2.40.0 — AGC du poste pendant les cartes : MID (conseillé) ou FAST. Appliquée tout de suite si le poste est
        joignable ; sur une fréquence de bulletins, elle reste FAST."""
        value = "FAST" if str(value).upper() == "FAST" else "MID"
        if getattr(self, "chart_agc_var", None) is None:  # interface Tk de secours
            self.chart_agc_var = Option("MID")
        self.chart_agc_var.set(value)
        r = self.radio
        r.chart_agc = value
        if save:
            if r.port_open and r.handshake_ok and not self.carrier_scan_active:
                threading.Thread(target=r.apply_agc, daemon=True).start()
            self.log_event(f"🎚️ AGC pendant les cartes : {value}" + (" (conseillé)." if value == "MID" else " (pour comparer)."))
            self.save_preferences()

    def _apply_sharpness(self, save=True):
        from wefax_station.dsp.wefax_demod import WefaxStreamDemodulator

        var = getattr(self, "sharpness_var", None)
        mode = str(var.get()).upper() if var is not None else "AUTO"
        if mode not in ("AUTO", "DETAIL", "ROBUSTE"):
            mode = "AUTO"
        if WefaxStreamDemodulator.SHARPNESS != mode:
            WefaxStreamDemodulator.SHARPNESS = mode
            self.log_event(f"Netteté des cartes : {mode} (prise en compte dès la ligne suivante)")
        if save:
            self.save_preferences()

    def _toggle_wefax_bandpass(self):
        self.wefax_bandpass_active = not bool(getattr(self, "wefax_bandpass_active", False))
        self._apply_wefax_bandpass()

    def _apply_wefax_bandpass(self, save=True):
        from wefax_station.dsp.wefax_demod import WefaxStreamDemodulator

        on = bool(getattr(self, "wefax_bandpass_active", False))
        if WefaxStreamDemodulator.PREFILTER != on:
            WefaxStreamDemodulator.PREFILTER = on
            self.log_event(
                "Filtre anti-QRM : "
                + ("automatique, il ne s'engage que si une station voisine déborde sur la carte" if on else "jamais utilisé")
            )
        self.show_option_states()
        if save:
            self.save_preferences()

    def _apply_winlink_copy(self, save=True):
        var = getattr(self, "winlink_copy_var", None)
        mode = str(var.get()).upper() if var is not None else "OFF"
        if mode not in ("OFF", "FULL", "1200"):
            mode = "OFF"
            if var is not None:
                var.set(mode)
        if save:
            labels = {"OFF": "désactivée", "FULL": "pleine largeur", "1200": "réduite à 1200 px"}
            self.log_event(f"Copie compacte Winlink des cartes : {labels[mode]} (dossier cartes/winlink)")
            self.save_preferences()

    def _reload_schedules(self):
        try:
            value = json.loads(self.schedule_path.read_text(encoding="utf-8"))
            candidate = value.get("stations", {})
            for slots in candidate.values():
                for h, m, code, desc in slots:
                    if not (0 <= int(h) <= 23 and 0 <= int(m) <= 59):
                        raise ValueError("Horaire invalide")
            # 2.9.0 — programme DWD intégré prioritaire sur une copie locale d'une autre révision
            rev = value.get("schedule_rev")
            candidate = merge_saved_schedules(candidate, rev)
            if rev != SCHEDULE_REV:
                value["stations"], value["schedule_rev"] = candidate, SCHEDULE_REV
                try:
                    from wefax_station.storage.atomic import atomic_json

                    atomic_json(self.schedule_path, value)
                except Exception as _exc:
                    note_swallowed("app.station_core:1095", _exc)
                if not getattr(self, "_schedule_rev_logged", False):
                    self._schedule_rev_logged = True
                    self.log_event(
                        "🗓️ Programmes des cartes DWD et Northwood remplacés par les programmes publiés (NOAA, "
                        "information du 24/07/2024 pour le DWD, du 05/01/2022 pour Northwood) ; les anciennes "
                        "tables locales ne correspondaient pas aux émissions."
                    )
            self.schedule_data = candidate
            self.refresh_programme_view()
        except Exception as exc:
            self.log_event("Programme local non recharge : " + repr(exc))

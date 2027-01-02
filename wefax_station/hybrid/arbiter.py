"""Arbitre de mode WEFAX / RTTY (bascules planifiées, protection anti-scission)."""

from wefax_station.core.errors import note_swallowed
import re
import json
import threading
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
import numpy as np
from wefax_station.core.reception_history import is_derived_chart
from wefax_station.core.stations import (
    RTTY_WEATHER_STATIONS,
    WEFAX_STATIONS,
    get_wefax_station_by_freq,
    is_rtty_frequency,
    is_wefax_frequency,
)
from wefax_station.dsp.scan_diagnostics import assess_scan_audio
from wefax_station.weather.plain_language import (
    DEFAULT_QTH,
    LEVELS,
    clean_raw,
    interpret,
    parse_area_forecasts,
    plain_report,
    reception_in_progress,
)
from wefax_station.weather.marine_translate import synopsis_paragraphs
from wefax_station.weather.rtty_parse import parse_point_forecasts
from wefax_station.weather import dossier as weather_dossier
from wefax_station.weather.rtty_repair import readability_summary
from wefax_station.hybrid.frequency_choice import FrequencyChoiceMixin
from wefax_station.hybrid.planner import ScheduleSyncAndPlanner
from wefax_station.hybrid.scheduler import (
    CATEGORIES,
    DEFAULT_INTEREST,
    DEFAULT_PROGRAMS,
    PROGRAM_STATIONS,
    PropagationTable,
    Decision,
    ReceptionScheduler,
    ScheduleState,
    has_bulletin_content,
    service_ratio,
    strip_service,
)
from wefax_station.rtty.decoder import RTTYITA2Decoder
from wefax_station.rtty.segmenter import BulletinSegmenter, find_marker, marker_received
from wefax_station.rtty.translator import OfflineWeatherTranslator
from wefax_station.storage.portable import PortableWorkspaceManager
from wefax_station.version import SOFTWARE_BRAND, SOFTWARE_VERSION
from wefax_station.weather.reliability import WeatherReliabilityEstimator


def rtty_items_for_hint(scheduler):
    from wefax_station.hybrid.scheduler import ReceptionScheduler

    probe = ReceptionScheduler(programs=(1, 2), categories=("MED", "AVIS", "NAVTEX"))
    return probe.next_items(datetime.now(timezone.utc), n=6)


class HybridModeArbiter(FrequencyChoiceMixin):
    MODES = ("HYBRIDE", "WEFAX", "BULLETINS", "MANUEL", "RELECTURE")
    ACTIVITIES = (
        "ATTENTE",
        "SURVEILLANCE",
        "ACQUISITION",
        "RECEPTION_WEFAX",
        "RECEPTION_RTTY",
        "SCAN",
        "TRANSITION",
        "DEGRADE",
        "ERREUR",
        "APRS",  # 2.30.0 — veille APRS en VHF
    )

    def __init__(
        self,
        app,
        workspace: PortableWorkspaceManager,
        rtty_decoder: RTTYITA2Decoder,
        translator: OfflineWeatherTranslator,
        planner: ScheduleSyncAndPlanner,
    ):
        self.app = app
        self.workspace = workspace
        self.rtty = rtty_decoder
        self.translator = translator
        self.planner = planner

        self.requested_mode = "HYBRIDE"
        self.current_activity = "SURVEILLANCE"
        self.manual_hold = False
        self.manual_since = None  # 2.21.3 — début du mode MANUEL / de la pause (retour HYBRIDE après 60 min)
        self.operator_choice = None  # 2.11.1 — choix opérateur (bouton « Stations »), distinct de manual_hold
        self.active_pipeline = "WEFAX"
        self.return_margin_sec = 120
        self.rtty_prescan_sec = 90
        is_day = 7 <= datetime.now(timezone.utc).hour <= 17
        self.wefax_return_freq_khz = 13882.5 if is_day else 7880.0
        self.wefax_return_station = "DDK6" if is_day else "DDK3"
        self.active_rtty_station = RTTY_WEATHER_STATIONS[2]
        self.rtty_scan_active = False
        self.deliberate_wefax_scan_authorized = False
        self.rtty_snr_map = {s["id"]: "Non mesuré" for s in RTTY_WEATHER_STATIONS}
        self.wefax_quality_map = {}
        self.last_transition_mono = time.monotonic()
        self.last_wefax_prescan_slot = None
        self.last_rtty_prescan_slot = None
        self.wefax_guard_until_mono = 0.0
        self.scan_started_mono = 0.0
        self.rtty_raw_buffer = ""
        # 2.8.5 — bulletin EN COURS (depuis le dernier NNNN). rtty_raw_buffer reste le texte complet de la
        # session, affiché et analysé ; les fichiers, eux, sont découpés bulletin par bulletin.
        self.rtty_segment = ""
        self.last_archived_rtty_summary = "Aucun bulletin RTTY complet reçu dans cette session."
        self.rtty_last_logged_len = 0
        self.rtty_session_start_utc = None
        # ----- ordonnancement 2.8 (voir hybrid/scheduler.py)
        cfg = self.workspace.root_dir / "configuration"
        self.prop = PropagationTable(path=cfg / "propagation.json").load()
        self.plan_path = cfg / "plan_reception.json"
        self.plan = self._load_plan()
        self.scheduler = ReceptionScheduler(
            programs=self.plan["programs"],
            categories=self.plan["categories"],
            rtty_enabled=self.plan["rtty_enabled"],
        )
        self.current_item = None
        self.done_items = set()
        # 2.9.0 — bulletins reçus en entier (libellé → heure), pour la règle « carte prioritaire »
        self.received_path = cfg / "bulletins_recus.json"
        self.received_bulletins = self._load_received()
        # 2.9.2 — stations NAVTEX / RTTY optionnelles, mises en sommeil après plusieurs créneaux muets
        from wefax_station.hybrid.text_station_health import TextStationHealth

        self.text_health = TextStationHealth(cfg / "stations_texte.json")
        self.scheduler.station_filter = self.text_health.allows
        # 2.9.3 — programme observé (créneaux reçus / muets), sans réseau
        from wefax_station.hybrid.observed_programme import ObservedProgramme

        self.observed = ObservedProgramme(cfg / "programme_observe.json")
        from wefax_station.hybrid.received_charts import ReceivedCharts

        self.received_charts = ReceivedCharts(lambda now: weather_dossier.day_dirs_for(self.workspace, now))
        self.veille_active = False
        self.startup_survey_pending = True
        self.last_chart_mono = time.monotonic()
        self._reset_rtty_tracking()
        self.last_decision = "Démarrage"

    RECEIVED_KEEP_S = 12 * 3600

    def _load_received(self):
        try:
            data = json.loads(Path(self.received_path).read_text(encoding="utf-8"))
            return {str(k): float(v) for k, v in data.get("bulletins", {}).items()}
        except Exception:
            return {}

    def mark_bulletin_received(self, label, when=None):
        when = time.time() if when is None else when
        self.received_bulletins[str(label)] = when
        cutoff = when - 2 * self.RECEIVED_KEEP_S
        self.received_bulletins = {k: v for k, v in self.received_bulletins.items() if v >= cutoff}
        try:
            from wefax_station.storage.atomic import atomic_json

            atomic_json(self.received_path, {"schema": "bulletins-recus-1", "bulletins": self.received_bulletins})
        except Exception as _exc:
            note_swallowed("hybrid.arbiter:165", _exc)

    def received_recent_labels(self, now=None):
        now = time.time() if now is None else now
        return tuple(k for k, v in self.received_bulletins.items() if now - v <= self.RECEIVED_KEEP_S)

    def disarm_base_periodic_scan_timers(self):
        """
        Empêche les timers internes du socle (`part08/part09`) de lancer un
        « Debut scan integral ; reception image suspendue » au milieu d'une carte WEFAX !
        """
        now_m = time.monotonic()
        now_t = time.time()
        for attr_m in (
            "last_periodic_scan_ts",
            "last_scan_request",
            "last_sync_ts",
            "last_wefax_activity_ts",
            "last_valid_signal_ts",
            "scan_cooldown_until",
        ):
            if hasattr(self.app, attr_m):
                val = getattr(self.app, attr_m)
                if isinstance(val, (int, float)):
                    setattr(self.app, attr_m, now_t if val > 1e8 else now_m)

    # ------------------------------------------------------------------ lecture en clair
    def zone_label(self):
        z = getattr(self.app, "zone_var", None)
        txt = (z.get() if z is not None else "") or ""
        if not txt and hasattr(self.app, "adrasec_sector"):  # 2.29.0 — secteur délimité : son nom
            try:
                s = self.app.adrasec_sector()
                txt = s.label() if s is not None else ""
            except Exception:
                txt = ""
        return txt or "votre secteur"

    def _qth_zone(self):
        zone = self.app.analysis_zone() if hasattr(self.app, "analysis_zone") else None
        if zone is not None:
            # 2.29.0 — secteur délimité : les distances se comptent jusqu'à son bord (weather/sectors.py)
            qth = zone.get("sector") or (zone["lat"], zone["lon"])
            return qth, int(zone["radius"]), zone["label"], zone
        try:
            qth = tuple(float(v) for v in self.plan.get("qth", DEFAULT_QTH))
        except (TypeError, ValueError):
            qth = DEFAULT_QTH
        return qth, int(self.plan.get("radius_km", 500)), self.zone_label(), None

    def position_known(self, zone=None):
        """2.22.1 — Vrai si l'on sait où est la station (case repérée sur la carte ou position saisie).

        zone : un résultat de _qth_zone() (tuple) ; sinon la zone courante."""
        z = zone if zone is not None else self._qth_zone()
        d = z[3] if isinstance(z, tuple) and len(z) > 3 else None
        if isinstance(d, dict) and "set" in d:
            return bool(d["set"])
        return bool(self.plan.get("qth_set"))

    def _next_hint(self):
        useful = [x for x in rtty_items_for_hint(self.scheduler) if x.category in ("MED", "AVIS", "NAVTEX")][:3]
        return ("Prochains bulletins utiles : " + " · ".join(x.describe() for x in useful)) if useful else ""

    def interpret_text(self, text, source="", live=False, dossier=None):
        """(texte en clair, synthèse) pour un bulletin RTTY / NAVTEX reçu, ou pour un dossier de bulletins."""
        qth, radius, label, zone = self._qth_zone()
        known = self.position_known((qth, radius, label, zone))
        if not known:  # 2.22.1 — rien n'est « proche » d'une position inconnue
            radius = 0
        if dossier is not None:
            points = dossier["points"]
            areas = parse_area_forecasts(dossier["areas_text"])
            # 2.11.0 — plusieurs candidats, du plus récent au plus ancien : le rapport garde le premier
            # paragraphe lisible (le plus récent était souvent un flux brouillé à 47 %)
            syn = []
            for d in reversed(dossier["used"]):
                syn += synopsis_paragraphs(d["body"])
                if len(syn) >= 4:
                    break
            unreadable = dossier["unreadable"]
            sources = weather_dossier.sources_lines(dossier)
            in_prog = False
            from wefax_station.weather.synop import report_lines as _obs_lines

            observations = _obs_lines(dossier.get("observations", []), qth, radius) if known else None
            extra = list(dossier.get("extra_sections", []))
        else:
            from wefax_station.weather.rtty_repair import repair_bulletin

            repaired, rep = repair_bulletin(text)
            points = parse_point_forecasts(repaired, repaired=True)
            areas = parse_area_forecasts(text)
            syn = synopsis_paragraphs(text)
            unreadable = {
                n: {"time": None, "station": source.split()[0] if source else ""}
                for n, v in rep.get("points", {}).items()
                if v["ok"] == 0
            }
            sources = None
            in_prog = live and reception_in_progress(text)
            from wefax_station.weather.synop import parse_observations, report_lines as _obs_lines

            observations = _obs_lines(parse_observations(text), qth, radius, max_age_h=24) if known else None
            extra = []
        it = interpret(points, areas, qth=qth, radius_km=radius)
        if not known:
            from wefax_station.weather.position import UNSET_TEXT

            it["far"] = []  # distances comptées depuis un point qui n'est pas le vôtre : sans objet
            L = ["⚠ " + UNSET_TEXT, ""]
            if syn:
                L += ["SITUATION GÉNÉRALE ANNONCÉE PAR LE BULLETIN (traduction)"] + ["   " + p for p in syn] + [""]
            L.append(f"{len(points)} prévision(s) par points et {len(areas)} zone(s) lues dans le bulletin : "
                     "elles seront rapportées à votre secteur dès que la position sera indiquée.")
            if sources:
                L += ["", f"BULLETINS UTILISÉS ({len(sources)})"] + list(sources)
            return "\n".join(L), it
        if isinstance(syn, list) and len(syn) > 1:
            # 2.11.0 — la situation générale qui parle du secteur de l'opérateur d'abord
            keys = {x["where"].lower() for x in it["near"]} | {"méditerranée"}
            syn = sorted(syn, key=lambda p: -sum(k.split(" (")[0] in p.lower() for k in keys))
        hint = "" if it["near"] else self._next_hint()
        report = plain_report(
            it,
            label,
            source,
            in_progress=in_prog,
            synopsis=syn,
            unreadable=unreadable,
            sources=sources,
            qth=qth,
            next_hint=hint,
            observations=observations,
            extra_sections=extra,
        )
        if zone is not None:
            report += f"\nZone d'analyse : {zone['source']}."
        return report, it

    def build_dossier(self, include_live=True):
        live = None
        if include_live and self.active_pipeline == "RTTY" and len(self.rtty_segment.strip()) >= 45:
            live = self.rtty_segment
        dos = weather_dossier.collect(
            weather_dossier.day_dirs_for(self.workspace),
            live_text=live,
            live_source=self.active_rtty_station,
        )
        # 2.8.7 — prévision numérique GRIB reçue par Winlink (moins de 36 h)
        if hasattr(self.app, "winlink_grib_section"):
            try:
                z = self._qth_zone()
                qth, radius, _label, _zone = z
                sec = self.app.winlink_grib_section(qth, radius) if self.position_known(z) else None
            except Exception:
                sec = None
            if sec and sec[1]:
                dos["extra_sections"] = [(sec[0], sec[1])]
                if sec[2]:
                    dos["extra_sources"] = [sec[2]]
        return dos

    # ------------------------------------------------------------------ 2.10.0 : situation et 3-6 h
    def operator_observation(self):
        """Formulaire « Observations locales » (Réglages › Opérateur), tel que saisi (service de l'interface)."""
        form = getattr(self.app, "operator_observation_form", None)
        obs = form() if form is not None else {}
        # 2.29.0 — relevé de la station météo de l'opérateur, s'il est plus récent que la saisie : il remplace
        # pression, tendance, vent ; l'état de la mer (non mesuré) reste celui saisi
        try:
            ws = self.app.weather_station() if hasattr(self.app, "weather_station") else None
            auto = ws.as_observation() if ws is not None else {}
        except Exception:
            auto = {}
        if not auto:
            return obs
        from wefax_station.weather.nowcast import parse_operator_obs

        t_form = (parse_operator_obs(obs) or {}).get("time") if obs else None
        t_auto = parse_operator_obs(auto).get("time")
        if t_form is not None and t_auto is not None and t_form > t_auto:
            return obs
        merged = dict(obs or {})
        merged.update(auto)
        return merged

    def recent_charts(self, hours=12, now=None):
        import json as _json

        now = now or datetime.now(timezone.utc)
        out = []
        for d in weather_dossier.day_dirs_for(self.workspace, now):
            for f in sorted((Path(d) / "cartes").glob("2*_*.json")):
                if is_derived_chart(f):
                    continue
                try:
                    j = _json.loads(f.read_text(encoding="utf-8"))
                    t = datetime.fromisoformat(j.get("utc_reception_fin"))
                except Exception:
                    continue
                if (now - t).total_seconds() <= hours * 3600:
                    out.append(
                        {
                            "time": t,
                            "station": j.get("station", "?"),
                            "label": j.get("programme") or j.get("programme_code") or "",
                            "rel": j.get("pixels_fiables_pct"),
                            "lis": j.get("lisibilite_pct"),  # 2.29.0 — indice de lisibilité
                            "file": f.name,
                        }
                    )
        return out

    def nowcast_inputs(self):
        """Ce qui doit être lu dans le fil de l'interface (variables Tk) : zone, observation, dossier."""
        zone = self._qth_zone()
        # 2.22.0 — le nom du secteur et l'indicatif (variables de l'interface) sont lus ici, jamais depuis le fil
        # de calcul : Tkinter n'accepte d'appels que depuis son propre fil
        try:
            self.outlook_ledger(self.workspace.operator_tag())
        except Exception as _exc:
            note_swallowed("hybrid.arbiter:380", _exc)
        return {"zone": zone, "operator": self.operator_observation(), "dossier": self.build_dossier(),
                "place": self._place_name(zone[2])}

    def compute_nowcast(self, dossier=None, now=None, operator=None, zone=None):
        """Situation actuelle et prévision 3 à 6 h sur le secteur de l'opérateur (weather/nowcast.py).

        Appelée sans argument depuis l'interface ; depuis un fil de travail, lui passer nowcast_inputs()."""
        from wefax_station.weather import nowcast as _nc
        from wefax_station.weather.marine_wording import readable as _readable
        from wefax_station.weather.rtty_parse import gale_warnings_near as _gales

        now = now or datetime.now(timezone.utc)
        dossier = dossier if dossier is not None else self.build_dossier()
        zone = zone if zone is not None else self._qth_zone()
        qth, radius, label, _zone = zone
        operator = operator if operator is not None else self.operator_observation()
        if not self.position_known(zone):  # 2.22.1 — pas de secteur sans position
            nc = _nc.build_nowcast(now=now, qth=qth, radius_km=radius, zone_label="position non renseignée",
                                   operator=operator, charts=self.recent_charts(now=now))
            nc["no_position"] = True
            nc["level"] = None
            return nc
        rows, received = (None, None)
        if hasattr(self.app, "winlink_grib_rows"):
            try:
                rows, received = self.app.winlink_grib_rows(qth, radius, now=now)
            except Exception:
                rows, received = None, None
        gales = []
        for d in dossier.get("used", []):
            if (now - d["time"]).total_seconds() <= 12 * 3600:
                # débris de réception remplacés ici : plus loin, les noms de points (« GOLFE DU LION ») sont aussi en majuscules
                gales += [_readable(g) for g in _gales(d["body"], qth, radius, translate=True, now=now, days=1)[0]]  # 2.20.4 — secteur seulement
        return _nc.build_nowcast(
            now=now,
            qth=qth,
            radius_km=radius,
            zone_label=label,
            points=dossier.get("points", []),
            areas=parse_area_forecasts(dossier.get("areas_text", "")),
            observations=dossier.get("observations", []),
            grib_rows=rows,
            grib_received=received,
            operator=operator,
            charts=self.recent_charts(now=now),
            text_docs=dossier.get("used", []),
            gale_texts=gales[:4],
        )

    # ------------------------------------------------------------------ 2.22.0 : frise 0 → 12 h et carnet
    def outlook_ledger(self, tag=None):
        """Carnet de vérification des prévisions (un par opérateur, dans son dossier de profil).

        Créé dans le fil de l'interface (nowcast_inputs) : le nom du dossier dépend de l'indicatif, une variable
        de l'interface qu'un fil de calcul ne doit pas lire."""
        import threading as _th

        from wefax_station.weather.outlook import ForecastLedger

        if getattr(self, "_ledger_lock", None) is None:
            self._ledger_lock = _th.Lock()
        led = getattr(self, "_ledger", None)
        if led is None or (tag is not None and tag != getattr(self, "_ledger_tag", None)):
            try:
                tag = tag if tag is not None else self.workspace.operator_tag()
                path = Path(self.workspace.profile_dir(tag)) / "suivi_previsions.json"
            except Exception:
                path = None
            self._ledger = ForecastLedger(path)
            self._ledger_tag = tag
        return self._ledger

    def _place_name(self, fallback=""):
        """Nom court du secteur pour le message de secours : « Secteur / commune » de l'opérateur, sinon la zone."""
        zv = getattr(self.app, "zone_var", None)
        try:
            z = zv.get().strip() if zv is not None else ""
        except Exception:
            z = ""
        return z or fallback

    def compute_outlook(self, dossier=None, now=None, operator=None, zone=None, record=False, place=None):
        """Le temps sur le secteur de maintenant à +12 h (weather/outlook.py).

        record=True (tâche périodique) : contrôle d'abord les prévisions arrivées à échéance, puis garde la
        nouvelle frise dans le carnet. Appelable hors du fil de l'interface avec nowcast_inputs()."""
        from wefax_station.weather import nowcast as _nc
        from wefax_station.weather import outlook as _ol

        now = now or datetime.now(timezone.utc)
        dossier = dossier if dossier is not None else self.build_dossier()
        zone = zone if zone is not None else self._qth_zone()
        qth, radius, label, _zone = zone
        if not self.position_known(zone):  # 2.22.1 — ni frise, ni carnet tant que la position n'est pas indiquée
            ol = _ol.build_outlook(now=now, qth=None, place=place or "")
            self.last_outlook = ol
            return ol
        op = operator if operator is not None else self.operator_observation()
        if op and "Date UTC" in op:
            op = _nc.parse_operator_obs(op, now)
        ledger = self.outlook_ledger()
        points = dossier.get("points", [])
        obs = dossier.get("observations", [])
        with self._ledger_lock:
            if record:
                ledger.verify(now, qth, observations=obs, operator=op or {}, points=points)
            ol = _ol.build_outlook(now=now, qth=qth, points=points, observations=obs, operator=op or {},
                                   ledger=ledger, radius_km=max(150, min(int(radius), 400)),
                                   place=place if place is not None else self._place_name(label))
            if record:
                ledger.record(ol)
                ledger.save()
        self.last_outlook = ol
        return ol

    def generate_adrasec_orsec_report_1click(self) -> Path:
        """Rapport ADRASEC lisible par tous : d'abord ce qu'il faut retenir, la technique à la fin."""
        now_utc = datetime.now(timezone.utc)
        adrasec = bool(self.app.is_adrasec()) if hasattr(self.app, "is_adrasec") else True
        rel_wf = WeatherReliabilityEstimator.compute_wefax_reliability(self.app)
        rel_rt = WeatherReliabilityEstimator.compute_rtty_reliability(self.rtty, self.rtty_raw_buffer)
        op_call = self.workspace.operator_tag()
        # 2.8.6 — synthèse sur le DOSSIER des bulletins des dernières 30 h (plus seulement le dernier message
        # reçu, qui était une synop vide le 17/11 à 07:05) ; source = station réellement reçue.
        dossier = self.build_dossier()
        if dossier["used"]:
            plain, it = self.interpret_text("", dossier=dossier)
            last_fc = dossier["used"][-1]
            rep = last_fc.get("repair") or {}
            text_quality = readability_summary(rep) or "bulletin sans tableau de prévision"
        else:
            plain, it = ("Aucun bulletin de prévision reçu depuis 30 h (seulement des messages sans prévision).", None)
            text_quality = "aucun bulletin exploitable"
        last_chart = self.latest_archived_chart() or getattr(self.app, "last_saved_path", None)

        def grade_words(rel):
            return {
                "A": "excellente : le texte reçu est fiable",
                "B": "bonne : quelques caractères peuvent manquer",
                "C": "moyenne : vérifier les chiffres importants",
            }.get(rel["grade"], "faible : informations à confirmer par une autre source")

        from wefax_station.weather.essential import DETAIL, collect as essential_lines

        bar = "=" * 78
        nowcast_block = self._nowcast_block(dossier)
        # 2.38.0 — prévision à terre par l'IA embarquée (app/local_ai.py)
        local_block = self.app.local_forecast_block(dossier) if hasattr(self.app, "local_forecast_block") else []
        local_block = [*local_block, ""] if local_block else []
        extra = self._adrasec_sections(dossier, it, now_utc) if adrasec else {}
        L = [
            bar,
            (
                f"BULLETIN MÉTÉO — CELLULE ORSEC / ADRASEC — {self.zone_label()}"
                if adrasec
                else f"BULLETIN MÉTÉO MARINE — {self.zone_label()}"
            ),
            f"Établi le {now_utc:%d/%m/%Y à %H:%M} UTC par {op_call}",
            bar,
            "",
            # 2.51.0 — dix lignes qui suffisent ; la suite est là pour qui veut vérifier
            *essential_lines(self, self.app, dossier if dossier["used"] else None, it, now_utc),
            "",
            "Calculé par la station d'après ses réceptions. Pas un avis officiel (Météo-France, CROSS).",
            "",
            bar,
            DETAIL,
            "",
            *extra.get("vigilance", []),
            *extra.get("horizons", []),
            *extra.get("land", []),
            *extra.get("sectors", []),
            "EN MER — bulletins marins reçus par radio" if adrasec else "",
            plain.replace(" EN BREF — ", " SUR TOUTE LA PÉRIODE REÇUE — "),
            "",
            *nowcast_block,
            *local_block,
            "-" * 78,
            "CARTES MÉTÉO REÇUES (fac-similé radio)",
            (
                f"Dernière carte : {Path(last_chart).name} (à consulter : situation générale, dépressions, fronts)."
                if last_chart
                else f"Aucune carte archivée depuis 12 h (écoute sur {self.wefax_return_station})."
            ),
            "",
            "QUALITÉ DE LA RÉCEPTION",
            f"Bulletin texte le plus récent : {text_quality}",
            f"Cartes : {self._charts_quality_line()}",
            (
                f"Messages écartés (sans prévision) : {len(dossier['skipped'])} "
                f"({', '.join(sorted({w for _d, w in dossier['skipped']}))})."
                if dossier["skipped"]
                else ""
            ),
            "",
            "-" * 78,
            # 2.11.0 — plus d'annexe de 3 000 caractères (souvent un avis NAVTEX brouillé sans rapport) :
            # les textes originaux et leur traduction restent dans le dossier du jour.
            "Textes originaux et traductions : dossier « bulletins » du jour (Archives).",
            "",
            f"Détail technique : WEFAX [{rel_wf['detail']}] | RTTY [{rel_rt['detail']}] | "
            f"{SOFTWARE_BRAND} v{SOFTWARE_VERSION}",
            bar,
        ]
        report_text = "\n".join(L)
        day_dir = self.workspace.reception_day_dir(now_utc)
        from wefax_station.storage import layout as _layout

        out_dir = _layout.my_bulletins_dir(day_dir)  # 2.11.0 — « mes_bulletins »
        out_dir.mkdir(parents=True, exist_ok=True)
        kind = "ADRASEC" if adrasec else "METEO"
        out_path = out_dir / f"BULLETIN_{kind}_{op_call}_{now_utc.strftime('%Y%m%d_%H%M%SZ')}.txt"
        out_path.write_text(report_text, encoding="utf-8")
        if adrasec:
            try:
                self.last_winlink_message = self.write_winlink_message(out_path, report_text, last_chart)
            except Exception as exc:
                self.app.log_event(f"📮 Message Winlink non préparé : {exc!r}")
        self.app.show_weather_report(report_text)
        lvl = None
        if it and it["near"]:  # 2.31.0 — même niveau que « EN BREF » (côte du secteur d'abord)
            from wefax_station.weather.adrasec import reference_items
            from wefax_station.weather.plain_language import worst_level as _worst

            lvl = _worst([x["level"] for x in reference_items(it)[0]])
        self.app.log_event(
            f"📋 [{'RAPPORT ADRASEC' if adrasec else 'RAPPORT MÉTÉO'}] {out_path.name} — "
            + (f"{LEVELS[lvl][0]} {LEVELS[lvl][1]}" if lvl else "bulletin hors secteur")
        )
        return out_path

    def latest_archived_chart(self, hours=12, now=None):
        """2.31.0 — dernière carte complète archivée (jour UTC et veille), meilleure version : fusion, puis seconde
        passe, puis première passe. Avant, le bulletin ne voyait que les cartes de la session en cours : « Pas de
        carte archivée dans cette session » le 19/12 à 14:01, juste après un redémarrage, avec 9 cartes en 12 h."""
        now = now or datetime.now(timezone.utc)
        best = None
        for d in weather_dossier.day_dirs_for(self.workspace, now):
            for f in (Path(d) / "cartes").glob("2*_carte.png"):
                stem = f.name[: -len("_carte.png")]
                base = stem.replace("_fusion", "").replace("_2e_passe", "")
                try:
                    t = datetime.strptime(base[:15], "%Y%m%d_%H%M%S").replace(tzinfo=timezone.utc)
                except ValueError:
                    continue
                if not -300 <= (now - t).total_seconds() <= hours * 3600:
                    continue  # trop ancienne, ou postérieure à l'heure demandée
                rank = 2 if stem.endswith("_fusion") else (1 if stem.endswith("_2e_passe") else 0)
                key = (t, rank)
                if best is None or key > best[0]:
                    best = (key, f)
        return str(best[1]) if best else None

    def _adrasec_sections(self, dossier, it, now):
        """2.29.0 — rubriques ADRASEC (weather/adrasec.py) ; jamais d'exception (le rapport doit sortir)."""
        from wefax_station.weather import adrasec as ad

        out = {}
        try:
            vig = self.app.operator_vigilance() if hasattr(self.app, "operator_vigilance") else {}
            out["vigilance"] = ad.vigilance_lines(vig)
        except Exception as exc:
            out["vigilance"] = [f"(vigilance non lue : {exc!r})", ""]
        try:
            out["horizons"] = ad.horizon_lines(it, getattr(self, "last_nowcast", None), now)
        except Exception as exc:
            out["horizons"] = [f"(synthèse par échéance indisponible : {exc!r})", ""]
        qth, radius, _label, zone = self._qth_zone()
        try:
            ws = self.app.weather_station() if hasattr(self.app, "weather_station") else None
            rows = None
            if hasattr(self.app, "winlink_grib_rows"):
                rows, _rec = self.app.winlink_grib_rows(tuple(qth), max(radius, 100), now=now)
            out["land"] = ad.land_lines(ws.summary_line() if ws is not None else "", self.operator_observation(),
                                        rows, getattr(self.app, "aprs_report_lines", lambda: [])(), now=now)
        except Exception as exc:
            out["land"] = [f"(rubrique « à terre » indisponible : {exc!r})", ""]
        try:
            from wefax_station.weather.sectors import sectors_by_part

            parts = sectors_by_part(self.plan.get("secteurs") or [])
            if len(parts) > 1 and dossier is not None and dossier.get("used"):
                points = dossier["points"]
                areas = parse_area_forecasts(dossier["areas_text"])
                out["sectors"] = ad.sector_lines(points, areas, parts, int(self.plan.get("marge_km", 50)))
        except Exception as exc:
            out["sectors"] = [f"(lignes par secteur indisponibles : {exc!r})", ""]
        return out

    def write_winlink_message(self, report_path, report_text, chart_path=None):
        """2.29.0 — message Winlink prêt : texte court + carte compacte (< 12 ko en HF, < 30 ko en VHF ; 2.31.2).

        Fichiers dans « mes_bulletins/winlink » du jour. Rien n'est envoyé : l'opérateur joint ces fichiers dans
        Winlink Express (ou les met dans la boîte d'envoi de Pat), puis se connecte comme d'habitude."""
        from wefax_station.core.winlink_attach import compact_attachment
        from wefax_station.weather import adrasec as ad

        out_dir = Path(report_path).parent / "winlink"
        out_dir.mkdir(parents=True, exist_ok=True)
        stem = Path(report_path).stem
        body = ad.message_body(report_text)
        lvl = None
        try:
            lvl = (self.last_nowcast or {}).get("level")
        except Exception:
            lvl = None
        subject = f"METEO {self.zone_label()} {datetime.now(timezone.utc):%d/%m %H%M}Z" + (f" {lvl}" if lvl else "")
        txt_path = out_dir / f"{stem}_message.txt"
        txt_path.write_text(f"Objet : {subject}\n\n{body}\n", encoding="utf-8")
        att = {}
        if chart_path and Path(chart_path).is_file():
            for kind, limit in (("HF", ad.HF_ATTACH_MAX), ("VHF", ad.VHF_ATTACH_MAX)):
                dst = out_dir / f"{stem}_carte_{kind.lower()}.png"
                att[kind] = compact_attachment(chart_path, dst, limit)
        size = len(body.encode("utf-8"))
        hf, vhf = ad.transfer_estimate(size + (att.get("HF") or 0))
        _hf2, vhf2 = ad.transfer_estimate(size + (att.get("VHF") or 0))
        msg = {"subject": subject, "body": body, "text_file": str(txt_path), "bytes": size,
               "attachments": {k: str(out_dir / f"{stem}_carte_{k.lower()}.png") for k, v in att.items() if v},
               "attach_bytes": att, "minutes_hf": hf, "minutes_vhf": vhf2}
        self.app.log_event(
            f"📮 Message Winlink prêt ({txt_path.name}, {size / 1024:.1f} ko de texte"
            + (f" + carte {att['HF'] / 1024:.0f} ko : ≈ {hf:.0f} min en HF" if att.get("HF") else f" : ≈ {hf:.0f} min en HF")
            + (f" ; version VHF avec carte {att['VHF'] / 1024:.0f} ko : ≈ {vhf2:.0f} min" if att.get("VHF") else "")
            + ")."
        )
        return msg

    def _nowcast_block(self, dossier=None):
        from wefax_station.weather.nowcast import nowcast_lines

        try:
            nc = self.compute_nowcast(dossier)
            self.last_nowcast = nc
            return ["=" * 78, *nowcast_lines(nc), ""]
        except Exception as exc:  # le rapport doit sortir même si ce bloc échoue
            return ["(Situation et prévision 3-6 h indisponibles : " + repr(exc) + ")", ""]

    def _charts_quality_line(self):
        """Cartes archivées des 12 dernières heures, qualité = pixels fiables (indicateur unique)."""
        import json as _json
        from datetime import timedelta as _td

        now = datetime.now(timezone.utc)
        rows = []
        for d in weather_dossier.day_dirs_for(self.workspace, now):
            for f in sorted((Path(d) / "cartes").glob("2*_*.json")):
                if is_derived_chart(f):
                    continue
                try:
                    j = _json.loads(f.read_text(encoding="utf-8"))
                    t = datetime.fromisoformat(j.get("utc_reception_fin"))
                except Exception:
                    continue
                if t >= now - _td(hours=12):
                    rows.append((t, j.get("station", "?"), j.get("lines", 0), j.get("pixels_fiables_pct")))
        if not rows:
            return f"aucune carte archivée depuis 12 h (écoute sur {self.wefax_return_station})."
        good = [r for r in rows if (r[3] or 0) >= 50 and r[2] >= 900]
        last = rows[-1]
        return (
            f"{len(rows)} carte(s) en 12 h, {len(good)} complète(s) et lisible(s) ; dernière à "
            f"{last[0]:%H:%M} UTC ({last[1]}, {last[2]} lignes"
            + (f", {last[3]:.0f} % de pixels fiables" if last[3] is not None else "")
            + ")."
        )

    def remember_wefax_station_if_valid(self):
        cur_f = float(getattr(self.app.radio, "actual_freq_khz", 7880.0))
        st_wf = get_wefax_station_by_freq(cur_f)
        if st_wf is not None:
            self.wefax_return_freq_khz = float(st_wf["freq"])
            self.wefax_return_station = str(st_wf["id"])

    def is_wefax_signal_actively_present(self) -> bool:
        if self.active_pipeline != "WEFAX":
            return False
        cur_f = float(getattr(self.app.radio, "actual_freq_khz", 0.0))
        if not is_wefax_frequency(cur_f):
            return False
        if getattr(self.app, "waiting_after_stop", False):
            return False
        lines = int(getattr(self.app, "rx_current_line", 0))
        if lines >= 3:
            self.wefax_guard_until_mono = max(self.wefax_guard_until_mono, time.monotonic() + 300.0)
            self.disarm_base_periodic_scan_timers()
            return True
        snr = float(getattr(self.app, "current_snr_db", 0.0))
        if snr >= 8.5:
            self.wefax_guard_until_mono = max(self.wefax_guard_until_mono, time.monotonic() + 180.0)
            self.disarm_base_periodic_scan_timers()
            return True
        return False

    def flush_audio_backlogs(self):
        try:
            while not self.app.rx_audio_queue.empty():
                self.app.rx_audio_queue.get_nowait()
        except Exception as _exc:
            note_swallowed("hybrid.arbiter:737", _exc)
        self.app.rx_sample_accumulator = np.zeros(0, dtype=np.float32)
        if hasattr(self.app, "clear_audio_gap"):
            self.app.clear_audio_gap()  # 2.26.2 — blocs retenus pendant une mesure de trou : périmés

    def _bulletins_mode_step(self, now, mono):
        """2.21.2 — mode « Bulletins seulement » : la fréquence suit le programme des bulletins, comme en mode
        HYBRIDE (choix AUTOMATIQUE de la meilleure fréquence du programme), sans les cartes. Auparavant le poste
        restait sur la dernière station écoutée et l'écran annonçait « écoute choisie par l'opérateur » (F4NMK,
        02/12 : NAVTEX 518 kHz gardé en mode Bulletins)."""
        if self.manual_hold_active(mono) or self.active_pipeline != "RTTY":
            return
        cur = self.current_item
        text_active = (mono - self.rtty_last_text_mono) < 30.0
        if cur is not None and (now < cur.end + timedelta(minutes=1) or text_active):
            return  # créneau en cours (bulletin ou écoute choisie par l'opérateur) : écoute jusqu'à la fin
        if text_active:
            return
        self.scheduler.rtty_enabled = True
        st = ScheduleState(now=now, pipeline="RTTY", chart_drawing=False, seconds_since_chart=float("inf"),
                           rtty_text_active=False, rtty_service_s=0.0, rtty_no_signal_s=0.0, rtty_end_marker=False,
                           done_keys=tuple(self.done_items), is_day=self._is_day(now))
        nxt = self.scheduler.due_item(st, exclude=((cur.key,) if cur is not None else ()))
        if nxt is None:
            return  # entre deux bulletins : on reste à l'écoute de la dernière fréquence
        if cur is not None:
            self.done_items.add(cur.key)
            try:
                self._record_text_station_result(cur)
            except Exception as _exc:
                note_swallowed("hybrid.arbiter:767", _exc)
        self.app.log_event(f"🤖 AUTOMATISME [BULLETINS] {nxt.describe()} : choix automatique de la fréquence.")
        self.start_rtty_item(nxt, "Mode Bulletins : bulletin suivant")

    def set_requested_mode(self, mode: str, user_initiated: bool = True):
        if mode not in self.MODES:
            return
        prev = self.requested_mode
        self.requested_mode = mode
        if user_initiated:
            self.manual_hold = mode == "MANUEL"
            if self.manual_hold:
                self.manual_since = time.monotonic()
        self.app.log_event(f"🎛️ Mode d'exploitation : {prev} -> {mode}")

        if mode == "BULLETINS":
            self.current_item = None  # 2.21.2 — la fréquence suivra le programme des bulletins (automatique)
            self.switch_to_rtty_pipeline(reason="Mode BULLETINS RTTY sélectionné")
            try:
                self._bulletins_mode_step(datetime.now(timezone.utc), time.monotonic())
            except Exception as exc:
                self.app.log_event(f"Mode Bulletins : {exc!r}")
        elif mode == "WEFAX":
            self.switch_to_wefax_pipeline(reason="Mode CARTES WEFAX sélectionné")
        elif mode == "RELECTURE":
            self.active_pipeline = "NONE"
            self.current_activity = "ATTENTE"
        elif mode == "HYBRIDE":
            self.evaluate_hybrid_schedule(initial_launch=True)

    def notify_manual_stop(self):
        self.manual_hold = True
        self.manual_since = time.monotonic()
        self.current_activity = "ATTENTE"
        self.app.log_event("⏸️ Pause manuelle du décodage WEFAX.")

    def resume_automation(self):
        self.manual_hold = False
        self.app.log_event("▶️ Reprise de l'automatisme WEFAX / RTTY.")
        self.evaluate_hybrid_schedule(initial_launch=True)

    def get_next_wefax_countdown(self, now=None) -> tuple:
        """Prochaine carte de la famille que le poste suit (celle de « Ensuite »).

        2.22.2 — le 04/12 à 06:32 UTC, poste sur DDH3 (DWD) : l'en-tête annonçait « Northwood — Analyse de
        surface (00Z) — rediffusion · dans 4 min », carte la plus proche toutes familles confondues, que le poste
        n'allait pas chercher ; « Ensuite » donnait, lui, la carte DWD de 06:38. Les autres familles ne sont prises
        qu'à défaut de carte dans la famille suivie."""
        try:
            fam = self.upcoming_wefax_family()
        except Exception:
            fam = None
        up = self.planner.get_upcoming_wefax_across_all_families(now, families=(fam,)) if fam else None
        if up is None or up.get("code") == "N/D":
            up = self.planner.get_upcoming_wefax_across_all_families(now)
        return (
            up["delay_sec"],
            up["code"],
            up["description"],
            up["when_str"],
            up["family"],
            up.get("elapsed_since_last_start_sec", 3600),
        )

    def _listening_name(self, st):
        it = self.current_item
        if it is not None and getattr(it, "is_navtex", False):
            import re as _re

            m = _re.match(r"NAVTEX\s+(.+?\(\w\))", str(it.label))
            if m:
                return "NAVTEX " + m.group(1)
        return str(st.get("id", "?"))

    FAMILY_ARRIVAL_LEAD_S = 90  # 2.9.5 — contrôle (≈ 20 s) et calage terminés avant l'heure de la carte
    COMPARED_ARRIVAL_LEAD_S = 225  # 2.41.0 — familles à fréquences comparées (DWD) : la comparaison prend ≈ 1 min de plus

    def _next_family_slot(self, fam, now):
        from wefax_station.core.schedules import upcoming_charts

        slots = self.effective_slots(fam)
        try:
            nxt = upcoming_charts(slots, now, horizon_min=60, n=1)
        except Exception:
            return None
        return nxt[0][0] if nxt else None

    def effective_slots(self, fam):
        """2.28.0 — créneaux de la famille tels que l'automatisme les attend : recalés sur les START observés,
        sans ceux qui n'ont jamais été émis (programme observé). Programme officiel inchangé."""
        slots = tuple((getattr(self.app, "schedule_data", None) or {}).get(fam, ()) or ())
        obs = getattr(self, "observed", None)
        if obs is None or not fam or fam not in self.OBSERVED_FAMILIES:
            return slots
        try:
            return obs.calibrated(fam, slots)
        except Exception as exc:
            self.app.log_event(f"Programme observé : recalage impossible ({exc!r}), programme officiel utilisé.")
            return slots

    def doubtful_slots(self, fam, now):
        """2.46.0 — créneaux jamais entendus : un bulletin dû à ce moment-là est pris à l'heure."""
        obs = getattr(self, "observed", None)
        if obs is None or not fam or fam not in self.OBSERVED_FAMILIES:
            return frozenset()
        return obs.doubtful_slots(fam, (getattr(self.app, "schedule_data", None) or {}).get(fam, ()), now)

    OBSERVED_FAMILIES = ("DWD", "GYA")

    def satisfied_slots(self, fam, now):
        """2.48.0 — rediffusions dont la carte est déjà bien reçue (une ligne au journal par créneau)."""
        rc = getattr(self, "received_charts", None)
        if rc is None or not fam:
            return frozenset()
        got = rc.satisfied(fam, self.effective_slots(fam), now)
        told = self.__dict__.setdefault("_satisfied_told", set())
        for (h, m), q in got.items():
            key = (fam, now.date().isoformat(), h, m)
            if key not in told:
                told.add(key)
                self.app.log_event(f"✅ Carte {fam} de {h:02d}:{m:02d} UTC déjà bien reçue (lisibilité {q:.0f} sur 100) : sa "
                                   "rediffusion laisse la place à un bulletin ou à une autre station.")
        return frozenset(got)

    def chart_due(self, fam, now=None):
        """2.49.1 — une carte de cette famille devrait être en cours : créneau commencé depuis 1 à 10 min, sauf ceux qui n'ont
        jamais été entendus."""
        from wefax_station.core.schedules import chart_slots_around

        now = now or datetime.now(timezone.utc)
        doubt = self.doubtful_slots(fam, now)
        return any((s[0].hour, s[0].minute) not in doubt and (now - s[0]).total_seconds() >= 60.0
                   for s in chart_slots_around(self.effective_slots(fam), now, before_s=0, after_s=600))

    def _silence_is_normal(self, station, now=None):
        """2.49.1 — émetteur qui ne garde pas forcément sa porteuse entre deux cartes, et aucune carte attendue : ne rien
        entendre ne dit rien de la propagation."""
        from wefax_station.core.stations import carrier_between_charts

        fam = station.get("family")
        return not carrier_between_charts(fam) and not self.chart_due(fam, now)

    def _other_family_slots(self, now, chart_drawing=False):
        """2.48.0 — autre famille WEFAX (Northwood) à prendre quand la carte de référence est superflue ; 2.49.0 — ou
        pendant un temps mort."""
        pref = self.preferred_family()
        fam = next((f for f in self.OBSERVED_FAMILIES if f != pref), "")
        if not fam or chart_drawing or self.requested_mode in ("RTTY", "BULLETINS"):
            return {}
        if all(self._forecast_closed(s["id"], now) for s in WEFAX_STATIONS if s.get("family") == fam):
            return {}
        skip = self.satisfied_slots(fam, now) | self.doubtful_slots(fam, now)
        return {"other_family": fam, "pref_doubtful": self.doubtful_slots(pref, now),
                "other_slots": tuple(s for s in self.effective_slots(fam) if (int(s[0]), int(s[1])) not in skip)}

    FAMILY_SCAN_TRUST_S = 2400.0
    FAMILY_START_TRUST_S = 3000.0

    def _family_signal_ok(self, fam):
        """Signal correct sur la famille écoutée : indicateur spectral ≥ 10 dB ou station vue nette/forte.

        2.15.13 — nuit du 30/11 : GYA « vu net » sur le spectre (pic de bruit de 2 min), alors que le contrôle de
        la famille, quelques minutes plus tôt, ne trouvait aucune modulation WEFAX sur ses quatre fréquences :
        créneaux notés « muets » à tort. Après un tel contrôle (moins de 40 min), le spectre seul ne suffit plus."""
        if float(getattr(self.app, "current_snr_db", 0.0) or 0.0) >= 10.0:
            return True
        # 2.49.0 — Northwood coupe sa porteuse entre deux cartes : le silence d'un créneau ressemblait à une absence de
        # propagation, et 00:24, 00:36, 00:48… n'étaient jamais appris « non émis ». Une carte commencée sur la même fréquence
        # depuis moins de 50 min prouve que la voie est ouverte
        got = (getattr(self, "_last_family_start", None) or {}).get(fam)
        if fam == "GYA" and got and time.monotonic() - got[1] <= self.FAMILY_START_TRUST_S and abs(
                got[0] - float(getattr(self.app.radio, "actual_freq_khz", 0.0) or 0.0)) < 1.0:
            return True
        last = (getattr(self, "_family_scan_tier", None) or {}).get(fam)
        if last is not None and last[0] < 2 and time.monotonic() - last[1] <= self.FAMILY_SCAN_TRUST_S:
            return False
        seen = getattr(self.app, "spectral_seen", None) or {}
        now_ts = time.time()
        for s in WEFAX_STATIONS:
            r = seen.get(s["id"]) if s.get("family") == fam else None
            if r and now_ts - float(r.get("ts", 0)) <= 300 and float(r.get("contrast", 0)) >= 10:
                return True
        return False

    def _observe_programme(self, now, chart_drawing):
        obs = getattr(self, "observed", None)
        if obs is None:
            return
        day = f"{now:%Y-%m-%d}"
        if getattr(self, "_calib_logged_day", None) != day:  # 2.28.0 — une ligne par jour
            self._calib_logged_day = day
            for fam in self.OBSERVED_FAMILIES:
                shifted, retired = obs.calibration_report(fam)
                doubt = sorted(f"{h:02d}:{m:02d}" for h, m in self.doubtful_slots(fam, now) if f"{h:02d}:{m:02d}" not in retired)
                if shifted or retired or doubt:
                    parts = []
                    if shifted:
                        parts.append("recalés sur les START entendus : " + ", ".join(
                            f"{hm} ({off / 60:+.1f} min)" for hm, off in shifted))
                    if retired:
                        parts.append("jamais émis en 5 jours d'écoute, plus attendus : " + ", ".join(retired))
                    if doubt:
                        parts.append("jamais entendus au moins 2 jours, ne retardent plus un bulletin : " + ", ".join(doubt))
                    self.app.log_event(f"🗓️ [PROGRAMME OBSERVÉ] {fam} — " + " ; ".join(parts) + ".")
        cur = get_wefax_station_by_freq(float(getattr(self.app.radio, "actual_freq_khz", 0.0)))
        cur_fam = cur["family"] if (cur and self.active_pipeline == "WEFAX") else None
        data = getattr(self.app, "schedule_data", None) or {}
        for fam in self.OBSERVED_FAMILIES:
            on_air = cur_fam == fam
            muted = obs.tick(now, fam, data.get(fam, ()), on_air, chart_drawing, on_air and self._family_signal_ok(fam))
            for hm, code, desc in muted:
                from wefax_station.core.schedules import chart_short_label

                rec = obs.data.get(fam, {}).get(hm, {})
                self.app.log_event(
                    f"🗓️ [PROGRAMME OBSERVÉ] {fam} {hm} ({chart_short_label(code, desc)}) : aucun START alors que le "
                    f"poste écoutait {cur['id'] if cur else fam} avec un bon signal — carte non émise ou START manqué "
                    f"(muet {rec.get('muet', 1)} fois, reçu {rec.get('recu', 0)} fois)."
                )

    def note_chart_start(self, when=None):
        """2.9.3 — START reçu : relevé dans le programme observé."""
        obs = getattr(self, "observed", None)
        cur = get_wefax_station_by_freq(float(getattr(self.app.radio, "actual_freq_khz", 0.0)))
        if obs is None or cur is None or cur.get("family") not in self.OBSERVED_FAMILIES:
            return None
        when = when or datetime.now(timezone.utc)
        self.__dict__.setdefault("_last_family_start", {})[cur["family"]] = (float(cur["freq"]), time.monotonic())
        data = getattr(self.app, "schedule_data", None) or {}
        return obs.note_start(cur["family"], when, data.get(cur["family"], ()))

    def note_family_scan(self, family, tier):
        """2.9.3 — résultat d'un contrôle limité à une famille. Athènes sans structure WEFAX (rang < 2) : on la
        laisse 30 min, puis nouvel essai si le créneau dure encore."""
        tiers = self.__dict__.setdefault("_family_scan_tier", {})
        tiers[family] = (int(tier), time.monotonic())
        if family != "ATH":
            return
        self._ath_check_pending = False
        if tier >= 2:
            if getattr(self, "ath_unconfirmed_until_mono", 0.0):
                self.app.log_event("🏛️ Athènes identifiée (modulation WEFAX) : créneau de la Méditerranée conservé.")
            self.ath_unconfirmed_until_mono = 0.0
            return
        self.ath_unconfirmed_until_mono = time.monotonic() + 1800.0
        retry = datetime.now(timezone.utc) + timedelta(minutes=30)
        self.app.log_event(
            f"🏛️ Athènes non identifiée (rang {tier} : aucune modulation WEFAX) : retour aux cartes "
            f"{self.preferred_family()}, nouvel essai vers {retry:%H:%M} UTC si le créneau dure encore."
        )

    def _steady_here(self, sid):
        """2.34.0 — fréquence stable sur les 5 dernières minutes. Le 22/12 à 06:26 et 06:42, deux contrôles évités parce
        que DDH3 était bon à l'instant même (79 %), entre deux creux de fading."""
        s = self.stability.summary(sid, None, 300.0)
        return s is None or s["share"] >= self.FADING_CHECK_SHARE

    def trigger_targeted_wefax_prescan(self, target_family: str, code: str, when_str: str, force: bool = False):
        if getattr(self.app, "carrier_scan_active", False) or getattr(self.app, "connection_busy", False):
            return
        if not self.app.radio.handshake_ok or not self.app.audio_live_connected:
            return

        cur_f = float(getattr(self.app.radio, "actual_freq_khz", 0.0))
        cur_wf_st = get_wefax_station_by_freq(cur_f)
        same_family_wefax = bool(cur_wf_st is not None and cur_wf_st.get("family") == target_family)
        rel_now = WeatherReliabilityEstimator.compute_wefax_reliability(self.app)

        if (
            not force
            and same_family_wefax
            and rel_now["score_pct"] >= 75
            and float(getattr(self.app, "current_snr_db", 0.0)) >= 12.0
            and self._steady_here(cur_wf_st["id"])  # 2.34.0 — bonne à l'instant ne suffit pas : bonne depuis 5 min
        ):
            self.wefax_guard_until_mono = time.monotonic() + 900.0
            self.disarm_base_periodic_scan_timers()
            self.app.log_event(
                f"🛡️ [Pré-Carte {target_family}] Qualité déjà optimale sur {cur_wf_st['id']} "
                f"({cur_wf_st['freq']:.1f} kHz | Qualité={rel_now['score_pct']}%) — Scan évité."
            )
            return

        self.wefax_guard_until_mono = time.monotonic() + 900.0
        self.scan_started_mono = time.monotonic()
        self.deliberate_wefax_scan_authorized = True

        family_stations = [s for s in WEFAX_STATIONS if s.get("family") == target_family]
        if not family_stations:
            family_stations = list(WEFAX_STATIONS)

        is_day = 7 <= datetime.now(timezone.utc).hour <= 17
        if target_family == "DWD":
            default_freq = 13882.5 if is_day else 7880.0
        elif target_family == "ATH":
            default_freq = 8105.0 if is_day else 4481.0
        else:
            default_freq = 8040.0 if is_day else 4610.0
        # 2.16.3 — contrôle des autres fréquences (CONTROLE) : sans émission reconnue, on revient d'où l'on
        # vient. Le 01/12 à 17:11, le contrôle de GYA parti de DDH3 n'a rien trouvé et a laissé le poste sur
        # GYA3 (fréquence par défaut de la famille contrôlée), faible ce soir-là.
        self.app.scan_origin = cur_f if (code == "CONTROLE" and cur_f) else default_freq
        if code == "CONTROLE" and cur_wf_st is not None and cur_wf_st.get("family") != target_family:
            stay = self.silent_family_fallback(cur_wf_st.get("family"), target_family, family_stations)
            if stay is not None:
                self.app.scan_origin = float(stay["freq"])
        self.app.scan_offset = bool(self.app.apply_usb_offset.get())
        # 2.15.6 — une bande après l'autre, en partant de celle du poste
        from wefax_station.core.band_order import order_by_band

        self.app.scan_candidates = order_by_band(family_stations, lambda s: s["freq"], cur_f)
        self.app.scan_results = []
        self.wefax_quality_map.clear()
        self.app.rx_current_line = 0
        self.app.rx_sheet_initialized_for_live = False
        self.app.carrier_scan_active = True
        self.disarm_base_periodic_scan_timers()
        self.flush_audio_backlogs()
        self.app.set_busy_state(
            True, f"SCAN QUALITÉ {target_family} ({len(family_stations)} fréquences) avant [{code}]..."
        )
        self.app.log_event(
            f"🔍 [Scan WEFAX Qualité {target_family}] Recherche de la porteuse blanche 2300 Hz parmi "
            f"{[s['id'] for s in self.app.scan_candidates]} avant [{code}] ({when_str})..."
        )
        self.app.continue_scan()

    def trigger_rtty_frequency_scan(self, family_filter: str = None, on_complete_cb=None, station_ids=None):
        if (
            self.rtty_scan_active
            or getattr(self.app, "carrier_scan_active", False)
            or getattr(self.app, "connection_busy", False)
        ):
            return
        if not self.app.radio.handshake_ok or not self.app.audio_live_connected:
            if not family_filter:
                self.app.notify_warning(
                    "Scan RTTY",
                    "Une liaison CAT vérifiée et un flux audio USB actif sont requis pour scanner les fréquences RTTY.",
                )
            return

        self.remember_wefax_station_if_valid()

        if family_filter in ("NAVTEX_FR", "NAVTEX_INT"):
            target_st = next(
                (s for s in RTTY_WEATHER_STATIONS if s["family"] == family_filter), RTTY_WEATHER_STATIONS[-2]
            )
            self.switch_to_rtty_pipeline(
                target_st,
                reason=f"Accès direct sans scan au créneau {target_st['id']} ({target_st['freq']} kHz)",
            )
            if on_complete_cb:
                on_complete_cb(target_st)
            return

        utc_h = datetime.now(timezone.utc).hour
        is_day_utc = 6 <= utc_h < 18

        if station_ids:
            candidates = [s for s in RTTY_WEATHER_STATIONS if s["id"] in station_ids]
        elif family_filter == "DWD_RTTY":
            target_periods = ("JOUR/NUIT", "JOUR") if is_day_utc else ("JOUR/NUIT", "NUIT")
            candidates = [
                s
                for s in RTTY_WEATHER_STATIONS
                if s["family"] == "DWD_RTTY" and s.get("period") in target_periods
            ]
            # 2.26.0 — prévision de propagation : on ne mesure pas les fréquences prévues fermées (au-dessus de la
            # MUF) ; l'onde longue DDH47 reste, hors modèle. Sans prévision, règle jour / nuit ci-dessus.
            try:
                from wefax_station.propagation.advisor import current

                adv = current()
                if adv is not None and adv.qth is not None:
                    dwd = [s for s in RTTY_WEATHER_STATIONS if s["family"] == "DWD_RTTY"]
                    keep = []
                    for s in dwd:
                        fc = adv.forecast(s)
                        if fc is None or fc["p_open"] >= 0.2:
                            keep.append(s)
                    if keep:
                        candidates = keep
            except Exception as _exc:
                note_swallowed("hybrid.arbiter:1078", _exc)
        else:
            candidates = list(RTTY_WEATHER_STATIONS)

        from wefax_station.core.band_order import order_by_band

        candidates = order_by_band(
            candidates, lambda s: s["freq"], float(getattr(self.app.radio, "actual_freq_khz", 0.0) or 0.0)
        )
        self.rtty_scan_active = True
        self.app.carrier_scan_active = True
        self.scan_started_mono = time.monotonic()
        self.current_activity = "SCAN"
        self.active_pipeline = "RTTY"
        self.flush_audio_backlogs()
        self.app.set_busy_state(True, f"SCAN RTTY QUALITÉ ({len(candidates)} fréquences)...")
        self.app.log_event(
            f"🔍 [Scan RTTY Pondéré Qualité] Test de {len(candidates)} fréquences {[s['id'] for s in candidates]} "
            f"(mode {'JOUR' if is_day_utc else 'NUIT'} UTC)..."
        )

        results = []

        def _step():
            if not candidates or not self.rtty_scan_active:
                _finish()
                return
            st = candidates.pop(0)
            try:
                self.app.radio.set_wefax_frequency(st["freq"], apply_usb_offset=True)
                self.app.sync_radio_view()
                self.app.refresh_bulletins_view(scanning_station=st)
            except Exception as _exc:
                note_swallowed("hybrid.arbiter:1111", _exc)
            self.app.call_later(1450, lambda s=st: _measure(s, []))

        def _measure(st, samples):
            if not self.rtty_scan_active:
                _finish()
                return
            q = RTTYITA2Decoder.evaluate_rtty_quality_on_chunk(
                self.app.audio_ring.copy(),
                self.app.audio_fs,
                center_hz=st["center_hz"],
                shift_hz=st["shift_hz"],
            )
            samples.append(q)
            if len(samples) < 2:
                self.app.call_later(550, lambda: _measure(st, samples))
                return
            qual_pct, ok_fsk, med_m, med_s, weighted_score = self.rtty_quality_pct(samples, st["freq"])
            valid_cnt = 1 if ok_fsk else 0
            tag = (
                f"Qualité {qual_pct}% · ÉMISSION ACTIVE"
                if valid_cnt >= 1
                else f"Qualité {qual_pct}% · Silence"
            )
            self.rtty_snr_map[st["id"]] = f"M:{med_m:+.1f}/S:{med_s:+.1f}dB ({tag})"
            results.append((valid_cnt >= 1, qual_pct, weighted_score, st))
            self.prop.update(
                st["id"],
                st["freq"],
                "NAVTEX" if "NAVTEX" in st.get("protocol", "") else "RTTY",
                qual_pct,
                valid_cnt >= 1,
                f"M {med_m:+.1f} / S {med_s:+.1f} dB",
                source="scan",
            )
            self.app.log_event(
                f"SCAN_RTTY {st['id']} ({st['freq']:.1f} kHz) : Mark={med_m:+.1f}dB Space={med_s:+.1f}dB "
                f"Qualité_Estimée={qual_pct}% ({tag})"
            )
            self.app.call_later(120, _step)

        def _finish():
            self.prop.save()
            if hasattr(self.app, "refresh_propagation_views"):
                self.app.refresh_propagation_views()
            self.rtty_scan_active = False
            self.app.carrier_scan_active = False
            self.app.set_busy_state(False)
            self.flush_audio_backlogs()
            best = max(results, key=lambda item: (item[0], item[1], item[2])) if results else None
            if best and not best[0] and best[1] < self.WEAK_QUALITY_PCT:
                # 2.34.0 — tout est du bruit : 6 % ne vaut pas mieux que 5 %. Le 21/12 à 21:47, en pleine nuit, DDK9
                # (10 100 kHz) retenu avec 6 % contre 5 % pour DDK2 (4 583 kHz)
                sid = self._weak_program_pick([r[3]["id"] for r in results])
                best = next((r for r in results if r[3]["id"] == sid), best)
            chosen_st = best[3] if best else RTTY_WEATHER_STATIONS[1]
            best_q = best[1] if best else 15
            active_ok = bool(best and best[0])
            if active_ok:
                self.app.log_event(
                    f"✅ [Scan RTTY terminé] Émission RTTY active retenue : {chosen_st['id']} "
                    f"({chosen_st['freq']:.1f} kHz · Qualité Estimée={best_q}%)"
                )
            else:
                self.app.log_event(
                    f"ℹ️ [Scan RTTY terminé] Aucune émission RTTY active à cette minute (prochain bulletin selon horaire UTC) — Veille sur {chosen_st['id']} ({chosen_st['freq']:.1f} kHz)"
                )
            self.switch_to_rtty_pipeline(chosen_st, reason=f"Sélection scan RTTY ({best_q}%)")
            self.app.refresh_bulletins_view(stations_changed=True)
            if on_complete_cb:
                on_complete_cb(chosen_st)

        _step()

    def switch_to_rtty_pipeline(self, station_dict: dict = None, reason: str = "Passage en mode RTTY"):
        if getattr(self.app, "carrier_scan_active", False) or getattr(self.app, "connection_busy", False):
            return False

        self.remember_wefax_station_if_valid()

        if self.active_pipeline == "WEFAX":
            if int(getattr(self.app, "rx_current_line", 0)) > 30 and not getattr(
                self.app, "waiting_after_stop", False
            ):
                self.app.finish_current_chart("Sauvegarde avant passage en RTTY")

        st = station_dict or self.active_rtty_station
        self.active_rtty_station = st
        self.current_activity = "TRANSITION"
        self.active_pipeline = "RTTY"
        self.last_transition_mono = time.monotonic()
        self.disarm_base_periodic_scan_timers()

        self.rtty.configure(
            sample_rate=self.app.audio_fs,
            baud=st["baud"],
            shift_hz=st["shift_hz"],
            center_hz=st["center_hz"],
            protocol=st.get("protocol", "RTTY_ITA2"),
        )
        self.rtty.reset()
        self.rtty_last_logged_len = len(self.rtty_raw_buffer)
        self.rtty_segment = ""
        self.rtty_session_start_utc = self.workspace.begin_document_reception()

        self.flush_audio_backlogs()
        self.app.rx_current_line = 0
        self.app.rx_sheet_initialized_for_live = False

        if self.app.radio.port_open and self.app.radio.handshake_ok:
            self.app.radio.set_wefax_frequency(st["freq"], apply_usb_offset=True)
        else:
            self.app.radio.actual_freq_khz = float(st["freq"])
            self.app.radio.actual_dial_khz = round(float(st["freq"]) + self.app.radio.usb_dial_offset_khz, 2)
            self.app.radio.update_station_metadata_by_freq(float(st["freq"]))
        self.app.sync_radio_view()
        mode = (
            "NAVTEX"
            if "NAVTEX" in st.get("protocol", "")
            else ("RTTY_LF" if st["shift_hz"] < 200 else "RTTY")
        )
        self.app.call_later(2500, lambda m=mode: self.app.check_audio_passband(m))

        self.current_activity = "RECEPTION_RTTY"
        if hasattr(self.app, "show_teleprinter"):
            try:
                self.app.show_teleprinter(True, st, self.current_item)
            except Exception as _exc:
                note_swallowed("hybrid.arbiter:1234", _exc)
        self.app.log_event(
            f"📠 [Mode RTTY Actif] {reason} -> Poste accordé sur {st['id']} ({st['freq']:.1f} kHz | "
            f"{st['baud']:.0f} Bd / shift {st['shift_hz']:.0f} Hz)."
        )
        return True

    def switch_to_wefax_pipeline(
        self,
        reason: str = "Retour aux cartes WEFAX",
        launch_prescan: bool = False,
        target_family: str = "DWD",
        code: str = "",
        when_str: str = "",
    ):
        if getattr(self.app, "carrier_scan_active", False) or getattr(self.app, "connection_busy", False):
            return False

        # On ne sauvegarde automatiquement en quittant le RTTY que si le bulletin est exploitable (pas du bruit).
        # 2.32.3 — le tri se fait sur le texte lui-même (save_current_rtty_bulletin : boucle de service retirée, contenu
        # de bulletin exigé, refus écrit au journal). Avant, la qualité lexicale des DERNIÈRES secondes décidait : à
        # la fin, ce sont les RYRY de la boucle de service, et le bulletin Atlantique Nord de DDK9 du 19/12 à 21:37
        # (1 921 caractères, tableaux « SU 20. 12Z: W 5 6-7 ») a été perdu sans un mot.
        if self.active_pipeline == "RTTY" and len(self.rtty_segment.strip()) >= 45:
            self.save_current_rtty_bulletin(trigger_reason=reason, text=self.rtty_segment)
        self.rtty_raw_buffer = ""
        self.rtty_segment = ""
        self.rtty_last_logged_len = 0

        self.current_activity = "TRANSITION"
        self.active_pipeline = "WEFAX"
        if hasattr(self.app, "show_teleprinter"):
            try:
                self.app.show_teleprinter(False)
            except Exception as _exc:
                note_swallowed("hybrid.arbiter:1266", _exc)
        self.last_transition_mono = time.monotonic()
        self.disarm_base_periodic_scan_timers()
        self.app.current_snr_db = 0.0

        is_day = 7 <= datetime.now(timezone.utc).hour <= 17
        family_default = (
            (8040.0 if is_day else 4610.0) if target_family == "GYA" else (13882.5 if is_day else 7880.0)
        )
        target_wefax_freq = (
            self.wefax_return_freq_khz if is_wefax_frequency(self.wefax_return_freq_khz) else family_default
        )

        if (not launch_prescan) or is_rtty_frequency(getattr(self.app.radio, "actual_freq_khz", 0.0)):
            if self.app.radio.port_open and self.app.radio.handshake_ok:
                self.app.radio.set_wefax_frequency(target_wefax_freq, apply_usb_offset=True)
            else:
                self.app.radio.actual_freq_khz = float(target_wefax_freq)
                self.app.radio.update_station_metadata_by_freq(float(target_wefax_freq))
            self.app.sync_radio_view()

        self.flush_audio_backlogs()
        self.app.waiting_after_stop = False
        self.app.rx_decoding_active = True
        self.app.show_decoding_state()
        self.current_activity = "SURVEILLANCE"
        self.app.log_event(f"🗺️ [Mode WEFAX Actif] {reason}")

        if launch_prescan and self.app.radio.handshake_ok and self.app.audio_live_connected:
            self.trigger_targeted_wefax_prescan(target_family, code, when_str)
        return True

    def _style_wefax_toggle_button(self):
        """Ancien nom : affichage des boutons « Réception WEFAX » (service de l'interface)."""
        self.app.show_decoding_state()

    # ================================================================== plan de réception
    def _load_plan(self):
        plan = {
            "programs": list(DEFAULT_PROGRAMS),
            "categories": list(DEFAULT_INTEREST),
            "rtty_enabled": True,
            "veille_enabled": True,
            "athens_enabled": True,
            "spectral_watch": True,
            "qth": list(DEFAULT_QTH),
            "radius_km": 500,
            # 2.22.1 — position réellement indiquée par l'opérateur ? Sans elle, aucune prévision « chez vous »
            # n'est calculée (plus de position par défaut cachée : l'application est diffusée partout)
            "qth_set": False,
            "locator": "",
        }
        try:
            if self.plan_path.is_file():
                data = json.loads(self.plan_path.read_text(encoding="utf-8"))
                for k in plan:
                    if k in data:
                        plan[k] = data[k]
                if "qth_set" not in data and "qth" in data:
                    plan["qth_set"] = True  # plan enregistré avant 2.22.1 : la position a été saisie et validée
        except (OSError, ValueError):
            pass
        plan["qth_set"] = bool(plan.get("qth_set"))
        plan["categories"] = [c for c in plan["categories"] if c in CATEGORIES] or list(DEFAULT_INTEREST)
        plan["programs"] = [p for p in plan["programs"] if p in (1, 2)] or list(DEFAULT_PROGRAMS)
        return plan

    def save_plan(self, plan):
        self.plan.update(plan)
        self.scheduler.programs = tuple(self.plan["programs"])
        self.scheduler.categories = tuple(self.plan["categories"])
        self.scheduler.rtty_enabled = bool(self.plan["rtty_enabled"])
        try:
            from wefax_station.storage.atomic import atomic_json

            atomic_json(self.plan_path, self.plan)
        except Exception as _exc:
            note_swallowed("hybrid.arbiter:1343", _exc)
        self.app.log_event(
            "🗓️ Plan de réception enregistré : "
            + ", ".join(CATEGORIES[c].split(" (")[0] for c in self.plan["categories"])
            + f" · programmes RTTY {self.plan['programs']} · veille {'active' if self.plan['veille_enabled'] else 'désactivée'}"
        )

    @staticmethod
    def _is_day(now=None):
        return 6 <= (now or datetime.now(timezone.utc)).hour < 18

    @staticmethod
    def _period_ok(st, is_day):
        per = str(st.get("period", "JOUR/NUIT"))
        if "JOUR/NUIT" in per or "/" in per and "4H" in per:
            return True
        return ("JOUR" in per) if is_day else ("NUIT" in per)

    def _worth_measuring(self, st, is_day):
        """2.26.0 — fréquence à mesurer pendant la veille : pas prévue fermée par la propagation (au-dessus de la
        MUF) ; sans prévision (pas de position), règle fixe de période jour / nuit."""
        try:
            from wefax_station.propagation.advisor import current

            adv = current()
            fc = adv.forecast(st) if adv is not None else None
        except Exception:
            fc = None
        if fc is None:
            return self._period_ok(st, is_day)
        return fc["p_open"] >= 0.2

    def _rtty_station(self, sid):
        return next((s for s in RTTY_WEATHER_STATIONS if s["id"] == sid), None)

    def program_station_ids(self, programs=None, is_day=None):
        is_day = self._is_day() if is_day is None else is_day
        ids = []
        for p in programs or self.plan["programs"]:
            for sid in PROGRAM_STATIONS.get(p, ()):
                st = self._rtty_station(sid)
                if st is not None and self._period_ok(st, is_day):
                    ids.append(sid)
        return ids

    # ------------------------------------------------------------------ suivi du texte RTTY
    def _reset_rtty_tracking(self):
        self._text_status_mono = None
        now = time.monotonic()
        self._rtty_recent = ""
        self.rtty_service_since = None
        self.rtty_last_text_mono = 0.0
        self.rtty_nosig_since = now
        self.rtty_end_marker = False
        self.rtty_end_mono = None
        self._chars_since_zczc = 0
        self._last_zczc_mono = -1e9
        self._last_nnnn_mono = -1e9
        self._bulletin_head = ""  # 2.50.1 — début du bulletin en cours (voir hybrid/bulletin_title.py)
        self._after_end = ""  # texte reçu depuis la fin du bulletin d'intérêt
        self._ended_title = None

    END_MIN_CHARS = 500  # un NNNN ne clôt le bulletin d'intérêt que s'il ferme un vrai texte…
    END_MIN_ELAPSED_S = 240  # … ou si le créneau a commencé depuis plus de 4 min

    def _nnnn_closes_item(self):
        """Le NNNN reçu termine-t-il le bulletin attendu (et pas la note de service qui le précède) ?"""
        if getattr(self, "_chars_since_zczc", 0) >= self.END_MIN_CHARS:
            return True
        it = self.current_item
        if it is not None and self.__dict__.get("_adopted_key") == it.key:
            return True  # 2.50.1 — bulletin reconnu à son titre : sa fin est la bonne, même s'il est court
        if it is None:
            return True
        return (datetime.now(timezone.utc) - it.start).total_seconds() >= self.END_MIN_ELAPSED_S

    def receive_rtty_text(self, new_chars):
        """2.17.0 — texte RTTY / NAVTEX décodé en direct (sorti de la fenêtre Tkinter, commun à Qt) : tampon de
        la session, téléscripteur, suivi du bulletin, journal tous les 40 caractères, et archivage d'un fichier
        par bulletin (à son NNNN, ou au ZCZC suivant quand le NNNN a été perdu). Vrai si un bulletin a été archivé."""
        if not new_chars:
            return False
        self.rtty_raw_buffer += new_chars
        self.rtty_segment += new_chars
        self.app.append_teleprinter(new_chars)
        self.on_rtty_text(new_chars)
        cur_len = len(self.rtty_raw_buffer)
        if (cur_len - self.rtty_last_logged_len) >= 40:
            snippet = self.rtty_raw_buffer[-40:].replace("\n", " ").replace("\r", "")
            self.app.log_event(f"📠 [RTTY RX {self.active_rtty_station['id']}] {cur_len} caractères reçus : « {snippet} »")
            self.rtty_last_logged_len = cur_len
        # 2.8.5 — un fichier par bulletin : le segment en cours est archivé à son NNNN puis vidé ; le texte de la
        # session (rtty_raw_buffer) reste affiché et sert à la synthèse.
        saved = False
        while True:
            seg = self.rtty_segment
            # 2.8.6 — un nouveau « ZCZC » ferme aussi le bulletin précédent quand son NNNN a été perdu (17/11).
            z = find_marker(seg[40:], "ZCZC")
            n = find_marker(seg, "NNNN")
            if z is not None and (n is None or n[0] > z[0] + 40) and z[1] + 40 < len(seg):
                cut = z[0] + 40
                if len(seg[:cut].strip()) >= 45:
                    self.save_current_rtty_bulletin(trigger_reason="Nouveau ZCZC (fin du bulletin précédent perdue)", text=seg[:cut])
                    self.rtty_segment = seg[cut:]
                    saved = True
                    continue
            mark = find_marker(seg, "NNNN")
            if mark is None or not (seg[mark[0] : mark[1]].upper() == "NNNN" or mark[1] < len(seg)):
                break  # pas de fin de bulletin, ou mot « à un caractère près » encore en cours de réception
            self.save_current_rtty_bulletin(trigger_reason="Séquence NNNN détectée", text=seg[: mark[1]])
            self.rtty_segment = seg[mark[1] :].lstrip("\r\n ")
            saved = True
        return saved

    def on_rtty_text(self, chars):
        from wefax_station.hybrid.bulletin_title import read_title
        from wefax_station.rtty.segmenter import find_marker

        now = time.monotonic()
        flow = self._rtty_recent + chars
        self._rtty_recent = flow[-200:]
        if self.rtty_end_marker:
            self._after_end = (self.__dict__.get("_after_end", "") + chars)[:400]
        if len(self.__dict__.get("_bulletin_head", "")) < 300:
            self._bulletin_head = self.__dict__.get("_bulletin_head", "") + chars
        # 2.8.9 — début / fin de chaque bulletin du flux (le DWD les enchaîne sans boucle de service)
        self._chars_since_zczc = getattr(self, "_chars_since_zczc", 0) + len(chars)
        tail = self._rtty_recent[-40:]
        if marker_received(tail, "ZCZC") and now - getattr(self, "_last_zczc_mono", -1e9) > 20:
            self._last_zczc_mono = now
            self._chars_since_zczc = 0
            self._bulletin_head = flow[(find_marker(flow, "ZCZC", last=True) or (0, 0))[0] :]
        if marker_received(tail, "NNNN") and now - getattr(self, "_last_nnnn_mono", -1e9) > 20:
            self._last_nnnn_mono = now
            if not self.rtty_end_marker and self._nnnn_closes_item():
                self.rtty_end_marker = True
                self.rtty_end_mono = now
                self._ended_title = read_title(self._bulletin_head)
                self._after_end = flow[(find_marker(flow, "NNNN", last=True) or (0, len(flow)))[1] :]
        r = service_ratio(self._rtty_recent[-90:])
        if r >= 0.6:
            if self.rtty_service_since is None:
                self.rtty_service_since = now
        elif r <= 0.3:
            self.rtty_service_since = None
            if any(c.isalnum() for c in chars):
                self.rtty_last_text_mono = now

    def _following_bulletin(self, mono):
        """2.50.1 — bulletin qui suit la fin (NNNN) du bulletin d'intérêt, reconnu à son titre (hybrid/bulletin_title.py)."""
        from wefax_station.hybrid.bulletin_title import following

        if not self.rtty_end_marker or not getattr(self, "rtty_end_mono", None):
            return None
        return following(self.__dict__.get("_after_end", ""), mono - self.rtty_end_mono)

    TEXT_STATUS_PERIOD_S = 60.0

    def _log_text_listening_status(self, mono):
        """2.9.0 — pendant une écoute texte, une ligne d'état par minute tant qu'aucun caractère n'arrive.

        Le 18/11, de 18:49 à 19:01 sur 518 kHz puis de 19:02 à 19:11 sur 490 kHz, le journal ne contenait
        aucune ligne : impossible de savoir si le poste entendait une émission FSK, du bruit, ou rien."""
        buf_len = len(self.rtty_raw_buffer)
        last = getattr(self, "_text_status_mono", None)
        if last is None:
            self._text_status_mono, self._text_status_len = mono, buf_len
            return
        if mono - last < self.TEXT_STATUS_PERIOD_S:
            return
        new_chars = buf_len - getattr(self, "_text_status_len", 0)
        self._text_status_mono, self._text_status_len = mono, buf_len
        if new_chars > 40:
            return  # le texte reçu est déjà journalisé (📠 RTTY RX)
        m = self.rtty.last_metrics or {}
        st = self.active_rtty_station or {}
        r = self.app.radio
        pamp = getattr(r, "actual_preamp", None)
        self.app.log_event(
            # 2.9.3 — nom de l'émetteur attendu (« NAVTEX-FR » désignait aussi La Maddalena I sur 490 kHz)
            f"📡 Écoute {self._listening_name(st)} {float(st.get('freq', 0)):.1f} kHz : "
            + ("FSK reconnue" if m.get("signal_compatible") else f"aucune FSK {float(st.get('shift_hz', 0)):.0f} Hz reconnue")
            + f" (Mark {m.get('f_mark_hz', 0):.0f} Hz {m.get('mark_snr_db', 0):+.1f} dB · Space {m.get('f_space_hz', 0):.0f} Hz "
            f"{m.get('space_snr_db', 0):+.1f} dB) · {new_chars} car. en 1 min · "
            f"P.AMP {'OFF' if pamp == 0 else pamp} · S-mètre {getattr(r, 's_meter_label', '') or '—'}"
        )

    # ------------------------------------------------------------------ décision
    def evaluate_hybrid_schedule(self, initial_launch: bool = False):
        if getattr(self.app, "aprs_session_active", False):  # 2.30.0 — veille APRS en VHF : rien ne bouge
            self.current_activity = "APRS"
            return
        if getattr(self.app, "audio_deaf", False) and not getattr(self.app, "carrier_scan_active", False):
            return  # 2.45.0 — Windows ne livre que du silence : ni scan, ni mesure, ni bulletin tant que le son n'est pas revenu
        if time.monotonic() < float(getattr(self.app, "qrm_hold_until", 0.0) or 0.0) and not getattr(self.app, "carrier_scan_active", False):
            return  # 2.46.0 — chasse au parasite : le poste reste sur sa fréquence (une carte qui commence ici est tracée)
        if getattr(self.app, "carrier_scan_active", False):
            # 2.34.0 — la veille et le test de fading ont aussi leur limite (120 s) : une erreur dans leur chaîne de
            # mesures laissait `veille_active` levé et l'automatisme arrêté pour de bon
            if self.scan_started_mono > 0 and (time.monotonic() - self.scan_started_mono) > (
                120.0 if self.veille_active else 70.0
            ):
                self.veille_active = False
                self.rtty_scan_active = False
                self.app.carrier_scan_active = False
                self.app.set_busy_state(False)
                self.flush_audio_backlogs()
                self.app.log_event(
                    "🛡️ [Watchdog] Scan ou mesure expiré — interface déverrouillée automatiquement."
                )
            else:
                self.current_activity = "SCAN"
                return
        self.disarm_base_periodic_scan_timers()
        if self._manual_timeout_check():
            return  # set_requested_mode("HYBRIDE") a déjà réévalué le programme
        if (
            self.manual_hold
            or self.requested_mode == "RELECTURE"
            or getattr(self.app, "connection_busy", False)
            or self.veille_active
        ):
            return
        if not getattr(self.app.radio, "handshake_ok", False) or not self.app.audio_live_connected:
            return

        now = datetime.now(timezone.utc)
        mono = time.monotonic()
        # 2.11.3 — grâce de 10 lignes : si rx_image_armed n'est pas encore levé mais que 10 lignes sont
        # déjà tracées, l'arbiter considère la carte comme en cours. Sans cette grâce, un retour du RTTY
        # juste après un START DWD manqué (image_evidence pas encore accumulé 8 lignes) permettait un
        # nouveau WEFAX_RECHECK qui interrompait la carte naissante.
        _rx_line = int(getattr(self.app, "rx_current_line", 0))
        chart_drawing = bool(
            self.active_pipeline == "WEFAX"
            and _rx_line >= 3
            and not getattr(self.app, "waiting_after_stop", False)
            and (getattr(self.app, "rx_image_armed", False) or _rx_line >= 10)
        )
        if chart_drawing:
            self.last_chart_mono = mono
        try:
            self._observe_programme(now, chart_drawing)
        except Exception as _exc:
            note_swallowed("hybrid.arbiter:1558", _exc)

        if self.requested_mode == "BULLETINS":
            self.current_activity = "RECEPTION_RTTY"
            self._bulletins_mode_step(now, mono)
            return

        if self.active_pipeline == "RTTY":
            if self.rtty.last_metrics.get("signal_compatible"):
                self.rtty_nosig_since = None
            elif self.rtty_nosig_since is None:
                self.rtty_nosig_since = mono
            self._log_text_listening_status(mono)

        # démarrage : mesure des fréquences RTTY / NAVTEX dès que le poste est libre
        tier_here = getattr(self.app, "_scan_signal_ranks", {}).get(self.app.radio.active_station_id, 0)
        quiet_gap = (
            bool(getattr(self.app, "waiting_after_stop", False)) or (mono - self.last_chart_mono) >= 300
        )
        # 2.11.3 — avant de lancer la veille initiale, vérifier qu'aucune carte n'est imminente :
        # le 25/11, le scan de démarrage a coïncidé avec le créneau DWD de 08:42, déplaçant la radio
        # juste au moment du START → carte non détectée malgré S9+15 dB.
        _survey_chart_soon = False
        if self.startup_survey_pending and self.plan["rtty_enabled"]:
            from wefax_station.core.schedules import chart_slots_around

            _fam_st = get_wefax_station_by_freq(float(getattr(self.app.radio, "actual_freq_khz", 0.0)))
            _fam = (_fam_st or {}).get("family", "DWD")
            _slots = self.effective_slots(_fam)
            _survey_chart_soon = bool(chart_slots_around(_slots, now, before_s=600, after_s=self.scheduler.RECHECK_AFTER_START_S))
        if (
            self.startup_survey_pending
            and self.active_pipeline == "WEFAX"
            and not chart_drawing
            and self.plan["rtty_enabled"]
            and (tier_here < 3 or quiet_gap)
            and mono - getattr(self.app, "last_scan_request", 0.0) > 15
            and not _survey_chart_soon
        ):
            self.startup_survey_pending = False
            ids = self.program_station_ids(programs=(1, 2))
            self.run_veille(ids, reason="Démarrage : mesure des fréquences RTTY", max_stations=6)
            return

        st = ScheduleState(
            now=now,
            pipeline=self.active_pipeline,
            chart_drawing=chart_drawing,
            seconds_since_chart=mono - self.last_chart_mono,
            rtty_text_active=(mono - self.rtty_last_text_mono) < 30.0,
            rtty_service_s=(mono - self.rtty_service_since) if self.rtty_service_since else 0.0,
            rtty_no_signal_s=(mono - self.rtty_nosig_since) if self.rtty_nosig_since else 0.0,
            rtty_end_marker=self.rtty_end_marker,
            rtty_end_age_s=(mono - self.rtty_end_mono) if getattr(self, "rtty_end_mono", None) else None,
            following=self._following_bulletin(mono),
            ended_title=self.__dict__.get("_ended_title") if self.rtty_end_marker else None,
            current_item=self.current_item,
            done_keys=tuple(self.done_items),
            is_day=self._is_day(now),
            wefax_family=(get_wefax_station_by_freq(float(getattr(self.app.radio, "actual_freq_khz", 0.0))) or {}).get(
                "family", ""
            )
            if self.active_pipeline == "WEFAX"
            else "",
            athens_enabled=bool(self.plan.get("athens_enabled", True)) and self.requested_mode != "RTTY",
            chart_slots=self.effective_slots(self.upcoming_wefax_family()),
            doubtful_slots=self.doubtful_slots(self.upcoming_wefax_family(), now),
            satisfied_slots=self.satisfied_slots(self.upcoming_wefax_family(), now),
            pref_satisfied=self.satisfied_slots(self.preferred_family(), now),
            **self._other_family_slots(now, chart_drawing),
            received_recent=self.received_recent_labels(),
            preferred_family=self.preferred_family(),
            pref_slots=self.effective_slots(self.preferred_family()),
            athens_unconfirmed=mono < float(getattr(self, "ath_unconfirmed_until_mono", 0.0) or 0.0),
            chart_from_start=bool(getattr(self.app, "rx_sheet_had_start", True)),
            chart_reliable_pct=self._chart_reliable_pct(),
            chart_signal_recent=self.active_pipeline == "WEFAX"
            and mono - float(getattr(self, "chart_signal_seen_mono", -1e9) or -1e9) < 180.0,
        )
        if self.requested_mode == "WEFAX":
            self.scheduler.rtty_enabled = False
        else:
            self.scheduler.rtty_enabled = bool(self.plan["rtty_enabled"])
        d = self.scheduler.decide(st)
        if d.action == "GO_WEFAX" and self.maybe_rtty_relief(st, d.reason, now, mono):
            return
        if d.action == "STAY" and self.maybe_rtty_quality_relief(st, now, mono):
            return
        hold = self.manual_hold_active(mono)  # évalué à chaque tour : la limite de 45 min libère à l'heure
        if d.action != "STAY" and hold:
            # 2.11.0 — choix opérateur (bouton « Stations ») : pas de changement de fréquence automatique
            d = Decision("STAY", f"Choix opérateur {self.operator_choice['station']} maintenu (au lieu de : {d.reason})")
        self.last_decision = d.reason
        # 2.8.9 — chaque changement de décision est écrit au journal : on saura toujours POURQUOI le poste
        # reste en RTTY (ou en WEFAX)
        # 2.34.0 — « Aucune carte depuis 57 min », puis 58, 59… : même décision, une seule ligne (nuit du 21/12)
        key = (self.active_pipeline, d.action, re.sub(r"\d+ (min|s)\b", "", d.reason))
        if key != getattr(self, "_last_logged_decision", None):
            self._last_logged_decision = key
            self.app.log_event(f"🤖 AUTOMATISME [{self.active_pipeline}] {d.action} — {d.reason}")
        if d.action == "STAY":
            if self.active_pipeline == "WEFAX" and not hold and not chart_drawing:
                try:  # 2.33.0 — avant une carte DWD, écoute comparée des fréquences sœurs (stabilité comprise)
                    if self.maybe_prechart(now, chart_drawing) or self.maybe_fading_check(now, chart_drawing):
                        self.current_activity = "SCAN"
                        return
                except Exception as _exc:
                    note_swallowed("hybrid.arbiter:prechart", _exc)
            if self.active_pipeline == "WEFAX":
                self.current_activity = "RECEPTION_WEFAX" if chart_drawing else "SURVEILLANCE"
            else:
                self.current_activity = "RECEPTION_RTTY"
            return
        if d.action == "GO_RTTY":
            self.start_rtty_item(d.item, d.reason)
        elif d.action == "NEXT_RTTY":
            self.continue_with_item(d.item, d.reason)
        elif d.action == "GO_WEFAX":
            self.end_rtty_and_return(d.reason)
        elif d.action == "VEILLE":
            if not self.plan.get("veille_enabled", True):
                self.scheduler.last_veille = mono
                return
            if not quiet_gap:
                return  # uniquement dans le temps mort après un STOP (ou sans carte depuis 5 min)
            self.run_veille(None, reason=d.reason)
        elif d.action in ("GO_ATHENS", "LEAVE_ATHENS"):
            # 2.8.7 — bascule de famille WEFAX (jamais pendant une carte : décidé seulement hors tracé)
            go = d.action == "GO_ATHENS"
            # 2.9.3 — en quittant Athènes : famille de référence (DWD) et sa meilleure fréquence, plus Northwood
            fam = "ATH" if go else self.preferred_family()
            self.app.log_event(f"🏛️ {d.reason}.")
            if go:
                target = 8105.0 if self._is_day(now) else 4481.0
                self._ath_check_pending = True
            else:
                st_best = self.best_family_station(fam)
                target = float(st_best["freq"]) if st_best else (13882.5 if self._is_day(now) else 7880.0)
            self.wefax_return_freq_khz = target
            if self.app.radio.port_open and self.app.radio.handshake_ok:
                self.app.radio.set_wefax_frequency(target, apply_usb_offset=True)
            else:
                self.app.radio.actual_freq_khz = float(target)
            self.app.radio.update_station_metadata_by_freq(float(target))
            self.app.sync_radio_view()
            self.scheduler.last_wefax_recheck = mono
            if self.app.radio.handshake_ok and self.app.audio_live_connected:
                # 2.9.3 — contrôle forcé : juste après le QSY, l'indice de qualité décrit encore l'ancienne
                # station (le 19/11 à 08:43, « Qualité déjà optimale sur SVJ4 (79 %) » venait de DDK3)
                self.trigger_targeted_wefax_prescan(fam, "ATH" if go else "RETOUR", "maintenant", force=True)
        elif d.action == "WEFAX_RECHECK":
            self.scheduler.last_wefax_recheck = mono
            cur = get_wefax_station_by_freq(float(getattr(self.app.radio, "actual_freq_khz", 0.0)))
            cur_fam = cur["family"] if cur else "DWD"
            fam = self.recheck_family(cur_fam, now)
            # 2.9.5 — changement de famille : arriver juste avant l'heure de la carte suivante de cette famille
            # pour la prendre dès son START (le 19/11 à 11:56, arrivée sur Northwood au milieu d'une carte)
            if fam != cur_fam:
                nxt = self._next_family_slot(fam, now)
                if nxt is not None:
                    lead = self.COMPARED_ARRIVAL_LEAD_S if fam in self.PRECHART_FAMILIES else self.FAMILY_ARRIVAL_LEAD_S
                    wait_s = (nxt - now).total_seconds() - lead
                    if wait_s > 20:
                        self._defer_recheck(mono, wait_s)
                        self.app.log_event(
                            f"⏳ Contrôle de {fam} reporté à {now + timedelta(seconds=wait_s):%H:%M:%S} UTC : arrivée "
                            f"juste avant la carte de {nxt:%H:%M} pour la recevoir entière."
                        )
                        return
            self.app.log_event(f"🔁 {d.reason} ({fam}" + (f", depuis {cur_fam}" if fam != cur_fam else "") + ").")
            self.trigger_targeted_wefax_prescan(fam, "CONTROLE", "maintenant")
        elif d.action == "GO_OTHER":
            # 2.48.0 — pas de scan : Northwood coupe sa porteuse entre deux cartes, il ne trouverait rien et reviendrait. La
            # fréquence vient de l'historique des cartes et de la prévision ; sans START, le contrôle ordinaire ramène le poste
            self.app.log_event(f"🗓️ {d.reason}.")
            st_best = self.best_family_station(st.other_family)
            if st_best is None:
                return
            target = float(st_best["freq"])
            self.wefax_return_freq_khz = target
            if self.app.radio.port_open and self.app.radio.handshake_ok:
                self.app.radio.set_wefax_frequency(target, apply_usb_offset=True)
            else:
                self.app.radio.actual_freq_khz = target
            self.app.radio.update_station_metadata_by_freq(target)
            self.app.sync_radio_view()
            self.scheduler.last_wefax_recheck = mono
        elif d.action == "GO_FAMILY":
            # 2.9.1 — retour sur la famille de référence avant l'heure de sa carte
            fam = self.preferred_family()
            self.app.log_event(f"🗓️ {d.reason}.")
            # 2.9.5 — carte prise en cours de route encore en tracé : archivée (fragment ou carte) avant le QSY
            if (
                int(getattr(self.app, "rx_current_line", 0) or 0) > 100
                and not getattr(self.app, "waiting_after_stop", False)
                and hasattr(self.app, "finish_current_chart")
            ):
                try:
                    self.app.finish_current_chart("Carte prise en cours de route, cédée à la carte " + fam)
                    self.app.clear_sheet()
                    self.app.waiting_after_stop = True
                except Exception as exc:
                    self.app.log_event("Archivage avant retour " + fam + " : " + repr(exc))
            st_best = self.best_family_station(fam)
            target = float(st_best["freq"]) if st_best else (13882.5 if self._is_day(now) else 7880.0)
            self.wefax_return_freq_khz = target
            if self.app.radio.port_open and self.app.radio.handshake_ok:
                self.app.radio.set_wefax_frequency(target, apply_usb_offset=True)
            else:
                self.app.radio.actual_freq_khz = float(target)
            self.app.radio.update_station_metadata_by_freq(float(target))
            self.app.sync_radio_view()
            self.scheduler.last_wefax_recheck = mono
            if self.app.radio.handshake_ok and self.app.audio_live_connected:
                self.trigger_targeted_wefax_prescan(fam, "PROGRAMME", "avant la carte", force=True)

    def _defer_recheck(self, mono, wait_s):
        """2.27.1 — contrôle d'une autre famille repoussé de `wait_s` secondes (arrivée juste avant sa carte).
        Le report n'est pas un contrôle : la série de contrôles sans résultat n'augmente pas. Le prochain
        contrôle part quand `recheck_interval()` s'est écoulé depuis `last_wefax_recheck` ; le report doit donc
        utiliser cet intervalle (8, 16 ou 32 min selon la série), pas les 8 min de base. Nuit du 12 au 13/12
        chez F4NMK : contrôle de Northwood reporté à 22:58:30, fait à 23:06:36 (8 min trop tard, intervalle de
        16 min), reporté de nouveau, et ainsi de suite jusqu'à 23:58 : aucune carte de Northwood n'a pu être
        prise pendant le silence nocturne du DWD (22:12 à 04:30)."""
        sch = self.scheduler
        sch.recheck_streak = max(0, int(getattr(sch, "recheck_streak", 0)) - 1)
        sch.last_wefax_recheck = mono + float(wait_s) - sch.recheck_interval()

    def plan_summary(self, n=3, now=None):
        """(ligne « maintenant », ligne « ensuite ») pour l'interface."""
        now = now or datetime.now(timezone.utc)
        if self.veille_active:
            cur = "Veille de propagation en cours"
        elif self.active_pipeline == "RTTY":
            st = self.active_rtty_station
            it = self.current_item
            if it is not None and it.program == "OPERATEUR":
                what = "station choisie par l'opérateur"
            elif it is not None:
                what = f"{it.label} · choix automatique"
            elif self.requested_mode == "BULLETINS":
                what = "mode Bulletins : en attente du bulletin suivant (fréquence choisie automatiquement)"
            else:
                what = "écoute en cours"
            cur = f"RTTY {st['id']} {st['freq']:.1f} kHz · {what}"
        else:
            lines = int(getattr(self.app, "rx_current_line", 0))
            drawing = lines >= 3 and not getattr(self.app, "waiting_after_stop", False)
            if drawing:
                cur = f"Carte WEFAX en cours ({lines} lignes)"
            else:
                # 2.12.0 — afficher la prochaine carte avec compte à rebours
                # 2.14.0 — ajouter la station sur laquelle elle est attendue
                try:
                    delay_sec, code, desc, when_str, fam, _elapsed = self.get_next_wefax_countdown(now)
                    if delay_sec is not None and delay_sec >= 0:
                        mins = int(delay_sec // 60)
                        if mins <= 0:
                            countdown = "imminente"
                        elif mins == 1:
                            countdown = "dans 1 min"
                        else:
                            countdown = f"dans {mins} min"
                        short_desc = desc if len(desc) <= 50 else desc[:47] + "…"
                        # Station en cours d'écoute (id + fréquence)
                        st_id = getattr(getattr(self, "app", None), "radio", None)
                        st_id = getattr(st_id, "active_station_id", None) if st_id else None
                        st_id = st_id or fam or ""
                        actual_khz = getattr(getattr(self, "app", None), "radio", None)
                        actual_khz = getattr(actual_khz, "actual_freq_khz", None) if actual_khz else None
                        # 2.17.1 — la fréquence écoutée n'est montrée que si la carte vient de cette famille : le
                        # 01/12, « Northwood — Analyse de surface … · DDH3 3.855 MHz » laissait croire que Northwood
                        # émettait sur 3855 kHz
                        cur_st = get_wefax_station_by_freq(float(actual_khz or 0.0))
                        if fam and cur_st is not None and cur_st.get("family") != fam:
                            # 2.22.2 — seulement quand la famille suivie n'a plus de carte prévue
                            station_part = f" · autre station, poste sur {st_id}"
                        elif actual_khz and st_id and st_id not in ("MANUEL",):
                            station_part = f" · {st_id} {actual_khz / 1000:.3f} MHz"
                        elif st_id and st_id not in ("MANUEL",):
                            station_part = f" · {st_id}"
                        else:
                            station_part = ""
                        cur = f"⏱ {short_desc} [{code}]{station_part} · {countdown}"
                    else:
                        cur = "WEFAX : attente de la carte suivante"
                except Exception:
                    cur = "WEFAX : attente de la carte suivante"
        if self.manual_hold and self.requested_mode != "RELECTURE":
            # 2.21.3 — en MANUEL ou en pause, rien n'est automatique : le dire en tête, avec l'heure du retour
            since = getattr(self, "manual_since", None)
            left = self.MANUAL_MODE_MAX_S - (time.monotonic() - since) if since is not None else self.MANUAL_MODE_MAX_S
            back = (now + timedelta(seconds=max(0.0, left))).strftime("%H:%M")
            what = "Mode MANUEL" if self.requested_mode == "MANUEL" else "Pause manuelle"
            return (f"⏸ {what} : aucune bascule automatique · {cur}",
                    f"Retour automatique au mode HYBRIDE à {back} UTC sans action de votre part")
        entries = self.upcoming_entries(now, n=n + 2)
        if entries:
            later = " · ".join(entries)
        elif self.requested_mode == "WEFAX":
            later = "Mode cartes seules : aucun bulletin texte planifié"
        else:
            later = "Aucun bulletin d'intérêt dans les 4 h (voir Réglages › Plan de réception)"
        return cur, later

    def preferred_family(self):
        from wefax_station.core.schedules import PREFERRED_WEFAX_FAMILY

        return str(self.plan.get("wefax_famille_reference", PREFERRED_WEFAX_FAMILY) or PREFERRED_WEFAX_FAMILY)

    def preferred_chart_soon(self, now=None, before_s=1800, after_s=600):
        """Carte de la famille de référence commencée il y a moins de `after_s` ou prévue dans `before_s`."""
        from wefax_station.core.schedules import chart_slots_around

        now = now or datetime.now(timezone.utc)
        slots = self.effective_slots(self.preferred_family())
        done = self.satisfied_slots(self.preferred_family(), now)  # 2.48.0
        soon = [s for s in chart_slots_around(slots, now, before_s=before_s, after_s=after_s)
                if (s[0].hour, s[0].minute) not in done]
        return soon[0] if soon else None

    def recheck_family(self, cur_fam, now=None):
        """2.9.1 — famille à contrôler après 8 min sans carte.

        Carte de référence (DWD) en cours ou prévue dans les 30 min : on contrôle le DWD, même depuis une autre
        famille (avant : seulement la famille courante, d'où le poste resté sur Northwood le 18/11). Sinon, dans
        un trou du programme DWD (22:12-04:30 par exemple), on contrôle Northwood, qui émet 24 h/24."""
        pref = self.preferred_family()
        if cur_fam == "ATH":
            return cur_fam
        if self.preferred_chart_soon(now) is not None:
            return pref
        return "GYA" if cur_fam == pref else cur_fam

    def upcoming_wefax_family(self):
        if self.active_pipeline == "WEFAX":
            cur = get_wefax_station_by_freq(float(getattr(self.app.radio, "actual_freq_khz", 0.0)))
            if cur:
                return cur.get("family", "DWD")
        st = get_wefax_station_by_freq(float(getattr(self, "wefax_return_freq_khz", 0.0) or 0.0))
        return (st or {}).get("family", "DWD")

    def upcoming_entries(self, now=None, n=5):
        """2.9.0 — prochains bulletins d'intérêt ET prochaines cartes, dans l'ordre des heures (UTC).

        Jusqu'en 2.8.9, « Ensuite : » ne citait que les bulletins texte ; les cartes à venir n'y figuraient pas."""
        from wefax_station.core.schedules import chart_short_label, upcoming_charts

        now = now or datetime.now(timezone.utc)
        ev = []
        if self.scheduler.rtty_enabled:
            for it in self.scheduler.next_items(now, n=n):
                ev.append((it.start, 1, f"{it.start:%H:%M} {it.label}"))
        if self.requested_mode != "BULLETINS":
            fam = self.upcoming_wefax_family()
            slots = self.effective_slots(fam)
            # 2.14.0 — préciser la station attendue pour chaque carte à venir
            # Priorité : station meilleure dans la table de propagation ; sinon station JOUR/NUIT de la famille
            from wefax_station.core.stations import get_wefax_stations_by_family, primary_station_id  # noqa: PLC0415
            prop = getattr(self, "prop", None)
            if prop is not None and fam:
                ids = [s["id"] for s in get_wefax_stations_by_family(fam)]
                # 2.27.11 — pas de station prévue fermée dans le bandeau (« 21:00 glaces [DDK6] » le 13/12 à 20:55)
                open_ids = [i for i in ids if not self._forecast_closed(i)] or ids
                best_st = prop.best(open_ids, max_age_s=3600) or primary_station_id(fam)
            else:
                best_st = primary_station_id(fam) if fam else ""
            st_suffix = f" [{best_st}]" if best_st else ""
            # 2.49.1 — une station muette n'est pas « mesurée » : le 29/12 à midi, trois cartes de Northwood annoncées sur
            # GYA1 (2 618,5 kHz), dernière fréquence scannée sans rien entendre
            top = prop.best(open_ids, max_age_s=3600) if (prop is not None and fam) else None
            measured = top is not None and bool(getattr(prop.get(top), "active", False))
            for t, code, desc in upcoming_charts(slots, now, horizon_min=240, n=3):
                suffix = st_suffix
                if not measured:  # 2.26.0 — sans mesure récente : station prévue pour l'heure de la carte
                    fp = self.forecast_pick(ids, t, margin_db=0.0) if fam else None
                    suffix = f" [{fp[0]}]" if fp else st_suffix
                ev.append((t, 0, f"{t:%H:%M} {chart_short_label(code, desc)}{suffix}"))
        ev.sort(key=lambda e: (e[0], e[1]))
        return [txt for _, _, txt in ev[:n]]

    # ------------------------------------------------------------------ bascules
    def start_rtty_item(self, item, reason):
        # 2.8.6 — bulletin DWD ignoré si toutes ses fréquences ont été mesurées muettes récemment : le
        # 17/11 à 02:59, le poste est parti sur DDK9 (9 %) pour un texte illisible et la carte GYA de 03:00
        # a été perdue entière. Les créneaux NAVTEX sont toujours écoutés.
        weak_listen = False
        if not item.is_navtex:
            ids = self.program_station_ids(programs=(item.program,))
            recent = [self.prop.get(i) for i in ids]
            recent = [e for e in recent if e is not None and e.age_s() <= 45 * 60]
            if recent and len(recent) == len(ids) and max(e.quality for e in recent) < 15:
                # 2.19.0 — nuit du 01/12 : DDK2, DDH7 et DDK9 mesurés à 5 % par la veille (quelques secondes par
                # fréquence) et tous les bulletins de la nuit ignorés, alors que DDH7 avait été reçu la nuit
                # précédente. On n'ignore plus le bulletin que si une carte commence dans les 6 min ; sinon le
                # poste l'écoute quand même (la mesure courte peut tomber dans un creux de fading) : une carte qui
                # commence plus tard interrompt le bulletin (cartes prioritaires, règle du 28/11).
                chart_at = self._chart_during(item)
                best_q = max(e.quality for e in recent)
                if chart_at is not None:
                    self.done_items.add(item.key)
                    self.app.log_event(
                        f"⏭️ {item.describe()} ignoré : aucune fréquence du programme audible (meilleure mesure "
                        f"{best_q} % il y a moins de 45 min) et carte à {chart_at:%H:%M} — les cartes continuent."
                    )
                    return
                self.app.log_event(
                    f"📠 {item.describe()} : fréquences mesurées faibles (meilleure {best_q} %), mais aucune carte "
                    "dans les 6 min — écoute quand même (une carte qui commence l'interrompra)."
                )
                weak_listen = True
        weak_pick = self._weak_program_pick(ids) if weak_listen else None
        self.current_item = item
        self._item_chars_start = len(self.rtty_raw_buffer or "")
        self._reset_rtty_tracking()
        if weak_pick is not None:
            # 2.27.10 — la raison dite est celle du choix réel : le 13/12 à 17:14, DDH7 venait de la prévision de
            # propagation, pas de la règle jour / nuit qu'annonçait le journal
            why = getattr(self, "_weak_pick_why", "") or "fréquence choisie selon l'heure"
            self.switch_to_rtty_pipeline(self._rtty_station(weak_pick), reason=f"{reason} — {weak_pick} : "
                                         f"toutes les mesures sont faibles, {why}")
            self._reset_rtty_tracking()
            return
        if item.is_navtex:
            st = self._rtty_station(item.program)
            if st is not None:
                self.switch_to_rtty_pipeline(st, reason=reason)
            return
        ids = self.program_station_ids(programs=(item.program,))
        best = self.prop.best(ids, max_age_s=1800)
        e = self.prop.get(best) if best else None
        if e is not None and not e.active and e.quality < self.WEAK_QUALITY_PCT:
            # 2.34.0 — mesures au niveau du bruit : la prévision (ou l'heure) choisit. Le 22/12 à 05:14, DDK9 « retenu
            # d'après la table de propagation (5 %) » alors que la MUF était à 5,8 MHz
            sid = self._weak_program_pick(ids)
            if sid is not None:
                self.switch_to_rtty_pipeline(self._rtty_station(sid), reason=f"{reason} — {sid} : mesures au niveau "
                                             f"du bruit, {getattr(self, '_weak_pick_why', '')}")
                self._reset_rtty_tracking()
                return
        if best:
            self.switch_to_rtty_pipeline(
                self._rtty_station(best),
                reason=f"{reason} — {best} retenu d'après la table de propagation ({e.quality} %, "
                f"mesuré il y a {int(e.age_s() // 60)} min)",
            )
        else:
            # 2.8.9 — station vue forte sur le spectre il y a moins de 5 min : pas besoin de scan
            # 2.40.1 — « net » ne suffit plus. Le 27/12 à 10:18, DDH7 pris sans mesure sur un seul relevé à +16, alors
            # que ses relevés allaient de -6 à +22 : bulletin reçu à 43 %, et DDK9, hors du spectre affiché, mesurée à
            # 100 % dix minutes plus tard. Il faut une porteuse forte ET régulière ; sinon on compare les fréquences.
            hint = self.app.spectral_best(ids, min_contrast=20) if hasattr(self.app, "spectral_best") else None
            if hint is not None and not self._spectral_steady(hint[0]):
                hint = None
            if hint is not None:
                sid, r = hint
                self.switch_to_rtty_pipeline(
                    self._rtty_station(sid),
                    reason=f"{reason} — {sid} vu {r['label']} sur le spectre ({r['contrast']:+.0f}, il y a "
                    f"{int((time.time() - r['ts']) // 60)} min) : pris sans scan",
                )
                self._reset_rtty_tracking()
                return
            self.app.log_event(f"📠 {reason} — mesure des fréquences du programme avant la bascule.")
            self.trigger_rtty_frequency_scan(station_ids=ids)
        self._reset_rtty_tracking()

    def _spectral_steady(self, sid, now=None):
        """2.40.1 — station régulière sur le spectre : médiane des relevés du dernier quart d'heure ≥ 15."""
        now = time.time() if now is None else now
        vals = [c for ts, c in (getattr(self.app, "spectral_hist", {}) or {}).get(sid, []) if now - ts <= 900]
        return not vals or float(np.median(vals)) >= 15.0

    def _weak_program_pick(self, ids, now=None):
        """Toutes les fréquences d'un programme mesurées faibles : la nuit (17-07 UTC) la plus basse passe le mieux,
        le jour la plus haute (même règle que la relève des cartes DWD)."""
        stations = [s for s in (self._rtty_station(i) for i in ids) if s is not None]
        if not stations:
            return None
        fp = self.forecast_pick([s["id"] for s in stations], now, margin_db=0.0)  # 2.26.0
        if fp is not None:
            self._weak_pick_why = fp[1]
            return fp[0]
        hour = (now or datetime.now(timezone.utc)).hour
        night = hour >= 17 or hour < 7
        pick = min(stations, key=lambda s: s["freq"]) if night else max(stations, key=lambda s: s["freq"])
        self._weak_pick_why = "fréquence choisie selon l'heure (nuit : la plus basse ; jour : la plus haute)"
        return pick["id"]

    WEAK_BULLETIN_CHART_GAP_S = 6 * 60
    WEAK_QUALITY_PCT = 15  # 2.34.0 — en dessous, une mesure RTTY n'est que du bruit

    # ---------------------------------------------------------------- 2.34.0 : relève d'un bulletin RTTY
    # Nuit du 21 au 22/12 chez F4NMK : dix bulletins sur dix abandonnés après 1 à 2 min de silence sur UNE fréquence,
    # sans carte à venir. Les fréquences d'un programme du DWD (DDK2, DDH7, DDK9) diffusent le même texte au même
    # instant : avant d'abandonner, on les mesure toutes et on passe sur celle qui porte ; sinon on patiente.
    RTTY_RELIEF_MAX = 3
    RTTY_RELIEF_CHART_GAP_S = 150.0

    def maybe_rtty_relief(self, st, reason, now, mono):
        """Silence pendant un bulletin d'intérêt : essai des autres fréquences du programme au lieu du retour aux
        cartes. Rend True si l'essai est lancé (ou en cours)."""
        it = st.current_item
        if (
            self.active_pipeline != "RTTY"
            or it is None
            or it.is_navtex
            or it.program == "OPERATEUR"
            or not reason.startswith(("Plus de signal RTTY", "Aucun signal RTTY"))
            or st.rtty_end_marker
            or now >= it.end
            or (now - it.start).total_seconds() > 15 * 60
            or self.manual_hold_active(mono)
            or getattr(self.app, "connection_busy", False)
        ):
            return False
        key, n = self.__dict__.get("_rtty_relief", (None, 0))
        n = n if key == it.key else 0
        if n >= self.RTTY_RELIEF_MAX:
            return False
        nxt = self._next_family_slot(self.upcoming_wefax_family(), now)
        if nxt is not None and (nxt - now).total_seconds() < self.RTTY_RELIEF_CHART_GAP_S:
            return False
        ids = self.program_station_ids(programs=(it.program,))
        if len(ids) < 2:
            return False
        self._rtty_relief = (it.key, n + 1)
        self.run_rtty_relief(ids, it, n + 1)
        return True

    # 2.40.1 — bulletin reçu mais abîmé : même idée. Au banc HF, plus de 8 % de caractères douteux correspond à 8 %
    # d'erreurs ou plus. L'essai coûte une dizaine de secondes de texte : deux au plus, à 3 min d'écart, et le poste
    # ne reste ailleurs que si l'autre fréquence est nettement meilleure.
    RTTY_POOR_PCT = 8.0
    RTTY_POOR_WINDOW_S = 60.0
    RTTY_POOR_MIN_CHARS = 150
    RTTY_POOR_MAX = 2
    RTTY_POOR_GAP_S = 180.0
    RTTY_POOR_GAIN = 15  # points de qualité

    def rtty_doubt_pct(self, mono):
        """Part de caractères douteux sur la dernière minute (None si trop peu de texte ou décodeur réinitialisé)."""
        acc, unc = int(self.rtty.accepted_chars), int(self.rtty.uncertain_chars)
        hist = self.__dict__.setdefault("_rtty_doubt", [])
        key = self.active_rtty_station["id"]
        if hist and (hist[-1][3] != key or acc < hist[-1][1]):
            hist.clear()
        hist.append((mono, acc, unc, key))
        while len(hist) > 2 and mono - hist[1][0] >= self.RTTY_POOR_WINDOW_S:
            hist.pop(0)
        n = acc - hist[0][1]
        return 100.0 * (unc - hist[0][2]) / n if n >= self.RTTY_POOR_MIN_CHARS else None

    def maybe_rtty_quality_relief(self, st, now, mono):
        """Bulletin d'intérêt très abîmé : comparaison des fréquences du programme (même texte au même instant)."""
        it = st.current_item
        if self.active_pipeline != "RTTY" or it is None or it.is_navtex or it.program == "OPERATEUR":
            self.__dict__.pop("_rtty_doubt", None)
            return False
        doubt = self.rtty_doubt_pct(mono)
        if (
            doubt is None
            or doubt < self.RTTY_POOR_PCT
            or st.rtty_end_marker
            or (it.end - now).total_seconds() < 120
            or self.manual_hold_active(mono)
            or getattr(self.app, "connection_busy", False)
            or getattr(self.app, "carrier_scan_active", False)
        ):
            return False
        key, n, last = self.__dict__.get("_rtty_poor", (None, 0, -1e9))
        n = n if key == it.key else 0
        if n >= self.RTTY_POOR_MAX or mono - last < self.RTTY_POOR_GAP_S:
            return False
        nxt = self._next_family_slot(self.upcoming_wefax_family(), now)
        if nxt is not None and (nxt - now).total_seconds() < self.RTTY_RELIEF_CHART_GAP_S:
            return False
        ids = self.program_station_ids(programs=(it.program,))
        if len(ids) < 2:
            return False
        self._rtty_poor = (it.key, n + 1, mono)
        self.__dict__.pop("_rtty_doubt", None)
        self.run_rtty_relief(ids, it, n + 1, doubt=doubt)
        return True

    def run_rtty_relief(self, ids, item, attempt, doubt=None):
        origin = self.active_rtty_station
        if origin["id"] not in ids:
            ids = [origin["id"]] + list(ids)
        ids = self.order_ids_by_band(ids, float(origin["freq"]))
        self.veille_active = True
        self.app.carrier_scan_active = True
        self.scan_started_mono = time.monotonic()
        why, limit = ("Silence", self.RTTY_RELIEF_MAX) if doubt is None else (
            f"Texte abîmé ({doubt:.0f} % de caractères douteux)", self.RTTY_POOR_MAX)
        self.app.log_event(
            f"🛟 {why} sur {origin['id']} pendant le bulletin de {item.start:%H:%M} UTC : mesure de {', '.join(ids)} "
            f"(même texte au même instant ; essai {attempt}/{limit})."
        )
        todo = list(ids)

        def step():
            if todo and not getattr(self.app, "closing", False):
                self.measure_quick(todo.pop(0), step, label="RELÈVE RTTY")
                return
            try:
                finish()
            finally:
                self.veille_active = False
                self.app.carrier_scan_active = False
                self.app.set_busy_state(False)

        def finish():
            best = self.prop.best(ids, max_age_s=60)
            e = self.prop.get(best) if best else None
            found = e is not None and e.active
            if doubt is None:
                sid = best if found else (self._weak_program_pick(ids) or origin["id"])
            else:
                here = self.prop.get(origin["id"])
                base = here.quality if here is not None and here.active else 0
                found = found and best != origin["id"] and e.quality >= base + self.RTTY_POOR_GAIN
                sid = best if found else origin["id"]
            target = self._rtty_station(sid) or origin
            self.app.radio.set_wefax_frequency(target["freq"], apply_usb_offset=True)
            self.flush_audio_backlogs()
            self.active_rtty_station = target
            self.rtty_nosig_since = time.monotonic()  # nouvelle attente ; le texte déjà reçu est gardé
            self.app.sync_radio_view()
            detail = " · ".join(f"{i} {self.prop.get(i).quality} %" for i in ids if self.prop.get(i) is not None)
            self.app.log_event(
                f"🛟 Relève du bulletin : {detail} → " + (
                    f"{sid} porte, le bulletin continue sur {target['freq']:.1f} kHz." if found
                    else f"rien de nettement meilleur, retour sur {sid} ({target['freq']:.1f} kHz)." if doubt is not None
                    else f"rien de reconnu, attente sur {sid} ({target['freq']:.1f} kHz) : aucune carte à venir."
                )
            )

        step()

    def _chart_during(self, item):
        """Heure de la prochaine carte de la famille écoutée si elle commence dans les 6 min (le bulletin n'aurait
        pas le temps d'être reçu), sinon None. En cas de doute (programme illisible), on suppose une carte."""
        if self.requested_mode == "BULLETINS":
            return None
        now = datetime.now(timezone.utc)
        try:
            nxt = self._next_family_slot(self.upcoming_wefax_family(), now)
        except Exception:
            return item.start
        if nxt is not None and nxt <= now + timedelta(seconds=self.WEAK_BULLETIN_CHART_GAP_S):
            return nxt
        return None

    def continue_with_item(self, item, reason):
        """Bulletin d'intérêt suivant juste après un NNNN : on reste sur la même fréquence si c'est le
        même programme, sinon on passe par le choix de fréquence habituel."""
        if self.current_item is not None:
            self.done_items.add(self.current_item.key)
            self._record_text_station_result(self.current_item)
        same = (
            self.current_item is not None
            and not item.is_navtex
            and item.program == self.current_item.program
            and self.active_pipeline == "RTTY"
        )
        self.app.log_event(f"📠 {reason}" + (" — même fréquence." if same else ""))
        if (
            not same
            and self.active_pipeline == "RTTY"
            and len(self.rtty_segment.strip()) >= 45
            and self.rtty.last_metrics.get("lexical_quality", 0.0) >= 0.4
        ):
            # le message en cours (sans NNNN) est archivé avant de changer de station
            self.save_current_rtty_bulletin(trigger_reason="Changement de créneau", text=self.rtty_segment)
            self.rtty_segment = ""
        if same:
            self.current_item = item
            self._item_chars_start = len(self.rtty_raw_buffer or "")
            head = self.__dict__.get("_after_end", "")
            self._adopted_key = item.key if head else None
            self._reset_rtty_tracking()
            self._bulletin_head = head  # 2.50.1 — le bulletin adopté a déjà commencé
            self._chars_since_zczc = len(head)
            return
        self.start_rtty_item(item, reason)

    def _record_text_station_result(self, item, now=None):
        """2.9.2 — bilan du créneau pour la station : réussite (≥ 40 caractères), échec (créneau écouté jusqu'au
        bout sans texte) ou non concluant (créneau écourté). Journalise la mise en sommeil et la reprise."""
        from wefax_station.hybrid.text_station_health import STATION_NAMES, station_key

        health = getattr(self, "text_health", None)
        key = station_key(item)
        if health is None or key is None:
            return None
        now = now or datetime.now(timezone.utc)
        buf = self.rtty_raw_buffer or ""
        start = int(getattr(self, "_item_chars_start", 0) or 0)
        chars = len(buf[start:].strip()) if 0 <= start <= len(buf) else len(buf.strip())
        complete = now >= item.end - timedelta(seconds=90)
        res = health.record(key, chars, complete=complete)
        name = STATION_NAMES.get(key, key)
        if res == "SOMMEIL":
            self.app.log_event(
                f"💤 [STATIONS TEXTE] {name} : aucun texte sur plusieurs créneaux complets — mise en sommeil "
                f"({health.status_text(key)}). Les cartes restent prioritaires ; Réglages › Plan de réception pour "
                "la réactiver."
            )
        elif res == "REPRISE":
            self.app.log_event(f"✅ [STATIONS TEXTE] {name} reçue à nouveau : station réactivée.")
        elif res == "ECHEC":
            self.app.log_event(f"ℹ️ [STATIONS TEXTE] {name} : créneau sans texte ({health.status_text(key)}).")
        return res

    def _chart_reliable_pct(self):
        """2.11.0 — % de lignes fiables de la carte en cours (None avant 2 min de tracé)."""
        app = self.app
        traced = int(getattr(app, "_chart_traced_lines", 0) or 0)
        if traced < 240:
            return None
        return 100.0 * int(getattr(app, "_chart_valid_lines", 0) or 0) / traced

    def reception_history(self):
        """2.15.3 — qualité des cartes par fréquence et par heure, apprise sur les fiches de l'opérateur."""
        from wefax_station.core.reception_history import ReceptionHistory

        try:
            root = Path(self.workspace.operator_dir()) / "receptions"
        except Exception:
            root = None
        h = getattr(self, "_reception_history", None)
        if h is None or h.root != root:
            h = self._reception_history = ReceptionHistory(root)
        try:
            h.reload()
        except Exception as _exc:
            note_swallowed("hybrid.arbiter:2167", _exc)
        return h

    def best_wefax_return(self):
        fam_st = get_wefax_station_by_freq(self.wefax_return_freq_khz)
        fam = fam_st["family"] if fam_st else "DWD"
        return self.best_family_station(fam)

    def end_rtty_and_return(self, reason):
        st = self.active_rtty_station
        if self.current_item is not None:
            self.done_items.add(self.current_item.key)
            self._record_text_station_result(self.current_item)
        try:
            rel = WeatherReliabilityEstimator.compute_rtty_reliability(self.rtty, self.rtty_raw_buffer)
            if len(self.rtty_raw_buffer.strip()) >= 40:
                self.prop.update(
                    st["id"],
                    st["freq"],
                    "NAVTEX" if "NAVTEX" in st.get("protocol", "") else "RTTY",
                    rel["score_pct"],
                    True,
                    rel.get("label", ""),
                    source="réception",
                )
                self.prop.save()
        except Exception as _exc:
            note_swallowed("hybrid.arbiter:2277", _exc)
        # 2.9.0 — le bulletin est archivé dans switch_to_wefax_pipeline : on garde son créneau sous la main
        self._ending_item = self.current_item
        self.current_item = None
        best = self.best_wefax_return()
        if best is not None:
            self.wefax_return_freq_khz = float(best["freq"])
            self.wefax_return_station = best["id"]
            why = getattr(self, "last_family_choice_reason", "")
            if why:
                self.app.log_event(f"📡 Retour aux cartes sur {best['id']} ({best['freq']} kHz) : {why}.")
        try:
            self.switch_to_wefax_pipeline(reason=reason)
        finally:
            self._ending_item = None

    # ------------------------------------------------------------------ propagation
    @staticmethod
    def rtty_quality_pct(samples, freq_khz):
        med_score = float(np.median([x["score_db"] for x in samples]))
        med_m = float(np.median([x["mark_snr_db"] for x in samples]))
        med_s = float(np.median([x["space_snr_db"] for x in samples]))
        valid_cnt = sum(1 for x in samples if x["valid_fsk"])
        weighted = med_score + WeatherReliabilityEstimator.propagation_bonus_db(freq_khz)
        if valid_cnt >= 1:
            q = int(round(max(45.0, min(100.0, (weighted + 4.0) * 2.5))))
        else:
            q = int(round(max(5.0, min(25.0, max(med_m, med_s) * 1.5))))
        return q, valid_cnt >= 1, med_m, med_s, weighted

    def record_wefax_scan(self, station, tier, score, proxy_db):
        q = {3: 70 + int(min(29, max(0, score))), 2: 50, 1: 25}.get(int(tier), 5)
        status = {
            3: "carte reconnue",
            2: "modulation compatible",
            1: "porteuse seule",
            0: "rien d'exploitable",
        }
        if int(tier) <= 0 and self._silence_is_normal(station):
            return  # 2.49.1 — la mesure précédente, faite pendant une carte, reste valable
        self.prop.update(
            station["id"],
            station["freq"],
            "WEFAX",
            q,
            tier >= 2,
            (
                f"{status.get(int(tier), '?')} · {proxy_db:+.1f} dB"
                if proxy_db is not None
                else status.get(int(tier), "?")
            ),
            source="scan",
        )
        self.prop.save()

    # ------------------------------------------------------------------ choix manuel (2.11.0)
    # 2.11.1 — le choix opérateur a son propre attribut. En 2.11.0 il réutilisait « manual_hold », qui
    # existait déjà (pause manuelle / mode MANUEL) et qui bloque TOUT l'automatisme : le 24/11 après 22:22,
    # plus aucune décision ni aucun contrôle de fréquence de la nuit, et la limite de 45 min jamais atteinte.
    MANUAL_HOLD_MAX_S = 45 * 60
    # 2.21.3 — nuit du 02 au 03/12 chez F4NMK : à 21:17:08 la molette passée sur le sélecteur de mode a fait
    # HYBRIDE → WEFAX → BULLETINS → MANUEL en une seconde ; aucune carte jusqu'au matin (9 h). Une station
    # autonome ne reste pas en MANUEL (ou en pause) sans que l'opérateur s'en occupe : retour en HYBRIDE après
    # 60 min sans action (changement de mode, choix de station, pause).
    MANUAL_MODE_MAX_S = 60 * 60

    def _manual_timeout_check(self, mono=None):
        if not self.manual_hold or self.requested_mode == "RELECTURE":
            return False
        mono = time.monotonic() if mono is None else mono
        since = getattr(self, "manual_since", None)
        if since is None:
            self.manual_since = mono
            return False
        if mono - since < self.MANUAL_MODE_MAX_S:
            return False
        what = "Mode MANUEL" if self.requested_mode == "MANUEL" else "Pause manuelle"
        self.app.log_event(f"⏱ {what} depuis {int((mono - since) // 60)} min sans action de l'opérateur : "
                           "retour automatique au mode HYBRIDE (cartes + bulletins).")
        self.manual_hold = False
        self.manual_since = None
        self.set_requested_mode("HYBRIDE", user_initiated=False)
        return True

    def set_manual_hold(self, station_id):
        """Choix opérateur depuis le bouton « Stations » : l'automatisme ne change plus de fréquence jusqu'à la
        fin de la carte suivante (ou 45 min sans carte), ou jusqu'à « Rendre la main à l'automatique »."""
        if self.manual_hold:
            self.manual_since = time.monotonic()  # l'opérateur s'occupe du poste : le délai repart
        self.operator_choice = {
            "station": station_id,
            "since": time.monotonic(),
            "charts": int(getattr(self, "charts_received_count", 0)),
        }
        self.app.log_event(
            f"🖐 Choix opérateur : {station_id} gardé jusqu'à la fin de la carte suivante (automatisme suspendu)."
        )

    def release_manual_hold(self, reason="Main rendue à l'automatique"):
        if getattr(self, "operator_choice", None):
            self.operator_choice = None
            self.app.log_event(f"🤖 {reason} : l'automatisme reprend le choix des fréquences.")
            cb = getattr(self.app, "_on_manual_hold_changed", None)
            if cb:
                try:
                    cb()
                except Exception as _exc:
                    note_swallowed("hybrid.arbiter:2382", _exc)

    def manual_hold_active(self, mono=None):
        h = getattr(self, "operator_choice", None)
        if not h:
            return False
        mono = time.monotonic() if mono is None else mono
        if int(getattr(self, "charts_received_count", 0)) > h["charts"]:
            self.release_manual_hold("Carte suivante reçue sur le choix opérateur")
            return False
        if mono - h["since"] > self.MANUAL_HOLD_MAX_S:
            self.release_manual_hold("45 min sans carte sur le choix opérateur")
            return False
        return True

    def record_chart_received(self, station_id, freq_khz, pixels_pct):
        self.charts_received_count = int(getattr(self, "charts_received_count", 0)) + 1
        self.last_chart_station = (station_id, time.monotonic())
        self._record_forecast_check(station_id, pixels_pct)
        h = getattr(self, "_reception_history", None)
        if h is not None:
            h._loaded_at = 0.0  # la nouvelle fiche sera lue au prochain choix de fréquence
        if station_id and pixels_pct is not None:
            self.prop.update(
                station_id,
                freq_khz,
                "WEFAX",
                int(pixels_pct),
                True,
                f"carte reçue · {pixels_pct:.0f} % de pixels fiables",
                source="réception",
            )
            self.prop.save()

    LAST_CHART_KEEP_S = 5400.0

    def _record_forecast_check(self, station_id, pixels_pct):
        """2.26.0 — bilan de la prévision : pour chaque carte reçue, la station était-elle celle que la prévision
        conseillait ? (configuration/propagation_bilan.json, 300 dernières cartes ; affiché dans la fenêtre
        « Prévision de propagation »)."""
        try:
            from wefax_station.propagation.advisor import current

            adv = current()
            st = next((s for s in WEFAX_STATIONS if s["id"] == station_id), None)
            if adv is None or st is None or pixels_pct is None:
                return
            fam = [s for s in WEFAX_STATIONS if s["family"] == st["family"]]
            ranked = adv.rank(fam)
            if not ranked:
                return
            mine = next((fc for s, fc in ranked if s["id"] == station_id), None)
            path = Path(self.workspace.root_dir) / "configuration" / "propagation_bilan.json"
            try:
                data = json.loads(path.read_text(encoding="utf-8"))
            except Exception:
                data = []
            data.append({
                "utc": datetime.now(timezone.utc).isoformat(timespec="minutes"), "station": station_id,
                "pixels_fiables_pct": round(float(pixels_pct), 1), "conseillee": ranked[0][0]["id"],
                "verdict": mine["verdict"] if mine else "", "muf": round(mine["muf"], 2) if mine else None,
            })
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps(data[-300:], ensure_ascii=False, indent=0), encoding="utf-8")
        except Exception as _exc:
            note_swallowed("hybrid.arbiter:2447", _exc)

    TARGET_SLOT_SOON_MIN = 10

    def silent_family_fallback(self, origin_family, target_family, target_stations, now=None):
        """2.27.1 — contrôle d'une autre famille sans émission reconnue : revenir sur la famille d'origine
        n'a de sens que si elle émet bientôt. Nuit du 12 au 13/12 chez F4NMK : le DWD n'émet pas de 22:12 à
        04:30, le contrôle de Northwood (fait 90 s avant sa carte de 00:00, porteuse coupée entre deux cartes)
        ne trouvait rien et ramenait le poste sur DDH3, muet pour 4 h. Si la famille d'origine n'a aucune carte
        prévue dans l'heure et la famille contrôlée en a une dans les 10 min, le poste reste sur la famille
        contrôlée, à la fréquence de sa dernière carte reçue ou à celle conseillée par l'historique et la
        propagation (quiet_scan_choice). Le retour vers la famille de référence avant ses cartes (GO_FAMILY)
        n'est pas touché. Renvoie la station retenue ou None."""
        now = now or datetime.now(timezone.utc)
        if not origin_family or origin_family == target_family:
            return None
        if self._next_family_slot(origin_family, now) is not None:
            return None  # la famille d'origine émet dans l'heure : on y revient
        nxt = self._next_family_slot(target_family, now)
        if nxt is None or (nxt - now).total_seconds() > self.TARGET_SLOT_SOON_MIN * 60:
            return None
        ids = [s["id"] for s in target_stations]
        sid, why = self.quiet_scan_choice(ids)
        st = next((s for s in target_stations if s["id"] == sid), None)
        if st is None:
            return None
        self.app.log_event(
            f"🌙 {origin_family} n'a aucune carte prévue dans l'heure : sans émission reconnue, le poste restera sur "
            f"{target_family} {st['id']} ({st['freq']:.1f} kHz, {why}) pour la carte de {nxt:%H:%M} UTC."
        )
        return st

    def order_ids_by_band(self, ids, start_khz=None):
        """Identifiants de stations (WEFAX ou RTTY) remis dans l'ordre « une bande après l'autre »."""
        from wefax_station.core.band_order import order_by_band

        freq = {s["id"]: s["freq"] for s in RTTY_WEATHER_STATIONS}
        freq.update({s["id"]: s["freq"] for s in WEFAX_STATIONS})
        return order_by_band(list(ids), lambda sid: freq.get(sid, 0.0), start_khz)

    def measure_quick(self, sid, done, label="VEILLE"):
        """QSY puis ≈ 3 s de mesure (WEFAX ou RTTY selon la station), table de propagation mise à jour, puis done()."""
        lookup = {s["id"]: ("WEFAX", s) for s in WEFAX_STATIONS}
        lookup.update({s["id"]: ("RTTY", s) for s in RTTY_WEATHER_STATIONS})
        mode, st = lookup.get(sid, (None, None))
        if st is None:
            self.app.call_later(10, done)
            return
        try:
            self.app.set_busy_state(True, f"{label} : mesure de {sid} ({st['freq']:.1f} kHz)")
            self.app.radio.set_wefax_frequency(st["freq"], apply_usb_offset=True)
        except Exception as _exc:
            note_swallowed("hybrid.arbiter:2522", _exc)

        def measure(samples):
            try:
                ring = self.app.audio_ring.copy()
                if mode == "WEFAX":
                    samples.append(assess_scan_audio(ring, self.app.audio_fs))
                else:
                    samples.append(
                        RTTYITA2Decoder.evaluate_rtty_quality_on_chunk(
                            ring, self.app.audio_fs, center_hz=st["center_hz"], shift_hz=st["shift_hz"]
                        )
                    )
            except Exception as _exc:
                note_swallowed("hybrid.arbiter:2536", _exc)
            if len(samples) < 2:
                self.app.call_later(700, lambda: measure(samples))
                return
            if mode == "WEFAX":
                mod = sum(1 for r in samples if r.get("candidate"))
                proxy = float(np.median([r.get("proxy_db") or 0.0 for r in samples]))
                # 2.34.0 — porteuse blanche du DWD entre deux cartes : pas de modulation, mais la fréquence passe. Le
                # 22/12 à 07:15, DDK3 mesuré à +30 dB était rangé « 30 %, inactif »
                carrier = st.get("family") == "DWD" and proxy >= 10.0 and all(
                    2280.0 <= float(r.get("peak_hz") or 0.0) <= 2370.0 and float(r.get("peak_contrast_db") or 0.0) >= 20.0
                    for r in samples
                )
                q = int(min(90, 40 + 2 * proxy)) if (mod or carrier) else int(max(5, min(30, proxy)))
                if not (mod or carrier) and proxy < 5.0 and self._silence_is_normal(st):
                    self.app.call_later(50, done)  # 2.49.1
                    return
                self.stability.add(sid, proxy)
                self.prop.update(
                    sid, st["freq"], "WEFAX", q, mod >= 1 or carrier,
                    f"veille · {proxy:+.1f} dB" + (" · porteuse" if carrier and not mod else ""), source="veille"
                )
            elif samples:
                q, ok, m, sp, _w = self.rtty_quality_pct(samples, st["freq"])
                self.rtty_snr_map[sid] = f"M:{m:+.1f}/S:{sp:+.1f}dB (veille {q}%)"
                self.prop.update(
                    sid, st["freq"], "RTTY", q, ok, f"M {m:+.1f} / S {sp:+.1f} dB", source="veille"
                )
            self.app.call_later(50, done)

        self.app.call_later(1400, lambda: measure([]))

    def run_veille(self, station_ids=None, reason="Veille de propagation", max_stations=4):
        """Mesure rapide (≈ 3 s par fréquence, sans profil RF complet) de quelques fréquences périmées.

        Utilisée au démarrage (fréquences RTTY) et dans le temps mort après un STOP. Le poste revient
        ensuite sur la fréquence de départ ; aucune carte n'est en cours à ce moment-là.
        """
        is_day = self._is_day()
        max_age = ReceptionScheduler.VEILLE_DAY_S if is_day else ReceptionScheduler.VEILLE_NIGHT_S
        self.scheduler.last_veille = time.monotonic()
        pre = None  # 2.33.6 — (station de départ, heure de la carte) si une carte de sa famille est imminente
        if station_ids is None:
            cur = get_wefax_station_by_freq(float(getattr(self.app.radio, "actual_freq_khz", 0.0)))
            fam = cur["family"] if cur else "DWD"
            wefax_alts = [
                s["id"]
                for s in WEFAX_STATIONS
                if s["family"] == fam and (cur is None or s["id"] != cur["id"]) and self._worth_measuring(s, is_day)
            ]
            rtty = self.program_station_ids(is_day=is_day) if self.plan["rtty_enabled"] else []
            station_ids = self.prop.stale(wefax_alts + rtty, max_age)
            pre = self._veille_before_chart(cur, wefax_alts)
            if pre is not None:
                # les sœurs d'abord (même si leur mesure est récente), puis la fréquence de départ elle-même
                station_ids = [i for i in wefax_alts] + [i for i in station_ids if i not in wefax_alts]
        station_ids = list(station_ids)[:max_stations]
        if pre is not None and pre[0]["id"] not in station_ids:
            station_ids.append(pre[0]["id"])
        if not station_ids or getattr(self.app, "carrier_scan_active", False):
            return
        origin_freq = float(getattr(self.app.radio, "actual_freq_khz", 0.0))
        # 2.15.6 — une bande après l'autre, en partant de celle du poste
        station_ids = self.order_ids_by_band(station_ids, origin_freq)
        self.veille_active = True
        self.app.carrier_scan_active = True
        self.scan_started_mono = time.monotonic()
        self.flush_audio_backlogs()
        self.app.log_event(f"🛰️ {reason} : {', '.join(station_ids)} (≈ 3 s par fréquence).")
        todo = list(station_ids)

        def step():
            if not todo or self.app.closing:
                finish()
                return
            self.measure_quick(todo.pop(0), step, label="VEILLE")

        def finish():
            back_freq, moved = origin_freq, None
            if pre is not None:
                moved = self._veille_pick_before_chart(pre, station_ids)
                if moved is not None:
                    back_freq = moved["freq"]
            try:
                self.app.radio.set_wefax_frequency(back_freq, apply_usb_offset=True)
                self.app.sync_radio_view()
            except Exception as _exc:
                note_swallowed("hybrid.arbiter:2600", _exc)
            self.prop.save()
            self.flush_audio_backlogs()
            try:
                self.app.dsp.reset_filter_states()
            except Exception as _exc:
                note_swallowed("hybrid.arbiter:2606", _exc)
            self.veille_active = False
            self.app.carrier_scan_active = False
            self.app.set_busy_state(False)
            summary = []
            for sid in station_ids:
                e = self.prop.get(sid)
                if e is not None:
                    summary.append(f"{sid} {e.quality} %{' ✓' if e.active else ''}")
            if moved is not None:
                self.app.log_event(
                    "🛰️ Veille terminée : " + " · ".join(summary) + f" — carte de {pre[1]:%H:%M} UTC attendue : "
                    f"{pre[0]['id']} muet, {moved['id']} retenu ({moved['freq']:.1f} kHz)."
                )
                try:
                    self.wefax_return_freq_khz = float(moved["freq"])
                except Exception as _exc:
                    note_swallowed("hybrid.arbiter:veille_pre", _exc)
            else:
                self.app.log_event(
                    "🛰️ Veille terminée : " + " · ".join(summary) + " — retour sur la fréquence de départ."
                )
            if hasattr(self.app, "refresh_propagation_views"):
                self.app.refresh_propagation_views()

        step()

    VEILLE_PRE_LEAD_S = 270  # 2.33.6 — carte de la famille dans moins de 4 min 30
    VEILLE_PRE_MIN_Q = 50

    def _veille_before_chart(self, cur, sisters):
        """2.33.6 — (station de départ, heure de la carte) si une carte de sa famille commence dans moins de
        4 min 30 et qu'au moins une sœur peut être mesurée ; None sinon (aucun choix opérateur, mode auto)."""
        if (
            cur is None
            or not sisters
            or self.active_pipeline != "WEFAX"
            or self.requested_mode in ("MANUEL", "RELECTURE")
            or getattr(self, "operator_choice", None) is not None
            or getattr(self, "manual_hold", False)
        ):
            return None
        now = datetime.now(timezone.utc)
        nxt = self._next_family_slot(cur.get("family"), now)
        if nxt is None or not 0 <= (nxt - now).total_seconds() <= self.VEILLE_PRE_LEAD_S:
            return None
        return cur, nxt

    def _veille_pick_before_chart(self, pre, measured):
        """2.33.6 — fin de veille juste avant une carte : la fréquence de départ ne porte rien (aucune modulation)
        alors qu'une sœur mesurée à l'instant est active : on attend la carte sur la sœur. Le 20/12 à 13:55,
        DDK6 était muet depuis 4 min, DDK3 actif (62 %) ; retour sur DDK6 et carte de 13:56 manquée."""
        cur, when = pre
        e0 = self.prop.get(cur["id"])
        if e0 is None or e0.active:
            return None
        now = datetime.now(timezone.utc)
        best = None
        for s in WEFAX_STATIONS:
            if s["family"] != cur["family"] or s["id"] == cur["id"] or s["id"] not in measured:
                continue
            e = self.prop.get(s["id"])
            if e is None or not e.active or e.quality < max(self.VEILLE_PRE_MIN_Q, e0.quality + 20):
                continue
            try:
                if self._forecast_closed(s["id"], now):
                    continue
            except Exception as _exc:
                note_swallowed("hybrid.arbiter:veille_pick", _exc)
            if best is None or e.quality > best[0]:
                best = (e.quality, s)
        return best[1] if best else None

    def _start_second_reading(self, frames, period, raw_text, header, orig_path):
        """2.52.0 — seconde lecture dans un fil séparé ; écrit « …_relu.txt » à côté de l'original.

        2.55.0 — la traduction est refaite avec les deux lectures, et la synthèse prend les échéances de l'une ou de l'autre
        (weather/two_readings.py) ; deux valeurs différentes pour une même échéance : aucune n'est gardée."""
        from wefax_station.rtty.second_reading import LEGEND, MIN_FRAMES, second_reading

        if len(frames) < MIN_FRAMES:
            return None

        def work():
            try:
                res = second_reading(frames, period, raw_text)
                if res is None:
                    self.app.log_event(f"📠 Seconde lecture de {orig_path.name} : rien de mieux, original gardé.")
                    return
                b = res["bilan"]
                again = orig_path.with_name(orig_path.name.replace("_original.txt", "_relu.txt"))
                again.write_text(header.replace("=" * 78, LEGEND + "\n" + "=" * 78) + res["texte"] + "\n", encoding="utf-8")
                trad = self.translator.translate_preserve_critical(raw_text, res["texte"])
                if trad.get("ok"):
                    orig_path.with_name(orig_path.name.replace("_original.txt", "_traduction_fr.txt")).write_text(
                        trad["translated"], encoding="utf-8")
                self.app.log_event(
                    f"📠 Seconde lecture : {again.name} — échéances lisibles {b['echeances_original']} → {b['echeances_relu']}, "
                    f"{b['restituees_pct']:.1f} % des signes retrouvés par le contexte, {b['illisibles_pct']:.1f} % illisibles (¤)."
                )
            except Exception as exc:
                self.app.log_event("📠 Seconde lecture non faite : " + repr(exc))

        t = threading.Thread(target=work, daemon=True, name="seconde-lecture")
        self._second_reading_thread = t
        t.start()
        return t

    def save_current_rtty_bulletin(
        self, trigger_reason: str = "Fin de bulletin", manual: bool = False, text: str = None
    ) -> tuple:
        raw_text = (self.rtty_raw_buffer if text is None else text) or ""
        # 2.52.0 — trames de ce bulletin (celles du suivant, déjà commencé, sont laissées) : matière de la seconde lecture
        rest = len(self.rtty_segment) - len(raw_text) if text is not None and self.rtty_segment.startswith(raw_text) else 0
        frames, period = self.rtty.take_frames(rest) if text is not None and hasattr(self.rtty, "take_frames") else ([], None)
        # 2.8.5 — même bulletin jamais archivé deux fois (le 16/11 chaque bulletin DDK9 l'a été trois fois,
        # chaque fichier reprenant en plus tous les bulletins précédents de la session).
        digest = hash(re.sub(r"\s+", " ", raw_text).strip())
        if not manual and digest == getattr(self, "_last_saved_rtty_digest", None):
            return None, None
        self._last_saved_rtty_digest = digest
        # bulletin = texte jusqu'au dernier NNNN, sans la boucle de service (RY / CQ / FREQUENCIES)
        up = raw_text.upper()
        end_mark = find_marker(up, "NNNN", last=True)
        if end_mark is not None:
            raw_text = raw_text[: end_mark[1]]
        if not manual:
            raw_text = strip_service(raw_text)
        min_chars = 8 if manual else 45
        if not raw_text or len(raw_text.strip()) < min_chars:
            return None, None
        if not manual and not has_bulletin_content(raw_text):
            # 2.21.1 — 02/12 17:14 et 17:15 UTC : la boucle d'attente de DDH7 (RYRY, « CQ CQ CQ DE DDK2 DDH7 DDK9
            # FREQUENCIES… »), abîmée par le fading, a été archivée deux fois comme « bulletin » (fiabilité 72 %).
            self.app.log_event("📠 Texte reçu sans contenu de bulletin (porteuse d'attente ou parasites) : non archivé.")
            return None, None

        self.last_archived_rtty_summary = raw_text.strip()[-600:]
        start_utc = self.rtty_session_start_utc or datetime.now(timezone.utc)
        end_utc = datetime.now(timezone.utc)
        st = self.active_rtty_station
        seg = BulletinSegmenter.analyze_and_segment(
            raw_text, station_id=st["id"], freq_khz=st["freq"], decoder_metrics=self.rtty.last_metrics
        )
        rel = WeatherReliabilityEstimator.compute_rtty_reliability(self.rtty, raw_text)
        # 2.8.6 — fiabilité plafonnée par la proportion de lignes de prévision réellement lisibles (le
        # bulletin Méditerranée du 17/11, au tiers illisible, était noté 99 % [A]).
        from wefax_station.weather.rtty_repair import repair_bulletin

        _rep_txt, rep = repair_bulletin(raw_text)
        # 2.49.0 — dans les deux sens : le 29/12 à 10:01, bulletin lisible à 82 % noté 18 % [D] parce que le poste avait été
        # déréglé à la main sur la fin ; la note jugeait le dernier instant, pas le texte
        if rep.get("step_lines", 0) >= 8:
            rel = WeatherReliabilityEstimator._format_grade(rep["readable_pct"], readability_summary(rep))
        tr_res = self.translator.translate_preserve_critical(raw_text)

        day_dir = self.workspace.reception_day_dir(start_utc)
        stamp = start_utc.strftime("%Y%m%d_%H%M%S")
        doc_id = f"RTTY_{st['id']}_{stamp}Z"

        # 2.8.3 — UN FICHIER PAR BULLETIN. L'heure de début n'était fixée qu'à l'entrée en mode RTTY : tous
        # les bulletins d'une même session portaient le même identifiant et s'écrasaient (15/11, DDH7 :
        # avis de coup de vent WODL45, NODL41 et prévision FEAE75 remplacés par le « NIL » reçu en dernier).
        # Le bulletin suivant commence maintenant ; un fichier existant n'est jamais remplacé.
        self.rtty_session_start_utc = end_utc
        # 2.11.0 — original et traduction côte à côte dans « bulletins » (avant : bulletins_radio + traductions)
        from wefax_station.storage import layout as _layout

        bdir = _layout.bulletins_dir(day_dir)
        bdir.mkdir(parents=True, exist_ok=True)
        base_id, k = doc_id, 1
        while (bdir / f"{doc_id}_original.txt").exists():
            k += 1
            doc_id = f"{base_id}_{k}"

        orig_path = bdir / f"{doc_id}_original.txt"
        trad_path = bdir / f"{doc_id}_traduction_fr.txt"

        header_orig = (
            f"=== BULLETIN RADIO HF ORIGINAL ({SOFTWARE_BRAND}) ===\n"
            f"Document ID : {doc_id} | Station : {st['id']} ({st['freq']:.1f} kHz)\n"
            f"Protocole   : {self.rtty.last_metrics.get('protocol')} ({st['baud']} Bd / shift {st['shift_hz']} Hz)\n"
            f"Début UTC   : {start_utc.isoformat()} | Fin UTC : {end_utc.isoformat()}\n"
            f"Fiabilité   : {rel['score_pct']}% [Grade {rel['grade']} - {rel['label']}]\n"
            f"Qualification : Signal={self.rtty.last_metrics.get('signal_compatible')} | "
            f"Horloge={self.rtty.last_metrics.get('bit_clock_locked')} | "
            f"Caractères acceptés={int(self.rtty.last_metrics.get('accepted_char_ratio', 0)*100)}% | "
            f"État={seg['completeness']} | Exploitable={seg['exploitable']}\n"
            f"Produit     : {seg['product']} | Zones : {', '.join(seg['zones']) or 'Non spécifiées'}\n"
            + (f"Lisibilité  : {readability_summary(rep)}\n" if rep.get("step_lines") else "")
            + f"{'='*78}\n\n"
        )
        # retours chariot RTTY (CR CR LF) ramenés à une fin de ligne : plus de ligne vide entre chaque ligne
        orig_path.write_text(header_orig + clean_raw(raw_text) + "\n", encoding="utf-8")
        trad_path.write_text(tr_res["translated"], encoding="utf-8")

        self.workspace.register_document_record(
            category="bulletins_radio",
            doc_id=doc_id,
            start_utc=start_utc,
            end_utc=end_utc,
            station=st["id"],
            freq_khz=st["freq"],
            params={"baud": st["baud"], "shift_hz": st["shift_hz"], "center_hz": st["center_hz"]},
            quality={
                **self.rtty.last_metrics,
                **seg,
                "reliability_pct": rel["score_pct"],
                "reliability_grade": rel["grade"],
            },
            source_files=[orig_path],
            derived_files=[trad_path],
            status=seg["completeness"],
        )
        # 2.9.0 — bulletin d'intérêt reçu en entier (NNNN, ou au moins 500 caractères) : mémorisé 12 h
        item = self.current_item or getattr(self, "_ending_item", None)
        if item is not None and not item.is_navtex and (end_mark is not None or len(raw_text) >= 500):
            self.mark_bulletin_received(item.label)
        self.app.log_event(
            f"💾 [BULLETIN RTTY SAUVEGARDÉ] {orig_path.name} ({len(raw_text)} car. | Fiabilité {rel['score_pct']}% [{rel['grade']}] | {seg['product']})"
        )
        self._start_second_reading(frames, period, raw_text, header_orig, orig_path)
        # 2.10.0 — aperçu du secteur à 3-6 h recalculé avec ce nouveau bulletin (une minute plus tard)
        if hasattr(self.app, "refresh_sector_outlook"):
            try:
                self.app.call_later(60000, lambda: self.app.refresh_sector_outlook(force=True))
            except Exception as _exc:
                note_swallowed("hybrid.arbiter:2736", _exc)
        return orig_path, trad_path

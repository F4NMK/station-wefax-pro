"""Essais de l'installation : mémoire des mesures, installation en place et suivi continu du signal (2.39.0).

Commun à toute interface. Trois sources, réunies par radio/install_test.py pour comparer deux montages :
* les mesures demandées par l'opérateur (profil/essais_installation.json) ;
* les cartes archivées, rangées d'après l'installation en place à leur heure ;
* le suivi continu : une ligne toutes les 20 s pendant la réception (receptions/<jour>/journaux/signal_<jour>.csv).
Lecture seule : aucun réglage du poste n'est changé hors d'une mesure demandée.
"""

import csv
import json
import zipfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

from wefax_station.core.errors import note_swallowed
from wefax_station.radio import install_test as it
from wefax_station.storage.atomic import atomic_json

LOG_FIELDS = ("utc", "installation", "khz", "station", "mode", "etape", "ligne", "s_raw", "s_metre", "preampli", "att", "nr",
              "gain_rf", "sn_bande_db", "pic_db", "pic_hz", "snr_bandeau_db", "stabilite_pct", "creux_pct")
LOG_KEEP_DAYS = 30
MAX_MEASURES = 200


class InstallWatchMixin:
    SIGNAL_LOG_MS = 20000

    # ------------------------------------------------------------------ mémoire
    def _install_path(self):
        ws = getattr(self, "portable_ws", None)
        return None if ws is None else Path(ws.profile_dir()) / "essais_installation.json"

    def install_data(self):
        """{"installations": [{t, label}], "mesures": [...]} ; un fichier abîmé est mis de côté, jamais écrasé."""
        path = self._install_path()
        cached = self.__dict__.get("_install_cache")
        if cached is not None and cached[0] == path:
            return cached[1]
        data = {"version": 1, "installations": [], "mesures": []}
        if path is not None and path.is_file():
            try:
                got = json.loads(path.read_text(encoding="utf-8"))
                data["installations"] = sorted((p for p in got["installations"] if datetime.fromisoformat(p["t"]).tzinfo and p["label"]),
                                               key=lambda p: p["t"])
                for m in got["mesures"]:
                    it.summary([m])
                    datetime.fromisoformat(m["t"]).timestamp()
                    data["mesures"].append(m)
            except Exception as exc:
                note_swallowed("app.install_watch:lecture", exc)
                try:
                    path.replace(path.with_suffix(".abime.json"))
                except OSError as exc2:
                    note_swallowed("app.install_watch:mise_de_cote", exc2)
                data = {"version": 1, "installations": [], "mesures": []}
        self._install_cache = (path, data)
        return data

    def _install_save(self):
        path = self._install_path()
        if path is not None:
            atomic_json(path, self.install_data())

    def install_label(self, when=None):
        return it.label_at(self.install_data()["installations"], when or datetime.now(timezone.utc))

    def install_labels(self):
        """Étiquettes connues, la plus récente d'abord."""
        d = self.install_data()
        seen = [x["label"] for x in sorted(d["installations"] + d["mesures"], key=lambda x: x["t"], reverse=True)]
        return list(dict.fromkeys(seen))

    def set_installation(self, label, since=None):
        """« Ce montage est en place depuis… » : sert à ranger les cartes et le suivi, y compris déjà reçus."""
        label = " ".join(str(label).split())[:120].strip()
        if not label:
            raise ValueError("donnez un nom à l'installation")
        now = datetime.now(timezone.utc)
        since = since or now
        if since > now + timedelta(minutes=1):
            raise ValueError("cette heure n'est pas encore passée")
        d = self.install_data()
        if it.label_at(d["installations"], since) != label:
            t = since.isoformat(timespec="seconds")
            keep = [p for p in d["installations"] if p["t"] != t]
            d["installations"] = sorted(keep + [{"t": t, "label": label}], key=lambda p: p["t"])[-300:]
            self._install_save()
        return label

    def add_install_measure(self, result):
        d = self.install_data()
        d["mesures"] = (d["mesures"] + [result])[-MAX_MEASURES:]
        self._install_save()

    def drop_install_measure(self, t):
        d = self.install_data()
        d["mesures"] = [m for m in d["mesures"] if m["t"] != t]
        self._install_save()

    def new_install_test(self, label):
        """Prépare une mesure ; start() la lance hors du fil de l'interface, le résultat est gardé dans ce fil."""
        return it.InstallTest(self, label, on_done=lambda r: self.run_on_ui_thread(lambda: self.add_install_measure(r)))

    def install_compare(self, ref_label, new_label, hours=6.0):
        """Compare deux installations avec leurs mesures les plus proches dans le temps (fenêtre de `hours`)."""
        ms = self.install_data()["mesures"]
        a = [m for m in ms if m["label"] == ref_label]
        b = [m for m in ms if m["label"] == new_label]
        if not a or not b:
            return None

        def ts(m):
            return datetime.fromisoformat(m["t"]).timestamp()

        end = ts(b[-1])
        b = [m for m in b if end - ts(m) <= hours * 3600]
        near = [m for m in a if abs(ts(m) - end) <= hours * 3600]
        return it.compare(near or [min(a, key=lambda m: abs(ts(m) - end))], b)

    # ------------------------------------------------------------------ cartes et suivi continu
    def _reception_days(self, days):
        root = Path(self.portable_ws.operator_dir()) / "receptions"
        first = (datetime.now(timezone.utc) - timedelta(days=days)).strftime("%Y-%m-%d")
        return [d for d in sorted(root.glob("20??-??-??")) if d.name >= first]

    def install_charts(self, days=7):
        from wefax_station.core.reception_history import is_derived_chart

        metas = []
        for d in self._reception_days(days):
            for f in sorted((d / "cartes").glob("2*_*.json")):
                if is_derived_chart(f):
                    continue
                try:
                    metas.append(json.loads(f.read_text(encoding="utf-8")))
                except (OSError, ValueError) as exc:
                    note_swallowed("app.install_watch:carte", exc)
        return it.charts_by_label(metas, self.install_data()["installations"])

    def _log_rows(self, days=3):
        """Lignes du suivi ; l'installation est celle déclarée pour l'heure de la ligne, même après coup."""
        rows, periods = [], self.install_data()["installations"]
        for d in self._reception_days(days):
            for f in (d / "journaux").glob("signal_*.csv"):
                try:
                    with f.open(encoding="utf-8-sig", newline="") as fh:
                        for r in csv.DictReader(fh, delimiter=";"):
                            try:
                                r["installation"] = it.label_at(periods, datetime.fromisoformat(r["utc"]))
                            except (KeyError, TypeError, ValueError):
                                continue
                            rows.append(r)
                except OSError as exc:
                    note_swallowed("app.install_watch:suivi", exc)
        return rows

    def install_log(self, days=3):
        """(médianes par montage, coupures d'antenne) du suivi continu."""
        rows = self._log_rows(days)
        cuts = it.cuts_in_log(rows)
        for c in cuts:
            c["installation"] = self.install_label(c["debut"])
        return it.log_by_label(rows), cuts

    # ------------------------------------------------------------------ surveillance
    GUARD_MS = 6000
    ZERO_AUDIO_S = 12.0
    ZERO_AUDIO_SLOW_S = 300.0  # 2.44.1 — après trois essais rapides, un essai toutes les 5 min tant que le son est à zéro
    antenna_cut = False  # vrai pendant une coupure : la relève et le préampli automatiques attendent

    def _signal_guard_loop(self):
        """2.39.3 — toutes les 6 s : coupure d'antenne, son du poste à zéro."""
        if getattr(self, "closing", False):
            return
        try:
            self._antenna_guard()
            self._zero_audio_guard()
        except Exception as exc:
            self.report_loop_error("surveillance de l'antenne et du son", exc)
        finally:
            self.call_later(self.GUARD_MS, self._signal_guard_loop)

    def _antenna_guard(self, now=None):
        import time

        r = self.radio
        if not (r.port_open and r.handshake_ok and r.s_meter_valid) or r.actual_att or int(getattr(r, "actual_rf_gain", 255) or 255) < 200:
            return
        if any(getattr(self, k, False) for k in ("carrier_scan_active", "connection_busy", "aprs_session_active", "replay_active",
                                                 "winlink_session_active")):
            return
        w = self.__dict__.setdefault("_cut_watch", it.CutWatch())
        ev = w.feed(time.time() if now is None else now, r.actual_freq_khz, r.actual_preamp, int(r.s_meter_raw))
        if ev is None:
            return
        when = datetime.fromtimestamp(ev[1], timezone.utc)
        self.antenna_cut = ev[0] == "début"
        alert = getattr(self, "show_alert_banner", None)
        if self.antenna_cut:
            text = (f"⚠ Antenne coupée ? S-mètre à zéro, bruit compris, depuis {when:%H:%M:%S} UTC. Faux contact probable (fiche, "
                    "soudure, coax), sauf si vous touchez aux câbles. Ne pas émettre.")
            self.log_event(text)
            if alert is not None:
                alert(text, notify=True)
        else:
            self.log_event(f"✅ Antenne revenue : coupure de {ev[2]:.0f} s (début {when:%H:%M:%S} UTC). Ce n'était pas du fading.")
            if alert is not None:
                alert(None)

    def _zero_audio_guard(self, now=None):
        """Son du poste à zéro exact alors que le poste répond : flux Windows muet. Le 25/12, 3 min de silence total après un
        redémarrage, scan compris, sans un mot dans le journal. L'entrée audio est rouverte trois fois de suite.
        2.44.1 — puis toutes les 5 min : le 28/12, trois essais en 37 s, puis plus rien pendant 2 h 53, et le son n'est revenu
        qu'au retour de l'opérateur devant le PC."""
        import time

        now = time.monotonic() if now is None else now
        r = self.radio
        flowing = now - float(getattr(self, "last_audio_callback", 0.0) or 0.0) < 3.0
        if not (r.port_open and r.handshake_ok and self.audio_live_connected and flowing) or getattr(self, "replay_active", False):
            self._zero_since = None
            self.audio_deaf = False
            return
        if self.audio_ring.any():
            if getattr(self, "_zero_told", False):
                self.log_event(f"🔊 Son du poste revenu après {now - self._zero_since:.0f} s de silence total.")
                alert = getattr(self, "show_alert_banner", None)
                if alert is not None and self._zero_tries >= 3:
                    alert(None)
            self._zero_since, self._zero_told, self._zero_tries = None, False, 0
            self.audio_deaf = False
            return
        if getattr(self, "_zero_since", None) is None:
            self._zero_since = self._zero_last = now
            self._zero_tries, self._zero_told = 0, False
            return
        if self._zero_tries >= 3:
            if now - self._zero_last >= self.ZERO_AUDIO_SLOW_S:
                self._zero_last = now
                self._zero_tries += 1
                self._reopen_silent_audio()
            return
        if now - self._zero_last >= self.ZERO_AUDIO_S:
            self._zero_last, self._zero_told = now, True
            self._zero_tries += 1
            self.log_event(f"🔇 Le poste répond mais son audio est à zéro exact depuis {now - self._zero_since:.0f} s : entrée audio "
                           f"rouverte (essai {self._zero_tries}/3). Si cela dure : volume ou micro coupé dans Windows ?")
            if self._zero_tries < 3:
                self._on_audio_device_selected()
                return
            text = ("⚠ Station sourde : Windows ne transmet plus que du silence, alors que le poste reçoit. Aucune carte ne peut "
                    "être décodée. " + self._silent_audio_hint() + " Nouvel essai toutes les 5 min ; le poste reste sur sa "
                    "fréquence en attendant.")
            self.audio_deaf = True  # 2.45.0 — l'automatisme se tait : 5 h de scans et de mesures à vide le 28/12
            self.log_event(text)
            alert = getattr(self, "show_alert_banner", None)
            if alert is not None:
                alert(text, notify=True)
            self._reopen_silent_audio()

    @staticmethod
    def _silent_audio_hint():
        from wefax_station.app.post_mortem import session_locked

        locked = session_locked()
        if locked:
            return "La session Windows est verrouillée : déverrouillez-la, le son devrait revenir."
        return "Touchez une touche ou la souris du PC, puis vérifiez le volume et l'accès au micro dans Windows."

    def _reopen_silent_audio(self):
        """Écran réveillé un instant, liste des cartes son relue, entrée du poste rouverte (aucun réglage changé)."""
        from wefax_station.app.post_mortem import wake_display

        wake_display()
        # 2.45.0 — une fois sur deux, l'entrée est ouverte directement au pilote (WDM-KS) : Windows rend muette sa voie normale
        # pour un programme lancé session verrouillée. Essai non vérifié sur un vrai poste.
        self._auto_connect_ic705_audio(direct=self._zero_tries % 2 == 0)
        if not self.audio_live_connected:
            self._hotplug_pending = True  # entrée absente de la nouvelle liste : la reconnexion automatique prend le relais

    def qrm_reading(self, now=None):
        """2.46.0 — parasite du secteur sur le dernier son reçu (radio/qrm_hunt.py) : hauteur, gain possible, et si la lecture
        peut servir à juger un appareil (pas de carte en cours, de scan ni de changement de fréquence récent)."""
        import time

        from wefax_station.radio.qrm_hunt import WINDOW_S, read_level

        now = time.monotonic() if now is None else now
        r = self.radio
        khz = float(getattr(r, "actual_freq_khz", 0.0) or 0.0)
        out = {"db": None, "gain_db": None, "khz": khz, "usable": False, "why": ""}
        scanning = bool(getattr(self, "carrier_scan_active", False))
        if khz != getattr(self, "_qrm_khz", None) or scanning:
            self._qrm_khz, self._qrm_since = khz, now
        if not self.audio_live_connected or now - float(getattr(self, "last_audio_callback", 0.0) or 0.0) > 3.0:
            out["why"] = "Le son du poste n'arrive pas : vérifiez que la station est reliée au poste."
            return out
        if now - self._qrm_since < WINDOW_S + 0.5:
            out["why"] = "Changement de fréquence en cours, un instant."
            return out
        m = read_level(self.audio_long_ring.copy(), float(self.audio_fs))
        if m is None:
            out["why"] = "Son absent ou interrompu, un instant."
            return out
        out.update(db=m["db"], gain_db=m["gain_db"], usable=True)
        if int(getattr(self, "rx_current_line", 0) or 0) >= 10 and not getattr(self, "waiting_after_stop", False):
            out.update(usable=False, why="Carte en cours : elle cache en partie le parasite. L'essai reprend à la fin de la carte.")
        return out

    def signal_row(self, now=None):
        """Une ligne du suivi, ou None s'il n'y a rien à noter (poste absent, scan, veille APRS, relecture…)."""
        r = self.radio
        arb = getattr(self, "hybrid_arbiter", None)
        if not (r.port_open and r.handshake_ok and r.s_meter_valid) or any(
                getattr(self, k, False) for k in ("carrier_scan_active", "connection_busy", "aprs_session_active", "replay_active",
                                                  "winlink_session_active")):
            return None
        now = now or datetime.now(timezone.utc)
        info = getattr(self, "_candidate_dashboard_info", None) or {}
        st = self._stability_summary() or {}
        mode = str(getattr(arb, "active_pipeline", "") or "WEFAX")
        drawing = str(getattr(self, "current_wefax_stage", "")) == "IMAGE"

        def num(v, nd=1):
            return "" if v is None else round(float(v), nd)

        return dict(zip(LOG_FIELDS, (
            now.isoformat(timespec="seconds"), self.install_label(now), round(float(r.actual_freq_khz), 1), r.active_station_id, mode,
            ("image" if drawing else "silence" if self.station_silence() == "muette" else "porteuse") if mode == "WEFAX" else "texte", int(getattr(self, "rx_current_line", 0) or 0),
            int(r.s_meter_raw), r.s_meter_label, int(r.actual_preamp), int(bool(r.actual_att)), int(bool(getattr(r, "actual_nr", False))),
            int(getattr(r, "actual_rf_gain", 255) or 0), num(info.get("proxy_db")), num(info.get("peak_contrast_db")),
            num(info.get("peak_hz"), 0), num(getattr(self, "raw_snr_db", None)),
            num(100 * st["share"], 0) if st else "", num(100 * st["low"], 0) if st else "")))

    def _signal_log_loop(self):
        """Une ligne toutes les 20 s (≈ 0,4 Mo par jour), dans le dossier du jour de l'opérateur."""
        if getattr(self, "closing", False):
            return
        try:
            row = self.signal_row()
            if row is not None:
                day = row["utc"][:10]
                folder = Path(self.portable_ws.operator_dir()) / "receptions" / day / "journaux"
                folder.mkdir(parents=True, exist_ok=True)
                path = folder / f"signal_{day}.csv"
                new = not path.exists()
                with path.open("a", newline="", encoding="utf-8-sig" if new else "utf-8") as f:
                    w = csv.DictWriter(f, LOG_FIELDS, delimiter=";")
                    if new:
                        w.writeheader()
                    w.writerow(row)
                if new:
                    self._signal_log_prune()
        except Exception as exc:
            self.report_loop_error("suivi du signal", exc)
        finally:
            self.call_later(self.SIGNAL_LOG_MS, self._signal_log_loop)

    def _signal_log_prune(self):
        limit = (datetime.now(timezone.utc) - timedelta(days=LOG_KEEP_DAYS)).strftime("%Y-%m-%d")
        for f in (Path(self.portable_ws.operator_dir()) / "receptions").glob("20??-??-??/journaux/signal_*.csv"):
            if f.stem[7:] < limit:
                f.unlink(missing_ok=True)

    # ------------------------------------------------------------------ données à envoyer
    def install_raw_text(self):
        d = self.install_data()
        L = ["ESSAIS DE L'INSTALLATION — toutes les mesures, la plus récente d'abord", ""]
        L += ["Installations déclarées :"] + [f"  depuis {p['t'][:16].replace('T', ' ')} UTC : {p['label']}" for p in d["installations"]] + [""]
        for m in reversed(d["mesures"]):
            L += [it.measure_text(m), "", "-" * 100, ""]
        return "\n".join(L)

    def export_install_zip(self):
        """Un seul fichier avec tout : mesures (JSON et texte), suivi continu et fiches des cartes des 7 derniers jours."""
        now = datetime.now(timezone.utc)
        folder = Path(self.portable_ws.operator_dir()) / "essais_installation"
        folder.mkdir(parents=True, exist_ok=True)
        out = folder / f"essais_installation_{now:%Y%m%d_%H%M%S}.zip"
        with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
            z.writestr("mesures.json", json.dumps(self.install_data(), ensure_ascii=False, indent=1))
            z.writestr("mesures.txt", self.install_raw_text())
            for d in self._reception_days(7):
                for f in [*(d / "journaux").glob("signal_*.csv"), *(d / "cartes").glob("2*_*.json")]:
                    z.write(f, f"{d.name}/{f.name}")
        return out

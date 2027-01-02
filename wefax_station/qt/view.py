"""Services d'affichage de la station pour Qt (PySide6) : le pendant de app/station_view.py et des parties
Tkinter de app/lifecycle.py (INTERFACE.md, section 2).

2.16.0 : bandeau du poste, carte en cours, journal, téléscripteur, état de la réception.
2.17.0 : toutes les fenêtres secondaires (menus, réglages, stations, bulletins, Météo & bulletin, Winlink,
sources officielles, géométrie, aide, diagnostics) : qt/app.py, dialogs.py, settings.py, bulletins.py,
winlink.py. Les services ci-dessous les tiennent à jour.
"""

from wefax_station.core.errors import note_swallowed
import itertools
import os
from datetime import datetime, timezone

import numpy as np
from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QCursor, QGuiApplication
from PySide6.QtWidgets import QMessageBox



class QtViewMixin:
    # Hors écran (essais automatiques, QT_QPA_PLATFORM=offscreen) : aucune fenêtre modale, questions acceptées
    @property
    def headless(self):
        return os.environ.get("QT_QPA_PLATFORM", "") == "offscreen"

    # ------------------------------------------------------------------ exécution
    def call_later(self, ms, fn):
        """Minuterie sur le fil de l'interface (QTimer à coup unique). Renvoie un identifiant annulable."""
        timers = self.__dict__.setdefault("_qt_timers", {})
        counter = self.__dict__.setdefault("_qt_timer_ids", itertools.count(1))
        handle = next(counter)
        t = QTimer()
        t.setSingleShot(True)

        def fire(h=handle):
            timers.pop(h, None)
            if getattr(self, "_qt_closed", False):
                return
            try:
                fn()
            except Exception as exc:  # une minuterie ne doit jamais faire tomber l'interface
                self._report_loop_error("minuterie", exc)

        t.timeout.connect(fire)
        timers[handle] = t
        t.start(max(0, int(ms)))
        return handle

    def cancel_call(self, handle):
        t = self.__dict__.get("_qt_timers", {}).pop(handle, None)
        if t is not None:
            t.stop()

    # 2.19.0 — un long message s'affiche dans une fenêtre à défilement (jamais plus grande que l'écran) ; le journal
    # n'en garde que la première ligne
    @staticmethod
    def _log_line(text, limit=160):
        lines = str(text).strip().splitlines() or [""]
        first = lines[0]
        if len(first) > limit:
            first = first[: limit - 1].rstrip() + "…"
        return first + (" (…)" if len(lines) > 1 and not first.endswith("…") else "")

    def _show_message(self, kind, title, text):
        from wefax_station.qt.dialogs import MessageDialog

        # 2.32.3 — plus de boîte de message du système (QMessageBox) : chacune faisait perdre ≈ 1,2 s d'audio. Le
        # 19/12 chez F4NMK, les 6 pertes audio de la journée (1 140 à 1 200 ms, dont une en pleine carte à 21:08)
        # suivaient toutes, 4 s plus tard, une boîte d'information (son du système à l'ouverture). La fenêtre de
        # l'application, elle, ne déclenche aucun son.
        MessageDialog(title, text, kind, self.window).exec()

    def notify_warning(self, title, text):
        self.log_event(f"⚠️ {title} : {self._log_line(text)}")
        if not self.headless:
            self._show_message("warning", title, text)

    def notify_info(self, title, text):
        self.log_event(f"ℹ️ {title} : {self._log_line(text)}")
        if not self.headless:
            self._show_message("info", title, text)

    def notify_error(self, title, text):
        self.log_event(f"ERREUR {title} : {self._log_line(text)}")
        if not self.headless:
            self._show_message("error", title, text)

    def ask_yes_no(self, title, text):
        if self.headless:
            return True
        return QMessageBox.question(self.window, title, text) == QMessageBox.StandardButton.Yes

    def ask_update_when(self, title, text, pending=False):
        """2.55.0 — mise à jour : "maintenant", "entre deux cartes" ou "" (ne rien changer)."""
        if self.headless:
            return "" if pending else "entre deux cartes"
        box = QMessageBox(QMessageBox.Icon.Question, title, text, QMessageBox.StandardButton.NoButton, self.window)
        now = box.addButton("Mettre à jour maintenant", QMessageBox.ButtonRole.AcceptRole)
        later = None if pending else box.addButton("Entre deux cartes", QMessageBox.ButtonRole.ActionRole)
        keep = box.addButton("Continuer d'attendre" if pending else "Annuler", QMessageBox.ButtonRole.RejectRole)
        box.setDefaultButton(keep if later is None else later)
        box.setEscapeButton(keep)
        box.exec()
        b = box.clickedButton()
        return "maintenant" if b is now else ("entre deux cartes" if later is not None and b is later else "")

    def set_busy_state(self, busy, label_text=""):
        self.is_busy = busy
        w = self.window
        if busy:
            if not getattr(self, "_qt_busy_cursor", False):
                QGuiApplication.setOverrideCursor(QCursor(Qt.WaitCursor))
                self._qt_busy_cursor = True
            w.lbl_busy.setText(f"⏳ {label_text or 'CALCUL...'}")
            w.lbl_busy.setStyleSheet("background:#f59e0b; color:#000; padding:2px 8px; font-weight:bold;")
        else:
            if getattr(self, "_qt_busy_cursor", False):
                QGuiApplication.restoreOverrideCursor()
                self._qt_busy_cursor = False
            txt = f"📡 RX L.{self.rx_current_line}" if (self.rx_decoding_active and self.rx_current_line > 0) else "🟢 ARMÉ 120 RPM"
            w.lbl_busy.setText(txt)
            w.lbl_busy.setStyleSheet("background:#064e3b; color:#6ee7b7; padding:2px 8px; font-weight:bold;")

    # ------------------------------------------------------------------ réglages saisis
    def _qt_cat(self):
        cat = self.__dict__.get("_qt_cat_settings")
        if cat is None:
            r = self.radio
            cat = self._qt_cat_settings = {
                "protocol": r.protocol, "civ": f"{r.civ_addr:02X}", "port": "", "baud": 19200,
            }
        return cat

    def cat_settings(self):
        return dict(self._qt_cat())

    def show_cat_settings(self, protocol=None, port=None, baud=None, civ=None):
        cat = self._qt_cat()
        for k, v in (("protocol", protocol), ("port", port), ("baud", baud), ("civ", civ)):
            if v is not None:
                cat[k] = int(v) if k == "baud" else str(v)

    def show_cat_port(self, port, baud):
        self.show_cat_settings(port=port, baud=baud)

    def show_com_ports(self, ports):
        self._qt_com_ports = list(ports)
        if ports:
            self.show_cat_settings(port=ports[0])

    def audio_device_selection(self):
        return self.__dict__.get("_qt_audio_choice") or "SIMU : Décodeur Synthétique Interne"

    def show_audio_devices(self, names, index):
        self._qt_audio_devices = list(names)
        if names:
            self._qt_audio_choice = names[int(index)]

    def select_audio_device(self, name):
        devices = self.__dict__.get("_qt_audio_devices")
        if not devices or name in devices:
            self._qt_audio_choice = name

    def operator_observation_form(self):
        """Formulaire « Observations locales » (Réglages › Opérateur), tel que saisi."""
        obs = self.__dict__.get("_qt_obs") or {}
        keys = ("Date UTC", "Pression hPa", "Tendance 3 h", "Vent", "Force du vent", "Mer")
        return {k: obs.get(k, "") for k in keys} if obs else {}

    def note_operator_observation(self, values):
        """2.38.0 — réponse donnée dans l'onglet « Chez vous » : reportée ici, pas de double saisie."""
        self.__dict__.setdefault("_qt_obs", {}).update(values)

    def _qt_dialog(self, key):
        """Fenêtre secondaire ouverte et visible, sinon None."""
        w = getattr(self, "window", None)
        d = getattr(w, "dialogs", {}).get(key) if w is not None else None
        try:
            return d if d is not None and d.isVisible() else None
        except RuntimeError:
            return None

    def slant_value(self):
        return float(self.__dict__.get("_qt_slant", 0.0))

    def set_slant_value(self, value):
        self._qt_slant = float(value)

    # ------------------------------------------------------------------ journal et messages
    # 2.32.0 — affichage condensé : lignes techniques gardées dans le journal (fichier CSV), pas à l'écran
    TECH_LOG_PREFIXES = ("CAT_PROBE", "RF_VERIFY", "RF_READ", "RF_AUTO", "RF_READY", "RF_FREEZE", "RF_FINAL",
                         "SCAN_DETAIL", "SCAN_SIGNATURE", "SCAN_SELECTION", "SCAN ", "WEFAX_OBSERVE", "PASSBANDE",
                         "RX_BANNER", "SAUVEGARDE VERIFIEE", "Copie compacte Winlink", "Pente résiduelle",
                         "🔭 Veille spectrale", "💾 Sauvegarde de sécurité", "🔄 [IC-705] P.AMP demandé")

    def show_log_line(self, text):
        from collections import deque

        ts = datetime.now(timezone.utc).strftime("%H:%M:%S")
        buf = self.__dict__.get("_log_view_buf")
        if buf is None:
            buf = self._log_view_buf = deque(maxlen=1500)
        buf.append((f"[{ts} UTC] {text}", str(text).startswith(self.TECH_LOG_PREFIXES)))
        w = getattr(self, "window", None)
        if w is not None and getattr(w, "condensed", False) and buf[-1][1]:
            return
        if w is not None:
            # 2.34.0 — le journal suit de nouveau les dernières lignes 5 min après avoir été remonté : le 22/12 chez
            # F4NMK, il montrait encore les lignes de 01:17 à 07:30
            sb = w.txt_log.verticalScrollBar()
            away = sb.value() < sb.maximum() - 3
            now = datetime.now(timezone.utc).timestamp()
            since = self.__dict__.get("_log_away_since")
            self._log_away_since = (since or now) if away else None
            w.txt_log.appendPlainText(buf[-1][0])
            if away and since is not None and now - since > 300.0:
                sb.setValue(sb.maximum())
                self._log_away_since = None

    def refresh_log_view(self):
        """2.32.0 — journal affiché refait après un changement d'affichage (condensé : sans les lignes techniques)."""
        w = getattr(self, "window", None)
        buf = self.__dict__.get("_log_view_buf")
        if w is None or not buf:
            return
        condensed = bool(getattr(w, "condensed", False))
        w.txt_log.setPlainText("\n".join(line for line, tech in buf if not (condensed and tech)))
        w.txt_log.verticalScrollBar().setValue(w.txt_log.verticalScrollBar().maximum())

    def show_status(self, text, color=None):
        w = self.window
        w.statusBar().showMessage(str(text))

    def quit_with_code(self, code):
        """2.28.0 — fermeture propre (comme le bouton de la fenêtre) puis sortie avec `code`."""
        from PySide6.QtWidgets import QApplication

        if getattr(self, "exit_guard", False):
            self.start_exit_guard(int(code), "mise a jour")
        w = getattr(self, "window", None)
        if w is not None:
            try:
                w.save_ui_prefs()
            except Exception as _exc:
                note_swallowed("qt.view:198", _exc)
        if not getattr(self, "closing", False):
            self.close_station("mise a jour")
        QApplication.exit(int(code))

    EXIT_GUARD_S = 20.0

    def start_exit_guard(self, code, reason, delay_s=None, leave=None):
        """2.41.1 — sortie garantie. Chez F4NMK, 3 redémarrages de mise à jour sur 8 sont restés bloqués à la fermeture
        (le 27/12, station arrêtée de 14:07 à 15:41 UTC) : dernière ligne du journal juste avant la fermeture de l'audio
        et du port série. Si le programme n'est pas sorti après 20 s, il est arrêté avec le même code, et le gardien le
        relance. L'état des fils est écrit dans configuration/demarrage/fermeture_bloquee.txt."""
        import os
        import threading
        import time

        def guard():
            time.sleep(self.EXIT_GUARD_S if delay_s is None else delay_s)
            try:
                from wefax_station.core.freeze_watch import format_stacks
                from wefax_station.launcher import _diagnostic_dir

                with open(_diagnostic_dir() / "fermeture_bloquee.txt", "w", encoding="utf-8") as f:
                    f.write(f"Fermeture bloquée ({reason}), sortie forcée, code {code}\n{format_stacks()}\n")
                marker = getattr(self, "_session_marker", None)
                if marker is not None:
                    marker.closed(reason)
            except Exception as _exc:
                note_swallowed("qt.view:garde", _exc)
            (leave or os._exit)(int(code))

        from wefax_station.launcher import note_closing

        note_closing(code, reason)  # 2.42.0 — le gardien agit si ce programme est gelé en entier
        t = threading.Thread(target=guard, daemon=True, name="garde-fermeture")
        t.start()
        return t

    def show_update_indicator(self, info):
        """2.31.2 — voyant « Mise à jour » de la barre d'outils (None : caché)."""
        w = getattr(self, "window", None)
        if w is not None and hasattr(w, "show_update_indicator"):
            w.show_update_indicator(info)

    def show_alert_banner(self, text, notify=False):
        """2.28.0 — bandeau rouge persistant (None : l'efface)."""
        w = getattr(self, "window", None)
        if w is None:
            return
        w.show_alert_banner(text, notify=notify and not self.headless)

    def show_vfo_moved(self, dials):
        """2.53.0 — (cadran lu, cadran voulu) en kHz ; None : rien à signaler."""
        w = getattr(self, "window", None)
        if w is not None:
            w.show_vfo_moved(dials)

    def show_audio_source(self, text):
        self.window.lbl_audio.setText(str(text))

    def show_weather_report(self, text):
        self._qt_weather_report = text

    def show_reception_counter(self, text):
        self.window.lbl_counter.setText(str(text))

    def show_busy_badge(self, text, bg, fg):
        self.window.lbl_busy.setText(str(text))
        self.window.lbl_busy.setStyleSheet(f"background:{bg}; color:{fg}; padding:2px 8px; font-weight:bold;")

    def show_protocol_stage(self, stage_code):
        self.window.lbl_stage.setText(f"Étape APT : {stage_code}")

    def show_archive_state(self, text):
        self.window.lbl_archive.setText(str(text))

    def show_sector_outlook(self, nc):
        # 2.22.0 — la frise 0 → 12 h au point de l'opérateur, en une ligne, quand elle existe
        ol = getattr(getattr(self, "hybrid_arbiter", None), "last_outlook", None)
        missing = bool((ol and ol.get("no_position")) or nc.get("no_position"))
        self._outlook_style("hint" if missing else "")
        if missing:  # 2.22.1 ; 2.23.0 : pastille cliquable qui ouvre le bon onglet des réglages
            self.window.lbl_outlook.setText("📍 Position non renseignée — cliquer pour la régler")
            self.window.lbl_outlook.setToolTip("Sans votre position (ou la zone à couvrir), le temps « chez vous » "
                                               "n'est pas calculé. Locator ou latitude / longitude, une seule fois "
                                               "(Réglages › Plan de réception).")
            return
        if ol and any(c["cell"] for c in ol.get("cells", ())):
            from wefax_station.weather.outlook import dir_abbr, grade

            def short(c):
                x = c["cell"]
                if x is None:
                    return "—"
                f = f"{x['bft_lo']}" if x["bft_lo"] == x["bft_hi"] else f"{x['bft_lo']}-{x['bft_hi']}"
                return f"{dir_abbr(x['deg']) or 'VAR'} {f}"

            by = {c["h"]: c for c in ol["cells"]}
            parts = [f"+{h} h {short(by[h])}" for h in (3, 6, 12) if h in by]
            c6 = by.get(6)
            tail = f" · fiab. {grade(c6['conf'])} ({c6['conf_kind']})" if c6 else ""
            self.window.lbl_outlook.setText("⏱ " + " · ".join(parts) + tail)
            self.window.lbl_outlook.setToolTip("Vent prévu en mer près de chez vous (force Beaufort). Détail, message de "
                                               "secours et fiabilité mesurée : Bulletin météo › Les 12 prochaines heures.")
            return
        rel = nc.get("reliability", {})
        lvl = nc.get("level")
        txt = f"Secteur 3-6 h : {lvl} · fiab. {rel.get('score', '?')} % [{rel.get('grade', '?')}]" if lvl else "Secteur 3-6 h : pas de prévision reçue"
        self.window.lbl_outlook.setText(txt)

    def _outlook_style(self, name):
        lbl = self.window.lbl_outlook
        if lbl.objectName() != name:
            lbl.setObjectName(name)
            lbl.setStyleSheet("" if name else "color:#cbd5e1; font-size:9pt; font-weight:bold;")
            lbl.style().unpolish(lbl)
            lbl.style().polish(lbl)

    def show_day_night(self):
        h = datetime.now(timezone.utc).hour
        text = f"☀️ JOUR UTC ({h:02d}h)" if 6 <= h < 18 else f"🌙 NUIT UTC ({h:02d}h)"
        tip = ""
        # 2.26.0 — MUF prévue du trajet de la famille écoutée, détail en infobulle (fenêtre Prévision de propagation)
        try:
            adv = self.propagation_advisor()
            arb = getattr(self, "hybrid_arbiter", None)
            fam = arb.upcoming_wefax_family() if arb is not None else "DWD"
            stations = self.propagation_families().get(fam, [])
            b = adv.best(stations) if stations else None
            if b is not None:
                # même longueur que « 🌙 NUIT UTC (20h) » : la barre ne s'abrège pas pour autant (l'heure est sur l'horloge)
                text = ("☀️ JOUR" if 6 <= h < 18 else "🌙 NUIT") + f" · MUF {b[1]['muf']:.1f}"
                import time as _t

                cache = getattr(self, "_prop_tip", (0.0, "", ""))
                if _t.monotonic() - cache[0] > 300 or cache[1] != fam:  # plan des 24 h : ≈ 50 ms, 1 fois / 5 min
                    cache = (_t.monotonic(), fam, "\n".join(adv.summary({fam: stations}))
                             + "\n(Réception › Prévision de propagation)")
                    self._prop_tip = cache
                tip = cache[2]
        except Exception as _exc:
            note_swallowed("qt.view:294", _exc)
        self.window.lbl_daynight.setText(text)
        self.window.lbl_daynight.setToolTip(tip)
        self._sync_ui_from_hardware()

    # ------------------------------------------------------------------ poste et options
    def _refresh_vfo_now(self):
        w = getattr(self, "window", None)
        if w is not None:
            try:
                st = self.vfo_state()
                w.vfo.callsign = self.operator_callsign_var.get().strip().upper()
                w.vfo.face_logo = self.face_logo()
                arb = getattr(self, "hybrid_arbiter", None)
                if arb is not None:  # 2.22.1 — pas de QTH affiché tant qu'il n'est pas renseigné
                    w.vfo.qth = tuple(arb.plan["qth"]) if arb.plan.get("qth_set") else None
                w.vfo.update_state(st)
                w.chips.update_state(st)  # 2.18.0 — puces sous les bargraphes
                if hasattr(w, "quick"):
                    w.quick.sync()
            except Exception as exc:
                self._report_loop_error("bandeau du poste", exc)

    def show_option_states(self):
        self._refresh_vfo_now()

    def show_decoding_state(self):
        from wefax_station.qt.widgets import PRESENTATIONS

        on = bool(getattr(self, "rx_decoding_active", True))
        b = self.window.btn_rx
        b.setChecked(on)
        p = PRESENTATIONS.get(getattr(self.window, "presentation", "standard"), PRESENTATIONS["standard"])
        self.window.set_bar_text(b, p["rx_on"] if on else p["rx_off"])

    def show_display_mode(self, mode):
        self.display_mode = mode
        self.refresh_image_view()

    def show_image_settings(self):
        self.refresh_image_view()

    def show_radio_controls(self):
        self._refresh_vfo_now()
        self.refresh_programme_view()
        d = self._qt_dialog("settings")
        if d is not None:
            d.sync()

    def show_radio_state(self, is_rtty, reliability, net_ok):
        self._refresh_vfo_now()
        self.show_decoding_state()
        self.window.lbl_net.setText("🌐 Réseau" if net_ok else "🔒 Hors ligne")
        self.show_auto_button()

    def show_auto_button(self):
        arb = getattr(self, "hybrid_arbiter", None)
        manual = bool(
            arb is not None
            and (
                arb.requested_mode in ("MANUEL", "RELECTURE")
                or getattr(arb, "manual_hold", False)
                or getattr(arb, "operator_choice", None) is not None
            )
        )
        self.window.btn_auto.setVisible(manual)

    def show_adrasec_mode(self):
        a = getattr(self.window, "actions", {}).get("report")
        if a is not None:
            a.setText(self.report_label() + " (1 clic)")

    def show_logo(self):
        pass

    def show_bulletin_draft(self, text):
        self._qt_bulletin_draft = text

    def save_bulletin_draft(self):
        return False  # éditeur de bulletin : pas encore dans la version Qt

    # ------------------------------------------------------------------ image et vues
    def refresh_image_view(self):
        w = getattr(self, "window", None)
        if w is None:
            return
        # 2.31.4 — la rotation (↶ / ↷ 90°) est appliquée à l'affichage : avant, elle n'agissait que sur le fichier
        # enregistré à la fin de la carte, et rien ne tournait en consultation d'une carte de l'historique
        import numpy as np

        if getattr(self, "pin_completed", False) and getattr(self, "completed_rgb", None) is not None:
            img, k = self.completed_rgb, int(getattr(self, "consult_rotation", 0) or 0)  # consultation
        else:
            img = self.raw_wefax_img if getattr(self, "display_mode", "PROCESSED") == "RAW" else self.processed_wefax_img
            k = int(getattr(self, "rotation_quarters", 0) or 0)
        w.chart.set_array(np.rot90(img, k=-k) if k % 4 else img)
        self._qt_consult_banner()
        if self.rx_current_line == 0 and not getattr(self, "is_busy", False):
            w.lbl_busy.setText("🟢 ARMÉ 120 RPM")  # feuille neuve : plus de numéro de ligne de la carte précédente
            w.lbl_busy.setStyleSheet("background:#064e3b; color:#6ee7b7; padding:2px 8px; font-weight:bold;")

    def refresh_signal_views(self):
        """Bargraphes de télémétrie, spectre BF et SNR (appelé par la boucle de réception)."""
        w = self.window
        snr = float(getattr(self, "current_snr_db", 0.0) or 0.0)
        w.lbl_snr.setText("SNR —" if self.station_silence() else f"SNR {snr:+.1f} dB")
        try:
            arb = getattr(self, "hybrid_arbiter", None)
            rtty = bool(arb is not None and arb.active_pipeline == "RTTY")
            w.bargraphs.dimmed = ()  # 2.34.0 — la copie du mode inactif n'est plus affichée (quality_rows)
            if hasattr(w, "teleprinter_auto"):  # 2.32.0 — condensé : téléscripteur seulement pendant un bulletin
                import time as _time

                last = float(getattr(arb, "rtty_last_text_mono", 0.0) or 0.0) if arb is not None else 0.0
                recent = bool(last) and _time.monotonic() - last < getattr(w, "TELE_KEEP_S", 300)
                w.teleprinter_auto(rtty or recent)
            if rtty != getattr(self, "_text_layout_on", False) and hasattr(w, "text_mode_layout"):
                self._text_layout_on = rtty
                w.text_mode_layout(rtty)
            rows = self.quality_rows()
            w.bargraphs.set_rows(rows)
            st = self.spectrum_state()
            w.spectrum.set_state(st)
            lcd = w.vfo.ham.lcd if hasattr(w, "vfo") and hasattr(w.vfo, "ham") else None
            if lcd is not None and getattr(lcd, "split_spectrum", False):  # spectre et mesures dans la façade
                lcd.spectrum_state = st
                ren = getattr(w.bargraphs, "rename", {}) or {}
                # 2.32.1 — bargraphes de la façade : S/N bande, porteuse, copie du mode en cours
                lcd.measures = [(ren.get(r[0], r[0]), r[1], r[2]) for r in rows
                                if r[0] in ("Bande / réf.", "Pic / réf.", "Stabilité")
                                or (r[0].startswith("Qualité") and r[0] not in w.bargraphs.dimmed)]
                lcd.update()
            if getattr(w, "presentation", "") == "radioamateur":  # panneau ou afficheur de la façade
                w.waterfall.push(st)
            header = st["header"]
            from wefax_station.qt.widgets import PRESENTATIONS

            if getattr(w, "presentation", "standard") == "radioamateur":
                header = header.replace("SPECTRE BF", PRESENTATIONS["radioamateur"]["spectrum"])
            w.lbl_spectrum.setText(header)
        except Exception as exc:
            self._report_loop_error("télémétrie", exc)

    def hide_roi_overlays(self):
        pass

    def show_live_view(self):
        self.pin_completed = False
        self.consult_rotation = 0
        self.viewing_archived_file = None
        self.show_archive_state("")  # 2.17.1 — « Consultation : … » restait affiché après le retour au direct
        self.refresh_image_view()

    def return_to_live_view(self):
        name = getattr(self, "viewing_archived_file", None)
        self.show_live_view()
        if name:
            self.log_event("📡 Nouvelle carte en réception : retour automatique à la vue en direct.")

    def view_idle_check(self):
        """Consultation sans action depuis 90 s pendant une réception : retour automatique au direct."""
        import time as _time

        if not getattr(self, "viewing_archived_file", None) or not getattr(self, "pin_completed", False):
            return False
        idle = _time.monotonic() - float(self.__dict__.get("_qt_consult_t0", _time.monotonic()))
        if self._live_chart_in_progress() and idle >= self.CONSULT_IDLE_RETURN_S:
            self.log_event(
                f"📡 Consultation sans action depuis {int(idle)} s pendant une réception "
                f"(L.{int(self.rx_current_line)}) : retour automatique à la vue en direct."
            )
            self.show_live_view()
            return True
        self._qt_consult_banner(idle)
        return False

    def consult_archive(self, path):
        """Affiche une carte archivée (historique)."""
        import time as _time
        from pathlib import Path

        try:
            meta = self.load_archive(path)
        except Exception as exc:
            self.notify_error("Archive", str(exc))
            return
        self._qt_consult_t0 = _time.monotonic()
        self.consult_rotation = 0  # 2.31.4 — chaque carte consultée s'ouvre dans son sens
        self.show_archive_state("Consultation : " + Path(path).name)
        self.refresh_image_view()
        return meta

    def consult_last_chart(self):
        """Affiche la dernière carte complète reçue."""
        import time as _time

        if getattr(self, "completed_rgb", None) is None:
            self.notify_info("Dernière carte", "Aucune carte en mémoire ; ouvrir l'historique.")
            return
        self.pin_completed = True
        self.consult_rotation = 0
        self.viewing_archived_file = "dernière carte reçue"
        self._qt_consult_t0 = _time.monotonic()
        self.refresh_image_view()

    def _qt_consult_banner(self, idle=None):
        w = getattr(self, "window", None)
        if w is None:
            return
        name = getattr(self, "viewing_archived_file", None) if getattr(self, "pin_completed", False) else None
        if not name:
            w.show_consult(None)
            return
        from pathlib import Path

        label = Path(str(name)).name if Path(str(name)).exists() else str(name)  # carte Internet : nom en clair
        txt = f"🗂 Consultation : {label}"
        if self._live_chart_in_progress():
            left = self.CONSULT_IDLE_RETURN_S - int(idle or 0)
            txt += f" — carte en réception : retour au direct dans {max(0, left)} s"
        w.show_consult(txt)

    def restore_displayed_chart(self):
        n = int(self.rx_current_line) or len(self.raw_wefax_img)
        out = self.dsp.restore_image_v1_9(
            self.raw_wefax_img[:n],
            use_fft_notch=self.fft_notch_var.get(),
            use_structure_tensor=self.tensor_var.get(),
            use_adaptive_bin=self.adapt_bin_var.get(),
        )
        self.processed_wefax_img[:n] = np.asarray(out)[:n]
        self.refresh_image_view()

    def apply_auto_slant(self, pixels_per_line, confidence):
        if confidence < 55.0 or not np.isfinite(pixels_per_line) or abs(pixels_per_line) > 0.12:
            return
        value = float(pixels_per_line) / 25.0
        self.set_slant_value(value)
        self.log_event(f"Slant estime : {pixels_per_line:+.5f} px/ligne ; commande={value:+.6f}")

    def refresh_station_table(self):
        pass

    def periodic_view_refresh(self):
        self.refresh_programme_view()
        self._refresh_vfo_now()

    def refresh_programme_view(self):
        arb = getattr(self, "hybrid_arbiter", None)
        w = getattr(self, "window", None)
        if arb is None or w is None:
            return
        try:
            cur, later = arb.plan_summary()
            entries = arb.upcoming_entries(n=4)
            nxt = " · ".join(str(e) for e in entries)
            w.vfo.set_programme(cur, nxt or later)  # 2.18.0 — dans le bandeau du poste
        except Exception as exc:
            self._report_loop_error("programme", exc)

    def refresh_propagation_views(self):
        d = self._qt_dialog("stations")
        if d is not None:
            d.table.fill()
        d = self._qt_dialog("propagation")
        if d is not None:
            d.refresh()
        d = self._qt_dialog("settings")
        if d is not None and d.tabs.currentIndex() == 3:
            d.plan_table.fill()

    # ------------------------------------------------------------------ bulletins et téléscripteur
    def refresh_bulletins_view(self, scanning_station=None, stations_changed=False):
        import time as _t

        try:
            now = _t.monotonic()
            if now - getattr(self, "_tele_head_t", 0.0) >= 1.0:  # une fois par seconde suffit
                self._tele_head_t = now
                self.refresh_teleprinter_panel()
        except Exception as exc:
            self._report_loop_error("téléscripteur", exc)
        d = self._qt_dialog("teleprinter")
        if d is not None:
            if stations_changed:
                d.sync_station_combo()
            d.refresh_status(scanning_station=scanning_station)

    def append_bulletin_text(self, text):
        """Texte RTTY / NAVTEX décodé en direct : archivage par l'arbitre (tampon, un fichier par bulletin),
        puis affichage dans le téléscripteur (2.17.0 ; avant, la version Qt n'archivait pas les bulletins)."""
        arb = getattr(self, "hybrid_arbiter", None)
        saved = arb.receive_rtty_text(str(text)) if arb is not None else self.append_teleprinter(text)
        d = self._qt_dialog("teleprinter")
        if d is not None:
            d.append_live(str(text), bool(saved))

    def append_teleprinter(self, text):
        self.window.txt_teleprinter.append(text)

    def show_teleprinter(self, on, station=None, item=None):
        dock = self.window.dock_teleprinter
        if not on:
            self.refresh_teleprinter_panel()
            return
        st = station or {}
        proto = "NAVTEX SITOR-B" if "NAVTEX" in str(st.get("protocol", "")) else "RTTY ITA2"
        dock.setWindowTitle(f"Téléscripteur — {st.get('id', '?')} · {float(st.get('freq', 0.0)):.1f} kHz · {proto}")
        dock.show()
        dock.raise_()  # 2.20.0 — onglet mis devant le journal au début du bulletin
        self.refresh_teleprinter_panel()

    def refresh_teleprinter_panel(self):
        """En-tête du téléscripteur de la fenêtre principale : voyant, émetteur, caractères, fiabilité."""
        from wefax_station.weather.reliability import WeatherReliabilityEstimator

        arb = getattr(self, "hybrid_arbiter", None)
        panel = getattr(self.window, "txt_teleprinter", None)
        if arb is None or not hasattr(panel, "set_status"):
            return
        st = arb.active_rtty_station
        m = arb.rtty.last_metrics or {}
        if arb.active_pipeline != "RTTY":
            panel.set_status("idle", "", "le téléscripteur s'ouvre au début du prochain bulletin")
            return
        state = "decode" if (m.get("signal_compatible") and m.get("bit_clock_locked")) else (
            "fsk" if m.get("signal_compatible") else "squelch")
        rel = WeatherReliabilityEstimator.compute_rtty_reliability(arb.rtty, arb.rtty_raw_buffer)
        proto = m.get("protocol", "RTTY")
        station = f"{st['id']} · {st['freq']:.1f} kHz · {proto} {st['baud']:.0f} Bd / {st['shift_hz']:.0f} Hz"
        info = (f"{arb.rtty.accepted_chars} car. · {rel['badge_text']} · Mark {m.get('mark_snr_db', 0):+.0f} dB · "
                f"Space {m.get('space_snr_db', 0):+.0f} dB")
        panel.set_status(state, station, info)

    # ------------------------------------------------------------------ fenêtres secondaires (2.17.0)
    def show_sources_window(self, refresh=True):
        d = self.window.open_sources()
        if refresh:
            self.schedule_planner.trigger_web_schedule_sync(manual=True)
        return d

    def refresh_sources_window(self):
        d = self._qt_dialog("sources")
        if d is not None:
            d.fill()

    def close_sources_window(self):
        d = self._qt_dialog("sources")
        if d is not None:
            d.close()

    def show_web_chart(self, img_arr, source_label):
        """Carte Internet affichée en consultation (bandeau, retour automatique au direct)."""
        import time as _time

        name = self.load_web_chart(img_arr, source_label)
        self._qt_consult_t0 = _time.monotonic()
        self.show_archive_state("Consultation : " + name)
        self.refresh_image_view()

    def show_winlink_session(self, gw):
        self.window.show_winlink_banner(gw)
        d = self._qt_dialog("winlink")
        if d is not None:
            d.update_steps()

    def show_recording_state(self):
        rec = getattr(self, "audio_recorder", None)
        on = bool(rec is not None and rec.active)
        b = self.window.btn_rec
        b.setChecked(on)
        b.setText("⏺ REC ON" if on else "⏺ REC")
        b.setStyleSheet("background:#b91c1c; color:#fff; font-weight:bold;" if on else "")

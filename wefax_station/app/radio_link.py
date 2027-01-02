"""Liaison radio : CAT / CI-V, entrée audio USB, réglages RF et boucle RF automatique.

2.15.14 — sans interface : aucun widget, aucune minuterie Tkinter. Les réglages saisis, l'affichage et les
questions à l'opérateur passent par les services de l'application (INTERFACE.md, section 2 ; Tkinter :
app/station_view.py et app/lifecycle.py).
"""

from wefax_station.core.errors import note_swallowed
import ctypes
import queue
import sys
import threading
import time
import numpy as np
from wefax_station.core.stations import is_rtty_frequency
from wefax_station.deps import HAS_AUDIO, HAS_SERIAL, sd, serial
from wefax_station.weather.reliability import WeatherReliabilityEstimator
from wefax_station.dsp.passband import measure_passband
from wefax_station.radio.profiles import REQUIRED_AUDIO_BAND
from wefax_station.radio.auto_preamp import AutoPreamp
from wefax_station.radio import auto_rf_gain as _arg


def is_radio_audio_input(name) -> bool:
    """Entrée audio du poste (IC-705 : « USB Audio CODEC »), d'après son nom Windows."""
    up = str(name or "").upper()
    return "USB AUDIO CODEC" in up or "IC-705" in up or "ICOM" in up


class RadioLinkMixin:
    # --------------------------------------------------------- connexion
    STARTUP_RADIO_RETRY_MS = 15000

    def _startup_cat_autostart(self):
        """Démarrage : connexion CAT puis scan de toutes les fréquences pour retenir la meilleure carte.

        Si la radio est éteinte (ou le câble absent), aucune boîte bloquante : l'application réessaie
        toutes les 15 s et lance le scan dès que la radio répond.
        """
        if self.radio.port_open and self.radio.handshake_ok:
            self._startup_waiting_radio = False
            return
        if getattr(self, "carrier_scan_active", False):
            return
        if getattr(self, "winlink_session_active", False):  # 2.8.7 : le poste est prêté à VARA HF
            self.call_later(self.STARTUP_RADIO_RETRY_MS, self._startup_cat_autostart)
            return
        if getattr(self, "replay_active", False):
            # 2.16.0 — relecture d'un WAV : pas de tentative CAT (elle suspend la réception et perdait des
            # morceaux de l'enregistrement quand le poste est absent) ; nouvel essai après la relecture
            self.call_later(self.STARTUP_RADIO_RETRY_MS, self._startup_cat_autostart)
            return
        first = not getattr(self, "_startup_waiting_radio", False)
        self._startup_waiting_radio = True
        if first:
            self.log_event("Démarrage : connexion CAT automatique puis scan des fréquences WEFAX...")
        if self.connection_busy:
            self.call_later(self.STARTUP_RADIO_RETRY_MS, self._startup_cat_autostart)
            return
        # après Winlink : pas de scan, l'automatisme reprend lui-même le plan de réception
        self._connect_serialized(scan_after=not getattr(self, "_wl_reconnect_hint", False))

    def _report_busy_ports(self, busy):
        """2.22.4 — port refusé par Windows : dit une fois qui peut le tenir et que la reprise sera automatique."""
        from wefax_station.radio.port_busy import busy_message, suspect_programs

        if busy == getattr(self, "_busy_ports_reported", None):
            self._busy_port_reminder(busy)
            return
        self._busy_ports_reported = list(busy)
        import time as _t

        self._busy_since_mono = _t.monotonic()
        self._busy_last_reminder_mono = self._busy_since_mono
        suspects = suspect_programs()
        self._busy_suspects = list(suspects)
        self.log_event(busy_message(busy, getattr(self.radio, "last_good_port", None), suspects))
        self._busy_port_alert(busy, 0.0, first=True)

    BUSY_REMINDER_S = 3600

    def _busy_port_reminder(self, busy):
        """2.28.0 — audit du 19/12 : COM14 tenu par Decodium de 20:27 à 06:49, un seul message à 20:31 et rien
        ensuite ; dix heures sans carte, sans que rien ne le montre. Le nouvel essai d'ouverture (toutes les 15 s)
        continue ; le journal le rappelle chaque heure et le bandeau rouge reste affiché jusqu'à la libération."""
        import time as _t

        now = _t.monotonic()
        since = getattr(self, "_busy_since_mono", None) or now
        if now - getattr(self, "_busy_last_reminder_mono", since) < self.BUSY_REMINDER_S:
            return
        self._busy_last_reminder_mono = now
        self._busy_port_alert(busy, now - since, first=False)

    def _busy_port_alert(self, busy, elapsed_s, first):
        from wefax_station.radio.port_busy import busy_alert_text

        text = busy_alert_text(busy, elapsed_s, getattr(self, "_busy_suspects", ()))
        if not first:
            self.log_event(text)
        alert = getattr(self, "show_alert_banner", None)
        if alert is not None:
            try:
                alert(text, notify=True)
            except Exception as exc:
                self.log_event(f"Bandeau d'alerte indisponible : {exc!r}")

    def _startup_retry_later(self, msg):
        if not getattr(self, "_startup_waiting_radio", False):
            return False
        busy = list(getattr(self.radio, "busy_ports", None) or [])
        if busy and not getattr(self, "_wl_reconnect_hint", False):
            self._startup_radio_warned = True  # le message « Allumez la radio » serait faux : le poste répond ailleurs
            self.show_status(f"Port {', '.join(busy)} occupé par un autre programme : fermez-le — reprise automatique "
                             "dès qu'il est libéré")
            self.call_later(self.STARTUP_RADIO_RETRY_MS, self._startup_cat_autostart)
            return True
        if getattr(self, "_wl_reconnect_hint", False):
            if not getattr(self, "_startup_radio_warned", False):
                self._startup_radio_warned = True
                self.log_event(
                    "📮 Après Winlink : le poste ne répond pas encore (" + str(msg) + "). Si la fenêtre "
                    "« Vara HF Winlink » est encore ouverte dans Winlink Express, fermez-la : elle garde le port. "
                    "Nouvel essai toutes les 15 s."
                )
            self.show_status("Retour de Winlink : fermez la fenêtre « Vara HF Winlink »… nouvel essai toutes les 15 s")
            self.call_later(self.STARTUP_RADIO_RETRY_MS, self._startup_cat_autostart)
            return True
        if not getattr(self, "_startup_radio_warned", False):
            self._startup_radio_warned = True
            self.log_event(
                "📻 Radio non détectée (" + str(msg) + "). Allumez la radio : nouvelle tentative "
                "automatique toutes les 15 s, puis scan des fréquences dès qu'elle répond."
            )
        self.show_status("En attente de la radio HF (allumez le poste)… nouvel essai toutes les 15 s")
        self.call_later(self.STARTUP_RADIO_RETRY_MS, self._startup_cat_autostart)
        return True

    def _one_click(self):
        if self.connection_busy or self.carrier_scan_active:
            return
        self._startup_waiting_radio = False  # l'opérateur reprend la main
        if self.rx_current_line > 25 and not self.waiting_after_stop:
            if not self.ask_yes_no("Réception", "Archiver la carte partielle et relancer le scan ?"):
                return
            self.finish_current_chart("Relance operateur")
        self.rx_current_line = 0
        self.rx_sheet_initialized_for_live = False
        self._connect_serialized(True)

    def _wait_cat(self, count):
        if self.radio.handshake_ok and self.audio_live_connected:
            self._apply_optimal_defaults_preset()
            self._trigger_carrier_scan()
        elif count < 20:
            self.call_later(1000, lambda: self._wait_cat(count + 1))
        else:
            self.notify_warning(
                "Connexion incomplète",
                "CAT ou audio non disponible. Vérifier port, adresse CI-V et périphérique USB. Aucune mesure simulée n'est utilisée.",
            )

    def _run_auto_detect_cat_and_audio(self):
        self._connect_serialized(False)

    def _connect_serialized(self, scan_after):
        if self.connection_busy or self.carrier_scan_active:
            return
        self.connection_busy = True
        self.connection_scan_after = scan_after
        if not self.audio_live_connected:  # 2.8.8 : ne coupe plus un flux audio qui fonctionne
            self._auto_connect_ic705_audio()
        cat = self.cat_settings()
        proto, civ = cat["protocol"], cat["civ"]
        self.set_busy_state(True, "Connexion CAT (tentative automatique)...")

        def worker():
            result = (False, "", 19200, "Tentatives épuisées")
            radio = self.radio
            # 2.22.4 — port tenu par un autre programme à la dernière recherche et toujours tenu : pas de nouvelle
            # recherche complète (13 s de sondes, trois fois), un simple essai d'ouverture suffit
            try:
                still = bool(getattr(radio, "busy_ports", None)) and radio.busy_ports_unchanged()
            except Exception:
                still = False
            if still:
                busy = list(radio.busy_ports)
                result = (False, busy[0], 19200, f"Port occupé par un autre programme : {', '.join(busy)}")
                self.run_on_ui_thread(lambda r=result: self._connection_done(r))
                return
            for attempt in range(1, 4):
                try:
                    if (
                        self.radio.port_open
                        and self.radio.protocol == proto
                        and self.radio.verify_radio_handshake()
                    ):
                        result = (
                            True,
                            self.radio.ser.port,
                            self.radio.ser.baudrate,
                            f"Connexion existante vérifiée (tentative {attempt})",
                        )
                        break
                    self.radio.disconnect()
                    result = self.radio.auto_detect_port_and_connect(proto, civ)
                    if result[0] or getattr(self.radio, "busy_ports", None):
                        break  # 2.22.4 — port occupé : réessayer aussitôt n'y change rien
                except Exception as exc:
                    result = (False, "", 19200, repr(exc))
                import time as _t

                _t.sleep(1.5)
            self.run_on_ui_thread(lambda r=result: self._connection_done(r))

        threading.Thread(target=worker, daemon=True).start()

    def _connection_done(self, result):
        ok, port, baud, msg = result
        self.connection_busy = False
        self.set_busy_state(False)
        if port:
            self.show_cat_port(port, baud)
        self._sync_ui_from_hardware()
        busy = [] if ok else list(getattr(self.radio, "busy_ports", None) or [])
        if not (busy and busy == getattr(self, "_busy_ports_reported", None)):
            self.log_event("Connexion terminée : " + str(msg))  # 2.22.4 — pas répété toutes les 15 s
        if not ok:
            if busy:
                self._report_busy_ports(busy)
                self._startup_waiting_radio = True  # reprise automatique, même après un clic sur « Connecter »
            if self._startup_retry_later(msg):
                return
            self.notify_warning("Connexion CAT échouée", "CAT non établi après 3 tentatives.\n" + str(msg))
            return
        if getattr(self, "_busy_ports_reported", None):
            import time as _t

            lost = _t.monotonic() - (getattr(self, "_busy_since_mono", None) or _t.monotonic())
            from wefax_station.radio.port_busy import format_duration

            self.log_event(f"🔓 Port {', '.join(self._busy_ports_reported)} libéré : liaison avec le poste rétablie "
                           f"sur {port} après {format_duration(lost)} sans réception ; la station reprend son "
                           "fonctionnement normal.")
            self._busy_ports_reported = None
            self._busy_since_mono = None
            alert = getattr(self, "show_alert_banner", None)
            if alert is not None:
                try:
                    alert(None)
                except Exception as _exc:
                    note_swallowed("app.radio_link:250", _exc)
        self._wl_reconnect_hint = False
        if getattr(self, "_startup_waiting_radio", False):
            self._startup_waiting_radio = False
            if getattr(self, "_startup_radio_warned", False):
                self.log_event("📻 Radio détectée : connexion établie, lancement du scan des fréquences.")
        self.radio.apply_optimal_wefax_rx_profile(filter_idx=1)
        scan = self.connection_scan_after
        self.connection_scan_after = False
        if not self.audio_live_connected:
            # 2.8.8 : la carte son USB du poste apparaît souvent quelques secondes après le port COM
            self.log_event("CAT OK : recherche de l'entrée audio USB du poste (jusqu'à 30 s)…")
            self._await_audio_then_scan(0, scan)
            return
        if scan:
            self._apply_optimal_defaults_preset()
            self._trigger_carrier_scan()  # vérifie CAT + audio réel et protège une carte en cours

    AUDIO_WAIT_STEPS = 10  # 10 × 3 s

    def _await_audio_then_scan(self, step, scan):
        if getattr(self, "closing", False) or getattr(self, "winlink_session_active", False):
            return
        if not self.audio_live_connected:
            self._auto_connect_ic705_audio()
        if self.audio_live_connected:
            self.log_event("🎙️ Entrée audio du poste retrouvée : " + self.audio_device_selection())
            if scan:
                self._apply_optimal_defaults_preset()
                self._trigger_carrier_scan()
            return
        if step + 1 < self.AUDIO_WAIT_STEPS:
            self.call_later(3000, lambda: self._await_audio_then_scan(step + 1, scan))
            return
        self.log_event(
            "⚠️ CAT OK mais aucune entrée audio USB du poste. Vérifiez le câble USB "
            "(il transporte le son et la CAT) ou choisissez l'entrée dans Réglages > Audio RX."
        )
        self.show_status("CAT OK — entrée audio du poste introuvable (voir Réglages > Audio RX)")

    # ------------------------------------------- surveillance branchement à chaud
    HOTPLUG_PERIOD_MS = 5000

    def _radio_hotplug_watch(self):
        """2.8.8 : surveille le branchement / débranchement du câble USB du poste.

        - radio absente puis ports COM qui changent → reconnexion automatique (CAT + audio + scan) ;
        - flux audio muet depuis plus de 6 s (câble arraché) → bascule propre en « radio absente »,
          puis reprise automatique dès que le câble revient.
        """
        if getattr(self, "closing", False):
            return
        try:
            self._radio_hotplug_check()
        except Exception as exc:
            self.log_event(f"Surveillance USB : {exc!r}")
        self.call_later(self.HOTPLUG_PERIOD_MS, self._radio_hotplug_watch)

    def _com_signature(self):
        if not HAS_SERIAL:
            return ()
        try:
            return tuple(sorted(p.device for p in serial.tools.list_ports.comports()))
        except Exception:
            return ()

    def _radio_hotplug_check(self):
        if (
            getattr(self, "winlink_session_active", False)
            or getattr(self, "replay_active", False)
            or self.connection_busy
            or getattr(self, "carrier_scan_active", False)
        ):
            return
        sig = self._com_signature()
        prev = getattr(self, "_hotplug_com_sig", None)
        self._hotplug_com_sig = sig
        cat_ok = self.radio.port_open and self.radio.handshake_ok
        # câble arraché : plus aucun bloc audio
        cb = getattr(self, "last_audio_callback", 0.0)
        if self.audio_live_connected and cb and time.monotonic() - cb > 6.0:
            self.log_event("🔌 Plus de son du poste depuis 6 s : câble USB débranché ? Passage en attente radio.")
            self._close_audio_stream()
            if cat_ok and not self.radio.verify_radio_handshake():
                self.radio.disconnect()
                cat_ok = False
            self._sync_ui_from_hardware()
            self._hotplug_pending = True
            return  # reconnexion au tick suivant (le temps que Windows retire le périphérique)
        if cat_ok and self.audio_live_connected:
            self._hotplug_pending = False
            return
        if getattr(self, "_startup_waiting_radio", False):
            return  # la boucle « en attente de la radio » (essai toutes les 15 s) s'en occupe déjà
        changed = prev is not None and sig != prev and len(sig) >= len(prev)
        if changed or getattr(self, "_hotplug_pending", False):
            self._hotplug_pending = False
            self.log_event("🔌 Poste à rebrancher / rebranché : reconnexion automatique CAT + audio…")
            # 2.12.0 — forcer la fermeture du port "fantôme" (l'objet serial peut encore
            # indiquer port_open=True après un débranchement/rebranchement USB rapide).
            if self.radio.port_open:
                try:
                    self.radio.disconnect()
                except Exception as _exc:
                    note_swallowed("app.radio_link:354", _exc)
            # même mécanique que le démarrage : essais silencieux toutes les 15 s, scan dès que ça répond
            self._startup_waiting_radio = False
            self._startup_radio_warned = False
            self._startup_cat_autostart()

    def _toggle_manual_cat(self):
        if not self.connection_busy and not self.carrier_scan_active:
            self._toggle_manual_cat_base()

    def _toggle_manual_cat_base(self):
        if self.radio.port_open:
            self.radio.disconnect()
            self._sync_ui_from_hardware()
            self.log_event("🔌 Liaison CAT déconnectée.")
            return
        cat = self.cat_settings()
        self.set_busy_state(True, "CONNEXION CAT...")
        try:
            self.radio.connect(cat["port"], cat["baud"], cat["protocol"], cat["civ"])
            self._sync_ui_from_hardware()
        finally:
            self.set_busy_state(False)

    def _refresh_com_ports_list(self):
        if not HAS_SERIAL:
            return
        ports = [p.device for p in serial.tools.list_ports.comports()] or ["COM14", "COM5", "COM3"]
        self.show_com_ports(ports)
        self.log_event(f"🔄 Ports COM actualisés : {ports}")

    # ------------------------------------------------------------- audio
    def _refresh_portaudio(self) -> bool:
        """2.8.8 : PortAudio ne relit la liste des cartes son qu'à son initialisation.

        Une radio branchée APRÈS le lancement restait donc invisible (repli SIMU) jusqu'au
        redémarrage du logiciel. On ré-initialise PortAudio quand aucun flux n'est ouvert.
        """
        if not HAS_AUDIO or getattr(self, "audio_stream", None) is not None:
            return False
        try:
            sd._terminate()
            sd._initialize()
            return True
        except Exception as exc:
            self.log_event(f"Rafraîchissement de la liste audio impossible : {exc!r}")
            return False

    def _enumerate_audio_input_devices(self, refresh=False) -> list:
        dev_list = ["SIMU : Décodeur Synthétique Interne"]
        if not HAS_AUDIO:
            return dev_list
        if refresh:
            self._refresh_portaudio()
        try:
            devices = sd.query_devices()
            for idx, d in enumerate(devices):
                if d.get("max_input_channels", 0) > 0:
                    name = d.get("name", f"Device {idx}")
                    dev_list.append(f"{idx}: {name}")
        except Exception as _exc:
            note_swallowed("app.radio_link:415", _exc)
        return dev_list

    def _on_audio_device_selected(self, event=None):
        sel = self.audio_device_selection()
        if self.audio_stream is not None:
            try:
                self.audio_stream.stop()
                self.audio_stream.close()
            except Exception as _exc:
                note_swallowed("app.radio_link:425", _exc)
            self.audio_stream = None
            self.audio_live_connected = False

        if sel.startswith("SIMU") or not HAS_AUDIO:
            self.audio_fs = 11025
            self.dsp.set_sample_rate(self.audio_fs)
            self.show_audio_source("📈 SPECTRE BF [MODE SIMULATION SYNTHÉTIQUE]")
            return

        try:
            dev_id = int(sel.split(":", 1)[0].strip())
            dev_info = sd.query_devices(dev_id, "input")
            native_fs = int(dev_info.get("default_samplerate", 44100))
            self.audio_fs = native_fs
            self.dsp.set_sample_rate(self.audio_fs)
            self._load_clock_calibration()
            self.audio_ring = np.zeros(int(self.audio_fs * 0.6), dtype=np.float32)
            self.audio_long_ring = np.zeros(int(self.audio_fs * 4.5), dtype=np.float32)

            from wefax_station.dsp.audio_gap import GapCompensator

            gap = self.audio_gap = GapCompensator(self.audio_fs)

            def _audio_cb(indata, frames, time_info, status):
                wall = time.perf_counter()
                overflow = False
                if status:
                    self.audio_status_count = getattr(self, "audio_status_count", 0) + 1
                    overflow = bool(getattr(status, "input_overflow", False))
                mono = indata[:, 0].copy()
                rec = getattr(self, "audio_recorder", None)
                if rec is not None and rec.active:
                    rec.push(mono)
                if getattr(self, "replay_active", False):
                    gap.clear()
                    return  # pendant une relecture, le flux du poste n'alimente pas le décodeur
                self.last_audio_callback = time.monotonic()
                n = len(mono)
                if n < len(self.audio_ring):
                    self.audio_ring[:-n] = self.audio_ring[n:]
                    self.audio_ring[-n:] = mono
                else:
                    self.audio_ring[:] = mono[-len(self.audio_ring) :]
                lr = self.audio_long_ring
                if n < len(lr):
                    lr[:-n] = lr[n:]
                    lr[-n:] = mono
                # 2.26.2 — audio perdu par le pilote (débordement) : silence inséré à sa place (dsp/audio_gap.py)
                for blk in gap.push(mono, wall, overflow):
                    try:
                        self.rx_audio_queue.put_nowait(blk)
                    except queue.Full:
                        self.audio_drop_count = getattr(self, "audio_drop_count", 0) + 1

            # 2.45.0 — accès direct au pilote (essai quand Windows rend muette la voie normale) : tous les canaux de la carte
            api_name = str(sd.query_hostapis(int(dev_info.get("hostapi", 0))).get("name", ""))
            channels = max(1, int(dev_info.get("max_input_channels", 1))) if "WDM-KS" in api_name else 1

            def _open(latency):
                return sd.InputStream(
                    device=dev_id,
                    channels=channels,
                    samplerate=self.audio_fs,
                    dtype="float32",
                    blocksize=int(self.audio_fs * 0.10),
                    latency=latency,
                    callback=_audio_cb,
                )

            # 2.14.5 — tampons larges : la réception n'a pas besoin de faible latence, et un tampon court déborde
            # quand Python est occupé ; chaque débordement décale la suite de la carte (DDH3 du 28/11 18:00 :
            # deux sauts de ~35 px). 2.26.2 — latence « haute » (≈ 0,2 s en MME) encore trop courte : DDK6 du
            # 12/12, deux sauts de ≈ 650 px (≈ 180 ms perdus) ; tampon porté à 1 s, « haute » en repli.
            for k, latency in enumerate(self.AUDIO_INPUT_LATENCY_S):
                stream = None
                try:
                    stream = _open(latency)
                    stream.start()
                    self.audio_stream = stream
                    break
                except Exception:
                    if stream is not None:
                        try:
                            stream.close()
                        except Exception as _exc:
                            note_swallowed("app.radio_link:latence", _exc)
                    if k == len(self.AUDIO_INPUT_LATENCY_S) - 1:
                        raise
            self.audio_live_connected = True
            self.audio_device_name = str(sel)  # 2.36.0 — nommée dans le rapport de l'essai du poste
            self.show_audio_source(f"SPECTRE BF [AUDIO LIVE : {sel[:26]} @ {self.audio_fs} Hz]")
            # 2.9.0 — le message disait « Flux Audio USB » même pour le micro du PC (18/11, 19:32:38 :
            # « Réseau de microphones » annoncé comme flux USB). On nomme l'interface Windows (MME, WASAPI…)
            # et on prévient quand l'entrée n'est pas celle du poste.
            api = ""
            try:
                api = sd.query_hostapis(int(dev_info.get("hostapi", 0))).get("name", "")
            except Exception as _exc:
                note_swallowed("app.radio_link:509", _exc)
            api_txt = f", {api}" if api else ""
            if is_radio_audio_input(sel):
                self.log_event(f"✅ Entrée audio du poste connectée : {sel} ({self.audio_fs} Hz{api_txt}).")
            else:
                self.log_event(
                    f"⚠️ Entrée audio connectée : {sel} ({self.audio_fs} Hz{api_txt}) — ce n'est PAS l'entrée du "
                    "poste (USB Audio CODEC) : le décodage écoute ce périphérique. Réglages › Audio RX pour changer."
                )
        except Exception as exc:
            self.audio_live_connected = False
            self.log_event(f"⚠️ Ouverture audio '{sel}' impossible ({exc}) -> Repli Simulation.")

    # 2.54.0 — 6 s, puis 1 s si la carte son refuse. Quand Windows éteint l'écran ou approfondit la veille, le programme s'arrête
    # environ 3 s (30 et 31/12, 01/01 : sept fois) ; le tampon de 1 s débordait et 2,4 à 3 s de son étaient perdues, soit 5 lignes de
    # carte ou une ligne de bulletin. Ce n'est qu'une réserve : chaque bloc de 0,1 s est remis dès qu'il est plein.
    AUDIO_INPUT_LATENCY_S = (6.0, 1.0, "high")

    def audio_gap_report(self):
        """2.26.2 — trous d'audio comblés depuis le dernier appel, pour le journal (fil de l'interface)."""
        gap = getattr(self, "audio_gap", None)
        # 2.45.0 — le programme lui-même était-il figé au moment d'une perte ? (plus long silence entre deux passages ici)
        tick = time.monotonic()
        beats = self.__dict__.setdefault("_gap_beats", [])
        beats.append(tick)
        while beats and tick - beats[0] > 15.0:
            beats.pop(0)
        if gap is None:
            return
        # drapeaux d'état de la carte son (débordement d'entrée…) : notés au journal, au plus toutes les 10 min
        n = int(getattr(self, "audio_status_count", 0))
        seen = int(getattr(self, "_audio_status_logged", 0))
        now = time.monotonic()
        if n > seen and now - getattr(self, "_audio_status_t", -1e9) >= 600.0:
            self._audio_status_logged, self._audio_status_t = n, now
            self.log_event(
                f"⚠️ Carte son : {n - seen} signalement(s) d'état (débordement d'entrée) depuis le dernier relevé, "
                f"ligne {int(getattr(self, 'rx_current_line', 0) or 0)}."
            )
        while gap.events:
            _w, k, why = gap.events.popleft()
            ms = k / float(gap.fs) * 1000.0
            if why == "vérification":  # 2.45.0
                self.log_event(f"🩹 Perte de son revérifiée : {abs(ms):.0f} ms de silence {'ajoutés' if k > 0 else 'retirés'} "
                               f"(≈ {abs(ms) / 500.0 * 1809:.0f} px).")
                continue
            self.audio_gap_fills = getattr(self, "audio_gap_fills", 0) + 1
            self.audio_gap_last_mono = time.monotonic()  # 2.51.0 — perte mesurée : un saut de ligne tout près est plausible
            line = int(getattr(self, "rx_current_line", 0) or 0)
            if line > 0:
                self._sheet_obj().jump_detector.hint(line)  # 2.55.0 — un saut tout près est cherché avec moins d'exigence
            hold = max([b - a for a, b in zip(beats, beats[1:])], default=0.0)
            self.log_event(
                f"🩹 La carte son a perdu ≈ {ms:.0f} ms d'audio ({why}) vers la ligne {line} : autant de silence "
                f"inséré, la suite de la carte garde son alignement (≈ {ms / 500.0 * 1809:.0f} px évités). Programme "
                + (f"figé {hold:.1f} s au même moment." if hold >= 0.5 * ms / 1000.0 and hold > 0.8
                   else f"actif pendant ce temps (au plus {hold:.1f} s d'attente) : perte côté Windows ou USB.")
            )

    def clear_audio_gap(self):
        gap = getattr(self, "audio_gap", None)
        if gap is not None:
            gap.clear()

    def _close_audio_stream(self):
        if self.audio_stream is not None:
            try:
                self.audio_stream.stop()
                self.audio_stream.close()
            except Exception as _exc:
                note_swallowed("app.radio_link:560", _exc)
            self.audio_stream = None
        self.audio_live_connected = False

    def _direct_audio_index(self, dev_list):
        """2.45.0 — rang, dans la liste, de l'entrée du poste vue par le pilote sans passer par Windows Audio (WDM-KS)."""
        try:
            apis = [str(a.get("name", "")) for a in sd.query_hostapis()]
            for i, item in enumerate(dev_list):
                if is_radio_audio_input(item):
                    d = sd.query_devices(int(item.split(":", 1)[0]), "input")
                    if "WDM-KS" in apis[int(d.get("hostapi", 0))]:
                        return i
        except Exception as _exc:
            note_swallowed("app.radio_link:wdmks", _exc)
        return None

    def _auto_connect_ic705_audio(self, direct=False):
        """Choisit l'entrée audio du poste ; relit la liste des cartes son (radio branchée à chaud).
        `direct` (2.45.0) : entrée du pilote WDM-KS si elle existe, sinon la voie habituelle."""
        if not HAS_AUDIO:
            self.log_event("ℹ️ Module sounddevice absent — Décodage en mode Simulation interne.")
            return False
        if getattr(self, "replay_active", False):
            return self.audio_live_connected
        self._close_audio_stream()
        dev_list = self._enumerate_audio_input_devices(refresh=True)

        best_idx = 0
        for i, item in enumerate(dev_list):
            up = item.upper()
            if is_radio_audio_input(item):
                best_idx = i
                break
            elif "USB" in up and best_idx == 0:
                best_idx = i

        if direct:
            k = self._direct_audio_index(dev_list)
            if k is not None:
                self.show_audio_devices(dev_list, k)
                self._on_audio_device_selected()
                if self.audio_live_connected:
                    return True
        self.show_audio_devices(dev_list, best_idx)
        self._on_audio_device_selected()
        return bool(self.audio_live_connected)

    # ----------------------------------------------------- réglages RF
    def _apply_optimal_defaults_preset(self):
        self.fft_notch_var.set(True)
        self.tensor_var.set(True)
        self.adapt_bin_var.set(False)
        self.qrn_blanker_var.set(True)
        self.upstream_hf_cond_active = True
        self.auto_margin_once_active = True
        self.auto_save_png_active = True
        self.auto_rf_loop_active = True
        self.rx_decoding_active = True
        self.show_option_states()
        self.show_decoding_state()

        self.radio.set_attenuator(False)
        self.radio.set_preamp(1)
        self.radio.apply_optimal_wefax_rx_profile(filter_idx=1)
        self.show_display_mode("PROCESSED")
        self._sync_ui_from_hardware()
        self.restore_displayed_chart()
        self.show_status(
            "⭐ Réglages Optimaux rétablis (USB-D/FIL1/AGC + Conditionneur HF 2D + Auto-Marge).", "#34d399"
        )
        self.log_event(
            "⭐ Réglages Optimaux appliqués (USB-D/FIL1/AGC + Conditionneur HF Live + Restauration active)."
        )

    def _set_rf_preamp(self, level: int):
        self.set_busy_state(True, f"P.AMP {level}...")
        try:
            self.radio.set_preamp(level)
            if level == 0 and self.radio.s_meter_raw < 70:
                self.warn_operator(
                    "P.AMP 0 (IPO) sur signal modéré/faible : risque de perte de rapport signal/bruit (P.AMP 1 recommandé)."
                )
            elif level == 2 and self.radio.s_meter_raw > 140:
                self.warn_operator(
                    "P.AMP 2 sur signal fort : risque de saturation ADC (OVF) et d'intermodulation."
                )
            self._sync_ui_from_hardware()
        finally:
            self.set_busy_state(False)

    def _toggle_rf_att(self):
        self.set_busy_state(True, "ATTÉNUATEUR...")
        try:
            new_att = not self.radio.actual_att
            self.radio.set_attenuator(new_att)
            if new_att and not self.radio.ovf_active and self.radio.s_meter_raw < 150:
                self.warn_operator(
                    "Atténuateur -20 dB activé sans surcharge OVF : cela réduit fortement le SNR du signal WEFAX !"
                )
            self._sync_ui_from_hardware()
        finally:
            self.set_busy_state(False)

    def _on_if_filter_changed(self, fil_idx: int):
        self.radio.set_if_filter(fil_idx)
        self._sync_ui_from_hardware()

    def _toggle_auto_rf_loop(self):
        self.auto_rf_loop_active = not self.auto_rf_loop_active
        if not self.auto_rf_loop_active:
            self._restore_operator_rf_gain("boucle RF automatique coupée")
            self.warn_operator(
                "Contre-réaction RF automatique désactivée : le récepteur ne s'adaptera plus tout seul aux surcharges OVF."
            )
        self.show_option_states()

    # ------------------------------------------- gain RF automatique (2.14.1)
    def _auto_rf_gain_obj(self):
        rg = getattr(self, "auto_rf_gain", None)
        if rg is None:
            rg = self.auto_rf_gain = _arg.AutoRfGain()
        return rg

    def _toggle_auto_rf_gain(self, save=True):
        self.auto_rf_gain_active = not bool(getattr(self, "auto_rf_gain_active", False))
        self._apply_auto_rf_gain(save=save)

    def _apply_auto_rf_gain(self, save=True):
        on = bool(getattr(self, "auto_rf_gain_active", False))
        rg = self._auto_rf_gain_obj()
        # 2.14.4 — seulement une fois le poste connu : au chargement des préférences (avant la connexion
        # CAT), le message s'affichait à tort sur l'IC-705 (journal F4NMK du 28/11, 12:42:29)
        if on and self.radio.port_open and self.radio.handshake_ok and "ICOM" not in self.radio.protocol:
            self.log_event("ℹ️ Gain RF automatique : réservé aux postes Icom (CI-V) ; sans effet sur ce poste.")
        if on:
            known = self.radio.port_open and self.radio.handshake_ok
            rg.set_enabled(True, int(self.radio.actual_rf_gain) if known else None, time.monotonic())
            self.log_event(
                "📶 [Gain RF auto] Activé : essais par paliers de 10 % hors tracé de carte, gardés seulement si le "
                "SNR ne baisse pas ; descente en cas de surcharge OVF ; jamais au-dessus de votre réglage."
            )
        else:
            rg.set_enabled(False, int(self.radio.actual_rf_gain), time.monotonic())
            self._restore_operator_rf_gain("gain RF automatique désactivé")
        self.show_option_states()
        if save and hasattr(self, "save_preferences"):
            self.save_preferences()

    def _restore_operator_rf_gain(self, why):
        rg = getattr(self, "auto_rf_gain", None)
        if rg is None or not rg.lowered_by_auto:
            return
        if int(self.radio.actual_rf_gain) == rg.expected_gain and self.radio.port_open:
            self.radio.set_rf_gain(rg.base_gain)
            self.log_event(f"📶 [Gain RF auto] {why} → retour à votre gain RF {_arg.pct(rg.base_gain)} %.")
        rg.expected_gain = int(self.radio.actual_rf_gain)
        rg.lowered_by_auto = False
        rg.phase = "IDLE"

    def _auto_rf_gain_tick(self, mode, snr, chart_active, now):
        """Renvoie le gain appliqué, ou None. Ne fait rien hors Icom ou si l'option est désactivée."""
        rg = self._auto_rf_gain_obj()
        if "ICOM" not in self.radio.protocol or not rg.enabled:
            return None
        ap = getattr(self, "auto_preamp", None)
        n_tot = rg.events_total
        target = rg.step(
            now,
            snr,
            int(self.radio.actual_rf_gain),
            ovf=bool(self.radio.ovf_active),
            s_raw=int(self.radio.s_meter_raw),
            preamp=int(self.radio.actual_preamp),
            att=bool(self.radio.actual_att),
            chart_active=chart_active,
            other_trial=bool(ap is not None and ap.phase != "IDLE"),
            signal_present=bool(getattr(self, "_ap_present_now", False)),
            qsy_id=int(getattr(self.radio, "qsy_count", 0)),
        )
        n_new = min(len(rg.events), max(0, rg.events_total - n_tot))
        for _, txt in (rg.events[-n_new:] if n_new else []):
            self.log_event(f"📶 [Gain RF auto {mode}] {txt}")
        if target is not None and target != int(self.radio.actual_rf_gain):
            got = self.radio.set_rf_gain(target)
            rg.expected_gain = int(got)
            self.radio.last_auto_rf_action_ts = time.time()
            return got
        return None

    VFO_FOLLOW_MS = 1000

    def _vfo_follow_tick(self):
        """2.14.1 — chaque seconde : le VFO est relu (lecture seule) et l'affichage suit l'opérateur qui
        change de fréquence sur le poste. Le reste de l'état du poste garde la cadence du chien de garde (6 s)."""
        try:
            busy = (
                self.connection_busy
                or self.carrier_scan_active
                or getattr(self, "winlink_session_active", False)
            )
            if not busy and self.radio.port_open and self.radio.handshake_ok:
                if self.radio.poll_vfo_only():
                    self._sync_ui_from_hardware()
            self.refresh_vfo_moved(busy)
        except Exception as exc:
            self.log_event("⚠️ Suivi du VFO : " + repr(exc))
        self.call_later(self.VFO_FOLLOW_MS, self._vfo_follow_tick)

    def refresh_vfo_moved(self, busy=False):
        """2.53.0 — VFO déplacé à la main (F4NMK, 30/12 : heurté pendant deux cartes, pas du poste à 1 kHz, impossible de
        retrouver 3853,10) : la bonne fréquence est affichée, avec un bouton pour la remettre. Rien n'est réglé sans clic."""
        show = getattr(self, "show_vfo_moved", None)
        if show is not None:
            hz = None if busy or getattr(self, "replay_active", False) else self.radio.dial_shift_hz()
            show(None if hz is None else (self.radio.actual_dial_khz, self.radio.dial_target_khz))

    def restore_vfo(self):
        """Clic sur « Remettre » : fréquence du dernier QSY, sans archiver ni couper la carte en cours."""
        if self.connection_busy or self.carrier_scan_active or getattr(self, "winlink_session_active", False):
            return False
        ok = self.radio.restore_dial()
        self._sync_ui_from_hardware()
        self.refresh_vfo_moved()
        return ok

    def keep_vfo(self):
        """Clic sur « Garder » : l'opérateur a changé de fréquence exprès."""
        self.radio.keep_dial()
        self.log_event(f"📌 Fréquence du poste gardée par l'opérateur : cadran {self.radio.actual_dial_khz:.2f} kHz.")
        self.refresh_vfo_moved()

    TUNER_NOTE = ("Avant d'émettre, remettez-le en service (appui bref sur TUNER) : le poste émettrait sur une antenne non "
                  "accordée.")

    def _check_tuner(self):
        """2.48.0 — une fois par connexion : accordeur en marche mis en direct (demande F4NMK du 28/12). Accordé sur une autre
        bande, il désadapte l'antenne en réception. Si l'opérateur le remet en marche ensuite, on n'y touche plus."""
        r = self.radio
        if r.tuner_checked or not bool(getattr(self, "tuner_bypass_active", True)):
            return
        if not (r.port_open and r.handshake_ok) or "ICOM" not in r.protocol:
            return
        with r.lock:
            before, after = r.bypass_tuner()
        if before == 2:
            return  # accord en cours : l'opérateur émet, on revient au cycle suivant
        self._tuner_tries = getattr(self, "_tuner_tries", 0) + 1
        if before is None and self._tuner_tries < 3:
            return  # 2.49.0 — une trame croisée suffit à perdre la réponse : trois essais avant de conclure
        self._tuner_tries = 0
        r.tuner_checked = True
        if before is None:
            raw = getattr(r, "tuner_reply", None)
            why = ("le poste refuse la question (réponse FA) : il ne reconnaît aucun accordeur sur sa prise TUNER" if raw == [0xFA]
                   else f"réponse inattendue ({bytes(raw).hex(' ')})" if raw else "aucune réponse")
            self.log_event(f"🔀 Accordeur : {why}. S'il y en a un dans la ligne d'antenne, mettez-le en BYPASS à la main.")
        elif before == 0:
            self.log_event("🔀 Accordeur à l'arrêt (BYPASS) : l'antenne arrive directement au poste.")
        elif after == 0:
            self.tuner_was_on = True
            self.log_event("🔀 Accordeur en marche : mis à l'arrêt (BYPASS) pour la réception, relu à l'arrêt. " + self.TUNER_NOTE)
        else:
            self.log_event("⚠️ Accordeur en marche et le poste n'a pas confirmé l'arrêt : mettez-le en BYPASS à la main (appui bref "
                           "sur TUNER ; un appui long émet).")

    def _toggle_tuner_bypass(self):
        self.tuner_bypass_active = not bool(getattr(self, "tuner_bypass_active", True))
        self.radio.tuner_checked = False
        self.log_event("🔀 Accordeur mis en BYPASS à chaque connexion." if self.tuner_bypass_active
                       else "🔀 L'application ne touche plus à l'accordeur.")

    # Boucle RF automatique : P.AMP automatique (RTTY et WEFAX) + atténuateur sur surcharge
    def _execute_closed_loop_rf_control(self):
        if self.connection_busy or self.carrier_scan_active or getattr(self, "winlink_session_active", False):
            return
        arb = getattr(self, "hybrid_arbiter", None)
        mode = "RTTY" if (arb is not None and arb.active_pipeline == "RTTY") else "WEFAX"
        valid = self.radio.poll_hardware_state()
        if valid:
            self._check_tuner()
        self._sync_ui_from_hardware()
        if mode == "WEFAX" and self.upstream_hf_cond_active and self.audio_live_connected:
            if self.current_snr_db < 8.0:
                self.dsp.qsb_env_threshold_ratio = 0.36
            elif self.current_snr_db > 15.0:
                self.dsp.qsb_env_threshold_ratio = 0.22
            else:
                self.dsp.qsb_env_threshold_ratio = 0.28
        if not self.auto_rf_loop_active or not valid or not self.radio.handshake_ok:
            return
        self._auto_preamp_tick(mode)

    def _auto_preamp_snr(self, mode):
        """SNR utile du mode en cours, ou None s'il n'y a pas d'émission à suivre.
        2.14.1 — mémorise aussi dans self._ap_present_now si l'émission est entendue À CET INSTANT."""
        now = time.monotonic()
        self._ap_present_now = False
        if not self.audio_live_connected or getattr(self, "replay_active", False):
            return None
        if mode == "RTTY":
            dec = getattr(self, "rtty_decoder", None)
            if dec is None:
                return None
            q = dec.evaluate_rtty_quality_on_chunk(
                self.audio_long_ring.copy(), self.audio_fs, dec.center_hz, dec.shift_hz
            )
            snr = 0.5 * (q["mark_snr_db"] + q["space_snr_db"])
            present = bool(q["valid_fsk"])
        else:
            snr = float(self.current_snr_db)
            present = bool(getattr(self, "carrier_locked", False)) or (
                self.rx_current_line > 0 and not getattr(self, "waiting_after_stop", False)
            )
        if present:
            self._ap_last_present = now
        self._ap_present_now = bool(present)
        if mode == "WEFAX" and not present and self.station_silence() == "muette":
            return None  # 2.49.1 — l'émetteur coupe sa porteuse après le STOP : ce n'est pas du fading, aucun essai de préampli
        # on suit le fading tant que l'émission a été entendue il y a moins de 3 min
        if now - getattr(self, "_ap_last_present", -1e9) > 180:
            return None
        return snr

    def _auto_preamp_chart_active(self, mode):
        """2.9.2 — carte WEFAX en cours de tracé (START reçu, lignes en cours, pas encore de STOP).
        2.32.5 — en RTTY : bulletin dont du texte est arrivé depuis moins de 20 s (mêmes règles plus calmes)."""
        if mode != "WEFAX":
            arb = getattr(self, "hybrid_arbiter", None)
            last = float(getattr(arb, "rtty_last_text_mono", 0.0) or 0.0) if arb is not None else 0.0
            return bool(last) and time.monotonic() - last < 20.0
        return (
            bool(getattr(self, "rx_image_armed", False))
            and int(getattr(self, "rx_current_line", 0) or 0) > 0
            and not getattr(self, "waiting_after_stop", False)
        )

    PREAMP_LOW_BAND_KHZ = 10000.0
    PREAMP_STRONG_RAW = 160  # S9+20 dB sur l'échelle CI-V 0-241 de l'IC-705

    def _preamp_ceiling(self):
        """Cran de préampli maximal : 2 au-dessus de 10 MHz ; 1 en dessous ; 0 en dessous si le signal dépasse S9+20.
        2.47.0 — jamais plus que le réglage de base quand le préampli ne peut rien changer (_preamp_pointless)."""
        if float(self.radio.actual_freq_khz) >= self.PREAMP_LOW_BAND_KHZ:
            cap = min(2, int(getattr(self.radio, "preamp_max", 2)))
        else:
            cap = 0 if int(self.radio.s_meter_raw) >= self.PREAMP_STRONG_RAW else 1
        if self._preamp_pointless():
            cap = min(cap, int(getattr(getattr(self, "auto_preamp", None), "base_level", 1)))
        return cap

    # 2.47.0 — un préampli n'aide que si le bruit propre du poste dépasse ce que l'antenne apporte. Dans 3 kHz, ce bruit
    # vaut environ −119 dBm (facteur de bruit de 20 dB, préampli coupé). Un S-mètre à S5 (−97 dBm, S9 = −73 dBm pour tous
    # les postes HF) en est 22 dB au-dessus, que ce soit du signal ou du bruit de bande : le préampli monterait les deux
    # ensemble. Règle valable pour toute station, sans rien régler. Chez F4NMK du 25 au 28/12/2026 : S-mètre +8 à +11 dB
    # en passant de P.AMP 0 à 1, S/N −0,3 à 0,0 dB (40 passages) ; 77 essais de montée pendant ces 4 jours, 3 gardés.
    PREAMP_NEED_DBM = -97.0
    PREAMP_GAIN_DB = (0.0, 10.0, 16.0)
    PREAMP_LEVEL_WINDOW_S = 90.0

    def _note_antenna_level(self, now):
        """Niveau reçu, ramené à ce qu'il serait sans préampli : mesures des 90 dernières secondes sur cette fréquence."""
        r = self.radio
        key = round(float(r.actual_freq_khz), 1)
        if self.__dict__.get("_ant_level_key") != key:
            self._ant_level_key, self._ant_levels = key, []
        if not getattr(r, "s_meter_valid", False) or r.actual_att:
            return
        level = max(0, min(2, int(r.actual_preamp)))
        self._ant_levels = [(t, v) for t, v in self._ant_levels if now - t <= self.PREAMP_LEVEL_WINDOW_S]
        self._ant_levels.append((now, float(getattr(r, "s_meter_dbm", -127.0)) - self.PREAMP_GAIN_DB[level]))

    def _preamp_pointless(self):
        """Vrai si le niveau reçu dépasse déjà largement le bruit propre d'un récepteur (médiane d'au moins 5 mesures)."""
        if self.__dict__.get("_ant_level_key") != round(float(self.radio.actual_freq_khz), 1):
            return False
        v = [x for _t, x in self.__dict__.get("_ant_levels", ())]
        return len(v) >= 5 and float(np.median(v)) >= self.PREAMP_NEED_DBM

    def _log_preamp_cap(self, cap):
        key = (round(float(self.radio.actual_freq_khz)), cap)
        if getattr(self, "_preamp_cap_logged", None) != key:
            self._preamp_cap_logged = key
            self.log_event(
                f"📶 [P.AMP auto] Plafond P.AMP {cap} sur {self.radio.actual_freq_khz:.1f} kHz ({self.radio.s_meter_label}) : "
                + ("le niveau reçu dépasse déjà largement le bruit propre du poste, un préampli monterait le bruit autant "
                   "que le signal." if self._preamp_pointless() else
                   "sous 10 MHz le bruit de bande dépasse celui du récepteur, un préampli n'ajouterait que de "
                   "l'intermodulation.")
            )

    def _auto_preamp_tick(self, mode):
        def now_paused_ok(ap):
            # choix récent de l'opérateur (pause de 15 min) : on n'y touche pas
            return time.monotonic() >= getattr(ap, "paused_until", -1e9)

        if self.radio.port_open and int(getattr(self.radio, "preamp_max", 2)) == 0:
            return  # 2.35.0 — FT-817/857/897 : ni préampli, ni atténuateur, ni gain RF en CAT
        if getattr(self, "antenna_cut", False):
            return  # 2.39.3 — antenne coupée : un préampli n'y peut rien
        ap = getattr(self, "auto_preamp", None)
        if ap is None:
            ap = self.auto_preamp = AutoPreamp()
        freq = round(float(self.radio.actual_freq_khz), 1)
        if mode != ap.mode or freq != getattr(self, "_ap_freq", None):
            # 2.8.9 — changement de station : un P.AMP 2 posé par l'automatisme sur l'ancienne fréquence ne
            # suit pas sur la nouvelle (le 18/11, retour en WEFAX à 18:35 resté en P.AMP 2)
            # 2.27.5 — aussi un cran au-dessus du réglage de base sans trace d'essai (relève, profil rétabli)
            if (ap.boosted_by_auto or ap.phase != "IDLE" or self.radio.actual_preamp > ap.base_level) \
                    and self.radio.actual_preamp != ap.base_level and now_paused_ok(ap):
                if not self.radio.ovf_active:
                    self.log_event(f"📶 [P.AMP auto] Nouvelle station : retour au réglage de base P.AMP {ap.base_level}.")
                    self.radio.set_preamp(ap.base_level)
            ap.set_mode(mode)
            ap.reset()
            ap.set_station(freq)
            # 2.14.1 — nouvelle station : le gain RF réduit par l'automatisme revient au réglage de l'opérateur
            self._restore_operator_rf_gain("nouvelle station")
            self._auto_rf_gain_obj().reset()
            self._ap_freq = freq
            self._ap_last_present = -1e9
        epoch = getattr(self.radio, "app_profile_epoch", 0)
        if epoch != getattr(self, "_ap_profile_epoch", 0):
            # 2.19.0 — P.AMP posé par un scan ou un contrôle des fréquences : pas un choix de l'opérateur
            self._ap_profile_epoch = epoch
            ap.expected_level = int(self.radio.actual_preamp)
        now = time.monotonic()
        self._note_antenna_level(now)
        snr = self._auto_preamp_snr(mode)
        chart_active = self._auto_preamp_chart_active(mode)
        rg = self._auto_rf_gain_obj()
        n_tot = getattr(ap, "events_total", 0)
        target = ap.step(
            now,
            # 2.14.1 — pendant un essai de gain RF, le P.AMP automatique ne juge pas le SNR (il varie à cause
            # de l'essai, pas du fading)
            None if rg.phase != "IDLE" else snr,
            self.radio.actual_preamp,
            int(self.radio.s_meter_raw),
            bool(self.radio.ovf_active),
            chart_active=chart_active,
        )
        # 2.9.3 — le 19/11 après 07:21, le P.AMP changeait sans aucune ligne au journal : la liste des
        # événements, plafonnée à 20, gardait la même longueur et « events[n:] » était toujours vide
        n_new = min(len(ap.events), max(0, getattr(ap, "events_total", 0) - n_tot))
        cap_now = self._preamp_ceiling()
        for _, txt in (ap.events[-n_new:] if n_new else []):
            # 2.27.9 — sous le plafond de bande, « essai P.AMP 2 » n'est jamais appliqué : le 13/12 sur 7 880 kHz,
            # le journal l'annonçait cinq fois sans qu'aucun « P.AMP demandé=2 » ne suive
            if target is not None and target > cap_now and f"essai P.AMP {target}" in txt:
                txt = (txt.replace(f"essai P.AMP {target}", f"P.AMP {target} non essayé")
                       + f" (plafond P.AMP {cap_now} sur cette bande, réglage actuel P.AMP {int(self.radio.actual_preamp)})")
            self.log_event(f"📶 [P.AMP auto {mode}] {txt}")
        # 2.18.0 — plafond par bande : sous 10 MHz le bruit de bande (atmosphérique, industriel) dépasse de loin le
        # bruit propre du récepteur ; le préampli n'y ajoute que de l'intermodulation (bande de radiodiffusion 75 m
        # voisine de DDH3 la nuit). Le 01/12 à 19:00, P.AMP 2 sur DDH3 à S9+22 dB : carte mitraillée de taches.
        cap = self._preamp_ceiling()
        if target is not None and target > cap:
            target = cap if cap != self.radio.actual_preamp else None
            ap.phase, ap.expected_level, ap.no_up_until = "IDLE", cap, now + 600.0
            self._log_preamp_cap(cap)
        elif target is None and int(self.radio.actual_preamp) > cap and ap.phase == "IDLE":
            target = cap
            ap.expected_level, ap.no_up_until = cap, now + 600.0
            self._log_preamp_cap(cap)
        rf_target = None
        preamp_applied = target is not None and target != self.radio.actual_preamp
        if preamp_applied:
            self.radio.set_preamp(target)
            self.radio.last_auto_rf_action_ts = time.time()
            ap.expected_level = self.radio.actual_preamp
        else:
            rf_target = self._auto_rf_gain_tick(mode, snr, chart_active, now)
        # surcharge persistante : l'ATT n'intervient qu'après le gain RF automatique (s'il est activé) arrivé
        # à son plancher
        rf_floor = (not rg.enabled) or int(self.radio.actual_rf_gain) <= _arg.MIN_GAIN or "ICOM" not in self.radio.protocol
        if preamp_applied or rf_target is not None:
            pass
        elif target is None and self.radio.ovf_active and self.radio.actual_preamp == 0 and not self.radio.actual_att and rf_floor:
            if time.time() - self.radio.last_auto_rf_action_ts > 6:
                self.log_event("⚡ [Auto-RF] Surcharge persistante en P.AMP 0 -> Activation ATT (-20 dB).")
                self.radio.set_attenuator(True)
                self.radio.last_auto_rf_action_ts = time.time()
        elif self.radio.actual_att and not self.radio.ovf_active and self.radio.s_meter_raw < 65:
            if time.time() - self.radio.last_auto_rf_action_ts > 30:
                self.log_event("🔁 [Auto-RF] Signal faible -> Désactivation ATT (-20 dB).")
                self.radio.set_attenuator(False)
                self.radio.last_auto_rf_action_ts = time.time()
        self.show_radio_controls()

    # ------------------------------------------- synchronisation affichage
    def _sync_ui_from_hardware(self):
        """État du poste relu : mémorise la station WEFAX valide, puis demande l'affichage (show_radio_state)."""
        arb = getattr(self, "hybrid_arbiter", None)
        if arb is not None:
            arb.remember_wefax_station_if_valid()
        is_rtty = bool(
            (arb is not None and arb.active_pipeline == "RTTY")
            or is_rtty_frequency(self.radio.actual_freq_khz)
        )
        net_ok = not bool(getattr(getattr(self, "schedule_planner", None), "network_cut_off_manual", False))
        rel = (
            WeatherReliabilityEstimator.compute_rtty_reliability(self.rtty_decoder, arb.rtty_raw_buffer)
            if (is_rtty and hasattr(self, "rtty_decoder") and arb is not None)
            else WeatherReliabilityEstimator.compute_wefax_reliability(self)
        )
        self.show_radio_state(is_rtty, rel, net_ok)

    def _give_back_to_auto(self):
        """Réactive le mode automatique HYBRIDE depuis n'importe quel état manuel.

        Couvre les trois cas possibles :
        - mode MANUEL / RELECTURE → resume_automation + set_requested_mode("HYBRIDE")
        - manual_hold actif → idem
        - choix de station (operator_choice) → release_manual_hold + callback _on_manual_hold_changed
        """
        arb = getattr(self, "hybrid_arbiter", None)
        if arb is None:
            return
        try:
            # Libérer le choix de station (operator_choice) si actif
            if getattr(arb, "operator_choice", None) is not None:
                arb.release_manual_hold("Bouton ⟳ Auto : main rendue à l'automatique")
            # Rendre la main dans tous les cas (sans effet secondaire si déjà en HYBRIDE)
            arb.resume_automation()
            arb.set_requested_mode("HYBRIDE", user_initiated=True)
        except Exception as exc:
            self.log_event(f"⚠️ Impossible de rendre la main à l'automatique : {exc!r}")
        self.show_auto_button()

    screen_held = False

    def _hold_screen_now(self):
        """2.51.0 — carte ou bulletin en cours, écran encore allumé : le garder jusqu'au bout (app/post_mortem.hold_screen)."""
        from wefax_station.app.post_mortem import hold_screen, idle_s, screen_off_delay_s

        arb = getattr(self, "hybrid_arbiter", None)
        rtty = getattr(arb, "active_pipeline", "") == "RTTY" and getattr(arb, "current_item", None) is not None
        receiving = rtty or int(getattr(self, "rx_current_line", 0) or 0) > 0
        if not receiving or self.screen_held:
            return hold_screen(self.screen_held, receiving, None, None)
        if not hasattr(self, "_screen_delay"):
            self._screen_delay = screen_off_delay_s()
        return hold_screen(False, receiving, idle_s(), self._screen_delay)

    def _set_power(self, active, screen=False):
        if sys.platform != "win32":
            return
        screen = bool(active and screen)
        if active == self.power_held and screen == self.screen_held:
            return
        try:
            flags = 0x80000000 | (0x00000001 if active else 0) | (0x00000002 if screen else 0)
            if not ctypes.windll.kernel32.SetThreadExecutionState(flags):
                raise OSError("SetThreadExecutionState a échoué")
            changed, self.power_held, self.screen_held = active != self.power_held, active, screen
            if changed:
                self.log_event("Protection veille " + ("ACTIVE ; écran gardé allumé pendant une carte ou un bulletin, "
                                                       "extinction autorisée entre deux" if active else "liberee"))
        except Exception as exc:
            self.log_event("ERREUR protection veille : " + repr(exc))

    # ------------------------------------------------ contrôle de la bande passante
    def _check_audio_passband(self, mode="WEFAX"):
        """Mesure la bande passante audio réelle (forme du bruit) et vérifie la bande utile du mode."""
        if not self.audio_live_connected:
            return None
        res = measure_passband(
            self.audio_ring.copy(), self.audio_fs, REQUIRED_AUDIO_BAND.get(mode, (1450, 2350))
        )
        self.last_passband = res
        if res is None:
            return None
        lo, hi = res["required"]
        if res["ok"]:
            self.log_event(
                f"PASSBANDE {mode} : {res['low_hz']}–{res['high_hz']} Hz à −6 dB ; bande utile {lo:.0f}–{hi:.0f} Hz "
                f"incluse (pente {res['tilt_db']} dB)"
            )
        else:
            self.log_event(
                f"⚠️ PASSBANDE {mode} : {res['low_hz']}–{res['high_hz']} Hz à −6 dB : "
                f"la bande utile {lo:.0f}–{hi:.0f} Hz n'est pas entièrement couverte — vérifier filtre FI / PBT / IF SHIFT"
            )
        return res

    # ------------------------------------------------ services pour l'automatisme (contrat INTERFACE.md)
    def check_audio_passband(self, mode):
        """Mesure la bande passante audio du poste pour le mode (WEFAX, RTTY…)."""
        return self._check_audio_passband(mode)

    def sync_radio_view(self):
        """État du poste relu puis affiché (fréquence, mode, crans)."""
        return self._sync_ui_from_hardware()

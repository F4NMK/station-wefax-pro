"""Second récepteur SDR (option, 2.30.0) : conduite par la station. Le matériel et le réglage sont décrits dans
radio/second_rx.py.

* rôle « sœur » : quand le poste écoute une famille à diffusion simultanée (DWD), le SDR est réglé (rigctl)
  sur une autre fréquence de la famille ; pendant chaque carte, son audio est gardé (avec les 90 s qui
  précèdent : START et phasage), décodé à la fin de la carte et fusionné avec la copie du poste
  (dsp/chart_fusion, comme une rediffusion). Le SDR n'est jamais déplacé pendant une carte ;
* rôle « aprs » : SDR réglé en FM sur 144,800 MHz, trames APRS décodées en continu, relevés météo ajoutés à la
  rubrique « À terre » du bulletin. Le poste principal ne bouge pas.
"""

from __future__ import annotations

import time
from datetime import datetime, timezone
from pathlib import Path

SECOND_RX_TICK_MS = 10000


class SecondReceiverMixin:
    def second_receiver(self):
        rx = self.__dict__.get("_second_rx")
        if rx is None:
            from wefax_station.radio.second_rx import SecondReceiver

            base = Path(getattr(self, "base_root_dir", ".") or ".") / "configuration"
            rx = self.__dict__["_second_rx"] = SecondReceiver(base / "second_recepteur.json")
        return rx

    def _second_rx_loop(self):
        if getattr(self, "closing", False):
            rx = self.__dict__.get("_second_rx")
            if rx is not None:
                rx.close_audio()
            return
        try:
            self._second_rx_tick()
        except Exception as exc:
            if hasattr(self, "report_loop_error"):
                self.report_loop_error("second récepteur", exc)
        self.call_later(SECOND_RX_TICK_MS, self._second_rx_loop)

    def _second_rx_log_once(self, key, text):
        if self.__dict__.get("_second_rx_last") != key:
            self.__dict__["_second_rx_last"] = key
            self.log_event(text)

    def _second_rx_tick(self):
        rx = self.second_receiver()
        if not rx.active:
            if rx._stream is not None:
                rx.close_audio()
                rx.on_block = None
                self.log_event("📻 Second récepteur arrêté.")
            self.__dict__.pop("_second_rx_last", None)
            return
        if rx._stream is None:
            ok, msg = rx.open_audio()
            if not ok:
                self._second_rx_log_once("audio:" + msg, f"📻 Second récepteur : {msg} (nouvel essai toutes les 10 s).")
                return
            self.log_event(f"📻 Second récepteur : {msg}, rôle « {rx.cfg['role']} ».")
        if rx.cfg["role"] == "aprs":
            self._second_rx_aprs(rx)
        else:
            self._second_rx_sister(rx)

    # ------------------------------------------------------------------ rôle APRS
    def _second_rx_aprs(self, rx):
        if rx.on_block is None:
            from wefax_station.aprs.afsk import AfskDemodulator
            from wefax_station.aprs.wx import parse_weather

            dem = AfskDemodulator(int(rx.effective_fs()))
            counter = self.__dict__.setdefault("_second_rx_aprs_frames", [0])

            def on_block(y, dem=dem):
                for fr in dem.process(y):
                    counter[0] += 1
                    # fil audio du SDR : le message est traité dans le fil de l'interface
                    self.run_on_ui_thread(lambda f=fr: self.aprs_take_message(f, via="SDR"))
                    rep = parse_weather(fr)
                    if rep:
                        rep["heard_utc"] = datetime.now(timezone.utc)
                        rep["via"] = "SDR"
                        self.__dict__.setdefault("aprs_obs", []).append(rep)

            rx.on_block = on_block
            f = rx.tune_khz(float(rx.cfg.get("aprs_freq_mhz", 144.8)) * 1000.0, mode="FM")
            self.log_event(f"📻 Second récepteur en veille APRS ({float(rx.cfg.get('aprs_freq_mhz', 144.8)):.3f} MHz"
                           + (")" if f else ", fréquence à régler à la main sur le SDR)") + ".")

    # ------------------------------------------------------------------ rôle « sœur »
    def _second_rx_target(self):
        """Fréquence sœur à écouter : une autre fréquence de la famille du poste (ou None)."""
        from wefax_station.core.stations import WEFAX_STATIONS, get_wefax_station_by_freq

        cur = get_wefax_station_by_freq(float(self.radio.actual_freq_khz))
        if cur is None:
            return None
        sisters = [s for s in WEFAX_STATIONS if s.get("family") == cur.get("family") and s["id"] != cur["id"]]
        if not sisters:
            return None
        arb = getattr(self, "hybrid_arbiter", None)
        sid = None
        try:
            sid, _why = arb.quiet_scan_choice([s["id"] for s in sisters]) if arb is not None else (None, "")
        except Exception:
            sid = None
        return next((s for s in sisters if s["id"] == sid), sisters[0])

    def _second_rx_sister(self, rx):
        line = int(getattr(self, "rx_current_line", 0) or 0)
        drawing = line >= 3 and not getattr(self, "waiting_after_stop", False) and (
            getattr(self, "rx_image_armed", False) or line >= 10)
        if drawing:
            self._second_rx_idle_since = None
            if not rx.capturing:
                rx.start_capture()
                self._second_rx_station = getattr(self, "_second_rx_tuned_station", None)
            return
        if rx.capturing:  # carte finie sans archivage (fragment écarté…) : la copie ne sert à rien
            since = getattr(self, "_second_rx_idle_since", None) or time.monotonic()
            self._second_rx_idle_since = since
            if time.monotonic() - since > 180:
                rx.stop_capture()
                self._second_rx_idle_since = None
            return
        # hors carte : SDR réglé sur la sœur choisie (jamais pendant une carte)
        if rx.cfg.get("controle") != "rigctl":  # réglé à la main sur le SDR
            f = float(rx.cfg.get("freq_manuelle_khz") or 0.0)
            near = next((s for s in self._wefax_list() if f and abs(float(s["freq"]) - f) < 1.0), None)
            self._second_rx_tuned_station = near["id"] if near else "SDR"
            return
        target = self._second_rx_target()
        if target is None or getattr(self, "_second_rx_tuned_station", None) == target["id"]:
            return
        if rx.tune_khz(float(target["freq"])) is None:
            self._second_rx_log_once("rig:" + rx.last_error, f"📻 Second récepteur : {rx.last_error}.")
            return
        self._second_rx_tuned_station = target["id"]
        self.log_event(f"📻 Second récepteur réglé sur {target['id']} ({target['freq']:.1f} kHz) : deuxième copie "
                       "des cartes.")

    @staticmethod
    def _wefax_list():
        from wefax_station.core.stations import WEFAX_STATIONS

        return WEFAX_STATIONS

    def second_rx_take_copy(self):
        """Fin de carte : audio du SDR pendant la carte, ou None (rien n'était enregistré)."""
        rx = self.__dict__.get("_second_rx")
        if rx is None or not rx.capturing:
            return None
        x, fs = rx.stop_capture()
        if len(x) < fs * 120:  # moins de 2 min : rien d'utile
            return None
        return {"audio": x, "fs": fs, "station": getattr(self, "_second_rx_station", None) or "SDR",
                "t": time.time()}

    def second_rx_status(self):
        rx = self.second_receiver()
        if not rx.active:
            return "Second récepteur désactivé."
        state = "entrée audio ouverte" if rx._stream is not None else "entrée audio fermée"
        tuned = f", réglé sur {rx.tuned_khz:.1f} kHz" if rx.tuned_khz else ""
        lvl = f", niveau {20 * __import__('math').log10(max(rx.level_rms, 1e-6)):.0f} dBFS" if rx._stream is not None else ""
        return f"Second récepteur ({rx.cfg['role']}) : {state}{tuned}{lvl}."

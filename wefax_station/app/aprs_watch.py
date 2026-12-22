"""Veille APRS en VHF pendant les silences du programme WEFAX (2.30.0).

Audit du 19/12/2026 : la nuit, le DWD n'émet aucune carte de 22:12 à 04:30 UTC et le bulletin ADRASEC manque
de mesures à terre. Les stations météo APRS (144,800 MHz en Europe, AFSK 1 200 bauds) donnent vent, rafales,
température, pression et pluie mesurés dans le secteur ; le décodeur existait (aprs/) sans être branché.

Conditions, toutes vérifiées avant chaque séance :

* le poste reçoit la HF et la VHF (table radio/profiles.BANDS_BY_MODEL : IC-705, IC-7100, FT-991A, FT-817/818…),
  ou l'opérateur l'a confirmé pour un modèle inconnu ;
* l'opérateur a déclaré une antenne VHF sur ce poste (duplexeur HF/VHF, antenne bibande) : sans elle, rien ne
  serait reçu ;
* aucune carte en cours, aucun scan, aucune session Winlink, aucune relecture ni aucun enregistrement ;
* la prochaine carte (famille écoutée et famille de référence, créneaux recalés) et le prochain bulletin texte
  planifié sont à plus de la durée de séance + 15 min.

Une séance dure APRS_SESSION_MIN minutes au plus (20 par défaut) ; le poste revient ensuite sur sa fréquence HF,
avec le profil USB-D. Un essai de 10 min (menu Réception) vérifie que la station reçoit vraiment l'APRS ; il ne
part que hors carte. Réception seule : seules les commandes de fréquence et de mode sont envoyées au poste.
"""

from __future__ import annotations

from wefax_station.core.errors import note_swallowed
import time
from datetime import datetime, timedelta, timezone

import numpy as np

APRS_DEFAULT_MHZ = 144.800
APRS_SESSION_MIN = 20
APRS_TEST_MIN = 10
APRS_MARGIN_MIN = 15
APRS_COOLDOWN_MIN = 40
APRS_KEEP_H = 6
APRS_MESSAGES_MAX = 50  # messages gardés en mémoire (tous sont aussi dans le journal)
APRS_REPEAT_MIN = 30  # même message répété ou relayé dans ce délai : une seule fois
APRS_TICK_MS = 60000


def aprs_kind(info):
    """Nature d'une trame APRS d'après son premier caractère (identifiant de type de données)."""
    if not info:
        return "trame vide"
    c = info[0]
    if c == "_":
        return "station météo"
    return {"!": "position", "=": "position", "/": "position", "@": "position", ">": "état", ":": "message",
            ";": "objet", ")": "objet", "`": "position Mic-E", "'": "position Mic-E", "T": "télémesure",
            "<": "capacités", "}": "trame relayée par une passerelle"}.get(c, "autre")


class AprsWatchMixin:
    # ------------------------------------------------------------------ réglages et capacité
    def aprs_settings(self):
        arb = getattr(self, "hybrid_arbiter", None)
        plan = arb.plan if arb is not None else {}
        return {
            "active": bool(plan.get("aprs_veille", False)),
            "antenna": bool(plan.get("aprs_antenne_vhf", False)),
            "confirmed_model": bool(plan.get("aprs_poste_confirme", False)),
            "freq_mhz": float(plan.get("aprs_freq_mhz", APRS_DEFAULT_MHZ) or APRS_DEFAULT_MHZ),
            "session_min": int(plan.get("aprs_duree_min", APRS_SESSION_MIN) or APRS_SESSION_MIN),
            "last_test": plan.get("aprs_essai") or {},
        }

    def aprs_capability(self):
        """(possible, texte) : le poste et l'installation peuvent-ils recevoir l'APRS en VHF ?"""
        from wefax_station.radio.profiles import model_bands

        r = self.radio
        cfg = self.aprs_settings()
        model = getattr(r, "rig_name", "") or ""
        bands = model_bands(model) if (r.port_open and r.handshake_ok) else ""
        if not (r.port_open and r.handshake_ok):
            return False, "poste non relié : le modèle n'est pas connu"
        if bands == "HF":
            return False, (f"{model} : HF seulement, pas de réception en 144 MHz. Une veille APRS demande un "
                           "second récepteur VHF (option « Second récepteur SDR »).")
        if bands == "VHF":
            return False, f"{model} : VHF/UHF seulement, il ne reçoit pas les cartes HF."
        if bands == "" and not cfg["confirmed_model"]:
            return False, (f"{model} : bandes du poste inconnues. Cochez « mon poste reçoit le 144 MHz » si c'est le "
                           "cas.")
        if not cfg["antenna"]:
            return False, (f"{model} reçoit la VHF, mais aucune antenne VHF n'est déclarée sur ce poste (duplexeur "
                           "HF/VHF ou antenne bibande) : cochez la case quand c'est le cas.")
        test = cfg["last_test"]
        tail = ""
        if test:
            tail = (f" Dernier essai : {test.get('trames', 0)} trame(s), {test.get('meteo', 0)} station(s) météo le "
                    f"{test.get('date', '?')}.")
        return True, f"{model} reçoit la HF et la VHF, antenne VHF déclarée.{tail}"

    # ------------------------------------------------------------------ boucle
    def _aprs_loop(self):
        if getattr(self, "closing", False):
            return
        try:
            if getattr(self, "aprs_session_active", False):
                self._aprs_session_check()
            else:
                ok, why = self._aprs_can_start()
                if ok:
                    self.aprs_session_start(self.aprs_settings()["session_min"], reason="silence du programme")
        except Exception as exc:
            if hasattr(self, "report_loop_error"):
                self.report_loop_error("veille APRS", exc)
            else:
                self.log_event(f"Veille APRS : {exc!r}")
        self.call_later(APRS_TICK_MS, self._aprs_loop)

    def _aprs_busy_reason(self):
        line = int(getattr(self, "rx_current_line", 0) or 0)
        if line >= 3 and not getattr(self, "waiting_after_stop", False):
            return "carte en cours"
        for attr, why in (("carrier_scan_active", "scan"), ("connection_busy", "connexion"),
                          ("winlink_session_active", "session Winlink"), ("replay_active", "relecture")):
            if getattr(self, attr, False):
                return why
        rec = getattr(self, "audio_recorder", None)
        if rec is not None and getattr(rec, "active", False):
            return "enregistrement audio"
        if not getattr(self, "audio_live_connected", False):
            return "pas d'audio"
        arb = getattr(self, "hybrid_arbiter", None)
        if arb is not None and getattr(arb, "active_pipeline", "WEFAX") != "WEFAX":
            return "bulletin texte en cours"
        return ""

    def _aprs_next_event_min(self, now=None):
        """Minutes avant la prochaine carte (famille écoutée et de référence) ou le prochain bulletin planifié."""
        from wefax_station.core.schedules import upcoming_charts

        now = now or datetime.now(timezone.utc)
        arb = getattr(self, "hybrid_arbiter", None)
        if arb is None:
            return 0.0
        nxt = []
        for fam in {arb.preferred_family(), arb.upcoming_wefax_family()}:
            if not fam:
                continue
            ev = upcoming_charts(arb.effective_slots(fam), now, horizon_min=24 * 60, n=1)
            if ev:
                nxt.append(ev[0][0])
        try:
            if arb.scheduler.rtty_enabled:
                for it in arb.scheduler.next_items(now, n=3):
                    if isinstance(it.start, datetime) and it.start >= now - timedelta(minutes=5):
                        nxt.append(it.start)
        except Exception as _exc:
            note_swallowed("app.aprs_watch:136", _exc)
        if not nxt:
            return 24 * 60.0
        return max(0.0, (min(nxt) - now).total_seconds() / 60.0)

    def _aprs_can_start(self, now=None, minutes=None):
        cfg = self.aprs_settings()
        if not cfg["active"]:
            return False, "veille désactivée"
        ok, why = self.aprs_capability()
        if not ok:
            return False, why
        busy = self._aprs_busy_reason()
        if busy:
            return False, busy
        last = getattr(self, "_aprs_last_end_mono", None)
        if last is not None and time.monotonic() - last < APRS_COOLDOWN_MIN * 60:
            return False, "séance récente"
        need = (minutes or cfg["session_min"]) + APRS_MARGIN_MIN
        free = self._aprs_next_event_min(now)
        if free < need:
            return False, f"prochaine carte ou bulletin dans {free:.0f} min"
        return True, ""

    # ------------------------------------------------------------------ séance
    def aprs_session_start(self, minutes, reason="", test=False):
        from wefax_station.aprs.afsk import AfskDemodulator

        if getattr(self, "aprs_session_active", False):
            return False
        cfg = self.aprs_settings()
        r = self.radio
        self._aprs_saved = {"freq": float(r.actual_freq_khz), "station": getattr(r, "active_station_id", "")}
        self._aprs_dem = AfskDemodulator(int(getattr(self, "audio_fs", 48000) or 48000))
        self._aprs_frames = 0
        self._aprs_session_wx = []
        self._aprs_heard, self._aprs_last = set(), None
        self._aprs_start_utc = datetime.now(timezone.utc)
        self._aprs_until_mono = time.monotonic() + minutes * 60.0
        self._aprs_is_test = bool(test)
        self.aprs_session_active = True
        try:
            r.set_vhf_fm(cfg["freq_mhz"])
        except Exception as exc:
            self.aprs_session_active = False
            self.log_event(f"📡 Veille APRS non lancée : réglage du poste impossible ({exc!r}).")
            return False
        self.log_event(f"📡 Veille APRS {cfg['freq_mhz']:.3f} MHz FM pendant {minutes} min ({reason}) ; retour sur "
                       f"{self._aprs_saved['freq']:.1f} kHz ensuite.")
        try:
            self.show_status(f"Veille APRS {cfg['freq_mhz']:.3f} MHz — retour en HF dans {minutes} min")
        except Exception as _exc:
            note_swallowed("app.aprs_watch:186", _exc)
        return True

    def _aprs_session_check(self):
        left = (self._aprs_until_mono - time.monotonic()) / 60.0
        if left <= 0:
            self.aprs_session_end("fin de séance")
        elif not self._aprs_is_test and self._aprs_next_event_min() < APRS_MARGIN_MIN - 5:
            self.aprs_session_end("carte ou bulletin à venir")

    def aprs_feed(self, x):
        """Audio reçu pendant la séance (fil de l'interface)."""
        dem = getattr(self, "_aprs_dem", None)
        if dem is None:
            return
        from wefax_station.aprs.wx import parse_weather

        for fr in dem.process(np.asarray(x, dtype=np.float64)):
            self._aprs_frames += 1
            src = (fr.get("source") if isinstance(fr, dict) else "") or "?"
            self._aprs_last = (src, datetime.now(timezone.utc))
            rep = parse_weather(fr)
            heard = self.__dict__.setdefault("_aprs_heard", set())
            if src not in heard:  # 2.31.2 — chaque station entendue est notée une fois par séance
                heard.add(src)
                info = (fr.get("info") if isinstance(fr, dict) else str(fr)) or ""
                self.log_event(f"📡 APRS : {src} entendu ({'station météo' if rep else aprs_kind(info)}).")
            self.aprs_take_message(fr)
            if rep:
                rep["heard_utc"] = datetime.now(timezone.utc)
                self._aprs_session_wx.append(rep)
                self.__dict__.setdefault("aprs_obs", []).append(rep)

    # ------------------------------------------------------------------ messages (2.37.0, lecture seule)
    def aprs_take_message(self, frame, via=""):
        """Message ou bulletin APRS reçu : journal, liste « Messages APRS reçus ». Rend le message, ou None.

        Aucun accusé de réception n'est renvoyé : le logiciel n'émet jamais."""
        from wefax_station.aprs.messages import base_call, parse_message

        msg = parse_message(frame) if isinstance(frame, dict) else None
        if msg is None or msg["kind"] not in ("message", "bulletin"):
            return None
        now = datetime.now(timezone.utc)
        box = self.__dict__.setdefault("aprs_messages", [])
        key = (msg["source"], msg["to"], msg["text"], msg["number"])
        for old in box:
            if old["key"] == key and now - old["heard_utc"] < timedelta(minutes=APRS_REPEAT_MIN):
                return None  # répétition de l'expéditeur ou copie d'un relais
        try:
            me = base_call(self.operator_callsign_var.get())
        except Exception as exc:
            note_swallowed("app.aprs_watch:callsign", exc)
            me = ""
        msg.update(key=key, heard_utc=now, via=via, mine=bool(me) and base_call(msg["to"]) == me)
        box.append(msg)
        del box[:-APRS_MESSAGES_MAX]
        head = "✉️ APRS, message pour vous" if msg["mine"] else (
            "📡 APRS, bulletin" if msg["kind"] == "bulletin" else "📡 APRS, message")
        self.log_event(f"{head} : {msg['source']} → {msg['to']} : {msg['text']}")
        if msg["mine"]:
            try:
                self.show_status(f"✉️ Message APRS de {msg['source']} : {msg['text']}")
            except Exception as exc:
                note_swallowed("app.aprs_watch:message_status", exc)
        return msg

    def aprs_messages_text(self):
        """Texte de la fenêtre « Messages APRS reçus », du plus récent au plus ancien."""
        box = list(getattr(self, "aprs_messages", []) or [])
        if not box:
            return ("Aucun message APRS reçu depuis le démarrage.\n\nLa station lit les messages pendant une veille APRS, "
                    "l'essai de réception (menu Réception › Essais) ou avec un second récepteur SDR en veille APRS.")
        lines = []
        for m in reversed(box):
            star = "✉️ " if m["mine"] else ""
            relay = f" (par la passerelle {m['gateway']})" if m["gateway"] else ""
            lines.append(f"{star}{m['heard_utc']:%d/%m %H:%M} UTC  {m['source']} → {m['to']}{relay}\n    {m['text']}")
        return "\n".join(lines) + ("\n\nRéception seule : aucun accusé n'est envoyé, l'expéditeur peut donc répéter son "
                                   "message. Répondre : aide F1 › « Messages APRS ».")

    def aprs_messages_show(self):
        self.notify_info("Messages APRS reçus", self.aprs_messages_text())

    def aprs_counter_text(self):
        """2.31.2 — bandeau de réception pendant la veille : ce qui est attendu et ce qui a été reçu."""
        left = max(0.0, (getattr(self, "_aprs_until_mono", 0.0) - time.monotonic()) / 60.0)
        n = int(getattr(self, "_aprs_frames", 0))
        wx = len({o.get("source") for o in getattr(self, "_aprs_session_wx", [])})
        last = getattr(self, "_aprs_last", None)
        tail = (f" | dernière : {last[0]} à {last[1]:%H:%M:%S} UTC" if last else
                " | aucune trame encore (salves de ≈ 1 s, toutes les quelques minutes par station)")
        start = getattr(self, "_aprs_start_utc", None)
        nm = sum(1 for m in getattr(self, "aprs_messages", []) if start is not None and m["heard_utc"] >= start)
        return (f"📡 VEILLE APRS {float(self.radio.actual_freq_khz) / 1000.0:.3f} MHz FM | trames : {n} | stations "
                f"météo : {wx} | messages : {nm} | retour en HF dans {left:.0f} min{tail}")

    def aprs_session_end(self, why=""):
        if not getattr(self, "aprs_session_active", False):
            return
        saved = getattr(self, "_aprs_saved", {}) or {}
        self.aprs_session_active = False
        self._aprs_dem = None
        self._aprs_last_end_mono = time.monotonic()
        try:
            if saved.get("freq"):
                self.radio.set_wefax_frequency(saved["freq"])
        except Exception as exc:
            self.log_event(f"📡 Retour en HF après la veille APRS : {exc!r}")
        cutoff = datetime.now(timezone.utc) - timedelta(hours=APRS_KEEP_H)
        self.aprs_obs = [o for o in getattr(self, "aprs_obs", []) if o["heard_utc"] >= cutoff]
        stations = sorted({o.get("source") or "?" for o in self._aprs_session_wx})
        self.log_event(f"📡 Veille APRS terminée ({why}) : {self._aprs_frames} trame(s) valide(s), "
                       f"{len(stations)} station(s) météo" + (f" ({', '.join(stations[:6])})" if stations else "")
                       + f" ; retour sur {saved.get('freq', 0):.1f} kHz.")
        if getattr(self, "_aprs_is_test", False):
            arb = getattr(self, "hybrid_arbiter", None)
            if arb is not None:
                arb.save_plan({"aprs_essai": {"date": f"{datetime.now(timezone.utc):%d/%m/%Y %H:%M} UTC",
                                              "trames": self._aprs_frames, "meteo": len(stations)}})
            msg = (f"Essai de réception APRS : {self._aprs_frames} trame(s) valide(s), {len(stations)} station(s) "
                   "météo." + ("" if self._aprs_frames else " Aucune trame : vérifier l'antenne VHF, la fréquence "
                               "(144,800 MHz en Europe) et la sortie audio USB du poste en FM."))
            self.notify_info("Veille APRS", msg)
        arb = getattr(self, "hybrid_arbiter", None)
        if arb is not None:
            try:
                arb.evaluate_hybrid_schedule()
            except Exception as _exc:
                note_swallowed("app.aprs_watch:243", _exc)

    def aprs_test(self):
        """Menu Réception › Essai de réception APRS (10 min, hors carte)."""
        ok, why = self.aprs_capability()
        if not ok:
            self.notify_warning("Veille APRS", f"Essai impossible : {why}")
            return False
        busy = self._aprs_busy_reason()
        if busy:
            self.notify_warning("Veille APRS", f"Essai impossible maintenant : {busy}.")
            return False
        free = self._aprs_next_event_min()
        if free < APRS_TEST_MIN + 5:
            self.notify_warning("Veille APRS", f"Une carte ou un bulletin arrive dans {free:.0f} min : essai à refaire "
                                "après.")
            return False
        return self.aprs_session_start(APRS_TEST_MIN, reason="essai de réception", test=True)

    def aprs_report_lines(self, qth=None, max_age_h=3):
        """Lignes « à terre » du bulletin : dernier relevé de chaque station météo APRS entendue."""
        from wefax_station.aprs.wx import summary_fr

        cutoff = datetime.now(timezone.utc) - timedelta(hours=max_age_h)
        last = {}
        for o in getattr(self, "aprs_obs", []) or []:
            if o["heard_utc"] >= cutoff:
                last[o.get("source") or "?"] = o
        if not last:
            return []
        if qth is None:
            arb = getattr(self, "hybrid_arbiter", None)
            try:
                qth = arb._qth_zone()[0] if arb is not None else None
            except Exception:
                qth = None
        center = (float(qth[0]), float(qth[1])) if qth is not None else None
        out = []
        for o in sorted(last.values(), key=lambda o: o["heard_utc"], reverse=True)[:6]:
            out.append(f"APRS {o['heard_utc']:%H:%M} UTC : {summary_fr(o, center)}")
        return out

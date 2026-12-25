"""Essai du poste (2.35.0) : contrôle complet et court d'un transceiver, réception seule, avec rapport à transmettre.

Le programme n'a été éprouvé en service que sur l'IC-705 de F4NMK ; les autres Icom et les Yaesu sont écrits d'après
les manuels et vérifiés sur simulateur. Cet essai dit, sur le vrai poste, ce qui répond et ce qui ne répond pas :
fréquences relues, mode, largeur du filtre, préampli, atténuateur, S-mètre, audio reçu. Rien n'est émis ; fréquence,
préampli et atténuateur de départ sont remis à la fin.
"""

import time
from datetime import datetime, timezone

import numpy as np

from wefax_station.core.errors import note_swallowed
from wefax_station.dsp.noise import noise_verdict
from wefax_station.dsp.passband import measure_passband
from wefax_station.dsp.scan_diagnostics import assess_scan_audio
from wefax_station.version import SOFTWARE_VERSION

TEST_KHZ = (3855.0, 7880.0, 10100.8, 13882.5)


class RigCheck:
    WHAT, DURATION = "Essai", "≈ 40 s"  # 2.39.0 — repris par radio/install_test.py

    def __init__(self, station, pause=time.sleep):
        self.st, self.r, self.pause = station, station.radio, pause
        self.rows, self.notes, self.log = [], [], []
        self.running, self.path, self.message = False, None, ""

    # ---------------------------------------------------------------- déroulement
    CHART_MARGIN_MIN = None  # marge des mises à jour (core/self_update)

    def blocked(self, force=False):
        """Raison de ne pas commencer maintenant, ou "". force : quitte à manquer la prochaine carte (jamais celle en cours)."""
        from wefax_station.core.self_update import can_update_now

        if self.running:
            return "un essai est déjà en cours"
        if not (self.r.port_open and self.r.handshake_ok):
            return "aucun poste connecté : Réglages › Radio › AUTO-CONNEXION"
        ok, why = can_update_now(self.st, 0 if force else self.CHART_MARGIN_MIN)
        return "" if ok else f"{why} ; recommencez dans quelques minutes"

    def start(self, force=False):
        import threading

        why = self.blocked(force)
        if why:
            self.message = f"{self.WHAT} : non commencé, {why}." if self.WHAT != "Essai" else f"Essai non commencé : {why}."
            return False
        self.running, self.message = True, f"{self.WHAT} en cours ({self.DURATION})…"
        st, arb = self.st, getattr(self.st, "hybrid_arbiter", None)
        if arb is not None:
            arb.veille_active = True
            arb.scan_started_mono = time.monotonic()
        st.carrier_scan_active = True

        def work():
            try:
                self.run()
            except Exception as exc:
                self.message = f"Essai interrompu : {exc!r}"
            finally:
                self.running = False
                st.run_on_ui_thread(done)

        def done():
            if arb is not None:
                arb.veille_active = False
            st.carrier_scan_active = False
            st.set_busy_state(False)
            st.sync_radio_view()
            st.log_event(f"🧪 {self.message}")

        threading.Thread(target=work, name="essai_poste", daemon=True).start()
        return True

    def _row(self, name, ok, detail):
        self.rows.append((name, ok, detail))

    def run(self):
        r = self.r
        start = (float(r.actual_freq_khz), int(r.actual_preamp), bool(r.actual_att))
        saved_cb = r.log_cb

        def tee(msg):
            self.log.append(str(msg))
            if saved_cb:
                saved_cb(msg)

        r.log_cb = tee
        try:
            self._identity()
            self._frequencies()
            self._profile()
            self._preamp_att()
            self._meter()
            self._noise()
            self._audio()
        finally:
            try:
                r.set_wefax_frequency(start[0], True)
                r.set_attenuator(start[2])
                if not start[2]:
                    r.set_preamp(start[1])
            except Exception as exc:
                note_swallowed("radio.rig_check:restore", exc)
            r.log_cb = saved_cb
        bad = [n for n, ok, _d in self.rows if ok is False]
        self.message = (f"Essai du poste {r.rig_name} terminé : tout est conforme." if not bad
                        else f"Essai du poste {r.rig_name} terminé, à voir : {', '.join(bad)}.")
        self._save()

    # ---------------------------------------------------------------- vérifications
    def _identity(self):
        r = self.r
        port = getattr(r.ser, "port", None) or r.last_good_port or "?"
        desc, vid = r._port_kind(port)
        lines = r._line_state.get(port, (False, False))
        self._row("Liaison", True, f"{r.rig_name} · {r.protocol.split(' (')[0]} · {port} à {getattr(r.ser, 'baudrate', '?')} bauds · "
                  f"DTR {'haute' if lines[0] else 'basse'}, RTS {'haute' if lines[1] else 'basse'}")
        self.notes.append(f"Port : {desc or 'inconnu'} (VID {f'{vid:04X}' if vid else '—'})")
        if "ICOM" in r.protocol:
            self.notes.append(f"Adresse CI-V {r.civ_addr:02X}")

    def _frequencies(self):
        r, res = self.r, []
        for khz in TEST_KHZ:
            t0 = time.monotonic()
            ok = bool(r.set_wefax_frequency(khz, True))
            res.append((khz, ok, time.monotonic() - t0))
            self.pause(0.2)
        bad = [f"{k:.1f}" for k, ok, _t in res if not ok]
        self._row("Changement de fréquence", not bad, (f"refusé ou relu différent : {', '.join(bad)} kHz" if bad else
                  "4 fréquences relues justes") + f" · {1000 * max(t for *_x, t in res):.0f} ms au plus")

    def _profile(self):
        r = self.r
        if "ICOM" in r.protocol:
            from wefax_station.radio.rf_verify import RFVerified705

            try:
                RFVerified705(r).prepare(False, reference_pamp=1)
                skipped = [k for k, v in (getattr(r, "_rf_unsupported", None) or {}).items() if v]
                self._row("Mode USB-D, filtre 3 kHz, AGC, NR", "DATA/FIL" not in skipped and "IF_WIDTH_3000Hz" not in skipped,
                          "écrits et relus" + (f" ; non gérés par ce modèle : {', '.join(skipped)}" if skipped else ""))
            except Exception as exc:
                self._row("Mode USB-D, filtre 3 kHz, AGC, NR", False, str(exc))
        elif "ASCII" in r.protocol:
            from wefax_station.radio.yaesu import YAESU_WIDTH

            want = {"MD0;": "MD0C;", "GT0;": "GT01;", "NR0;": "NR00;", "BC0;": "BC00;"}
            got = {q: r._yaesu_ascii_cmd(q, read_reply=True) for q in want}
            wrong = [f"{want[q]} relu {a or '—'}" for q, a in got.items() if a != want[q]]
            self._row("Mode DATA-USB, AGC, NR, notch", got["MD0;"] == "MD0C;", "relus justes" if not wrong else " · ".join(wrong))
            width = YAESU_WIDTH.get(r.model_name)
            read = r._yaesu_ascii_cmd("SH0;", read_reply=True)
            self._row("Largeur du filtre FI", (read == width[-1]) if width else None,
                      f"relue {read or '—'}" + (f", attendue {width[-1]}" if width else ", à régler à la main sur 3 000 Hz"))
        else:
            self._row("Mode DIG", None, "ce poste ne donne pas ses réglages en CAT : mode DIG, menu DIG MODE sur USER-U")

    def _preamp_att(self):
        r = self.r
        if r.preamp_max == 0:
            self._row("Préampli et atténuateur", None, "non commandés en CAT sur ce poste")
            return
        got = []
        for level in (0, 1, 2):
            got.append(r.set_preamp(level))
            self.pause(0.1)
        r.set_attenuator(True)
        self.pause(0.1)
        att = r.actual_att
        r.set_attenuator(False)
        self._row("Préampli et atténuateur", got[:2] == [0, 1] and att and not r.actual_att,
                  f"crans relus {got} · ATT {'marche et arrêt' if att else 'refusé'}")
        r.set_preamp(1)

    def _meter(self):
        vals = []
        for _ in range(4):
            vals.append(self.r.s_meter_raw if self.r.poll_hardware_state() and self.r.s_meter_valid else None)
            self.pause(0.4)
        ok = all(v is not None for v in vals)
        self._row("S-mètre", ok, f"{self.r.s_meter_label} (valeurs {vals})" if ok else f"lecture incomplète {vals}")

    def _noise(self):
        """2.36.0 — S-mètre et S/N de chaque fréquence, en P.AMP 1 : de quoi comparer avant / après un choke."""
        st, res = self.st, []
        if not getattr(st, "audio_live_connected", False):
            return
        self.r.set_preamp(1)
        for khz in TEST_KHZ:
            self.r.set_wefax_frequency(khz, True)
            self.pause(1.5)
            meters, snrs = [], []
            for _ in range(3):
                if self.r.poll_hardware_state() and self.r.s_meter_valid:
                    meters.append((self.r.s_meter_dbm, self.r.s_meter_label))
                snrs.append(assess_scan_audio(np.asarray(st.audio_ring).copy(), st.audio_fs).get("proxy_db"))
                self.pause(0.6)
            snrs = sorted(x for x in snrs if x is not None)
            dbm, label = sorted(meters)[len(meters) // 2] if meters else (None, "—")
            snr = snrs[len(snrs) // 2] if snrs else None
            word = noise_verdict(snr, dbm)[0] or "non mesuré"
            res.append(f"{khz:.1f} : {label}, S/N {snr:+.0f} dB, {word}" if snr is not None
                       else f"{khz:.1f} : non mesuré")
        self._row("Bruit par fréquence (P.AMP 1)", None, " | ".join(res))

    def _audio(self):
        st, best = self.st, None
        if not getattr(st, "audio_live_connected", False):
            self._row("Audio du poste", False, "entrée audio non connectée : Réglages › Radio › Audio RX")
            return
        for khz in (7880.0, 10100.8):
            self.r.set_wefax_frequency(khz, True)
            self.pause(2.5)
            ring = np.asarray(st.audio_ring, dtype=np.float64).copy()
            rms = 20 * np.log10(max(1e-9, float(np.sqrt(np.mean(ring ** 2)))))
            peak = float(np.max(np.abs(ring))) if len(ring) else 0.0
            band = measure_passband(ring, st.audio_fs, (1450.0, 2350.0))
            if best is None or (band and band["ok"] and not (best[2] and best[2]["ok"])):
                best = (rms, peak, band)
        rms, peak, band = best
        name = getattr(st, "audio_device_name", "") or "périphérique non nommé"
        level = "trop faible" if rms < -60 else ("saturé" if peak >= 0.99 else "correct")
        self._row("Audio du poste", level == "correct", f"{name} · niveau {rms:.0f} dBFS, {level}")
        if band:
            self._row("Bande passante reçue", bool(band["ok"]), f"{band['low_hz']}–{band['high_hz']} Hz (il faut 1450–2350 Hz)")

    # ---------------------------------------------------------------- rapport
    def text(self):
        mark = {True: "OK ", False: "À VOIR", None: "—  "}
        lines = [f"ESSAI DU POSTE — Station WEFAX PRO {SOFTWARE_VERSION}", "Réception seule : aucune commande d'émission.", "",
                 self.message or "Prêt. Appuyez sur « Lancer l'essai » : ≈ 40 s, entre deux cartes.", ""]
        lines += [f"{mark[ok]:<7} {name:<36} {detail}" for name, ok, detail in list(self.rows)]
        if self.path is not None:
            lines += ["", f"Rapport enregistré : {self.path}", "",
                      "Poste autre qu'un IC-705 : envoyez ce fichier à F4NMK, il sert à confirmer la compatibilité."]
        return "\n".join(lines)

    def _save(self):
        now = datetime.now(timezone.utc)
        folder = self.st.portable_ws.reception_day_dir().parent.parent / "essais_poste"
        folder.mkdir(parents=True, exist_ok=True)
        name = "".join(c if c.isalnum() or c in "-_" else "_" for c in self.r.rig_name)
        path = folder / f"essai_poste_{name}_{now:%Y%m%d_%H%M}.txt"
        body = self.text() + f"\n\nDate : {now:%d/%m/%Y %H:%M} UTC\n" + "\n".join(self.notes)
        path.write_text(body + "\n\nÉchanges avec le poste :\n" + "\n".join(self.log) + "\n", encoding="utf-8")
        self.path = path

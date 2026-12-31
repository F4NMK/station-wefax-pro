"""Contrôleur radio unifié : Icom (CI-V : IC-705, IC-7300, IC-7610, IC-9700…) et Yaesu (CAT texte et CAT 5 octets)."""

from wefax_station.core.errors import note_swallowed
import threading

from wefax_station.radio import scope as _scope
import time
from wefax_station.core.stations import RTTY_WEATHER_STATIONS, WEFAX_STATIONS
from wefax_station.deps import HAS_SERIAL, serial
from wefax_station.radio.port_busy import is_busy_error
from wefax_station.radio.profiles import AGC_CODES, CHART_AGC, CIV_RX_PROFILE, agc_for, icom_model_name, model_bands
from wefax_station.radio.yaesu import (
    ASCII_RX_PROFILE,
    LEGACY_READ_FREQ,
    LEGACY_READ_RX,
    YAESU_WIDTH,
    ascii_freq_cmd,
    ascii_freq_digits,
    ascii_is_safe,
    legacy_freq_frame,
    legacy_is_safe,
    legacy_mode_frame,
    legacy_smeter_label,
    parse_ascii_freq,
    parse_ascii_id,
    parse_legacy_freq,
)


# 2.21.2 — adresses CI-V d'usine essayées quand le poste ne répond ni à l'adresse réglée ni à la diffusion
ICOM_PROBE_ADDRS = (0xA4, 0x94, 0x98, 0xA2, 0xAC, 0x88, 0x8E, 0x7A, 0xB6, 0xB2, 0x80, 0x7C, 0x76)


class _UnifiedRadioControllerBase:
    PROTOCOLS = [
        "ICOM CI-V (IC-705 / IC-7300 / IC-7610 / IC-9700…)",
        "YAESU CAT ASCII (FT-891 / FT-991A / FT-DX10 / FT-710)",
        "YAESU CAT LEGACY (FT-817 / FT-857 / FT-897)",
        "AUTO (Icom puis Yaesu)",
    ]
    BAUDS = {
        "ICOM": [19200, 115200, 9600, 38400],
        "YAESU CAT ASCII": [38400, 4800, 9600, 19200],
        "YAESU CAT LEGACY": [9600, 38400, 4800, 19200],
    }

    def __init__(self, log_callback=None):
        self.ser = None
        self.lock = threading.RLock()
        self.port_open = False
        self.handshake_ok = False
        self.protocol = self.PROTOCOLS[0]
        self.civ_addr = 0xA4
        self.usb_dial_offset_khz = -1.90
        self.log_cb = log_callback

        self.active_station_id = "DDK3"
        self.active_station_name = "DWD Pinneberg (All.)"
        self.active_station_family = "DWD"
        self.actual_freq_khz = 7880.0
        self.actual_dial_khz = 7878.10
        self.actual_preamp = 1
        self.actual_att = False
        self.actual_nr = False  # 2.31.2
        self.actual_mode_str = "USB-D"
        self.actual_filter_str = "FIL1"
        self.actual_agc_str = CHART_AGC
        self.chart_agc = CHART_AGC  # 2.40.0 — réglage « AGC pendant les cartes »
        self.agc_forced = None  # mesure de l'installation : toujours la même AGC, pour comparer les S-mètres
        self.s_meter_raw = 95
        self.s_meter_valid = False
        self.s_meter_label = "S8"
        self.s_meter_dbm = -79.0
        self.ovf_active = False
        self.last_auto_rf_action_ts = 0.0
        self.param_status = {}
        self.tx_guard_enabled = True
        self.tuner_checked = False  # 2.48.0
        self.tuner_reply = None
        self.cat_fail_count = 0
        # 2.22.4 — ports refusés par Windows (tenus par un autre programme) à la dernière recherche, et dernier
        # port qui a réellement commandé le poste
        self.busy_ports = []
        self.last_good_port = None
        self._busy_ports_seen = None
        self._probe_busy = False
        self.model_name = ""
        self._line_state = {}  # 2.35.0 — port → (DTR, RTS) avec lesquels le poste a répondu
        self._fa_digits = 9  # Yaesu : chiffres de la commande FA (8 ou 9 selon le modèle)
        self.preamp_max = 2  # cran de préampli maximal constaté (0 : poste sans commande de préampli)
        self._att_byte = 0x20  # Icom : octet « atténuateur en service » accepté par ce modèle
        self._width_checked = None
        self.actual_rf_gain = 255  # gain RF lu sur le poste (CI-V 0x14 0x02, 0–255 ; 255 = maximum)
        self._dial_offset_khz = self.usb_dial_offset_khz  # décalage VFO/porteuse du dernier QSY (2.14.1)
        self.dial_target_khz = None  # 2.53.0 — cadran demandé par le dernier QSY fait sur le poste (None : aucun)

    @property
    def rig_name(self):
        """2.21.2 — nom du poste relié (modèle lu), « le poste » sinon : pour le journal et les messages."""
        if "ICOM" in self.protocol and self.port_open:
            return icom_model_name(self.civ_addr)
        return self.model_name or ("le poste" if not self.port_open else "Yaesu")

    @property
    def cat_label(self):
        """Libellé court de la liaison CAT pour l'interface."""
        if "ICOM" in self.protocol:
            return f"Icom CI-V 0x{self.civ_addr:02X}"
        return self.model_name or "Yaesu CAT"

    def log(self, msg: str):
        if self.log_cb:
            self.log_cb(msg)

    def update_station_metadata_by_freq(self, freq_khz: float):
        for st in WEFAX_STATIONS:
            if abs(st["freq"] - freq_khz) < 1.0:
                self.active_station_id = st["id"]
                self.active_station_name = st["station"]
                self.active_station_family = st["family"]
                return
        self.active_station_id = "MANUEL"
        self.active_station_name = "Fréquence Personnalisée"

    def apply_optimal_wefax_rx_profile(self, filter_idx: int = 1) -> bool:
        """
        Configure automatiquement le récepteur (Icom ou Yaesu) avec les réglages
        les plus optimaux pour la réception de cartes météo WEFAX :
        - Mode USB-D (Data : coupe le micro et route l'audio USB sans coloration)
        - Filtre FI optimal FIL1 (2.4 kHz : englobe 1500..2300 Hz et coupe le bruit hors-bande)
        - AGC MID pour les cartes, FAST pour les bulletins (voir profiles.CHART_AGC)
        - NR OFF, notch automatique OFF, notch manuel OFF ; NB conservé (choix opérateur).
        Détail et justification : radio/profiles.py.
        """
        filter_idx = max(1, min(3, int(filter_idx)))
        self.actual_mode_str = "USB-D"
        self.actual_filter_str = f"FIL{filter_idx}"
        self.actual_agc_str = agc = self.wanted_agc()

        if not self.port_open:
            self.log(
                f"ℹ️ [SIMU] Profil Optimal WEFAX appliqué : Mode=USB-D | Filtre={self.actual_filter_str} | AGC={agc} | NR/notch OFF | NB conservé"
            )
            return True

        if "ICOM" in self.protocol:
            # 1. Passage en mode USB + filtre FILx (0x06 : 0x01=USB, 0x02=FIL1)
            self._civ_transaction([0x06, 0x01, filter_idx])
            time.sleep(0.03)
            # 2. Activation du mode DATA (USB-D) + Filtre FILx sur IC-705 / IC-7300 (0x1A 0x06 [Data=01] [Fil=02])
            self._civ_transaction([0x1A, 0x06, 0x01, filter_idx])
            time.sleep(0.03)
            # 3. AGC (0x16 0x12 : 0x01=FAST, 0x02=MID, 0x03=SLOW), relue
            self._civ_agc(agc)
            time.sleep(0.02)
            # 4. NR OFF, notch automatique OFF, notch manuel OFF (NB laissé au choix de l'opérateur)
            for _name, cmd in CIV_RX_PROFILE:
                self._civ_transaction(cmd)
                time.sleep(0.02)
            msg = (f"✅ [{self.rig_name}] Profil Optimal WEFAX actif : USB-D | {self.actual_filter_str} | AGC {self.actual_agc_str} | "
                   "NR/notch OFF | NB conservé")
            now = time.monotonic()
            last = getattr(self, "_profile_logged", ("", 0.0))
            if msg != last[0] or now - last[1] > 60.0:  # 2.32.0 — 4 lignes identiques au démarrage
                self.log(msg)
                self._profile_logged = (msg, now)
            return True

        elif "YAESU CAT ASCII" in self.protocol:
            self._yaesu_rx_profile()
            self.log(
                f"✅ [{self.model_name or 'YAESU'}] Profil WEFAX actif : DATA-USB | AGC {self.actual_agc_str} | NR OFF | "
                "notch auto OFF | NB conservé"
            )
            return True

        elif "YAESU CAT LEGACY" in self.protocol:
            self._legacy_cmd(legacy_mode_frame("DIG"))
            self.log(f"✅ [{self.model_name or 'YAESU'}] Mode DIG (menu DIG MODE = USER-U conseillé)")
            return True

        return False

    def wanted_agc(self):
        return self.agc_forced or agc_for(self.actual_freq_khz, self.chart_agc)

    def _civ_agc(self, agc=None):
        """2.40.0 — AGC écrite puis RELUE : l'affichage montre ce que le poste applique vraiment."""
        agc = agc or self.wanted_agc()
        self._civ_transaction([0x16, 0x12, AGC_CODES[agc]])
        got = self._read_civ_agc()
        if got is None:
            self.actual_agc_str = agc  # poste sans relecture : valeur demandée
        elif got != agc and getattr(self, "_agc_warned", None) != (agc, got):
            self._agc_warned = (agc, got)
            self.log(f"⚠️ [{self.rig_name}] AGC demandée {agc}, relue {got} : à vérifier sur le poste.")
        return got

    def _read_civ_agc(self):
        rep = self._civ_transaction([0x16, 0x12])
        if rep and len(rep) >= 3 and rep[0] == 0x16 and rep[1] == 0x12:
            name = next((k for k, v in AGC_CODES.items() if v == rep[2]), None)
            if name:
                self.actual_agc_str = name
            return name
        return None

    def apply_agc(self):
        """AGC voulue sur la fréquence en cours, sans toucher au reste du profil."""
        with self.lock:
            if "ICOM" in self.protocol:
                return self._civ_agc()
            if "YAESU CAT ASCII" in self.protocol:
                self.actual_agc_str = self.wanted_agc()
                self._yaesu_ascii_cmd(f"GT0{AGC_CODES[self.actual_agc_str]};", read_reply=False)
        return None

    def _yaesu_rx_profile(self):
        """Mode DATA-USB, AGC, NR, notch, puis largeur du filtre FI (2.35.0 : 500 Hz par défaut en DATA)."""
        self.actual_agc_str = agc = self.wanted_agc()
        for _name, cmd in (("AGC", f"GT0{AGC_CODES[agc]};"),) + ASCII_RX_PROFILE:
            self._yaesu_ascii_cmd(cmd, read_reply=False)
            time.sleep(0.03)
        width = YAESU_WIDTH.get(self.model_name, ())
        for cmd in width:
            self._yaesu_ascii_cmd(cmd, read_reply=False)
            time.sleep(0.03)
        if self._width_checked == self.model_name:
            return
        self._width_checked = self.model_name  # relecture une fois par connexion
        mode = self._yaesu_ascii_cmd("MD0;", read_reply=True)
        if not width:
            self.log(f"ℹ️ [{self.model_name or 'YAESU'}] Mode relu {mode or '—'} ; largeur du filtre à régler sur le "
                     "poste : 3 000 Hz (WIDTH), commande inconnue pour ce modèle.")
            return
        read = self._yaesu_ascii_cmd("SH0;", read_reply=True)
        ok = read == width[-1]
        self.log(f"{'✅' if ok else '⚠️'} [{self.model_name}] Mode relu {mode or '—'} ; largeur du filtre FI : demandé "
                 f"{width[-1]} relu {read or '—'}" + ("" if ok else " — régler WIDTH à 3 000 Hz sur le poste."))

    # 2.35.0 — lignes de commande du port série (DTR, RTS)
    def _port_kind(self, port):
        """(description en majuscules, identifiant USB du fabricant) d'un port, d'après Windows."""
        try:
            for p in serial.tools.list_ports.comports():
                if p.device == port:
                    return f"{p.description} {p.manufacturer or ''}".upper(), getattr(p, "vid", None)
        except Exception as _exc:
            note_swallowed("radio.controller:port_kind", _exc)
        return "", None

    def _line_states(self, port, protocol):
        """Combinaisons (DTR, RTS) à essayer, dans l'ordre. Basses d'abord : une ligne levée ferait émettre un poste
        ou une interface réglés « émission par DTR / RTS ». DTR n'est levée que sur la prise USB propre d'Icom
        (IC-705), RTS que sur le port CAT « Enhanced » des Yaesu, et seulement si le poste ne répond pas autrement."""
        known = self._line_state.get(port)
        if known is not None:
            return [known]
        desc, vid = self._port_kind(port)
        if "ICOM" in protocol and vid == 0x0C26:
            return [(False, False), (True, False)]
        if "ASCII" in protocol and "ENHANCED" in desc:
            return [(False, False), (False, True)]
        return [(False, False)]

    def auto_detect_port_and_connect(self, preferred_protocol: str, civ_hex: str = "A4") -> tuple:
        with self.lock:
            if not HAS_SERIAL:
                self.log("❌ pyserial non installé.")
                return False, "", 19200, "pyserial absent"

            ports_info = list(serial.tools.list_ports.comports())
            if not ports_info:
                self.log("⚠️ Aucun port COM détecté.")
                return False, "", 19200, "Aucun port COM"

            def _port_priority(p):
                desc = f"{p.device} {p.description} {p.manufacturer or ''}".upper()
                score = 0
                if "ENHANCED" in desc:  # port CAT des Yaesu à double port USB (FT-991A, FTDX10, FT-710)
                    score += 80
                if "STANDARD" in desc:
                    score -= 20
                if getattr(p, "vid", None) == 0x0C26 or "IC-705" in desc or "ICOM" in desc:
                    score += 100
                if "CI-V" in desc or "SERIAL PORT A" in desc:
                    score += 50
                if "GPS" in desc or "SERIAL PORT B" in desc:
                    score -= 40
                if "USB" in desc or "ACM" in desc or "CP210" in desc:
                    score += 20
                return -score

            # 2.35.0 — port « Standard » des Yaesu à double port : réservé au PTT et à la manipulation, jamais ouvert
            ptt_only = [p for p in ports_info if "STANDARD COM PORT" in f"{p.description}".upper()]
            if ptt_only and len(ptt_only) < len(ports_info):
                ports_info = [p for p in ports_info if p not in ptt_only]
                self.log(f"🛡️ Port PTT du Yaesu laissé fermé : {', '.join(p.device for p in ptt_only)}")
            ports_info.sort(key=_port_priority)
            self.log(f"🔍 Scan Auto Ports COM : {[p.device for p in ports_info]}")

            target_civ = int(civ_hex.replace("0x", "").strip() or "A4", 16)
            busy = []
            if "AUTO" in preferred_protocol:
                protocols = [p for p in self.PROTOCOLS if "AUTO" not in p]
            else:
                protocols = [preferred_protocol]
            for proto in protocols:
                key = next(k for k in self.BAUDS if k in proto)
                for p in ports_info:
                    # 2.22.0 — adresses CI-V d'usine des autres Icom essayées seulement sur un port qui ressemble
                    # à un Icom (puce USB Icom, ou Silicon Labs CP210x des IC-7300 / IC-7610 / IC-9700) : 2,6 s au
                    # plus sur ce port. Sur tous les ports (2.21.2), un port muet coûtait 9 s de plus à chaque
                    # recherche (16,5 s au lieu de 7,2 s, poste éteint).
                    desc = f"{p.description} {p.manufacturer or ''}".upper()
                    self._sweep_civ = "ICOM" in proto and (
                        getattr(p, "vid", None) in (0x0C26, 0x10C4) or any(w in desc for w in ("ICOM", "IC-", "CP210", "SILICON LABS"))
                    )
                    for baud in self.BAUDS[key]:
                        if p.device in busy:  # 2.22.4 — port tenu ailleurs : inutile d'essayer d'autres vitesses
                            break
                        self._probe_busy = False
                        ok, det_civ = self._probe_single_port(p.device, baud, proto, target_civ)
                        if self._probe_busy and p.device not in busy:
                            busy.append(p.device)
                        if not ok:
                            continue
                        hex_civ = f"{det_civ:02X}"
                        if self.connect(p.device, baud, proto, hex_civ) and self.handshake_ok:
                            self.set_attenuator(False)
                            self.set_preamp(1)
                            self.apply_optimal_wefax_rx_profile(filter_idx=1)
                            self.set_wefax_frequency(self.actual_freq_khz, apply_usb_offset=True)
                            what = f"CI-V 0x{hex_civ}" if "ICOM" in proto else (self.model_name or "Yaesu")
                            return (True, p.device, baud, f"Connecté sur {p.device} ({baud} bps, {what})")
            bauds = self.BAUDS["ICOM"]
            self.busy_ports = list(busy)
            self._busy_ports_seen = sorted(p.device for p in ports_info)
            if busy:
                self.log(f"CAT_PORT_BUSY ports={','.join(busy)} last_good={self.last_good_port}")
                return False, busy[0], bauds[0], f"Port occupé par un autre programme : {', '.join(busy)}"
            self.log("⚠️ Aucune connexion verifiee ; consulter CAT_PROBE et les erreurs de connexion.")
            self.log("ℹ️ À vérifier : poste allumé, câble USB, pilote installé. Icom : CI-V USB Port sur « Unlink » ou "
                     "vitesse 19200 / AUTO. Yaesu sans port « Enhanced » (câble RS-232) : menu CAT RTS sur DISABLE.")
            return False, ports_info[0].device, bauds[0], "Aucune réponse radio"

    def busy_ports_unchanged(self) -> bool:
        """2.22.4 — Vrai si les ports refusés à la dernière recherche le sont toujours et qu'aucun port n'est
        apparu ou parti : une nouvelle recherche complète serait inutile. Essai d'ouverture seul (RTS / DTR bas,
        rien d'écrit), refermé aussitôt."""
        if not HAS_SERIAL or not self.busy_ports:
            return False
        try:
            now = sorted(p.device for p in serial.tools.list_ports.comports())
        except Exception:
            return False
        if now != self._busy_ports_seen:
            return False
        for port in self.busy_ports:
            s = None
            try:
                s = self._open_serial(port, 19200, 0.1, dtr=False)
            except Exception as exc:
                if is_busy_error(exc):
                    continue
                return False
            finally:
                if s is not None:
                    try:
                        s.close()
                    except Exception as _exc:
                        note_swallowed("radio.controller:266", _exc)
            self.log(f"CAT_PORT_FREED port={port}")
            return False
        return True

    @staticmethod
    def _open_serial(port, baud, timeout, dtr=False, rts=False, stopbits=1):
        """Ouvre le port avec RTS bas dès l'ouverture (2.22.4 : Windows montait RTS un instant avant qu'on ne
        le baisse ; sur un poste réglé « émission par RTS », c'était un risque d'émission)."""
        try:
            s = serial.Serial()
        except Exception:
            s = None
        if s is None or not hasattr(s, "open") or getattr(s, "is_open", False):
            s = serial.Serial(port=port, baudrate=baud, timeout=timeout, write_timeout=timeout, stopbits=stopbits)
            s.rts = rts
            s.dtr = dtr
            return s
        s.port = port
        s.baudrate = baud
        s.timeout = timeout
        s.write_timeout = timeout
        s.stopbits = stopbits
        s.rts = rts
        s.dtr = dtr
        s.open()
        return s

    def _probe_single_port(self, port_name: str, baud: int, protocol: str, civ_addr: int) -> tuple:
        """Essaie le port avec les lignes série basses, puis avec la ligne qu'exige ce type de port (2.35.0)."""
        res = (False, civ_addr)
        for lines in self._line_states(port_name, protocol):
            res = self._probe_lines(port_name, baud, protocol, civ_addr, lines)
            if res[0]:
                self._line_state[port_name] = lines
                if any(lines):
                    self.log(f"CAT_LINES port={port_name} dtr={int(lines[0])} rts={int(lines[1])} (poste muet lignes basses)")
            if res[0] or self._probe_busy:
                break
        return res

    @staticmethod
    def _stop_bits(protocol):
        return 2 if "YAESU" in protocol else 1  # 2.35.0 — manuels CAT Yaesu : 8 bits, 2 bits d'arrêt

    def _probe_lines(self, port_name, baud, protocol, civ_addr, lines) -> tuple:
        temp = None
        stage = "open"
        with self.lock:
            try:
                self.log(f"CAT_PROBE port={port_name} baud={baud} stage=open")
                temp = self._open_serial(port_name, baud, 0.25, *lines, stopbits=self._stop_bits(protocol))
                stage = "control_lines"
                time.sleep(0.08)
                temp.reset_input_buffer()
                stage = "query"
                if "ICOM" in protocol:
                    temp.write(bytes([0xFE, 0xFE, civ_addr, 0xE0, 0x03, 0xFD]))
                    temp.flush()
                    time.sleep(0.12)
                    raw = temp.read(64)
                    reply, addr = self._extract_civ_reply(raw, civ_addr)
                    if reply is not None:
                        self.log(f"CAT_PROBE port={port_name} baud={baud} reply=frequency")
                        return True, addr
                    temp.reset_input_buffer()
                    temp.write(bytes([0xFE, 0xFE, 0, 0xE0, 0x19, 0, 0xFD]))
                    temp.flush()
                    time.sleep(0.14)
                    raw = temp.read(64)
                    reply, addr = self._extract_civ_reply(raw, None)
                    if reply is not None and addr is not None:
                        return True, addr
                    # 2.21.2 — adresse CI-V d'usine des autres Icom (IC-7300 0x94, IC-7610 0x98…) : lecture de la
                    # fréquence seulement ; tous les postes ne répondent pas à l'adresse de diffusion 00
                    for other in (ICOM_PROBE_ADDRS if getattr(self, "_sweep_civ", False) else ()):
                        if other == civ_addr:
                            continue
                        temp.reset_input_buffer()
                        temp.write(bytes([0xFE, 0xFE, other, 0xE0, 0x03, 0xFD]))
                        temp.flush()
                        time.sleep(0.08)
                        reply, addr = self._extract_civ_reply(temp.read(64), other)
                        if reply is not None:
                            self.log(f"CAT_PROBE port={port_name} baud={baud} reply=frequency addr=0x{other:02X}")
                            return True, other
                    self.log(f"CAT_PROBE port={port_name} baud={baud} no_matching_reply raw={raw.hex(' ')}")
                    return False, civ_addr
                if "YAESU CAT ASCII" in protocol:
                    temp.write(b"FA;")
                    temp.flush()
                    time.sleep(0.15)
                    # « ?; » (commande précédente mal reçue) peut précéder la réponse : on lit jusqu'à la bonne
                    response = ""
                    for _ in range(3):
                        frame = temp.read_until(b";").decode("ascii", errors="ignore")
                        response += frame
                        if not frame or parse_ascii_freq(response) is not None:
                            break
                    ok = parse_ascii_freq(response) is not None
                    self.log(f"CAT_PROBE port={port_name} baud={baud} yaesu_ascii={'ok' if ok else 'non'}")
                    return ok, civ_addr
                if "YAESU CAT LEGACY" in protocol:
                    temp.write(LEGACY_READ_FREQ)
                    temp.flush()
                    time.sleep(0.15)
                    raw = temp.read(5)
                    ok = parse_legacy_freq(raw) is not None
                    self.log(f"CAT_PROBE port={port_name} baud={baud} yaesu_legacy={'ok' if ok else 'non'}")
                    return ok, civ_addr
                return False, civ_addr
            except Exception as exc:
                self.log(f"CAT_PROBE_ERROR port={port_name} baud={baud} stage={stage} error={exc!r}")
                if stage == "open" and is_busy_error(exc):
                    self._probe_busy = True
                return False, civ_addr
            finally:
                if temp is not None:
                    try:
                        temp.close()
                        self.log(f"CAT_PROBE_CLOSED port={port_name} baud={baud}")
                    except Exception as exc:
                        self.log(f"CAT_CLOSE_ERROR port={port_name} error={exc!r}")

    def connect(self, port: str, baud: int, protocol: str, civ_hex: str = "A4") -> bool:
        if not HAS_SERIAL:
            return False
        for lines in self._line_states(port, protocol):  # 2.35.0
            if self._connect_lines(port, baud, protocol, civ_hex, lines):
                self._line_state[port] = lines
                return True
            if self._connect_error is not None:
                break
        self._line_state.pop(port, None)  # poste ou menu changé : tout sera réessayé la prochaine fois
        return False

    _connect_error = None

    def _connect_lines(self, port, baud, protocol, civ_hex, lines) -> bool:
        self._connect_error = None
        with self.lock:
            self.disconnect()
            try:
                self.protocol = protocol
                self.civ_addr = int(civ_hex.replace("0x", "").strip() or "A4", 16)
                self.preamp_max = 2
                self._att_byte = 0x20
                self._width_checked = None
                self.dial_target_khz = None  # 2.53.0 — nouvelle liaison : l'application n'a encore rien demandé
                self._rf_profile_ok = None  # profil RF vérifié : celui du poste précédent ne compte plus
                self._rf_unsupported = {}
                self.ser = self._open_serial(port, baud, 0.35, *lines, stopbits=self._stop_bits(protocol))
                time.sleep(0.25)
                self.ser.reset_input_buffer()
                self.port_open = True
                self.handshake_ok = self.verify_radio_handshake()
                if self.handshake_ok:
                    if "ICOM" in protocol:
                        self.model_name = icom_model_name(self.civ_addr)
                        self.log(
                            f"✅ Liaison CAT vérifiée sur {port} ({baud} bps | {self.model_name}, CI-V 0x{self.civ_addr:02X})"
                        )
                    else:
                        self.log(
                            f"✅ Liaison CAT vérifiée sur {port} ({baud} bps | {self.model_name or 'Yaesu'})"
                        )
                    if model_bands(self.model_name) == "VHF":
                        self.log(f"⚠️ {self.model_name} : ce poste ne reçoit pas la HF ; cartes WEFAX et bulletins RTTY "
                                 "(2,6 à 14 MHz) impossibles sans convertisseur.")
                    self.apply_optimal_wefax_rx_profile(filter_idx=1)
                    self.poll_hardware_state()
                    self.last_good_port = port
                    self.busy_ports = []
                else:
                    self.log(f"⚠️ Port {port} ouvert mais sans réponse CAT. Connexion refusée.")
                    self.disconnect()
                    return False
                return True
            except Exception as exc:
                if self.ser is not None:
                    try:
                        self.ser.close()
                    except Exception as close_exc:
                        self.log(f"CAT_CLOSE_ERROR connect : {close_exc!r}")
                self.ser = None
                self.port_open = False
                self.handshake_ok = False
                self.log(f"❌ Erreur port {port} : {exc}")
                self._connect_error = exc
                return False

    def disconnect(self):
        with self.lock:
            if self.ser and self.ser.is_open:
                try:
                    self.ser.close()
                except Exception as _exc:
                    note_swallowed("radio.controller:420", _exc)
            self.ser = None
            self.port_open = False
            self.handshake_ok = False
            self.s_meter_valid = False
            self.tuner_checked = False  # 2.48.0 — accordeur revérifié à chaque connexion

    def _extract_civ_reply(self, raw: bytes, expected_src_addr=None) -> tuple:
        if not raw:
            return None, expected_src_addr
        for ch in raw.split(b"\xfd"):
            pos = ch.find(b"\xfe\xfe")
            if pos == -1 or len(ch) < pos + 5:
                continue
            frame = list(ch[pos + 2 :])
            dst, src, payload = frame[0], frame[1], frame[2:]
            if src == 0xE0:
                continue
            if dst in (0xE0, 0x00):
                if expected_src_addr is None or src == expected_src_addr:
                    return payload, src
        return None, expected_src_addr

    def _set_param_status(self, name, status, requested=None, readback=None, critical=False):
        self.param_status[name] = {
            "status": status,
            "requested": requested,
            "readback": readback,
            "critical": critical,
        }

    @staticmethod
    def _civ_freq_hz(reply):
        """Réponse CI-V 03 (ou 00) : [0x03, 5 octets BCD poids faible d'abord] -> Hz, ou None."""
        if not reply or len(reply) < 6 or reply[0] not in (0x00, 0x03):
            return None
        data = reply[1:6]
        if any((x & 15) > 9 or (x >> 4) > 9 for x in data):
            return None
        return int("".join(f"{x:02x}" for x in reversed(data)))

    TUNER_READ = [0x1C, 0x01]
    TUNER_OFF = [0x1C, 0x01, 0x00]

    def read_tuner(self):
        """2.48.0 — accordeur d'antenne d'un Icom : 0 arrêt (direct), 1 marche, 2 accord en cours, None si le poste ne le dit
        pas. Manuel de référence CI-V de l'IC-705, commande 1C 01."""
        if not (self.port_open and self.handshake_ok and "ICOM" in self.protocol):
            return None
        rep = self._civ_transaction(list(self.TUNER_READ))
        self.tuner_reply = list(rep) if rep else None  # 2.49.0 — [0xFA] : question refusée par le poste
        ok = rep and len(rep) >= 3 and rep[:2] == self.TUNER_READ and rep[2] in (0, 1, 2)
        return int(rep[2]) if ok else None

    def bypass_tuner(self):
        """2.48.0 — met l'accordeur en direct s'il est en marche, et le relit. Renvoie (état avant, état après).
        Jamais pendant un accord : le poste émet à ce moment-là."""
        before = self.read_tuner()
        if before != 1:
            return before, before
        self._civ_transaction(list(self.TUNER_OFF))
        return before, self.read_tuner()

    def _ensure_rx_safe(self, cmd_bytes):
        if not self.tx_guard_enabled:
            return True
        # 2.48.0 — seules exceptions, octet pour octet : LIRE l'état de l'accordeur, et l'ARRÊTER. Aucune des deux n'émet ;
        # 1C 01 02 (accord), 1C 01 01 (marche) et tout 1C 00 (émission) restent refusés.
        if list(cmd_bytes or ()) in (self.TUNER_READ, self.TUNER_OFF):
            return True
        if cmd_bytes and cmd_bytes[0] in (0x1C, 0x17):
            self.log("⛔ Commande TX bloquée par le garde-fou de sécurité.")
            return False
        return True

    def _civ_transaction(self, cmd_bytes: list, wait_s: float = 0.10) -> list:
        if not self.port_open or not self.ser:
            return None
        if not self._ensure_rx_safe(cmd_bytes):
            return None
        frame = bytes([0xFE, 0xFE, self.civ_addr, 0xE0] + cmd_bytes + [0xFD])
        with self.lock:
            try:
                self.ser.reset_input_buffer()
                self.ser.write(frame)
                self.ser.flush()
                self._set_param_status(f"cmd_{cmd_bytes[0]:02X}", "envoyé")
                deadline = time.time() + max(0.28, wait_s * 3.0)
                buf = bytearray()
                while time.time() < deadline:
                    w = self.ser.in_waiting
                    chunk = self.ser.read(w if w > 0 else 1)
                    if chunk:
                        buf.extend(chunk)
                        reply, src_addr = self._extract_civ_reply(bytes(buf), None)
                        if reply is not None:
                            if src_addr and src_addr != self.civ_addr:
                                self.civ_addr = src_addr
                            self.handshake_ok = True
                            self.cat_fail_count = 0
                            self._set_param_status(f"cmd_{cmd_bytes[0]:02X}", "acquitté")
                            return reply
                    else:
                        time.sleep(0.015)
                self.cat_fail_count += 1
                self.log(
                    f"⚠️ Pas de réponse CI-V à la commande {bytes(cmd_bytes).hex(' ')} ({self.cat_fail_count} échec(s))"
                )
                if self.cat_fail_count >= 3:
                    self.log("⛔ Liaison CAT déclarée hors service après 3 absences de réponse.")
                    self.handshake_ok = False
                return None
            except Exception as exc:
                self.log(f"❌ Erreur CAT : {exc}")
                self.handshake_ok = False
                self.port_open = False
                try:
                    self.ser.close()
                except Exception as _exc:
                    note_swallowed("radio.controller:512", _exc)
                self.ser = None
                return None

    def _yaesu_ascii_cmd(self, cmd_str: str, read_reply=True) -> str:
        if not self.port_open or not self.ser:
            return ""
        if not cmd_str.endswith(";"):
            cmd_str += ";"
        if self.tx_guard_enabled and not ascii_is_safe(cmd_str):
            self.log(f"⛔ Commande Yaesu {cmd_str} bloquée par le garde-fou réception.")
            return ""
        with self.lock:
            try:
                self.ser.reset_input_buffer()
                self.ser.write(cmd_str.encode("ascii"))
                self.ser.flush()
                if not read_reply:
                    return "OK"
                # 2.35.0 — « ?; » d'une commande précédente refusée (ou réponse en retard) : on attend la nôtre
                want = "".join(ch for ch in cmd_str.upper().rstrip(";"))
                deadline = time.monotonic() + 0.45
                while time.monotonic() < deadline:
                    resp = self.ser.read_until(b";").decode("ascii", errors="ignore").strip()
                    if resp.endswith(";") and resp.startswith(want):
                        self.handshake_ok = True
                        return resp
                return ""
            except Exception:
                return ""

    def _legacy_cmd(self, frame: bytes, reply_len: int = 0) -> bytes:
        """Trame CAT 5 octets FT-817/857/897 (réception uniquement : fréquence, mode, lectures)."""
        if not self.port_open or not self.ser:
            return b""
        if self.tx_guard_enabled and not legacy_is_safe(frame):  # 2.21.2 — liste blanche (radio/yaesu.py)
            self.log(f"⛔ Trame Yaesu {bytes(frame).hex(' ')} bloquée par le garde-fou réception.")
            return b""
        with self.lock:
            try:
                self.ser.reset_input_buffer()
                self.ser.write(frame)
                self.ser.flush()
                if not reply_len:
                    # 2.35.0 — FT-817/857/897 : un octet d'accusé suit chaque réglage ; non lu, il décalait la
                    # lecture de fréquence suivante
                    self.ser.read(1)
                    return b"OK"
                time.sleep(0.08)
                return self.ser.read(reply_len)
            except Exception:
                return b""

    def verify_radio_handshake(self) -> bool:
        if not self.port_open:
            return False
        if "ICOM" in self.protocol:
            # jusqu'à 3 essais : juste après l'ouverture du port USB, l'IC-705 peut ne pas encore répondre
            rep = None
            for attempt in range(3):
                rep = self._civ_transaction([0x03], wait_s=0.12)
                if rep is not None and len(rep) >= 1 and rep != [0xFA]:
                    self.cat_fail_count = 0
                    self.handshake_ok = True
                    return True
                time.sleep(0.25)
            self.log(f"CAT_HANDSHAKE réponse invalide à la lecture de fréquence : {rep!r}")
            self.handshake_ok = False
            return False
        elif "YAESU CAT ASCII" in self.protocol:
            for attempt in range(3):
                resp = self._yaesu_ascii_cmd("FA;", read_reply=True)
                if parse_ascii_freq(resp) is not None:
                    self.handshake_ok = True
                    self._fa_digits = ascii_freq_digits(resp)
                    self.model_name = parse_ascii_id(self._yaesu_ascii_cmd("ID;", read_reply=True)) or "Yaesu"
                    return True
                time.sleep(0.25)
            self.handshake_ok = False
            return False
        elif "YAESU CAT LEGACY" in self.protocol:
            for attempt in range(3):
                if parse_legacy_freq(self._legacy_cmd(LEGACY_READ_FREQ, 5)) is not None:
                    self.handshake_ok = True
                    self.model_name = "FT-817/818/857/897"
                    self.preamp_max = self.actual_preamp = 0  # ni préampli ni atténuateur en CAT
                    return True
                time.sleep(0.25)
            self.handshake_ok = False
            return False
        self.handshake_ok = False
        return False

    def set_wefax_frequency(self, carrier_freq_khz: float, apply_usb_offset: bool = True) -> bool:
        # 2.14.1 — verrou tenu pendant tout le QSY : le polling (autre fil) ne peut pas lire l'ancien VFO
        # entre la commande et la relecture et le prendre pour un changement fait sur le poste
        with self.lock:
            return self._set_wefax_frequency_locked(carrier_freq_khz, apply_usb_offset)

    def _set_wefax_frequency_locked(self, carrier_freq_khz: float, apply_usb_offset: bool = True) -> bool:
        self.actual_freq_khz = float(carrier_freq_khz)
        self.update_station_metadata_by_freq(self.actual_freq_khz)
        self._dial_offset_khz = self.usb_dial_offset_khz if apply_usb_offset else 0.0
        self.qsy_count = getattr(self, "qsy_count", 0) + 1  # 2.14.1 — un QSY annule un essai de gain RF
        dial_khz = carrier_freq_khz + self._dial_offset_khz
        self.actual_dial_khz = round(dial_khz, 3)
        self.dial_target_khz = self.actual_dial_khz if self.port_open else None
        freq_hz = int(round(self.actual_dial_khz * 1000.0))

        if not self.port_open:
            self.actual_agc_str = self.wanted_agc()
            self.log(
                f"ℹ️ [SIMU] QSY {self.active_station_id} ({carrier_freq_khz:.1f} kHz | "
                f"Dial USB-D {self.actual_dial_khz:.2f} kHz | {self.actual_filter_str} | AGC {self.actual_agc_str})"
            )
            return True

        if "ICOM" in self.protocol:
            s = f"{freq_hz:010d}"
            bcd = [int(s[8:10], 16), int(s[6:8], 16), int(s[4:6], 16), int(s[2:4], 16), int(s[0:2], 16)]
            rep = self._civ_transaction([0x05] + bcd)
            readback = self._civ_transaction([0x03], wait_s=0.12)
            got = self._civ_freq_hz(readback)
            if got is not None and abs(got - freq_hz) > 20:
                # 2.21.2 — fréquence relue différente (poste en mémoire, VFO verrouillé…) : signalé, pas masqué
                self._set_param_status("frequence", "écart", requested=carrier_freq_khz, readback=got, critical=True)
                self.log(f"⚠️ [{self.rig_name}] QSY demandé {freq_hz / 1000:.2f} kHz, relu {got / 1000:.2f} kHz "
                         "(poste en mode mémoire ou verrouillé ?)")
            elif readback is not None:
                self._set_param_status(
                    "frequence", "confirmé", requested=carrier_freq_khz, readback=readback, critical=True
                )
            else:
                self._set_param_status("frequence", "acquitté", requested=carrier_freq_khz, critical=True)
            # Bascule systématiquement en USB-D + FIL + profil RX (AGC, NR/notch OFF) à chaque QSY
            fil_num = 2 if "2" in self.actual_filter_str else (1 if "1" in self.actual_filter_str else 3)
            self._civ_transaction([0x06, 0x01, fil_num])
            self._civ_transaction([0x1A, 0x06, 0x01, fil_num])
            self._civ_agc()
            for _name, cmd in CIV_RX_PROFILE:
                self._civ_transaction(cmd)
            if got is not None and abs(got - freq_hz) > 20:
                return False
            if rep is not None:
                self.log(
                    f"✅ [{self.rig_name}] QSY confirmé : {self.active_station_id} {carrier_freq_khz:.1f} kHz "
                    f"(USB-D {self.actual_dial_khz:.2f} kHz | {self.actual_filter_str} | AGC {self.actual_agc_str})"
                )
                return True
            else:
                self._set_param_status("frequence", "écart", requested=carrier_freq_khz, critical=True)
            return False

        elif "YAESU CAT ASCII" in self.protocol:
            self._yaesu_ascii_cmd(ascii_freq_cmd(freq_hz, self._fa_digits), read_reply=False)
            time.sleep(0.05)
            self._yaesu_rx_profile()
            got = parse_ascii_freq(self._yaesu_ascii_cmd("FA;", read_reply=True))
            ok = got is not None and abs(got - freq_hz) <= 20
            self._set_param_status(
                "frequence",
                "confirmé" if ok else "écart",
                requested=carrier_freq_khz,
                readback=got,
                critical=True,
            )
            self.log(
                f"{'✅' if ok else '⚠️'} [{self.model_name or 'YAESU'}] QSY {self.active_station_id} "
                f"{carrier_freq_khz:.1f} kHz (DATA-USB {self.actual_dial_khz:.2f} kHz | AGC {self.actual_agc_str} | relu {got})"
            )
            return ok

        elif "YAESU CAT LEGACY" in self.protocol:
            self._legacy_cmd(legacy_freq_frame(freq_hz))
            self._legacy_cmd(legacy_mode_frame("DIG"))
            got = parse_legacy_freq(self._legacy_cmd(LEGACY_READ_FREQ, 5))
            ok = got is not None and abs(got - freq_hz) <= 20
            self.log(
                f"{'✅' if ok else '⚠️'} [{self.model_name or 'YAESU'}] QSY {self.active_station_id} "
                f"{carrier_freq_khz:.1f} kHz (DIG {self.actual_dial_khz:.2f} kHz | relu {got})"
            )
            return ok
        return False

    def set_if_filter(self, fil_idx: int):
        fil_idx = max(1, min(3, int(fil_idx)))
        self.actual_filter_str = f"FIL{fil_idx}"
        if not self.port_open:
            self.log(f"ℹ️ [SIMU] Filtre FI réglé sur {self.actual_filter_str} (USB-D)")
            return
        if "ICOM" in self.protocol:
            self._civ_transaction([0x06, 0x01, fil_idx])
            self._civ_transaction([0x1A, 0x06, 0x01, fil_idx])
            self.log(f"✅ [{self.rig_name}] Filtre FI configuré sur {self.actual_filter_str} en mode USB-D.")

    def set_preamp(self, level: int) -> int:
        level = max(0, min(2, int(level)))
        if not self.port_open:
            self.actual_preamp = level
            if level > 0:
                self.actual_att = False
            self.log(f"ℹ️ [SIMU] Préampli réglé sur P.AMP {level}")
            return self.actual_preamp

        if "ICOM" in self.protocol:
            if level > 0 and self.actual_att:
                self._civ_transaction([0x11, 0x00])
                self.actual_att = False
            rep_set = self._civ_transaction([0x16, 0x02, level])
            time.sleep(0.04)
            rep_read = self._civ_transaction([0x16, 0x02])
            if rep_read and len(rep_read) >= 3 and rep_read[0] == 0x16 and rep_read[1] == 0x02:
                self.actual_preamp = int(rep_read[2])
                if self.actual_preamp < level:
                    self.preamp_max = max(0, self.actual_preamp)  # 2.35.0 — poste à un seul préampli
                self.log(
                    f"🔄 [{self.rig_name}] P.AMP demandé={level} -> État matériel lu={self.actual_preamp}"
                )
            elif rep_set == [0xFB]:
                self.actual_preamp = level
                self.log(f"✅ [{self.rig_name}] P.AMP={level} confirmé")
            return self.actual_preamp

        elif "YAESU CAT ASCII" in self.protocol:
            self._yaesu_ascii_cmd(f"PA0{level};", read_reply=False)
            resp = self._yaesu_ascii_cmd("PA0;", read_reply=True)
            if len(resp) >= 4 and resp.startswith("PA0") and resp[3].isdigit():
                self.actual_preamp = int(resp[3])
                if self.actual_preamp < level:
                    self.preamp_max = self.actual_preamp
            else:
                self.actual_preamp = level
            return self.actual_preamp

        self.actual_preamp = 0  # CAT 5 octets : aucune commande de préampli (2.35.0 : plus affiché comme réglé)
        return self.actual_preamp

    def set_vhf_fm(self, freq_mhz: float) -> bool:
        """2.30.0 — veille APRS : poste réglé en FM sur `freq_mhz` (144,800 MHz en Europe). Réception seule :
        fréquence (05 / FA) et mode (06 / MD), comme pour un QSY WEFAX ; aucune commande d'émission. Le retour en
        HF se fait par set_wefax_frequency(), qui remet le profil USB-D."""
        freq_hz = int(round(float(freq_mhz) * 1e6))
        with self.lock:
            self.actual_freq_khz = freq_hz / 1000.0
            self.actual_dial_khz = freq_hz / 1000.0
            self._dial_offset_khz = 0.0
            self.dial_target_khz = self.actual_dial_khz if self.port_open else None
            self.active_station_id = "APRS"
            self.active_station_name = "Veille APRS VHF (AFSK 1200 bauds)"  # 2.31.2 — plus « DWD Pinneberg »
            self.qsy_count = getattr(self, "qsy_count", 0) + 1
            if not self.port_open:
                self.log(f"ℹ️ [SIMU] Veille APRS : FM {freq_mhz:.3f} MHz")
                return True
            if "ICOM" in self.protocol:
                s = f"{freq_hz:010d}"
                bcd = [int(s[8:10], 16), int(s[6:8], 16), int(s[4:6], 16), int(s[2:4], 16), int(s[0:2], 16)]
                self._civ_transaction([0x05] + bcd)
                self._civ_transaction([0x06, 0x05, 0x01])  # FM, filtre FIL1
                got = self._civ_freq_hz(self._civ_transaction([0x03], wait_s=0.12))
                ok = got is not None and abs(got - freq_hz) <= 100
            elif "YAESU CAT ASCII" in self.protocol:
                self._yaesu_ascii_cmd(ascii_freq_cmd(freq_hz, self._fa_digits), read_reply=False)
                self._yaesu_ascii_cmd("MD04;", read_reply=False)
                got = parse_ascii_freq(self._yaesu_ascii_cmd("FA;", read_reply=True))
                ok = got is not None and abs(got - freq_hz) <= 100
            elif "YAESU CAT LEGACY" in self.protocol:
                self._legacy_cmd(legacy_freq_frame(freq_hz))
                self._legacy_cmd(legacy_mode_frame("FM"))
                got = parse_legacy_freq(self._legacy_cmd(LEGACY_READ_FREQ, 5))
                ok = got is not None and abs(got - freq_hz) <= 100
            else:
                return False
        self.log(f"{'✅' if ok else '⚠️'} [{self.rig_name}] Veille APRS : FM {freq_mhz:.3f} MHz (relu {got})")
        return ok

    def set_noise_reduction(self, on: bool) -> bool:
        """2.29.0 — réducteur de bruit (NR) du poste, marche / arrêt (niveau inchangé). Pour l'essai A/B de
        l'opérateur ; le profil WEFAX le remet à l'arrêt. Icom : 0x16 0x40 ; Yaesu : NR0x;."""
        if not self.port_open:
            self.log(f"ℹ️ [SIMU] NR {'ON' if on else 'OFF'}")
            self.actual_nr = bool(on)
            return True
        if "ICOM" in self.protocol:
            rep = self._civ_transaction([0x16, 0x40, 0x01 if on else 0x00])
            ok = rep == [0xFB] or bool(rep)
            if ok:
                self.actual_nr = bool(on)
            return ok
        if "YAESU CAT ASCII" in self.protocol:
            self._yaesu_ascii_cmd(f"NR0{1 if on else 0};", read_reply=False)
            self.actual_nr = bool(on)
            return True
        return False

    # ------------------------------------------------------------ veille spectrale (2.8.9)
    def _scope_cmd(self, cmd, timeout=0.35):
        """Commande 27 xx : renvoie la charge de la réponse qui lui correspond (27 xx …), ou FB / FA.

        Pendant la lecture du spectre, des trames 27 00 arrivent sans arrêt : on ne garde que la réponse
        à NOTRE commande, contrairement à _civ_transaction qui prend la première trame venue."""
        # 2.9.0 — garde-fou : ce chemin ne contourne jamais la protection d'émission (seules les
        # commandes d'écran 27 xx passent ; 1C et 17 ne peuvent pas être envoyées d'ici)
        if not cmd or cmd[0] != 0x27:
            raise ValueError(f"_scope_cmd réservé aux commandes 27 xx (reçu {bytes(cmd).hex(' ')})")
        frame = bytes([0xFE, 0xFE, self.civ_addr, 0xE0] + list(cmd) + [0xFD])
        self.ser.write(frame)
        self.ser.flush()
        deadline = time.time() + timeout
        buf = bytearray()
        while time.time() < deadline:
            chunk = self.ser.read(self.ser.in_waiting or 1)
            if not chunk:
                continue
            buf.extend(chunk)
            for fr in _scope.iter_frames(bytes(buf)):
                if len(fr) < 3 or fr[1] == 0xE0:
                    continue
                pl = fr[2:]
                if pl[:1] in ([0xFB], [0xFA]):
                    return pl
                if pl[:2] == list(cmd[:2]) and pl[:2] != [0x27, 0x00]:  # (on n'envoie jamais 27 00)
                    return pl
            if len(buf) > 4096:
                del buf[:-512]
        return None

    def read_scope_sweep(self, span_hz=250000, timeout_s=1.5):
        """Un balayage du spectre (centré sur la fréquence écoutée), puis remise en l'état de l'écran.

        Aucune émission, aucun changement de fréquence ni de réglage de réception. Renvoie
        {"center_hz", "span_hz", "points"} ou None (poste non Icom, non connecté ou sans réponse)."""
        if not self.port_open or not self.ser or "ICOM" not in self.protocol:
            return None
        with self.lock:
            saved = {}
            result = None
            try:
                self.ser.reset_input_buffer()
                for key, cmd in (("on", [0x27, 0x10]), ("out", [0x27, 0x11]), ("mode", [0x27, 0x14, 0x00]), ("span", [0x27, 0x15, 0x00])):
                    r = self._scope_cmd(cmd)
                    if r and r[:2] == cmd[:2] and len(r) > len(cmd):
                        saved[key] = r[len(cmd):] if key in ("mode", "span") else r[2:3]
                self._scope_cmd([0x27, 0x10, 0x01])
                self._scope_cmd([0x27, 0x14, 0x00, 0x00])
                self._scope_cmd([0x27, 0x15, 0x00] + _scope.bcd_freq(span_hz))
                self.ser.reset_input_buffer()
                self._scope_cmd([0x27, 0x11, 0x01])
                asm = _scope.SweepAssembler()
                deadline = time.time() + timeout_s
                first = bytearray()
                blank = None
                self.last_scope_stats = {"bytes": 0, "sweeps": 0, "blank": 0}
                while time.time() < deadline:
                    chunk = self.ser.read(self.ser.in_waiting or 1)
                    if not chunk:
                        continue
                    self.last_scope_stats["bytes"] += len(chunk)
                    if len(first) < 96:
                        first.extend(chunk[: 96 - len(first)])
                    # 2.9.0 — les octets sont recollés d'une lecture à l'autre (trames coupées)
                    if asm.feed_raw(chunk, None):
                        pts = asm.points()
                        if len(pts) < 200 or not asm.center_hz:
                            continue
                        self.last_scope_stats["sweeps"] += 1
                        sweep = {"center_hz": asm.center_hz, "span_hz": asm.span_hz or span_hz, "points": pts}
                        if _scope.is_blank_sweep(pts):
                            # premier balayage après le changement de largeur souvent vide : on attend le suivant
                            self.last_scope_stats["blank"] += 1
                            blank = dict(sweep, blank=True)
                            continue
                        result = sweep
                        break
                if result is None and blank is not None:
                    result = blank  # données bien reçues, mais spectre entièrement à zéro
                if result is None and not getattr(self, "_scope_diag_logged", False):
                    # une seule fois : de quoi comprendre un format de trame différent de celui attendu
                    self._scope_diag_logged = True
                    self.log(
                        f"🔭 Spectre : aucun balayage reconnu en {timeout_s:.1f} s ; réglages lus {saved} ; "
                        f"premiers octets reçus : {bytes(first).hex(' ') or '(rien)'}"
                    )
            except Exception as exc:
                self.log(f"Veille spectrale : erreur de lecture {exc!r}")
            finally:
                try:
                    self._scope_cmd([0x27, 0x11] + list(saved.get("out", [0x00]))[:1])
                    time.sleep(0.05)
                    self.ser.reset_input_buffer()
                    if "span" in saved and len(saved["span"]) >= 5:
                        self._scope_cmd([0x27, 0x15, 0x00] + list(saved["span"])[-5:])
                    if "mode" in saved and saved["mode"]:
                        self._scope_cmd([0x27, 0x14, 0x00] + list(saved["mode"])[-1:])
                    if "on" in saved:
                        self._scope_cmd([0x27, 0x10] + list(saved["on"])[:1])
                    self.ser.reset_input_buffer()
                except Exception as _exc:
                    note_swallowed("radio.controller:888", _exc)
            return result

    def set_attenuator(self, enable: bool) -> bool:
        enable = bool(enable)
        if not self.port_open:
            self.actual_att = enable
            if enable:
                self.actual_preamp = 0
            self.log(f"ℹ️ [SIMU] Atténuateur réglé sur {'ON (-20dB)' if enable else 'OFF'}")
            return self.actual_att

        if "ICOM" in self.protocol:
            rep_set = self._civ_transaction([0x11, self._att_byte if enable else 0x00])
            if enable and rep_set == [0xFA]:
                # 2.35.0 — 20 dB n'existe pas partout (IC-7610 : pas de 3 dB, IC-9700 : 10 dB, IC-7000 : 12 dB)
                for other in (0x18, 0x12, 0x10):
                    rep_set = self._civ_transaction([0x11, other])
                    if rep_set == [0xFB]:
                        self._att_byte = other
                        break
            time.sleep(0.04)
            rep_read = self._civ_transaction([0x11])
            if rep_read and len(rep_read) >= 2 and rep_read[0] == 0x11:
                self.actual_att = rep_read[1] > 0
                if self.actual_att:
                    self.actual_preamp = 0
                self.log(f"🔄 [{self.rig_name}] ATT={'ON' if self.actual_att else 'OFF'} confirmé")
            elif rep_set == [0xFB]:
                self.actual_att = enable
                if enable:
                    self.actual_preamp = 0
            return self.actual_att

        elif "YAESU CAT ASCII" in self.protocol:
            self._yaesu_ascii_cmd("RA01;" if enable else "RA00;", read_reply=False)
            resp = self._yaesu_ascii_cmd("RA0;", read_reply=True)
            if len(resp) >= 4 and resp.startswith("RA0") and resp[3].isdigit():
                self.actual_att = int(resp[3]) > 0
            else:
                self.actual_att = enable
            return self.actual_att

        self.actual_att = False  # CAT 5 octets : pas d'atténuateur
        return self.actual_att

    def poll_hardware_state(self) -> bool:
        if not self.port_open:
            self.s_meter_valid = False
            return False

        if "ICOM" in self.protocol:
            # Codes de mode CI-V Icom (IC-705) ; le mode Data (USB-D / LSB-D) se lit à part (0x1A 0x06)
            _ICOM_MODE_MAP = {
                0x00: "LSB", 0x01: "USB", 0x02: "AM", 0x03: "CW", 0x04: "RTTY",
                0x05: "FM", 0x06: "WFM", 0x07: "CW-R", 0x08: "RTTY-R", 0x17: "DV",
            }
            # Priorité 1 : fréquence (0x03) — lue à chaque cycle
            rep_f = self._civ_transaction([0x03], wait_s=0.10)
            if rep_f and len(rep_f) >= 5 and rep_f[0] == 0x03:
                try:
                    bcd_bytes = rep_f[1:6] if len(rep_f) >= 6 else rep_f[1:]
                    hz = 0
                    mult = 1
                    for b in bcd_bytes:
                        lo = b & 0x0F
                        hi = (b >> 4) & 0x0F
                        hz += lo * mult; mult *= 10
                        hz += hi * mult; mult *= 10
                    if hz > 0:
                        self._follow_external_dial(round(hz / 1000.0, 3))
                except Exception as _exc:
                    note_swallowed("radio.controller:954", _exc)

            # Priorité 2 : mode (0x04) — lu à chaque cycle
            rep_m = self._civ_transaction([0x04])
            if rep_m and len(rep_m) >= 2 and rep_m[0] == 0x04:
                mode_code = rep_m[1]
                new_mode = _ICOM_MODE_MAP.get(mode_code, f"M{mode_code:02X}")
                if new_mode in ("USB", "LSB", "AM", "FM"):
                    # lecture du mode Data : réponse 1A 06 <data 00/01/02/03> <filtre>
                    rep_d = self._civ_transaction([0x1A, 0x06])
                    if rep_d and len(rep_d) >= 3 and rep_d[0] == 0x1A and rep_d[1] == 0x06 and rep_d[2]:
                        new_mode += "-D"
                self.actual_mode_str = new_mode

            # Priorité 3 : S-mètre (0x15,0x02) — lu à chaque cycle
            rep_s = self._civ_transaction([0x15, 0x02])
            if rep_s and len(rep_s) >= 4 and rep_s[0] == 0x15 and rep_s[1] == 0x02:
                bcd_str = f"{rep_s[2]:02x}{rep_s[3]:02x}"
                if bcd_str.isdigit():
                    self.s_meter_raw = int(bcd_str)
                    self.s_meter_valid = True
                    self._update_s_label(self.s_meter_raw, max_s9=120)
            else:
                self.s_meter_valid = False
                return False

            # OVF, P.AMP, ATT et gain RF à chaque cycle (le chien de garde tourne toutes les 6 s ; le VFO a
            # son propre suivi rapide, poll_vfo_only) : la boucle RF automatique travaille sur l'état réel
            rep_ovf = self._civ_transaction([0x15, 0x07])
            if rep_ovf and len(rep_ovf) >= 3 and rep_ovf[0] == 0x15 and rep_ovf[1] == 0x07:
                self.ovf_active = rep_ovf[2] == 1

            rep_p = self._civ_transaction([0x16, 0x02])
            if rep_p and len(rep_p) >= 3 and rep_p[0] == 0x16 and rep_p[1] == 0x02:
                self.actual_preamp = int(rep_p[2])

            rep_a = self._civ_transaction([0x11])
            if rep_a and len(rep_a) >= 2 and rep_a[0] == 0x11:
                self.actual_att = rep_a[1] > 0

            # 2.31.2 — réducteur de bruit (NR) : lecture seule, pour l'afficher dans le bandeau du poste
            rep_nr = self._civ_transaction([0x16, 0x40])
            if rep_nr and len(rep_nr) >= 3 and rep_nr[0] == 0x16 and rep_nr[1] == 0x40:
                self.actual_nr = rep_nr[2] == 1
            self._read_civ_agc()  # 2.40.0 — AGC changée à la main sur le poste : affichée telle quelle

            gain = self._read_rf_gain()
            if gain is not None:
                self.actual_rf_gain = gain
            return True

        elif "YAESU CAT ASCII" in self.protocol:
            resp_s = self._yaesu_ascii_cmd("SM0;", read_reply=True)
            if len(resp_s) >= 6 and resp_s.startswith("SM0") and resp_s[3:6].isdigit():
                self.s_meter_raw = int(resp_s[3:6])
                self.s_meter_valid = True
                self._update_s_label(self.s_meter_raw, max_s9=130)
                self.ovf_active = self.s_meter_raw > 235
                nr = self._yaesu_ascii_cmd("NR0;", read_reply=True)  # 2.31.2 — NR affiché (lecture seule)
                if len(nr) >= 4 and nr.startswith("NR0") and nr[3] in "01":
                    self.actual_nr = nr[3] == "1"
                gt = self._yaesu_ascii_cmd("GT0;", read_reply=True)  # 2.40.0 — AGC relue
                if len(gt) >= 4 and gt.startswith("GT0"):
                    self.actual_agc_str = next((k for k, v in AGC_CODES.items() if str(v) == gt[3]), self.actual_agc_str)
                return True
            self.s_meter_valid = False
            return False

        elif "YAESU CAT LEGACY" in self.protocol:
            rep = self._legacy_cmd(LEGACY_READ_RX, 1)
            if rep:
                v, label = legacy_smeter_label(rep[0])
                self.s_meter_raw = int(v * 241 / 15)
                self.s_meter_label = label
                self.s_meter_valid = True
                return True
            self.s_meter_valid = False
            return False

        return False

    # ------------------------------------------------------------------ gain RF (2.14.1)
    @staticmethod
    def _rf_gain_bcd(value: int) -> list:
        """0–255 → deux octets BCD (« 0255 » → 0x02 0x55), format CI-V des niveaux 0x14."""
        s = f"{max(0, min(255, int(value))):04d}"
        return [int(s[:2], 16), int(s[2:], 16)]

    @staticmethod
    def _rf_gain_from_bcd(hi: int, lo: int):
        txt = f"{hi:02x}{lo:02x}"
        return int(txt) if txt.isdigit() else None

    def _read_rf_gain(self):
        if not self.port_open or "ICOM" not in self.protocol:
            return None
        rep = self._civ_transaction([0x14, 0x02])
        if rep and len(rep) >= 4 and rep[0] == 0x14 and rep[1] == 0x02:
            return self._rf_gain_from_bcd(rep[2], rep[3])
        return None

    def set_rf_gain(self, value: int) -> int:
        """Règle le gain RF (IC-705 : CI-V 0x14 0x02, 0–255) et renvoie la valeur relue sur le poste.

        Réglage de réception uniquement (le garde-fou TX ne laisse passer ni 0x1C ni 0x17). Hors Icom ou
        sans poste, la valeur est seulement mémorisée."""
        value = max(0, min(255, int(value)))
        if not self.port_open or "ICOM" not in self.protocol:
            self.actual_rf_gain = value
            return value
        with self.lock:
            self._civ_transaction([0x14, 0x02] + self._rf_gain_bcd(value))
            got = self._read_rf_gain()
        self.actual_rf_gain = got if got is not None else value
        self._set_param_status("gain_rf", "confirmé" if got == value else "écart", requested=value, readback=got)
        return self.actual_rf_gain

    def poll_vfo_only(self) -> bool:
        """2.14.1 — lecture rapide du seul VFO (une transaction, ≈ 30 ms), appelée chaque seconde par
        l'interface pour suivre l'opérateur qui tourne le bouton. Renvoie True si la fréquence a changé.
        Sautée si un QSY de l'application tient le verrou. Lecture seule : aucune commande de réglage."""
        if not self.port_open or not self.handshake_ok:
            return False
        if not self.lock.acquire(blocking=False):
            return False
        try:
            hz = None
            if "ICOM" in self.protocol:
                rep = self._civ_transaction([0x03], wait_s=0.10)
                if rep and len(rep) >= 5 and rep[0] == 0x03:
                    hz = 0
                    mult = 1
                    for b in rep[1:6]:
                        hz += (b & 0x0F) * mult
                        mult *= 10
                        hz += ((b >> 4) & 0x0F) * mult
                        mult *= 10
            elif "YAESU CAT ASCII" in self.protocol:
                hz = parse_ascii_freq(self._yaesu_ascii_cmd("FA;", read_reply=True))
            elif "YAESU CAT LEGACY" in self.protocol:
                hz = parse_legacy_freq(self._legacy_cmd(LEGACY_READ_FREQ, 5))
            if not hz or hz <= 0:
                return False
            return self._follow_external_dial(round(hz / 1000.0, 3))
        finally:
            self.lock.release()

    def _follow_external_dial(self, dial_khz: float) -> bool:
        """2.14.1 — VFO lu sur le poste différent du dernier connu : l'opérateur a changé de fréquence.

        La porteuse (affichée, utilisée pour reconnaître la station) suit le VFO avec le décalage USB
        appliqué au dernier QSY de l'application. Seuil 2 Hz : la relecture d'un QSY de l'application
        tombe au hertz près, une retouche fine du VFO (50 Hz) est bien vue.
        """
        if abs(dial_khz - self.actual_dial_khz) <= 0.002:
            return False
        self.actual_dial_khz = dial_khz
        self.actual_freq_khz = round(dial_khz - self._dial_offset_khz, 3)
        self.update_station_metadata_by_freq(self.actual_freq_khz)
        self.log(
            f"🎛️ VFO changé sur le poste : {dial_khz:.3f} kHz "
            f"(porteuse {self.actual_freq_khz:.1f} kHz → {self.active_station_id})"
        )
        return True

    DIAL_SHIFT_MIN_HZ = 30

    def dial_shift_hz(self):
        """2.53.0 — écart entre le cadran lu sur le poste et celui du dernier QSY, en Hz ; None s'il n'y en a pas."""
        if self.dial_target_khz is None or not (self.port_open and self.handshake_ok):
            return None
        hz = round((self.actual_dial_khz - self.dial_target_khz) * 1000)
        return hz if abs(hz) >= self.DIAL_SHIFT_MIN_HZ else None

    def keep_dial(self):
        """L'opérateur garde la fréquence où il a mis le poste."""
        if self.dial_target_khz is not None:
            self.dial_target_khz = self.actual_dial_khz

    def restore_dial(self) -> bool:
        """2.53.0 — remet le cadran du dernier QSY, sur clic de l'opérateur. Fréquence seule (05 / FA) : mode, filtre, AGC
        et gains ne sont pas touchés, la carte en cours continue. Vrai si le poste relit la bonne fréquence."""
        if self.dial_target_khz is None or not (self.port_open and self.handshake_ok):
            return False
        want = int(round(self.dial_target_khz * 1000))
        with self.lock:
            self.qsy_count = getattr(self, "qsy_count", 0) + 1
            if "ICOM" in self.protocol:
                s = f"{want:010d}"
                self._civ_transaction([0x05] + [int(s[k:k + 2], 16) for k in (8, 6, 4, 2, 0)])
                got = self._civ_freq_hz(self._civ_transaction([0x03], wait_s=0.12))
            elif "YAESU CAT ASCII" in self.protocol:
                self._yaesu_ascii_cmd(ascii_freq_cmd(want, self._fa_digits), read_reply=False)
                time.sleep(0.05)
                got = parse_ascii_freq(self._yaesu_ascii_cmd("FA;", read_reply=True))
            elif "YAESU CAT LEGACY" in self.protocol:
                self._legacy_cmd(legacy_freq_frame(want))
                got = parse_legacy_freq(self._legacy_cmd(LEGACY_READ_FREQ, 5))
            else:
                return False
            if got:
                self.actual_dial_khz = round(got / 1000.0, 3)
                self.actual_freq_khz = round(self.actual_dial_khz - self._dial_offset_khz, 3)
                self.update_station_metadata_by_freq(self.actual_freq_khz)
        ok = got is not None and abs(got - want) <= 20
        self.log(f"↩️ Fréquence remise : cadran {want / 1000:.2f} kHz, relu sur le poste." if ok else
                 f"⚠️ Fréquence non remise : {want / 1000:.2f} kHz demandé, "
                 + (f"{got / 1000:.2f} kHz relu" if got else "aucune relecture") + " (VFO verrouillé ou poste en mémoire ?)")
        return ok

    def _update_s_label(self, raw_val: int, max_s9: int = 120):
        if raw_val <= max_s9:
            s_unit = int(round((raw_val / max(1, max_s9)) * 9.0))
            self.s_meter_label = f"S{s_unit}"
            self.s_meter_dbm = -127.0 + s_unit * 6.0
        else:
            plus_db = int(round(((raw_val - max_s9) / max(1, (241 - max_s9))) * 60.0))
            self.s_meter_label = f"S9+{plus_db}dB"
            self.s_meter_dbm = -73.0 + plus_db


class UnifiedRadioController(_UnifiedRadioControllerBase):
    """Contrôleur radio avec reconnaissance des fréquences RTTY et limitation du polling CI-V.

    (Anciennement ajouté par patch dynamique dans hf_bulletins_and_portable_core.)
    """

    def update_station_metadata_by_freq(self, freq_khz: float):
        for st in RTTY_WEATHER_STATIONS:
            if abs(st["freq"] - freq_khz) < 0.8:
                self.active_station_id = st["id"]
                self.active_station_name = st["station"]
                self.active_station_family = st.get("family", "DWD")
                return
        return super().update_station_metadata_by_freq(freq_khz)

    def poll_hardware_state(self, *args, **kwargs):
        """Interroge le poste à chaque appel. Fréquence, mode et S-mètre à chaque cycle ; paramètres lents
        (OVF, P.AMP, ATT, gain RF) une fois sur 5.

        2.14.1 — si un QSY de l'application est en cours (verrou tenu par un autre fil), ce cycle est sauté
        plutôt que d'attendre : l'interface ne fige pas et l'ancien VFO n'est pas pris pour un changement
        manuel.
        """
        if not self.lock.acquire(blocking=False):
            return getattr(self, "_last_poll_result", False)
        try:
            res = super().poll_hardware_state(*args, **kwargs)
            self._last_poll_result = res
            return res
        finally:
            self.lock.release()

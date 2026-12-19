"""Second récepteur (SDR) en option : une deuxième fréquence reçue en même temps que le poste (2.30.0).

Audit du 19/12/2026 : la nuit, une seule fréquence du DWD est écoutée et la carte de 3 855 kHz sort à 57 % de
pixels fiables ; la fusion des copies (2.27.0) ne joue qu'entre rediffusions, à plusieurs heures d'écart. Un
second récepteur, réglé sur une fréquence sœur (même carte, même instant), donne une deuxième copie de chaque
carte, fusionnée avec celle du poste à la fin de la carte. Il peut aussi faire la veille APRS en VHF en
continu, sans jamais déplacer le poste.

Ce qu'il faut (Réglages › Radio › « Second récepteur (SDR) ») :

* un récepteur SDR qui couvre la bande voulue : HF (2 à 14 MHz) pour une fréquence sœur — RTL-SDR v3 en
  échantillonnage direct, Airspy HF+, SDRplay RSP… — ou VHF (144,800 MHz) pour l'APRS ; avec son antenne ;
* son logiciel (SDR++, SDR#, GQRX…) en USB, bande passante 2,8 kHz pour le WEFAX (FM 12 kHz pour l'APRS), sa
  sortie audio envoyée vers un câble audio virtuel (VB-CABLE sous Windows) : ce câble est l'entrée audio du
  second récepteur choisie ici ;
* en option, la commande de fréquence par le protocole rigctl (SDR++ : module « Rigctl Server », port 4532 ;
  GQRX : Outils › Remote control, port 7356) : la station règle alors elle-même la fréquence sœur ou l'APRS.
  Sans commande, l'opérateur règle le SDR à la main et indique la fréquence choisie.

Aucune commande n'est envoyée au poste principal ; le protocole rigctl ne sert qu'à régler fréquence et mode du
SDR (commandes « F » et « M », jamais « T » d'émission).
"""

from __future__ import annotations

from wefax_station.core.errors import note_swallowed
import json
import socket
import threading
import time
from pathlib import Path

import numpy as np

ROLES = {"soeur": "fréquence sœur WEFAX (deuxième copie de chaque carte)", "aprs": "veille APRS en VHF continue"}
CAPTURE_FS = 12000
MAX_CAPTURE_S = 30 * 60
PHASING_LINES = 60
PRE_ROLL_S = 90  # audio gardé avant le début du tracé : START et phasage de la copie SDR
DEFAULTS = {"active": False, "role": "soeur", "audio": "", "controle": "aucun", "hote": "127.0.0.1", "port": 4532,
            "freq_manuelle_khz": 0.0, "decalage_hz": 0, "aprs_freq_mhz": 144.800}


# ------------------------------------------------------------------ commande rigctl (réseau)
class RigctlClient:
    """Client minimal du protocole rigctl de Hamlib (rigctld, SDR++, GQRX) : fréquence et mode seulement."""

    FORBIDDEN = ("T", "\\set_ptt", "set_ptt", "\\send_morse", "b")  # émission, PTT, manipulateur

    def __init__(self, host="127.0.0.1", port=4532, timeout=1.5):
        self.host, self.port, self.timeout = str(host), int(port), float(timeout)

    def _cmd(self, line):
        word = line.split()[0] if line.split() else ""
        if word in self.FORBIDDEN:
            raise PermissionError(f"commande refusée : {word}")
        with socket.create_connection((self.host, self.port), timeout=self.timeout) as s:
            s.sendall((line.strip() + "\n").encode("ascii"))
            s.settimeout(self.timeout)
            data = b""
            t_end = time.monotonic() + self.timeout
            while time.monotonic() < t_end:
                try:
                    chunk = s.recv(256)
                except socket.timeout:
                    break
                if not chunk:
                    break
                data += chunk
                if data.endswith(b"\n"):
                    break
        return data.decode("ascii", errors="replace").strip()

    def set_freq(self, hz):
        rep = self._cmd(f"F {int(round(hz))}")
        return rep.startswith("RPRT 0") or rep == ""

    def get_freq(self):
        rep = self._cmd("f")
        try:
            return int(float(rep.split()[0]))
        except (IndexError, ValueError):
            return None

    def set_mode(self, mode, passband_hz):
        rep = self._cmd(f"M {mode} {int(passband_hz)}")
        return rep.startswith("RPRT 0") or rep == ""


# ------------------------------------------------------------------ configuration
class SecondReceiver:
    def __init__(self, path=None):
        self.path = Path(path) if path else None
        self.cfg = dict(DEFAULTS)
        self.load()
        self.tuned_khz = None
        self.last_error = ""
        self._stream = None
        self._lock = threading.Lock()
        self._chunks = []
        self._ring = []
        self._ring_n = 0
        self._capturing = False
        self._capture_n = 0
        self._dev_fs = None
        self._zi = None
        self._sos = None
        self.on_block = None  # rappel (bloc mono à CAPTURE_FS) pour le rôle APRS
        self.level_rms = 0.0

    def load(self):
        try:
            if self.path and self.path.is_file():
                self.cfg.update(json.loads(self.path.read_text(encoding="utf-8")))
        except (OSError, ValueError):
            pass

    def save(self):
        if self.path is None:
            return
        from wefax_station.storage.atomic import atomic_json

        atomic_json(self.path, self.cfg)

    def configure(self, **kw):
        for k, v in kw.items():
            if k in DEFAULTS:
                self.cfg[k] = v
        if self.cfg["role"] not in ROLES:
            raise ValueError("rôle inconnu")
        self.save()

    @property
    def active(self):
        return bool(self.cfg.get("active")) and bool(self.cfg.get("audio"))

    def rig(self):
        if self.cfg.get("controle") != "rigctl":
            return None
        return RigctlClient(self.cfg.get("hote", "127.0.0.1"), int(self.cfg.get("port", 4532)))

    # ------------------------------------------------------------------ réglage du SDR
    def tune_khz(self, carrier_khz, mode="USB"):
        """Règle le SDR (rigctl) sur une porteuse WEFAX (accord USB à −1,9 kHz) ou en FM. Renvoie le kHz réglé,
        ou None sans commande (fréquence manuelle) ou en cas d'échec (last_error)."""
        rig = self.rig()
        if rig is None:
            f = float(self.cfg.get("freq_manuelle_khz") or 0.0)
            self.tuned_khz = f or None
            return self.tuned_khz
        try:
            if mode == "USB":
                dial_hz = carrier_khz * 1000.0 - 1900.0 + float(self.cfg.get("decalage_hz") or 0)
                rig.set_mode("USB", 2800)
            else:
                dial_hz = carrier_khz * 1000.0
                rig.set_mode("FM", 12000)
            rig.set_freq(dial_hz)
            self.tuned_khz = float(carrier_khz)
            self.last_error = ""
            return self.tuned_khz
        except (OSError, PermissionError) as exc:
            self.last_error = f"commande rigctl {self.cfg.get('hote')}:{self.cfg.get('port')} : {exc}"
            return None

    # ------------------------------------------------------------------ audio
    def open_audio(self):
        """Ouvre l'entrée audio du SDR (câble virtuel). Renvoie (réussi, message)."""
        from wefax_station.deps import HAS_AUDIO, sd

        if not HAS_AUDIO:
            return False, "audio indisponible (PortAudio)"
        if self._stream is not None:
            return True, "déjà ouverte"
        name = str(self.cfg.get("audio") or "")
        try:
            idx = next(i for i, d in enumerate(sd.query_devices())
                       if d.get("max_input_channels", 0) > 0 and name and name in d.get("name", ""))
        except StopIteration:
            return False, f"entrée audio « {name} » introuvable"
        try:
            info = sd.query_devices(idx)
            fs = int(info.get("default_samplerate") or 48000)
            from scipy import signal as sp_signal

            self._dev_fs = fs
            self._sos = sp_signal.butter(6, min(0.45 * CAPTURE_FS, 0.45 * fs), fs=fs, output="sos")
            self._zi = np.zeros((self._sos.shape[0], 2))
            self._stream = sd.InputStream(device=idx, channels=1, samplerate=fs, blocksize=4096, callback=self._cb)
            self._stream.start()
        except Exception as exc:
            self._stream = None
            return False, f"ouverture de « {name} » impossible : {exc}"
        return True, f"entrée « {name} » ouverte à {fs} Hz"

    def close_audio(self):
        s, self._stream = self._stream, None
        if s is not None:
            try:
                s.stop()
                s.close()
            except Exception as _exc:
                note_swallowed("radio.second_rx:200", _exc)

    def _cb(self, indata, frames, _time, _status):
        from scipy import signal as sp_signal

        x = np.asarray(indata[:, 0], dtype=np.float64)
        y, self._zi = sp_signal.sosfilt(self._sos, x, zi=self._zi)
        step = max(1, int(round(self._dev_fs / CAPTURE_FS)))
        y = y[::step].astype(np.float32)
        self.level_rms = float(np.sqrt(np.mean(y * y))) if len(y) else 0.0
        with self._lock:
            if self._capturing and self._capture_n < MAX_CAPTURE_S * CAPTURE_FS:
                self._chunks.append(y)
                self._capture_n += len(y)
            self._ring.append(y)
            self._ring_n += len(y)
            while self._ring and self._ring_n - len(self._ring[0]) >= PRE_ROLL_S * CAPTURE_FS:
                self._ring_n -= len(self._ring.pop(0))
        cb = self.on_block
        if cb is not None:
            try:
                cb(y)
            except Exception as _exc:
                note_swallowed("radio.second_rx:223", _exc)

    def effective_fs(self):
        step = max(1, int(round((self._dev_fs or CAPTURE_FS) / CAPTURE_FS)))
        return (self._dev_fs or CAPTURE_FS) / step

    def start_capture(self, pre_roll=True):
        """Début d'une copie ; les PRE_ROLL_S dernières secondes (START, phasage) sont reprises."""
        with self._lock:
            self._chunks = list(self._ring) if pre_roll else []
            self._capture_n = sum(len(c) for c in self._chunks)
            self._capturing = True

    def stop_capture(self):
        with self._lock:
            self._capturing = False
            chunks, self._chunks = self._chunks, []
            self._capture_n = 0
        return (np.concatenate(chunks) if chunks else np.zeros(0, np.float32)), self.effective_fs()

    @property
    def capturing(self):
        return self._capturing


def decode_wefax(x, fs, shift=800.0):
    """Audio d'une carte -> (image décodée, confiance 0-255) avec le démodulateur de la station (hors ligne)."""
    from wefax_station.dsp.wefax_demod import WefaxStreamDemodulator

    d = WefaxStreamDemodulator(fs)
    rows, confs, flags = [], [], []
    pos, rem = 0, 0.0
    x = np.asarray(x, dtype=np.float64)
    while True:
        spl = d.samples_per_line()
        n = int(spl + rem)
        rem = spl + rem - n
        if pos + n > len(x):
            break
        r, flag, c, _obs = d.process_line(x[pos:pos + n], shift=shift)
        pos += n
        rows.append(r)
        flags.append(flag)
        confs.append((np.clip(c, 0, 1) * 255).astype(np.uint8))
    if not rows:
        return None, None
    # tracé utile : après le START et les 30 s de phasage normalisées par l'OMM (60 lignes à 120 lignes/min) ;
    # sans START reconnu, dès le début ; jusqu'au STOP
    starts = [i for i, f in enumerate(flags[: 4 * 120]) if f == "START_576"]
    first = min(len(flags), starts[-1] + 1 + PHASING_LINES) if starts else 0
    last = next((i for i in range(first, len(flags)) if flags[i] == "STOP"), len(flags))
    if last - first < 60:
        return None, None
    return np.array(rows[first:last], dtype=np.uint8), np.array(confs[first:last], dtype=np.uint8)

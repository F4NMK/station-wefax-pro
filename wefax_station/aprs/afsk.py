"""Démodulateur AFSK 1 200 Bd (Bell 202 : 1 200 Hz / 2 200 Hz), celui de l'APRS sur 144,800 MHz.

* Deux filtres adaptés (transposition en bande de base, moyenne glissante sur un bit), comme pour le RTTY.
* Décision sur le rapport (M - g·S) / (M + g·S), indépendant du niveau d'entrée. La désaccentuation du
  récepteur FM affaiblit le 2 200 Hz de plusieurs dB : d'où les poids g du 2 200 Hz essayés en parallèle.
* Horloge bit retrouvée sur les passages par zéro de la décision (boucle à verrouillage numérique).
* Trois décisions en parallèle (poids du 2 200 Hz : ×1, ×1,6, ×0,6), comme les décodeurs APRS courants ; une
  trame n'est retenue qu'une fois, et seulement si son CRC est bon (module ax25).
"""

import numpy as np
from scipy import signal as sp_signal

from wefax_station.aprs.ax25 import HdlcDeframer

BAUD = 1200.0
MARK_HZ = 1200.0
SPACE_HZ = 2200.0


class _Slicer:
    """Décision + horloge pour un poids donné du 2 200 Hz."""

    PLL_GAIN = 0.12

    def __init__(self, space_gain, sps):
        self.space_gain = float(space_gain)
        self.sps = float(sps)
        self.t = self.sps / 2.0  # instant (en échantillons absolus) de la prochaine décision
        self.prev_d = 0.0
        self.last_cross = None
        self.adjusted = False
        self.deframer = HdlcDeframer()

    def run(self, d, base):
        """d : décision continue (échantillons base .. base+len(d)-1). Renvoie les trames valides."""
        n = len(d)
        # passages par zéro (position fractionnaire absolue)
        ext = np.concatenate([[self.prev_d], d])
        idx = np.flatnonzero(np.signbit(ext[:-1]) != np.signbit(ext[1:]))
        crosses = base - 1 + idx + ext[idx] / (ext[idx] - ext[idx + 1] + 1e-30)
        self.prev_d = float(d[-1]) if n else self.prev_d
        bits = []
        k = 0
        while True:
            # dernier passage par zéro avant l'instant de décision : idéalement une demi-période avant
            while k < len(crosses) and crosses[k] <= self.t:
                self.last_cross = crosses[k]
                k += 1
            if not self.adjusted and self.last_cross is not None and self.t - self.last_cross < self.sps:
                err = (self.last_cross + self.sps / 2.0) - self.t
                self.t += self.PLL_GAIN * err
                self.adjusted = True  # une seule correction par bit, même s'il est à cheval sur deux blocs
            i = int(round(self.t)) - base
            if i > n - 1:  # la décision tombe dans le bloc suivant : on l'y prendra
                break
            bits.append(1 if d[max(0, i)] > 0 else 0)
            self.t += self.sps
            self.adjusted = False
        return self.deframer.push_bits(bits)


class AfskDemodulator:
    SPACE_GAINS = (1.0, 1.6, 0.6)

    def __init__(self, fs):
        self.fs = int(fs)
        self.sps = self.fs / BAUD
        self.L = max(2, int(round(self.sps)))
        self.reset()

    def reset(self):
        self.n = 0
        self.ph_m = self.ph_s = 0.0
        self.tail_m = np.zeros(self.L - 1, dtype=np.complex128)
        self.tail_s = np.zeros(self.L - 1, dtype=np.complex128)
        self.sos = sp_signal.butter(4, [900.0, min(2600.0, 0.45 * self.fs)], btype="band", fs=self.fs, output="sos")
        self.zi_bp = np.zeros((self.sos.shape[0], 2))
        self.slicers = [_Slicer(g, self.sps) for g in self.SPACE_GAINS]
        self.seen = {}  # trame -> instant (s) : une même trame vue par plusieurs décisions n'est rendue qu'une fois

    def _boxcar(self, v, tail):
        ext = np.concatenate([tail, v])
        cs = np.concatenate([[0.0 + 0.0j], np.cumsum(ext)])
        return (cs[len(tail) + 1:] - cs[: len(v)]) / self.L, ext[-(self.L - 1):]

    def process(self, x):
        """Bloc audio (n'importe quelle longueur) -> liste de trames APRS valides (dict, voir ax25.parse_frame)."""
        x = np.asarray(x, dtype=np.float64)
        if x.ndim != 1 or len(x) == 0 or not np.isfinite(x).all():
            return []
        x, self.zi_bp = sp_signal.sosfilt(self.sos, x, zi=self.zi_bp)
        n = len(x)
        k = np.arange(n, dtype=np.float64)
        wm, ws = 2 * np.pi * MARK_HZ / self.fs, 2 * np.pi * SPACE_HZ / self.fs
        zm, self.tail_m = self._boxcar(x * np.exp(-1j * (self.ph_m + wm * k)), self.tail_m)
        zs, self.tail_s = self._boxcar(x * np.exp(-1j * (self.ph_s + ws * k)), self.tail_s)
        self.ph_m = (self.ph_m + wm * n) % (2 * np.pi)
        self.ph_s = (self.ph_s + ws * n) % (2 * np.pi)
        m, s = np.abs(zm), np.abs(zs)
        base = self.n
        self.n += n
        now = self.n / self.fs
        out = []
        for sl in self.slicers:
            gs = sl.space_gain * s
            for fr in sl.run((m - gs) / (m + gs + 1e-12), base):
                key = (fr["source"], fr["destination"], fr["info"])
                if now - self.seen.get(key, -1e9) > 5.0:
                    self.seen[key] = now
                    out.append(fr)
        if len(self.seen) > 500:
            self.seen = {k: t for k, t in self.seen.items() if now - t < 60.0}
        return out

    @property
    def frames_ok(self):
        return max(sl.deframer.frames_ok for sl in self.slicers)

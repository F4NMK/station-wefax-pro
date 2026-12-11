"""Densité spectrale de puissance (méthode de Welch) rapide, identique à scipy.signal.welch par défaut.

2.24.0 — le spectre BF est calculé environ dix fois par seconde dans le fil de l'interface. scipy.signal.welch
reconstruit sa fenêtre et refait de nombreux contrôles à chaque appel : 12,7 ms par appel mesurés (75 % du
calcul du fil de l'interface pendant une réception). Ici : fenêtre de Hann gardée en mémoire, segments par vue
(sans copie), une seule FFT réelle sur tous les segments. Mêmes paramètres que scipy par défaut : fenêtre de
Hann périodique, recouvrement de moitié, moyenne retirée par segment, échelle « density », spectre d'un côté,
moyenne des segments. Écart à scipy < 1e-9 en relatif (vérifié par l'autotest).
"""

from functools import lru_cache

import numpy as np


@lru_cache(maxsize=16)
def _hann(n):
    w = 0.5 - 0.5 * np.cos(2.0 * np.pi * np.arange(n) / n)  # Hann périodique (scipy.signal.get_window)
    return w, float(np.sum(w * w))


@lru_cache(maxsize=16)
def _freqs(n, fs):
    return np.fft.rfftfreq(n, 1.0 / fs)


def welch_psd(x, fs, nperseg=256):
    """(fréquences, densité) comme scipy.signal.welch(x, fs, nperseg=nperseg) avec ses réglages par défaut."""
    x = np.asarray(x, dtype=np.float64)
    n = len(x)
    nperseg = int(min(nperseg, n))
    if nperseg < 2:
        return np.zeros(1), np.zeros(1)
    step = nperseg - nperseg // 2
    nseg = 1 + (n - nperseg) // step
    segs = np.lib.stride_tricks.as_strided(x, shape=(nseg, nperseg), strides=(x.strides[0] * step, x.strides[0]),
                                           writeable=False)
    win, s2 = _hann(nperseg)
    seg = segs - segs.mean(axis=1, keepdims=True)
    spec = np.fft.rfft(seg * win, axis=1)
    p = (spec.real * spec.real + spec.imag * spec.imag).mean(axis=0) / (fs * s2)
    if nperseg % 2:
        p[1:] *= 2.0
    else:
        p[1:-1] *= 2.0
    return _freqs(nperseg, float(fs)), p

"""(2.52.0) Pondération du son par le bruit instantané, mesuré HORS des deux tonalités (salves du secteur, clics, orages).

Filtre adapté optimal en bruit non stationnaire : chaque instant pèse l'inverse de la puissance de bruit de cet instant. Le bruit est
pris dans la bande audio en dehors des tonalités (± 1,2 shift + 4 débits) : le signal lui-même ne déclenche rien. Sans salve,
le poids vaut 1. À placer dans FSKDemodulator.process, avant la transposition en bande de base.
"""
import numpy as np
from scipy import signal as sg


class BurstWeight:
    LISSAGE_S = 0.0015
    SEUIL = 2.5  # bruit instantané / bruit médian à partir duquel le poids baisse

    def __init__(self, fs, baud, shift_hz, center_hz):
        self.fs = fs
        n = int(0.004 * fs) | 1
        demi = 0.5 * shift_hz + 4.0 * baud
        haut = min(0.45 * fs, 3300.0)
        lo, hi = max(350.0, center_hz - demi), min(haut - 200.0, center_hz + demi)
        self.h = sg.firwin(n, [250.0, lo, hi, haut], pass_zero=False, fs=fs) if lo > 400.0 else sg.firwin(n, [hi, haut], pass_zero=False, fs=fs)
        self.k = np.hanning(max(3, int(self.LISSAGE_S * fs)) + 2)[1:-1]
        self.k /= self.k.sum()
        self.retard = (len(self.h) - 1) // 2 + (len(self.k) - 1) // 2
        self.reset()

    def reset(self):
        self.zh = np.zeros(len(self.h) - 1)
        self.zk = np.zeros(len(self.k) - 1)
        self.file = np.zeros(self.retard)  # le son est retardé d'autant que la mesure du bruit (3 ms)
        self.med = None

    def process(self, x):
        r, self.zh = sg.lfilter(self.h, 1.0, x, zi=self.zh)
        p, self.zk = sg.lfilter(self.k, 1.0, r * r, zi=self.zk)
        m = float(np.median(p)) + 1e-30
        self.med = m if self.med is None else self.med + 0.2 * (m - self.med)
        y = np.concatenate([self.file, x])
        self.file = y[len(x):]
        return y[: len(x)] / np.maximum(1.0, p / (self.SEUIL * self.med))

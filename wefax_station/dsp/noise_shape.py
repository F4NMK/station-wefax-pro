"""Pente du son du poste : la mesure de S/N doit valoir pour n'importe quelle station (2.47.0).

Le S/N affiché compare le signal, vers 1 900 Hz, au bruit relevé plus bas, vers 950 Hz. C'est juste si le poste rend
toutes les notes à la même force. Ce n'est pas le cas partout : prise casque, prise arrière avec désaccentuation, câble
long, haut-parleur et micro. Avec un son qui baisse de 6 dB par octave, le même signal paraît 5,7 dB plus faible (médiane
de 19 vrais enregistrements de F4NMK, filtrés par calcul) : tous les réglages exprimés en S/N sont alors faussés.

Ici, le bruit est relevé des deux côtés du signal, 700-1 200 et 2 600-2 900 Hz. Un filtre de réception trop étroit fait
aussi baisser le haut, mais pas la pente du bas : les deux mesures ensemble les distinguent. Sur l'IC-705 de F4NMK :
0,3 dB d'écart, donc aucune correction, et rien ne change. Un son qui monte n'est pas corrigé : un signal très fort, qui
déborde de part et d'autre, donne la même mesure.
"""

from collections import deque

import numpy as np

SPAN_OCT = float(np.log2(2750.0 / 950.0))
MIN_OBS = 20
EVERY_S = 5.0
FLAT_DB = 3.0  # écart haut − bas sous lequel le son est dit plat
MAX_TILT = 9.0


def measure(freqs, psd_db):
    """(pente sous le signal en dB par octave, bruit du haut − bruit du bas en dB) ou None."""
    f, d = np.asarray(freqs), np.asarray(psd_db)
    edges = 700.0 * 2.0 ** (np.arange(6) / 6.0)
    x, y = [], []
    for a, b in zip(edges, edges[1:]):
        k = (f >= a) & (f < b)
        if k.sum() < 3:
            return None
        x.append(np.log2(np.sqrt(a * b) / 950.0))
        y.append(float(np.median(d[k])))  # médiane : un sifflement n'y pèse pas
    hi = (f >= 2600.0) & (f <= 2900.0)
    if hi.sum() < 3:
        return None
    slope, low = np.polyfit(x, y, 1)
    return float(slope), float(np.median(d[hi]) - low)


class NoiseShape:
    def __init__(self):
        self.obs = deque(maxlen=200)
        self._last = -1e9

    def feed(self, freqs, psd_db, now):
        if now - self._last < EVERY_S:
            return
        self._last = now
        m = measure(freqs, psd_db)
        if m is not None and np.isfinite(m).all():
            self.obs.append(m)

    def tilt(self):
        """Pente du son en dB par octave, négative ou nulle ; 0 : son plat, mesure trop courte ou simple filtre étroit."""
        if len(self.obs) < MIN_OBS:
            return 0.0
        slope, gap = np.median(np.array(self.obs), axis=0)
        return max(-MAX_TILT, float(gap) / SPAN_OCT) if gap <= -FLAT_DB and slope < 0.0 else 0.0

    def correction_db(self):
        """À ajouter au S/N : le bruit relevé vers 950 Hz est ramené à ce qu'il vaut vers 1 900 Hz, une octave plus haut."""
        return -self.tilt()


SHAPE = NoiseShape()  # une seule carte son à la fois : même mesure pour l'affichage, les scans et les comparaisons

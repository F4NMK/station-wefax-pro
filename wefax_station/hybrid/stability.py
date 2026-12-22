"""Test de fading (2.34.0) : « part utile » d'une fréquence et estimation de la carte à venir.

Demande de F4NMK du 22/12/2026 : à 06:46 UTC, deux écoutes de 12 s ont gardé DDH3 (3 855 kHz, +9 dB) contre DDK3
(7 880 kHz, +4 dB) ; six minutes plus tard, DDK3 portait à +31 dB et DDH3 était rayé par le fading.

Mesures faites sur ses journaux (86 cartes du 19 au 22/12) :
* la part utile — moyenne de SNR/20 borné entre 0 et 1 — suit les pixels fiables de la carte (corrélation de rang
  0,88 ; pixels fiables ≈ 45 + 43 × part utile, à ± 5 points) ;
* deux mesures prises à 30 s d'écart sont déjà indépendantes (autocorrélation 0,06) : une seule écoute, même de 12 s,
  ne vaut donc qu'UNE mesure et se trompe de ± 31 points sur la carte entière ; trois mesures espacées, ± 20 ; six, ± 16.

D'où la règle : plusieurs passages courts, alternés entre les fréquences, et la mémoire des dernières minutes. Chaque
tranche de 20 s compte pour une mesure ; les tranches anciennes comptent moins ; peu de mesures = estimation ramenée
vers la moyenne, pour ne pas changer de fréquence sur un coup de chance.
"""

import time
from collections import deque

FULL_DB = 20.0  # SNR à partir duquel une ligne ne gagne plus rien
LOW_DB = 5.0  # en dessous : ligne dans un creux
BLOCK_S = 20.0
HALF_LIFE_S = 480.0  # une tranche vieille de 8 min compte moitié moins
BLOCK_SD = 0.27  # dispersion d'une tranche autour de la carte entière
PRIOR_MEAN = 0.5
PRIOR_SD = 0.26  # dispersion des cartes entre elles
MIN_GAIN = 0.04  # entre deux cartes, on change de fréquence pour 4 points de mieux…
MIN_GAIN_DRAWING = 0.08  # … pendant une carte, pour 8
SILENT = 0.12  # part utile sous laquelle rien n'est exploitable


def useful_share(values):
    """Part utile (0 à 1) d'une suite de SNR en dB."""
    v = [min(1.0, max(0.0, float(x) / FULL_DB)) for x in values]
    return sum(v) / len(v) if v else 0.0


def low_share(values, low_db=LOW_DB):
    v = [float(x) for x in values]
    return sum(1 for x in v if x < low_db) / len(v) if v else 0.0


def estimate(samples, now):
    """Estimation de la part utile de la prochaine carte d'après [(instant, SNR)] : (moyenne ramenée, tranches)."""
    blocks = {}
    for t, db in samples:
        blocks.setdefault(int(float(t) // BLOCK_S), []).append(float(db))
    prec, acc = 1.0 / PRIOR_SD ** 2, PRIOR_MEAN / PRIOR_SD ** 2
    for b, vals in blocks.items():
        age = max(0.0, float(now) - (b + 0.5) * BLOCK_S)
        w = 0.5 ** (age / HALF_LIFE_S) / BLOCK_SD ** 2
        prec += w
        acc += w * useful_share(vals)
    return acc / prec, len(blocks)


def expected_reliable_pct(share):
    """Pixels fiables attendus pour une part utile (droite ajustée sur 86 cartes, ± 5 points)."""
    return max(0.0, min(100.0, 45.0 + 43.0 * float(share)))


class StabilityBook:
    """Mesures de SNR des dernières minutes, par station (même formule de SNR pour toutes)."""

    KEEP_S = 1500.0

    def __init__(self):
        self.obs = {}

    def add(self, sid, db, now=None):
        if not sid:
            return
        now = time.monotonic() if now is None else float(now)
        q = self.obs.setdefault(sid, deque())
        q.append((now, float(db)))
        while q and now - q[0][0] > self.KEEP_S:
            q.popleft()

    def recent(self, sid, now=None, window_s=None):
        now = time.monotonic() if now is None else float(now)
        w = self.KEEP_S if window_s is None else float(window_s)
        return [(t, v) for t, v in self.obs.get(sid, ()) if now - t <= w]

    def estimate(self, sid, now=None):
        now = time.monotonic() if now is None else float(now)
        return estimate(self.recent(sid, now), now)

    def summary(self, sid, now=None, window_s=300.0):
        """{share, low, seconds, n} sur la fenêtre, ou None s'il y a moins de 6 mesures."""
        rec = self.recent(sid, now, window_s)
        if len(rec) < 6:
            return None
        vals = [v for _t, v in rec]
        return {"share": useful_share(vals), "low": low_share(vals), "seconds": rec[-1][0] - rec[0][0], "n": len(vals)}

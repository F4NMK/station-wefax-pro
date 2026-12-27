"""Décodage RTTY (ITA2) par séquence complète (2.40.0).

Le décodeur asynchrone (ita2_async) attend un front de départ, lit cinq bits, vérifie l'arrêt : un parasite sur un
départ coûte le caractère et souvent les suivants. Ici, toutes les suites possibles « repos, caractère, caractère… »
sont comparées sur quelques secondes et la plus vraisemblable est retenue (programmation dynamique) :

1. vraisemblance « mark / space » à chaque instant, d'après le niveau des deux voies (détection non cohérente :
   ln I0). Le niveau de chaque tonalité et le bruit sont estimés avec ce qui PRÉCÈDE et ce qui SUIT, sur deux durées
   (7 et 15 bits) dont les vraisemblances sont mélangées : fading lent et fading sélectif sont suivis sans retard ;
2. un caractère vaut un départ (space), cinq bits, un arrêt (mark) ; le repos vaut mark ;
3. seuls les caractères vieux de LAG_S sont rendus : le texte arrive environ 1 s plus tard qu'avant.

Banc (canal Watterson, AGC FAST simulée, 6 tirages, erreurs de caractère avant → après, y compris les quelques
caractères parasites que l'ancien décodeur écrivait en fin d'émission, soit 3,7 points) : −6 dB 12,3 → 0,3 % ; fading
moyen à 0 dB 12,0 → 1,7 % ; fading fort à 6 dB 8,2 → 1,5 % ; flutter 26 → 18 % ; signal propre 3,7 → 0,1 %.
Simulation seulement : rien n'est encore mesuré sur un vrai bulletin.
"""

import numpy as np
from scipy.signal import fftconvolve

from wefax_station.rtty.codes import ITA2_FIGS, ITA2_LTRS
from wefax_station.rtty.fsk import SPS

WINDOWS_BITS = (7.0, 15.0)
NOISE_BITS = 40.0
CLIP = 12.0
ITERATIONS = 3
STOP_BITS = 1.2  # durée d'arrêt exigée ; le reste (1,5 bit au DWD) est du repos : absorbe l'écart des horloges
CONF_FULL = 4.0  # vraisemblance du bit le plus faible à partir de laquelle un caractère est sûr


def _ln_i0(x):
    small = np.minimum(x, 4.0)
    big = np.maximum(x, 4.0)
    return np.where(x < 4.0, np.log(np.i0(small)), big - 0.5 * np.log(2 * np.pi * big) + np.log1p(1.0 / (8.0 * big)))


def _smooth(x, bits, _cache={}):
    n = int(bits * SPS)
    k = _cache.get(n)
    if k is None:
        k = np.hanning(2 * n + 3)[1:-1]
        k = _cache[n] = k / k.sum()
    h = len(k) // 2
    return fftconvolve(np.pad(x, (h, h), mode="reflect" if len(x) > h else "edge"), k, mode="valid")


def _ln_faded(x2, power, noise):
    """Tonalité au niveau inconnu (Rayleigh) de puissance moyenne `power` : son absence prouve moins."""
    d = noise + power
    return x2 * (1.0 / noise - 1.0 / d) - np.log(d / noise)


def mark_likelihood(m, s, fast=False):
    """Logarithme du rapport de vraisemblance mark / space, échantillon par échantillon (borné à ± CLIP).

    fast : fading plus rapide que quelques bits (flutter) : le niveau ne peut plus être suivi, une troisième hypothèse
    « niveau inconnu » est ajoutée. Elle nuit en fading ordinaire (0,2 → 5 % d'erreurs), d'où ce choix explicite."""
    m, s = np.asarray(m, dtype=np.float64), np.asarray(s, dtype=np.float64)
    scale = float(np.mean(m + s)) + 1e-30
    m, s = m / scale, s / scale
    p = 1.0 / (1.0 + np.exp(-6.0 * (m - s) / (m + s + 1e-12)))
    m2, s2 = m * m, s * s
    out = np.zeros(len(m))
    for _ in range(ITERATIONS):
        q = 1.0 - p
        noise = _smooth(q * m2 + p * s2, NOISE_BITS) + 1e-9
        on_m, on_s = [], []
        for w in WINDOWS_BITS:
            pm = np.maximum(_smooth(p * m2, w) / (_smooth(p, w) + 0.02) - noise, 0.0)
            ps = np.maximum(_smooth(q * s2, w) / (_smooth(q, w) + 0.02) - noise, 0.0)
            on_m.append(_ln_i0(2.0 * np.sqrt(pm) * m / noise) - pm / noise)
            on_s.append(_ln_i0(2.0 * np.sqrt(ps) * s / noise) - ps / noise)
        if fast:  # pm, ps : niveaux sur la plus longue durée
            on_m.append(_ln_faded(m2, pm, noise))
            on_s.append(_ln_faded(s2, ps, noise))
        out = np.clip(np.logaddexp.reduce(on_m) - np.logaddexp.reduce(on_s), -CLIP, CLIP)
        p = 1.0 / (1.0 + np.exp(-out))
    return out


def best_sequence(ll, first=0):
    """Départs des caractères de la suite la plus vraisemblable à partir de `first` : (départs, bits,
    confiance, netteté départ + arrêt)."""
    n = len(ll)
    b = np.convolve(ll, np.ones(5) / 5.0, mode="same")
    pos = np.arange(first, n)
    if not len(pos):
        return [], np.zeros((5, 0)), np.zeros(0), np.zeros(0)

    def end_of_bit(i):  # le filtre adapté (moyenne d'un bit, causale) donne sa valeur à la fin du bit i
        k = pos + i * SPS + SPS - 1
        return np.where(k < n, b[np.minimum(k, n - 1)], 0.0)

    start, stop = end_of_bit(0), end_of_bit(6)
    bits = np.stack([end_of_bit(1 + i) for i in range(5)])
    score = (-start + np.abs(bits).sum(axis=0) + STOP_BITS * stop).tolist()
    rest = (end_of_bit(0) / SPS).tolist()
    d = int(round((6.0 + STOP_BITS) * SPS))
    size = len(pos)
    v = [-1e18] * (size + d + 1)
    v[0] = 0.0
    char = bytearray(size + d + 1)
    for t in range(size):
        here = v[t]
        x = here + rest[t]
        if x > v[t + 1]:
            v[t + 1], char[t + 1] = x, 0
        x = here + score[t]
        if x > v[t + d]:
            v[t + d], char[t + d] = x, 1
    t, starts = size, []
    while t > 0:
        if char[t] and t >= d:
            t -= d
            starts.append(t)
        else:
            t -= 1
    conf = np.minimum(np.abs(bits).min(axis=0), np.minimum(-start, stop))
    return starts[::-1], bits, conf, stop - start


class ITA2SequenceDecoder:
    CONTEXT_S = 2.0  # passé gardé pour l'estimation des niveaux
    LAG_S = 1.0  # futur exigé avant de rendre un caractère
    STEP_S = 0.25  # un calcul par quart de seconde de signal

    def __init__(self, baud=50.0):
        self.rate = SPS * float(baud)
        self.reset()

    def reset(self):
        self.m = np.zeros(0)
        self.s = np.zeros(0)
        self.offset = 0  # rang absolu du premier échantillon gardé
        self.base = 0  # rang absolu où reprend le décodage
        self.shift = "LTRS"
        self.last_run = 0

    @property
    def now(self):
        return self.offset + len(self.m)

    def feed(self, m, s, inverted=False, flush=False, fast=False):
        """m, s : enveloppes des deux voies. Renvoie [(caractère, confiance 0..1, rang absolu du départ), …]."""
        self.m = np.concatenate([self.m, m])
        self.s = np.concatenate([self.s, s])
        if not flush and self.now - self.last_run < self.STEP_S * self.rate:
            return []
        self.last_run = self.now
        limit = self.now - int((0.2 if flush else self.LAG_S) * self.rate)
        first = self.base - self.offset
        if limit <= self.base or len(self.m) < 20 * SPS:
            return []
        hi, lo = (self.s, self.m) if inverted else (self.m, self.s)
        starts, bits, conf, edges = best_sequence(mark_likelihood(hi, lo, fast), first)
        out, frame, resume = [], int(round((6.0 + STOP_BITS) * SPS)), None
        begin = self.base
        for a in starts:
            at = begin + a
            if at + frame > limit:
                resume = min(at, limit) if resume is None else resume
                break
            resume = at + frame
            if edges[a] <= 0.0:
                continue  # ni départ ni arrêt : pas un caractère
            code = sum(1 << i for i in range(5) if bits[i, a] > 0)
            tok = (ITA2_LTRS if self.shift == "LTRS" else ITA2_FIGS).get(code, "")
            if tok in ("<LTRS>", "<FIGS>"):
                self.shift = tok[1:-1]
            elif tok and tok != "\a":
                out.append((tok, float(np.clip(conf[a] / CONF_FULL, 0.0, 1.0)), at))
        self.base = max(begin, limit if resume is None else resume)  # repos : on avance jusqu'à la limite
        drop = max(0, self.base - int(self.CONTEXT_S * self.rate) - self.offset)
        self.m, self.s, self.offset = self.m[drop:], self.s[drop:], self.offset + drop
        return out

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

2.52.0 — deux défauts corrigés, vus sur les sons des 28 au 30/12/2026 :
1. ouverture de l'œil : la vraisemblance, bornée à ± CLIP, vaut autant au milieu d'un bit qu'à cheval sur deux bits quand le
   signal est fort. Un cadrage décalé de 3 bits (suite d'espaces lue « ------- ») ne coûtait donc presque rien. Elle est
   maintenant pondérée par |m - s| / (m + s), nul à cheval sur une transition ;
2. rythme : un télétype enchaîne ses caractères à pas constant (7,5 bits au DWD). Le pas est MESURÉ sur le texte en cours, jamais
   supposé ; tant qu'il n'est pas établi, ou s'il est irrégulier (frappe à la main), rien ne change. Une rupture de rythme
   reste possible mais doit être justifiée par le signal (coût RUPTURE).
"""

import numpy as np
from scipy.signal import fftconvolve

from wefax_station.rtty.codes import ITA2_FIGS, ITA2_LTRS
from wefax_station.rtty.fsk import SPS

WINDOWS_BITS = (7.0, 15.0)
NOISE_BITS = 40.0
CLIP = 12.0
ITERATIONS = 3
STOP_BITS = 0.95  # arrêt exigé : les émissions à 1 bit d'arrêt étaient illisibles avec 1,2 ; le reste de l'arrêt est du repos
JEU = 3  # écart toléré entre deux départs, en échantillons (1/16 de bit)
COUT_JEU = 0.6
RUPTURE = 10.0  # coût d'une rupture de rythme (échelle : 2 × log-vraisemblance)
FRAME = int(round((6.0 + STOP_BITS) * SPS))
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


def oeil(ll, m, s):
    """Vraisemblance pondérée par l'ouverture de l'œil."""
    return ll * np.abs(m - s) / (m + s + 1e-12)


def best_sequence(ll, first=0, pas=None, precedent=None):
    """Départs de la suite de caractères la plus vraisemblable : (départs relatifs à first, bits 5 × n, confiance, netteté).

    pas : période des caractères en échantillons (None : inconnue). precedent : départ du dernier caractère déjà rendu,
    relatif à first (négatif)."""
    n = len(ll) - first
    if n <= 0:
        return [], np.zeros((5, 0)), np.zeros(0), np.zeros(0)
    b = np.convolve(ll, np.ones(5) / 5.0, mode="same")
    b = np.concatenate([b[first:], np.zeros(7 * SPS)])
    end = [b[i * SPS + SPS - 1: i * SPS + SPS - 1 + n] for i in range(7)]
    start, stop = end[0], end[6]
    bits = np.stack(end[1:6])
    score = -start + np.abs(bits).sum(axis=0) + STOP_BITS * stop
    c = np.concatenate([[0.0], np.cumsum(start / SPS)])  # repos cumulé (mark = positif)
    size = n
    bad = -1e18
    f = np.full(size, bad)  # meilleur score d'un chemin finissant par le caractère parti en t (score compris)
    came = np.full(size, -1, dtype=np.int64)  # départ du caractère précédent, ou -1 - u : venu du repos
    rest = np.full(size + 1, bad)
    rest_from = np.full(size + 1, -1, dtype=np.int64)  # caractère d'où part le repos (-1 : début)
    p = int(round(pas)) if pas else None
    cost = RUPTURE if p else 0.0
    block = (min(FRAME, p - JEU) if p else FRAME) - 1
    r0, r0_from = 0.0, -1  # repos − cumul, valeur courante
    for a in range(0, size, block):
        z = min(size, a + block)
        t = np.arange(a, z)
        prev = t - FRAME
        cand = np.where(prev >= 0, f[np.maximum(prev, 0)], bad) - c[t]
        full = np.concatenate([[r0], cand])
        run = np.maximum.accumulate(full)
        idx = np.maximum.accumulate(np.where(full >= run, np.arange(len(full)), 0))
        src = np.where(idx[1:] == 0, r0_from, prev[np.maximum(idx[1:] - 1, 0)])
        rest[a:z] = run[1:] + c[t]
        rest_from[a:z] = src
        r0, r0_from = run[-1], src[-1]
        best = rest[a:z] - cost
        frm = -2 - src  # négatif : venu du repos
        if p:
            for d in range(-JEU, JEU + 1):
                q = t - p - d
                w = np.where(q >= 0, f[np.maximum(q, 0)], bad)
                if precedent is not None:
                    w = np.where(q == int(round(precedent)), 0.0, w)
                gap = np.clip(q + FRAME, 0, size)
                w = w + np.where(t > gap, c[t] - c[np.minimum(gap, t)], 0.0) - COUT_JEU * abs(d)
                m = w > best
                best = np.where(m, w, best)
                frm = np.where(m, np.maximum(q, -1), frm)
        f[a:z] = best + score[a:z]
        came[a:z] = frm
    # fin : repos ou dernier caractère entier
    prev = np.arange(max(0, size - FRAME), size)
    endc = f[prev]  # caractère en cours à la fin du tampon : ses bits absents valent 0
    k = int(np.argmax(endc))
    if endc[k] >= rest[size - 1]:
        t = int(prev[k])
    else:
        t = int(rest_from[size - 1])
    out = []
    while t >= 0:
        out.append(t)
        g = int(came[t])
        t = g if g >= -1 else -2 - g
    conf = np.minimum(np.abs(bits).min(axis=0), np.minimum(-start, stop))
    return out[::-1], bits, conf, stop - start


class Rythme:
    """Pas des caractères mesuré sur les derniers départs. None tant qu'il n'est pas net."""

    def __init__(self):
        self.ecarts = []

    def ajoute(self, ecart, sur):
        if sur and 6.9 * SPS <= ecart <= 8.6 * SPS:
            self.ecarts = (self.ecarts + [ecart])[-60:]

    @property
    def pas(self):
        e = np.asarray(self.ecarts, dtype=float)
        if len(e) < 15:
            return None
        med = np.median(e)
        near = np.abs(e - med) <= 2.0
        return float(np.mean(e[near])) if near.mean() >= 0.7 else None


class ITA2SequenceDecoder:
    CONTEXT_S = 2.0
    LAG_S = 1.0
    STEP_S = 0.25

    def __init__(self, baud=50.0):
        self.rate = SPS * float(baud)
        self.reset()

    def reset(self):
        self.m = np.zeros(0)
        self.s = np.zeros(0)
        self.offset = 0
        self.base = 0
        self.shift = "LTRS"
        self.last_run = 0
        self.rythme = Rythme()
        self.last_start = None
        self.trames = []  # (rang du départ, 5 vraisemblances) : matière de la seconde lecture (relecture.py)

    @property
    def now(self):
        return self.offset + len(self.m)

    def feed(self, m, s, inverted=False, flush=False, fast=False):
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
        brut = mark_likelihood(hi, lo, fast)
        ll = oeil(brut, hi, lo)
        moy = np.convolve(brut, np.ones(5) / 5.0, mode="same")  # bits rendus à la seconde lecture : vraisemblance non pondérée
        begin, pas = self.base, self.rythme.pas
        prev = self.last_start - begin if self.last_start is not None else None
        starts, bits, conf, edges = best_sequence(ll, first, pas, prev)
        out, resume = [], None

        def garde(a):
            k = np.minimum(first + a + (np.arange(1, 6) + 1) * SPS - 1, len(moy) - 1)
            self.trames.append((begin + a, moy[k].copy()))

        for a in starts:
            at = begin + a
            if at + FRAME > limit:
                resume = min(at, limit) if resume is None else resume
                break
            resume = at + FRAME
            if edges[a] <= 0.0:
                if pas and self.last_start is not None and abs(at - self.last_start - pas) <= JEU:
                    self.last_start = at  # caractère perdu dans un creux : le rythme continue
                    garde(a)
                continue
            if self.last_start is not None:
                self.rythme.ajoute(at - self.last_start, conf[a] > 1.0)
            self.last_start = at
            garde(a)
            code = sum(1 << i for i in range(5) if bits[i, a] > 0)
            tok = (ITA2_LTRS if self.shift == "LTRS" else ITA2_FIGS).get(code, "")
            if tok in ("<LTRS>", "<FIGS>"):
                self.shift = tok[1:-1]
            elif tok and tok != "\a":
                out.append((tok, float(np.clip(conf[a] / CONF_FULL, 0.0, 1.0)), at))
        self.base = max(begin, limit if resume is None else resume)
        drop = max(0, self.base - int(self.CONTEXT_S * self.rate) - self.offset)
        self.m, self.s, self.offset = self.m[drop:], self.s[drop:], self.offset + drop
        return out

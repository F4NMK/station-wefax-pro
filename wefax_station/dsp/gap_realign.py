"""Suite d'une carte remise à sa place après une perte de son (2.45.0).

Quand la carte son perd du son (≈ 3 s à chaque fois chez F4NMK), la station insère autant de silence (dsp/audio_gap.py). La
durée perdue était sous-estimée de 26 à 54 ms : la suite de la carte sautait de 95 à 195 colonnes vers la gauche. Cinq cartes
des 25 au 28/12/2026. Le détecteur de saut (dsp/line_jump.py) ne les voyait pas : il compare des lignes voisines, or six
lignes vides les séparent, et il ignore le début de la carte.

Ici, à la fin de la carte, chaque trou est retrouvé sur l'image de confiance (lignes à zéro) et le décalage est mesuré :
1. par le dessin lui-même, de part et d'autre du trou, quand il se ressemble assez ;
2. sinon par la marge blanche, dont le centre doit retomber au même endroit qu'avant le trou (ou à sa place habituelle sur
   les cartes du DWD : colonne 15 environ ; de −29 à +126 sur 45 cartes bien calées).
Sans mesure nette, rien n'est touché.
"""

from __future__ import annotations

import cv2
import numpy as np

from wefax_station.dsp.line_jump import _hp, _xcorr

MIN_GAP_ROWS = 4  # une ligne vide isolée (commutation du poste) n'est pas une perte de son
MAX_LAG = 280
MIN_SHIFT = 20
DWD_MARGIN_CENTER = 15


def silent_rows(conf, min_rows=MIN_GAP_ROWS):
    """[(première, dernière + 1)] : suites de lignes sans aucun signal (silence inséré)."""
    c = np.asarray(conf)
    if c.ndim != 2 or not len(c):
        return []
    m = (c.mean(axis=1) < (3.0 if c.max() > 1.5 else 0.012)).astype(int)
    d = np.flatnonzero(np.diff(np.r_[0, m, 0]))
    return [(int(a), int(b)) for a, b in zip(d[::2], d[1::2]) if b - a >= min_rows]


def margin_band(img, block=40, need=0.8, min_width=60):
    """(centre de la marge blanche de −w/2 à w/2, largeur), ou None. Seuls les blocs les plus calmes votent ; dans chacun,
    l'encre d'une colonne est comparée au fond du bloc : une carte bruitée garde une marge mesurable."""
    a = np.asarray(img)
    if a.ndim != 2 or len(a) < 6 * block:
        return None
    b = (cv2.medianBlur(np.clip(a, 0, 255).astype(np.uint8), 5) < 128).astype(np.float32)
    h, w = b.shape
    votes, floor = [], []
    for r in range(0, h - block + 1, block):
        s = b[r : r + block]
        if not 0.002 <= float(s.mean()) <= 0.4:
            continue
        col = s.mean(axis=0)
        sm = np.convolve(np.r_[col[-10:], col, col[:10]], np.ones(21) / 21.0, "valid")
        f = float(np.percentile(sm, 10))
        votes.append(sm <= f + 0.012)
        floor.append(f)
    order = [i for i in np.argsort(floor)[: max(6, int(0.7 * len(floor)))] if floor[i] <= 0.06]
    if len(order) < 6:
        return None
    band = np.mean([votes[i] for i in order], axis=0) >= need
    if band.all():
        return None
    first = int(np.argmin(band))  # on part d'une colonne hors marge : aucune bande coupée par la couture
    run = np.r_[0, np.roll(band, -first).astype(int), 0]
    d = np.flatnonzero(np.diff(run))
    if not len(d):
        return None
    start, end = max(zip(d[::2], d[1::2]), key=lambda t: t[1] - t[0])
    if end - start < min_width:
        return None
    c = (first + int(start + end) // 2) % w
    return (c if c < w // 2 else c - w), int(end - start)


def _drawing_shift(a, g0, g1):
    """Décalage de la suite mesuré sur le dessin (deux hauteurs de bloc d'accord), ou None."""
    found = []
    for k in (12, 24):
        if g0 < k or g1 + k > len(a):
            return None
        before = _hp((255.0 - cv2.medianBlur(a[g0 - k : g0], 3)).mean(axis=0))
        after = _hp((255.0 - cv2.medianBlur(a[g1 : g1 + k], 3)).mean(axis=0))
        lags, v = _xcorr(after, before, MAX_LAG)
        i = int(np.argmax(v))
        other = float(v[np.abs(lags - lags[i]) > 10].max())
        if v[i] < 0.3 or v[i] < 1.7 * other or abs(lags[i]) >= MAX_LAG - 2:
            return None
        found.append(int(lags[i]))
    return found[1] if abs(found[0] - found[1]) <= 6 else None


def find_gap_shifts(img, conf, dwd=False):
    """[(ligne à partir de laquelle décaler, décalage en colonnes, moyen)] ; décalage négatif : la suite est trop à gauche."""
    a = np.clip(np.asarray(img), 0, 255).astype(np.uint8).copy()
    out = []
    gaps = silent_rows(conf)
    for i, (g0, g1) in enumerate(gaps):
        end = gaps[i + 1][0] if i + 1 < len(gaps) else len(a)
        top = gaps[i - 1][1] if i else 0
        s, how = _drawing_shift(a, g0 - 1, g1 + 1), "dessin"
        if s is None:
            after = margin_band(a[g1 + 1 : end])
            before = margin_band(a[top:g0])
            how = "marge blanche"
            if after is None or not 100 <= after[1] <= 230:
                continue
            if before is not None and abs(before[1] - after[1]) <= 60:
                s = after[0] - before[0]
            elif dwd and g0 < 300 and not -60 <= after[0] <= 150:
                s = after[0] - DWD_MARGIN_CENTER
            else:
                continue
        if not MIN_SHIFT <= abs(s) <= MAX_LAG:
            continue
        a[g1:] = np.roll(a[g1:], -s, axis=1)
        out.append((int(g1), int(s), how))
    return out

"""Échos de propagation sur une carte WEFAX (2.41.0).

Une onde qui arrive par deux trajets décalés de 1 à 2 ms (réflexions multiples entre le sol et l'ionosphère) dédouble les
contours : d'une ligne à l'autre, un même trait est dessiné par l'un ou l'autre trajet et tremble de quelques pixels
(1 ms = 3,6 px). Les chiffres deviennent illisibles alors que le signal est fort et le fond blanc : le S/N ne le voit pas.

Cartes de F4NMK du 25 au 27/12/2026, tremblement (80e centile) : DDK3 1,0 px en médiane et jusqu'à 2,3 ; DDK6 0,7. Sur la
même carte du 27/12 à 11:11, 1,9 à 2,4 px sur DDK3 puis 0,7 après le passage sur DDK6. Banc : 0,4 à 0,5 px pour du bruit
seul de 12 à 30 dB, 0,8 pour un écho de 1 ms, 1,2 pour 2 ms.
"""

import numpy as np

DARK = 165  # niveau de gris sous lequel un pixel appartient à un trait
PX_PER_MS = 1809 / 500.0


def _strokes(row):
    """Centres des traits fins isolés d'une ligne (2 à 14 px, 10 px de papier de chaque côté)."""
    dark = np.flatnonzero(np.diff(np.concatenate([[0], (row < DARK).astype(np.int8), [0]])))
    s, t = dark[::2], dark[1::2]
    if not len(s):
        return np.zeros(0)
    gap = s[1:] - t[:-1]
    left, right = np.concatenate([[99], gap]), np.concatenate([gap, [99]])
    k = (t - s >= 2) & (t - s <= 14) & (left >= 10) & (right >= 10)
    if not k.any():
        return np.zeros(0)
    ink = 255.0 - row.astype(np.float64)
    c0 = np.concatenate([[0.0], np.cumsum(ink)])
    c1 = np.concatenate([[0.0], np.cumsum(ink * np.arange(len(row)))])
    s, t = s[k], t[k]
    return (c1[t] - c1[s]) / (c0[t] - c0[s])


def _nearest(a, x):
    i = np.clip(np.searchsorted(a, x), 1, max(1, len(a) - 1))
    if len(a) == 1:
        return np.full(len(x), a[0])
    return np.where(np.abs(a[i - 1] - x) <= np.abs(a[i] - x), a[i - 1], a[i])


def tremble(rows):
    """(tremblement en pixels, nombre de traits mesurés) : écart d'un trait presque vertical à la moyenne de ses
    voisins des lignes d'avant et d'après, 80e centile. (None, n) s'il y a trop peu de traits."""
    rows = np.asarray(rows)
    if rows.ndim != 2 or len(rows) < 3:
        return None, 0
    st = [_strokes(r) for r in rows]
    out = []
    for up, x, dn in zip(st[:-2], st[1:-1], st[2:]):
        if len(up) and len(x) and len(dn):
            a, b = _nearest(up, x), _nearest(dn, x)
            k = (np.abs(a - x) <= 12) & (np.abs(b - x) <= 12) & (np.abs(b - a) <= 5)
            if k.any():
                out.append(np.abs(x - (a + b) / 2.0)[k])
    v = np.concatenate(out) if out else np.zeros(0)
    if len(v) < 40:
        return None, len(v)
    return float(np.percentile(v, 80)), len(v)


def penalty(px):
    """Points de part utile (0 à 0,2) retirés à une fréquence dont les cartes récentes tremblent."""
    return 0.0 if px is None else float(np.clip(0.2 * (float(px) - 0.7), 0.0, 0.2))


NOISY_DB = 4.0


def too_noisy(snr_env_db):
    """2.42.0 — sous 4 dB (S/N mesuré sur l'enveloppe), le tremblement vient du bruit et ne dit rien des échos."""
    return snr_env_db is not None and float(snr_env_db) < NOISY_DB

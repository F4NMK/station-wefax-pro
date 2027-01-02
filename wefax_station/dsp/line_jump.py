"""Saut de ligne en cours de carte : du son manque, la suite est décalée d'un bloc (2.14.5, refait en 2.55.0).

Quand quelques millisecondes de son manquent, toutes les lignes suivantes commencent plus tard dans le signal : la suite de la
carte est décalée vers la gauche, d'un seul coup. Une carte son USB envoie le son par trames d'une milliseconde (3,6 colonnes) ;
quelques trames perdues ne sont signalées ni par Windows ni par la carte son. Le décalage va vers la droite quand la station a
inséré un silence de trop (dsp/audio_gap.py).

Ancienne règle (2.14.5, second avis en 2.51.0) : ressemblance de 6 lignes de part et d'autre, confirmée sur chaque tiers de la
largeur. Le 02/01/2027 elle a écarté un vrai saut de 3 ms (DDK6 de 11:22, ligne 566), et n'a pas vu celui de la carte DDH3 du
01/01 à 19:15 (ligne 969).

Règle actuelle, à chaque frontière entre deux lignes :
  - ressemblance des 1, 2, 3 et 6 lignes de part et d'autre, pour tous les décalages : un saut est une coupure franche, que les
    lignes toutes proches voient le mieux ;
  - laissée en place, la suite ressemble nettement moins que d'habitude (mesuré 7 à 13 lignes plus loin des deux côtés) ; décalée,
    elle ressemble comme d'habitude, et bien mieux qu'à tout autre décalage ;
  - l'avantage vient de plusieurs endroits de la largeur : une lettre, un cartouche ou un trait isolé n'en occupent qu'un ;
  - il y a de l'encre des deux côtés ; un grand décalage (plus de 60 colonnes) doit être encore plus net.
Mesuré sur 192 cartes reçues du 25/12/2026 au 02/01/2027 : 31 sauts trouvés, relus un par un à l'œil. Sur 2 268 sauts
artificiels posés dans ces mêmes cartes : 69 % retrouvés au bon endroit (86 % là où le dessin est net).

La correction en direct tombe une douzaine de secondes après le saut. À la fin de la carte, `realign_image` relit tout, son
compris, avant la seconde passe (core/chart_archive.py).
"""

from __future__ import annotations

import numpy as np

KS = (1, 2, 3, 6)  # lignes de part et d'autre de la frontière
REACH = 20  # lignes nécessaires de part et d'autre
PEAK = 3  # la frontière retenue est la plus nette à 3 lignes près
MAX_LAG = 200
MAX_SHIFT = 170  # ≈ 47 ms de son
MIN_SHIFT = 4
MIN_LINE = 20
SCREEN = 0.10  # avantage en dessous duquel la frontière n'est pas examinée
PARTS = 12  # douzièmes de la largeur
HINT_ROWS = 30  # autour d'une perte de son mesurée, l'exigence baisse


def _hp(v):
    k = 61
    pad = np.concatenate([v[-k:], v, v[:k]])
    c = np.cumsum(np.concatenate([[0.0], pad]))
    m = (c[k:] - c[:-k])[k // 2 + 1 : k // 2 + 1 + len(v)] / k
    return v - m


def _xcorr(after, before, max_lag=MAX_LAG):
    w = len(after)
    c = np.fft.irfft(np.fft.rfft(after) * np.conj(np.fft.rfft(before)), n=w)
    lags = np.r_[0 : max_lag + 1, -max_lag:0]
    v = c[lags % w] / (np.sqrt(float((after * after).sum()) * float((before * before).sum())) + 1e-9)
    return lags, v


def _rows(img, a, b):
    """Lignes a..b : encre, sans le fond lent de chaque ligne."""
    x = 255.0 - np.asarray(img[a:b], dtype=np.float64)
    k = 61
    c = np.cumsum(np.pad(np.concatenate([x[:, -k:], x, x[:, :k]], axis=1), ((0, 0), (1, 0))), axis=1)
    return x - (c[:, k:] - c[:, :-k])[:, k // 2 + 1 : k // 2 + 1 + x.shape[1]] / k


_LAG = np.arange(-MAX_SHIFT, MAX_SHIFT + 1)


def _likeness(h, b):
    """Ressemblance à la frontière b pour chaque décalage de _LAG (moyenne sur KS). Décalage négatif : suite trop à gauche."""
    w = h.shape[1]
    tot = np.zeros(len(_LAG))
    for k in KS:
        x, y = h[b - k : b].mean(axis=0), h[b : b + k].mean(axis=0)
        v = np.fft.irfft(np.fft.rfft(y) * np.conj(np.fft.rfft(x)), n=w)[_LAG % w]
        tot += v / (np.sqrt(float(x @ x) * float(y @ y)) + 1e-6)
    return tot / len(KS)


def _gain(v):
    """(avantage du meilleur décalage, décalage, ressemblance décalée, ressemblance en place)."""
    z = MAX_SHIFT
    here = float(v[z - 3 : z + 4].max())
    u = v.copy()
    u[z - MIN_SHIFT + 1 : z + MIN_SHIFT] = -1.0
    i = int(u.argmax())
    return float(u[i]) - here, int(_LAG[i]), float(u[i]), here


def measure(img, b):
    """Toutes les mesures d'une frontière b (REACH lignes de chaque côté) : voir l'en-tête."""
    h = _rows(img, b - REACH, b + REACH)
    c = REACH
    w = h.shape[1]
    v = _likeness(h, c)
    gain, s, moved, here = _gain(v)
    u = v.copy()
    z = MAX_SHIFT
    u[z - MIN_SHIFT + 1 : z + MIN_SHIFT] = -1.0
    u[max(0, s + z - 9) : s + z + 10] = -1.0
    usual = float(np.median([_likeness(h, c + d)[z - 3 : z + 4].max() for d in (-13, -10, -7, 7, 10, 13)]))
    t0 = int(_LAG[z - 3 : z + 4][v[z - 3 : z + 4].argmax()])
    edges = np.linspace(0, w, PARTS + 1).astype(int)[:-1]
    share = np.zeros(PARTS)
    for k in KS:
        x, y = h[c - k : c].mean(axis=0), h[c : c + k].mean(axis=0)
        d = (x * np.roll(y, -s) - x * np.roll(y, -t0)) / (np.sqrt(float(x @ x) * float(y @ y)) + 1e-6)
        share += np.add.reduceat(d, edges) / len(KS)
    total = max(float(share.sum()), 1e-6)
    ink = float(np.sqrt((h[c - 6 : c] ** 2).mean())), float(np.sqrt((h[c : c + 6] ** 2).mean()))
    return dict(shift=s, gain=gain, moved=moved, here=here, usual=usual, rival=float(u.max()),
                places=float(share.sum() ** 2 / ((share**2).sum() + 1e-9)) if share.sum() > 0 else 0.0,
                largest=float(share.max()) / total, against=float(-share[share < 0].sum()) / total,
                ink=min(ink), ink_ratio=min(ink) / max(max(ink), 1e-6))


def is_jump(m, audio_lost=False):
    """Les mesures d'une frontière prouvent-elles un saut ? audio_lost : une perte de son vient d'être mesurée tout près."""
    s = abs(m["shift"])
    if m["moved"] - m["rival"] < 0.07 or m["ink_ratio"] < 0.3 or m["ink"] < 4.0:
        return False
    if s > 60 and (m["moved"] < 0.38 or m["usual"] < 0.3):
        return False
    low = m["here"] <= 0.72 * m["usual"]
    if audio_lost:
        return bool(low and m["gain"] >= 0.12 and m["moved"] >= 0.25 and m["places"] >= 1.8 and m["against"] <= 0.5)
    if (low and m["gain"] >= 0.15 and m["moved"] >= max(0.22, 0.55 * m["usual"]) and m["places"] >= 3.0
            and m["largest"] <= 0.45 and m["against"] <= 0.35):
        return True
    # coupure très franche : elle peut ne se voir qu'à deux ou trois endroits (grandes cartes presque vides)
    return bool(s <= 60 and m["gain"] >= 0.30 and m["here"] <= 0.35 * m["usual"] and m["moved"] >= 0.6 * m["usual"]
                and m["moved"] - m["rival"] >= 0.2 and m["places"] >= 2.4 and m["largest"] <= 0.56 and m["against"] <= 0.4)


class LineJumpDetector:
    def __init__(self):
        self.reset()

    def reset(self):
        self.gains = {}  # frontière -> avantage du meilleur décalage
        self.done_until = 0
        self.corrections = []
        self.hints = []  # lignes où une perte de son a été mesurée

    def hint(self, row):
        """Une perte de son vient d'être mesurée vers cette ligne."""
        self.hints = (self.hints + [int(row)])[-20:]

    def update(self, img, n, audio_lost=False):
        """À appeler après chaque ligne tracée (n = nombre de lignes). Renvoie (frontière, décalage) d'un saut confirmé, ou
        None. Après correction, appeler `applied(frontière, décalage)`. La frontière jugée est à REACH + PEAK lignes du bas."""
        b = n - REACH
        if b < MIN_LINE:
            return None
        self.gains[b] = _gain(_likeness(_rows(img, b - 6, b + 6), 6))[0]
        c = b - PEAK
        self.gains.pop(c - PEAK - 1, None)
        if c < MIN_LINE or c <= self.done_until:
            return None
        g = self.gains.get(c, 0.0)
        if g < SCREEN or g < max(self.gains.values()):
            return None
        m = measure(img, c)
        near = audio_lost or any(abs(c - r) <= HINT_ROWS for r in self.hints)
        return (c, m["shift"]) if is_jump(m, near) else None

    def applied(self, boundary, shift):
        self.corrections.append((int(boundary), int(shift)))
        self.done_until = int(boundary) + 1
        self.gains.clear()


def find_jumps(img, hints=(), first=MIN_LINE, rounds=3):
    """[(frontière, décalage)] d'une carte entière, à appliquer dans cet ordre : chaque suite est décalée de −décalage.
    Plusieurs passages : deux sauts à quelques lignes l'un de l'autre se gênent."""
    a = np.array(img, dtype=np.uint8, copy=True)
    found = []
    for _ in range(rounds):
        det = LineJumpDetector()
        det.hints = [int(r) for r in hints]
        det.done_until = first - 1
        new = []
        for n in range(1, a.shape[0] + 1):
            hit = det.update(a, n)
            if hit is not None:
                b, s = hit
                a[b:] = np.roll(a[b:], -s, axis=1)
                det.applied(b, s)
                new.append((int(b), int(s)))
        if not new:
            break
        found += new
    return found


def realign_image(img, conf=None, hints=()):
    """Corrige après coup les sauts d'une carte entière (relecture, archives). Renvoie (image, confiance, corrections)."""
    a = np.array(img, dtype=np.uint8, copy=True)
    c = None if conf is None else np.array(conf, copy=True)
    found = find_jumps(a, hints)
    for b, s in found:
        a[b:] = np.roll(a[b:], -s, axis=1)
        if c is not None:
            c[b:] = np.roll(c[b:], -s, axis=1)
    return a, c, found

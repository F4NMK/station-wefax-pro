"""Saut de phase de ligne en cours de carte (2.14.5).

Quand quelques millisecondes d'audio manquent (tampon de la carte son vidé, coupure USB), toutes les
lignes suivantes commencent plus tard dans le signal : la suite de la carte est décalée d'un bloc vers
la gauche, d'un seul coup. Carte DDH3 du 28/11 18:00 : −32 px à la ligne 798 puis −38 px à la ligne
833, sans aucun signalement de la carte son ; carte DDK6 de 12:56 : −12 px puis −8 px.

Détection, sur l'image elle-même : le dessin d'une carte est continu d'une ligne à la suivante. On
compare la moyenne des K lignes avant une frontière à celle des K lignes après (profils passe-haut,
intercorrélation circulaire). Un vrai saut se reconnaît à trois signes réunis :
  - à décalage nul, les deux blocs ne se ressemblent plus (corrélation ≤ 0,12) ;
  - à un décalage précis, ils se ressemblent comme d'habitude (≥ 0,22 et ≥ 60 % de la ressemblance
    normale mesurée juste avant) ;
  - le même décalage (à 3 px près) est trouvé sur une frontière voisine.
Un trait oblique ou un texte ne réunit pas les trois : la ressemblance à décalage nul reste élevée.
Garde-fous : le décalage doit persister 6 lignes plus loin et se retrouver sur toute la largeur ; un bloc qui se ressemble à lui-même une fois
décalé (battement de brouilleur, bruit rayé) et les lignes de bruit sans dessin sont ignorés.
Les sauts de moins de 6 px ne sont pas corrigés (moins de 0,3 % de la largeur).

2.51.0 — un second avis, sur un passage long. Le 29/12/2026 à 21:15, la carte de vœux du DWD (du texte écrit dans le sens des
lignes) a été « corrigée » huit fois alors qu'aucun son n'était perdu : douze lignes ne couvrent qu'une lettre, et deux lettres
voisines se ressemblent une fois décalées. Un saut supposé attend maintenant LONG lignes de plus : la moyenne des LONG lignes
avant et après doit, elle aussi, se ressembler nettement mieux une fois décalée que laissée en place. La correction reprend la
carte depuis la frontière ; elle arrive seulement quelques secondes plus tard. Mesuré sur 80 cartes reçues : 13 fausses
corrections sur 13 écartées, 73 % des vraies gardées. Si une perte de son vient d'être mesurée, pas de second avis.
"""

from __future__ import annotations

import numpy as np

K = 6
MAX_LAG = 200
MIN_SHIFT = 6
MIN_LINE = 150  # le phasage et le début de carte sont exclus
C0_MAX = 0.12
CS_MIN = 0.22
REL_MIN = 0.60
MAX_SHIFT = 160  # ≈ 45 ms d'audio perdu
LONG = 40  # 2.51.0 — lignes de part et d'autre pour le second avis (20 s de réception)
LONG_GAIN = 0.12  # ressemblance gagnée par le décalage, sur ce passage long
AC_MAX = 0.5  # motif périodique : il se ressemble à lui-même au décalage trouvé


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


def _drawing(rows):
    """Bloc de carte exploitable : un peu d'encre, pas une ligne de bruit (même règle que le recadrage)."""
    dark = (np.asarray(rows) < 170).mean(axis=1)
    return bool(np.mean((dark > 0.004) & (dark < 0.45)) >= 0.5)


def boundary_score(img, b, k=K, gap=0):
    """(décalage, ressemblance au décalage, ressemblance à décalage nul, autoressemblance au décalage)
    entre les k lignes avant b et les k lignes à partir de b + gap. Décalage négatif : la suite est
    décalée vers la gauche. L'autoressemblance du bloc « avant » à ce décalage signale un motif
    périodique (battement d'un brouilleur, bruit rayé) qui ressemble à lui-même une fois décalé."""
    a = np.asarray(img, dtype=np.float64)
    if not (_drawing(a[b - k : b]) and _drawing(a[b + gap : b + gap + k])):
        return 0, 0.0, 1.0, 1.0
    before = _hp((255.0 - a[b - k : b]).mean(axis=0))
    after = _hp((255.0 - a[b + gap : b + gap + k]).mean(axis=0))
    lags, v = _xcorr(after, before)
    i = int(np.argmax(v))
    s = int(lags[i])
    _, ac = _xcorr(before, before)
    return s, float(v[i]), float(v[0]), float(ac[s])


def segments_agree(img, b, s, k=K, parts=3):
    """Un vrai saut décale TOUTE la ligne : sur chaque tiers de la largeur qui contient du dessin, le
    décalage s doit expliquer le passage mieux que l'absence de décalage. Un cartouche de texte ou un
    motif local ne déplace qu'une partie de la ligne (cartouche DDK3 du 19/11 : faux saut de −121 px)."""
    a = 255.0 - np.asarray(img, dtype=np.float64)
    before = a[b - k : b].mean(axis=0)
    after = a[b : b + k].mean(axis=0)
    w = len(before)
    shifted = np.roll(after, -s)  # la suite remise à sa place supposée
    votes = tested = 0
    for i in range(parts):
        sl = slice(i * w // parts, (i + 1) * w // parts)
        x = _hp(before)[sl]
        if float(np.std(x)) < 2.0:
            continue  # tiers sans dessin
        tested += 1
        c_s = np.corrcoef(x, _hp(shifted)[sl])[0, 1]
        c_0 = np.corrcoef(x, _hp(after)[sl])[0, 1]
        votes += int(c_s >= 0.2 and c_s > c_0 + 0.08)
    return tested >= 2 and votes == tested


def long_view_agrees(img, b, s, k=LONG):
    """2.51.0 — sur k lignes de part et d'autre, la suite décalée continue-t-elle mieux le dessin que laissée en place ?"""
    a = np.asarray(img, dtype=np.float64)
    ka = min(k, b)
    before = _hp((255.0 - a[b - ka : b]).mean(axis=0))
    after = _hp((255.0 - a[b : b + k]).mean(axis=0))
    if float(before.std()) < 1.0 or float(after.std()) < 1.0:
        return False
    # le décalage est cherché à 3 px près : la pente de la carte bouge un peu les traits sur 40 lignes
    c_s = max(float(np.corrcoef(before, np.roll(after, -t))[0, 1]) for t in range(s - 3, s + 4))
    c_0 = max(float(np.corrcoef(before, np.roll(after, -t))[0, 1]) for t in range(-3, 4))
    return c_s >= CS_MIN and c_s > c_0 + LONG_GAIN


class LineJumpDetector:
    def __init__(self):
        self.reset()

    def reset(self):
        self.hist = {}  # frontière -> (décalage, ressemblance, ressemblance à 0)
        self.done_until = 0
        self.waiting = None  # 2.51.0 — (frontière, décalage) en attente du second avis
        self.refused = []
        self.corrections = []

    def update(self, img, n, audio_lost=False):
        """À appeler après chaque ligne tracée (n = nombre de lignes). Renvoie (frontière, décalage) d'un
        saut confirmé, ou None. Après correction, appeler `applied(frontière, décalage)`.
        La décision attend K lignes de plus (3 s) : le décalage doit PERSISTER sur le bloc suivant, puis LONG lignes (20 s)
        pour le second avis. audio_lost : une perte de son vient d'être mesurée, le second avis est inutile."""
        if self.waiting is not None:
            wb, ws = self.waiting
            if n < wb + LONG and not audio_lost:
                return None
            self.waiting = None
            self.done_until = wb + 2 * K
            if audio_lost or long_view_agrees(img, wb, ws):
                return wb, ws
            self.refused.append((int(wb), int(ws)))
            self.hist.clear()
        b = n - 2 * K
        if b < MIN_LINE or b <= self.done_until:
            return None
        self.hist[b] = boundary_score(img, b)
        for old in [x for x in self.hist if x < b - 3 * K - 4]:
            del self.hist[old]
        prev = self.hist.get(b - 1)
        cur = self.hist[b]
        if prev is None:
            return None
        normal = [self.hist[x][2] for x in range(b - 2 * K - 3, b - K) if x in self.hist]
        if len(normal) < 3:
            return None
        ref = float(np.median(normal))
        # la frontière b-1 est jugée quand ses deux voisines (b-2 et b) sont connues
        nb = self.hist.get(b - 2)
        if nb is None:
            return None
        s, cs, c0, ac = prev
        ok = (
            MIN_SHIFT <= abs(s) <= MAX_SHIFT
            and c0 <= C0_MAX
            and cs >= max(CS_MIN, REL_MIN * ref)
            and ac < AC_MAX * cs
        )
        # une voisine au moins voit le même décalage (le saut tombe entre deux lignes, les blocs le voient
        # tous les deux), et b-1 est le creux de ressemblance à décalage nul
        agree = any(abs(v[0] - s) <= 3 and v[1] >= CS_MIN for v in (nb, cur))
        if not (ok and agree and c0 <= min(nb[2], cur[2])):
            return None
        bb = b - 1
        # persistance : le bloc qui suit (K lignes plus loin) est lui aussi décalé dans le même sens
        s2, cs2, c02, _ = boundary_score(img, bb, gap=K)
        if abs(s2 - s) > 10 or c02 > C0_MAX + 0.08:
            return None
        if not segments_agree(img, bb, s):
            return None
        if audio_lost:
            return bb, s
        self.waiting = (bb, s)
        return None

    def applied(self, boundary, shift):
        self.corrections.append((int(boundary), int(shift)))
        self.done_until = int(boundary) + 2 * K
        self.hist.clear()


def realign_image(img, conf=None):
    """Corrige après coup les sauts d'une carte entière (relecture, archives). Renvoie (image, corrections)."""
    a = np.array(img, dtype=np.uint8, copy=True)
    c = None if conf is None else np.array(conf, copy=True)
    det = LineJumpDetector()
    for n in range(1, a.shape[0] + 1):
        hit = det.update(a, n)
        if hit is not None:
            b, s = hit
            a[b:] = np.roll(a[b:], -s, axis=1)
            if c is not None:
                c[b:] = np.roll(c[b:], -s, axis=1)
            det.applied(b, s)
    return a, c, det.corrections

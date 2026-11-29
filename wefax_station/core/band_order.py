"""Ordre de visite des fréquences d'un scan : une bande après l'autre (2.15.6).

Pourquoi : chaque changement de bande commute les filtres d'entrée du poste (relais ou commutateurs) et
remet l'accord à zéro sur certaines boîtes d'accord. Le scan de démarrage du 29/11 allait 3 855 → 7 880 →
13 882 → 2 618 → 4 610 → 8 040 → 11 086 → 8 105 → 4 481 kHz : 8 changements de bande pour 9 fréquences,
alors que 5 suffisent. Demande de F4NMK : « tout tester sur une même bande avant de passer à une autre »,
WEFAX et RTTY / NAVTEX ensemble.

Règles, valables pour tout poste (aucune table de filtres propre à un modèle) :
* « bande » = groupe de fréquences voisines : deux fréquences consécutives (triées) sont dans la même bande
  si l'écart relatif est inférieur à BAND_GAP (12 %). 7 646 / 7 880 / 8 040 / 8 105 kHz forment une bande,
  10 100,8 et 11 086,5 kHz deux bandes distinctes ;
* la bande où se trouve déjà le poste passe en premier ;
* puis les autres bandes dans l'ordre des fréquences, en commençant par le côté le plus proche, puis
  l'autre côté (un seul aller-retour, aucune bande visitée deux fois) ;
* dans une bande, en partant de la fréquence la plus proche du poste.

Aucune dépendance à l'interface ni au poste.
"""

BAND_GAP = 0.12


def band_groups(freqs_khz):
    """Liste de bandes (listes de fréquences triées) à partir de fréquences en kHz."""
    fs = sorted(float(f) for f in freqs_khz if f and float(f) > 0)
    groups = []
    for f in fs:
        if groups and (f - groups[-1][-1]) / groups[-1][-1] < BAND_GAP:
            groups[-1].append(f)
        else:
            groups.append([f])
    return groups


def _band_of(f, groups):
    for i, g in enumerate(groups):
        if g[0] / (1 + BAND_GAP) <= f <= g[-1] * (1 + BAND_GAP):
            return i
    return None


def order_by_band(items, freq_of, start_khz=None):
    """Remet `items` dans l'ordre de visite « une bande après l'autre ». freq_of(item) -> kHz.

    Les éléments sans fréquence exploitable restent à la fin, dans leur ordre d'origine.
    """
    items = list(items)
    good, bad = [], []
    for it in items:
        try:
            f = float(freq_of(it))
        except (TypeError, ValueError):
            f = 0.0
        (good if f > 0 else bad).append((f, it))
    if not good:
        return [it for _, it in bad]
    groups = band_groups(f for f, _ in good)
    start = float(start_khz) if start_khz else None
    first = _band_of(start, groups) if start else None
    if first is None:
        # poste hors de toutes les bandes : bande la plus proche en premier
        if start:
            first = min(range(len(groups)), key=lambda i: min(abs(start - f) for f in groups[i]))
        else:
            first = 0
    below = list(range(first - 1, -1, -1))
    above = list(range(first + 1, len(groups)))
    ref = start if start else groups[first][0]
    d_below = abs(ref - groups[below[0]][-1]) if below else float("inf")
    d_above = abs(groups[above[0]][0] - ref) if above else float("inf")
    band_seq = [first] + (below + above if d_below <= d_above else above + below)

    out = []
    for bi in band_seq:
        lo, hi = groups[bi][0], groups[bi][-1]
        members = [(f, it) for f, it in good if lo <= f <= hi]
        r = start if (bi == first and start) else (lo if (out and out[-1][0] < lo) else hi if out else lo)
        members.sort(key=lambda p: (abs(p[0] - r), p[0]))
        out.extend(members)
    return [it for _, it in out] + [it for _, it in bad]


def band_changes(freqs_khz):
    """Nombre de changements de bande d'une suite de fréquences (pour le journal et l'autotest)."""
    fs = [float(f) for f in freqs_khz if f]
    if len(fs) < 2:
        return 0
    groups = band_groups(fs)
    seq = [_band_of(f, groups) for f in fs]
    return sum(1 for a, b in zip(seq, seq[1:]) if a != b)

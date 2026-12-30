"""Rediffusions d'une même carte, même reçues au niveau du bruit : les reconnaître et additionner leurs log-cotes (2.52.0).

Le 30/12/2026, l'analyse de Northwood de 00Z a été reçue à 03:11 et à 05:11 (S/N voisin de 0 dB) et n'a pas été fusionnée :
dsp/chart_fusion.py compare la corrélation des deux images à un seuil fixe (0,5), or le bruit fait baisser cette corrélation même
quand le dessin est identique. Ici :
1. le recalage est cherché sur 96 lignes à la fois, en deux dimensions, et les décalages doivent se suivre d'un bloc à l'autre
   (programmation dynamique) : deux images sans rapport donnent des décalages au hasard ;
2. la ressemblance est corrigée du bruit : le bruit d'une ligne est indépendant de celui de la ligne d'à côté, le dessin non.
   La ressemblance d'une image avec elle-même, deux lignes plus bas, ne contient donc que du dessin et sert d'étalon.
   Même carte : proche de 1 quel que soit le bruit. Même fond de carte, autre analyse : 0,3 à 0,6 ;
3. les log-cotes étalonnées (dsp/sequence2d.py) s'additionnent : c'est la somme des preuves, l'a priori n'étant compté qu'une fois.

Mesuré : 333 paires de cartes de même code reçues du 25 au 30/12, aucune carte différente de moins de 15 h acceptée. Au-delà,
deux cartes quotidiennes peuvent se ressembler : la limite d'âge et la clé du programme (core/chart_copies.py) restent nécessaires.
"""

import cv2
import numpy as np
from scipy import fft as sfft

from wefax_station.dsp.sequence2d import WHITE_PRIOR, calibrate, render, row_weight

DEC = 3                 # colonnes regroupées pour le recalage grossier
BLOC, PAS, PICS = 96, 48, 4
FIN = 32                # lignes par bloc du recalage fin
PAVE = (64, 200)        # pavés où la ressemblance est mesurée
ECART = 2               # lignes d'écart de l'étalon sans bruit
FLOU_X = 7.0


def _centre(f):
    return f - f.mean(axis=1, keepdims=True)


def _grossier(img):
    """Image réduite, chaque ligne ramenée à la même force (une ligne parasitée ne pèse pas plus qu'une autre)."""
    f = cv2.GaussianBlur(np.asarray(img, np.float32), (0, 0), sigmaX=2.5, sigmaY=0.8)
    h, w = f.shape
    ww = w // DEC * DEC
    f = _centre(f[:, :ww].reshape(h, ww // DEC, DEC).mean(axis=2))
    s = np.sqrt((f**2).mean(axis=1, keepdims=True))
    return f / np.maximum(s, 0.5 * float(np.median(s)) + 1e-6)


def _pics(ga, gb):
    """Pour chaque bloc de lignes de a, les meilleurs décalages (dy, dx) dans b et leur force (en écarts-types)."""
    h, w = ga.shape
    n = sfft.next_fast_len(len(gb) + BLOC, real=True)
    fb = np.conj(sfft.rfft2(gb, s=(n, w)))
    out = []
    for y0 in range(0, max(1, h - BLOC // 2), PAS):
        y1 = min(h, y0 + BLOC)
        x = sfft.irfft2(sfft.rfft2(ga[y0:y1], s=(n, w)) * fb, s=(n, w))
        sd, pk = float(x.std()) + 1e-9, []
        for _ in range(PICS):
            d, dx = divmod(int(np.argmax(x)), w)
            pk.append((y0 + (d if d < BLOC else d - n), dx if dx < w // 2 else dx - w, float(x[d, dx]) / sd))
            x[np.ix_(np.arange(d - 6, d + 7) % n, np.arange(dx - 10, dx + 11) % w)] = -1e9
        out.append((y0, y1, pk))
    return out


def _chaine(pics, w):
    """Suite de décalages la plus vraisemblable : forte, et sans saut inutile d'un bloc au suivant."""
    score, retour = [np.array([p[2] for p in pics[0][2]])], []
    for prev, cur in zip(pics[:-1], pics[1:]):
        dy = np.abs(np.array([[p[0] - q[0] for q in prev[2]] for p in cur[2]]))
        dx = np.abs((np.array([[p[1] - q[1] for q in prev[2]] for p in cur[2]]) + w // 2) % w - w // 2)
        t = score[-1] - np.minimum(6.0, np.maximum(0, dy - 1) + 0.15 * np.maximum(0, dx - 2))
        retour.append(np.argmax(t, axis=1))
        score.append(np.array([p[2] for p in cur[2]]) + t.max(axis=1))
    k = [int(np.argmax(score[-1]))]
    for r in reversed(retour):
        k.append(int(r[k[-1]]))
    return [p[2][i] for p, i in zip(pics, k[::-1])]


def _recale_fin(a, b, pics, chaine):
    """Recalage par blocs de FIN lignes, cherché seulement autour de la suite trouvée : [(y0, y1, dy, dx, q)]."""
    pa = _centre(cv2.GaussianBlur(np.asarray(a, np.float32), (0, 0), sigmaX=2.0, sigmaY=0.01))
    pb = _centre(cv2.GaussianBlur(np.asarray(b, np.float32), (0, 0), sigmaX=2.0, sigmaY=0.01))
    h, w = pa.shape
    fa, fb = sfft.rfft(pa, axis=1), np.conj(sfft.rfft(pb, axis=1))
    ea, eb = (pa**2).sum(axis=1), (pb**2).sum(axis=1)
    mil = np.array([(p[0] + p[1]) / 2.0 for p in pics])
    out = []
    for y0 in range(0, h, FIN):
        y1 = min(h, y0 + FIN)
        best, near = None, np.argsort(np.abs(mil - (y0 + y1) / 2.0))[:2]
        for dy0, dx0 in {(chaine[k][0], chaine[k][1] * DEC) for k in near}:
            for dy in range(dy0 - 2, dy0 + 3):
                s0, s1 = y0 - dy, y1 - dy
                if s0 < 0 or s1 > len(pb):
                    continue
                xc = sfft.irfft((fa[y0:y1] * fb[s0:s1]).sum(axis=0), n=w)
                idx = np.arange(dx0 - 8, dx0 + 9)
                v = xc[idx % w]
                j = int(np.argmax(v))
                q = float(v[j]) / (float(np.sqrt(ea[y0:y1].sum() * eb[s0:s1].sum())) + 1e-9)
                if best is None or q > best[4]:
                    best = (y0, y1, dy, int(idx[j]), q)
        out.append(best if best is not None else (y0, y1, None, None, 0.0))
    return out


def _applique(b, blocs, h):
    """b dans le repère de a (blocs entiers), et lignes de a qui ont un équivalent."""
    out, ok = np.zeros((h, b.shape[1]), np.float32), np.zeros(h, bool)
    for y0, y1, dy, dx, _q in blocs:
        if dy is not None:
            out[y0:y1] = np.roll(b[y0 - dy : y1 - dy], dx, axis=1)
            ok[y0:y1] = True
    return out, ok


def _paves(x):
    r, c = PAVE
    h, w = x.shape[0] // r * r, x.shape[1] // c * c
    return x[:h, :w].reshape(h // r, r, w // c, c).sum(axis=(1, 3))


def _bas(x):
    return np.vstack([x[ECART:], np.zeros((ECART, x.shape[1]), np.float32)])


def ressemblance(a, b):
    """Compare deux images décodées. Renvoie dict(continuite, commun, r, r_bas, blocs) ; r : ressemblance corrigée du bruit sur toute
    la carte ; r_bas : celle du quart des pavés les moins ressemblants. r = None si le recalage n'est pas continu."""
    from wefax_station.dsp.chart_restore import cancel_periodic_stripes

    ga, gb = _grossier(a), _grossier(b)
    pics = _pics(ga, gb)
    ch = _chaine(pics, ga.shape[1])
    dys = np.array([p[0] for p in ch])
    out = {"continuite": float(np.mean(np.abs(np.diff(dys)) <= 3)) if len(dys) > 1 else 0.0, "commun": 0.0, "r": None,
           "r_bas": None, "blocs": None}
    if out["continuite"] < 0.4:
        return out
    blocs = _recale_fin(a, b, pics, ch)
    # raies du secteur retirées : cohérentes d'une ligne à l'autre, elles passeraient pour du dessin
    pa, pb = (_centre(cv2.GaussianBlur(cancel_periodic_stripes(x)[0].astype(np.float32), (0, 0), sigmaX=FLOU_X, sigmaY=0.01))
              for x in (a, b))
    pb, ok = _applique(pb, blocs, len(pa))
    pa = pa * ok[:, None]
    la, lb = _bas(pa), _bas(pb)
    croise = 0.5 * (_paves(pa * lb) + _paves(la * pb))
    sa, sb = np.maximum(_paves(pa * la), 0.0), np.maximum(_paves(pb * lb), 0.0)
    e = np.sqrt(sa * sb)
    plein = e > 0.5 * float(np.median(e))
    out.update(commun=float(ok.mean()), blocs=blocs)
    if int(plein.sum()) >= 10:
        out["r"] = float(croise.sum() / (e.sum() + 1e-9))
        out["r_bas"] = float(np.percentile(croise[plein] / e[plein], 25))
    return out


MEME_R, MEME_BAS = 0.70, 0.55            # le programme dit « même carte »
MEME_R_SEUL, MEME_BAS_SEUL = 0.80, 0.70  # le programme ne dit rien : l'image seule décide


def meme_carte(o, sur=True):
    """Même carte ? Recalage continu, zone commune suffisante, et dessin identique une fois le bruit écarté, partout sur la carte."""
    if o["r"] is None or o["continuite"] < 0.7 or o["commun"] < 0.3:
        return False
    r, bas = (MEME_R, MEME_BAS) if sur else (MEME_R_SEUL, MEME_BAS_SEUL)
    return o["r"] >= r and o["r_bas"] >= bas


def _decalages(modele, img, portee=4, frein=0.03):
    """Décalage de chaque ligne de img vers modele (même nombre de lignes) : suite la plus vraisemblable, sans saut inutile."""
    a = cv2.GaussianBlur(modele, (0, 0), sigmaX=1.0, sigmaY=0.01)
    b = cv2.GaussianBlur(img, (0, 0), sigmaX=1.0, sigmaY=0.01)
    a, b = a - a.mean(axis=1, keepdims=True), b - b.mean(axis=1, keepdims=True)
    n = np.sqrt((a * a).sum(axis=1) * (b * b).sum(axis=1)) + 1e-6
    s = np.stack([(a * np.roll(b, d, axis=1)).sum(axis=1) / n for d in range(-portee, portee + 1)], axis=1)
    s = cv2.blur(s, (1, 3))
    k = np.arange(2 * portee + 1)
    cout = np.abs(k[:, None] - k[None, :]) * frein
    c, retour = s[0].copy(), []
    for y in range(1, len(s)):
        t = c[None, :] - cout
        j = t.argmax(axis=1)
        retour.append(j)
        c = s[y] + t.max(axis=1)
    p = [int(c.argmax())]
    for j in reversed(retour):
        p.append(int(j[p[-1]]))
    return np.array(p[::-1]) - portee


def _accord(apports):
    """Ressemblance moyenne des réceptions deux à deux."""
    t = []
    for x in apports:
        g = cv2.GaussianBlur(np.tanh((x + WHITE_PRIOR) / 2), (0, 0), 0.6)
        g = g - g.mean()
        t.append(g / (float(np.sqrt((g * g).sum())) + 1e-9))
    return float(np.mean([(t[i] * t[j]).sum() for i in range(len(t)) for j in range(i)]))


GAIN_REDRESSE = 0.045


def redresse(apports, tours=2):
    """Remet chaque ligne de chaque réception sur le dessin commun, lissé verticalement : les échos de propagation la déplacent de 1 à
    4 points d'une ligne à l'autre, différemment à chaque réception. Gardé seulement si l'accord entre réceptions monte nettement :
    avec des échos longs (2 ms) les lignes s'accrochent au mauvais trajet et le dessin s'abîme."""
    out = [x.copy() for x in apports]
    for _ in range(tours):
        modele = cv2.GaussianBlur(np.tanh((sum(out) + WHITE_PRIOR) / 2), (0, 0), sigmaX=0.01, sigmaY=1.5)
        for i, x in enumerate(out):
            d = _decalages(modele, np.tanh((x + WHITE_PRIOR) / 2))
            d = d - int(round(float(np.median(d))))
            out[i] = np.stack([np.roll(r, int(k)) for r, k in zip(x, d)])
    return out if _accord(out) >= _accord(apports) + GAIN_REDRESSE else apports


def fuse_llr(llrs, sure=None):
    """Additionne des réceptions de la même carte dans le repère de la première. llrs : log-cotes (nombre de lignes libre) ;
    sure[i] : le programme dit que la réception i est la même carte. Renvoie (apport total ou None, une fiche par autre réception)."""
    base = calibrate(llrs[0]) * row_weight(llrs[0])[:, None]
    ref = render(calibrate(llrs[0]))
    parts, notes = [base], []
    for i, llr in enumerate(llrs[1:], 1):
        o = ressemblance(ref, render(calibrate(llr)))
        same = meme_carte(o, True if sure is None else bool(sure[i]))
        note = {"meme_carte": same, "methode": "log-cotes",
                "blocs_ressemblants_pct": round(100.0 * max(0.0, o["r"] or 0.0), 1),
                "ressemblance_basse": None if o["r_bas"] is None else round(o["r_bas"], 2)}
        if same:
            weight = row_weight(llr)
            x, ok = _applique(calibrate(llr) * weight[:, None], o["blocs"], len(base))
            other, _ = _applique(np.repeat(weight[:, None], 1, axis=1), [(a, b, dy, 0, q) for a, b, dy, _dx, q in o["blocs"]], len(base))
            parts.append(x)
            note["lignes_fusionnees"] = int(ok.sum())
            note["lignes_meilleures_dans_l_autre_copie"] = int(np.sum(ok & (other[:, 0] > row_weight(llrs[0]))))
        notes.append(note)
    if len(parts) == 1:
        return None, notes
    return sum(redresse(parts)), notes

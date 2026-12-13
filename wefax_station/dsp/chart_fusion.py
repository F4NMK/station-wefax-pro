"""Fusion des rediffusions d'une carte WEFAX (2.27.0).

Les services météo rediffusent la même carte plusieurs fois par jour (DWD : analyse de 10:50 reprise à 12:36
et 13:56 ; prévisions H+36 à H+108 de 05:12-08:17 reprises de 12:56 à 13:44 ; Northwood : analyses
« — rediffusion »). Deux réceptions de la même carte ont un bruit indépendant et des évanouissements à des
endroits différents : moyennées avec des poids inverses au bruit de chaque ligne (combinaison à rapport
maximal), elles donnent une carte plus lisible que chacune, et une ligne noyée dans l'une est reprise de
l'autre. C'est ce que fait déjà la station pour les messages NAVTEX (rtty/navtex_merge.py).

Recalage : les deux copies ne commencent pas à la même ligne (début manqué, phasage) et l'origine des lignes
peut sauter en cours de carte (resynchronisation, sauts de ligne corrigés). Carte DWD du 12/12 (10:50 reçue à
11:01 sur DDK6, rediffusée à 13:56 sur DDK3) : 91 lignes d'écart et trois origines différentes le long de la
carte (−6, −639 et +530 px). Le recalage se fait donc par blocs de 32 lignes (décalage vertical suivi d'un bloc
au suivant, décalage horizontal circulaire libre), puis ligne par ligne entre les candidats voisins.

Reconnaissance : deux cartes différentes ont souvent le même fond (côtes, quadrillage, cartouche). Mesuré sur
les cartes du 12/12 : même carte, 88 % des blocs ressemblants (corrélation ≥ 0,5) ; prévisions H+84 et H+108,
0 % ; analyses 06Z et 12Z, 2 %. La fusion n'est faite que si au moins MATCH_SHARE des blocs se ressemblent.
"""

import numpy as np
import cv2

BLOCK = 32
TRACK = 14
Q_BLOCK = 0.45
MATCH_Q = 0.5
MATCH_SHARE = 0.5
ROW_WIN = 2  # ±2 lignes pour choisir le recalage de chaque ligne


def _smooth(img):
    """Copie lissée (le recalage ne doit pas suivre le bruit) : flou léger, surtout le long de la ligne."""
    f = np.asarray(img, np.float32)
    return cv2.GaussianBlur(f, (0, 0), sigmaX=1.5, sigmaY=0.7)


def _centered(x):
    return x - x.mean(axis=1, keepdims=True)


def register_blocks(a, b, block=BLOCK, track=TRACK):
    """Pour chaque bloc de lignes de a : (y0, y1, dy, dx, q) tel que a[y] ≈ roll(b[y - dy], dx).
    q : corrélation normalisée du bloc (0 = sans rapport, 1 = identique). dy = None si bloc sans contenu."""
    A = _centered(_smooth(a))
    B = _centered(_smooth(b))
    h, w = A.shape
    hb = len(B)
    FB = np.fft.rfft(B, axis=1)
    eb = (B**2).sum(axis=1)
    res, prev = [], None

    def best_of(y0, y1, dys):
        Ab = A[y0:y1]
        FA = np.fft.rfft(Ab, axis=1)
        ea = float((Ab**2).sum())
        best = (-1.0, 0, 0)
        for dy in dys:
            s0, s1 = y0 - dy, y1 - dy
            if s0 < 0 or s1 > hb:
                continue
            xc = np.fft.irfft((FA * np.conj(FB[s0:s1])).sum(axis=0), n=w)
            j = int(np.argmax(xc))
            q = float(xc[j] / (np.sqrt(ea * float(eb[s0:s1].sum())) + 1e-9))
            if q > best[0]:
                best = (q, dy, j if j < w // 2 else j - w)
        return best

    raw = np.asarray(a, np.float32)
    for y0 in range(0, h, block):
        y1 = min(h, y0 + block)
        if y1 - y0 < 8:
            break
        if float(np.std(raw[y0:y1])) < 6.0:
            res.append((y0, y1, None, None, 0.0))
            continue
        q = (-1.0, 0, 0)
        if prev is not None:
            q = best_of(y0, y1, range(prev - track, prev + track + 1))
        if q[0] < Q_BLOCK:
            q2 = best_of(y0, y1, range(-(hb - (y1 - y0)), h))
            if q2[0] > q[0]:
                q = q2
        res.append((y0, y1, q[1], q[2], q[0]))
        if q[0] >= Q_BLOCK:
            prev = q[1]
    return res


PARTIAL_MIN_BLOCKS = 5
PARTIAL_SHARE = 0.7


STRICT_SHARE = 0.75


def same_chart(blocks, strict=False):
    """(oui/non, part des blocs ressemblants, corrélation médiane) — sur les blocs qui ont du contenu.

    2.27.2 — copie partielle (carte prise en cours de route, ou interrompue) : seuls les blocs de la zone
    commune peuvent se ressembler. Acceptée aussi si au moins PARTIAL_MIN_BLOCKS blocs se ressemblent et
    qu'ils forment au moins PARTIAL_SHARE de la zone qu'ils couvrent (de leur premier à leur dernier bloc).
    Deux cartes différentes au même fond n'ont donné que 0 à 1 bloc ressemblant (12/12)."""
    content = [b for b in blocks if b[2] is not None]
    qs = np.array([b[4] for b in content])
    if len(qs) < 6:
        return False, 0.0, 0.0
    good = qs >= MATCH_Q
    share = float(np.mean(good))
    if strict:
        # carte non rattachée au programme : l'image seule décide, avec une marge plus large
        return share >= STRICT_SHARE, share, float(np.median(qs))
    if share >= MATCH_SHARE:
        return True, share, float(np.median(qs))
    idx = np.nonzero(good)[0]
    if len(idx) >= PARTIAL_MIN_BLOCKS:
        span = good[idx[0] : idx[-1] + 1]
        # une même carte garde le même écart vertical d'un bloc au suivant ; des ressemblances fortuites
        # (fond de carte commun) tombent à des écarts quelconques
        dys = np.array([content[i][2] for i in idx])
        steady = float(np.mean(np.abs(np.diff(dys)) <= 3)) if len(dys) > 1 else 0.0
        if float(np.mean(span)) >= PARTIAL_SHARE and steady >= 0.8:
            return True, float(np.mean(span)), float(np.median(qs[idx[0] : idx[-1] + 1]))
    return False, share, float(np.median(qs))


def align_rows(a, b, blocks):
    """Recalage ligne par ligne de b dans le repère de a. Renvoie (décalages, corrélation locale) : décalages[y] =
    (dy, dx) tel que a[y] ≈ roll(b[y - dy], dx), ou None si la ligne n'a pas d'équivalent dans b."""
    A = _centered(_smooth(a))
    B = _centered(_smooth(b))
    h, w = A.shape
    hb = len(B)
    shifts = [None] * h
    qrow = np.zeros(h, np.float32)
    good = [(i, blk) for i, blk in enumerate(blocks) if blk[2] is not None and blk[4] >= Q_BLOCK]
    if not good:
        return shifts, qrow
    na = np.sqrt((A**2).sum(axis=1)) + 1e-9
    nbr = np.sqrt((B**2).sum(axis=1)) + 1e-9
    for i, (y0, y1, _dy, _dx, _q) in enumerate(blocks):
        # candidats : recalages des blocs fiables voisins (un saut d'origine peut tomber au milieu d'un bloc)
        cands = {(blk[2], blk[3]) for j, blk in good if abs(j - i) <= 1}
        if not cands:
            near = min(good, key=lambda t: abs(t[0] - i))[1]
            cands = {(near[2], near[3])}
        cache = {}
        for y in range(y0, y1):
            best = (-2.0, None)
            for dy, dx in cands:
                s, n = 0.0, 0
                for k in range(max(0, y - ROW_WIN), min(h, y + ROW_WIN + 1)):
                    yb = k - dy
                    if 0 <= yb < hb:
                        key = (k, dy, dx)
                        if key not in cache:
                            cache[key] = float(np.dot(A[k], np.roll(B[yb], dx))) / (na[k] * nbr[yb])
                        s += cache[key]
                        n += 1
                if n and s / n > best[0]:
                    best = (s / n, (dy, dx))
            if best[1] is not None and 0 <= y - best[1][0] < hb:
                shifts[y] = best[1]
                qrow[y] = best[0]
    return shifts, qrow


def apply_shifts(img, shifts, h, fill=0.0):
    """Applique les décalages ligne par ligne (voir align_rows) à une image de même géométrie que b."""
    src = np.asarray(img, np.float32)
    out = np.full((h, src.shape[1]), fill, np.float32)
    for y, s in enumerate(shifts):
        if s is not None:
            out[y] = np.roll(src[y - s[0]], s[1])
    return out


def row_noise(img, window=9):
    """Bruit par ligne (écart au médian 3×3, robuste), lissé sur `window` lignes."""
    u = np.clip(np.asarray(img, np.float32), 0, 255).astype(np.uint8)
    m = cv2.medianBlur(u, 3).astype(np.float32)
    per = 1.4826 * np.median(np.abs(u.astype(np.float32) - m), axis=1)
    k = max(1, min(window, len(per)))
    return np.convolve(np.pad(per, (k // 2, k - 1 - k // 2), mode="edge"), np.ones(k) / k, mode="valid")


def _as_conf(c, shape):
    if c is None:
        return np.ones(shape, np.float32)
    c = np.asarray(c, np.float32)
    if c.shape != shape:
        return np.ones(shape, np.float32)
    return c / 255.0 if c.max() > 1.5 else c


def fuse(a, b, conf_a=None, conf_b=None, min_q=MATCH_Q, strict=False):
    """Fusionne la copie b dans la copie a (repère de a). Renvoie None si ce n'est pas la même carte, sinon
    {"image", "confiance", "bilan"}. Images uint8 « décodées » (avant restauration), confiances 0..255 ou 0..1.
    `strict` : le programme ne permet pas de dire que c'est la même carte ; il faut 75 % de blocs ressemblants
    et une copie partielle n'est pas acceptée."""
    a = np.asarray(a, np.uint8)
    b = np.asarray(b, np.uint8)
    if a.ndim != 2 or b.ndim != 2 or a.shape[1] != b.shape[1] or len(a) < 64 or len(b) < 64:
        return None
    blocks = register_blocks(a, b)
    ok, share, qmed = same_chart(blocks, strict=strict)
    if not ok:
        return {"image": None, "confiance": None,
                "bilan": {"meme_carte": False, "blocs_ressemblants_pct": round(100 * share, 1),
                          "correlation_mediane": round(qmed, 2)}}
    shifts, qrow = align_rows(a, b, blocks)
    valid = np.array([s is not None for s in shifts])
    bw = apply_shifts(b, shifts, len(a))
    cbw = apply_shifts(_as_conf(conf_b, b.shape), shifts, len(a))
    use = valid & (qrow >= min_q * 0.8)
    af = a.astype(np.float32)
    # niveaux : b ramené sur a (gain et décalage) sur les lignes recalées
    if use.sum() > 50:
        x = bw[use].ravel()
        y = af[use].ravel()
        sel = np.random.default_rng(0).choice(len(x), size=min(len(x), 400_000), replace=False)
        g, o = np.polyfit(x[sel], y[sel], 1)
        if 0.6 < g < 1.6:
            bw = np.clip(g * bw + o, 0, 255)
    sa = row_noise(a)
    sb = np.full(len(a), 1e3, np.float32)
    if use.any():
        sb_rows = row_noise(np.clip(bw, 0, 255))
        sb[use] = sb_rows[use]
    ca = _as_conf(conf_a, a.shape)
    wa = (0.15 + ca) / (sa[:, None] ** 2 + 9.0)
    wb = (0.15 + cbw) / (sb[:, None] ** 2 + 9.0)
    wb[~use] = 0.0
    fused = (wa * af + wb * bw) / (wa + wb)
    # 2.27.8 — la confiance de l'autre copie ne compte qu'à proportion de sa part dans le pixel fusionné.
    # Avant : max(ca, cb), même là où l'autre copie, plus bruitée, ne pèse presque rien. Le 13/12 (rediffusion de
    # 12:36 avec la carte de 11:01) : 87.8 % de pixels fiables annoncés, 81.8 % avec ce calcul, image identique
    # à 1 % des pixels près.
    share_b = wb / (wa + wb)
    conf = np.clip(ca + (1.0 - ca) * cbw * share_b, 0.0, 1.0)
    gain_rows = int(use.sum())
    better_rows = int(np.sum(use & (sb < sa)))
    bilan = {
        "meme_carte": True,
        "blocs_ressemblants_pct": round(100 * share, 1),
        "correlation_mediane": round(qmed, 2),
        "lignes_fusionnees": gain_rows,
        "lignes": int(len(a)),
        "lignes_meilleures_dans_l_autre_copie": better_rows,
        "bruit_median_copie": round(float(np.median(sa)), 1),
        "bruit_median_autre_copie": round(float(np.median(sb[use])), 1) if use.any() else None,
    }
    return {"image": np.clip(np.round(fused), 0, 255).astype(np.uint8),
            "confiance": np.clip(np.round(conf * 255), 0, 255).astype(np.uint8), "bilan": bilan}


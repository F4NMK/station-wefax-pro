"""Restauration d'une carte WEFAX guidée par la carte de confiance du démodulateur.

Le démodulateur fournit pour chaque pixel une confiance 0..1 (amplitude de porteuse, rafales QRN,
fréquence hors bande). Les défauts d'une réception HF sont surtout HORIZONTAUX (un évanouissement ou
une rafale abîme une ou plusieurs lignes entières), alors que le dessin de la carte est continu d'une
ligne à la suivante. La réparation se fait donc d'abord verticalement, à partir des lignes voisines
fiables, et seulement là où la confiance est basse : un pixel bien reçu n'est jamais modifié par cette
étape (le pointillé des terres et les petits caractères restent intacts).

Chaîne : 1. réparation des pixels peu fiables par interpolation verticale pondérée ;
2. suppression des stries de ligne (biais de niveau d'une ligne entière) ;
3. fond « papier » uniformisé (division par l'estimation du fond) ;
4. accentuation anisotrope : plus forte en horizontal, direction où le filtre vidéo du récepteur
   étale les traits verticaux ;
5. courbe de tons : papier blanc franc, traits fins noircis.
"""

import cv2
import numpy as np


INPAINT_CONF = 0.12
INPAINT_RADIUS = 3


def repair_low_confidence(img, conf, threshold=0.35, sigma_rows=1.6):
    """Remplace les pixels peu fiables par la moyenne verticale pondérée par la confiance des voisins."""
    f = np.asarray(img, dtype=np.float32)
    c = np.clip(np.asarray(conf, dtype=np.float32), 0.0, 1.0)
    if c.shape != f.shape:
        return f
    w = c * c
    k = max(3, int(round(sigma_rows * 3)) * 2 + 1)
    num = cv2.GaussianBlur(f * w, (1, k), sigmaX=0, sigmaY=sigma_rows, borderType=cv2.BORDER_REFLECT)
    den = cv2.GaussianBlur(w, (1, k), sigmaX=0, sigmaY=sigma_rows, borderType=cv2.BORDER_REFLECT)
    # trous plus longs : second passage plus large
    k2 = 13
    num2 = cv2.GaussianBlur(f * w, (3, k2), sigmaX=0.8, sigmaY=4.0, borderType=cv2.BORDER_REFLECT)
    den2 = cv2.GaussianBlur(w, (3, k2), sigmaX=0.8, sigmaY=4.0, borderType=cv2.BORDER_REFLECT)
    est = np.where(den > 0.08, num / np.maximum(den, 1e-6), num2 / np.maximum(den2, 1e-6))
    est = np.where((den <= 0.08) & (den2 <= 0.02), 250.0, est)  # aucune information : papier
    # seuil bas (0,35) : au-dessus, le pixel est gardé tel quel. Un seuil plus haut effaçait des traits
    # horizontaux fins réels reçus faiblement (isobares GYA4 du 15/11 coupées en tirets).
    mix = np.clip((threshold - c) / threshold, 0.0, 1.0)  # 0 si fiable, 1 si confiance nulle
    out = f * (1.0 - mix) + est * mix
    # 2.15.2 — pixels quasiment perdus (creux de fading) : reconstruction par diffusion (Navier-Stokes)
    # à partir de TOUS les voisins fiables, pas seulement de la verticale, ce qui prolonge mieux les
    # traits obliques et les chiffres. Banc HF (2 graines) : fading modéré + 8 dB 0,747 → 0,751 (détail
    # 0,363 → 0,373), flutter 0,853 → 0,857 ; signal propre et bruit seul inchangés. Gain modeste mais
    # régulier ; un pixel fiable n'est toujours pas modifié.
    lost = (c < INPAINT_CONF).astype(np.uint8)
    if lost.any() and lost.mean() < 0.6:
        rec = cv2.inpaint(np.clip(f, 0, 255).astype(np.uint8), lost, INPAINT_RADIUS, cv2.INPAINT_NS)
        out = np.where(lost > 0, rec.astype(np.float32), out)
    return out


def destripe_rows(f, strength=0.85):
    row_med = np.median(f, axis=1, keepdims=True)
    row_smooth = cv2.GaussianBlur(row_med, (1, 35), 0)
    bias = np.clip(row_med - row_smooth, -24.0, 24.0)
    return np.clip(f - strength * bias, 0.0, 255.0)


def flatten_paper(f):
    u8 = np.clip(f, 0, 255).astype(np.uint8)
    kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (31, 31))
    bg = cv2.morphologyEx(u8, cv2.MORPH_CLOSE, kernel).astype(np.float32)
    bg = cv2.GaussianBlur(bg, (0, 0), 11.0)
    return np.clip(f / np.maximum(bg, 75.0) * 252.0, 0.0, 255.0)


def sharpen_anisotropic(f, amount_x=0.9, amount_y=0.35):
    bx = cv2.GaussianBlur(f, (0, 0), sigmaX=1.3, sigmaY=0.01)
    f = f + amount_x * (f - bx)
    by = cv2.GaussianBlur(f, (0, 0), sigmaX=0.01, sigmaY=0.9)
    return f + amount_y * (f - by)


def tone_curve(f, paper=205.0, ink=150.0):
    out = f.copy()
    p = out > paper
    out[p] = np.clip(paper + 5.0 + (out[p] - paper) * 1.3, 0.0, 255.0)
    i = out < ink
    out[i] = np.clip((out[i] - ink) * 1.3 + ink - 10.0, 0.0, 255.0)
    return np.clip(out, 0.0, 255.0)


# 2.14.5 — nettoyage du fond par seuillage à hystérésis. Un trait de carte a toujours un cœur franchement
# noir ; le grain du bruit HF n'est qu'un semis de points gris isolés. Un pixel gris n'est gardé que s'il
# touche (même composante connexe, à 2 px au plus) un cœur noir d'au moins CLEAN_MIN_SEED pixels ; tout le
# reste redevient papier. Banc HF : +0,06 de corrélation en fading fort, +0,02 sous QRN, neutre sur une
# carte propre ; carte DDH3 du 28/11 18:00 : fichier −37 %. Le fichier _decodee (sans perte) n'est pas concerné.
CLEAN_STRONG = 140
CLEAN_WEAK = 235
CLEAN_MIN_SEED = 3
LINE_GREY = 205  # 2.18.0 — traits faibles (gris) gardés s'ils sont longs et fins
LINE_MIN_LEN = 30
LINE_MAX_FILL = 0.22


def photographic_share(u8):
    """Part de l'image en aplats gris lisses (image satellite, photo) : le bruit et les traits n'en ont pas."""
    f = np.asarray(u8, dtype=np.float32)
    m = cv2.blur(f, (5, 5))
    s = np.sqrt(np.maximum(cv2.blur(f * f, (5, 5)) - m * m, 0.0))
    return float((((m >= 50) & (m <= 205)) & (s < 14)).mean())


def clean_background(u8, strong=CLEAN_STRONG, weak=CLEAN_WEAK, min_seed=CLEAN_MIN_SEED):
    a = np.asarray(u8, dtype=np.uint8)
    if photographic_share(a) > 0.10:
        return a.copy()  # image en niveaux de gris (satellite) : ses gris sont l'information
    s = (a < strong).astype(np.uint8)
    n, lab, st, _ = cv2.connectedComponentsWithStats(s, connectivity=8)
    big = np.zeros(n, bool)
    big[1:] = st[1:, cv2.CC_STAT_AREA] >= min_seed
    seed = big[lab]
    if not seed.any():
        return a.copy()
    w = (a < weak).astype(np.uint8)
    n2, lab2 = cv2.connectedComponents(w, connectivity=8)
    keep = np.zeros(n2, bool)
    keep[np.unique(lab2[seed])] = True
    keep[0] = False
    near = cv2.dilate(s, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (5, 5))) > 0
    kept = keep[lab2] & near
    # 2.18.0 — traits faibles gardés : une isobare reçue avec du bruit sort en GRIS (160-200), sans cœur noir, et
    # disparaissait (carte DDH3 du 01/12 à 19:04, isobares 1015-1020 effacées). Un trait est long et fin ; le grain
    # du bruit forme des taches courtes ou des plaques pleines.
    g = (a < LINE_GREY).astype(np.uint8)
    n3, lab3, st3, _ = cv2.connectedComponentsWithStats(g, connectivity=8)
    w3, h3, ar3 = st3[:, cv2.CC_STAT_WIDTH], st3[:, cv2.CC_STAT_HEIGHT], st3[:, cv2.CC_STAT_AREA]
    line = (np.maximum(w3, h3) >= LINE_MIN_LEN) & (ar3 <= LINE_MAX_FILL * w3 * h3)
    line[0] = False
    return np.where(kept | line[lab3], a, 255).astype(np.uint8)


def despeckle_unreliable(f, conf, threshold=0.3):
    """Médiane 3×3 uniquement sur les pixels peu fiables (le pointillé volontaire des cartes reste)."""
    if conf is None:
        return f
    c = np.asarray(conf, dtype=np.float32)
    if c.shape != f.shape:
        return f
    med = cv2.medianBlur(np.clip(f, 0, 255).astype(np.uint8), 3).astype(np.float32)
    return np.where(c < threshold, med, f)


# 2.14.3 — débruitage par moyennes non locales (NLM), après la réparation guidée par la confiance et avant
# l'accentuation : l'accentuation et la courbe de tons transformaient les amas de bruit en taches noires
# (capture F4NMK du 28/11, chiffres de la carte DDK3 empâtés). Force adaptée au bruit mesuré sur la carte
# (h = 2,5 σ) : sur une carte propre (σ ≈ 1,5) le filtre ne fait rien, il ne travaille que sur les cartes
# bruitées. Banc HF (filtre FI du poste, corrélation carte restaurée / émise) : 10 dB + fading
# 0,614 → 0,710 ; 18 dB + fading 0,738 → 0,756 ; 25-30 dB et QRN inchangés. Une force fixe (h = 18)
# dégradait au contraire les cartes à pointillé fin (QRN 0,888 → 0,848) : écartée.
NLM_K = 2.5
NLM_MIN_H = 4.0  # en dessous, carte propre : pas de débruitage
NLM_MAX_H = 40.0


def noise_sigma(u8):
    """Écart-type du bruit estimé de façon robuste : écart au médian 3×3 (le trait fin y résiste)."""
    f = np.asarray(u8, dtype=np.float32)
    m = cv2.medianBlur(np.asarray(u8, dtype=np.uint8), 3).astype(np.float32)
    return 1.4826 * float(np.median(np.abs(f - m)))


# 2.20.3 — force du débruitage PAR BANDE de lignes. La force était réglée sur le bruit médian de toute la carte :
# carte DDK6 de 13:25 UTC chez F4NMK, propre sur 240 lignes puis évanouissement (σ 10 à 19) — la médiane
# restait celle des lignes propres et la bande abîmée n'était presque pas débruitée (« l'image se dégrade puis
# redevient nette »). Bruit uniforme (banc HF) : une seule passe, comme avant.
NLM_BAND = 64
NLM_MARGIN = 12


def denoise_nlm(f):
    u = np.clip(f, 0, 255).astype(np.uint8)
    h_rows = np.minimum(NLM_MAX_H, NLM_K * row_noise_sigma(u))
    if float(h_rows.max()) < NLM_MIN_H:
        return f
    if float(h_rows.max() - h_rows.min()) < 1.5 or len(u) <= NLM_BAND + 2 * NLM_MARGIN:
        h = min(NLM_MAX_H, NLM_K * noise_sigma(u))
        if h < NLM_MIN_H:
            return f
        return cv2.fastNlMeansDenoising(u, None, h=float(h), templateWindowSize=5, searchWindowSize=15).astype(np.float32)
    out = np.asarray(f, dtype=np.float32).copy()
    n = len(u)
    for b0 in range(0, n, NLM_BAND):
        b1 = min(n, b0 + NLM_BAND)
        h = float(np.mean(h_rows[b0:b1]))
        if h < NLM_MIN_H:
            continue
        s0, s1 = max(0, b0 - NLM_MARGIN), min(n, b1 + NLM_MARGIN)
        d = cv2.fastNlMeansDenoising(u[s0:s1], None, h=h, templateWindowSize=5, searchWindowSize=15)
        out[b0:b1] = d[b0 - s0 : b0 - s0 + (b1 - b0)]
    return out


# 2.14.8 — stries de parasites secteur (VMC de l'immeuble chez F4NMK, 2, 4 et 7 MHz). Un moteur ou une
# alimentation à découpage produit un bruit haché à 100 Hz (deux fois le secteur) et à ses harmoniques.
# Une ligne WEFAX dure 0,5 s : 100 Hz = 50 périodes par ligne, d'où des bandes verticales de 36 px qui
# glissent lentement (le secteur n'est pas synchrone de l'émetteur) : les « vagues ». Mesuré sur les cartes
# du 28/11 : DDH3 16:36 raie à 100 Hz ×9,4 et 200 Hz ×3,7 au-dessus du fond ; DDK3 11:46 300 Hz ×5,8 ;
# DDK6 (13,9 MHz) rien. Le motif est COHÉRENT d'une ligne à la suivante, le dessin de la carte ne l'est pas
# à ces fréquences précises : on retire, ligne par ligne, la composante moyenne sur 24 lignes voisines,
# seulement aux raies détectées (rien n'est fait sans raie nette). Banc (bruit haché à 100 Hz, ANTI-QRM
# actif) : 0,634 → 0,702 de corrélation en parasite fort ; neutre sans parasite, sous QRN et à 300 Hz.
STRIPE_BASE_BINS = (50, 100, 150, 200, 250, 300)  # en périodes par ligne : 100 à 600 Hz
STRIPE_THRESHOLD = 2.5
STRIPE_WINDOW = 24


def cancel_periodic_stripes(f, base_bins=STRIPE_BASE_BINS, win=STRIPE_WINDOW, thr=STRIPE_THRESHOLD):
    """Retire les stries périodiques cohérentes (parasites secteur). Renvoie (image, raies trouvées)."""
    a = np.asarray(f, dtype=np.float64)
    h, w = a.shape
    if h < 2 * win:
        return a, []
    mean = a.mean(axis=1, keepdims=True)
    F = np.fft.rfft(a - mean, axis=1)
    P = (np.abs(F) ** 2).mean(axis=0)
    found = []
    for k0 in base_bins:
        if k0 + 13 >= len(P):
            continue
        for k in range(k0 - 2, k0 + 3):
            ref = float(np.median(np.r_[P[k - 12 : k - 3], P[k + 4 : k + 13]]))
            if ref > 0 and P[k] > thr * ref:
                found.append((k, round(float(P[k] / ref), 1)))
    if not found:
        return a, []
    ker = np.ones(win) / win
    for k, _ in found:
        col = F[:, k]
        coh = np.convolve(col.real, ker, mode="same") + 1j * np.convolve(col.imag, ker, mode="same")
        F[:, k] = col - coh
    return np.fft.irfft(F, n=w, axis=1) + mean, found


# 2.19.0 — signal propre : rendu doux. F4NMK (02/12) : l'option « Traits fins » (fond papier + accentuation +
# courbe de tons + nettoyage du fond) « dénature encore plus l'image ». Vérifié sur sa carte DDK6 de 12:3x UTC
# (SNR 27 dB, bruit σ = 3,0) : isobares amincies et pointillées, chiffres empâtés, quadrillage haché. Sur le banc
# HF à 30 dB (σ = 3,0) la chaîne complète fait 0,965 contre 0,967 pour le rendu doux ; dès 10 dB (σ = 6,7) la
# chaîne complète reprend l'avantage (0,926 contre 0,907) et sous 6 dB elle est nettement meilleure. Sous
# GENTLE_SIGMA, on ne fait donc que blanchir le fond papier, sans accentuation ni nettoyage.
GENTLE_SIGMA = 5.0
# 2.20.3 — décision LIGNE PAR LIGNE. Carte DDK6 de 13:25 UTC chez F4NMK : propre jusqu'à la ligne 240 (σ = 3),
# puis évanouissement (σ = 10 à 19) jusqu'à la relève par DDK3 (ligne 371). Une seule décision pour toute la
# carte (médiane du bruit, dominée par les lignes propres) aurait laissé la bande bruitée sans nettoyage. Le
# bruit est maintenant mesuré par ligne (lissé sur ROW_WINDOW lignes) et les deux rendus sont fondus : doux
# sous ROW_SIGMA_LO, complet au-dessus de ROW_SIGMA_HI, mélange progressif entre les deux (pas de couture).
ROW_SIGMA_LO = 4.0
ROW_SIGMA_HI = 6.5
ROW_WINDOW = 25


def row_noise_sigma(u8, window=ROW_WINDOW):
    """Bruit estimé par ligne (même mesure que noise_sigma, lissée sur `window` lignes)."""
    f = np.asarray(u8, dtype=np.float32)
    m = cv2.medianBlur(np.asarray(u8, dtype=np.uint8), 3).astype(np.float32)
    per_row = np.median(np.abs(f - m), axis=1)
    k = max(1, min(int(window), len(per_row)))
    smooth = np.convolve(np.pad(per_row, (k // 2, k - 1 - k // 2), mode="edge"), np.ones(k) / k, mode="valid")
    return 1.4826 * smooth


def strong_weight(u8):
    """Poids du rendu complet par ligne : 0 = doux (ligne propre), 1 = complet (ligne bruitée)."""
    s = row_noise_sigma(u8)
    return np.clip((s - ROW_SIGMA_LO) / (ROW_SIGMA_HI - ROW_SIGMA_LO), 0.0, 1.0).astype(np.float32)


def soft_paper_tone(f, paper=200.0):
    """Fond papier porté au blanc, gris et noirs inchangés (rendu doux d'une carte bien reçue)."""
    out = f.copy()
    p = out > paper
    out[p] = np.clip(paper + (out[p] - paper) * (255.0 - paper) / (252.0 - paper), 0.0, 255.0)
    return np.clip(out, 0.0, 255.0)


def restore_chart(img, conf=None, repair=True, flatten=True, binarize=False, denoise=True, clean=True, gentle=None):
    """Restauration complète. img uint8 (H×W), conf uint8 0..255 ou float 0..1 (même taille) ou None.
    gentle : True = rendu doux partout (fond blanchi seulement), False = rendu complet partout,
    None = automatique ligne par ligne selon le bruit mesuré (voir strong_weight)."""
    a = np.asarray(img, dtype=np.uint8)
    if a.size == 0:
        return a.copy()
    weight = None
    if gentle is None and flatten:
        weight = strong_weight(a)
        if float(weight.max()) <= 0.0:
            gentle = True
        elif float(weight.min()) >= 1.0:
            gentle = False
    f = a.astype(np.float32)
    c = None
    if conf is not None:
        c = np.asarray(conf, dtype=np.float32)
        if c.shape != a.shape:
            c = None
        elif c.max() > 1.5:
            c = c / 255.0
    if repair:
        f = cancel_periodic_stripes(f)[0].astype(np.float32)  # 2.14.8 — parasites secteur (VMC)
        if c is not None:
            f = repair_low_confidence(f, c)
            f = despeckle_unreliable(f, c)
        f = destripe_rows(f)
        med = cv2.medianBlur(np.clip(f, 0, 255).astype(np.uint8), 3).astype(np.float32)
        impulse = np.abs(f - med) > 60.0
        if c is not None:
            impulse &= c < 0.8  # un point isolé bien reçu (pointillé, ponctuation) est conservé
        f[impulse] = med[impulse]
    if denoise:
        f = denoise_nlm(f)
    if flatten and gentle is None:  # mélange ligne par ligne des deux rendus
        paper = flatten_paper(f)
        soft = soft_paper_tone(paper)
        hard = np.clip(tone_curve(sharpen_anisotropic(paper)), 0, 255).astype(np.uint8)
        if clean:
            hard = clean_background(hard)
        w = weight[:, None]
        out = np.clip(soft * (1.0 - w) + hard.astype(np.float32) * w, 0, 255).astype(np.uint8)
    else:
        if flatten and gentle:
            f = soft_paper_tone(flatten_paper(f))
        elif flatten:
            f = flatten_paper(f)
            f = sharpen_anisotropic(f)
            f = tone_curve(f)
        out = np.clip(f, 0, 255).astype(np.uint8)
        if clean and flatten and not gentle:
            out = clean_background(out)
    if CALM_BANDS and flatten and not binarize:
        out = calm_noisy_bands(out, a)
    if binarize:
        out = cv2.adaptiveThreshold(out, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C, cv2.THRESH_BINARY, 25, 10)
    return out


# 2.49.0 — encre des cartes fusionnées. La moyenne de plusieurs réceptions efface le bruit, mais un trait qui n'est pas tombé
# exactement au même point y devient gris pâle. Nuit du 29/12, carte H+24 de Northwood reçue trois fois : traits à mi-gris sur
# fond voilé. Le voile (moins de 25 niveaux) redevient blanc, et l'encre est ramenée au noir. Banc, fusions de trois
# réceptions : détails retrouvés inchangés à 0,6 point près (fading moyen, fort, bruit).
INK_VEIL = 25.0
INK_GAMMA = 0.7
INK_OK = 200.0  # encre déjà franche : carte laissée telle quelle


def fused_ink(img):
    a = np.asarray(img, dtype=np.uint8)
    if a.size == 0 or photographic_share(a) > 0.10:
        return a.copy()
    d = 255.0 - a.astype(np.float32)
    dark = d[d > 60.0]
    if len(dark) < 500:
        return a.copy()
    ink = float(np.percentile(dark, 75))
    if ink >= INK_OK:
        return a.copy()
    ink = max(ink, 110.0)
    k = np.clip((d - INK_VEIL) / (ink - INK_VEIL), 0.0, 1.0) ** INK_GAMMA * 235.0
    return np.clip(255.0 - np.where(d > ink, np.maximum(k, d), k), 0, 255).astype(np.uint8)


# 2.27.3 — « Affichage calme des bandes noyées » (réglage à cocher, désactivé par défaut). Choix de F4NMK le
# 13/12 après comparaison sur sa carte DDH3 de 22:11 : dans les bandes où le signal est noyé (bruit par ligne
# 20 à 30 sur 255, contre 4 à 8 dans les bandes lisibles), le rendu complet trace une grêle noire qui distrait
# l'œil ; ces lignes sont fondues dans un gris calme (débruitage fort), au prix des rares traits encore
# visibles. Les lignes lisibles ne sont pas touchées (bruit sous CALM_LO).
CALM_BANDS = False
CALM_LO = 14.0
CALM_SPAN = 12.0
CALM_MAX = 0.85


def set_calm_bands(active):
    global CALM_BANDS
    CALM_BANDS = bool(active)


def calm_noisy_bands(out_u8, raw_u8):
    """Fond les lignes noyées dans le bruit (bruit par ligne de l'image décodée > CALM_LO) dans une version
    fortement débruitée, d'autant plus que le bruit est fort (jusqu'à CALM_MAX)."""
    raw = np.asarray(raw_u8, np.uint8)
    out = np.asarray(out_u8, np.uint8)
    if raw.shape != out.shape or raw.ndim != 2 or len(raw) < 8:
        return out
    sg = row_noise_sigma(raw)
    w = np.clip((sg - CALM_LO) / CALM_SPAN, 0.0, CALM_MAX).astype(np.float32)
    if float(w.max()) <= 0.0:
        return out
    sm = cv2.fastNlMeansDenoising(raw, None, h=55.0, templateWindowSize=7, searchWindowSize=21).astype(np.float32)
    calm = soft_paper_tone(flatten_paper(sm))
    return np.clip(out.astype(np.float32) * (1.0 - w[:, None]) + calm * w[:, None], 0, 255).astype(np.uint8)


# 2.15.2 — restauration EN DIRECT par bande. L'aperçu était recalculé sur toute la carte reçue toutes les
# 25 lignes : 1,8 s pour 2400 lignes sur le banc, de plus en plus long au fil de la carte et sur le fil de
# l'interface. Toutes les étapes sont locales (noyaux ≤ 31 lignes) : on ne retraite que les dernières
# lignes avec un contexte de LIVE_CONTEXT lignes au-dessus, et on recolle la moitié basse du contexte
# (calculée la fois précédente sans les lignes du dessous). Coût constant (~0,1 s). L'image enregistrée
# en fin de carte reste restaurée d'un seul tenant.
LIVE_CONTEXT = 96


def restore_live_band(raw, conf, processed, line, step=25, context=LIVE_CONTEXT, restore=None, **kw):
    """Met à jour processed[:line] à partir de raw[:line] en ne retraitant que la fin. Renvoie la 1re ligne écrite."""
    line = int(min(line, len(raw), len(processed)))
    if line <= 0:
        return 0
    s0 = max(0, line - step - context)
    p0 = max(0, line - step - context // 2)
    c = None if conf is None else conf[s0:line]
    fn = restore if restore is not None else (lambda a, cc, _s0: restore_chart(a, cc, **kw))
    out = fn(raw[s0:line], c, s0)  # s0 : rang absolu de la 1re ligne (correction d'inclinaison)
    processed[p0:line] = out[p0 - s0 :]
    return p0


# ---------------------------------------------------------------------------------- recadrage
def find_wrap_cut(img, conf=None, min_width=40, block=50):
    """Colonne où couper la carte pour qu'aucun dessin ne soit replié d'un bord à l'autre.

    Une ligne WEFAX commence par 25 ms de blanc (≈ 90 px sur 1809) et la carte a en général une bordure
    blanche : il existe une bande de colonnes blanche sur toute la hauteur. On la cherche par vote de
    blocs de 50 lignes (une ligne bruitée ne casse pas la bande), puis on coupe en son MILIEU : rien
    n'est coupé dans le dessin, même quand la bande blanche est bien plus large que l'impulsion
    (carte « Sea Surface Temperatures » du 15/11 : bande de 490 px). Sans bande nette et constante
    (carte partielle, dessin jusqu'au bord), rien n'est proposé.

    Retourne (colonne de coupe, largeur de la bande, score 0..100) ou (None, 0, 0).
    """
    a = np.asarray(img, dtype=np.float32)
    if a.ndim != 2 or a.shape[0] < 2 * block:
        return None, 0, 0.0
    h, w = a.shape
    if conf is not None and np.shape(conf) == a.shape:
        c = np.asarray(conf, dtype=np.float32)
        c = c / 255.0 if c.max() > 1.5 else c
        good = c >= 0.5
    else:
        good = np.ones_like(a, dtype=bool)
    votes = np.zeros(w)
    n_blocks = 0
    for r0 in range(0, h - block + 1, block):
        s = a[r0 : r0 + block]
        g = good[r0 : r0 + block]
        # lignes de carte : assez de pixels fiables, un peu d'encre, pas une ligne de bruit (> 45 % sombre)
        dark = (s < 170).mean(axis=1)
        ok = (g.mean(axis=1) > 0.6) & (dark > 0.004) & (dark < 0.45)
        if ok.sum() < block // 3:
            continue
        n_blocks += 1
        col_white = ((s[ok] > 200) | ~g[ok]).mean(axis=0) >= 0.97
        tiled = np.tile(col_white.astype(np.uint8), 3)
        closed = cv2.morphologyEx(tiled[None, :], cv2.MORPH_CLOSE, np.ones((1, 5), np.uint8))[0][w : 2 * w]
        votes += closed
    if n_blocks < 4:
        return None, 0, 0.0
    frac = votes / n_blocks
    band = frac >= 0.75
    if band.all() or not band.any():
        return None, 0, 0.0
    start = int(np.argmin(band))
    runs, run_len, run_start = [], 0, None
    for k in range(1, w + 1):
        x = (start + k) % w
        if band[x]:
            if run_len == 0:
                run_start = x
            run_len += 1
        else:
            if run_len:
                runs.append((run_len, run_start))
            run_len = 0
    if run_len:
        runs.append((run_len, run_start))
    runs.sort(reverse=True)
    if not runs or runs[0][0] < min_width:
        return None, (runs[0][0] if runs else 0), 0.0
    best_len, best_start = runs[0]
    cut = (best_start + best_len // 2) % w
    support = float(np.mean(frac[[(best_start + k) % w for k in range(best_len)]]))
    score = 100.0 * min(1.0, best_len / 80.0) * support * min(1.0, n_blocks / 8.0)
    return int(cut), int(best_len), float(np.clip(score, 0.0, 99.0))


def trim_blank_rows(img, conf=None, keep=12, flat_std=5.0):
    """Retire les lignes uniformes (porteuse de repos) en tête et en queue ; garde `keep` lignes de marge.

    Ne touche jamais une ligne qui contient du dessin : seule une suite de lignes parfaitement uniformes
    aux extrémités est retirée. Retourne (premiere_ligne, derniere_ligne_exclue).
    """
    a = np.asarray(img, dtype=np.float32)
    n = a.shape[0]
    if n < 2 * keep + 10:
        return 0, n
    flat = (a.std(axis=1) < flat_std) | ((a < 170).mean(axis=1) < 0.0015)
    top = 0
    while top < n and flat[top]:
        top += 1
    bottom = n
    while bottom > top and flat[bottom - 1]:
        bottom -= 1
    if bottom - top < 40:
        return 0, n
    return max(0, top - keep), min(n, bottom + keep)


PULSE_PX = 90  # 5 % d'une ligne de 1809 points
PULSE_ROWS = 6     # lignes moyennées ensemble pour voir l'impulsion


def _pulse(rows, papier):
    """Impulsion blanche unique et étroite sur fond sombre partout ailleurs, dans la moyenne de quelques lignes : sa première
    colonne, ou None."""
    p = rows.mean(axis=0)
    w = len(p)
    c = np.convolve(np.concatenate([p, p[: PULSE_PX - 1]]), np.ones(PULSE_PX) / PULSE_PX, mode="valid")
    x = int(np.argmax(c))
    reste = np.roll(p, -x)[PULSE_PX + 20 : -20]
    pires = reste[: len(reste) // 60 * 60].reshape(-1, 60).mean(axis=1)
    mi = 0.5 * (float(c[x]) + float(reste.mean()))
    if float(c[x]) - float(reste.mean()) < 0.35 * papier or float(pires.max()) > mi:
        return None
    # bords : l'impulsion fait 90 points, pas une marge ni un aplat plus large
    clair = np.convolve(np.concatenate([p[-10:], p, p[:10]]), np.ones(21) / 21, mode="valid") > mi
    return x if 0.6 * PULSE_PX <= int(clair.sum()) <= 1.7 * PULSE_PX and w else None


def phasing_band(img, max_rows=200, min_rows=5):
    """Lignes de phasage en tête : (nombre de lignes à retirer, colonne où commence l'impulsion blanche, ou None).

    Ligne par ligne, le bruit cache le motif (fond noir, impulsion blanche de 5 %). Sur la moyenne de quelques lignes il ressort.
    La bande sombre est d'abord délimitée par le niveau moyen des lignes, puis n'est retirée que si l'impulsion s'y voit dans
    au moins la moitié des tranches (elle peut changer de place : le cadrage se corrige pendant le phasage). Une image sombre
    n'a pas cette impulsion."""
    a = np.asarray(img, np.float32)
    if a.ndim != 2 or len(a) < 100 or a.shape[1] < 8 * PULSE_PX:
        return 0, None
    lim = min(max_rows, len(a) // 2)
    fond = a[:lim].mean(axis=1)
    papier = float(np.median(a[lim:].mean(axis=1)))
    pad = np.pad(fond, 2, mode="edge")
    lisse = np.median(np.stack([pad[i : i + lim] for i in range(5)]), axis=0)
    sombre = float(lisse[:20].min())
    if sombre > 0.62 * papier:
        return 0, None
    seuil = 0.5 * (sombre + papier)
    noir = lisse < seuil
    depart = int(np.argmax(noir))
    if depart > 12:
        return 0, None
    fin, y, trou = depart, depart, 0
    while y < lim and trou <= 3:
        fin, trou = (y + 1, 0) if noir[y] else (fin, trou + 1)
        y += 1
    while fin > depart and fond[fin - 1] >= seuil:
        fin -= 1
    while fin < lim and fond[fin] < seuil:
        fin += 1
    if fin - depart < min_rows or fin + 9 > lim:
        return 0, None
    # le papier commence d'un coup après la bande ; une image satellite, elle, s'éclaircit peu à peu
    saut = float(np.median(fond[fin + 1 : fin + 9])) - float(np.median(fond[max(depart, fin - 8) : fin]))
    if saut < 0.6 * (papier - sombre):
        return 0, None
    vus = [_pulse(a[y0 : min(fin, y0 + PULSE_ROWS)], papier) for y0 in range(depart, max(depart + 1, fin - PULSE_ROWS + 1), 3)]
    if sum(v is not None for v in vus) < 0.5 * len(vus):
        return 0, None
    vus.append(_pulse(a[max(depart, fin - PULSE_ROWS) : fin], papier))
    # début de ligne : seulement si l'impulsion est restée au même endroit dans les trois dernières tranches
    x, w = vus[-1], a.shape[1]
    accord = len(vus) >= 3 and None not in vus[-3:] and all(abs((v - vus[-1] + w // 2) % w - w // 2) <= 12 for v in vus[-3:])
    return int(fin), (int(x) if accord else None)


def trim_phasing_rows(img, max_rows=200):
    """Lignes de phasage tracées en tête de carte (bande noire à impulsion blanche) : nombre de lignes à retirer, 0 sinon."""
    return phasing_band(img, max_rows)[0]


def find_clipped_edge(img, reach=60, block=60):
    """2.44.0 — Petite bande du bord droit repliée à gauche : décalage à appliquer (colonnes), ou None.

    Le phasage donne le début de ligne à quelques points près. Une carte DWD ordinaire a 165 colonnes de marge blanche à cet
    endroit et le reste ne se voit pas. Mais une image qui va jusqu'au bord (vœux du DWD du 27/12/2026, 21:29) laissait ses
    12 dernières colonnes à gauche de la feuille : des morceaux de lettres, coupés net à la même colonne sur toute la hauteur.
    On cherche cette coupure : de l'encre contre le bord gauche, qui s'arrête à la même colonne dans presque tous les blocs,
    suivie d'une marge blanche, et de l'encre aussi contre le bord droit (c'est la même image)."""
    a = np.asarray(img)
    if a.ndim != 2 or a.shape[0] < 4 * block or a.shape[1] < 4 * reach:
        return None
    ink = (cv2.medianBlur(np.clip(a, 0, 255).astype(np.uint8), 5) < 128).astype(np.float32)
    head = ink[:, : 2 * reach + 8]
    dens = head.mean(axis=0)
    best, cut = 0.0, None
    for x in range(4, reach + 1):
        left, right = float(dens[max(0, x - 8) : x].mean()), float(dens[x + 1 : x + 9].mean())
        margin = float(dens[x + 1 : x + 1 + reach].mean())
        if left >= 0.015 and left > 4.0 * right and left > 4.0 * margin and left - right > best:
            best, cut = left - right, x
    if cut is None or float(ink[:, -12:].mean()) < 0.3 * float(dens[:cut].mean()):
        return None
    seen = good = 0
    for r0 in range(0, len(a) - block + 1, block):
        part = head[r0 : r0 + block].mean(axis=0)
        if part[max(0, cut - 8) : cut].mean() < 0.03:
            continue
        seen += 1
        step = [part[max(0, x - 5) : x].mean() - part[x + 1 : x + 6].mean() for x in range(4, reach + 5)]
        good += abs(int(np.argmax(step)) + 4 - cut) <= 3
    return int(cut) + 2 if seen >= 3 and good >= 0.7 * seen else None


def find_frame_line(img, slope_px_per_line=0.0, search_frac=0.08, block=60):
    """2.9.7 — Trait de cadre gauche d'une carte dont le bord droit a été replié à gauche.

    Northwood (GYA) dessine jusque dans l'impulsion de phasage : la carte de 17:12 UTC du 19/11, calée sur
    le phasage, montrait les 82 derniers px de son bord droit À GAUCHE de son trait de cadre (la colonne 0
    était du dessin, continu avec la dernière colonne). Les cartes DWD, elles, commencent par une marge
    blanche : rien à faire.

    On cherche, dans les `search_frac` premiers pourcents (pente déjà compensée), une colonne nettement plus
    sombre que la médiane, étroite, présente au même endroit dans la plupart des blocs de lignes, avec du
    dessin (pas une marge blanche) à sa gauche. Retourne (colonne, score 0..100) ou (None, 0).
    """
    a = np.asarray(img, dtype=np.float32)
    if a.ndim != 2 or a.shape[0] < 4 * block:
        return None, 0.0
    h, w = a.shape
    if abs(slope_px_per_line) > 1e-6:
        a = a.copy()
        for r in range(h):
            s = int(round(r * slope_px_per_line))
            if s:
                a[r] = np.roll(a[r], -s)
    lim = max(20, int(search_frac * w))
    m = a.mean(axis=0)
    med = float(np.median(m))
    k = int(np.argmin(m[:lim]))
    if k < 12 or m[k] > 0.55 * med:
        return None, 0.0
    # étroit : à ±8 px, on retrouve le fond de la carte
    if min(m[max(0, k - 8)], m[min(w - 1, k + 8)]) < 0.8 * med:
        return None, 0.0
    # dessin à gauche du trait (pas une marge blanche ni une bande uniforme)
    left = a[:, : max(1, k - 3)]
    if left.mean() > 230.0 or left.std() < 35.0:
        return None, 0.0
    # présent au même endroit sur toute la hauteur
    hits = tot = 0
    for r0 in range(0, h - block + 1, block):
        tot += 1
        kk = int(np.argmin(a[r0 : r0 + block, :lim].mean(axis=0)))
        hits += abs(kk - k) <= 2
    support = hits / max(1, tot)
    if support < 0.7:
        return None, 0.0
    contrast = 1.0 - float(m[k]) / med
    score = 100.0 * support * min(1.0, contrast / 0.5)
    return k, float(np.clip(score, 0.0, 99.0))

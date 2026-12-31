"""Décodeur WEFAX à deux dimensions : la phase de l'onde et les lignes voisines, au lieu de la fréquence seule (2.52.0).

Physique. Un démodulateur FM mesure la vitesse de rotation de la phase, point par point : au niveau du bruit (S/N de 0 à 5 dB),
il perd des tours, et chaque tour perdu fait un point faux. Or l'émission porte bien plus d'information :
* l'émetteur ne coupe jamais son onde : à chaque point, la phase avance de +40° (blanc) ou de −40° (noir), jamais autre chose. Une
  suite de points n'est possible que si toutes ses phases s'enchaînent ;
* une carte au trait est surtout blanche, et une ligne ressemble à ses voisines, alors que le bruit n'a pas de mémoire.

Méthode. Pour chaque ligne, toutes les suites blanc / noir et toutes les phases (pas de 10°) sont pesées ensemble, dans les deux sens
(algorithme avant-arrière). Il en sort, pour chaque point, le rapport de vraisemblance du blanc et du noir. Trois tours : le premier
sans aide, les suivants avec l'indice des lignes du dessus et du dessous, et une force du signal et du bruit remesurée le long de la
carte (fading). Les bouffées du parasite du secteur (dsp/mains_noise.py) pèsent moins, à l'instant où elles arrivent.

Ce que cela suppose : 120 lignes par minute et deux niveaux (carte au trait, pas une image satellite en gris). Avec des échos, les
trajets sont d'abord séparés (dsp/multipath.py) : un seul trajet doit rester.

Mesures (30/12/2026, dessin connu, S/N dans 3 kHz, ressemblance sur 100, décodage 2.51 → celui-ci) : 8 dB 96 → 99,9 ; 3 dB 94 → 99 ;
0 dB avec parasite du secteur 82 → 93 ; −3 dB 74 → 86. Son réel : DDH3 du 27/12 jugé contre la même carte reçue nette, 81 → 83.
"""

import time

import cv2
import numpy as np
from scipy import fft as sp_fft
from scipy import signal as sp_signal

LINE_PX = 1809
CENTER_HZ = 1900.0
HALF_STEP = 2  # demi-avance de phase par point, en pas de la grille
ROUNDS = 3
MARGIN = 60  # points repris de la ligne d'avant et d'après : la suite ne s'arrête pas au bord
GROUP = 160  # lignes calculées ensemble
P_WHITE_BLACK, P_BLACK_WHITE = 0.02, 0.12  # une carte au trait : longs blancs, traits courts
DRIFT = 0.02  # la phase peut glisser d'un pas de grille : fading et décalage Doppler
GAIN_MAX = 8.0
WINDOW_PX = 361  # 0,1 s : suivi de la force et de la phase
NEIGHBOUR = 0.8  # poids de l'indice des lignes voisines


def _smooth(x, k):
    h = np.hanning(k + 2)[1:-1]
    return sp_signal.fftconvolve(x, h / h.sum(), "same")


def white_tone(y, fs, deviation_hz, reach_hz=40.0):
    """Fréquence du blanc, la plus fréquente d'une carte au trait : sommet du spectre moyen autour de sa place prévue."""
    n = min(len(y), int(fs))
    f, p = sp_signal.welch(y, fs, nperseg=n, noverlap=n // 2)
    p = np.convolve(p, np.hanning(7), "same")
    near = np.abs(f - CENTER_HZ - deviation_hz) < reach_hz
    return float(f[near][np.argmax(p[near])])


TUNE_STEP_HZ = 5.0
TUNE_JUMP = 60.0  # prix d'un changement d'accord : une bande noire ou un creux de fading ne doivent pas en créer un
TUNE_MIN_HZ = 30.0  # en dessous, l'accord est tenu pour constant et le son n'est pas touché


def tuning_offsets(lines, fs, shift):
    """2.52.1 — écart d'accord de chaque ligne (Hz) si le VFO a bougé pendant la carte, sinon None.

    Le 30/12 à 22:06 (DDH3), le VFO a été tourné pendant la carte puis laissé 100 Hz à côté : le décodeur n'avait qu'un accord pour
    toute la carte, et la fin est sortie grise. On suit donc le blanc de ligne en ligne : chaque ligne vote pour l'écart où tombe
    sa puissance (blanc, et un peu noir), et changer d'écart coûte cher."""
    from wefax_station.dsp.multipath import DEVIATION

    dev = DEVIATION.get(int(round(float(shift))), float(shift) / 2.0)
    n = int(min(len(a) for a in lines))
    if len(lines) < 16 or n < 0.3 * fs:
        return None
    size = int(2 ** np.ceil(np.log2(n)))
    step = fs / size
    kernel = np.hanning(max(3, int(round(24.0 / step))) + 2)[1:-1]
    freqs = np.arange(-1500.0, 1200.0 + 1, TUNE_STEP_HZ)
    white, black = CENTER_HZ + dev + freqs, CENTER_HZ - dev + freqs
    ok = (white > 700.0) & (white < min(3400.0, fs / 2 - 50))
    freqs, white, black = freqs[ok], white[ok], black[ok]
    f = np.arange(size // 2 + 1) * step
    window = np.hanning(n)
    score = np.empty((len(lines), len(freqs)))
    for k, a in enumerate(lines):
        p = np.convolve(np.abs(np.fft.rfft(np.asarray(a[:n], np.float64) * window, size)) ** 2, kernel, "same")
        band = p[(f > 300) & (f < 3300)].mean() + 1e-12
        power = np.interp(white, f, p) + 0.3 * np.where(black > 200, np.interp(black, f, p), 0.0)
        score[k] = np.log(power / band + 0.3)
    # meilleur chemin : rester (à un pas près) est gratuit, sauter coûte TUNE_JUMP
    best = score[0] - np.where(np.abs(freqs) < TUNE_MIN_HZ, 0.0, TUNE_JUMP)
    back = np.empty((len(lines), len(freqs)), np.int32)
    idx = np.arange(len(freqs))
    for k in range(1, len(lines)):
        top = int(np.argmax(best))
        left, right = np.roll(best, 1), np.roll(best, -1)
        left[0] = right[-1] = -np.inf
        options = np.stack([best, left - 1.0, right - 1.0, np.full_like(best, best[top] - TUNE_JUMP)])
        pick = np.argmax(options, axis=0)
        back[k] = np.choose(pick, [idx, idx - 1, idx + 1, np.full_like(idx, top)])
        best = options[pick, idx] + score[k]
    path = np.empty(len(lines), np.int32)
    path[-1] = int(np.argmax(best))
    for k in range(len(lines) - 1, 0, -1):
        path[k - 1] = back[k, path[k]]
    offsets = freqs[path]
    if np.ptp(offsets) < TUNE_MIN_HZ and np.abs(offsets).max() < TUNE_MIN_HZ + 10:
        return None
    # chaque palier est mesuré finement sur tout son son
    cuts = [0] + [k for k in range(1, len(offsets)) if abs(offsets[k] - offsets[k - 1]) > 2 * TUNE_STEP_HZ] + [len(offsets)]
    for a, b in zip(cuts[:-1], cuts[1:]):
        middle = float(np.median(offsets[a:b]))
        if b - a >= 6:
            part = np.concatenate([np.asarray(x, np.float64) for x in lines[a:b]])
            middle = white_tone(part, fs, dev + middle, reach_hz=20.0) - CENTER_HZ - dev
        offsets[a:b] = middle
    return offsets if np.ptp(offsets) >= TUNE_MIN_HZ or np.abs(offsets).max() >= TUNE_MIN_HZ else None


def retune(lines, fs, offsets):
    """Ramène chaque ligne à l'accord juste : le son est décalé en fréquence, sans saut de phase."""
    y = np.concatenate([np.asarray(a, np.float64) for a in lines])
    sizes = [len(a) for a in lines]
    phase = np.cumsum(np.repeat(np.asarray(offsets, np.float64), sizes)) * 2.0 * np.pi / fs
    out = np.real(sp_signal.hilbert(y, sp_fft.next_fast_len(len(y)))[: len(y)] * np.exp(-1j * phase))
    if np.asarray(lines[0]).dtype == np.int16:
        out = np.clip(np.round(out), -32768, 32767).astype(np.int16)
    return np.split(out, np.cumsum(sizes)[:-1])


def _pixels(y, fs, f0, sizes):
    """Bande de base : un échantillon au milieu de chaque point de chaque ligne."""
    z = np.asarray(y, np.float64) * np.exp(-2j * np.pi * f0 / fs * np.arange(len(y)))
    z = 2.0 * sp_signal.fftconvolve(z, sp_signal.firwin(101, 1500.0, fs=fs), "same")
    z = sp_signal.resample_poly(z, 4, 1)
    sizes = np.asarray(sizes, np.float64)
    starts = np.concatenate([[0.0], np.cumsum(sizes)[:-1]])
    p = ((starts[:, None] + (np.arange(LINE_PX) + 0.5) / LINE_PX * sizes[:, None]) * 4.0).ravel()
    i = np.clip(p.astype(np.int64), 0, len(z) - 2)
    f = p - i
    return (z[i] * (1.0 - f) + z[i + 1] * f).astype(np.complex64), np.minimum((p / 4.0).astype(np.int64), len(y) - 1)


def _forward_backward(z, gain, prior, m):
    """Log-cote du blanc et phase moyenne de chaque point d'un groupe de lignes (lignes, points)."""
    b, t_max = z.shape
    ang = np.exp(-2j * np.pi * np.arange(m) / m).astype(np.complex64)
    g = (z[:, :, None] * ang[None, None, :]).real * gain[:, :, None]
    g -= g.max(axis=2, keepdims=True)
    g = np.exp(np.maximum(g, -16.0)).astype(np.float32)  # plancher : ni zéro ni nombres dénormalisés (100 fois plus lents)
    pw = 1.0 / (1.0 + np.exp(-prior))
    pi = np.stack([1.0 - pw, pw], axis=2).astype(np.float32)
    pi /= pi.max(axis=2, keepdims=True)
    move = np.array([[1 - P_BLACK_WHITE, P_BLACK_WHITE], [P_WHITE_BLACK, 1 - P_WHITE_BLACK]], np.float32)  # de → vers, 0 noir
    idx, sign = np.arange(m), (-1, 1)
    src = [[(idx - HALF_STEP * (sign[p] + sign[q])) % m for q in (0, 1)] for p in (0, 1)]
    dst = [[(idx + HALF_STEP * (sign[p] + sign[q])) % m for q in (0, 1)] for p in (0, 1)]
    left, right = (idx - 1) % m, (idx + 1) % m

    def drift(a):
        return (1.0 - 2.0 * DRIFT) * a + DRIFT * (a[:, :, left] + a[:, :, right])

    forward = np.empty((t_max, 2, b, m), np.float32)
    a = np.full((2, b, m), 1.0 / (2 * m), np.float32)
    for t in range(t_max):
        a = drift(a)
        n = np.empty_like(a)
        for q in (0, 1):
            n[q] = (a[0][:, src[0][q]] * move[0, q] + a[1][:, src[1][q]] * move[1, q]) * g[:, t] * pi[:, t, q][:, None]
        n /= n.sum(axis=(0, 2), keepdims=True)
        n += 1e-9
        forward[t] = a = n
    back = np.ones((2, b, m), np.float32)
    llr, phase = np.empty((b, t_max), np.float32), np.empty((b, t_max), np.complex64)
    turn = np.conj(ang)
    for t in range(t_max - 1, -1, -1):
        both = forward[t] * back
        black, white = both[0].sum(axis=1), both[1].sum(axis=1)
        llr[:, t] = np.log((white + 1e-12) / (black + 1e-12))
        phase[:, t] = ((both[0] + both[1]) @ turn) / (black + white + 1e-30)
        x = back * g[:, t][None]
        x0, x1 = x[0] * pi[:, t, 0][:, None], x[1] * pi[:, t, 1][:, None]
        n = np.empty_like(back)
        for p in (0, 1):
            n[p] = x0[:, dst[p][0]] * move[p, 0] + x1[:, dst[p][1]] * move[p, 1]
        n = drift(n)
        back = n / n.max(axis=(0, 2), keepdims=True) + 1e-9
    return llr, phase


def _from_neighbours(llr):
    """Indice des lignes voisines (deux au-dessus, deux au-dessous), élargi de côté pour les traits obliques."""
    v = np.tanh(np.clip(llr, -12.0, 12.0) / 2.0)
    out = np.zeros_like(v)
    for d, weight, kernel in ((1, 1.0, (0.25, 0.5, 0.25)), (2, 0.35, (0.1, 0.2, 0.4, 0.2, 0.1))):
        near = np.zeros_like(v)
        near[d:] += v[:-d]
        near[:-d] += v[d:]
        out += weight * sp_signal.convolve(near, np.array(kernel, v.dtype)[None, :], "same")
    return NEIGHBOUR * out


def decode(lines, fs, shift, noise=None, rounds=ROUNDS, cancel=None):
    """Lignes audio d'une carte au trait → (log-cotes du blanc (lignes, 1809), bilan). None si l'arrêt est demandé.

    `noise` : bruit relatif connu à chaque échantillon, ligne par ligne (dsp/mains_noise.relative_noise)."""
    from wefax_station.dsp.multipath import DEVIATION

    def stop():
        if cancel is None:
            return False
        time.sleep(0.002)  # la réception en cours et l'interface passent avant
        return bool(cancel())

    sizes = [len(a) for a in lines]
    y = np.concatenate([np.asarray(a) for a in lines])
    y = y / 32768.0 if y.dtype == np.int16 else y.astype(np.float64)
    h, w, n = len(lines), LINE_PX, len(lines) * LINE_PX
    rate = n / (len(y) / float(fs))  # points par seconde
    dev = DEVIATION.get(int(round(float(shift))), float(shift) / 2.0)
    m = int(round(2 * HALF_STEP * rate / dev))  # pas de grille par tour
    white = white_tone(y, fs, dev)
    # l'oscillateur est placé pour que le blanc tombe exactement sur la grille
    z, at = _pixels(y, fs, white - 2 * HALF_STEP / m * rate, sizes)
    rel = np.ones(n)
    if noise is not None:
        rel = np.maximum(_smooth(np.concatenate(noise).astype(np.float64), max(3, int(0.0008 * fs)) | 1)[at], 0.5)
    p2 = np.maximum(_smooth(np.abs(z) ** 2, 5 * WINDOW_PX), 1e-12)
    p4 = _smooth(np.abs(z) ** 4, 5 * WINDOW_PX)
    # onde d'amplitude constante dans du bruit : ses moments d'ordre 2 et 4 donnent la force de chacun
    power = np.sqrt(np.clip(2.0 * p2**2 - p4, (0.15 * p2) ** 2, None))
    spread = np.maximum(p2 - power, 0.03 * p2) / float(np.mean(rel))
    llr = own = None
    pad = np.zeros(MARGIN, np.float32)
    for k in range(rounds):
        gain = np.minimum(2.0 * np.sqrt(power) / (spread * rel), GAIN_MAX / np.sqrt(p2)).astype(np.float32)
        prior = np.zeros((h, w), np.float32) if own is None else _from_neighbours(own).astype(np.float32)
        zp, gp = np.concatenate([pad, z, pad]).astype(np.complex64), np.concatenate([pad, gain, pad])
        pp = np.concatenate([pad, prior.ravel(), pad])
        llr, phase = np.empty((h, w), np.float32), np.empty((h, w), np.complex64)
        for g0 in range(0, h, GROUP):
            if stop():
                return None
            rows = range(g0, min(h, g0 + GROUP))
            part = [np.stack([v[r * w : (r + 1) * w + 2 * MARGIN] for r in rows]) for v in (zp, gp, pp)]
            a, b = _forward_backward(*part, m)
            llr[g0 : g0 + len(rows)], phase[g0 : g0 + len(rows)] = a[:, MARGIN:-MARGIN], b[:, MARGIN:-MARGIN]
        own = llr - prior  # ce que la ligne dit elle-même : l'indice ne doit pas lui revenir en écho
        s = phase.ravel()
        power = np.abs(_smooth(z * np.conj(s), WINDOW_PX)) ** 2
        spread = np.maximum(_smooth((np.abs(z) ** 2 - power) / rel, 3 * WINDOW_PX), 0.02 * p2)
    snr = float(10.0 * np.log10(np.median(power / (spread * float(np.mean(rel))))))
    return llr, {"blanc_hz": round(white, 1), "sn_points_db": round(snr, 1)}


# ------------------------------------------------------------------------------------------ ce que valent les log-cotes
# Le décodeur est trop sûr de lui, surtout du blanc : au banc avec fading, un point annoncé blanc à 5 est noir une fois sur quatre.
# Log-cote annoncée → apport réel, a priori retiré (2 dessins, fading moyen, 3 dB avec parasite du secteur et 8 dB)
SCALE_L = np.array([-30.0, -14.0, -5.0, 0.0, 2.0, 5.0, 14.0, 24.0, 30.0])
SCALE_V = np.array([-5.3, -3.2, -2.6, -2.1, -1.8, -1.1, 0.5, 3.6, 5.0])
WHITE_PRIOR = 2.1  # log-cote du blanc sur une carte au trait : comptée une seule fois, même quand on additionne des réceptions
CONTRAST = 1.25


def calibrate(llr):
    return np.interp(np.clip(np.nan_to_num(np.asarray(llr, np.float32)), -30, 30), SCALE_L, SCALE_V).astype(np.float32)


def render(evidence):
    """Image 0..255 à partir d'apports étalonnés (une réception, ou la somme de plusieurs)."""
    x = np.clip(CONTRAST * (np.asarray(evidence, np.float32) + WHITE_PRIOR), -30.0, 30.0)
    return np.clip(np.round(255.0 / (1.0 + np.exp(-x))), 0, 255).astype(np.uint8)


DASH_PX = 7


def ink(image):
    """Carte à lire : papier franchement blanc (les doutes légers font des stries grises) et traits pâles renforcés. L'image
    archivée « décodée » garde les nuances.

    Un tiret gris d'une seule ligne, long de DASH_PX points ou plus et sans rien au-dessus ni au-dessous, vient d'un instant
    brouillé : il est effacé. Les traits noirs et les pointillés restent."""
    page = np.round(255.0 * np.clip(np.asarray(image, np.float32) / 215.0, 0.0, 1.0) ** 1.8).astype(np.uint8)
    near = np.pad(cv2.erode(page, np.ones((1, 5), np.uint8)), ((1, 1), (0, 0)), constant_values=255)
    alone = (np.minimum(near[:-2], near[2:]) > 200) & (page > 60) & (page < 255)
    dash = cv2.morphologyEx(alone.astype(np.uint8), cv2.MORPH_OPEN, np.ones((1, DASH_PX), np.uint8))
    page[dash > 0] = 255
    return page


def certainty(evidence):
    """Confiance 0..255 : à quel point le noir ou le blanc est tranché. 128 : cinq chances contre une ; un passage sans signal,
    blanc par défaut, reste en dessous."""
    x = np.abs(np.asarray(evidence, np.float32) + WHITE_PRIOR)
    return np.clip(np.round(80.0 * x), 0, 255).astype(np.uint8)


def row_weight(llr, low=6.0, high=12.0):
    """Poids de chaque ligne, 0 à 1. Sans signal, le décodeur annonce |L| voisin de 9 (le blanc par défaut) ; avec, 15 à 25."""
    a = np.abs(np.clip(np.nan_to_num(np.asarray(llr, np.float32)), -30, 30)).mean(axis=1)
    a = np.convolve(np.pad(a, 1, mode="edge"), np.ones(3) / 3.0, "valid")
    return np.clip((a - low) / (high - low), 0.0, 1.0).astype(np.float32)


def to_u8(llr):
    """Log-cotes sur 8 bits : image « _llr.png » gardée à côté de la carte, pour la fusion des rediffusions."""
    return (np.round(np.clip(np.nan_to_num(np.asarray(llr, np.float32)), -30, 30)) * 4.0 + 128.0).astype(np.uint8)


def from_u8(img):
    return (np.asarray(img, np.float32) - 128.0) / 4.0

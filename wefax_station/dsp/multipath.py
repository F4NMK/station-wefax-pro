"""Échos de propagation : séparer les trajets et les remettre ensemble (2.43.0).

Physique. L'émetteur envoie une amplitude constante et deux fréquences (blanc, noir). L'ionosphère en rend plusieurs copies :
un bond, deux bonds…, décalées de 0,5 à 2 ms, chacune avec sa force et sa phase, qui varient lentement (0,3 à 0,5 Hz mesurés
sur DDK3 et DDH3 le 27/12/2026). Reçu : z(t) = a1(t)·s(t) + a2(t)·s(t − τ) + bruit. Dans une plage blanche, les deux copies
portent la même fréquence : rien ne se voit, sinon le niveau. À chaque trait, pendant τ, l'une dit « noir » et l'autre « blanc » ;
un démodulateur FM suit la plus forte des deux, et le bord du trait saute de τ (1 ms = 3,6 points) quand elles se relaient.
Aucun filtre ni aucune AGC ne peut le corriger ; connaître a1, a2 et τ, si.

Méthode, en quatre temps :
1. fréquence exacte de l'émission : pente de phase du canal une fois les points noirs et blancs enlevés ;
2. détecteur de séquence (Viterbi) : parmi les suites de points possibles, la plus vraisemblable compte tenu des deux trajets ;
   chaque hypothèse suit son propre canal ;
3. chaque trajet est isolé en retranchant l'autre, reconstruit d'après la suite trouvée, puis tous deux sont remis à l'heure et en
   phase et additionnés en proportion de leur force : l'écho n'est pas jeté, il renforce le signal ;
4. le signal à un seul trajet ainsi obtenu repasse dans le décodeur habituel.

Valable pour les cartes au trait (deux niveaux), pas pour les images satellite en gris.
"""

import time

import numpy as np
from scipy import signal as sp_signal

PIX_PER_LINE = 1809
LINE_S = 0.5
FP = PIX_PER_LINE / LINE_S  # points par seconde
CENTER_HZ = 1900.0
DEPTH = 63  # recul de décision, en points
FS = 11025
# excursion réelle : DWD 421 Hz mesurés pour 425 annoncés ; Northwood 403 pour 400
DEVIATION = {850: 421.0, 800: 402.0}
DELAYS_PX = (2.6, 3.4, 4.2, 5.0, 5.8, 6.6, 7.4)  # 0,7 à 2,05 ms


def _baseband(y, fs, shift_hz=0.0):
    n = len(y)
    z = np.asarray(y, np.float64) * np.exp(-2j * np.pi * (CENTER_HZ + shift_hz) / fs * np.arange(n))
    return 2.0 * sp_signal.fftconvolve(z, sp_signal.firwin(101, 1450.0, fs=fs), "same")


def _pixels(y, fs):
    """Bande de base, un échantillon par point, pris au centre du point ; puissance ramenée à 1 (moyenne sur 2 s)."""
    z = _baseband(y, fs)
    zz = sp_signal.resample_poly(z, 4, 1)
    n = int(len(y) * FP / fs)
    p = (np.arange(n) + 0.5) * fs / FP * 4.0
    i = np.minimum(p.astype(np.int64), len(zz) - 2)
    f = p - i
    z = zz[i] * (1.0 - f) + zz[i + 1] * f
    k = min(int(2.0 * FP), max(3, n // 2))
    m = sp_signal.fftconvolve(np.abs(z) ** 2, np.ones(k) / k, "same")
    return (z / np.sqrt(np.maximum(m, 1e-12))).astype(np.complex64)


def detect(z, dev, delays, mu, s2, a0, trans_cost=3.0, cancel=None):
    """Suites de points les plus vraisemblables pour des morceaux traités ensemble. z : (morceaux, points).

    Renvoie (points 0/1, canal retenu (trajets, morceaux, points), coût moyen par morceau)."""
    z = np.atleast_2d(np.asarray(z, np.complex64))
    nb, n = z.shape
    nk = len(delays)
    m = max(3, int(np.ceil(max(delays))) + 1)
    ns = 1 << m
    dp = 2.0 * np.pi * float(dev) / FP
    # déphasage de chaque retard pour chaque suite de m+1 points (bit 0 = point courant)
    rot = np.ones((nk, 2 * ns), np.complex64)
    for e in range(2 * ns):
        for k, d in enumerate(delays):
            th, rem, seg, b = 0.0, float(d), 0.5, 0
            while rem > 1e-6 and b <= m:
                u = min(rem, seg)
                th += u * (dp if (e >> b) & 1 else -dp)
                rem -= u
                seg = 1.0
                b += 1
            rot[k, e] = np.exp(-1j * th)
    st = np.arange(ns)
    cur, prv = st & 1, (st >> 1) & 1
    prev = (st >> 1, (st >> 1) | (ns >> 1))
    step = np.exp(0.5j * dp * ((2 * cur - 1) + (2 * prv - 1))).astype(np.complex64)
    # phase portée par l'hypothèse : r[o] = déphasage du point × déphasage du retard
    r = [np.stack([rot[k][st + o * ns] * step for k in range(nk)])[:, None, :] for o in (0, 1)]
    pay = (np.float32(trans_cost) * (cur != prv)).astype(np.float32)
    is2 = np.float32(1.0 / s2)
    mu = np.float32(mu)
    cost = np.full((nb, ns), 50.0, np.float32)
    cost[:, -1] = 0.0
    ph = np.ones((nb, ns), np.complex64)
    a = np.zeros((nk, nb, ns), np.complex64)
    a[:] = np.asarray(a0, np.complex64)[:, None, None]
    hist = np.full((nb, ns), np.uint64(2**64 - 1), np.uint64)
    one, dep = np.uint64(1), np.uint64(DEPTH)
    curu = cur.astype(np.uint64)[None, :]
    bits = np.ones((nb, n), np.uint8)
    chan = np.zeros((nk, nb, n), np.complex64)
    total = np.zeros(nb)
    line = np.arange(nb)
    best = np.zeros(nb, np.int64)
    for t in range(n):
        if cancel is not None and t % 50 == 0:
            time.sleep(0.001)  # la réception en cours et l'interface passent avant
            if t % 4000 == 0 and cancel():
                return None
        zt = z[:, t][:, None]
        res = []
        for o in (0, 1):
            q = prev[o]
            po = ph[:, q]
            ao = a[:, :, q]
            s = r[o] * po  # signal émis, vu par chaque trajet
            err = zt - (ao * s).sum(axis=0)
            res.append((cost[:, q] + (err.real**2 + err.imag**2) * is2 + pay, po, ao, s, err, hist[:, q]))
        w = res[1][0] < res[0][0]
        cost = np.where(w, res[1][0], res[0][0])
        ph = np.where(w, res[1][1], res[0][1]) * step
        s = np.where(w, res[1][3], res[0][3])
        a = np.where(w, res[1][2], res[0][2]) + mu * np.where(w, res[1][4], res[0][4]) * np.conj(s)
        hist = (np.where(w, res[1][5], res[0][5]) << one) | curu
        best = np.argmin(cost, axis=1)
        low = cost[line, best]
        total += low
        cost -= low[:, None]
        if t >= DEPTH:
            bits[:, t - DEPTH] = (hist[line, best] >> dep) & one
        chan[:, :, t] = a[:, line, best]
        if t % 512 == 0:
            ph /= np.abs(ph)
    h = hist[line, best]
    for d in range(min(DEPTH, n)):
        bits[:, n - 1 - d] = (h >> np.uint64(d)) & one
    return bits, chan, total / n


def _pieces(n, count, margin):
    """Morceaux de même longueur qui se recouvrent de `margin` points (mise en route du suivi)."""
    count = max(1, min(count, n // (4 * margin) if margin else count))
    size = int(np.ceil(n / count)) + margin
    return [max(0, min(int(i * n / count) - margin, n - size)) for i in range(count)], min(size, n)


def fine_tune(z, dev, rounds=2):
    """Écart de fréquence restant (Hz) : pente de phase du canal une fois les points enlevés."""
    lag, tot = 181, 0.0
    n = z.shape[1]
    t = np.arange(n)
    for _ in range(rounds):
        out = detect(z, dev, (0.0,), 0.03, 0.4, (0.6,))
        a = out[1][0]
        d = np.sum(a[:, lag:] * np.conj(a[:, :-lag]))
        df = float(np.angle(d)) * FP / (2.0 * np.pi * lag)
        z = (z * np.exp(-2j * np.pi * df / FP * t)).astype(np.complex64)
        tot += df
    return tot


def _amplitudes(z, s, fs, window_s=0.15, step=8, ridge=0.02):
    """Force et phase de chaque trajet au cours du temps : moindres carrés sur une fenêtre glissante."""
    k = (int(window_s * fs) // step) | 1
    h = np.hanning(k + 2)[1:-1]
    h /= h.sum()
    nk, n = s.shape
    m = n // step

    def smooth(q):
        return sp_signal.fftconvolve(q[: m * step].reshape(m, step).mean(axis=1), h, "same")

    gram = np.zeros((m, nk, nk), complex)
    rhs = np.zeros((m, nk), complex)
    for i in range(nk):
        rhs[:, i] = smooth(np.conj(s[i]) * z)
        for j in range(nk):
            gram[:, i, j] = smooth(np.conj(s[i]) * s[j])
    a = np.linalg.solve(gram + ridge * np.eye(nk), rhs[..., None])[..., 0]
    x, t = (np.arange(m) + 0.5) * step, np.arange(n)
    return np.stack([np.interp(t, x, a[:, i].real) + 1j * np.interp(t, x, a[:, i].imag) for i in range(nk)])


def _advance(x, samples):
    f = np.fft.fftfreq(len(x))
    return np.fft.ifft(np.fft.fft(x) * np.exp(2j * np.pi * f * samples))


def recombine(y, fs, offset_hz, phase, delays, first=0):
    """Audio à un seul trajet et force moyenne de chaque trajet. `phase` : phase émise à chaque limite de point, pour toute la
    carte ; `first` : rang du premier échantillon de `y` dans la carte."""
    n = len(y)
    z = _baseband(y, fs, offset_hz)
    z /= np.sqrt(np.mean(np.abs(z) ** 2)) + 1e-12
    p = (first + np.arange(n)) * FP / fs
    lo = max(0, int(p[0]) - 12)
    hi = min(len(phase), int(p[-1]) + 3)
    x, g = np.arange(lo, hi), phase[lo:hi]
    s = np.stack([np.exp(1j * np.interp(p - d, x, g)) for d in delays])
    a = _amplitudes(z, s, fs)
    out = np.zeros(n, complex)
    for i, d in enumerate(delays):
        alone = z - sum(a[j] * s[j] for j in range(len(delays)) if j != i)
        out += _advance(np.conj(a[i]) * alone, d * fs / FP)
    e = np.abs(out)
    out /= sp_signal.fftconvolve(e, np.ones(4001) / 4001.0, "same") + 1e-9
    audio = 0.3 * np.real(out * np.exp(2j * np.pi * CENTER_HZ / fs * (first + np.arange(n))))
    return audio, (np.abs(a) ** 2).mean(axis=1)


def _cut(z, starts, size):
    return np.stack([z[s : s + size] for s in starts])


def choose_delay(z, dev, pieces=12, s2=0.2, cancel=None):
    """Retard le plus vraisemblable. Renvoie (retard en points, coût à un trajet, coût à deux trajets, bruit, creux).

    Le creux est la baisse du coût à ce retard par rapport aux retards éloignés : un vrai écho n'explique le signal qu'à SON
    retard ; quand le modèle gagne un peu partout pareil, il ne fait que suivre le bruit."""
    size = int(min(len(z), 3.0 * FP))
    starts = np.unique(np.linspace(0, len(z) - size, min(pieces, max(1, len(z) // size))).astype(int))
    part = _cut(z, starts, size)
    one = detect(part, dev, (0.0,), 0.02, s2, (0.6,), cancel=cancel)
    if one is None:
        return None
    noise = float(np.clip(s2 * np.median(one[2]), 0.05, 0.6))
    base = float(np.mean(detect(part, dev, (0.0,), 0.02, noise, (0.6,))[2]))
    costs = []
    for d in DELAYS_PX:
        out = detect(part, dev, (0.0, d), 0.006, noise, (0.6, 0.1), cancel=cancel)
        if out is None:
            return None
        costs.append(float(np.mean(out[2])))
    k = int(np.argmin(costs))
    d = DELAYS_PX[k]
    far = [c for x, c in zip(DELAYS_PX, costs) if abs(x - d) >= 1.5]
    dip = 1.0 - costs[k] / max(float(np.median(far)), 1e-9)
    if 0 < k < len(costs) - 1:  # sommet de la parabole
        a, b, c = costs[k - 1 : k + 2]
        if a + c - 2 * b > 1e-9:
            d += 0.5 * (a - c) / (a + c - 2 * b) * (DELAYS_PX[1] - DELAYS_PX[0])
    return float(d), base, costs[k], noise, dip


def settle(bits, d, rounds=2, blocks=4):
    """Remet à leur place les courts passages où le détecteur a pris l'écho pour le trajet principal (creux profond de l'un des
    deux). Le saut ne peut valoir que ± le retard : chaque quart de ligne est comparé, à ces trois places, à la moyenne des
    lignes voisines ; un changement de place coûte, pour ne pas suivre le bruit. Renvoie (points, part déplacée)."""
    k = int(round(d))
    w = PIX_PER_LINE
    n = len(bits) // w
    if n < 12 or k < 1:
        return bits, 0.0
    size = w // blocks
    m = n * w // size
    place = np.zeros(m, int)
    out = bits.copy()
    shifts = (-k, 0, k)
    for _ in range(rounds):
        im = out[: n * w].reshape(n, w).astype(np.float32)
        near = np.zeros_like(im)
        for v in range(1, 6):
            for u in (-v, v):
                near += np.roll(im, u, axis=0) / v
        near = np.diff(near.ravel(), prepend=0.0)  # les bords des traits seulement
        gain = np.zeros((m, 3), np.float32)
        for c, s in enumerate(shifts):
            e = np.diff(np.roll(out, -s).astype(np.float32), prepend=0.0)[: m * size]
            gain[:, c] = (e * near[: m * size]).reshape(m, size).sum(axis=1)
        gain -= gain[:, 1:2]
        cost = 0.25 * float(np.mean(np.abs(near)) * size) + 8.0
        score = np.array([-1e9, 0.0, -1e9])
        back = np.zeros((m, 3), int)
        for t in range(m):
            move = score[:, None] - cost * np.abs(np.arange(3)[:, None] - np.arange(3)[None, :])
            back[t] = np.argmax(move, axis=0)
            score = move[back[t], range(3)] + gain[t]
        c = int(np.argmax(score))
        way = np.zeros(m, int)
        for t in range(m - 1, -1, -1):
            way[t] = c
            c = back[t, c]
        if not np.any(way != 1):
            break
        moved = {c: np.roll(out, -s) for c, s in enumerate(shifts)}
        new = out.copy()
        for c in (0, 2):
            sel = np.repeat(way == c, size)
            new[: m * size][sel] = moved[c][: m * size][sel]
        out = new
        place += way != 1
    return out, float(np.mean(place > 0))


def separate(y, fs, shift=850, cancel=None, piece_s=12.0, delay=None, only_if_worthwhile=False):
    """Audio d'une carte → (audio à un seul trajet, bilan). (None, bilan) si l'arrêt est demandé ou la durée trop courte."""
    y = np.asarray(y, np.float64)
    if y.size and np.max(np.abs(y)) > 2.0:
        y = y / 32768.0
    dev = DEVIATION.get(int(round(float(shift))), float(shift) / 2.0)
    if len(y) < 12 * fs:
        return None, {"raison": "trop court"}
    z = _pixels(y, fs)
    size = int(min(len(z), 4.0 * FP))
    starts = np.unique(np.linspace(0, len(z) - size, 12).astype(int))
    df = fine_tune(_cut(z, starts, size), dev)
    z = (z * np.exp(-2j * np.pi * df / FP * np.arange(len(z)))).astype(np.complex64)
    pick = choose_delay(z, dev, cancel=cancel)
    if pick is None:
        return None, {"raison": "arrêt"}
    d, base, cost, noise, dip = pick
    if delay is not None:
        d = float(delay)
    info = {"retard_ms": round(d / FP * 1000.0, 2), "creux": round(dip, 3),
            "gain_vraisemblance": round(1.0 - cost / max(base, 1e-9), 3),
            "ecart_hz": round(df, 2), "bruit": round(noise, 3)}
    if only_if_worthwhile and not worthwhile(info):
        return None, info
    margin = int(1.0 * FP)
    count = max(1, int(round(len(z) / (piece_s * FP))))
    starts, size = _pieces(len(z), count, margin)
    bits = np.ones(len(z), np.uint8)
    end = 0
    for g0 in range(0, len(starts), 32):
        group = starts[g0 : g0 + 32]
        out = detect(_cut(z, group, size), dev, (0.0, d), 0.006, noise, (0.6, 0.1), cancel=cancel)
        if out is None:
            return None, {"raison": "arrêt"}
        for b, s in zip(out[0], group):
            # début de morceau : le suivi se met en place en moins d'une ligne, on garde la fin du morceau précédent
            skip = max(0, end - s) * 3 // 4
            bits[s + skip : s + size] = b[skip:]
            end = s + size
    bits, moved = settle(bits, d)
    # recombinaison par tranches d'une minute ; la phase de la suite de points est la même d'une tranche à l'autre
    audio = np.zeros(len(y), np.float32)
    power, chunk, lap = np.zeros(2), int(60 * fs), int(1.0 * fs)
    dp = 2.0 * np.pi * dev / FP
    phase = np.concatenate([[0.0], np.cumsum(np.where(bits > 0, dp, -dp))])
    for c0 in range(0, len(y), chunk):
        if cancel is not None and cancel():
            return None, {"raison": "arrêt"}
        i0, i1 = max(0, c0 - lap), min(len(y), c0 + chunk + lap)
        part, p = recombine(y[i0:i1], fs, df, phase, (0.0, d), first=i0)
        stop = min(len(y), c0 + chunk)
        audio[c0:stop] = part[c0 - i0 : stop - i0]
        power += p * (stop - c0)
    power /= power.sum() + 1e-12
    info.update(part_echo=round(float(power[1]), 3), part_recalee=round(moved, 3))
    return audio, info


# creux de vraisemblance au bon retard. Banc : 0,06 à 0,35 avec écho (0,03 pour un écho presque sans effet), 0,01 à 0,02
# sans écho. Vrais sons du 27/12 au soir : tous sous 0,05
# 2.52.0 — seuils abaissés : le décodeur à deux dimensions qui suit ne supporte pas un second trajet, et profite d'une séparation même
# imparfaite. Banc (8 cas, ressemblance sur 100) : avec écho, 64 → 75, 68 → 72, 71 → 85 et 55 → 92 ; sans écho, la séparation peut
# en faire perdre 6. Creux ET gain de vraisemblance séparent ces cas : au moins 0,022 et 0,055 avec écho, au plus 0,027 de gain sans.
DIP_MIN = 0.02
# Le plus long retard essayé n'est pas un creux vérifié des deux côtés : dans le bruit, sans aucun écho, c'est lui qui sort (2,05 ms sur
# toutes les cartes de Northwood du 30/12 et au banc, creux de 0,02 à 0,04).
# 2.53.0 — vrai aussi entre les deux derniers retards, où la parabole s'appuie sur ce bord : faux écho à 1,93 ms, creux 0,048. Banc, vrais
# échos de 1,85 et 1,95 ms à −3 et −8 dB : creux de 0,063 à 0,35, tous gardés.
DIP_EDGE_MIN = 0.06
LIKELIHOOD_MIN = 0.04
NOISE_MAX = 0.60  # au-delà, la suite de points est trop peu sûre pour reconstruire l'écho
GREY_MAX = 0.45


def worthwhile(info):
    """L'écho est-il assez net pour que la carte recombinée soit meilleure ? (banc et vrais sons du 27/12/2026)"""
    edge_ms = round(DELAYS_PX[-2] / FP * 1000.0, 2)
    dip_min = DIP_EDGE_MIN if float(info.get("retard_ms", 0.0)) > edge_ms else DIP_MIN
    return float(info.get("gain_vraisemblance", 0.0)) >= LIKELIHOOD_MIN and float(info.get("creux", 0.0)) >= dip_min and float(info.get("bruit", 1.0)) <= NOISE_MAX


def two_tone(raw):
    """Carte au trait (noir et blanc) et non image en gris : la méthode suppose deux fréquences seulement."""
    a = np.asarray(raw)[:: max(1, len(raw) // 400)]
    return a.size > 0 and float(np.mean((a > 90) & (a < 165))) <= GREY_MAX

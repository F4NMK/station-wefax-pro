"""Parasite rythmé par le secteur : le mesurer et ne pas croire le signal pendant ses bouffées (2.44.0).

Physique. Une alimentation à découpage redresse le secteur : ses diodes ne conduisent qu'un court moment à chaque crête, donc
100 fois par seconde (réseau à 50 Hz). C'est pendant ces moments qu'elle renvoie son bruit dans les fils, et de là dans
l'antenne. Sur la porteuse blanche de DDH3 enregistrée par F4NMK le 27/12/2026 à 22:49 UTC (21 min sans carte) : une bouffée
de 2 ms toutes les 10 ms, 11 à 14 dB au-dessus du bruit entre deux bouffées, et 60 à 78 % de la puissance du bruit. Le rythme
suit la fréquence du réseau (99,92 à 100,04 Hz) : d'où les hachures obliques, qui changent de pente au fil de la carte.

La forme du bruit n'est pas prévisible d'une bouffée à l'autre (cohérence 0,02) : on ne peut pas le retrancher. Mais on sait QUAND
il vient. Le bruit est mesuré à côté du signal (400 à 1250 Hz), replié sur la phase du secteur, et chaque instant du signal
reçoit une confiance d'autant plus faible que le bruit y est fort. Les points douteux sont ensuite remplis par leurs voisins sûrs,
en gardant les contours (`fill`).
"""

import numpy as np
from scipy import signal as sp_signal

BINS = 50  # cases de 0,2 ms dans une demi-période
MAINS_HZ = (50.0, 60.0)
WINDOW_S = 12.0
RATE = 2000.0


def _power(y, fs, band):
    sos = sp_signal.butter(4, band, "band", fs=fs, output="sos")
    p = np.abs(sp_signal.hilbert(sp_signal.sosfiltfilt(sos, y))) ** 2
    return p


def envelope_jitter(y, fs):
    """Agitation rapide de l'amplitude, relative à son niveau : du bruit, puisque l'émission est d'amplitude constante."""
    from wefax_station.dsp.multipath import _baseband

    e = np.abs(_baseband(y, fs))
    h = np.hanning(int(0.004 * fs) | 1)
    slow = sp_signal.fftconvolve(e, h / h.sum(), "same")
    return ((e - slow) / np.maximum(slow, 1e-9)) ** 2


def measure(y, fs, band=(400.0, 1250.0), window_s=WINDOW_S, envelope=None):
    """Bruit replié sur le secteur. Renvoie un dict (phase par échantillon, profils par tranche, creux/crête, fréquence) ou None."""
    y = np.asarray(y, np.float64)
    n = len(y)
    if n < 4 * fs:
        return None
    step = max(1, int(round(fs / RATE)))
    p = _power(y, fs, band)
    m = n // step
    pd = p[: m * step].reshape(m, step).mean(axis=1)
    fd = fs / step
    # chaque passage de 0,5 s ramené à sa médiane : ni le fading ni un parasite isolé ne pèsent
    k = max(3, int(0.5 * fd))
    level = sp_signal.fftconvolve(np.minimum(pd, 20 * np.median(pd)), np.ones(k) / k, "same")
    x = np.clip(pd / np.maximum(level, 1e-30), 0.0, 8.0)
    x = x - x.mean()
    t = (np.arange(m) + 0.5) / fd
    best = None
    h = np.hanning(int(min(8.0, m / fd / 2) * fd) | 1)
    h /= h.sum()
    for f0 in MAINS_HZ:
        a = sp_signal.fftconvolve(x * np.exp(-2j * np.pi * 2.0 * f0 * t), h, "same")
        strength = float(np.mean(np.abs(a)))
        if best is None or strength > best[0]:
            best = (strength, f0, a)
    _s, f0, a = best
    phase = np.unwrap(np.angle(a)) + 2.0 * np.pi * 2.0 * f0 * t
    turns = np.interp(np.arange(n), (np.arange(m) + 0.5) * step - 0.5, phase) / (2.0 * np.pi)
    bins = np.minimum(((turns % 1.0) * BINS).astype(np.int64), BINS - 1)
    # profil du bruit le long de la demi-période, tranche par tranche (il change en quelques dizaines de secondes)
    size = int(window_s * fs)
    count = max(1, int(round(n / size)))
    cuts = np.linspace(0, n, count + 1).astype(int)
    lim = np.minimum(p, 30 * np.median(p))
    prof = np.stack([
        np.bincount(bins[i0:i1], lim[i0:i1], BINS) / np.maximum(np.bincount(bins[i0:i1], minlength=BINS), 1)
        for i0, i1 in zip(cuts[:-1], cuts[1:])
    ])
    ker = np.array([0.25, 0.5, 0.25])
    prof = sum(w * np.roll(prof, s, axis=1) for w, s in zip(ker, (-1, 0, 1)))
    ratio = prof / np.maximum(np.percentile(prof, 40, axis=1, keepdims=True), 1e-30)
    burst = round(float(10 * np.log10(np.median(ratio.max(axis=1)))), 1)  # mesuré à côté du signal seulement
    if envelope is not None:
        # sous une carte, les bandes latérales du signal débordent à côté et cachent le parasite. L'amplitude, constante à
        # l'émission, donne une seconde mesure dans la bande utile elle-même : on garde la plus forte des deux
        jitter = np.minimum(np.asarray(envelope), 1.0)
        inside = np.stack([
            np.bincount(bins[i0:i1], jitter[i0:i1], BINS) / np.maximum(np.bincount(bins[i0:i1], minlength=BINS), 1)
            for i0, i1 in zip(cuts[:-1], cuts[1:])
        ])
        inside = sum(w * np.roll(inside, s, axis=1) for w, s in zip(ker, (-1, 0, 1)))
        ratio = np.maximum(ratio, inside / np.maximum(np.percentile(inside, 40, axis=1, keepdims=True), 1e-30))
    whole = ratio.mean(axis=0)
    loud = whole > 2.0
    core = whole > 0.5 * whole.max()  # durée à mi-hauteur
    return {
        "bins": bins, "cuts": cuts, "ratio": ratio,
        "secteur_hz": f0,
        "bouffee_db": burst,
        "duree_ms": round(float(core.mean()) * 1000.0 / (2 * f0), 2),
        "part_bruit": round(float(whole[loud].sum() / whole.sum()), 2),
        "gain_possible_db": round(float(10 * np.log10(whole.mean())), 1),
    }


BURST_MIN_DB = 3.0  # un bruit sans rythme donne moins de 1 dB


def search(y, fs, shift=850.0, center=1900.0):
    """Recherche de QRM dans le son d'une carte : parasite du secteur, autres rythmes, porteuses fixes à côté du signal."""
    y = np.asarray(y, np.float64)
    mains = measure(y, fs, envelope=envelope_jitter(y, fs))
    found = {"secteur": None, "rythmes_hz": [], "porteuses_hz": []}
    if mains is not None and mains["bouffee_db"] >= BURST_MIN_DB:
        found["secteur"] = {k: v for k, v in mains.items() if k not in ("bins", "cuts", "ratio")}
    step = max(1, int(round(fs / RATE)))
    p = _power(y, fs, (400.0, 1250.0))
    m = len(p) // step
    pd = p[: m * step].reshape(m, step).mean(axis=1)
    pd = np.clip(pd / max(float(np.median(pd)), 1e-30), 0.0, 20.0)
    f, sp = sp_signal.welch(pd, fs / step, nperseg=min(len(pd), int(20 * fs / step)))
    back = sp_signal.medfilt(sp, 101)
    for k in np.argsort(-sp / np.maximum(back, 1e-30))[:12]:
        hz = float(f[k])
        near_line = abs(hz / 2.0 - round(hz / 2.0)) * 2.0 < 0.15  # 2 lignes par seconde : la carte elle-même
        near_mains = mains is not None and abs(hz / (2 * mains["secteur_hz"]) - round(hz / (2 * mains["secteur_hz"]))) < 0.01
        if hz > 3.0 and sp[k] > 30.0 * back[k] and not near_line and not near_mains:
            if all(abs(hz - x) > 1.0 for x in found["rythmes_hz"]):
                found["rythmes_hz"].append(round(hz, 1))
    keep = []
    for hz in sorted(found["rythmes_hz"]):  # une bouffée brève donne aussi tous les multiples de son rythme
        if all(abs(hz / x - round(hz / x)) > 0.02 for x in keep):
            keep.append(hz)
    found["rythmes_hz"] = keep[:4]
    f, sp = sp_signal.welch(y, fs, nperseg=min(len(y), int(fs)))
    db = 10.0 * np.log10(sp + 1e-30)
    back = sp_signal.medfilt(db, 81)
    for k in np.argsort(back - db)[:20]:
        hz = float(f[k])
        tone = min(abs(hz - center - shift / 2.0), abs(hz - center + shift / 2.0)) < 80.0
        if 350.0 < hz < 2750.0 and db[k] - back[k] > 12.0 and not tone and all(abs(hz - x) > 8.0 for x in found["porteuses_hz"]):
            found["porteuses_hz"].append(int(round(hz)))
    return found, mains


def describe(found):
    """Une phrase pour le journal, ou None."""
    parts = []
    m = found.get("secteur")
    if m:
        parts.append(f"parasite du secteur, {int(2 * m['secteur_hz'])} bouffées par seconde de {m['duree_ms']:.1f} ms, "
                     f"{m['bouffee_db']:.0f} dB au-dessus du bruit calme ; sans lui, {m['gain_possible_db']:.1f} dB de S/N en plus")
    if found.get("rythmes_hz"):
        parts.append("autre rythme à " + ", ".join(f"{x:g} Hz" for x in found["rythmes_hz"][:3]))
    if found.get("porteuses_hz"):
        parts.append("porteuse fixe à " + ", ".join(f"{x} Hz" for x in found["porteuses_hz"][:3]) + " dans le son")
    return " · ".join(parts) or None


def relative_noise(info):
    """Puissance du bruit à chaque échantillon, rapportée au bruit calme (≥ 1)."""
    out = np.ones(len(info["bins"]), np.float32)
    for i, (i0, i1) in enumerate(zip(info["cuts"][:-1], info["cuts"][1:])):
        out[i0:i1] = np.maximum(info["ratio"][i], 1.0)[info["bins"][i0:i1]]
    return out


DOSE_DB = 8.0  # S/N où la méfiance n'est plus qu'à moitié


def dosed(noise, snr_db):
    """2.50.0 — bruit relatif ramené à ce qu'il pèse vraiment sur l'image. Quand le signal domine largement, même une bouffée
    ne gêne plus : s'en méfier faisait perdre des points sûrs, donc des détails. Règle sans seuil, la même pour tout poste.
    Bruit réel de F4NMK ajouté à des cartes connues : à 15 dB de S/N, 95,2 → 97,8 (97,9 sans correction) ; à −1 dB, 78,9 au lieu
    de 80,0 (71,2 sans correction)."""
    share = 1.0 / (1.0 + 10.0 ** ((float(snr_db) - DOSE_DB) / 10.0))
    return (1.0 + (np.asarray(noise, np.float32) - 1.0) * share).astype(np.float32)


def fill(rows, conf, strength=4.0, edge=0.15, rounds=120, cancel=None):
    """Image la plus simple qui respecte les points sûrs : moindres carrés pondérés par la confiance, plus la longueur des
    contours (variation totale, méthode primale-duale de Chambolle et Pock). Les points sûrs bougent à peine."""
    f = np.asarray(rows, np.float32) / 255.0
    w = strength * np.clip(np.asarray(conf, np.float32), 0.01, 1.0)
    u, bar = f.copy(), f.copy()
    px, py = np.zeros_like(f), np.zeros_like(f)
    tau, sig = 0.25, 0.5
    down = 1.0 / (1.0 + tau * w)
    gx, gy = np.zeros_like(f), np.zeros_like(f)
    for i in range(rounds):
        if cancel is not None and i % 10 == 0 and cancel():
            return None
        gx[:, :-1] = bar[:, 1:] - bar[:, :-1]
        gy[:-1] = bar[1:] - bar[:-1]
        px += sig * gx
        py += sig * gy
        m = np.maximum(1.0, np.sqrt(px * px + py * py) / edge)
        px /= m
        py /= m
        div = px + py
        div[:, 1:] -= px[:, :-1]
        div[1:] -= py[:-1]
        new = (u + tau * (div + w * f)) * down
        bar = 2.0 * new - u
        u = new
    return np.clip(u * 255.0 + 0.5, 0, 255).astype(np.uint8)

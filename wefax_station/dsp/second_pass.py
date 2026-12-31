"""Seconde passe WEFAX : la carte terminée est redémodulée à partir de son audio (2.25.0).

Pendant la réception, chaque ligne est démodulée sans connaître la suite : l'accord (AFC) part de zéro et
ne se cale qu'au fil des premières lignes, et la boucle à verrouillage de phase (signal faible) suit la
fréquence avec un léger retard : les traits fins traînent vers la droite et, après un creux de fading, la
boucle met quelques pixels à se raccrocher (petits traits noirs horizontaux).

Une fois la carte finie, tout son audio est connu (gardé ligne par ligne, à 11 kHz, par la feuille) :

1. l'accord final de la carte est appliqué dès la première ligne ;
2. la boucle est passée dans les deux sens du temps et les deux estimations sont moyennées : le retard de
   l'une compense l'avance de l'autre (lissage à phase nulle, comme filtfilt) et, après un creux, la passe
   arrière, déjà accrochée, comble ce que la passe avant rate ;
3. tout le reste de la chaîne est celui du direct (suppresseur d'impulsions, confiance, filtre vidéo,
   choix discriminateur / boucle ligne par ligne, repli en présence d'un brouilleur).

La passe se fait dans un fil séparé, sans toucher à la réception en cours. Le résultat est une seconde
image de la même carte, ligne pour ligne, recalée sur la première (mêmes recadrages).
"""

from __future__ import annotations

import math
import time

import numpy as np
from scipy import signal as sp_signal

from wefax_station.dsp.wefax_demod import WefaxStreamDemodulator

KEEP_FS = 11025  # cadence de l'audio gardé pour la seconde passe (le canal WEFAX s'arrête à 2,6 kHz)


class LineDecimator:
    """Décimation continue d'une ligne audio à l'autre (filtre RIF à état, pas de transitoire par ligne)."""

    BLANK_FACTOR = 8.0

    def __init__(self, fs):
        self.fs = int(fs)
        self.factor = max(1, self.fs // KEEP_FS)
        self.out_fs = self.fs / self.factor
        self.h = sp_signal.firwin(8 * self.factor + 1, 0.42 * self.out_fs, fs=self.fs) if self.factor > 1 else None
        self.zi = np.zeros(len(self.h) - 1) if self.h is not None else None
        self.phase = 0
        self.level = None

    def push(self, x, blank=True):
        x = np.asarray(x, dtype=np.float64)
        if blank and len(x) > 64:
            # parasites francs supprimés AVANT la décimation : décimés, ils seraient étalés sur plusieurs
            # échantillons et ne dépasseraient plus le seuil du démodulateur (banc, QRN 15 dB : 0,925 en
            # direct, 0,795 en seconde passe sans cette étape). Seuil haut (8 × le niveau médian, jamais
            # atteint par du bruit gaussien) : le suppresseur ordinaire agit ensuite à 11 kHz.
            med = float(np.median(np.abs(x))) + 1e-12
            self.level = med if self.level is None else 0.8 * self.level + 0.2 * med
            hit = np.abs(x) > self.BLANK_FACTOR * min(self.level, med * 1.5)
            if np.any(hit):
                g = max(1, int(round(0.0005 * self.fs)))
                x = np.where(np.convolve(hit.astype(np.float64), np.ones(2 * g + 1), mode="same") > 0, 0.0, x)
        if self.h is None:
            return np.clip(x * 32767.0, -32768, 32767).astype(np.int16)
        y, self.zi = sp_signal.lfilter(self.h, 1.0, x, zi=self.zi)
        out = y[self.phase :: self.factor]
        self.phase = (self.phase - len(x)) % self.factor
        return np.clip(out * 32767.0, -32768, 32767).astype(np.int16)


def pll_track(zd, fsd, wn_hz, zeta, aref, theta=0.0, omega=0.0):
    """Boucle du 2e ordre sur le signal complexe zd. Renvoie (incréments de phase par échantillon, θ, ω)."""
    wn = 2.0 * math.pi * wn_hz / fsd
    kp, ki = 2.0 * zeta * wn, wn * wn
    g = np.clip(np.abs(zd) / (aref + 1e-12), 0.0, 1.0).tolist()
    lim = 2.0 * math.pi * 900.0 / fsd
    th, om = float(theta), float(omega)
    zr, zi = zd.real.tolist(), zd.imag.tolist()
    out = [0.0] * len(zr)
    cos, sin, atan2 = math.cos, math.sin, math.atan2
    for k in range(len(zr)):
        c, s = cos(th), sin(th)
        e = atan2(zi[k] * c - zr[k] * s, zr[k] * c + zi[k] * s) * g[k]
        inc = om + kp * e
        out[k] = inc
        th += inc
        om += ki * e
        if om > lim:
            om = lim
        elif om < -lim:
            om = -lim
    return np.asarray(out), th % (2.0 * math.pi), om


PLL_CHUNK = 4096  # échantillons traités d'un bloc (voir pll_track_chunked)


def pll_track_chunked(zd, fsd, wn_hz, zeta, aref, reverse=False, cancel=None):
    """2.26.3 — même boucle que pll_track, par tranches de PLL_CHUNK échantillons, l'état passant d'une tranche
    à l'autre (résultat identique). Sur une carte longue (2 200 lignes, 13 millions d'échantillons), une seule
    conversion en liste Python gardait la main plusieurs centaines de millisecondes : le rappel audio n'était
    plus servi et la carte son débordait au début de la carte suivante (12/12, 14:44 : 856 ms perdues,
    15:04 et 15:40 : débordements, chaque fois ~20 s après le lancement de la seconde passe). Chaque tranche
    rend la main (time.sleep(0)). `reverse` : boucle passée dans le sens inverse du temps (sortie dans
    l'ordre inverse, comme pll_track(zd[::-1]))."""
    n = len(zd)
    out = np.empty(n)
    th = om = 0.0
    starts = range(0, n, PLL_CHUNK)
    pos = 0
    for s in (reversed(starts) if reverse else starts):
        e = min(n, s + PLL_CHUNK)
        seg = zd[s:e][::-1] if reverse else zd[s:e]
        o, th, om = pll_track(seg, fsd, wn_hz, zeta, aref, th, om)
        out[pos : pos + len(o)] = o
        pos += len(o)
        if cancel is not None and cancel():
            return None
        time.sleep(0)
    return out


def loop_lag(est, zd, max_lag=12):
    """2.26.3 — retard (en échantillons) d'une estimation de fréquence de la boucle par rapport au
    discriminateur (sans retard, mais bruité) : maximum de corrélation sur un extrait de la carte. Positif :
    l'estimation est en retard. Le bruit du discriminateur se moyenne sur des millions d'échantillons."""
    n = len(zd)
    if n < 4 * max_lag + 64:
        return 0
    step = max(1, n // 2_000_000)
    idx = np.arange(max_lag, n - max_lag - 1, step)
    d = np.angle(zd[idx + 1] * np.conj(zd[idx]))
    d = d - d.mean()
    best, lag = -np.inf, 0
    for L in range(-max_lag, max_lag + 1):
        x = est[idx + L]
        c = float(np.dot(x - x.mean(), d))
        if c > best:
            best, lag = c, L
    return lag


def _shift(x, lag):
    """Avance x de `lag` échantillons (bords répétés)."""
    if lag == 0:
        return x
    y = np.empty_like(x)
    if lag > 0:
        y[:-lag] = x[lag:]
        y[-lag:] = x[-1]
    else:
        y[-lag:] = x[:lag]
        y[:-lag] = x[0]
    return y


ALIGN_LOOPS = True


class _Capture(WefaxStreamDemodulator):
    """Passe 1 : chaîne du direct avec le seul discriminateur (rapide) ; garde le signal de bande de base
    de chaque ligne et la fréquence centrale (accord) à laquelle il a été transposé."""

    def __init__(self, fs):
        super().__init__(fs)
        self.captured = []
        self.clicks = []

    def _discriminate(self, z, f0):
        dec = max(1, self.fs // self.PLL_RATE_HZ)
        self.captured.append((z[::dec].copy(), float(f0)))
        # 2.26.3 — « clics » FM : le bruit fait faire un tour à la phase, la fréquence instantanée sort du canal.
        # C'est la signature directe du seuil FM, là où la boucle apporte quelque chose (voir worth_keeping).
        if len(z) > 1:
            fi = np.angle(z[1:] * np.conj(z[:-1])) * self.fs / (2 * np.pi)
            self.clicks.append(float(np.mean(np.abs(fi) > self.last_shift / 2.0 + 500.0)))
        saved = self.THRESHOLD_EXT
        self.THRESHOLD_EXT = False
        try:
            return super()._discriminate(z, f0)
        finally:
            self.THRESHOLD_EXT = saved


class _Replay(WefaxStreamDemodulator):
    """Passe 3 : même chaîne, la boucle avant est remplacée par l'estimation avant + arrière."""

    PLL_SWITCH_DB = 16.0  # 2.41.0 — ici la boucle reste employée : la seconde passe est l'autre décodage, à comparer

    def __init__(self, fs, freqs, centres):
        super().__init__(fs)
        self.freqs = freqs
        self.centres = centres  # accord de la passe 1 : la fréquence estimée est absolue
        self.i = 0

    def _pll(self, zd, fsd, dec, n_out, f0):
        k = self.i
        self.i += 1
        if k >= len(self.freqs) or len(self.freqs[k]) != len(zd):
            return super()._pll(zd, fsd, dec, n_out, f0)
        fd = self.freqs[k] * fsd / (2.0 * math.pi) + self.centres[k]
        return np.interp(np.arange(n_out) / dec, np.arange(len(fd)), fd)


def redecode(lines, fs, shift, center=1900.0, afc_hz=0.0, qrn_blanker=True, conditioner=True,
             sharpness="AUTO", pause_s=0.0, cancel=None, min_clicks_pct=None, noise=None):
    """Redémodule les lignes audio (int16 ou float) d'une carte. Renvoie (image uint8, confiance 0..1, bilan).

    `pause_s` : courte pause toutes les 50 lignes (le fil de la seconde passe laisse la main à l'interface).
    `cancel` : fonction sans argument ; si elle renvoie vrai, la passe s'arrête (renvoie None).
    `min_clicks_pct` : sous cette part médiane de clics FM, la boucle avant + arrière n'est pas lancée (inutile).
    """
    fs = float(fs)

    def as_float(a):
        a = np.asarray(a)
        return a.astype(np.float64) / 32768.0 if a.dtype == np.int16 else a.astype(np.float64)

    def run(dem):
        dem.SHARPNESS = sharpness
        dem.afc_hz = float(afc_hz)
        rows, confs, used = [], [], 0
        for i, a in enumerate(lines):
            if cancel is not None and cancel():
                return None
            r, _flag, c, obs = dem.process_line(
                as_float(a), center=center, shift=shift, line_width=1809, qrn_blanker=qrn_blanker,
                conditioner=conditioner, noise=None if noise is None else noise[i],
            )
            rows.append(r)
            confs.append(c)
            used += obs.get("demod") == "PLL"
            if pause_s and i % 50 == 49:
                time.sleep(pause_s)
        return np.array(rows, dtype=np.uint8), np.array(confs), used

    fsi = int(round(fs))
    cap = _Capture(fsi)
    first = run(cap)
    if first is None:
        return None
    clics = round(100.0 * float(np.median(cap.clicks)), 3) if cap.clicks else 0.0
    if not cap.captured or (min_clicks_pct is not None and clics < min_clicks_pct):
        rows, confs, used = first
        return rows, confs, {"lignes": len(rows), "lignes_boucle": 0, "avant_arriere": False, "clics_pct": clics}
    # passe 2 : boucle avant puis arrière sur toute la carte, d'un seul tenant
    zs = [z for z, _ in cap.captured]
    centres = [c for _, c in cap.captured]
    sizes = [len(z) for z in zs]
    zall = np.concatenate(zs)
    dec = max(1, fsi // cap.PLL_RATE_HZ)
    fsd = fsi / dec
    aref = float(np.percentile(np.abs(zall[:: max(1, len(zall) // 500_000)]), 75)) + 1e-12
    if cancel is not None and cancel():
        return None
    fwd = pll_track_chunked(zall, fsd, cap.PLL_WN_HZ, cap.PLL_ZETA, aref, cancel=cancel)
    if fwd is None:
        return None
    bwd_r = pll_track_chunked(zall, fsd, cap.PLL_WN_HZ, cap.PLL_ZETA, aref, reverse=True, cancel=cancel)
    if bwd_r is None:
        return None
    bwd = np.empty_like(fwd)
    bwd[:-1] = -bwd_r[::-1][1:]  # incrément k→k+1 de la passe arrière
    bwd[-1] = fwd[-1]
    lags = (0, 0)
    if ALIGN_LOOPS:
        # 2.26.3 — chaque boucle a son retard (avant : en retard, arrière : en avance), plus grand sur un vrai
        # signal que sur le banc (gain de boucle réduit quand l'amplitude baisse). La moyenne non recalée
        # dédouble les traits fins (texte « fantôme » des 2es passes du 12/12, carte des glaces de 15:55).
        lags = (loop_lag(fwd, zall), loop_lag(bwd, zall))
        fwd, bwd = _shift(fwd, lags[0]), _shift(bwd, lags[1])
    both = 0.5 * (fwd + bwd)
    freqs, pos = [], 0
    for n in sizes:
        freqs.append(both[pos : pos + n])
        pos += n
    out = run(_Replay(fsi, freqs, centres))
    if out is None:
        return None
    rows, confs, used = out
    return rows, confs, {"lignes": len(rows), "lignes_boucle": int(used), "avant_arriere": True, "clics_pct": clics,
                         "retards_boucles": list(lags)}


def align_to(reference, image, conf=None, block=40, max_shift=None):
    """Recale `image` (et `conf`) horizontalement sur `reference`, par blocs de lignes (décalage circulaire
    par corrélation) : la première passe a pu être recadrée (phasage, bande blanche, saut de ligne)."""
    ref = np.asarray(reference, dtype=np.float64)
    img = np.asarray(image)
    n = min(len(ref), len(img))
    out = img[:n].copy()
    cout = None if conf is None else np.asarray(conf)[:n].copy()
    w = ref.shape[1]
    shifts = []
    for b0 in range(0, n, block):
        b1 = min(n, b0 + block)
        a = ref[b0:b1] - ref[b0:b1].mean(axis=1, keepdims=True)
        b = img[b0:b1].astype(np.float64)
        b = b - b.mean(axis=1, keepdims=True)
        xc = np.fft.irfft(np.fft.rfft(a, axis=1) * np.conj(np.fft.rfft(b, axis=1)), n=w, axis=1).sum(axis=0)
        s = int(np.argmax(xc))
        shifts.append((b0, b1, s, float(xc[s] / (np.abs(xc).mean() + 1e-12))))
    # blocs trop pauvres (bruit, bande blanche) : décalage du bloc fiable voisin
    good = [s for (_, _, s, q) in shifts if q > 6.0]
    default = int(np.median(good)) if good else 0
    last = default
    for b0, b1, s, q in shifts:
        use = s if q > 6.0 else last
        last = use
        out[b0:b1] = np.roll(img[b0:b1], use, axis=1)
        if cout is not None:
            cout[b0:b1] = np.roll(cout[b0:b1], use, axis=1)
    # 2.26.3 — recalage ligne par ligne. La première passe a corrigé des sauts de ligne en cours de carte
    # (« sauts de ligne corrigés ») : quelques lignes y sont décalées par rapport à l'audio conservé, ce qu'un
    # recalage par blocs de 40 lignes ne suit pas (carte du 12/12 11:22 : lignes décalées de 18 et 26 px,
    # titre haché). Chaque ligne est recalée seule si le gain de ressemblance est net ; une ligne qui reste
    # sans rapport avec la première passe (corrélation < 0,5 alors que la première passe a du contenu)
    # reprend la ligne de la première passe.
    # 2.26.4 — une ligne n'est reprise de la première passe que si celle-ci y est fiable : une ligne propre
    # ressemble à ses voisines. Dans un évanouissement (12/12, DDH3 22:11 : 112 lignes reprises, cohérence avec les voisines
    # 0,16 contre 0,43 en moyenne), la première passe n'est que du bruit : la seconde y est gardée telle quelle.
    refc = ref - ref.mean(axis=1, keepdims=True)
    norms = np.sqrt(np.einsum("ij,ij->i", refc, refc)) + 1e-9
    nb = np.einsum("ij,ij->i", refc[1:], refc[:-1]) / (norms[1:] * norms[:-1])
    coh = np.zeros(n)
    if n > 1:
        coh[1:] = nb
        coh[:-1] = np.maximum(coh[:-1], nb)
    kept = 0
    for i in range(n):
        x = refc[i]
        sx = float(norms[i])
        if sx < 1e-6 * w or np.std(ref[i]) < 8.0:
            continue
        y = out[i].astype(np.float64)
        y = y - y.mean()
        sy = float(np.sqrt(np.dot(y, y)))
        if sy < 1e-9:
            continue
        xc = np.fft.irfft(np.fft.rfft(x) * np.conj(np.fft.rfft(y)), n=w) / (sx * sy)
        c0 = float(xc[0])
        s = int(np.argmax(xc))
        if s and float(xc[s]) > max(0.6, c0 + 0.15):
            out[i] = np.roll(out[i], s)
            if cout is not None:
                cout[i] = np.roll(cout[i], s)
            c0 = float(xc[s])
        if c0 < 0.5 and coh[i] >= REF_COHERENCE:
            out[i] = np.clip(np.round(ref[i]), 0, 255).astype(out.dtype)
            kept += 1
    align_to.rows_from_reference = kept
    return out, cout


align_to.rows_from_reference = 0


def follow_crop(reference, image, conf=None, block=40):
    """Met `image` au cadrage de `reference` (phasage, bande blanche) sans suivre ses petits sauts : le décalage de chaque
    bloc n'est repris que s'il s'écarte durablement (médiane de 9 blocs)."""
    ref, img = np.asarray(reference), np.asarray(image)
    n, w = min(len(ref), len(img)), img.shape[1]
    starts = range(0, n, block)
    found = []
    for b0 in starts:
        a = ref[b0 : b0 + block][: n - b0].astype(np.float64)
        b = img[b0 : b0 + block][: n - b0].astype(np.float64)
        a, b = a - a.mean(axis=1, keepdims=True), b - b.mean(axis=1, keepdims=True)
        xc = np.fft.irfft((np.fft.rfft(a, axis=1) * np.conj(np.fft.rfft(b, axis=1))).sum(axis=0), n=w)
        s = int(np.argmax(xc))
        found.append(s - w if s > w // 2 else s)
    out = img[:n].copy()
    cout = None if conf is None else np.asarray(conf)[:n].copy()
    for i, b0 in enumerate(starts):
        s = int(np.median(found[max(0, i - 4) : i + 5]))
        out[b0 : b0 + block] = np.roll(out[b0 : b0 + block], s, axis=1)
        if cout is not None:
            cout[b0 : b0 + block] = np.roll(cout[b0 : b0 + block], s, axis=1)
    return out, cout


REF_COHERENCE = 0.6


def paper_noise(img):
    """Bruit du fond de carte (niveaux de gris) : écart-type du papier blanc autour de sa version lissée."""
    import cv2

    f = np.asarray(img, dtype=np.float32)
    if f.size == 0:
        return 0.0
    white = f >= np.percentile(f, 55)
    if not np.any(white):
        return 0.0
    blur = cv2.GaussianBlur(f, (5, 5), 1.0)
    return float(np.std(f[white] - blur[white]))


def two_tone_120(raw, audio, fs):
    """Carte au trait à 120 lignes par minute (les corrections qui suivent supposent les deux)."""
    from wefax_station.dsp import multipath

    sizes = [len(a) for a in audio]
    return bool(sizes) and multipath.two_tone(raw) and abs(np.median(sizes) / float(fs) - multipath.LINE_S) <= 0.002


def find_qrm(audio, fs, shift):
    """2.44.0 — recherche de QRM dans le son de la carte : (bilan, bruit relatif ligne par ligne ou None)."""
    from wefax_station.dsp import mains_noise

    sizes = [len(a) for a in audio]
    y = np.concatenate([np.asarray(a) for a in audio]) if sizes else np.zeros(0)
    y = y / 32768.0 if y.dtype == np.int16 else y.astype(np.float64)
    if len(y) < 20 * fs:
        return None, None
    found, mains = mains_noise.search(y, float(fs), float(shift))
    if found["secteur"] is None:
        return found, None
    level = mains_noise.relative_noise(mains)
    ends = np.cumsum(sizes)
    return found, [level[e - n : e] for n, e in zip(sizes, ends)]


def chart_snr_db(audio, fs, shift, center=1900.0, afc_hz=0.0, lines=200):
    """2.50.0 — S/N de la carte (dans 3 kHz), estimé par le démodulateur sur des passages répartis du début à la fin."""
    from wefax_station.dsp.wefax_demod import WefaxStreamDemodulator

    size = 20
    starts = np.unique(np.linspace(0, max(0, len(audio) - size), max(1, lines // size)).astype(int))
    out = []
    for s in starts:
        dem = WefaxStreamDemodulator(int(round(fs)))
        dem.afc_hz = float(afc_hz)
        for a in audio[s : s + size]:
            a = np.asarray(a)
            dem.process_line(a / 32768.0 if a.dtype == np.int16 else a.astype(np.float64), center=center, shift=shift,
                             line_width=1809)
        if dem.snr_env_db is not None:
            out.append(float(dem.snr_env_db))
    return float(np.median(out)) if out else 0.0


def separate_echoes(raw, audio, fs, shift, cancel=None):
    """2.43.0 — (lignes audio à un seul trajet, mesure de l'écho) si un écho net est présent, sinon None (dsp/multipath.py)."""
    from wefax_station.dsp import multipath

    if int(round(float(shift))) not in multipath.DEVIATION:
        return None
    if not two_tone_120(raw, audio, fs):
        return None
    sizes = [len(a) for a in audio]
    y = np.concatenate([np.asarray(a) for a in audio])
    y = y / 32768.0 if y.dtype == np.int16 else y.astype(np.float64)
    out, info = multipath.separate(y, float(fs), shift, cancel=cancel, only_if_worthwhile=True)
    if out is None:
        return None
    ends = np.cumsum(sizes)
    return [out[e - n : e] for n, e in zip(sizes, ends)], info


def decode_two_levels(raw, audio, fs, shift, slope_px_per_line=0.0, rotation_quarters=0, cancel=None):
    """2.52.0 — carte au trait : trajets séparés s'il y a un écho, puis décodeur à deux dimensions (dsp/sequence2d.py).

    Son rendu se passe de la restauration : elle lui ferait perdre 3 à 5 points (traits fins rognés). None si l'arrêt est demandé."""
    from wefax_station.dsp import sequence2d
    from wefax_station.dsp.chart_restore import trim_phasing_rows

    t0 = time.monotonic()
    offsets = sequence2d.tuning_offsets(audio, fs, shift)
    if offsets is not None:
        audio = sequence2d.retune(audio, fs, offsets)
    qrm, noise = find_qrm(audio, fs, shift)
    echo = separate_echoes(raw, audio, fs, shift, cancel=cancel)
    if cancel is not None and cancel():
        return None
    out = sequence2d.decode(audio if echo is None else echo[0], fs, shift, noise=noise, cancel=cancel)
    if out is None:
        return None
    llr, stats = out
    # même cadrage que la première passe (phasage, bande blanche), sans suivre ses petits sauts
    _img, packed = follow_crop(raw, sequence2d.render(sequence2d.calibrate(llr)), sequence2d.to_u8(llr))
    head = trim_phasing_rows(sequence2d.render(sequence2d.calibrate(sequence2d.from_u8(packed))))
    if head and len(packed) - head >= 100:
        packed = packed[head:]
        stats["lignes_de_phasage_retirees"] = int(head)
    evidence = sequence2d.calibrate(sequence2d.from_u8(packed))
    rows = sequence2d.render(evidence)
    n = min(len(raw), len(rows))
    stats.update(methode="phase et lignes voisines", lignes=int(len(rows)), duree_s=round(time.monotonic() - t0, 1),
                 bruit_fond_passe1=round(paper_noise(np.asarray(raw)[:n]), 1), bruit_fond_passe2=round(paper_noise(rows), 1),
                 retenue=True)
    if offsets is not None:
        moved = np.abs(offsets - np.median(offsets)) >= sequence2d.TUNE_MIN_HZ
        stats["accord_suivi"] = {"lignes": int(moved.sum()), "min_hz": round(float(offsets.min())), "max_hz": round(float(offsets.max()))}
    if echo is not None:
        stats["echos"] = echo[1]
    if qrm is not None:
        qrm["sn_carte_db"] = stats["sn_points_db"]
        stats["qrm"] = qrm
        stats["qrm_corrige"] = noise is not None
    return {"decodee": rows, "confiance": sequence2d.certainty(evidence), "llr": packed, "bilan": stats,
            "corps": render_body(sequence2d.ink(rows), sequence2d.certainty(evidence), slope_px_per_line, rotation_quarters, (False, False, False))}


def build_second_pass(raw, audio, fs, shift, afc_hz, slope_px_per_line=0.0, rotation_quarters=0,
                      qrn_blanker=True, conditioner=True, sharpness="AUTO", restore=(True, True, False),
                      pause_s=0.003, cancel=None):
    """Seconde passe complète d'une carte terminée, sans interface (appelée dans un fil séparé).

    raw : image décodée de la première passe (après recadrages), audio : une ligne audio par ligne de raw.
    Renvoie None (annulée) ou un dict : decodee, confiance (uint8), corps (restauré, pente et rotation
    appliquées comme pour la première passe), bilan.
    """
    t0 = time.monotonic()
    if two_tone_120(raw, audio, fs):
        return decode_two_levels(raw, audio, fs, shift, slope_px_per_line, rotation_quarters, cancel=cancel)
    echo, res = separate_echoes(raw, audio, fs, shift, cancel=cancel), None
    if cancel is not None and cancel():
        return None
    if echo is not None:  # 2.43.0 — échos : trajets séparés puis remis ensemble, et décodage habituel
        res = redecode(echo[0], fs, shift, qrn_blanker=False, conditioner=False, sharpness=sharpness, pause_s=pause_s,
                       cancel=cancel, min_clicks_pct=float("inf"))
    qrm = noise = None
    if res is None:
        qrm, noise = find_qrm(audio, fs, shift)
        if noise is not None and two_tone_120(raw, audio, fs):  # 2.44.0 — instants bruités du secteur : peu crus, puis remplis
            from wefax_station.dsp.mains_noise import dosed

            qrm["sn_carte_db"] = round(chart_snr_db(audio, fs, shift, afc_hz=afc_hz), 1)
            noise = [dosed(n, qrm["sn_carte_db"]) for n in noise]
            res = redecode(audio, fs, shift, afc_hz=afc_hz, qrn_blanker=qrn_blanker, conditioner=conditioner,
                           sharpness=sharpness, pause_s=pause_s, cancel=cancel, min_clicks_pct=float("inf"), noise=noise)
        else:
            noise = None
    if res is None:
        if cancel is not None and cancel():
            return None
        res = redecode(audio, fs, shift, afc_hz=afc_hz, qrn_blanker=qrn_blanker, conditioner=conditioner,
                       sharpness=sharpness, pause_s=pause_s, cancel=cancel, min_clicks_pct=CLICKS_KEEP_PCT)
        echo = None
    if res is None:
        return None
    rows, conf, stats = res
    if noise is not None:
        from wefax_station.dsp.mains_noise import fill

        rows = fill(rows, conf, cancel=cancel)
        if rows is None:
            return None
    conf_u8 = np.clip(np.asarray(conf) * 255.0, 0, 255).astype(np.uint8)
    if echo is not None or noise is not None:
        rows, conf_u8 = follow_crop(raw, rows, conf_u8)  # pas de recalage ligne à ligne : il remettrait les sauts de l'écho
    else:
        rows, conf_u8 = align_to(raw, rows, conf_u8)
        stats["lignes_reprises_passe1"] = int(align_to.rows_from_reference)
    # image remplie : son grain a disparu, le rendu doux la laisserait grise et floue
    # trous déjà remplis : la restauration ne les refait pas. 2.45.0 — pour le rendu seulement ; la confiance archivée reste
    # la vraie (elle valait 100 % partout, et la fusion des rediffusions s'y fiait)
    body_conf = conf_u8 if noise is None else np.maximum(conf_u8, 153)
    body = render_body(rows, body_conf, slope_px_per_line, rotation_quarters, restore, gentle=None if noise is None else False)
    n = min(len(raw), len(rows))
    stats.update(
        duree_s=round(time.monotonic() - t0, 1),
        bruit_fond_passe1=round(paper_noise(np.asarray(raw)[:n]), 1),
        bruit_fond_passe2=round(paper_noise(rows[:n]), 1),
    )
    if echo is not None:
        stats["echos"] = echo[1]
    if qrm is not None:
        stats["qrm"] = qrm
        stats["qrm_corrige"] = noise is not None
    stats["retenue"] = echo is not None or noise is not None or worth_keeping(stats)
    return {"decodee": rows, "confiance": conf_u8, "corps": body, "bilan": stats}


def render_body(rows, conf_u8, slope_px_per_line=0.0, rotation_quarters=0, restore=(True, True, False), gentle=None):
    """Carte finale à partir d'une image décodée : pente, restauration et rotation comme pour la première
    passe (sert à la seconde passe et à la fusion des rediffusions)."""
    from wefax_station.dsp.chart_restore import restore_chart

    work, cw = np.asarray(rows).copy(), np.asarray(conf_u8).copy()
    for i in range(len(work)):
        s = int(round(i * float(slope_px_per_line)))
        if s:
            work[i] = np.roll(work[i], -s)
            cw[i] = np.roll(cw[i], -s)
    fft, tensor, adapt = restore
    processed = restore_chart(work, conf=cw, repair=bool(fft), flatten=bool(tensor), binarize=bool(adapt),
                              gentle=gentle) if (fft or tensor or adapt) else work
    return np.rot90(processed, k=-int(rotation_quarters)) if rotation_quarters else processed


CLICKS_KEEP_PCT = 0.15
# 2.41.0 — la 1re passe (discriminateur) est désormais la plus fine jusqu'à 2 dB : la 2e passe reste archivée pour
# comparaison, mais ne sert de base à la fusion des rediffusions qu'au bord du bruit (4,7 % de clics à 0 dB)
# 2.42.0 — plus jamais : sur la vraie carte DDH3 du 27/12, jugée contre la même carte reçue nette, la 1re passe reste
# devant même à 4,5 %, 6,1 % et 7,0 % de clics (0,64 contre 0,58 ; 0,56 contre 0,48 ; 0,40 contre 0,34)
CLICKS_PREFER_PCT = 101.0


def worth_keeping(stats):
    """2.26.3 — la seconde passe (boucle avant + arrière) enlève les clics du seuil FM mais adoucit les
    contours. Elle n'est archivée que si le signal était vraiment au seuil : part médiane de clics par ligne
    ≥ 0,15 %. Banc : 0,3 à 0,6 % à 6 dB (2e passe 0,84 → 0,89), 0,5 % en fading fort (0,57 → 0,63), 1,7 % en
    flutter, 0 à 0,08 % à 10 dB (gain nul). Cartes DDK6 de F4NMK du 12/12 (signal fort) : 0 %, la 2e passe y était
    moins nette (contours 93 → 57) ; enregistrements DDK3 07:17 et DDH3 21:36 (faibles) : 0,7 et 2,8 %."""
    n = max(1, int(stats.get("lignes", 0)))
    if int(stats.get("lignes_boucle", 0)) < max(30, int(0.10 * n)):
        return False
    return float(stats.get("clics_pct", 100.0)) >= CLICKS_KEEP_PCT

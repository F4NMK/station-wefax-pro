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


class _Capture(WefaxStreamDemodulator):
    """Passe 1 : chaîne du direct avec le seul discriminateur (rapide) ; garde le signal de bande de base
    de chaque ligne et la fréquence centrale (accord) à laquelle il a été transposé."""

    def __init__(self, fs):
        super().__init__(fs)
        self.captured = []

    def _discriminate(self, z, f0):
        dec = max(1, self.fs // self.PLL_RATE_HZ)
        self.captured.append((z[::dec].copy(), float(f0)))
        saved = self.THRESHOLD_EXT
        self.THRESHOLD_EXT = False
        try:
            return super()._discriminate(z, f0)
        finally:
            self.THRESHOLD_EXT = saved


class _Replay(WefaxStreamDemodulator):
    """Passe 3 : même chaîne, la boucle avant est remplacée par l'estimation avant + arrière."""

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
             sharpness="AUTO", pause_s=0.0, cancel=None):
    """Redémodule les lignes audio (int16 ou float) d'une carte. Renvoie (image uint8, confiance 0..1, bilan).

    `pause_s` : courte pause toutes les 50 lignes (le fil de la seconde passe laisse la main à l'interface).
    `cancel` : fonction sans argument ; si elle renvoie vrai, la passe s'arrête (renvoie None).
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
                conditioner=conditioner,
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
    if not cap.captured:
        rows, confs, used = first
        return rows, confs, {"lignes": len(rows), "lignes_boucle": 0, "avant_arriere": False}
    # passe 2 : boucle avant puis arrière sur toute la carte, d'un seul tenant
    zs = [z for z, _ in cap.captured]
    centres = [c for _, c in cap.captured]
    sizes = [len(z) for z in zs]
    zall = np.concatenate(zs)
    dec = max(1, fsi // cap.PLL_RATE_HZ)
    fsd = fsi / dec
    aref = float(np.percentile(np.abs(zall), 75)) + 1e-12
    if cancel is not None and cancel():
        return None
    fwd, _, _ = pll_track(zall, fsd, cap.PLL_WN_HZ, cap.PLL_ZETA, aref)
    if cancel is not None and cancel():
        return None
    bwd_r, _, _ = pll_track(zall[::-1], fsd, cap.PLL_WN_HZ, cap.PLL_ZETA, aref)
    bwd = np.empty_like(fwd)
    bwd[:-1] = -bwd_r[::-1][1:]  # incrément k→k+1 de la passe arrière
    bwd[-1] = fwd[-1]
    both = 0.5 * (fwd + bwd)
    freqs, pos = [], 0
    for n in sizes:
        freqs.append(both[pos : pos + n])
        pos += n
    out = run(_Replay(fsi, freqs, centres))
    if out is None:
        return None
    rows, confs, used = out
    return rows, confs, {"lignes": len(rows), "lignes_boucle": int(used), "avant_arriere": True}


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
    return out, cout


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


def build_second_pass(raw, audio, fs, shift, afc_hz, slope_px_per_line=0.0, rotation_quarters=0,
                      qrn_blanker=True, conditioner=True, sharpness="AUTO", restore=(True, True, False),
                      pause_s=0.003, cancel=None):
    """Seconde passe complète d'une carte terminée, sans interface (appelée dans un fil séparé).

    raw : image décodée de la première passe (après recadrages), audio : une ligne audio par ligne de raw.
    Renvoie None (annulée) ou un dict : decodee, confiance (uint8), corps (restauré, pente et rotation
    appliquées comme pour la première passe), bilan.
    """
    from wefax_station.dsp.chart_restore import restore_chart

    t0 = time.monotonic()
    res = redecode(audio, fs, shift, afc_hz=afc_hz, qrn_blanker=qrn_blanker, conditioner=conditioner,
                   sharpness=sharpness, pause_s=pause_s, cancel=cancel)
    if res is None:
        return None
    rows, conf, stats = res
    conf_u8 = np.clip(np.asarray(conf) * 255.0, 0, 255).astype(np.uint8)
    rows, conf_u8 = align_to(raw, rows, conf_u8)
    work, cw = rows.copy(), conf_u8.copy()
    for i in range(len(work)):
        s = int(round(i * float(slope_px_per_line)))
        if s:
            work[i] = np.roll(work[i], -s)
            cw[i] = np.roll(cw[i], -s)
    fft, tensor, adapt = restore
    processed = restore_chart(work, conf=cw, repair=bool(fft), flatten=bool(tensor), binarize=bool(adapt),
                              gentle=None) if (fft or tensor or adapt) else work
    body = np.rot90(processed, k=-int(rotation_quarters)) if rotation_quarters else processed
    n = min(len(raw), len(rows))
    stats.update(
        duree_s=round(time.monotonic() - t0, 1),
        bruit_fond_passe1=round(paper_noise(np.asarray(raw)[:n]), 1),
        bruit_fond_passe2=round(paper_noise(rows[:n]), 1),
    )
    return {"decodee": rows, "confiance": conf_u8, "corps": body, "bilan": stats}

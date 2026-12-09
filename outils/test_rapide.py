#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Tests rapides (≈ 1 min, sans fenêtre, sans poste ni carte son) : traitement du signal et analyse de texte.

À lancer après chaque modification de dsp/, rtty/ ou weather/ ; l'autotest complet (outils/autotest.py,
≈ 9 min) reste à passer avant chaque version.

Usage : python outils/test_rapide.py          Code retour 0 si tout est conforme.
"""

import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import numpy as np  # noqa: E402

from wefax_station.dsp.engine import WefaxSignalAndImageEngine  # noqa: E402
from wefax_station.dsp.wefax_demod import WefaxStreamDemodulator  # noqa: E402
from wefax_station.rtty.decoder import RTTYITA2Decoder  # noqa: E402
from wefax_station.sim.hf_channel import apply_channel  # noqa: E402
from wefax_station.sim.metrics import cer, image_score  # noqa: E402
from wefax_station.sim.signals import fm_from_frequency, rtty_signal, sitorb_signal, wefax_broadcast  # noqa: E402
from wefax_station.weather.marine_translate import translate_bulletin  # noqa: E402
from wefax_station.weather.rtty_repair import _F2L, fix_shifted_words  # noqa: E402

RESULTS = []
FS = 44100
RTTY_MSG = "ZCZC FQXX60 EDZW 141200\nSEEWETTERBERICHT 33560 41/98 12345 NNNN\n" * 2
NAVTEX_MSG = "ZCZC WE12\nMETEO FRANCE BULLETIN COTE MEDITERRANEE VENT OUEST 5 A 6 MER AGITEE\nNNNN\n"


def check(name, ok, detail=""):
    RESULTS.append((name, bool(ok)))
    print(f"  [{'OK' if ok else 'ÉCHEC'}]  {name}" + (f" — {detail}" if detail else ""))


def decode_text(sig, cfg, seed=4, **channel):
    y = apply_channel(sig, FS, seed=seed, **channel) if channel else sig
    dec = RTTYITA2Decoder(sample_rate=FS, **cfg)
    ring, text = np.zeros(int(0.6 * FS)), ""
    for i in range(0, len(y), 8000):
        blk = y[i:i + 8000]
        ring = np.concatenate([ring, blk])[-len(ring):]
        text += dec.feed_audio(blk, ring_buffer_2s=ring)[0]
    return text, dec


def rate(msg, text):
    return cer(msg.replace("\n", " "), text.replace("\r", "").replace("\n", " "))


def test_wefax():
    print("WEFAX")
    fs, n = 12000, 6000
    x = fm_from_frequency(np.full(n * 60, 1940.0), fs)
    d = WefaxStreamDemodulator(fs)
    d.n = fs * 1800
    rng = np.random.default_rng(1)
    rows = []
    for i in range(60):
        d.afc_hz = 40.0 + rng.normal(0.0, 0.3)
        rows.append(d.process_line(x[i * n:(i + 1) * n])[0].astype(float))
    r = np.array(rows[5:])
    check("Pas de strie en début de ligne malgré les pas d'AFC", r[:, :20].std() < 2.0, f"{r[:, :20].std():.2f}")

    chart = np.full((60, 1809), 245, np.uint8)
    chart[20:40, 300:1500] = 20
    audio, info = wefax_broadcast(chart, fs=fs, phasing_lines=30, black_tail_s=1.0)
    y = apply_channel(audio, fs, seed=3, snr_db=15)
    e = WefaxSignalAndImageEngine(fs)
    e.fm_center_hz, e.fm_shift_hz = 1900.0, 800.0
    rows, flags, pos, rem = [], [], 0, 0.0
    while True:
        spl = e.samples_per_line()
        k = int(spl + rem)
        rem = spl + rem - k
        if pos + k > len(y):
            break
        row, flag = e.demodulate_line_fm(y[pos:pos + k], 1809, True, True)
        rows.append(row)
        flags.append(flag)
        pos += k
    check("START et STOP reconnus", flags.count("START_576") >= 3 and flags.count("STOP") >= 2,
          f"START {flags.count('START_576')}, STOP {flags.count('STOP')}")
    first = int(np.ceil(info["image_start_sample"] / (0.5 * fs)))
    w = chart.shape[1]
    frac = np.arange(w) / w
    exp = np.full(chart.shape, 255.0)
    body = frac >= 0.05
    for i, rr in enumerate(chart):
        exp[i, body] = np.interp((frac[body] - 0.05) / 0.95 * (w - 1), np.arange(w), rr)
    corr = image_score(exp[1:-1], np.array(rows)[first:first + len(chart) - 2])["corr"]
    check("Carte décodée fidèle (SNR 15 dB)", corr > 0.9, f"corrélation {corr:.3f}")


def test_text():
    print("RTTY / NAVTEX")
    rtty = dict(baud=50, shift_hz=450, center_hz=1900, protocol="RTTY_ITA2")
    nav = dict(baud=100, shift_hz=170, center_hz=1700, protocol="NAVTEX_SITORB")
    sig_r, sig_n = rtty_signal(RTTY_MSG, FS), sitorb_signal(NAVTEX_MSG, FS)
    for name, sig, msg, cfg, kw, limit in (
        ("RTTY propre", sig_r, RTTY_MSG, rtty, dict(snr_db=30), 0.0),
        ("RTTY SNR 2 dB", sig_r, RTTY_MSG, rtty, dict(snr_db=2), 0.02),
        ("RTTY accord +60 Hz", sig_r, RTTY_MSG, rtty, dict(snr_db=5, freq_offset_hz=60), 0.06),
        ("RTTY flutter 20 dB", sig_r, RTTY_MSG, rtty, dict(snr_db=20, fading="flutter"), 0.35),
        ("NAVTEX propre", sig_n, NAVTEX_MSG, nav, dict(snr_db=30), 0.0),
        ("NAVTEX accord -90 Hz", sig_n, NAVTEX_MSG, nav, dict(snr_db=5, freq_offset_hz=-90), 0.03),
    ):
        text, _dec = decode_text(sig, cfg, **kw)
        c = rate(msg, text)
        check(name, c <= limit, f"CER {c * 100:.1f} % (limite {limit * 100:.0f} %)")
    text, dec = decode_text(rtty_signal(RTTY_MSG, FS, mark_high=False), rtty, snr_db=8)
    check("RTTY polarité inversée reconnue", rate(RTTY_MSG, text) == 0 and dec.last_metrics["inverted"],
          dec.last_metrics["polarity_used"])
    noise = np.random.default_rng(0).normal(0, 0.3, FS * 30)
    junk, dec = decode_text(noise, rtty)
    check("Bruit seul : aucun caractère, accord immobile", junk == "" and abs(dec.center_hz - 1900) < 1,
          f"{len(junk)} caractère(s), centre {dec.center_hz:.1f} Hz")


def test_shift_repair():
    print("Inversion lettres / chiffres")
    l2f = {v: k for k, v in _F2L.items()}

    def figs(w):
        return "".join(l2f.get(c, c) for c in w)

    ok = "GENERAL SYNOPSIS:\nLOW 1002 MOVING EAST. GALE WARNING FOR LION.\n"
    bad = "GENERAL SYNOPSIS:\n" + figs("LOW") + " 1002 MOVING EAST. " + figs("GALE") + " " + figs("WARNING") + " FOR LION.\n"
    check("Mots décalés remis en lettres, traduction identique", translate_bulletin(bad) == translate_bulletin(ok))
    keep = "ZCZC FQXX60 EDZW 141200\n33560 41/98 12345 NNNN\n12.5 N 3.4 E ( 1012 HPA ) DDH47 1200Z 4-5, 7."
    check("Nombres, positions, groupes chiffrés et indicatifs jamais modifiés", fix_shifted_words(keep) == (keep, 0))


def test_aprs():
    print("APRS météo (VHF, AFSK 1 200 Bd)")
    from scipy import signal as sp_signal

    from wefax_station.aprs.afsk import AfskDemodulator
    from wefax_station.aprs.ax25 import encode_frame, frame_to_raw_bits
    from wefax_station.aprs.wx import parse_weather

    fs = 22050
    infos = [f"!4334.50N/00702.10E_220/008g015t059r000p012P005h78b10123 n{k}" for k in range(8)]
    parts = []
    for info in infos:
        raw = np.asarray(frame_to_raw_bits(encode_frame("F4XYZ-13", "APRS", info, ("WIDE1-1",))))
        spb = fs / 1200.0 * 1.001  # horloge d'émission décalée de 1 000 ppm
        idx = np.minimum((np.arange(int(len(raw) * spb)) / spb).astype(int), len(raw) - 1)
        parts += [np.zeros(fs // 4), fm_from_frequency(np.where(raw[idx] == 1, 1200.0, 2200.0), fs)]
    x = np.concatenate(parts + [np.zeros(fs // 4)])
    b, a = sp_signal.butter(1, 1000, fs=fs)  # désaccentuation FM : 2 200 Hz affaibli
    x = sp_signal.lfilter(b, a, x)
    x = x + np.random.default_rng(3).normal(0, np.sqrt(np.mean(x ** 2) / 10 ** 0.6), len(x))
    dem = AfskDemodulator(fs)
    got = []
    for i in range(0, len(x), 1000):
        got += dem.process(x[i:i + 1000])
    reps = [r for r in (parse_weather(g) for g in got) if r]
    check("Trames décodées (désaccentuation, bruit, horloge décalée)", len(got) == len(infos), f"{len(got)}/{len(infos)}")
    r = reps[0] if reps else {}
    check("Relevé météo converti (vent, °C, hPa, %)",
          r.get("wind_dir_deg") == 220 and r.get("temp_c") == 15.0 and r.get("pressure_hpa") == 1012.3
          and r.get("humidity_pct") == 78 and abs(r.get("lat", 0) - 43.575) < 1e-3)
    dem = AfskDemodulator(fs)
    rng = np.random.default_rng(9)
    junk = sum(len(dem.process(rng.normal(0, 0.1, fs))) for _ in range(60))
    check("Bruit seul : aucune trame inventée (1 min)", junk == 0)


def main():
    t0 = time.time()
    for t in (test_wefax, test_text, test_shift_repair, test_aprs):
        try:
            t()
        except Exception as exc:  # un test qui plante est un échec, les autres continuent
            check(t.__name__, False, repr(exc))
    bad = [r for r in RESULTS if not r[1]]
    print(f"\nRésultat : {len(RESULTS) - len(bad)}/{len(RESULTS)} conformes en {time.time() - t0:.0f} s.")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())

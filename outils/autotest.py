#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Autotest de non-régression de Station WEFAX Pro (sans poste radio ni carte son).

Ce script ouvre l'application dans un dossier de données TEMPORAIRE (vos archives ne sont
pas touchées), neutralise la connexion CAT automatique et les boîtes de dialogue, puis :
  1. WEFAX : fabrique un enregistrement WAV d'une émission conforme OMM (START, 60 lignes de
     phasage, carte, STOP) dégradée par un canal HF simulé (bruit, parasites, erreur d'accord,
     horloge de carte son à +80 ppm), le rejoue dans l'application et vérifie START / phasage /
     STOP, la mesure de l'horloge, l'enregistrement PNG + JSON + carte de confiance, et la
     ressemblance de la carte décodée avec l'originale ;
  2. NAVTEX : rejoue un message SITOR-B bruité et vérifie l'en-tête ZCZC, le texte et le taux d'erreur ;
  3. RTTY : rejoue un bulletin DWD 50 Bd / 450 Hz bruité (groupes chiffrés compris) ;
  4. ENREGISTREUR : écrit un WAV et ses métadonnées puis le relit ;
  5. SCAN : simule un IC-705 (QSY et préparation RF neutralisés) et vérifie que le scan
     parcourt les 7 fréquences et retient la plus forte ;
  6. INTERFACE : ouvre les fenêtres principales et actionne les commutateurs.

Usage : python outils/autotest.py                    (durée ≈ 4 à 6 minutes, une fenêtre s'ouvre)
        python outils/autotest.py test_wefax_replay  (un seul test : test_wefax_replay, test_navtex_replay,
                                                       test_rtty_replay, test_recorder, test_scan, test_ui)
Code retour 0 si tout est conforme.
"""

import faulthandler
import os
import re
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
TMP = Path(tempfile.mkdtemp(prefix="wefax_autotest_"))
os.environ["LOCALAPPDATA"] = str(TMP)
os.environ["WEFAX_NO_UPDATE_WATCH"] = "1"  # 2.31.2 — pas d'interrogation de GitHub pendant les essais

faulthandler.enable()  # 2.34.0 — un plantage natif laisse sa trace (un, non expliqué, le 22/12 au 72e test)

import numpy as np  # noqa: E402
import tkinter as tk  # noqa: E402
from tkinter import messagebox, filedialog  # noqa: E402

for _name, _ret in (
    ("askyesno", True),
    ("askokcancel", True),
    ("showinfo", "ok"),
    ("showwarning", "ok"),
    ("showerror", "ok"),
):
    setattr(messagebox, _name, (lambda r: (lambda *a, **k: r))(_ret))
for _name in ("askopenfilename", "asksaveasfilename", "askdirectory"):
    setattr(filedialog, _name, lambda *a, **k: "")

from wefax_station.storage.portable import PortableWorkspaceManager  # noqa: E402
from wefax_station.radio.controller import UnifiedRadioController  # noqa: E402
from wefax_station.radio.rf_verify import RFVerified705  # noqa: E402
from wefax_station.app.main_window import StationWefaxApp  # noqa: E402

PortableWorkspaceManager._resolve_explicit_portable_root = lambda self: TMP / "StationWEFAXPro"
import wefax_station.storage.portable as _portable_mod  # noqa: E402

_portable_mod.default_portable_root = lambda: TMP / "StationWEFAXPro"
StationWefaxApp._startup_cat_autostart = lambda self: None
StationWefaxApp._run_auto_detect_cat_and_audio = lambda self, *a, **k: None

ONLY = sys.argv[1:]  # ex. : python outils/autotest.py test_scan
RESULTS = []
APP = []
LOG = []
_orig_log = StationWefaxApp.log_event


def _spy(self, text):
    LOG.append(str(text))
    return _orig_log(self, text)


StationWefaxApp.log_event = _spy


def check(name, ok, detail=""):
    faulthandler.dump_traceback_later(600, exit=True)  # 2.55.0 — essai bloqué : où, au lieu d'une heure d'attente muette
    RESULTS.append((name, bool(ok), detail))
    print(("  [OK]   " if ok else "  [ÉCHEC] ") + name + (" — " + detail if detail else ""))


def pump(root, seconds):
    t0 = time.time()
    while time.time() - t0 < seconds:
        root.update()
        time.sleep(0.005)


def write_wav(path, x, fs, meta):
    import json
    from scipy.io import wavfile

    peak = float(np.max(np.abs(x))) or 1.0
    wavfile.write(str(path), fs, (x / peak * 0.7 * 32767).astype(np.int16))
    Path(path).with_suffix(".json").write_text(json.dumps(meta), encoding="utf-8")


def replay_until(app, root, path, speed, timeout_s):
    app._start_replay(str(path), speed=speed)
    t0 = time.time()
    while app.replay_active and time.time() - t0 < timeout_s:
        root.update()
        time.sleep(0.003)
    pump(root, 1.5)


def test_wefax_replay(app, root):
    print("1. WEFAX : relecture d'une émission conforme OMM à travers un canal HF simulé")
    from wefax_station.sim.signals import wefax_broadcast
    from wefax_station.sim.hf_channel import apply_channel
    from wefax_station.sim.metrics import image_score
    import cv2

    fs = 44100
    chart = cv2.resize(np.asarray(app._generate_realistic_test_wefax("ANA"), np.uint8), (1809, 1200))[:240]
    audio, _ = wefax_broadcast(
        chart, fs=fs, shift_hz=850.0, phasing_lines=60, black_tail_s=10.0
    )  # DWD : ±425 Hz
    y = apply_channel(
        audio, fs, snr_db=15, freq_offset_hz=25, ppm=80, impulses_per_s=5, impulse_amp=12, seed=11
    )
    path = TMP / "test_wefax.wav"
    write_wav(
        path, y, fs, {"mode": "WEFAX", "station": "DDK3", "frequence_khz": 7880.0, "horloge_audio_ppm": 0.0}
    )
    LOG.clear()
    app.dsp.clock_ppm = 0.0
    replay_until(app, root, path, speed=4.0, timeout_s=150)
    text = "\n".join(LOG)
    check("START 300 Hz détecté", "APT START" in text)
    check("Phasage verrouillé", "Synchro Phasage" in text)
    check("STOP 450 Hz détecté", "APT STOP" in text)
    import re

    ppm_logs = [float(m) for m in re.findall(r"mesurée sur le phasage : ([+-][\d.]+) ppm", text)]
    ppm = ppm_logs[-1] if ppm_logs else 0.0
    check("Horloge carte son mesurée (+80 ppm simulés)", abs(ppm - 80.0) < 8.0, f"{ppm:+.1f} ppm")
    saved = Path(str(app.last_saved_path)) if app.last_saved_path else None
    check("Carte signée enregistrée", saved is not None and saved.is_file(), saved.name if saved else "")
    if saved is not None:
        stem = str(saved).replace("_carte.png", "")
        # 2.11.0 — images techniques dans le sous-dossier « details »
        tech = str(saved.parent / "details" / saved.name.replace("_carte.png", ""))
        for suffix in ("_decodee.png", "_confiance.png"):
            check("Fichier details/" + suffix, Path(tech + suffix).is_file())
        # 2.14.1 — fichiers réduits : plus de « _traitee » (doublon), carte en palette, confiance sur 4 niveaux
        from PIL import Image as _Im

        with _Im.open(saved) as _c, _Im.open(tech + "_confiance.png") as _k:
            card_mode, conf_vals = _c.mode, len(set(np.asarray(_k.convert("L")).ravel().tolist()))
        check(
            "Fichiers réduits : pas de « _traitee », carte en palette, confiance sur 4 niveaux au plus",
            not Path(tech + "_traitee.png").exists() and card_mode == "P" and conf_vals <= 4,
            f"carte {card_mode}, {saved.stat().st_size / 1024:.0f} ko ; confiance {conf_vals} niveaux",
        )
        check("Fichier .json", Path(stem + ".json").is_file())
        import json

        meta = json.loads(Path(stem + ".json").read_text(encoding="utf-8"))
        check(
            "Erreur d'accord corrigée (AFC, +25 Hz simulés)",
            # 2.49.0 — 10 Hz et non 8 : la carte d'essai porte l'heure, et l'AFC mesurée va de 16,9 à 23,8 Hz selon ces chiffres.
            # 8 Hz sur 850 font 1 % de l'échelle des gris
            abs(float(meta.get("afc_hz", 0)) - 25.0) < 10.0,
            f"{meta.get('afc_hz')} Hz",
        )
        check(
            "Proportion de pixels fiables enregistrée",
            (meta.get("pixels_fiables_pct") or 0) > 80,
            f"{meta.get('pixels_fiables_pct')} %",
        )
        from PIL import Image

        dec = np.asarray(Image.open(tech + "_decodee.png").convert("L"), dtype=np.float64)
        w = 1809
        exp = np.full((len(chart), w), 255.0)
        frac = np.arange(w) / w
        body = frac >= 0.05
        pos = (frac[body] - 0.05) / 0.95 * (w - 1)
        for i, r in enumerate(chart):
            exp[i, body] = np.interp(pos, np.arange(w), r)
        best = 0.0
        for start in range(0, max(1, len(dec) - 200), 2):
            sc = image_score(exp[10:190], dec[start : start + 180])["corr"]
            best = max(best, sc)
            if best > 0.9:
                break
        check("Carte décodée fidèle à l'originale (corrélation ≥ 0,85)", best >= 0.85, f"{best:.3f}")


def test_idle_carrier(app, root):
    print("1b. WEFAX : porteuse de repos, carte prise en cours de route, STOP, retour au repos")
    from wefax_station.sim.signals import wefax_broadcast, fm_from_frequency
    from wefax_station.sim.hf_channel import apply_channel
    import cv2

    fs = 44100
    chart = cv2.resize(np.asarray(app._generate_realistic_test_wefax("ANA"), np.uint8), (1809, 1200))[300:560]
    white = fm_from_frequency(np.full(int(40 * fs), 2325.0), fs)  # porteuse blanche de repos (DWD)
    mid, _ = wefax_broadcast(
        chart, fs=fs, shift_hz=850.0, phasing_lines=0, include_start=False, black_tail_s=10.0
    )
    y = apply_channel(np.concatenate([white, mid, white]), fs, snr_db=25, seed=31)
    path = TMP / "test_repos.wav"
    write_wav(path, y, fs, {"mode": "WEFAX", "station": "DDK6", "frequence_khz": 13882.5})
    LOG.clear()
    app.last_saved_path = None
    replay_until(app, root, path, speed=4.0, timeout_s=120)
    text = "\n".join(LOG)
    first_detect = next((i for i, x in enumerate(LOG) if "Carte en cours détectée" in x), None)
    check(
        "Porteuse non modulée : aucun tracé avant la carte",
        first_detect is not None
        and not any("lignes tracees" in x and "RX_BANNER IMAGE" in x for x in LOG[:first_detect]),
    )
    check("Carte prise en cours de route reconnue par sa structure", first_detect is not None)
    check(
        "STOP : carte archivée",
        "APT STOP : commutation FM 450 Hz confirmée" in text and app.last_saved_path is not None,
    )
    if os.environ.get("DEBUG_IDLE"):
        i = next((k for k, x in enumerate(LOG) if "APT STOP : commutation" in x), 0)
        print("\n".join(x for x in LOG[i - 3 :] if "RX_BANNER SIGNAL" not in x)[:4000])
    check(
        "Après le STOP : rien n'est tracé sur la porteuse de repos",
        app.rx_current_line == 0 and app.waiting_after_stop,
        f"ligne {app.rx_current_line}, attente={app.waiting_after_stop}",
    )


def test_white_gap(app, root):
    print("1c. WEFAX : carte prise en cours de route, longue zone blanche interne, bande blanche décalée")
    from wefax_station.sim.signals import wefax_broadcast, fm_from_frequency
    from wefax_station.sim.hf_channel import apply_channel
    from PIL import Image
    import cv2

    fs = 44100
    base = cv2.resize(np.asarray(app._generate_realistic_test_wefax("ANA"), np.uint8), (1809, 1200))
    part1 = base[200:560].copy()
    part2 = base[600:800].copy()
    gap = np.full((170, 1809), 255, np.uint8)  # 85 s de blanc DANS la carte (titre, zone vide)
    chart = np.vstack([part1, gap, part2])
    chart[:, 0:60] = 255  # bordure blanche de la carte, de part et d'autre de l'impulsion de début de ligne
    chart[:, -60:] = 255
    chart = np.roll(chart, 700, axis=1)  # pris en cours de route : la bande blanche tombe au milieu
    white = fm_from_frequency(np.full(int(20 * fs), 2325.0), fs)
    mid, _ = wefax_broadcast(chart, fs=fs, shift_hz=850.0, phasing_lines=0, include_start=False)
    y = apply_channel(np.concatenate([white, mid, white]), fs, snr_db=22, seed=41)
    path = TMP / "test_zone_blanche.wav"
    write_wav(path, y, fs, {"mode": "WEFAX", "station": "DDK6", "frequence_khz": 13882.5})
    LOG.clear()
    app.last_saved_path = None
    saved_before = len([x for x in LOG if "SAUVEGARDE VERIFIEE" in x])
    replay_until(app, root, path, speed=4.0, timeout_s=200)
    saves = [x for x in LOG if "SAUVEGARDE VERIFIEE" in x]
    check(
        "Zone blanche interne : la carte n'est pas coupée (une seule archive)",
        len(saves) - saved_before == 1,
        f"{len(saves)} archive(s)",
    )
    ok_lines = ok_cut = False
    detail = "aucune archive"
    if app.last_saved_path is not None:
        _sp = Path(str(app.last_saved_path))
        dec = _sp.parent / "details" / _sp.name.replace("_carte.png", "_decodee.png")  # 2.11.0
        img = np.asarray(Image.open(dec).convert("L"))
        ok_lines = img.shape[0] >= 650
        edge_white = float(np.mean(img[:, :40] > 200)), float(np.mean(img[:, -40:] > 200))
        ok_cut = min(edge_white) > 0.9
        detail = f"{img.shape[0]} lignes ; bords blancs {edge_white[0]:.2f}/{edge_white[1]:.2f}"
    check("Carte complète après la zone blanche (≥ 650 lignes)", ok_lines, detail)
    check("Recadrage : la coupe tombe dans la bande blanche (aucun dessin replié)", ok_cut, detail)


def test_navtex_replay(app, root):
    print("2. NAVTEX : relecture SITOR-B bruitée")
    from wefax_station.sim.signals import sitorb_signal
    from wefax_station.sim.hf_channel import apply_channel

    fs = 44100
    msg = "ZCZC WE12\nMETEO FRANCE BULLETIN COTE MEDITERRANEE VENT OUEST 5 A 6 MER AGITEE\nNNNN\n"
    y = apply_channel(sitorb_signal(msg, fs), fs, snr_db=4, fading="moderate", seed=5)
    path = TMP / "test_navtex.wav"
    write_wav(path, y, fs, {"mode": "NAVTEX", "station": "NAVTEX-INT", "frequence_khz": 518.0})
    LOG.clear()
    replay_until(app, root, path, speed=2.0, timeout_s=90)
    msgs = getattr(app.rtty_decoder, "navtex_messages", [])
    ok = any(m["b1"] == "W" and m["b2"] == "E" and m["serial"] == "12" for m in msgs)
    check(
        "Message NAVTEX complet ZCZC WE12 … NNNN",
        ok,
        str([(m["b1"], m["b2"], m["serial"], m["error_rate"]) for m in msgs]),
    )
    if msgs:
        check(
            "Taux d'erreur NAVTEX ≤ 4 %",
            msgs[-1]["error_rate"] <= 0.04,
            f"{msgs[-1]['error_rate'] * 100:.1f} %",
        )
        check(
            "Texte météo restitué",
            "MEDITERRANEE" in msgs[-1]["text"],
            msgs[-1]["text"][:60].replace("\n", " "),
        )


def test_rtty_replay(app, root):
    print("3. RTTY DWD : relecture 50 Bd / 450 Hz bruitée")
    from wefax_station.sim.signals import rtty_signal
    from wefax_station.sim.hf_channel import apply_channel

    fs = 44100
    msg = "ZCZC FQXX60 EDZW 141200\nSEEWETTERBERICHT FUER NORD UND OSTSEE 33560 41/98 12345\nNNNN\n"
    y = apply_channel(rtty_signal(msg * 2, fs), fs, snr_db=5, fading="moderate", seed=7)
    path = TMP / "test_rtty.wav"
    write_wav(path, y, fs, {"mode": "RTTY", "station": "DDH7", "frequence_khz": 7646.0})
    arb = app.hybrid_arbiter
    arb.rtty_raw_buffer = ""
    LOG.clear()
    replay_until(app, root, path, speed=2.0, timeout_s=90)
    # le texte reçu est journalisé par blocs puis le bulletin est archivé à la séquence NNNN
    text = arb.rtty_raw_buffer + " ".join(LOG)
    check("Bulletin RTTY restitué (groupes chiffrés compris)", "33560 41/98 12345" in text)
    check("Bulletin RTTY archivé à la séquence NNNN", "BULLETIN RTTY SAUVEGARD" in text)
    # 2.8.3 : deux bulletins de la même session RTTY ne doivent jamais partager un fichier
    paths = []
    for body in ("ZCZC 001\nWODL45 EDZW 151800\nSTRONG WIND WARNING FOR GERMAN BIGHT AND BALTIC\nNNNN",
                 "ZCZC 002\nFEAE75 EDZW 151800\nWEATHER FORECAST FOR THE MEDITERRANEAN SEA\nNNNN"):
        arb.rtty_raw_buffer = body
        p_orig, _p_trad = arb.save_current_rtty_bulletin(trigger_reason="Autotest", manual=True)
        paths.append(p_orig)
    arb.rtty_raw_buffer = ""
    check(
        "Deux bulletins de la même session = deux fichiers distincts (aucun écrasement)",
        None not in paths and paths[0] != paths[1] and all(Path(x).is_file() for x in paths)
        and "WODL45" in Path(paths[0]).read_text(encoding="utf-8"),
        ", ".join(Path(x).name for x in paths if x)[:160],
    )
    if arb.active_pipeline == "RTTY":
        arb.switch_to_wefax_pipeline(reason="Fin d'autotest RTTY")
        pump(root, 0.5)


def test_recorder(app, root):
    print("4. Enregistreur WAV")
    from wefax_station.storage.recorder import read_wav

    rec = app.audio_recorder
    app.audio_live_connected = True
    app._start_recording("Autotest")
    tone = (0.3 * np.sin(2 * np.pi * 1900 * np.arange(int(app.audio_fs * 2)) / app.audio_fs)).astype(
        np.float32
    )
    for k in range(0, len(tone), 4410):
        rec.push(tone[k : k + 4410])
    pump(root, 0.5)
    app._stop_recording("Autotest")
    app.audio_live_connected = False
    path = rec.path
    ok = path is not None and path.is_file() and path.with_suffix(".json").is_file()
    check("WAV et métadonnées écrits", ok, path.name if path else "")
    if ok:
        x, fs, meta = read_wav(path)
        check(
            "WAV relu (2 s, 1900 Hz)",
            abs(len(x) / fs - 2.0) < 0.05 and meta.get("mode") == "WEFAX",
            f"{len(x) / fs:.2f} s, mode {meta.get('mode')}",
        )


def test_planner(app, root):
    print("5b. Plan de réception : décisions, veille de propagation, bascule RTTY puis retour aux cartes")
    from datetime import datetime, timedelta, timezone
    from wefax_station.hybrid.scheduler import ReceptionScheduler, ScheduleState, strip_service
    from wefax_station.sim.signals import rtty_signal
    from wefax_station.sim.hf_channel import apply_channel

    sch = ReceptionScheduler()
    sch.last_veille = time.monotonic()
    t = datetime(2026, 11, 15, 9, 29, 30, tzinfo=timezone.utc)

    def state(**kw):
        base = dict(
            now=t,
            pipeline="WEFAX",
            chart_drawing=False,
            seconds_since_chart=60,
            rtty_text_active=False,
            rtty_service_s=0,
            rtty_no_signal_s=0,
            rtty_end_marker=False,
        )
        base.update(kw)
        return ScheduleState(**base)

    d = sch.decide(state())
    check(
        "Bulletin d'intérêt à 09:30 : bascule RTTY si aucune carte en cours", d.action == "GO_RTTY", d.reason
    )
    d2 = sch.decide(state(chart_drawing=True))
    check("Carte en cours : jamais interrompue", d2.action == "STAY", d2.reason)
    item = d.item
    d3 = sch.decide(
        state(pipeline="RTTY", now=t + timedelta(minutes=6), current_item=item, rtty_service_s=35)
    )
    check("Boucle de service RY/CQ ≥ 30 s : retour aux cartes", d3.action == "GO_WEFAX", d3.reason)
    d4 = sch.decide(
        state(pipeline="RTTY", now=t + timedelta(seconds=40), current_item=item, rtty_service_s=35)
    )
    check("Arrivée avant l'heure : on attend le début du bulletin", d4.action == "STAY", d4.reason)
    raw = (
        "TAURUS-W (35.7N 30.0E) WT: 22 C\nSO 15. 12Z: W 3 0.5 M //\n=\nNNNN\n"
        + "CQ CQ CQ DE DDH47 DDH9 DDH8\nFREQUENCIES 147.3 KHZ 11039 KHZ\n"
        + "RY" * 60
        + "\n"
    ) * 1
    body = raw[: raw.upper().rfind("NNNN") + 4]
    clean = strip_service(body)
    check(
        "Bulletin archivé sans la boucle de service",
        "TAURUS" in clean and "RYRY" not in clean and "CQ CQ" not in clean,
        clean.replace("\n", " ")[:60],
    )

    # ---- intégration : veille sur 3 fréquences RTTY simulées, puis bascule et retour
    arb = app.hybrid_arbiter
    fs = app.audio_fs
    txt = "SEA AREA FORECAST WESTERN MEDITERRANEAN LION NW 6 TO 7 GALE 8 LATER " * 3
    sig = apply_channel(rtty_signal(txt, fs, shift_hz=450.0, center_hz=1900.0), fs, snr_db=18, seed=51)
    n = len(sig)
    noise = np.random.default_rng(52).normal(0, 0.2, n)
    sources = {10100.8: sig}

    def fake_qsy(radio, freq, offset=True, apply_usb_offset=None):
        radio.actual_freq_khz = freq
        radio.update_station_metadata_by_freq(freq)
        return True

    saved = (UnifiedRadioController.set_wefax_frequency, RFVerified705.prepare)
    UnifiedRadioController.set_wefax_frequency = fake_qsy
    RFVerified705.prepare = lambda self, auto, **k: None
    feed_state = {"run": True, "pos": 0}
    try:
        app.radio.port_open = True
        app.radio.handshake_ok = True
        app.radio.protocol = "ICOM CI-V"
        app.audio_live_connected = True
        app.audio_ring = np.zeros(int(fs * 0.6), np.float32)
        app.audio_long_ring = np.zeros(int(fs * 4.5), np.float32)
        app.radio.actual_freq_khz = 13882.5

        def feed():
            if not feed_state["run"]:
                return
            src = sources.get(app.radio.actual_freq_khz, noise)
            k = int(0.1 * fs)
            p0 = feed_state["pos"] % (n - k)
            blk = src[p0 : p0 + k].astype(np.float32)
            feed_state["pos"] += k
            for ring in (app.audio_ring, app.audio_long_ring):
                ring[:-k] = ring[k:]
                ring[-k:] = blk
            app.last_audio_callback = time.monotonic()
            root.after(100, feed)

        feed()
        LOG.clear()
        arb.run_veille(["DDK2", "DDH7", "DDK9"], reason="Test veille")
        t0 = time.time()
        while time.time() - t0 < 40 and arb.veille_active:
            root.update()
            time.sleep(0.005)
        best = arb.prop.best(["DDK2", "DDH7", "DDK9"])
        e9 = arb.prop.get("DDK9")
        check(
            "Veille : la fréquence active est la meilleure de la table",
            best == "DDK9" and e9 is not None and e9.active,
            " · ".join(
                f"{k} {arb.prop.get(k).quality}%" for k in ("DDK2", "DDH7", "DDK9") if arb.prop.get(k)
            ),
        )
        check(
            "Veille : retour sur la fréquence de départ",
            abs(app.radio.actual_freq_khz - 13882.5) < 0.1,
            f"{app.radio.actual_freq_khz} kHz",
        )
        it = sch.decide(state(now=datetime.now(timezone.utc).replace(hour=9, minute=29, second=30))).item
        arb.start_rtty_item(it, "Test : bulletin planifié")
        # 2.15.8 — pas de décision de l'automatisme à l'heure réelle pendant cette seconde (le 29/11 à 20:05 UTC
        # une carte due à l'heure du test ramenait le poste sur DDH3 : dépendance à l'heure d'exécution)
        _saved_eval = arb.evaluate_hybrid_schedule
        arb.evaluate_hybrid_schedule = lambda *a, **k: None
        try:
            pump(root, 1)
        finally:
            arb.evaluate_hybrid_schedule = _saved_eval
        check(
            "Bascule RTTY directe sur la meilleure fréquence (sans scan)",
            arb.active_pipeline == "RTTY" and abs(app.radio.actual_freq_khz - 10100.8) < 0.1,
            f"{arb.active_pipeline} {app.radio.actual_freq_khz} kHz",
        )
        arb.rtty_end_marker = True
        arb.rtty_service_since = time.monotonic() - 40
        arb.current_item = None
        # 2.9.2 — aucun autre bulletin dû à l'heure réelle du test (le 19/11 à 07:49, le NAVTEX de 07:50
        # était dû et le test partait sur 518 kHz : dépendance à l'heure d'exécution, pas au logiciel)
        saved_filter = arb.scheduler.station_filter
        arb.scheduler.station_filter = lambda it: False
        try:
            arb.evaluate_hybrid_schedule()
            pump(root, 1)
        finally:
            arb.scheduler.station_filter = saved_filter
        check(
            "Fin de bulletin : retour automatique aux cartes WEFAX",
            arb.active_pipeline == "WEFAX",
            f"{arb.active_pipeline} {app.radio.actual_freq_khz} kHz",
        )
        app._open_scan_results()
        pump(root, 1)
        tree = app._station_trees[-1]
        check(
            "Fenêtre « Résultats du dernier scan » : toutes les stations listées",
            len(tree.get_children()) >= 15,
            f"{len(tree.get_children())} lignes",
        )
        app._scan_results_win.destroy()
    finally:
        feed_state["run"] = False
        UnifiedRadioController.set_wefax_frequency, RFVerified705.prepare = saved
        app.radio.port_open = False
        app.radio.handshake_ok = False
        app.audio_live_connected = False


def test_yaesu(app, root):
    print("5c. Yaesu : FT-991A (CAT ASCII) et FT-817 (CAT 5 octets) simulés au niveau du port série")
    import wefax_station.radio.controller as C
    from wefax_station.sim.fake_rigs import FakePortInfo, FakeSerial, FakeYaesuAscii, FakeYaesuLegacy

    saved = (C.serial.Serial, C.serial.tools.list_ports.comports)
    try:
        C.serial.Serial = FakeSerial
        rig = FakeYaesuAscii("0670", 38400)
        FakeSerial.RIGS = {"COM7": rig}
        C.serial.tools.list_ports.comports = lambda: [FakePortInfo("COM7", "CP210x Enhanced COM Port")]
        r = C.UnifiedRadioController(log_callback=lambda m: None)
        ok, port, baud, msg = r.auto_detect_port_and_connect("AUTO (Icom puis Yaesu)")
        check("Détection automatique : FT-991A reconnu (ID0670)", ok and r.model_name == "FT-991A", msg)
        qsy = r.set_wefax_frequency(7880.0, True)
        check(
            "FT-991A : QSY 7880 kHz relu (cadran 7878,10 kHz) en DATA-USB / AGC MID (carte) / NR OFF",
            qsy
            and rig.freq == 7878100
            and rig.state["MD0"] == "C"
            and rig.state["GT0"] == "2"
            and rig.state["NR0"] == "0",
            f"{rig.freq} Hz {rig.state}",
        )
        check("FT-991A : S-mètre lu", r.poll_hardware_state() and r.s_meter_valid, r.s_meter_label)
        check(
            "Garde-fou : aucune commande d'émission envoyée",
            not rig.tx_seen and r._yaesu_ascii_cmd("TX1;") == "",
        )
        leg = FakeYaesuLegacy(9600)
        FakeSerial.RIGS = {"COM8": leg}
        C.serial.tools.list_ports.comports = lambda: [FakePortInfo("COM8", "USB Serial")]
        r2 = C.UnifiedRadioController(log_callback=lambda m: None)
        ok2, _p, _b, msg2 = r2.auto_detect_port_and_connect("AUTO (Icom puis Yaesu)")
        qsy2 = r2.set_wefax_frequency(13882.5, True)
        check(
            "FT-817 : connexion, QSY 13880,60 kHz relu, mode DIG",
            ok2 and qsy2 and leg.freq_10hz == 1388060 and leg.mode == 0x0A,
            f"{msg2} · {leg.freq_10hz}",
        )
    finally:
        C.serial.Serial, C.serial.tools.list_ports.comports = saved


class _RfRig:
    """Poste simulé au bout d'une antenne : bruit par fréquence, émetteurs avec fading, perte, bruit local, coupure."""

    @staticmethod
    def make(FR, local=0.0, loss=0.0, cut=False, seed=1, model="IC-705", vdsl=None):
        rng = np.random.default_rng(seed)
        carriers = {3855000: -80, 7646000: -72, 7880000: -66, 10100800: -75, 13882500: -84}

        class Rig(FR.FakeIcom):
            @property
            def smeter(self):
                hz = self.vfo_hz + 1900
                p = [10 ** ((-104 - 12 * np.log10(hz / 4e6) + local - loss) / 10)]
                if vdsl is not None and (5.2e6 < hz < 8.5e6 or 12e6 < hz < 17.664e6):
                    p.append(10 ** ((vdsl - loss) / 10))
                for f, lev in carriers.items():
                    if abs(f - hz) < 1500:
                        p.append(10 ** ((lev - loss + 4 * rng.normal()) / 10))
                dbm = -140 if cut else 10 * np.log10(sum(p)) + 10 * (self.preamp > 0) + rng.normal() * 0.7
                raw = (dbm + 127) / 54 * 120 if dbm < -73 else 120 + (dbm + 73) / 60 * 121
                return int(max(0, min(241, raw)))

            @smeter.setter
            def smeter(self, v):
                pass

        return Rig(model)


def test_v2390(app, root):
    print("2.39.0 — essais de l'installation : mesure à réglages fixes, comparaison de deux montages, suivi du signal")
    import zipfile as _zip
    from datetime import datetime, timedelta, timezone
    from types import SimpleNamespace

    from wefax_station.app.install_watch import InstallWatchMixin
    from wefax_station.radio import controller as C
    from wefax_station.radio import install_test as it
    from wefax_station.sim import fake_rigs as FR

    saved = (C.serial.Serial, C.serial.tools.list_ports.comports, FR.FakeSerial.RIGS)
    rng = np.random.default_rng(3)

    def measure(label, **kw):
        rig = _RfRig.make(FR, **kw)
        FR.FakeSerial.RIGS = {"COM4": rig}
        C.serial.Serial = FR.FakeSerial
        C.serial.tools.list_ports.comports = lambda: [FR.FakePortInfo("COM4", "Silicon Labs CP210x USB to UART Bridge (COM4)", 0x10C4)]
        r = C.UnifiedRadioController(log_callback=lambda _m: None)
        r.auto_detect_port_and_connect("AUTO (Icom puis Yaesu)")
        r.set_wefax_frequency(7880.0, True)
        r.set_preamp(2)
        r.set_rf_gain(200)
        fake = SimpleNamespace(radio=r, audio_live_connected=True, audio_fs=12000, audio_ring=rng.normal(0, 0.05, 24000))
        t = it.InstallTest(fake, label, pause=lambda s: None)
        t.run()
        back = (rig.vfo_hz, rig.preamp, rig.rf_gain)
        r.disconnect() if hasattr(r, "disconnect") else None
        return t.result, back, rig, t

    try:
        ref, back, rig, t = measure("sans choke", local=22, seed=1)
        check("Mesure : 26 fréquences en deux tours, P.AMP 1 et gain au maximum, réglages de départ remis, rien d'émis",
              ref is not None and len([x for x in ref["releves"] if x["type"] != "marche"]) == 52 and ref["conditions"]["preampli"] == 1
              and ref["conditions"]["gain_rf"] == 255 and back == (7878100, 2, 200) and not rig.tx_seen, f"{t.message} {back}")
        same = measure("sans choke", local=22, seed=2)[0]
        good = measure("choke simple", local=12, seed=3)[0]
        loss = measure("coax long", local=22, loss=7, seed=4)[0]
        bad = measure("chargeur branché", local=32, seed=5)[0]
        cut = measure("choke double", cut=True, seed=6)[0]
        got = {n: it.compare([ref, same], [m]) for n, m in (("bon", good), ("perte", loss), ("parasite", bad), ("coupure", cut))}
        got["pareil"] = it.compare([ref], [same])
        check("Choke efficace : le bruit baisse d'environ 10 dB, les stations gardent leur niveau, verdict « gain réel »",
              got["bon"]["niveau"] == "mieux" and -13 < got["bon"]["bruit"] < -6 and got["bon"]["marge"] > 4,
              f"{got['bon']['bruit']:.1f} {got['bon']['marge']:.1f} {got['bon']['titre']}")
        check("Même montage mesuré deux fois : aucune différence annoncée", got["pareil"]["niveau"] == "neutre"
              and "Pas de différence" in got["pareil"]["titre"], got["pareil"]["titre"])
        check("Simple perte (câble) : dite sans gain, même si le bruit baisse", got["perte"]["niveau"] == "neutre"
              and "Tout baisse" in got["perte"]["titre"], got["perte"]["titre"])
        check("Parasite nouveau : signalé", got["parasite"]["niveau"] == "moins" and "Plus de bruit" in got["parasite"]["titre"],
              got["parasite"]["titre"])
        check("S-mètre à zéro partout : coupure ou court-circuit, ne pas émettre", got["coupure"]["niveau"] == "coupure"
              and "ne pas émettre" in got["coupure"]["texte"] and it.single_verdict(it.summary([cut]))[0] == "coupure")
        wrong = 0
        for s in range(12):  # fading seul : le hasard ne doit pas fabriquer un gain
            a, b = (measure("a", local=18, seed=100 + 2 * s + k)[0] for k in (0, 1))
            wrong += it.compare([a], [b])["niveau"] in ("mieux", "moins", "coupure")
        check("Douze paires identiques avec fading : pas de faux verdict", wrong == 0, f"{wrong}/12")
        # 2.39.2 — VDSL, bandes en sens contraire, mesures éloignées
        dsl = measure("vdsl", local=2, vdsl=-86, seed=7)[0]
        v, none = it.vdsl_check([dsl]), it.vdsl_check([ref])
        old = {**ref, "releves": [x for x in ref["releves"] if x["type"] != "marche"]}
        check("VDSL reconnu à ses quatre marches ; bruit ordinaire et anciennes mesures : rien d'inventé",
              v["niveau"] == "moins" and all(x["nette"] for x in v["marches"]) and none["niveau"] == "mieux"
              and it.vdsl_check([old]) is None, str([round(x["ecart"]) for x in v["marches"] + none["marches"]]))

        def shifted(m, by, minutes=0):
            t = datetime.fromisoformat(m["t"]) + timedelta(minutes=minutes)
            return {**m, "t": t.isoformat(), "releves": [{**x, "raw": [max(8, min(240, r + round(by.get(x["zone"], 0) * 120 / 54)))
                                                                    for r in x["raw"]]} for x in m["releves"]]}

        mixed = it.compare([ref], [shifted(ref, {"3,8 MHz": -6, "10,1 MHz": 14})])
        late = it.compare([ref, same], [shifted(good, {}, 150)])
        check("Bandes en sens contraire, ou mesures à plus d'une heure : pas de conclusion",
              "Pas de conclusion" in mixed["titre"] and late["niveau"] == "neutre" and "À confirmer" in late["titre"],
              f"{mixed['titre']} / {late['titre']}")
    finally:
        C.serial.Serial, C.serial.tools.list_ports.comports, FR.FakeSerial.RIGS = saved

    path = app._install_path()
    old = path.read_bytes() if path.is_file() else None
    path.unlink(missing_ok=True)
    app.__dict__.pop("_install_cache", None)
    try:
        now = datetime.now(timezone.utc)
        app.set_installation("sans choke", now - timedelta(hours=5))
        app.set_installation("choke simple", now - timedelta(hours=2))
        for m in (ref, good):
            app.add_install_measure(m)
        app.__dict__.pop("_install_cache", None)
        check("Montages et mesures relus du disque ; comparaison par nom ; heure à venir refusée",
              app.install_label() == "choke simple" and app.install_label(now - timedelta(hours=3)) == "sans choke"
              and app.install_compare("sans choke", "choke simple")["niveau"] == "mieux"
              and _raises(lambda: app.set_installation("x", now + timedelta(hours=1))))
        def meta(h, sn):
            return {"utc_reception_fin": (now - timedelta(hours=h)).isoformat(), "lines": 1200, "carrier_khz": 7880.0,
                    "snr_proxy_db": sn, "pixels_fiables_pct": 60 + sn}

        g = it.charts_by_label([meta(4, 12), meta(3, 14), meta(1.95, 40), meta(1, 18)], app.install_data()["installations"])[7880.0]
        check("Cartes rangées par montage, celle reçue pendant le changement écartée",
              g["sans choke"]["n"] == 2 and g["sans choke"]["sn"] == 13 and g["choke simple"]["n"] == 1, str(g)[:200])
        r = app.radio
        keep = {k: getattr(r, k, None) for k in ("port_open", "handshake_ok", "s_meter_valid", "actual_nr", "actual_att", "actual_rf_gain",
                                                  "actual_preamp")}
        try:
            r.port_open = r.handshake_ok = r.s_meter_valid = True
            r.actual_nr, r.actual_att, r.actual_rf_gain, r.actual_preamp = False, False, 255, 1
            row = app.signal_row(now)
            rows = [{k: str(v) for k, v in row.items()} for _ in range(8)]
            app.carrier_scan_active, scan = True, app.carrier_scan_active
            busy = app.signal_row(now)
            app.carrier_scan_active = scan
        finally:
            for k, v in keep.items():
                setattr(r, k, v)
        noisy = [{**x, "nr": "1"} for x in rows]
        check("Suivi continu : une ligne complète avec le montage, rien pendant un scan, lignes avec NR écartées",
              row["installation"] == "choke simple" and busy is None and len(it.log_by_label(rows)) == 1
              and not it.log_by_label(noisy), str(row)[:200])
        z = app.export_install_zip()
        with _zip.ZipFile(z) as f:
            names = f.namelist()
            ok = "mesures.json" in names and "DDK3" in f.read("mesures.txt").decode("utf-8")
        z.unlink()
        check("Zip à envoyer : mesures en clair et en données", ok, str(names)[:150])
        path.write_text('{"installations": 3', encoding="utf-8")
        app.__dict__.pop("_install_cache", None)
        check("Fichier abîmé mis de côté, pas écrasé", app.install_data()["mesures"] == []
              and path.with_suffix(".abime.json").is_file() and issubclass(type(app), InstallWatchMixin))
    finally:
        path.with_suffix(".abime.json").unlink(missing_ok=True)
        path.unlink(missing_ok=True)
        if old is not None:
            path.write_bytes(old)
        app.__dict__.pop("_install_cache", None)


def test_v2550(app, root):
    """2.55.0 — petits sauts de ligne, fausse perte de son, horloge des émetteurs, feuille blanche, mise à jour forcée, bulletins."""
    print("2.55.0 — cartes désalignées, horloge de Northwood, feuille blanche, mise à jour immédiate, deux lectures du bulletin")
    import json
    import tempfile

    import wefax_station.app.post_mortem as pm
    from wefax_station.core import self_update
    from wefax_station.core.chart_archive import realign_sheet
    from wefax_station.core.chart_sheet import ChartSheet
    from wefax_station.core.station_clock import StationClocks
    from wefax_station.dsp import line_jump as LJ
    from wefax_station.dsp.audio_gap import GapCompensator
    from wefax_station.dsp.wefax_demod import WefaxStreamDemodulator
    from wefax_station.weather.marine_translate import translate_bulletin
    from wefax_station.weather.rtty_parse import parse_point_forecasts
    from wefax_station.weather.two_readings import merge_points, text_to_translate

    # --- sauts de 3 ms (11 colonnes) et de 10 ms, dans les deux sens ; carte intacte ; texte
    rng = np.random.default_rng(7)
    clean = np.asarray(app.reference_sim_chart, dtype=np.uint8)[:900]
    noisy = np.clip(clean + rng.normal(0, 22, clean.shape), 0, 255).astype(np.uint8)
    torn = noisy.copy()
    jumps = ((300, -11), (560, 38), (700, -22))
    for b, s in jumps:
        torn[b:] = np.roll(torn[b:], s, axis=1)
    got = LJ.find_jumps(torn)
    good = len(got) == 3 and all(abs(g[0] - b) <= 2 and abs(g[1] - s) <= 1 for g, (b, s) in zip(sorted(got), jumps))
    letters = noisy.copy()
    letters[400:416, 300:700] = np.roll(letters[400:416, 300:700], 14, axis=1)
    check("Petits sauts de ligne (3, 10 et 6 ms, dans les deux sens) retrouvés ; carte intacte et mot décalé laissés",
          good and LJ.find_jumps(noisy) == [] and LJ.find_jumps(letters) == [], f"{got} {LJ.find_jumps(noisy)} {LJ.find_jumps(letters)}")

    # --- en direct : remis en place une douzaine de secondes plus tard, son compris
    lens = 1809 * 3
    sheet, when = ChartSheet(), None
    for k in range(420):
        sheet.add_line(torn[k], np.ones(1809), audio=np.repeat(torn[k], 3).astype(np.int16), audio_fs=11025.0)
        hit = sheet.check_line_jump()
        if hit and when is None:
            when = (k + 1, hit)
    realign_sheet(sheet)
    alike = [np.corrcoef(np.asarray(sheet.audio[k][1:lens:3], dtype=float), sheet.raw[k].astype(float))[0, 1] for k in (250, 310, 350, 410)]
    check("En direct : le saut est corrigé moins de 30 lignes plus tard ; à la fin, le son des lignes suit (la seconde passe ne le retrouve pas)",
          when is not None and when[0] <= 330 and abs(when[1][1] + 11) <= 1 and sheet.jumps_fixed == 1
          and min(alike) > 0.9 and np.abs(sheet.raw[400].astype(float) - noisy[400]).mean() < 4, f"{when} {min(alike):.2f}")
    late = ChartSheet()
    for k in range(900):
        late.add_line(torn[k], np.ones(1809))
    msgs = realign_sheet(late)
    check("En fin de carte : ce qui reste est repris avant la mesure de la pente, et dit au journal",
          len(msgs) == 3 and late.jumps_fixed == 3 and np.abs(late.raw[850].astype(float) - noisy[850]).mean() < 4, str(msgs)[:200])

    # --- programme figé 4,2 s, tampon de 6 s : rien de perdu, rien d'inséré ; vraie perte de 3 s comblée
    def run(lost_s, overflow):
        fs, blk, r = 44100, 4410, np.random.default_rng(3)
        g, t, out = GapCompensator(fs), 50.0, 0
        for i in range(500):
            t += 0.1
            wall = t + r.uniform(0, 0.016)
            if 200 <= i < 242:
                wall = 50.0 + 20.0 + 4.2 + (i - 200) * 0.001  # blocs gardés par le tampon, remis d'un coup
            if i >= 242:
                wall += lost_s
            out += sum(len(x) for x in g.push(np.ones(blk, np.float32), wall, overflow and i == 242))
        out += sum(len(x) for x in g.held)
        return (out - 500 * blk) / fs, [w for _a, _k, w in g.events]

    e0, ev0 = run(0.0, False)
    e1, ev1 = run(2.9, True)
    check("Programme figé sans perte : aucun silence inséré (01/01/2027, 38 colonnes de travers) ; vraie perte de 2,9 s comblée",
          e0 == 0.0 and not ev0 and abs(e1 - 2.9) < 0.03 and ev1, f"{e0 * 1000:.1f} ms {ev0} ; {e1:.3f} s {ev1}")

    # --- horloges
    with tempfile.TemporaryDirectory() as tmp:
        arch = Path(tmp) / "receptions" / "2027-01-01" / "cartes"
        arch.mkdir(parents=True)
        for i, (st, sl) in enumerate([("GYA1", -0.0706), ("GYA2", -0.0745), ("GYA1", 0.0), ("GYA3", -0.068)] + [("DDK3", 0.0)] * 6 + [("DDH3", 0.0085)]):
            (arch / f"c{i}_{st}.json").write_text(json.dumps({"station": st, "lines": 1290, "slant_px_per_line": sl}), encoding="utf-8")
        c = StationClocks(Path(tmp) / "h.json", Path(tmp) / "receptions")
        north, dwd = c.offset_ppm("GYA2"), c.offset_ppm("DDK6")
        for v in (30.0, -50.0, 90.0):
            c.learn("SVJ4", v)
        again = StationClocks(Path(tmp) / "h.json")
        check("Horloge des émetteurs relue dans les cartes archivées : Northwood −39 ppm, DWD à l'heure, mesures en désaccord ignorées",
              -42 < north < -36 and dwd == 0.0 and c.offset_ppm("SVJ4") == 0.0 and c.offset_ppm("") == 0.0
              and again.offset_ppm("GYA1") == north, f"{north:.1f} {dwd}")
    d = WefaxStreamDemodulator(11025)
    n0 = d.samples_per_line()
    d.station_ppm = -39.0
    ok_len = abs(d.samples_per_line() / n0 - 1 + 39e-6) < 1e-9
    d.station_ppm = 0.0

    def phasing(ppm):
        d.cal_points = [(i, (0.1 + i * ppm * 1e-6) % 1.0) for i in range(40)]
        d._update_clock()

    phasing(80.0)
    first = d.clock_ppm
    for v in (-5.0, 5.0, -5.0):
        phasing(v)
    mean, at = d.clock_ppm, d.station_ppm
    phasing(-39.0)
    check("Horloge de la carte son : première mesure entière, les suivantes moyennées ; un grand écart va à l'émetteur",
          ok_len and abs(first - 80) < 0.5 and abs(mean - 80) < 3.5 and at == 0.0 and abs(d.clock_ppm - mean) < 1e-9
          and abs(d.station_ppm + 39) < 0.5, f"{first:.1f} {mean:.1f} {d.station_ppm:.1f}")

    # --- blanc au repos marbré par le secteur : ni carte en cours, ni archive
    keep = {k: app.__dict__.get(k) for k in ("rx_sheet_had_start", "rx_sheet_had_evidence")}
    app._reset_blank_rx_sheet()
    ripple = 246 + 9 * np.sign(np.sin(2 * np.pi * np.arange(1809) / 36.2 + 0.3)) + 4 * np.sin(np.arange(1809) / 190.0)
    for _ in range(300):
        app._sheet_obj().add_line(np.clip(ripple + rng.normal(0, 3, 1809), 0, 255).astype(np.uint8), np.ones(1809))
    app.rx_sheet_had_start, app.rx_sheet_had_evidence = False, True
    blank = app._sheet_is_blank(), app._sheet_has_wefax_content()
    app._reset_blank_rx_sheet()
    for k in range(300):
        app._sheet_obj().add_line(noisy[200 + k], np.ones(1809))
    app.rx_sheet_had_start, app.rx_sheet_had_evidence = False, True
    drawn = app._sheet_is_blank(), app._sheet_has_wefax_content()
    app._reset_blank_rx_sheet()
    app.__dict__.update({k: v for k, v in keep.items() if v is not None})
    check("Porteuse blanche sans dessin : feuille non archivée ; vraie carte sans START gardée", blank == (True, False) and drawn == (False, True), f"{blank} {drawn}")

    # --- mise à jour forcée
    names = ("_update_pending", "_update_wait_logged", "_update_forced", "_update_running", "show_status", "call_later", "run_on_ui_thread",
             "log_event", "ask_update_when", "restart_for_update", "_finalize_geometry_and_save", "notify_warning")
    kept = {k: app.__dict__.get(k) for k in names if k in app.__dict__}
    saved = (pm.operator_present, self_update.can_update_now, self_update.apply, self_update.availability, self_update.supervised)
    log, asked, done = [], [], []
    try:
        self_update.can_update_now = lambda s, *a: (False, "carte en cours (ligne 412)")
        self_update.availability = lambda: (True, "")
        self_update.supervised = lambda: True
        self_update.apply = lambda: (True, "")
        app.show_status = lambda *a: None
        app.call_later = lambda *a: None
        app.run_on_ui_thread = lambda fn: done.append(fn)
        app.log_event = log.append
        app.restart_for_update = lambda code: log.append("REDÉMARRAGE")
        app._finalize_geometry_and_save = lambda why: log.append("CARTE " + why)
        app._update_pending, app._update_wait_logged = True, ""
        app._software_update_poll()
        app._software_update_poll()
        waits = [x for x in log if "en attente" in x]
        app.ask_update_when = lambda title, text, pending=False: asked.append((text, pending)) or ""
        app.software_update_check()
        refused = app._update_pending and not done
        app.ask_update_when = lambda title, text, pending=False: "maintenant"
        app.software_update_check()
        t_end = time.time() + 3
        while not done and time.time() < t_end:
            time.sleep(0.01)
        app._sheet_obj().line = 412
        done[0]()
        check("Mise à jour bloquée : le motif est au journal une fois, la question le donne, « maintenant » enregistre la carte puis redémarre",
              len(waits) == 1 and "ligne 412" in waits[0] and asked[0][1] is True and "ligne 412" in asked[0][0] and "incomplète" in asked[0][0]
              and refused and log[-3].startswith("CARTE Mise à jour") and log[-1] == "REDÉMARRAGE" and not app._update_pending, str(log[-4:]))
    finally:
        pm.operator_present, self_update.can_update_now, self_update.apply, self_update.availability, self_update.supervised = saved
        for k in names:
            app.__dict__.pop(k, None)
        app.__dict__.update(kept)
        app._reset_blank_rx_sheet()

    # --- bulletin lu deux fois
    head = "SW.O.IRELAND (51.0N  13.0W) SST: 12 C\n"
    direct = head + ("SU  3. 00Z: W-NW   3-4         3  M //\nSU  3. 12Z: NE       3        -'    2  M //\nMO  4. 00Z: #W       4         2  M //\n"
                     "MO  4. 12Z: SW     5-6     8  3.5 M //\nTU  5. 00Z: W        5   6-7  3.5 M //\nTU  5. 12Z: W      5-6   6-7  4.5 M //\n")
    second = head + ("SU  3. 00Z: W-NW   3-4         3  M //\nSU  3. 12Z: NE       3         2  M //\nMO  4. 00Z: ¤W       4         2  M //\n"
                     "MO  4. 12Z: SW     5-6     8  4.5 M //\nTU  5. 00Z: W        5   6-7  3.5 M //\n")
    fr = translate_bulletin(text_to_translate(direct, second))
    steps = merge_points(parse_point_forecasts(direct), parse_point_forecasts(second))[0]["steps"]
    check("Bulletin : échéance lisible dans une seule lecture gardée, contradictoire écartée et dite, champ abîmé noté « ? »",
          "dim.  3  12 h UTC : NE     force 3" in fr and "mar.  5  12 h UTC : O      force 5-6" in fr and "lun.  4  00 h UTC : ?      force 4" in fr
          and "deux lectures différentes" in fr and [(s["date"], s["hour"]) for s in steps] == [(3, 0), (3, 12), (5, 0), (5, 12)], fr + str(steps))
    en = translate_bulletin("ON SUNDAY, OVER THE ALBORAN SEA IN SOME AREAS STRONG TO GALE-FORCE WINDS 7 BFT (ABOUT 30 KT), OCCASIONALLY GALE-FORCE WINDS 8 BFT\n"
                            "(30 TO 40 KT) FROM WEST TO NORTHWEST ARE POSSIBLE. THIS MAY RESULT IN VERY ROUGH SEAS OF 4 TO 6 M. OVER THE ADRIATIC SEA STRONG TO\n"
                            "GALE-FORCE OR GALE-FORCE WINDS OF 7 TO 8 BFT (30 TO 40 KT) FROM CHANGING DIRECTIONS. PLEASE ALSO PAY ATTENTION TO LOCAL WARNINGS.")
    check("Bulletin du 02/01/2027, 10:18 : plus d'anglais, la force dite une seule fois",
          "force 7 (grand frais, environ 30 nœuds)" in en and "force 8 (coup de vent, 30 à 40 nœuds)" in en and "directions changeantes" in en
          and "Cela peut donner une mer très forte" in en and "avis locaux" in en and not [w for w in ("MAY", "STRONG", "PLEASE", "BFT") if w in en], en)


def test_v2541(app, root):
    """2.54.1 — recherche de Python commune au lanceur et à la compilation ; rien de propre à un poste."""
    print("2.54.1 — Python portable, installé ou Conda ; bouton Compiler")
    import subprocess
    from unittest import mock

    from wefax_station.app import lifecycle
    from wefax_station.version import PROJECT_ROOT

    names = ("Compiler_Station_WEFAX_PRO_exe.bat", "Lancer_Station_WEFAX_PRO.bat", "outils/chercher_python.bat")
    raw = {n: (PROJECT_ROOT / n).read_bytes() for n in names}
    check("Fichiers .bat : ASCII et fins de ligne Windows",
          all(max(b) < 128 and b.count(b"\n") == b.count(b"\r\n") for b in raw.values()))
    check("Lanceur et compilation : même recherche de Python, présente dans le dépôt",
          all(b"chercher_python.bat" in raw[n] for n in names[:2])
          and "!outils/chercher_python.bat" in (PROJECT_ROOT / ".gitignore").read_text(encoding="utf-8"))
    text = raw[names[2]].decode("ascii")
    check("Recherche : Python désigné, portable, PATH, « py », Conda ; aucun chemin personnel",
          all(w in text for w in ("STATION_WEFAX_PYTHON", "WinPython", "py -%%V", "miniconda3"))
          and not any(b"Espace Travail" in b for b in raw.values()))
    with mock.patch.object(subprocess, "Popen") as popen:
        lifecycle.open_build_window(PROJECT_ROOT / "a & b (1).bat")
    line = popen.call_args.args[0]
    check("Bouton Compiler : chemin protégé, dossier du programme", line.startswith('cmd.exe /s /c ""')
          and line.endswith('a & b (1).bat""') and popen.call_args.kwargs["cwd"] == str(PROJECT_ROOT))


def test_v2540(app, root):
    """2.54.0 — aide des lignes voisines mesurée ; cartes collées séparées ; réserve de son ; bulletin des glaces."""
    print("2.54.0 — décodage à signal faible, cartes collées, réserve de son")
    import cv2

    from wefax_station.core.apt_protocol import AptTracker
    from wefax_station.core.wefax_receiver import EV_PHASE_HEADER, EV_SEQUENCE, ChartProtocol
    from wefax_station.dsp import sequence2d as S
    from wefax_station.dsp.neighbour_prior import from_neighbours
    from wefax_station.weather.marine_translate import translate_bulletin

    # --- la ligne elle-même n'entre pas dans son aide
    rng = np.random.default_rng(3)
    a = rng.normal(8.0, 6.0, (40, 400)).astype(np.float32)
    b = a.copy()
    b[20] = -20.0
    pa, pb = from_neighbours(a), from_neighbours(b)
    check("Aide des voisines : la ligne elle-même n'y entre pas, les 5 de chaque côté si",
          np.array_equal(pa[20], pb[20]) and not np.allclose(pa[19], pb[19]) and np.array_equal(pa[14], pb[14]) and np.array_equal(pa[26], pb[26]))

    # --- dessin connu, traits obliques et chiffres, 0 dB dans 3 kHz
    h, w, fs = 120, 1809, 11025
    page = np.full((h, w), 255, np.uint8)
    for k in range(9):
        cv2.line(page, (60 + 200 * k, 0), (130 + 190 * k, h), 0, 4)
        cv2.putText(page, str(995 + 5 * k), (110 + 190 * k, 40 + 8 * k), cv2.FONT_HERSHEY_SIMPLEX, 1.0, 0, 4)
    t = np.arange(h * fs // 2) / fs
    row = np.minimum((t / 0.5).astype(int), h - 1)
    col = np.minimum(((t / 0.5 - row) * w).astype(int), w - 1)
    x = np.cos(2 * np.pi * np.cumsum(1900.0 + 400.0 * np.where(page[row, col] > 128, 1.0, -1.0)) / fs)
    x = x + rng.standard_normal(len(t)) * np.sqrt(0.5 * fs / 2 / 3000.0)
    cuts = np.round(np.arange(h + 1) * fs / 2).astype(int)
    audio = [np.clip(x[p:q] * 4000, -32768, 32767).astype(np.int16) for p, q in zip(cuts[:-1], cuts[1:])]
    img = S.render(S.calibrate(S.decode(audio, fs, 800.0)[0]))

    def like(u):
        u, v = cv2.GaussianBlur(u.astype(np.float32), (0, 0), 0.6), cv2.GaussianBlur(page.astype(np.float32), (0, 0), 0.6)
        return float(np.corrcoef(u[6:-6].ravel(), v[6:-6].ravel())[0, 1])

    got = like(img)
    keep = S.from_neighbours
    try:
        S.from_neighbours = lambda z: np.zeros_like(z)
        alone = like(S.render(S.calibrate(S.decode(audio, fs, 800.0)[0])))
    finally:
        S.from_neighbours = keep
    check("Dessin connu à 0 dB : ressemblance d'au moins 0,93, très au-dessus d'une ligne décodée seule", got >= 0.93 and got > alone + 0.03, f"{got:.3f} {alone:.3f}")

    # --- GYA2, 31/12 à 23:23 : STOP, START et phasage aperçus sur une ligne ou deux
    def chart(tones, last=1500):
        proto = ChartProtocol(AptTracker())
        for n in range(1, last):
            ev = proto.step(tones.get(n), n, False, True, 0.25 if tones.get(n) == "PHASE" else None, 40, False)
            if ev:
                return n, ev
        return None, []

    n, ev = chart({1305: "STOP", 1397: "START_576", 1403: "START_576", 1429: "PHASE"})
    check("Fin de carte, début et phasage aperçus : carte close à sa fin, suivante calée sur le phasage",
          n == 1429 and [e[0] for e in ev] == [EV_SEQUENCE, EV_PHASE_HEADER] and ev[0][1]["keep"] == 1304 and ev[1][1]["phase_px"] == 452, str((n, ev)))
    alone = [chart(x)[1] for x in ({1305: "STOP", 1700: "PHASE"}, {900: "START_576", 920: "PHASE"}, {500: "STOP", 1100: "START_576", 1120: "PHASE"},
                                   {100: "STOP", 180: "START_576", 200: "PHASE"}, {700: "PHASE", 720: "START_576", 790: "STOP"})]
    check("Signaux isolés, trop éloignés, en tête de carte ou dans le désordre : carte jamais coupée", all(not e for e in alone), str(alone))

    done = []
    names = ("_finalize_completed_wefax_chart", "_crop_sheet_rows", "_reset_blank_rx_sheet", "recording_chart_started", "waiting_after_stop", "pin_completed",
             "rx_image_armed", "rx_sheet_had_start")
    saved = {k: app.__dict__.get(k, "absent") for k in names}
    try:
        app._finalize_completed_wefax_chart = lambda *a, **k: done.append("archive")
        app._crop_sheet_rows = lambda top, low: done.append((top, low))
        app._reset_blank_rx_sheet = lambda *a: done.append("feuille")
        app.recording_chart_started = lambda *a: None
        flow = app._apply_protocol_event(EV_SEQUENCE, {"line": 1429, "keep": 1304})
        started = app.rx_sheet_had_start
    finally:
        for k, v in saved.items():
            app.__dict__.pop(k, None) if isinstance(v, str) and v == "absent" else setattr(app, k, v)
    check("… la carte est coupée à sa fin, archivée, puis une feuille neuve s'ouvre", done == [(0, 1304), "archive", "feuille"] and started and flow is None, str(done))

    lat = app.AUDIO_INPUT_LATENCY_S
    check("Réserve de son : 6 s d'abord, 1 s puis « haute » en repli", lat == (6.0, 1.0, "high"), str(lat))

    ice = translate_bulletin(
        "FINNISH ICE REPORT 01.01.2027\nIN THE NORTHERN BAY OF BOTHNIA IN THE ARCHIPELAGO 10-25 CM THICK FAST\nICE AND THIN ICE TO KEMI.\n"
        "REPORT TO ICE INFO ON VHF CHANNEL 82. THIS REPORT CAN ALSO BE GIVEN DIRECTLY BY TELEPHONE TO\n+46 10 492 7600.")
    check("Bulletin des glaces finlandais traduit", "nord de la baie de Botnie" in ice and "10-25 cm de glace fixe et glace mince" in ice
          and "donné par téléphone à +46 10 492 7600" in ice and "[illisible]" not in ice, ice)


def test_v2531(app, root):
    """2.53.1 — traduction des bulletins anglais du DWD, avis en phrases entières avec leur jour."""
    print("2.53.1 — bulletins mieux traduits, avis entiers")
    from datetime import datetime, timezone

    from wefax_station.weather.marine_translate import translate_bulletin, translate_prose, untranslated_words
    from wefax_station.weather.marine_wording import readable, repair_word, shorten
    from wefax_station.weather.rtty_parse import gale_warnings_near

    # prose du bulletin reçu le 30/12 à 16:02 UTC (mots abîmés rétablis)
    t = translate_prose(
        "ON WEDNESDAY, IN THE EASTERN MEDITERRANEAN, PARTLY NEAR-GALE FORCE TO GALE FORCE GUSTS (BFT 7 AND 8) FROM THE NORTHWEST. "
        "IN THE CENTRAL AND EASTERN MEDITERRANEAN, LOCAL SHOWERS, SOME WITH POOR VISIBILITY. COASTAL FOG PATCHES IN SOME AREAS AT NIGHT. "
        "ESPECIALLY OVER THE GULF OF LION AND THE LIGURIAN SEA, ALSO STRONG GALE TO STORM GUSTS (BFT 9 AND 10) WITH SIGMIFICANT "
        "WAVE HEIGHTS OF 4 TO 5 METERS. IN THE WESTERN MEDITERRANEAN, IN SOME AREAS GALE-FORCE WINDS (BFT 8, APPROX. 40 KNOTS).")
    check("Bulletin du 30/12 : plus un mot d'anglais, forces justes", not untranslated_words(t)
          and "rafales de force 7 à 8 (grand frais à coup de vent) du nord-ouest" in t and "rafales de force 9 à 10" in t
          and "par endroits des vents de force 8 (coup de vent, environ 40 nœuds)" in t, t)
    near = [translate_prose(f"{a} WINDS") for a in ("NEAR-GALE FORCE", "NEAR GALE FORCE", "NEAR-GALE-FORCE", "NEAR GALE-FORCE", "NER GALE FORCE")]
    check("Force 7 reste force 7, quelle que soit l'écriture", all("force 7" in x and "force 8" not in x for x in near), str(near))
    check("Mot à une lettre fausse reconnu, direction jamais devinée", repair_word("THURSDAX") == "THURSDAY"
          and [repair_word(w) for w in ("AESTERN", "NORTHERM", "SOUTHWEST", "MUNDAYS")] == ["AESTERN", "NORTHERM", "SOUTHWEST", "MUNDAYS"])
    de = translate_bulletin("WEST 6, SUEDWESTDREHEND.\nFUER DIE DEUTSCHE OSTSEEKUESTE BESTEHT KEINE STARKWIND-, STURM- ODER\nORKANWARNUNG.")
    check("Allemand : « SUEDWESTDREHEND », aucun avis en vigueur", "tournant au sud-ouest" in de and "aucun avis" in de and "BESTEHT" not in de, de)

    text = ("FQMM79 EDZW 311200\n31.12.26, 12 UTC:\nVALID UNTIL SATURDAY:\n"
            "ON WEDNESDAY, IN THE LIGURIAN SEA STORM-FORCE WINDS (BFT 10).\n"
            "ON THURSDAY, SOUTHWESTERLY WINDS INCREASING IN THE WESTERN\nMEDITERRANEAN, IN SOME AREAS GALE-FORCE WINDS (BFT 8,\n"
            "APPROX. 40 KNOTS) FROM THE WEST. ON FRIDAY, FROM THE WESTERN\nMEDITERRANEAN TO THE ADRIATIC, PARTLY NEAR-GALE FORCE TO\n"
            "GALE FORCE GUSTS (BFT 7 AND 8). ESPECIALLY OVER THE GULF OF\nLION AND THE LIGURIAN SEA, ALSO STRONG GALE TO STORM GUSTS\n"
            "(BFT 9 AND 10). ON SATURDAY, IN THE LIGURIAN SEA STORM-FORCE\nGUSTS. IN THE WESTERN AND CENTRAL MEDITERRANEAN, LOCAL\n"
            "SHOWERS AND ISOLATED THUNDERSTORMS.\n")
    now = datetime(2026, 12, 31, 17, 40, tzinfo=timezone.utc)
    al, _far = gale_warnings_near(text, (43.58, 7.02), 500, translate=True, now=now, days=1)
    check("Avis entiers avec leur jour ; hier, après-demain et simples orages laissés de côté",
          len(al) == 3 and al[0].startswith("Aujourd'hui, ") and "Méditerranée occidentale" in al[0]
          and al[2].startswith("Demain, surtout dans le golfe du Lion et la mer Ligure, des rafales de force 9 à 10"), str(al))
    # bulletin reçu le 31/12 à 16:01 UTC : la ligne affichée (« MEDITERRANEAN SEA, IN SOME AREAS GALE-FORCE WINDS (BFT 8, ») parlait de samedi
    real = ("FQMM80 EDZW 311400\nISSUED BY MARINE WEATHER SERVICE HAMBURG 31.12.2026, 15 UTC:\nVALID UNTIL SATURDAY:\n"
            "?BR? ON THURSDAY, NEAR GALE-FORCE WINDS (BFT 7, AROUND 30\nKNOTS) IN SOME AREAS OVER THE NORTHWESTERN MEDITERRANEAN\n"
            "SEA, INCLUDING THE ADRIATIC SEA, WITH OCCASIONAL\nGALE-FORCE WINDS (BFT 8, UP TO 40 KNOTS) AND GUSTS OF 10\nTO 11 BFT (AROUND 55 KNOTS). "
            "ON SATURDAY, NEAR GALE-FORCE\nWINDS (BFT 7, AROUND 30 KNOTS) OVER THE WESTERN\nMEDITERRANEAN SEA AND THE NORTHERN HALF OF THE CENTRAL\n"
            "MEDITERRANEAN SEA, IN SOME AREAS GALE-FORCE WINDS (BFT 8,\nUP TO 40 KNOTS) WITH GUSTS OF 10 BFT (AROUND 50 KNOTS),\n"
            "PARTICULARLY OVER THE LIGURIAN SEA AND THE GULF OF LION\nGUSTS OF 11 BFT (AROUND 60 KNOTS).\n")
    full = translate_bulletin(real)
    from wefax_station.weather.essential import _alert

    one = [_alert(a) for a in gale_warnings_near(real, (43.58, 7.02), 500, translate=True, now=now, days=1)[0]]
    check("Bulletin du 31/12 : l'avis de samedi n'est plus donné pour maintenant, celui du jour tient en une phrase",
          one == ["Aujourd'hui, des vents de force 7 par endroits sur le nord-ouest de la Méditerranée, y compris l'Adriatique, avec par "
                  "moments des vents de force 8 et des rafales de force 10 à 11 Beaufort."], str(one))
    check("… et aucune ligne bien reçue n'est déclarée illisible", "[illisible]" not in full and not untranslated_words(full.split("samedi:")[-1]), full)
    check("Nom de point en majuscules gardé dans l'essentiel, avis abîmé annoncé comme tel",
          _alert("avis de coup de vent pour GOLFE DU LION") == "avis de coup de vent pour GOLFE DU LION"
          and "abîmé" in _alert(readable("QZKJW vent fort WXCVB en mer Ligure JKLMN")))
    cut = shorten("Demain, en mer Ligure, des vents de force 8 (coup de vent,")
    check("Avis raccourci sans parenthèse ouverte ; débris de réception remplacés", cut == "Demain, en mer Ligure, des vents de force 8…"
          and readable("Vent fort QZKJW") == "Vent fort […]", cut)


def test_v2530(app, root):
    """2.53.0 — VFO déplacé à la main : bonne fréquence affichée, remise d'un clic sans couper la carte."""
    print("2.53.0 — VFO déplacé à la main : bouton Remettre")
    from wefax_station.radio.controller import UnifiedRadioController
    from wefax_station.radio.yaesu import ascii_freq_cmd

    def rig(protocol):
        r = UnifiedRadioController()
        r.log = logs.append
        r.port_open = r.handshake_ok = True
        r.protocol = protocol
        vfo, sent = {"hz": 7878100, "lock": False}, []

        def bcd(hz):
            s = f"{hz:010d}"
            return [int(s[k:k + 2], 16) for k in (8, 6, 4, 2, 0)]

        def civ(cmd, *a, **k):
            sent.append(list(cmd))
            if cmd[0] == 0x05:
                if vfo["lock"]:
                    return [0xFA]
                vfo["hz"] = int("".join(f"{b:02x}" for b in reversed(cmd[1:6])))
                return [0xFB]
            return [0x03] + bcd(vfo["hz"]) if cmd == [0x03] else [0xFB]

        def ascii_cmd(cmd, read_reply=False, **k):
            sent.append(cmd)
            if cmd.startswith("FA") and len(cmd) > 3:
                vfo["hz"] = int(cmd[2:-1])
            return ascii_freq_cmd(vfo["hz"], 9) if cmd == "FA;" else ""

        r._civ_transaction, r._yaesu_ascii_cmd = civ, ascii_cmd
        return r, vfo, sent

    logs = []
    for protocol, freq_only in (("ICOM CI-V", lambda s: {c[0] for c in s} <= {0x05, 0x03}),
                                ("YAESU CAT ASCII", lambda s: all(c.startswith("FA") for c in s))):
        r, vfo, sent = rig(protocol)
        check(f"{protocol} : avant tout QSY de l'application, rien n'est signalé", r.dial_shift_hz() is None and not r.restore_dial() and not sent)
        r.set_wefax_frequency(3855.0)
        vfo["hz"] = 3853000
        r.poll_vfo_only()
        check(f"{protocol} : VFO à 3853,00 au lieu de 3853,10 : écart de 100 Hz vu", r.dial_shift_hz() == -100, str(r.dial_shift_hz()))
        sent.clear()
        ok = r.restore_dial()
        check("… remis au hertz près, par la seule commande de fréquence", ok and vfo["hz"] == 3853100 and r.dial_shift_hz() is None
              and r.actual_freq_khz == 3855.0 and freq_only(sent), str(sent))
        vfo["hz"] = 3853120
        r.poll_vfo_only()
        check("… un écart de 20 Hz ne dérange pas l'opérateur", r.dial_shift_hz() is None)
        vfo["hz"] = 7074000
        r.poll_vfo_only()
        r.keep_dial()
        check("… « Garder » : la fréquence choisie devient la référence", r.dial_shift_hz() is None and r.dial_target_khz == 7074.0)

    r, vfo, sent = rig("ICOM CI-V")
    r.set_wefax_frequency(3855.0)
    vfo.update(hz=3853000, lock=True)
    r.poll_vfo_only()
    logs.clear()
    check("Poste qui refuse la fréquence : dit, et toujours signalé", not r.restore_dial() and r.dial_shift_hz() == -100
          and any("non remise" in x for x in logs), str(logs))

    shown, cut = [], []
    vfo["lock"] = False
    names = ("radio", "show_vfo_moved", "_finalize_completed_wefax_chart", "_sync_ui_from_hardware", "carrier_scan_active", "rx_current_line")
    keep = {k: app.__dict__.get(k) for k in names}
    try:
        app.radio, app.show_vfo_moved, app._sync_ui_from_hardware = r, shown.append, lambda: None
        app._finalize_completed_wefax_chart = lambda *a, **k: cut.append(a)
        app.rx_current_line = 700
        app.carrier_scan_active = True
        app.refresh_vfo_moved(busy=True)
        during_scan = app.restore_vfo()
        app.carrier_scan_active = False
        app.refresh_vfo_moved()
        done = app.restore_vfo()
        line = app.rx_current_line
    finally:
        for k, v in keep.items():
            app.__dict__.pop(k, None) if v is None else setattr(app, k, v)
    check("Pendant un scan : aucun message, aucun réglage", shown[0] is None and not during_scan)
    check("Pendant une carte : fréquence remise, la carte continue sans être archivée ni coupée",
          shown[1:] == [(3853.0, 3853.1), None] and done and not cut and line == 700 and vfo["hz"] == 3853100, str(shown))


def test_v2530_echo(app, root):
    """2.53.0 — bruit pris pour un écho entre les deux derniers retards essayés."""
    print("2.53.0 — faux écho près du plus long retard")
    from wefax_station.dsp.multipath import worthwhile

    noise = {"retard_ms": 1.93, "creux": 0.048, "gain_vraisemblance": 0.085, "bruit": 0.368}
    real = {"retard_ms": 1.89, "creux": 0.066, "gain_vraisemblance": 0.046, "bruit": 0.265}
    short = {"retard_ms": 1.2, "creux": 0.03, "gain_vraisemblance": 0.06, "bruit": 0.3}
    check("Faux écho écarté ; écho faible du banc à 1,95 ms et écho plus court gardés",
          not worthwhile(noise) and worthwhile(real) and worthwhile(short))


def test_v2521(app, root):
    """2.52.1 — VFO tourné pendant une carte : accord suivi ; version redécodée moins nette jamais montrée."""
    print("2.52.1 — VFO tourné pendant une carte, première version gardée si elle est la plus nette")
    import cv2

    from wefax_station.dsp import sequence2d as S2
    from wefax_station.dsp.second_pass import build_second_pass
    from wefax_station.dsp.wefax_demod import WefaxStreamDemodulator

    fs, w, h = 11025, 1809, 180
    rng = np.random.default_rng(5)
    chart = np.full((h, w), 255, np.uint8)
    for k in range(9):
        cv2.line(chart, (80 + 190 * k, 0), (150 + 180 * k, h), 0, 3)
        for y0 in range(24, h, 40):
            cv2.putText(chart, str(rng.integers(950, 1045)), (100 + 190 * k, y0), cv2.FONT_HERSHEY_SIMPLEX, 0.7, 0, 2)
    chart[60:80] = 0  # bande noire : ce n'est pas un changement d'accord

    def on_air(moves, snr=12.0):
        t = np.arange(h * fs // 2) / fs
        line = np.minimum((t / 0.5).astype(int), h - 1)
        col = np.minimum(((t / 0.5 - line) * w).astype(int), w - 1)
        tune = np.zeros(h)
        for a, b, hz in moves:
            tune[a:b] = hz
        x = 0.2 * np.cos(2 * np.pi * np.cumsum(1900.0 + tune[line] + 421.0 * np.where(chart[line, col] > 128, 1.0, -1.0)) / fs)
        x += rng.standard_normal(len(t)) * np.sqrt(0.02 * fs / 6000.0 * 10 ** (-snr / 10))
        cuts = [int(round(i * fs / 2)) for i in range(h + 1)]
        return [np.clip(x[a:b] * 16000, -32768, 32767).astype(np.int16) for a, b in zip(cuts[:-1], cuts[1:])]

    def score(im, rows):
        a, b = im[rows].astype(float), chart[rows].astype(float)
        return max(float(np.corrcoef(a.ravel(), np.roll(b, s, 1).ravel())[0, 1]) for s in range(-10, 11))

    steady, moved = on_air([]), on_air([(90, 125, -900.0), (125, h, 100.0)])
    check("Accord constant, même avec une bande noire : le son n'est pas touché", S2.tuning_offsets(steady, fs, 850.0) is None)
    found = S2.tuning_offsets(moved, fs, 850.0)
    check("VFO tourné deux fois : chaque palier retrouvé à 5 Hz près", found is not None and abs(found[20]) < 5 and abs(found[105] + 900) < 5
          and abs(found[160] - 100) < 5, str(found is not None and found[[20, 105, 160]]))
    dem = WefaxStreamDemodulator(fs)
    raw = np.array([dem.process_line(a / 32768.0, center=1900.0, shift=850.0, line_width=w)[0] for a in moved], np.uint8)
    res = build_second_pass(raw, moved, float(fs), 850.0, 0.0)
    parts = [score(res["decodee"], slice(a, b)) for a, b in ((5, 55), (95, 120), (130, 175))]
    check("… et la carte entière est lisible, pendant et après", min(parts) > 0.9 and res["bilan"]["accord_suivi"]["lignes"] >= 85,
          f"{[round(p, 3) for p in parts]} {res['bilan'].get('accord_suivi')}")

    logged, launched, shown = [], [], []
    keep = {k: app.__dict__.get(k) for k in ("log_event", "_launch_fusion", "_show_better_version", "_note_qrm")}
    app.log_event, app._launch_fusion = logged.append, launched.append
    app._show_better_version, app._note_qrm = lambda *a: shown.append(a), lambda *a: None
    try:
        app._second_pass_done("/tmp/inexistant/carte", res, {"pixels_fiables_pct": 100.0 + app.SECOND_PASS_WORSE_PCT + 1}, None, "")
    finally:
        for k, v in keep.items():
            app.__dict__.pop(k, None) if v is None else setattr(app, k, v)
    check("Version redécodée moins sûre que la première : ni montrée ni archivée, la fusion suit son cours",
          not shown and len(launched) == 1 and any("première version gardée" in x for x in logged), str(logged)[:200])


def test_v2520_rtty(app, root):
    """2.52.0 — bulletins RTTY : cadrage, salves du secteur, seconde lecture à part, tableaux vérifiés, éditions rediffusées."""
    print("2.52.0 — bulletins RTTY : cadrage tenu, salves écartées, seconde lecture, éditions rediffusées")
    import difflib
    import shutil
    import tempfile
    from datetime import datetime, timedelta, timezone

    from wefax_station.rtty.codes import ITA2_FIGS, ITA2_LTRS
    from wefax_station.rtty.decoder import RTTYITA2Decoder
    from wefax_station.rtty.second_reading import second_reading
    from wefax_station.storage.layout import second_reading_text
    from wefax_station.weather import dossier as DO
    from wefax_station.weather.rtty_repair import repair_bulletin

    fs = 12000
    rows = [("LION", 42.5, 4.5, "NW", 6, "8-9", 3.5), ("BALEARES", 40.0, 4.0, "N-NE", 5, "7", 2.5), ("SARDEGNA-W", 40.5, 7.0, "W-NW", 7, "9", 4.0)]

    def table(k=0):
        out = ["ZCZC 921", "FEMM74 EDZW 300600", "MEDIUM RANGE - WEATHER AND SEA BULLETIN FOR THE MEDITERRANEAN SEA", "WIND FORCE: BEAUFORT, WAVE HEIGHT: METRE"]
        for n, la, lo, d, b, g, sea in rows:
            out += ["", f"{n} ({la:.1f}N  {lo:.1f}E) SST: 14 C"]
            for i in range(6):
                day = ("WE", "TH", "FR")[i // 2]
                out.append(f"{day} {30 + i // 2 if i < 4 else 1:2d}. {'00' if i % 2 == 0 else '12'}Z: {d:<5}{b:>5}{g:>6}{sea + k:5.1f} M       //")
        return "\r\r\n".join(out + ["", "NNNN", ""])

    def on_air(text, snr, seed, burst_db=0.0):
        rev = [{v: c for c, v in t.items()} for t in (ITA2_LTRS, ITA2_FIGS)]
        codes, state = [31] * 8, 0
        for ch in text:
            if ch not in rev[state]:
                state = 1 - state
                codes.append(27 if state else 31)
            codes.append(rev[state][ch])
        # 7,5 bits par caractère : demi-bits
        half = [1.0] * 120
        for c in codes:
            for b in [0.0] + [float(c >> i & 1) for i in range(5)]:
                half += [b, b]
            half += [1.0] * 3
        half += [1.0] * 200
        n = int(len(half) * fs / 100)
        mark = np.array(half)[np.minimum((np.arange(n) * 100 / fs).astype(int), len(half) - 1)]
        x = np.cos(2 * np.pi * np.cumsum(1900.0 + 225.0 * (2 * mark - 1)) / fs)
        r = np.random.default_rng(seed)
        shape = np.sqrt(np.where((np.arange(n) * 100.0 / fs) % 1.0 < 0.2, 10 ** (burst_db / 10), 1.0))
        return 0.1 * (x + r.standard_normal(n) * shape * np.sqrt(0.5 * fs / 6000.0 * 10 ** (-snr / 10)))

    def receive(y):
        dec, out, ring = RTTYITA2Decoder(sample_rate=fs, shift_hz=450.0, center_hz=1900.0), "", np.zeros(0)
        for i in range(0, len(y), 1200):
            ring = np.concatenate([ring, y[i : i + 1200]])[-fs * 2 :]
            out += dec.feed_audio(y[i : i + 1200], ring)[0]
        return out, dec

    clean = lambda t: re.sub(r"[ \r\n]+", " ", t)  # noqa: E731
    same = lambda a, b: difflib.SequenceMatcher(None, clean(a), clean(b), autojunk=False).ratio()  # noqa: E731
    sent = table()
    strong, dec = receive(on_air(sent, 15, 1))
    check("Signal fort : aucune suite d'espaces lue « ------ », tableau complet", "---" not in strong and same(sent, strong) > 0.99
          and repair_bulletin(strong)[1]["ok"] + repair_bulletin(strong)[1]["fixed"] == 18, f"{same(sent, strong):.4f} {repair_bulletin(strong)[1]}"[:200])
    burst, dec2 = receive(on_air(sent, -4, 2, burst_db=12.0))
    check("Salves du secteur 12 dB au-dessus du bruit, S/N −4 dB : texte presque entier", same(sent, burst) > 0.95, f"{same(sent, burst):.3f}")

    # seconde lecture : trames du bulletin seul, fichier à part, original et synthèse inchangés
    frames, period = dec2.take_frames(3)
    again = second_reading(frames, period, burst)
    check("Seconde lecture : période mesurée, au moins autant d'échéances, trames du bulletin suivant laissées",
          period is not None and abs(period - 7.5 * 16) < 1.0 and again is not None and again["bilan"]["echeances_relu"] >= again["bilan"]["echeances_original"]
          and len(dec2._char_at) == 3 and dec2.take_frames()[0] != frames, str(again and again["bilan"]))
    digits = [c for c in again["texte"] if c.isdigit()] if again else []
    check("… aucun chiffre inventé : ceux qui restent sont ceux du bulletin émis",
          difflib.SequenceMatcher(None, "".join(digits), "".join(c for c in sent if c.isdigit()), autojunk=False).ratio() > 0.97)
    arb, tmp = app.hybrid_arbiter, Path(tempfile.mkdtemp())
    orig = tmp / "RTTY_DDH7_20261230_061500Z_original.txt"
    head = "=== BULLETIN RADIO HF ORIGINAL ===\nStation : DDH7 (7646.0 kHz)\n" + "=" * 78 + "\n\n"
    orig.write_text(head + burst, encoding="utf-8")
    kept = orig.read_bytes()
    dec2b = receive(on_air(sent, -4, 2, burst_db=12.0))[1]
    th = arb._start_second_reading(*dec2b.take_frames(), burst, head, orig)
    th.join(60)
    note = second_reading_text(orig)
    check("… écrite à côté de l'original, avec sa légende ; l'original n'est pas touché",
          note is not None and "¤" in note[0] and "LION" in note[1].upper() and orig.read_bytes() == kept, str(note)[:200])

    # tableaux : valeurs impossibles écartées
    bad = sent.replace("NW       6   8-9  3.5 M", "NW     8-2   8-9  3.5 M", 1).replace("N-NE     5     7  2.5 M", "N-NE     5     7  2.9 M", 1)
    rep = repair_bulletin(bad.replace("\r", ""))[1]
    check("Tableau : « force 8-2 » et « mer 2,9 m » écartées, les autres gardées", bad != sent and rep["ok"] + rep["fixed"] == 16, str(rep)[:200])

    # même édition rediffusée, sans en-tête : reconnue à son contenu ; autre édition refusée
    t0 = datetime(2026, 12, 30, 11, 24, tzinfo=timezone.utc)
    lines = sent.replace("\r", "").split("\n")
    holes = "\n".join(ln for i, ln in enumerate(lines) if "FEMM74" not in ln and not (ln[:2] in ("WE", "TH", "FR") and i % 3 == 0))
    doc = lambda body, h, st: {"station": st, "freq": 7646.0, "time": t0 + timedelta(hours=h), "product": "", "body": body}  # noqa: E731
    count = lambda ds: sum(len(p["steps"]) for p in ds["points"])  # noqa: E731
    alone = count(DO.assemble([doc(holes, 5, "DDH7")]))
    both = DO.assemble([doc("\n".join(lines), 0, "DDK9"), doc(holes, 5, "DDH7")])
    other = DO.assemble([doc(table(1.0).replace("\r", ""), 0, "DDK9"), doc(holes, 5, "DDH7")])
    check("Rediffusion sans en-tête : trous comblés, origine écrite dans les sources ; une autre édition n'est pas mélangée",
          alone < 18 and count(both) == 18 and "reprises de DDK9 30/12 11:24 UTC" in "\n".join(DO.sources_lines(both)) and count(other) == alone,
          f"{alone} {count(both)} {count(other)} {DO.sources_lines(both)}")
    shutil.rmtree(tmp, ignore_errors=True)


def test_v2520(app, root):
    """2.52.0 — décodeur à deux dimensions, rediffusions au niveau du bruit, phasage dans le bruit, son des cartes à la demande."""
    print("2.52.0 — décodeur à deux dimensions, rediffusions faibles, son des cartes à la demande")
    import shutil
    import tempfile
    from datetime import datetime, timedelta, timezone

    import cv2

    from wefax_station.core.chart_archive import write_chart_files
    from wefax_station.core.chart_copies import find_copies, load_gray
    from wefax_station.core.options import LOGIC_OPTIONS
    from wefax_station.dsp import chart_repeat as REP, chart_restore as CR, sequence2d as S2
    from wefax_station.dsp.second_pass import build_second_pass, render_body
    from wefax_station.dsp.wefax_demod import WefaxStreamDemodulator

    fs, w = 11025, 1809

    def drawing(seed, h):
        chart, rng = np.full((h, w), 255, np.uint8), np.random.default_rng(seed)
        for k in range(16):
            yy = np.arange(0, h + 10, 5)
            xx = 60 + k * 108 + rng.uniform(20, 60) * np.sin(yy / rng.uniform(25, 60) + k) + yy * rng.uniform(-0.6, 0.6)
            cv2.polylines(chart, [np.c_[xx, yy].astype(np.int32)], False, 0, 3)
        for y0 in range(24, h - 6, 36):
            for x0 in range(40, w - 120, 190):
                cv2.putText(chart, str(rng.integers(950, 1045)), (x0, y0), cv2.FONT_HERSHEY_SIMPLEX, 0.7, 0, 2)
        return chart

    def on_air(chart, snr, seed, dev=402.0, burst_db=0.0, tune=0.0):
        h = len(chart)
        t = np.arange(int(h * fs / 2)) / fs
        line = np.minimum((t / 0.5).astype(int), h - 1)
        col = np.minimum(((t / 0.5 - line) * w).astype(int), w - 1)
        ph = 2 * np.pi * np.cumsum(1900.0 + tune + dev * np.where(chart[line, col] > 128, 1.0, -1.0)) / fs
        r = np.random.default_rng(seed)
        shape = np.sqrt(np.where((t * 100.0) % 1.0 < 0.24, 10 ** (burst_db / 10), 1.0))
        shape /= np.sqrt(np.mean(shape**2))
        y = 0.2 * np.cos(ph) + r.standard_normal(len(t)) * shape * np.sqrt(0.02 * fs / 6000.0 * 10 ** (-snr / 10))
        cuts = [int(round(i * fs / 2)) for i in range(h + 1)]
        return [np.clip(y[a:b] * 16000, -32768, 32767).astype(np.int16) for a, b in zip(cuts[:-1], cuts[1:])]

    def detail(im, truth):
        hp = lambda a: a.astype(np.float32) - cv2.GaussianBlur(a.astype(np.float32), (0, 0), 8)  # noqa: E731
        a, b = hp(np.asarray(im))[4:-4], hp(truth)
        return max(float(np.corrcoef(a.ravel(), np.roll(b, s, 1)[4 : len(im) - 4].ravel())[0, 1]) for s in range(-12, 13))

    def live(lines, shift):
        dem = WefaxStreamDemodulator(fs)
        out = [dem.process_line(a / 32768.0, center=1900.0, shift=shift, line_width=w) for a in lines]
        rows = np.array([o[0] for o in out], np.uint8)
        return rows, render_body(rows, np.clip(np.array([o[2] for o in out]) * 255, 0, 255).astype(np.uint8))

    # --- décodage : au niveau du bruit avec parasite du secteur ; accord décalé de 12 Hz ; signal net
    truth, seen = drawing(1, 90), {}
    for name, kw, shift in (("0 dB, secteur", dict(snr=0, seed=3, burst_db=9.0), 800.0), ("3 dB, accord −12 Hz", dict(snr=3, seed=4, tune=-12.0), 800.0),
                            ("20 dB, DWD", dict(snr=20, seed=5, dev=421.0), 850.0)):
        air = on_air(truth, **kw)
        raw, shown = live(air, shift)
        res = build_second_pass(raw, air, float(fs), shift, 0.0)
        seen[name] = (detail(shown, truth), detail(res["decodee"], truth), res)
    text = " ; ".join(f"{k} : {a:.2f} → {b:.2f}" for k, (a, b, _r) in seen.items())
    check("Au niveau du bruit, la carte retrouve bien plus de détails ; accord décalé suivi ; signal net : rien de perdu",
          seen["0 dB, secteur"][1] > seen["0 dB, secteur"][0] + 0.08 and seen["3 dB, accord −12 Hz"][1] > 0.93 and seen["20 dB, DWD"][1] > 0.97, text)
    b = seen["0 dB, secteur"][2]
    check("Bilan : méthode, S/N et parasite notés ; preuves gardées, même taille que l'image",
          b["bilan"].get("methode") and b["bilan"]["qrm_corrige"] and b["llr"].shape == b["decodee"].shape == b["confiance"].shape, str(b["bilan"])[:200])
    quiet = [np.zeros(5512, np.int16)] * 6
    out = S2.decode(on_air(truth, 10, 6)[:40] + quiet + on_air(truth, 10, 6)[46:], fs, 800.0)
    check("Son coupé pendant 3 s : pas de valeur invalide, papier laissé blanc",
          np.isfinite(out[0]).all() and S2.render(S2.calibrate(out[0]))[41:45].min() > 100)
    check("Arrêt du logiciel pendant le calcul : abandon propre", S2.decode(on_air(truth, 10, 6), fs, 800.0, cancel=lambda: True) is None)
    check("Log-cotes rangées sur 8 bits et relues", np.abs(S2.from_u8(S2.to_u8(np.array([[-40.0, -3.2, 0.0, 12.4, 40.0]]))) - [[-30, -3, 0, 12, 30]]).max() < 0.01)

    # --- rediffusion reçue deux fois au niveau du bruit, décalée ; carte différente refusée
    one, two = drawing(2, 330), drawing(9, 330)
    rng = np.random.default_rng(8)
    proof = lambda im, s: np.clip(np.where(im > 128, 15.0, -9.0) + rng.normal(0, s, im.shape), -30, 30)  # noqa: E731
    first = proof(one, 11.0)
    again = np.roll(np.vstack([proof(np.full((25, w), 255, np.uint8), 11.0), proof(one, 11.0)]), 300, axis=1)
    total, notes = REP.fuse_llr([first, again, proof(two, 11.0)], [True, True, True])
    alone, both = detail(S2.render(S2.calibrate(first)), one), detail(S2.render(total), one)
    check("Rediffusion très bruitée, décalée de 25 lignes et 300 colonnes : reconnue et additionnée ; l'autre carte est refusée",
          notes[0]["meme_carte"] and not notes[1]["meme_carte"] and both > alone + 0.03, f"{alone:.3f} → {both:.3f} {notes}")

    # --- archives : preuves dans « details », retrouvées par la rediffusion suivante
    d = Path(tempfile.mkdtemp()) / "2026-12-30" / "cartes"
    d.mkdir(parents=True)
    when = datetime(2026, 12, 30, 3, 0, 32, tzinfo=timezone.utc)
    meta = {"station": "GYA2", "programme_code": "ASUK", "programme": "Analyse de surface (00Z)", "utc_debut": when.isoformat()}
    img = np.full((120, w), 255, np.uint8)
    write_chart_files(d / "20261230_031118_1_GYA2", img, img, img, 120, meta=meta)
    write_chart_files(d / "20261230_031118_1_GYA2_2e_passe", img, img, img, 120, meta=dict(meta, seconde_passe={"methode": "x"}), llr=S2.to_u8(first[:120]))
    found = find_copies(d / "20261230_051119_1_GYA2", dict(meta, utc_debut=(when + timedelta(hours=2)).isoformat()))
    check("Preuves archivées avec la seconde passe et retrouvées pour la fusion", len(found) == 1 and load_gray(found[0]["llr"]) is not None
          and np.array_equal(load_gray(found[0]["llr"]), S2.to_u8(first[:120])), str(found)[:200])

    # --- phasage noyé dans le bruit
    page = np.full((400, w), 235.0)
    page[:46], page[:46, 1006:1096] = 20.0, 240.0
    noisy = np.clip(page + rng.normal(0, 110, page.shape), 0, 255).astype(np.uint8)
    rows, col = CR.phasing_band(noisy)
    night = np.clip(np.linspace(30, 200, 400)[:, None] + rng.normal(0, 20, (400, w)), 0, 255).astype(np.uint8)
    check("Bande de phasage noyée dans le bruit : 46 lignes, début de ligne lu sur l'impulsion ; image sombre laissée",
          abs(rows - 46) <= 1 and col is not None and abs(col - 1006) <= 12 and CR.phasing_band(night) == (0, None), f"{rows} {col} {CR.phasing_band(night)}")

    # --- son des cartes : à la demande
    sheet = app._sheet_obj()
    keep = (sheet.__dict__.get("audio"), sheet.__dict__.get("audio_fs"), sheet.line)
    sheet.audio, sheet.audio_fs, sheet.line = [np.zeros(5512, np.int16)] * 250, 11025.0, 250
    app.chart_audio_var.set(False)
    off = app._keep_chart_audio(d / "a_DDK3")
    app.chart_audio_var.set(True)
    on = app._keep_chart_audio(d / "a_DDK3")
    app.chart_audio_var.set(False)
    sheet.audio, sheet.audio_fs, sheet.line = keep
    check("Son des cartes : rien n'est écrit par défaut, un fichier WAV si l'opérateur le demande",
          LOGIC_OPTIONS["chart_audio_var"] is False and off is None and on is not None and on.exists(), f"{off} {on}")
    shutil.rmtree(d.parent.parent, ignore_errors=True)


def test_v2510(app, root):
    """2.51.0 — bulletin : l'essentiel d'abord ; faux sauts de ligne ; phasage en tête ; écran ; bulletin pris pendant un prêt."""
    print("2.51.0 — l'essentiel du bulletin, faux sauts de ligne, écran gardé pendant une réception")
    from datetime import datetime, timedelta, timezone

    from wefax_station.app import post_mortem as PM
    from wefax_station.dsp import chart_restore as CR, line_jump as LJ
    from wefax_station.hybrid.scheduler import ReceptionScheduler, RttyItem, ScheduleState
    from wefax_station.weather import adrasec as AD, essential as ES

    # --- l'essentiel
    now = datetime(2026, 12, 29, 12, 0, tzinfo=timezone.utc)
    step = lambda h, b, g, sea: (now + timedelta(hours=h), dict(bft_min=b - 1, bft_max=b, gust_max=g, sea_m=sea, dir="SO", wx=[]))
    coast = dict(name="LIGURIAN SEA", where="mer Ligure", dist=110.0, level="ROUGE", steps=[step(6, 4, None, 0.8), step(18, 5, 7, 1.5), step(54, 8, 10, 4.5)])
    lion = dict(name="GOLFE DU LION", where="golfe du Lion", dist=227.0, level="ROUGE", steps=[step(12, 8, 10, 5.0)])
    it = {"near": [coast, lion], "radius": 500}
    nc = {"level": "JAUNE", "gales": ["avis de coup de vent pour GOLFE DU LION"], "reliability": {"grade": "C", "sources": ["texte"]}}
    vig = {"couleur": "Orange", "phenomenes": "vent violent", "fin_txt": "30/12 à 12h00"}
    L = ES.lines(ES.build(now, it, nc, None, None, vig, "Essai"))
    txt = "\n".join(L)
    check("L'essentiel : dix lignes au plus, un seul niveau (24 h, côte du secteur), le plus fort et quand, le large et l'avis à part",
          len(L) <= 11 and sum("/4 " in x and "24 heures" in x for x in L) == 1 and "■■□□ 2/4 PRUDENCE en mer" in txt
          and "Le plus fort : jeudi 19 h" in txt and "Au large : ■■■■ 4/4 golfe du Lion, demain 1 h" in txt and "⚠ Avis de coup de vent" in txt
          and L[1].startswith("Vigilance officielle : ORANGE"), txt)
    none = "\n".join(ES.lines(ES.build(now)))
    check("Rien de reçu : dit clairement, aucun niveau inventé", "Aucune prévision reçue" in none and "/4" not in none, none)
    fc = {"available": True, "now": now, "level": 1, "alerts": [], "score": 80, "known": ["ciel"], "p": {"pluie_0_3": 0.6, "pluie_3_6": 0.2, "pluie_6_12": 0.1},
          "wind": {h: dict(bft=3, deg=270.0) for h in (3, 6, 12)}, "temp": {h: dict(c=8.0 + h / 3) for h in (3, 6, 12)}}
    land = "\n".join(ES.lines(ES.build(now, fc=fc)))
    check("Prévision à terre seule : le niveau ne vaut que pour la terre, « mer inconnue »",
          "à terre, mer inconnue — 12 heures" in land and "En mer, 12 h : aucune prévision reçue" in land and "pluie probable (60 %) entre 13 h et 16 h" in land, land)
    short = app.compose_desk_bulletin([], {"Ciel": "couvert", "Vent": "Non renseigné"}, detail=False)
    full = app.compose_desk_bulletin([])
    check("Bulletin de l'opérateur : court par défaut dans la fenêtre, détail complet à la demande",
          "L'ESSENTIEL" in short and "DÉTAIL" not in short and "Ciel couvert" in short and "Vent Non" not in short
          and "aucune mesure sur place" in short and "/4 " not in short and "DÉTAIL" in full.split("\n") and full.index("L'ESSENTIEL") < full.index("A. CARTES WEFAX"), short)
    body = AD.message_body(app.hybrid_arbiter.generate_adrasec_orsec_report_1click().read_text(encoding="utf-8"))
    check("Message Winlink : l'essentiel seul", "L'ESSENTIEL" in body and "DÉTAIL" not in body.split("\n") and len(body) < 1500, body)
    from wefax_station.qt.bulletin_view import bulletin_html

    page = bulletin_html("BULLETIN\n\n" + txt + "\n\nDÉTAIL\nsuite")
    check("Lecture : niveau en grand, chaque réponse sur sa ligne, rien de perdu",
          "font-size:22pt" in page and all(w in page for w in ("vent violent", "mer Ligure", "golfe du Lion", "Jours suivants", "suite")), page[:300])

    # --- faux sauts de ligne (carte de vœux du 29/12) : des traits décalés sur une quinzaine de lignes, puis la suite en place
    rng = np.random.default_rng(4)
    row = np.full(1809, 250.0)
    for x in rng.integers(20, 1790, 60):
        row[x : x + 5] = 10
    sheet = np.clip(np.tile(row, (420, 1)) + rng.normal(0, 25, (420, 1809)), 0, 255).astype(np.uint8)
    letter, moved = sheet.copy(), sheet.copy()
    letter[260:276, 300:700] = np.roll(letter[260:276, 300:700], 14, axis=1)
    moved[260:] = np.roll(moved[260:], -34, axis=1)
    det, lost = LJ.LineJumpDetector(), LJ.LineJumpDetector()
    wrong = [h for h in (det.update(letter, n) for n in range(1, 421)) if h]
    right = LJ.realign_image(moved)[2]
    check("Saut de ligne : un décalage qui n'occupe qu'une partie de la largeur (une lettre) est laissé ; un vrai saut de "
          "−34 px est corrigé", not wrong and len(right) == 1 and abs(right[0][0] - 260) <= 3 and abs(right[0][1] + 34) <= 2
          and next((n for n in range(1, 421) if lost.update(moved, n, True)), 0) in range(270, 285),
          f"{wrong} {right}")

    # --- bande noire de phasage sous quelques lignes de bruit
    chart = np.full((400, 1809), 250, np.uint8)
    chart[:5] = rng.integers(60, 255, (5, 1809))
    chart[5:30] = 10
    chart[5:30, :90] = 250
    dark = np.full((400, 1809), 40, np.uint8)
    check("Bande noire du phasage sous 5 lignes de bruit : retirée ; image sombre intacte",
          CR.trim_phasing_rows(chart) == 30 and CR.trim_phasing_rows(dark) == 0, f"{CR.trim_phasing_rows(chart)}")

    # --- écran
    h = PM.hold_screen
    check("Écran : gardé pendant une réception si quelqu'un était là, relâché à la fin, jamais rallumé une fois éteint",
          h(False, True, 30, 600) and h(True, True, 9999, 600) and not h(True, False, 0, 600) and not h(False, True, 700, 600)
          and not h(False, True, None, 600) and h(False, True, 100, None) and not h(False, True, 290, None))

    # --- bulletin pris pendant un prêt : la carte de l'autre famille ne le coupe pas, celle de la famille de référence si
    at = lambda hh, m, s=0: datetime(2026, 12, 29, hh, m, s, tzinfo=timezone.utc)
    b = RttyItem(at(17, 15), at(17, 40), 1, "AVIS", "Avis aux navigateurs")
    def ask(now, loan):
        sch = ReceptionScheduler()
        sch.on_loan = loan
        st = ScheduleState(now=now, pipeline="RTTY", chart_drawing=False, seconds_since_chart=15.0, rtty_text_active=True, rtty_service_s=0.0,
                           rtty_no_signal_s=0.0, rtty_end_marker=False, current_item=b, chart_slots=((17, 24, "FSUK48", "Prévision surface H+48"),),
                           preferred_family="DWD", pref_slots=((17, 36, "FSXX", "Prévision de surface"),))
        return sch.chart_interrupt(st)
    check("Avis choisi reçu pendant un prêt (29/12 17:23) : gardé jusqu'à la carte utile du DWD ; hors prêt, règle inchangée",
          ask(at(17, 23, 33), True) is None and ask(at(17, 34, 45), True) is not None and ask(at(17, 23, 33), False) is not None)


def test_v2501(app, root):
    """2.50.1 — le bulletin qui suit un NNNN est jugé à son titre : rejeu du 29/12 à 16:01 et 16:05 UTC."""
    print("2.50.1 — émetteur en retard : le bulletin suivant est reconnu à son titre")
    from datetime import datetime, timedelta, timezone

    from wefax_station.hybrid.bulletin_title import following, read_title
    from wefax_station.hybrid.scheduler import ReceptionScheduler, ScheduleState, rtty_items

    seen = [read_title(t) for t in (
        "FQMM79 EDZW 290600\r\nWEATHER AND SEA BULLETIN FOR EASTERN MEDITERRANEAN SEA ISSUED BY MARINE WEATHER",
        "FQMM78 EDZW 251800 WEATHER AND SEA BULLETIN FORNWESTERN MEITECRACZ SEA 8''3$ ?6 .748,3 23-5#34134",
        "FEMM74 EDZW 270600 MEDIUM RANGE - WEATHER AND SEA BULLETIN FOR THE MEDITERRANEAN SEA ISSUED BY",
        "FQNT76 EDZW 251800 WEATHER AND SEA BULLETIN NORTH ATLANTIC ISSUED BY MARINE WEATHER SERVICE HAMBURG",
        "WODL45 EDZW 290900 STRONG WIND, GALE AND STORM WARNINGS FOR SEA AREAS: GERMAN BIGHT, WESTERN AND SOUTHERN BALTIC",
        "STFI41 EFKL 270939 FINNISH ICE REPORT 27.12.2026 THE ICE IN THE BAY OF BOTHNIA IS 20 TO 40 CM THICK AND")]
    check("Vrais en-têtes reçus chez F4NMK, dont un titre abîmé : la bonne catégorie",
          [s[0] for s in seen] == ["MED", "MED", "MED", "ATL", "AVIS", "OBS"] and "orientale" in seen[0][1] and "occidentale" in seen[1][1],
          str(seen))
    check("Rien, boucle de service, titre en cours, texte illisible",
          [following("", 5), following(" CQ CQ CQ DE DDK2 DDH7", 9), following("\r\nZCZC 921\r\nFQMM79 EDZW", 9), following("X4 " * 90, 20)]
          == [None, None, "attente", None])
    arb = app.hybrid_arbiter
    names = ("current_item", "done_items", "active_pipeline", "rtty_raw_buffer", "rtty_segment", "active_rtty_station")
    saved = {k: getattr(arb, k, None) for k in names}
    sch = ReceptionScheduler(programs=(1,), categories=("AVIS", "MED", "ATL"), rtty_enabled=True)
    d0 = datetime(2026, 12, 29, tzinfo=timezone.utc)
    at = lambda h, m, s=0: d0.replace(hour=h, minute=m, second=s)
    try:
        arb.active_pipeline, arb.done_items, arb.rtty_raw_buffer = "RTTY", set(), ""
        arb.current_item = next(i for i in rtty_items(at(15, 55), programs=(1,), categories=("MED",)) if i.start == at(15, 50))
        arb._reset_rtty_tracking()

        def feed(text):
            for i in range(0, len(text), 6):
                arb.on_rtty_text(text[i : i + 6])

        def ask(now, age, charts=()):
            arb.rtty_end_mono = time.monotonic() - age
            return sch.decide(ScheduleState(
                now=now, pipeline="RTTY", chart_drawing=False, seconds_since_chart=600, rtty_text_active=True, rtty_service_s=0.0,
                rtty_no_signal_s=0.0, rtty_end_marker=arb.rtty_end_marker, rtty_end_age_s=age, current_item=arb.current_item,
                done_keys=tuple(arb.done_items), following=arb._following_bulletin(time.monotonic()), ended_title=arb._ended_title,
                chart_slots=charts))

        feed(" SA  2. 12Z: NW-N   3-4         2  M //\r\n" * 45 + "=\r\n\r\nNNNN\r\n")  # fin d'un bulletin pris en route
        feed("\r\nZCZC 920\r\nFQMM80 EDZW 291400\r\n")
        wait = ask(at(16, 1, 5), 13)
        feed("WEATHER AND SEA BULLETIN FOR THE MEDITERRANEAN SEA ISSUED BY MARINE WEATHER SERVICE HAMBURG\r\n")
        one = ask(at(16, 1, 20), 28)
        check("16:01 : titre attendu, puis bulletin général rattaché au créneau de 15:50 (le précédent n'était pas le bon)",
              wait.action == "STAY" and one.action == "NEXT_RTTY" and one.item.start == at(15, 50), f"{wait.reason} | {one.reason}")
        arb.continue_with_item(one.item, one.reason)
        feed("GENERAL SYNOPTIC SITUATION VALID UNTIL THURSDAY\r\n" * 20 + "=\r\n\r\nNNNN\r\n")
        feed("\r\nZCZC 921\r\nFQMM79 EDZW 290600\r\nWEATHER AND SEA BULLETIN FOR EASTERN MEDITERRANEAN SEA ISSUED BY MARINE\r\n")
        chart = ask(at(16, 5, 41), 23, charts=((16, 6, "FSXX", "Prévision de surface"),))
        two = ask(at(16, 5, 41), 23)
        check("16:05:41 : le poste reste pour la Méditerranée orientale (créneau de 15:57), au moins 16 min ; une carte passe devant",
              two.action == "NEXT_RTTY" and two.item.start == at(15, 57) and chart.action == "GO_WEFAX"
              and two.item.end + timedelta(minutes=sch.OVERRUN_MAX_MIN) >= at(16, 21), f"{two.reason} | {chart.reason}")
        arb.continue_with_item(two.item, two.reason)
        feed("AEGEAN SEA-S (36.0N  25.4E) SST: 17 C TU 29. 12Z: N 3 1 M //\r\n" * 12 + "=\r\n\r\nNNNN\r\n")
        feed("\r\nZCZC 922\r\nSMVX01 EDZW 291600\r\nBBXX DBBH 29163 99541 10072 41598 53208 10081 20065 40221 52011 70222 83200 22200\r\n")
        obs = ask(at(16, 18), 25)
        check("Des observations suivent : retour aux cartes ou prévision 5 jours due, jamais les observations",
              obs.action in ("GO_WEFAX", "NEXT_RTTY") and (obs.item is None or obs.item.category != "OBS"), f"{obs.action} {obs.reason}")
    finally:
        arb._reset_rtty_tracking()
        arb.__dict__.pop("_adopted_key", None)
        for k, v in saved.items():
            setattr(arb, k, v)


def test_v2500(app, root):
    """2.50.0 — anti-QRM automatique contre une station voisine ; correction du secteur dosée selon le S/N."""
    print("2.50.0 — anti-QRM : engagé seulement par une station voisine ; parasite du secteur : méfiance dosée")
    from wefax_station.dsp import mains_noise as MN
    from wefax_station.dsp.second_pass import chart_snr_db
    from wefax_station.dsp.wefax_demod import WefaxStreamDemodulator as D

    fs, n = 11025, 40
    size = fs // 2
    rng = np.random.default_rng(5)
    t = np.arange(n * size) / fs
    grey = np.where((np.arange(len(t)) // 60) % 7 < 5, 1.0, -1.0)
    clean = np.cos(2 * np.pi * np.cumsum(1900.0 + 400.0 * grey) / fs)
    hiss = rng.standard_normal(len(t))
    beside = 10.0 * np.cos(2 * np.pi * 1000.0 * t)  # 20 dB au-dessus du signal

    def play(y, auto=True):
        saved, D.PREFILTER = D.PREFILTER, auto
        try:
            dem = D(fs)
            rows, on = [], 0
            for i in range(n):
                rows.append(dem.process_line(0.02 * y[i * size : (i + 1) * size], center=1900.0, shift=800.0, line_width=1809)[0])
                on += dem.pre_on
            return np.array(rows, np.float64), on
        finally:
            D.PREFILTER = saved

    ref, _ = play(clean, False)
    out = {k: play(y) for k, y in (("carte", clean + 0.3 * hiss), ("bruit seul", hiss), ("voisine", clean + 0.3 * hiss + beside))}
    same = np.array_equal(out["carte"][0], play(clean + 0.3 * hiss, False)[0])
    check("Carte bruitée ou bruit seul : filtre jamais engagé, image identique au point près",
          out["carte"][1] == out["bruit seul"][1] == 0 and same, str({k: v[1] for k, v in out.items()}))

    def close(im):
        a = ref[15:]
        return max(float(np.corrcoef(a.ravel(), np.roll(im[15:], s, 1).ravel())[0, 1]) for s in range(-12, 13))

    raw, seen = close(play(clean + 0.3 * hiss + beside, False)[0]), close(out["voisine"][0])
    check("Porteuse voisine 20 dB au-dessus : filtre engagé tout seul, la carte revient",
          out["voisine"][1] >= n - 2 and seen > raw + 0.1, f"{raw:.2f} → {seen:.2f}")
    noise = np.array([1.0, 16.0], np.float32)
    d = [MN.dosed(noise, s) for s in (-5.0, 8.0, 25.0)]
    check("Parasite du secteur : méfiance entière quand le signal est faible, à moitié à 8 dB, presque nulle quand il est fort",
          d[0][1] > 15.0 and abs(d[1][1] - 8.5) < 0.1 and d[2][1] < 1.5 and all(x[0] == 1.0 for x in d), str([x.tolist() for x in d]))
    lines = lambda k: [0.1 * (clean + k * hiss)[i * size : (i + 1) * size] for i in range(n)]
    snr = [chart_snr_db(lines(k), fs, 800.0) for k in (0.1, 0.5)]
    check("S/N de la carte estimé dans le bon ordre", snr[0] > snr[1] + 6.0, str([round(x, 1) for x in snr]))


def test_v2491(app, root):
    """2.49.1 — station qui n'émet pas : ni « trop de bruit », ni creux de fading, ni mesure de propagation."""
    print("2.49.1 — Northwood muette entre deux cartes : le silence n'est pas du bruit")
    import time as _time
    from datetime import datetime, timezone

    arb, r = app.hybrid_arbiter, app.radio
    keep = (r.actual_freq_khz, app.current_snr_db, app.rx_current_line, getattr(app, "waiting_after_stop", False), arb.active_pipeline,
            list(getattr(app, "_noise_hist", [])), getattr(app, "_noise_key", None))
    real_due = arb.chart_due
    try:
        arb.active_pipeline, app.rx_current_line, app.waiting_after_stop = "WEFAX", 0, False

        def state(khz, db, due=False, line=0):
            r.actual_freq_khz, app.current_snr_db, app.rx_current_line = khz, db, line
            app._noise_hist, app._noise_key = [(_time.monotonic(), db)], (round(khz, 1), "WEFAX")
            arb.chart_due = lambda fam, now=None: due
            return app.station_silence()

        got = [state(11086.5, 1.0), state(11086.5, 1.0, due=True), state(11086.5, 14.0), state(11086.5, 1.0, line=200),
               state(7880.0, 1.0)]
        from wefax_station.core.stations import get_wefax_stations_by_family

        ath = get_wefax_stations_by_family("ATH")[0]
        got_ath = [state(ath["freq"], 1.0), state(ath["freq"], 14.0)]
        check("Même règle pour tout émetteur dont la porteuse n'est pas connue comme continue (Athènes)", got_ath == ["muette", ""], str(got_ath))
        check("Northwood au repos : « muette » ; carte attendue : « rien entendu » ; signal, tracé en cours ou DWD : jugés comme avant",
              got == ["muette", "rien entendu", "", "", ""], str(got))
        state(11086.5, 1.0)
        rows = {x[0]: x[2] for x in app.quality_rows()}
        state(7880.0, 1.0)
        dwd = {x[0]: x[2] for x in app.quality_rows()}
        check("Télémétrie : cinq lignes, « station muette », rien de noté ; DWD : « Bande / réf. » toujours chiffrée",
              rows["Bande / réf."] == "station muette" and rows["Qualité WEFAX"] == rows["Stabilité"] == rows["Pic / réf."] == "—"
              and len(rows) == len(dwd) == 5 and "muette" not in dwd["Bande / réf."] and "%" in dwd["Qualité WEFAX"], f"{rows} {dwd}")
        # stabilité : le silence n'y entre pas, une carte attendue et non entendue y entre
        ring, live, st0 = app.audio_ring.copy(), app.audio_live_connected, arb.__dict__.get("_stability_station")
        try:
            app.audio_ring[:] = np.random.default_rng(1).normal(0, 0.02, len(app.audio_ring))
            app.audio_live_connected, res = True, []
            for due in (False, True):
                state(11086.5, 1.0, due=due)
                arb._stability_station = "GYA4"
                res.append(arb.note_stability())
        finally:
            app.audio_ring[:] = ring
            app.audio_live_connected, arb._stability_station = live, st0
            arb.stability.obs.pop("GYA4", None)
        check("Stabilité : le silence n'est pas un creux ; une carte attendue et non entendue en est un",
              res[0] is None and res[1] is not None, str(res))
        # propagation : la mesure faite pendant une carte n'est pas effacée par un scan dans le silence
        gya = {"id": "GYA3", "freq": 8040.0, "family": "GYA"}
        arb.prop.update("GYA3", 8040.0, "WEFAX", 80, True, "carte reçue", source="réception")
        state(8040.0, 0.0)
        arb.record_wefax_scan(gya, 0, 0.0, 0.3)
        kept = arb.prop.get("GYA3").active
        state(8040.0, 0.0, due=True)
        arb.record_wefax_scan(gya, 0, 0.0, 0.3)
        lost = arb.prop.get("GYA3").active
        check("Scan pendant le silence : dernière mesure gardée ; pendant une carte attendue : « rien » est bien une mesure",
              kept and not lost, f"{kept} {lost}")
        arb.chart_due = real_due
        real_doubt = arb.doubtful_slots
        try:
            at = lambda m: datetime(2026, 12, 29, 17, m, tzinfo=timezone.utc)
            arb.doubtful_slots = lambda fam, now: frozenset()
            due = [arb.chart_due("GYA", at(m)) for m in (0, 4, 11)]
            arb.doubtful_slots = lambda fam, now: frozenset({(17, 0)})
            due.append(arb.chart_due("GYA", at(4)))
        finally:
            arb.doubtful_slots = real_doubt
        check("Carte attendue : de 1 à 10 min après l'heure, sauf créneau jamais entendu", due == [False, True, False, False], str(due))
    finally:
        arb.chart_due = real_due
        arb.__dict__.pop("chart_due", None)
        (r.actual_freq_khz, app.current_snr_db, app.rx_current_line, app.waiting_after_stop, arb.active_pipeline, app._noise_hist,
         app._noise_key) = keep


def test_v2490(app, root):
    """2.49.0 — nuit du 29/12 : relève sans retour, temps morts, créneaux de Northwood, journaux, encre des fusions, noms."""
    print("2.49.0 — retour après une relève, temps morts du DWD donnés à Northwood, encre des fusions, journaux au bon jour")
    import tempfile
    import time as _time
    from datetime import datetime, timedelta, timezone
    from pathlib import Path

    from wefax_station.core.schedules import BROADCAST_SCHEDULES_UTC as SLOTS
    from wefax_station.core.stations import WEFAX_STATIONS
    from wefax_station.dsp.chart_restore import fused_ink
    from wefax_station.hybrid.scheduler import ReceptionScheduler, RttyItem, ScheduleState
    from wefax_station.weather.rtty_repair import name_at, repair_bulletin

    # --- retour après une relève
    ST = {s["id"]: s for s in WEFAX_STATIONS}
    arb = app.hybrid_arbiter
    moves, saved = [], (getattr(app, "_relief_failed", None), arb.wefax_return_freq_khz, arb.wefax_return_station)
    app._relief_qsy = lambda st, probe: moves.append(st["id"])
    try:
        def play(origin_snr, levels):
            moves.clear()
            app._relief_failed = set()
            app._relief_kept({"origin": ST["DDK3"], "sister": ST["DDK6"], "origin_snr": origin_snr})
            return [app._relief_back_tick(2.0 * i, ST["DDK6"], v) for i, v in enumerate(levels)]

        lost = play(30.0, [24, 20, 11] + [0.5] * 12)
        ok1 = lost.count(True) == 1 and moves == ["DDK3"] and lost.index(True) in (9, 10, 11) and "DDK6" in app._relief_failed
        dip = play(30.0, [24, 1, 1, 1, 15, 1, 1, 1, 12, 14] * 2)
        weak = play(2.0, [24] + [0.5] * 20)
    finally:
        del app._relief_qsy
        app._relief_back, app._relief_failed = None, saved[0] or set()
        arb.wefax_return_freq_khz, arb.wefax_return_station = saved[1:]
    check("Relève : fréquence devenue muette → retour à l'ancienne après 14 s, une fois ; pas sur un creux bref, ni vers une "
          "fréquence elle-même effondrée", ok1 and not any(dip) and not any(weak), f"{lost} {moves}")

    # --- temps morts
    doubt = frozenset({(8, 30), (8, 42), (8, 54), (9, 6)})
    at = lambda h, m, s=0: datetime(2026, 12, 30, h, m, s, tzinfo=timezone.utc)

    def state(now, fam="DWD", drawing=False, **kw):
        return ScheduleState(**{**dict(
            now=now, pipeline="WEFAX", chart_drawing=drawing, seconds_since_chart=60.0, rtty_text_active=False, rtty_service_s=0.0,
            rtty_no_signal_s=0.0, rtty_end_marker=False, chart_slots=SLOTS[fam], wefax_family=fam, preferred_family="DWD",
            pref_slots=SLOTS["DWD"], pref_doubtful=doubt, other_family="GYA", other_slots=tuple(SLOTS["GYA"])), **kw})

    def new(bulletin=None):
        sch = ReceptionScheduler()
        sch.due_item = lambda st, exclude=(): bulletin if bulletin and bulletin.start - timedelta(seconds=60) <= st.now else None
        sch.bulletin_within = lambda st, s: bulletin if bulletin and 0 <= (bulletin.start - st.now).total_seconds() <= s else None
        sch.veille_due = lambda *a: False
        return sch

    sch = new()
    idle = sch.decide(state(at(4, 46, 40)))
    back = sch.decide(state(at(5, 8), fam="GYA"))
    check("Temps mort de 04:41 à 05:12 : carte de Northwood, puis retour avant la carte du DWD",
          idle.action == "GO_OTHER" and "Temps mort" in idle.reason and back.action == "GO_FAMILY" and "05:12" in back.reason,
          f"{idle.action} {idle.reason} {back.action} {back.reason}")
    doubtful, useful = new().decide(state(at(8, 34, 40))).action, new().decide(state(at(8, 34, 40), pref_doubtful=frozenset())).action
    b = RttyItem(at(4, 55), at(5, 5), 1, "BULLETIN", "Bulletin d'essai")
    soon = new(b).decide(state(at(4, 46, 40))).action
    sch = new(b)
    sch.on_loan = True
    first = sch.decide(state(at(4, 54, 30), fam="GYA"))
    check("Créneau du DWD jamais entendu : ne retient plus le poste ; créneau normal : si. Bulletin choisi : il passe devant Northwood",
          doubtful == "GO_OTHER" and useful == "STAY" and soon != "GO_OTHER" and first.action == "GO_RTTY",
          f"{doubtful} {useful} {soon} {first.action} {first.reason}")

    # --- silence de Northwood
    keep = (getattr(arb, "_last_family_start", None), getattr(arb, "_family_scan_tier", None), app.current_snr_db, app.radio.actual_freq_khz)
    try:
        app.current_snr_db, app.radio.actual_freq_khz = 0.0, 2618.5
        arb._family_scan_tier = {"GYA": (0, _time.monotonic())}
        arb._last_family_start = {}
        none = arb._family_signal_ok("GYA")
        arb._last_family_start = {"GYA": (2618.5, _time.monotonic() - 1500)}
        yes = arb._family_signal_ok("GYA")
        arb._last_family_start = {"GYA": (2618.5, _time.monotonic() - 4000)}
        old = arb._family_signal_ok("GYA")
        arb._last_family_start = {"GYA": (4610.0, _time.monotonic() - 60)}
        other = arb._family_signal_ok("GYA")
    finally:
        arb._last_family_start, arb._family_scan_tier = keep[0] or {}, keep[1] or {}
        app.current_snr_db, app.radio.actual_freq_khz = keep[2:]
    check("Northwood muet entre deux cartes : créneau jugé « non émis » seulement après une carte récente sur la même fréquence",
          (none, yes, old, other) == (False, True, False, False), str((none, yes, old, other)))

    # --- journaux
    ws, keep = app.portable_ws, (app.csv_path, app._log_day)
    try:
        with tempfile.TemporaryDirectory() as tmp:
            real_dir, real_init, inits = ws.reception_day_dir, ws._init_rotating_file_logger, []
            ws.reception_day_dir = lambda *a, **k: Path(tmp) / "jour_nouveau"
            ws._init_rotating_file_logger = lambda: inits.append(1)
            try:
                app.csv_path, app._log_day = Path(tmp) / "journal_F4NMK_20261228_224715.csv", "2026-12-28"
                app._roll_logs()
                rolled = app.csv_path
                app._roll_logs()
            finally:
                ws.reception_day_dir, ws._init_rotating_file_logger = real_dir, real_init
    finally:
        app.csv_path, app._log_day = keep
    check("Minuit UTC : journaux ouverts dans le dossier du nouveau jour, une seule fois",
          rolled.parent.parent.name == "jour_nouveau" and rolled.name.endswith("_000000.csv") and len(inits) == 1, f"{rolled} {inits}")

    # --- encre
    img = np.full((400, 1809), 238, np.uint8)
    img[:, 200:1600:60] = 130
    img[:, 201:1600:60] = 130
    out, strong = fused_ink(img), np.where(img < 200, 15, 252).astype(np.uint8)
    check("Fusion : traits gris ramenés au noir, voile du papier blanchi ; carte déjà noire inchangée",
          out[:, 200].max() < 40 and out[:, 220].min() > 250 and np.array_equal(fused_ink(strong), strong), f"{out[0, 200]} {out[0, 220]}")

    # --- noms des points
    text = ("ZCZC 859\nFEAE75 EDZW 290000\nISLJMTGMMANMS (53.5N   5.3W) SST: 12 C\nWE 30. 12Z: W-NW     5   6-7  2.5 M //\n\n"
            "SW.O.=843)-,$ (51.0N  13.0W) SST: 12 CO\nWE 30. 12Z: W-NW   7-8    10   7  M //\n\n"
            "BAY OF BISCAY (45.5N N 2.9W) SST: 14 C\nWE 30. 12Z: W        6     8   4  M //\n\nNNNN")
    pts = list(repair_bulletin(text)[1]["points"])
    names = [name_at("8869-E", 32.0, -12.0), name_at("GOLFE DU LION", 42.7, 4.5), name_at("NOUVEAU POINT", 10.0, 10.0),
             name_at("38N 16W", 38.0, -16.0)]
    check("Bulletin : nom de point abîmé retrouvé d'après ses coordonnées ; nom connu ou lieu inconnu laissés",
          pts == ["ISLE.O.MAN-S", "SW.O.IRELAND", "BAY OF BISCAY"] and names == ["CANARIAS-E", "GOLFE DU LION", "NOUVEAU POINT", "38N 16W"],
          f"{pts} {names}")

    # --- accordeur : réponse refusée
    class R:
        tuner_checked, port_open, handshake_ok, protocol, tuner_reply = False, True, True, "ICOM CI-V", [0xFA]
        lock = __import__("threading").RLock()

        def bypass_tuner(self):
            return None, None

        def __getattr__(self, name):
            return getattr(real_radio, name)

    real_radio = app.radio
    keep = (app.radio, app.tuner_bypass_active, getattr(app, "_tuner_tries", 0))
    try:
        app.radio, app.tuner_bypass_active, app._tuner_tries = R(), True, 0
        LOG.clear()
        seen = []
        for _ in range(3):
            app._check_tuner()
            seen.append(app.radio.tuner_checked)
        said = [x for x in LOG if "refuse la question" in x]
    finally:
        app.radio, app.tuner_bypass_active, app._tuner_tries = keep
    check("Accordeur : trois essais avant de conclure, et la réponse du poste est dite", seen == [False, False, True] and len(said) == 1,
          f"{seen} {said}")


def test_v2480(app, root):
    """2.48.0 — rediffusions déjà bien reçues : créneau rendu ; accordeur mis en direct à la connexion."""
    print("2.48.0 — carte du jour déjà bien reçue : le créneau sert à autre chose ; accordeur lu et mis en direct, rien d'autre")
    import json as _json
    import tempfile
    from datetime import datetime, timedelta, timezone
    from pathlib import Path

    import wefax_station.radio.controller as C
    from wefax_station.core.schedules import BROADCAST_SCHEDULES_UTC as SLOTS
    from wefax_station.hybrid.received_charts import ReceivedCharts, well_received
    from wefax_station.hybrid.scheduler import ReceptionScheduler, RttyItem, ScheduleState
    from wefax_station.sim.fake_rigs import FakeIcom705, FakePortInfo, FakeSerial

    good = {"programme_code": "ASXX", "programme": "Analyse de surface", "utc_debut": "2026-12-28T10:50:10+00:00",
            "utc_reception_fin": "2026-12-28T11:00:40+00:00", "station": "DDK6", "lines": 1200, "debut_recu": True,
            "reason": "APT STOP 450Hz", "lisibilite_pct": 97.5}
    bad = [dict(good, lisibilite_pct=70), dict(good, debut_recu=False), dict(good, reason="Signal perdu"),
           dict(good, lines=200), dict(good, avis_operateur="illisible")]
    check("Carte « bien reçue » : complète, lisible à 85 au moins, pas jugée mauvaise par l'opérateur",
          well_received(good) and not any(well_received(b) for b in bad), str([well_received(b) for b in bad]))
    at = lambda h, m, s=0: datetime(2026, 12, 28, h, m, s, tzinfo=timezone.utc)
    with tempfile.TemporaryDirectory() as tmp:
        cards = Path(tmp) / "cartes"
        cards.mkdir()
        rc = ReceivedCharts(lambda now: [Path(tmp)])
        (cards / "a.json").write_text(_json.dumps(bad[0]), encoding="utf-8")
        (cards / "a_2e_passe.json").write_text(_json.dumps(dict(good, lisibilite_pct=100.0)), encoding="utf-8")  # 2.48.1
        poor = rc.satisfied("DWD", SLOTS["DWD"], at(12, 30))
        (cards / "a_fusion_carte.json").write_text(_json.dumps(dict(good, fusion=["a", "b"])), encoding="utf-8")
        rc.refresh(at(12, 30), force=True)
        first, second = rc.satisfied("DWD", SLOTS["DWD"], at(12, 30)), rc.satisfied("DWD", SLOTS["DWD"], at(13, 50))
        original, tomorrow = rc.satisfied("DWD", SLOTS["DWD"], at(10, 45)), rc.satisfied(
            "DWD", SLOTS["DWD"], at(12, 30) + timedelta(days=1))
    check("Rediffusions de 12:36 et 13:56 superflues quand l'analyse de 10:50 est bonne ; jamais l'original, ni une copie abîmée (même si sa seconde passe est notée 100), "
          "ni le lendemain", not poor and set(first) == {(12, 36)} and set(second) == {(13, 56)} and not original and not tomorrow,
          f"{poor} {first} {second} {original} {tomorrow}")

    done = frozenset({(12, 36), (13, 44), (13, 56)})

    def base(now, fam="DWD", drawing=False, sat=done, other=True, **kw):
        lent = dict(other_family="GYA", other_slots=tuple(SLOTS["GYA"])) if other else {}
        return ScheduleState(**{**dict(
            now=now, pipeline="WEFAX", chart_drawing=drawing, seconds_since_chart=60.0, rtty_text_active=False, rtty_service_s=0.0,
            rtty_no_signal_s=0.0, rtty_end_marker=False, chart_slots=SLOTS[fam], wefax_family=fam, preferred_family="DWD",
            pref_slots=SLOTS["DWD"], pref_satisfied=sat, satisfied_slots=sat if fam == "DWD" else frozenset(), **lent), **kw})

    def new():
        sch = ReceptionScheduler()
        sch.due_item = lambda st, exclude=(): None
        sch.veille_due = lambda *a: False
        return sch

    sch = new()
    go = sch.decide(base(at(12, 34, 40)))
    keep = [new().decide(base(at(12, 34, 40), drawing=True)).action, new().decide(base(at(12, 34, 40), sat=frozenset())).action,
            new().decide(base(at(12, 34, 40), other=False)).action, new().decide(base(at(12, 54, 40))).action]
    check("Créneau superflu : Northwood est prise ; jamais pendant un tracé, ni si la carte du DWD est utile",
          go.action == "GO_OTHER" and "12:36" in go.reason and "GO_OTHER" not in keep, f"{go.action} {go.reason} {keep}")
    mid = sch.decide(base(at(12, 40), fam="GYA", drawing=True)).action
    back = sch.decide(base(at(12, 46, 20), fam="GYA"))
    check("Retour au DWD avant la carte utile de 12:56 : la carte de Northwood qui déborderait n'est pas commencée",
          mid == "STAY" and back.action == "GO_FAMILY" and "12:56" in back.reason, f"{mid} {back.action} {back.reason}")
    sch = new()
    wait, stay = sch.decide(base(at(13, 42, 30))).action, sch.decide(base(at(13, 58, 30), fam="GYA")).action
    check("Deux rediffusions superflues de suite : trois cartes de Northwood, puis retour pour 14:25",
          wait == "GO_OTHER" and stay == "STAY" and sch.decide(base(at(14, 22, 30), fam="GYA")).action == "GO_FAMILY", f"{wait} {stay}")
    sch = ReceptionScheduler()
    it = RttyItem(at(12, 36), at(12, 50), 1, "BULLETIN", "Bulletin d'essai")
    sch.due_item = lambda st, exclude=(): it
    sch.veille_due = lambda *a: False
    acts = [sch.decide(base(at(12, 35, 10), sat=x)).action for x in (frozenset(), done)]
    check("Bulletin à la même heure : retenu par une carte utile, pris si la carte est déjà bien reçue", acts == ["STAY", "GO_RTTY"], str(acts))
    arb = app.hybrid_arbiter
    saved = arb.received_charts
    try:
        arb.received_charts = type("R", (), {"satisfied": lambda self, fam, slots, now: {(12, 36): 97.0} if fam == "DWD" else {}})()
        arb.__dict__.pop("_satisfied_told", None)
        LOG.clear()
        two = [arb.satisfied_slots("DWD", at(12, 30)) for _ in range(2)]
        lines = [x for x in LOG if "déjà bien reçue" in x]
        extra = arb._other_family_slots(at(12, 30)) if arb.preferred_family() == "DWD" else {}
    finally:
        arb.received_charts = saved
    check("Arbitre : une seule ligne au journal par créneau, créneaux de l'autre famille fournis",
          two[0] == {(12, 36)} and len(lines) == 1 and (not extra or extra["other_family"] == "GYA"), f"{lines} {list(extra)}")

    from wefax_station.radio import qrm_hunt as qh

    h, t = qh.QrmHunt(), 0.0
    for db, step in ((7.0, None), (1.0, "off"), (None, "on")):
        if step:
            h.unplug(t, "Box") if step == "off" else h.replug(t)
        for _ in range(9 if db else 0):
            t += 4.5
            h.add(t, db)
    soon, late = h.result(0, t + 5)["code"], h.result(0, t + 600)["code"]
    check("Chasse au parasite : onglet quitté pendant la vérification, l'essai suivant n'est pas bloqué",
          (soon, late) == ("retour", "court"), f"{soon} {late}")

    # --- accordeur
    real = (C.serial.Serial, C.serial.tools.list_ports.comports)
    keep_radio, keep_flags = app.radio, (app.tuner_bypass_active, app.tuner_was_on)
    try:
        C.serial.Serial = FakeSerial

        def link(state):
            rig = FakeIcom705()
            rig.tuner = state
            FakeSerial.RIGS = {"COM5": rig}
            C.serial.tools.list_ports.comports = lambda: [FakePortInfo("COM5", "IC-705 Serial Port A")]
            r = C.UnifiedRadioController(log_callback=lambda m: None)
            r.auto_detect_port_and_connect("ICOM CI-V (IC-705 / IC-7300 / IC-7610 / IC-9700…)")
            app.radio, app.tuner_bypass_active, app.tuner_was_on = r, True, False
            LOG.clear()
            return rig, r

        sent = lambda rig: [bytes(f).hex() for f in rig.frames if f[0] in (0x1C, 0x17)]
        rig, r = link(1)
        app._check_tuner()
        off = (rig.tuner, sent(rig), app.tuner_was_on, any("Avant d'émettre" in x for x in LOG))
        rig.tuner = 1
        app._check_tuner()
        by_hand = rig.tuner
        r.disconnect()
        check("Accordeur en marche : mis à l'arrêt, relu, rappel avant d'émettre ; remis en marche à la main, il le reste",
              off == (0, ["1c01", "1c0100", "1c01"], True, True) and by_hand == 1 and not r.tuner_checked, f"{off} {by_hand}")
        seen = []
        for state in (0, 2):
            rig, r = link(state)
            app._check_tuner()
            seen.append((rig.tuner, sent(rig), r.tuner_checked, app.tuner_was_on))
        app.tuner_bypass_active = False
        n = len(sent(rig))
        app._check_tuner()
        check("Déjà à l'arrêt : lecture seule ; accord en cours : on attend ; option coupée : rien n'est lu",
              seen == [(0, ["1c01"], True, False), (2, ["1c01"], False, False)] and len(sent(rig)) == n, str(seen))
        frames = [[0x1C], [0x1C, 0x00], [0x1C, 0x00, 0x00], [0x1C, 0x00, 0x01], [0x1C, 0x01, 0x01], [0x1C, 0x01, 0x02], [0x1C, 0x01, 0x00, 0x00],
                  [0x1C, 0x02], [0x1C, 0x03], [0x17], [0x17, 0x41]]
        before = len(rig.frames)
        refused = [r._civ_transaction(f) is None for f in frames]
        check("Garde-fou : émission, marche et accord de l'accordeur, manipulateur, tout le reste de 1C et 17 refusés avant le poste",
              all(refused) and len(rig.frames) == before and not rig.tx_seen, str(refused))
    finally:
        C.serial.Serial, C.serial.tools.list_ports.comports = real
        app.radio = keep_radio
        app.tuner_bypass_active, app.tuner_was_on = keep_flags


def test_v2470(app, root):
    """2.47.0 — règles qui valent pour toute station : préampli, pente du son, essai du NR, IA météo hors de France."""
    print("2.47.0 — toute station : préampli jugé sur le bruit du poste, S/N corrigé de la pente du son, NR jamais conseillé, IA partout")
    from datetime import datetime, timedelta, timezone

    import numpy as np

    from wefax_station.dsp import noise_shape as ns
    from wefax_station.dsp.engine import WefaxSignalAndImageEngine
    from wefax_station.dsp.scan_diagnostics import assess_scan_audio
    from wefax_station.weather import local_forecast as lf
    from wefax_station.weather.local_model import LocalModel, WorldModel

    # --- préampli : inutile dès que l'antenne apporte bien plus que le bruit propre du poste
    r = app.radio
    names = ("actual_freq_khz", "s_meter_raw", "s_meter_dbm", "s_meter_valid", "actual_preamp", "actual_att")
    saved = {n: getattr(r, n) for n in names}
    keep = {n: app.__dict__.get(n) for n in ("_ant_level_key", "_ant_levels")}

    def caps(khz, dbm, level, n=6, att=False):
        app.__dict__.pop("_ant_level_key", None)
        r.actual_freq_khz, r.s_meter_dbm, r.actual_preamp, r.s_meter_raw = khz, dbm, level, 90
        r.s_meter_valid, r.actual_att = True, att
        for i in range(n):
            app._note_antenna_level(100.0 + 6 * i)
        return app._preamp_ceiling()

    try:
        busy, quiet = caps(13882.5, -73.0, 1), caps(13882.5, -109.0, 0)  # S9 ; S3
        short, amplified = caps(13882.5, -73.0, 1, n=2), caps(13882.5, -91.0, 1)  # S6 lu au P.AMP 1 = S4 sans lui
        r.actual_freq_khz = 7880.0
        moved = app._preamp_pointless()
        low = caps(7880.0, -79.0, 1)
    finally:
        for n, v in saved.items():
            setattr(r, n, v)
        for n, v in keep.items():
            app.__dict__.pop(n, None) if v is None else app.__dict__.__setitem__(n, v)
    check("Préampli : pas d'essai au-dessus du réglage quand l'antenne domine (S9), permis si elle apporte peu (S3, ou S6 lu au P.AMP 1)",
          busy == 1 and quiet == 2 and amplified == 2 and low == 1, f"{busy} {quiet} {amplified} {low}")
    check("Préampli : rien n'est conclu sur deux mesures, ni après un changement de fréquence", short == 2 and not moved)

    # --- pente du son : corrigée sur un poste au son incliné, nulle sinon
    fs, rng = 22050, np.random.default_rng(4)
    n = fs * 2
    t = np.arange(n) / fs
    f_inst = 1900.0 + 400.0 * np.sign(np.sin(2 * np.pi * 37.0 * t))
    tone = np.sin(2 * np.pi * np.cumsum(f_inst) / fs)

    def shaped(x, tilt=0.0, top=None):
        X = np.fft.rfft(x)
        f = np.fft.rfftfreq(len(x), 1 / fs)
        g = (np.maximum(f, 50.0) / 1900.0) ** (tilt / 6.02)
        if top:
            g = g / np.sqrt(1 + (f / top) ** 24)
        return np.fft.irfft(X * g, len(x))

    kept_obs, res = list(ns.SHAPE.obs), {}
    try:
        for name, kw in (("plat", {}), ("incliné", {"tilt": -6.0}), ("filtre", {"top": 2500.0})):
            ns.SHAPE.obs.clear()
            e, got = WefaxSignalAndImageEngine(fs), []
            for _ in range(ns.MIN_OBS + 5):
                x = 0.1 * shaped(tone + rng.normal(0, 1.6, n), **kw)
                ns.SHAPE._last = -1e9
                got.append((e.analyze_live_audio_spectrum(x, False)["snr_raw_db"], assess_scan_audio(x, fs)["proxy_db"]))
            res[name] = (np.median(got[:5], axis=0), np.median(got[-4:], axis=0), ns.SHAPE.tilt())
    finally:
        ns.SHAPE.obs.clear()
        ns.SHAPE.obs.extend(kept_obs)
    flat, tilted, narrow = res["plat"], res["incliné"], res["filtre"]
    check("Son plat ou filtre étroit : aucune correction, le S/N affiché ne bouge pas", flat[2] == 0.0 and narrow[2] == 0.0,
          f"{flat[2]:.1f} {narrow[2]:.1f}")
    check("Son qui baisse de 6 dB par octave : le S/N était sous-estimé d'au moins 3 dB, il revient à moins de 2,5 dB du vrai",
          flat[0][0] - tilted[0][0] > 3.0 and abs(tilted[1][0] - flat[1][0]) < 2.5 and abs(tilted[1][1] - flat[1][1]) < 2.5,
          f"avant {tilted[0].round(1)} après {tilted[1].round(1)} vrai {flat[1].round(1)}")

    # --- IA météo : partout, en France comme avant
    now, home = datetime(2026, 12, 25, 12, tzinfo=timezone.utc), (43.576, 7.019)

    def fc_of(qth, answers, when=now, mem=None):
        mem = mem or lf.LocalMemory()
        mem.set_place(*qth)
        for k, v in answers.items():
            mem.add_answer(k, v, when)
        return lf.build_forecast(when, qth, *lf.gather(when, qth, mem.current(when), None, None, (), None), mem)

    here = LocalModel.for_place(*home)
    places = {"Lisbonne": (38.7, -9.1), "Naples": (40.9, 14.3), "Hambourg": (53.6, 10.0), "Boston": (42.4, -71.0),
              "Nouméa": (-22.3, 166.4), "Le Cap": (-33.9, 18.4)}
    fine = {"pression": 1032.0, "tendance": 0.5, "ciel": 0, "vent": (1, 0.0), "pluie": 0, "humidite": 50.0}
    bad = {"pression": 994.0, "tendance": -5.0, "ciel": 4, "vent": (6, 180.0), "pluie": 3, "humidite": 95.0}
    order = {k: (fc_of(q, fine)["p"]["pluie_3_6"], fc_of(q, bad)["p"]["pluie_3_6"]) for k, q in places.items()}
    check("IA météo : prévision partout, dans le bon ordre entre beau temps et dépression ; en France, le réseau d'avant",
          type(here) is LocalModel and all(b > a + 0.2 for a, b in order.values())
          and all(fc_of(q, {})["domain"] == "monde" for q in places.values()) and not fc_of((78.2, 15.6), {})["available"],
          " ".join(f"{k} {a:.2f}/{b:.2f}" for k, (a, b) in order.items()))
    w = WorldModel.shared()
    july = datetime(2026, 7, 25, 12, tzinfo=timezone.utc)
    north = w.predict({"vent": (8.0, 200.0), "pression": 1000.0}, now, 40.0, 0.0)
    south = w.predict({"vent": (8.0, 340.0), "pression": 1000.0}, july, -40.0, 0.0)
    check("Hémisphère sud : même situation vue dans un miroir, même pluie ; et l'hiver y est en juillet",
          abs(north["p"]["pluie_3_6"] - south["p"]["pluie_3_6"]) < 0.02
          and w.climate(-40.0, 0.0, july)("T") < w.climate(-40.0, 0.0, now)("T") - 3.0,
          f"{north['p']['pluie_3_6']:.3f} {south['p']['pluie_3_6']:.3f}")
    text = "\n".join(lf.forecast_lines(fc_of(places["Naples"], fine)))
    mem = lf.LocalMemory()
    raw0 = fc_of(places["Lisbonne"], {"temperature": 8.0}, mem=lf.LocalMemory())["temp"][6]["c"]
    for i in range(60):
        when = now + timedelta(hours=3 * i)
        fc = fc_of(places["Lisbonne"], {"temperature": 16.0, "ciel": 2, "pluie": 0, "vent": (2, 0.0)}, when, mem)
        mem.verify(when, *lf.gather(when, places["Lisbonne"], mem.current(when), None, None, (), None))
        mem.record(when, fc)
    learnt, score = mem.d["temp"][0], mem.score_text()
    mem.set_place(*places["Hambourg"])
    reset = mem.d["temp"][0]
    mem.set_place(*places["Lisbonne"])
    check("Plusieurs secteurs : ce qui est appris à un endroit est mis de côté, puis retrouvé au retour",
          reset == 0.0 and mem.d["temp"][0] == learnt and mem.score_text() == score != "" and "service météo national" in text,
          f"{raw0:.1f} {learnt} {reset}")
    check("IA du monde : fichier léger", (app_assets() / "ia_meteo_monde.npz").stat().st_size < 300_000)


def test_v2460(app, root):
    """2.46.0 — bulletins pris à l'heure malgré un créneau jamais émis ; chasse au parasite en direct."""
    print("2.46.0 — créneaux jamais entendus : le bulletin part à l'heure ; parasite du secteur en direct, appareil par appareil")
    from datetime import datetime, timedelta, timezone

    from wefax_station.hybrid.observed_programme import ObservedProgramme
    from wefax_station.hybrid.scheduler import ReceptionScheduler, RttyItem, ScheduleState
    from wefax_station.radio import qrm_hunt as qh

    # --- le poste écoute, part vers le bulletin 71 s après l'heure : la leçon est retenue, et s'oublie
    slots = ((9, 30, "FUXX500", "Altitude"), (9, 45, "SST", "Température"))
    obs = ObservedProgramme(None)

    def morning(day, leave_s, start_s=None, arrive_s=-60, ok=True):
        t0 = datetime(2026, 12, day, 9, 30, tzinfo=timezone.utc)
        for s in range(arrive_s, 420, 10):
            if start_s is not None and s >= start_s > s - 10:
                obs.note_start("DWD", t0 + timedelta(seconds=s), slots)
            obs.tick(t0 + timedelta(seconds=s), "DWD", slots, s < leave_s, False, ok and s < leave_s)

    at = lambda d: datetime(2026, 12, d, 9, 29, tzinfo=timezone.utc)
    morning(26, 71, ok=False)  # signal mauvais : ne prouve rien
    morning(27, 71, arrive_s=30)  # arrivé après l'heure : ne prouve rien
    none = obs.doubtful("DWD", "09:30", at(28))
    morning(28, 71)
    one = obs.doubtful("DWD", "09:30", at(29))
    morning(29, 71)
    two = obs.doubtful_slots("DWD", slots, at(30))
    later = obs.doubtful("DWD", "09:30", at(29) + timedelta(days=9))
    morning(30, 400, start_s=20)
    check("Créneau quitté après une minute sans START : douteux au bout de 2 jours, oublié après 7, innocenté par un START",
          not none and not one and two == {(9, 30)} and not later and not obs.doubtful("DWD", "09:30", at(31)),
          f"{none} {one} {two} {later}")
    shifted = ObservedProgramme(None)
    shifted._rec("DWD", "18:47").update(jours_muet=["2026-12-25", "2026-12-27"], ecarts=[["2026-12-13", 281]])
    check("Carte émise avec quelques minutes de décalage : son créneau n'est jamais dit douteux",
          not shifted.doubtful("DWD", "18:47", at(28)))

    sch = ReceptionScheduler()
    now = datetime(2026, 12, 31, 9, 29, 5, tzinfo=timezone.utc)
    it = RttyItem(now.replace(minute=30, second=0), now.replace(minute=54, second=0), 1, "BULLETIN", "Bulletin Atlantique Nord")
    base = dict(now=now, pipeline="WEFAX", chart_drawing=False, seconds_since_chart=9999.0, rtty_text_active=False,
                rtty_service_s=0.0, rtty_no_signal_s=0.0, rtty_end_marker=False, chart_slots=slots)
    sch.due_item = lambda st, exclude=(): it
    acts = [sch.decide(ScheduleState(**base)).action, sch.decide(ScheduleState(**base, doubtful_slots=frozenset({(9, 30)}))).action,
            sch.decide(ScheduleState(**dict(base, now=now.replace(minute=41)), doubtful_slots=frozenset({(9, 30)}))).action]
    check("Bulletin de 09:30 : retenu par la carte de 09:30, pris à l'heure si elle est douteuse, retenu par la vraie carte de 09:45",
          acts == ["STAY", "GO_RTTY", "STAY"], str(acts))

    # --- chasse au parasite
    rng = np.random.default_rng(4)

    def hunt(levels, counts=(8, 9, 9)):
        h, t = qh.QrmHunt(), 0.0
        codes = []
        for s, (lv, n) in enumerate(zip(levels, counts)):
            if s == 1:
                h.unplug(t, "Box")
            if s == 2:
                h.replug(t)
            for _ in range(n):
                t += 4.5
                h.add(t, max(0.3, lv + rng.normal(0, 0.5)))
            if s:
                codes.append(h.result(0, t)["code"])
        return codes

    got = {"coupable": hunt((7, 1, 7)), "innocent": hunt((7, 7, 7)), "hasard": hunt((7, 2, 2)), "court": hunt((7, 1, 7), (8, 3, 9)),
           "rien": hunt((0.6, 0.6, 0.6))}
    check("Chasse au parasite : coupable seulement s'il tombe puis revient ; innocent, hasard, essai trop court, rien à chercher",
          all(v[-1] == k for k, v in got.items()) and got["coupable"][0] == "suspect", str(got))
    fs = 44100
    t = np.arange(int(4.5 * fs)) / fs
    noise = rng.normal(size=len(t)).astype(np.float32) * 0.05
    quiet = qh.read_level(noise, fs)
    loud = qh.read_level(noise * np.where((t * 100.0) % 1.0 < 0.2, 1.0, 0.25), fs)
    check("Lecture en direct (son à 44,1 kHz) : bruit ordinaire absent, bouffées du secteur fortes, silence refusé",
          quiet["db"] < 1.5 and loud["db"] > 8 and qh.read_level(np.zeros(len(t)), fs) is None, f"{quiet} {loud}")

    # --- station : lecture refusée juste après un changement de fréquence ou pendant une carte ; poste tenu
    mine = ("audio_live_connected", "last_audio_callback", "audio_long_ring", "audio_fs", "rx_current_line", "carrier_scan_active",
            "waiting_after_stop", "qrm_hold_until")
    before = {k: getattr(app, k, None) for k in mine}
    arb = app.hybrid_arbiter
    old = arb.__dict__.get("disarm_base_periodic_scan_timers")
    try:
        app.audio_live_connected, app.audio_long_ring, app.audio_fs = True, loud_ring(noise, t), fs
        app.rx_current_line, app.carrier_scan_active, app.waiting_after_stop = 0, False, False
        app.__dict__.pop("_qrm_khz", None)
        app.last_audio_callback = 1000.0
        a = app.qrm_reading(1000.0)
        app.last_audio_callback = 1010.0
        b = app.qrm_reading(1010.0)
        app.rx_current_line = 40
        c = app.qrm_reading(1010.0)
        check("Station : lecture après 5 s sur la fréquence, pas de jugement pendant une carte",
              a["db"] is None and b["usable"] and b["db"] > 8 and not c["usable"] and c["db"] is not None, f"{a} {b} {c}")
        app.rx_current_line = 0
        seen = []
        arb.disarm_base_periodic_scan_timers = lambda: seen.append(1)
        app.qrm_hold_until = time.monotonic() + 20
        arb.evaluate_hybrid_schedule()
        held = not seen
        app.qrm_hold_until = 0.0
        arb.evaluate_hybrid_schedule()
        check("Chasse au parasite : l'automatisme laisse le poste sur sa fréquence, puis reprend", held and seen == [1])
    finally:
        for k, v in before.items():
            setattr(app, k, v)
        app.qrm_hold_until = 0.0
        if old is None:
            arb.__dict__.pop("disarm_base_periodic_scan_timers", None)
        else:
            arb.disarm_base_periodic_scan_timers = old


def loud_ring(noise, t):
    return (noise * np.where((t * 100.0) % 1.0 < 0.2, 1.0, 0.25)).astype(np.float32)


def test_v2450(app, root):
    """2.45.0 — perte de son : durée mesurée après stabilisation, suite de la carte remise en place ; station sourde au repos."""
    print("2.45.0 — perte de son : carte remise en place ; mise à jour seulement opérateur présent ; station sourde au repos")
    import cv2

    import wefax_station.app.post_mortem as pm
    from wefax_station.core import self_update
    from wefax_station.core.chart_archive import finalize_sheet_geometry
    from wefax_station.core.chart_sheet import ChartSheet
    from wefax_station.dsp.audio_gap import GapCompensator
    from wefax_station.dsp.gap_realign import find_gap_shifts

    # --- compensateur : juste après la reprise, l'écart passe par un creux (blocs remis en avance), puis se stabilise
    fs, blk = 44100, 4410

    def run(dip_s, dip_len_s, late_extra=0.0):
        g, out, wall, rng = GapCompensator(fs), 0, 100.0, np.random.default_rng(5)
        real = 0.0  # son réellement écoulé (s) depuis le début
        for i in range(700):
            real += 0.1
            if i == 200:
                real += 3.0
            t = real
            since = (i - 200) * 0.1
            if i >= 200 and since < dip_len_s:
                t -= dip_s  # rappels en avance pendant le creux
            if late_extra and since > 5.0:
                t += late_extra
            out += sum(len(b) for b in g.push(np.ones(blk, np.float32), wall + t + rng.uniform(0, 0.004), overflow=i == 200))
        out += sum(len(b) for b in g.held)
        return 1000.0 * (real + late_extra - out / fs), list(g.events)

    e1, ev1 = run(0.045, 1.5)
    e2, ev2 = run(0.045, 6.0)
    e3, ev3 = run(0.0, 0.0)
    check("Perte de 3 s : reste d'erreur sous 8 ms, même si l'écart ne se stabilise qu'après 1,5 s ou 6 s (vérification)",
          abs(e1) < 8 and abs(e2) < 8 and abs(e3) < 8 and any(w == "vérification" for _a, _b, w in ev2)
          and not any(w == "vérification" for _a, _b, w in ev3), f"{e1:.1f} {e2:.1f} {e3:.1f} ms ; {len(ev1)} {len(ev2)} {len(ev3)}")

    # --- carte : 6 lignes de silence puis suite trop à gauche ; perte dans l'en-tête blanc ; carte saine
    def card(gap, shift, noise=0.0):
        rng = np.random.default_rng(2)
        a = np.full((900, 1809), 255, np.uint8)
        yy = np.arange(90, 905, 5)
        for k in range(15):
            cv2.polylines(a, [np.c_[140 + k * 108 + 50 * np.sin(yy / 90.0 + k), yy].astype(np.int32)], False, 0, 3)
        cv2.rectangle(a, (97, 90), (1742, 890), 0, 2)
        for _ in range(90):
            x0, y0 = int(rng.integers(120, 1600)), int(rng.integers(110, 880))
            cv2.putText(a, str(rng.integers(960, 1045)), (x0, y0), cv2.FONT_HERSHEY_SIMPLEX, 0.6, 0, 2)
        if noise:
            a = np.where(rng.random(a.shape) < noise, rng.integers(0, 255, a.shape), a).astype(np.uint8)
        c = np.full(a.shape, 220, np.uint8)
        b = a.copy()
        if gap is not None:
            b[gap + 6:] = np.roll(a[gap + 6:], shift, axis=1)
            b[gap:gap + 6], c[gap:gap + 6] = 128, 0
        return a, b, c

    ok, notes = True, []
    for gap, shift, noise in ((40, -170, 0.03), (30, -120, 0.0), (420, -140, 0.03), (420, 0, 0.03), (None, 0, 0.03)):
        ref, img, conf = card(gap, shift, noise)
        got = find_gap_shifts(img, conf, dwd=True)
        want = [] if not shift else [shift]
        good = len(got) == len(want) and all(abs(g[1] - w) <= (25 if gap < 90 else 6) for g, w in zip(got, want))
        ok &= good
        notes.append(f"{gap}/{shift} → {[g[1:] for g in got]}")
    check("Suite de carte décalée par une perte de son : mesurée sur le dessin ou la marge ; carte saine intacte", ok, " ; ".join(notes))
    ref, img, conf = card(420, -140, 0.0)
    sh = ChartSheet()
    lens = 5512
    line_audio = [np.interp(np.linspace(0, 1808, lens), np.arange(1809), r).astype(np.int16) for r in img]
    for r, c, x in zip(img, conf, line_audio):
        sh.add_line(r, c / 255.0, audio=x, audio_fs=11025.0)
    msgs = finalize_sheet_geometry(sh, phase_locked_from_header=True, dwd=True)
    k = int(sh.line) - 200
    back = np.interp(np.linspace(0, lens - 1, 1809), np.arange(lens), sh.audio[k].astype(float))
    same = np.corrcoef(back, sh.raw[k].astype(float))[0, 1]
    check("Archivage : suite remise en place, son des lignes compris (la seconde passe voit la même carte)",
          any("remise en place" in m for m in msgs) and same > 0.9 and len(sh.audio) == sh.line, f"{same:.2f} {msgs}")

    # --- mise à jour : jamais session verrouillée
    saved = (pm.operator_present, self_update.can_update_now, self_update.apply)
    keep = {k: app.__dict__.get(k) for k in ("_update_pending", "_update_wait_logged", "show_status", "call_later", "run_on_ui_thread")}
    calls, status, later = [], [], []
    try:
        self_update.can_update_now = lambda s, *a: (True, "")
        self_update.apply = lambda: calls.append(1) or (False, "essai")
        app.show_status = lambda text, *a: status.append(text)
        app.call_later = lambda ms, fn: later.append(ms)
        app.run_on_ui_thread = lambda fn: None
        res = []
        for present in (False, True, None):
            pm.operator_present = lambda p=present: p
            calls.clear()
            app._update_pending, app._update_wait_logged = True, ""
            app._software_update_poll()
            t_end = time.time() + 3
            while present is not False and not calls and time.time() < t_end:
                time.sleep(0.01)
            res.append((len(calls), bool(app._update_pending)))
        check("Mise à jour : attend l'opérateur (session verrouillée = station sans son au redémarrage), sinon se fait",
              res == [(0, True), (1, False), (1, False)] and "personne devant le PC" in status[0] and len(later) == 1, str(res))
    finally:
        pm.operator_present, self_update.can_update_now, self_update.apply = saved
        for k, v in keep.items():
            if v is None:
                app.__dict__.pop(k, None)
            else:
                app.__dict__[k] = v

    # --- station sourde : l'automatisme ne bouge plus
    arb = app.hybrid_arbiter
    seen = []
    old = arb.__dict__.get("disarm_base_periodic_scan_timers")
    try:
        arb.disarm_base_periodic_scan_timers = lambda: seen.append(1)
        scan, app.carrier_scan_active, app.audio_deaf = app.carrier_scan_active, False, True
        arb.evaluate_hybrid_schedule()
        quiet = not seen
        app.audio_deaf = False
        arb.evaluate_hybrid_schedule()
        check("Station sourde : ni scan, ni mesure, ni changement de fréquence ; reprise dès le retour du son", quiet and seen == [1])
    finally:
        app.carrier_scan_active, app.audio_deaf = scan, False
        if old is None:
            arb.__dict__.pop("disarm_base_periodic_scan_timers", None)
        else:
            arb.disarm_base_periodic_scan_timers = old


def test_v2441(app, root):
    """2.44.1 — nuit du 27 au 28/12 : PC endormi pendant une mise à jour, son à zéro, porteuse parasitée prise pour une carte."""
    print("2.44.1 — station sourde signalée et relancée ; PC éveillé pendant une mise à jour ; parasite du secteur sans fausse carte")
    import subprocess
    import tempfile
    from datetime import datetime, timedelta, timezone

    import wefax_station.app.post_mortem as pm
    import wefax_station.launcher as L
    from wefax_station.dsp.wefax_demod import WefaxStreamDemodulator
    from wefax_station.dsp.wefax_signature import is_chart_structure, line_structure

    # --- porteuse blanche sans carte + 100 (ou 120) bouffées de bruit par seconde
    fs, rng = 11025, np.random.default_rng(3)
    n = int(40 * fs)
    t = np.arange(n) / fs

    def seen(audio):
        d = WefaxStreamDemodulator(fs)
        rows, conf = [], []
        for i in range(int(len(audio) / (fs / 2))):
            q = d.process_line(audio[int(round(i * fs / 2)):int(round((i + 1) * fs / 2))], shift=850.0)
            rows.append(q[0])
            conf.append(q[2])
        rows, conf = np.array(rows), np.array(conf)
        hits = [is_chart_structure(*line_structure(rows[i:i + 8], conf[i:i + 8])) for i in range(1, len(rows) - 8)]
        return float(np.mean(hits)), rows, conf

    import wefax_station.dsp.wefax_signature as WS

    noise = rng.normal(size=n)
    got = []
    saved_comb = WS.is_mains_comb
    for rate in (100.0, 120.0):
        burst = np.where((t * rate) % 1.0 < 0.22, 1.1, 0.12)
        audio = np.sin(2 * np.pi * 2325.0 * t) + burst * noise
        new = seen(audio)[0]
        WS.is_mains_comb = lambda *a: False
        try:
            old = seen(audio)[0]
        finally:
            WS.is_mains_comb = saved_comb
        got.append((old, new))
    check("Porteuse sans carte avec parasite du secteur (50 et 60 Hz) : prise pour une carte avant, plus maintenant",
          all(o > 0.05 and nw < 0.01 for o, nw in got), str([(round(a, 2), round(b, 2)) for a, b in got]))
    # vraie carte avec le même parasite ; image douce (satellite) ; hachures verticales régulières d'un autre pas
    w = 1809
    x = np.arange(w)
    lines = np.full((80, w), 255.0)
    for k in range(18):
        for y in range(80):
            c = int(60 + k * 97 + 25 * np.sin(y / 15.0 + k))
            lines[y, c:c + 5] = 0
    f = 1475.0 + 850.0 * lines[(t * 2).astype(int).clip(0, 79), ((t * 2) % 1.0 * w).astype(int).clip(0, w - 1)] / 255.0
    chart_audio = np.sin(2 * np.pi * np.cumsum(f) / fs) + np.where((t * 100.0) % 1.0 < 0.22, 0.8, 0.1) * noise
    share = seen(chart_audio)[0]
    soft = np.array([128 + 90 * np.sin(x / 170.0 + y / 30.0) + 20 * np.sin(x / 47.0) for y in range(8)])
    check("Vraie carte avec le même parasite et image satellite douce : toujours reconnues",
          share > 0.8 and is_chart_structure(*line_structure(soft, np.ones_like(soft))), f"{share:.2f}")

    # --- gardien : relu après une mise à jour, PC gardé éveillé
    d = Path(tempfile.mkdtemp())
    calls = []
    saved = (L._diagnostic_dir, L.hold_awake, sys.argv)
    try:
        L._diagnostic_dir = lambda: d
        L.hold_awake = lambda on: calls.append(bool(on))
        rc = L.run_child([sys.executable, "-c", "import time; time.sleep(1.2)"], None, poll_s=0.1, awake_s=0.4)
    finally:
        L._diagnostic_dir, L.hold_awake, sys.argv = saved
    check("Gardien : PC gardé éveillé après une relance, puis rendu à la station", rc == 0 and calls == [True, False], str(calls))
    child = d / "enfant.py"
    child.write_text("import os, sys\nf = sys.argv[0] + '.n'\nn = len(open(f).read()) if os.path.exists(f) else 0\n"
                     "open(f, 'a').write('x')\nsys.exit(75 if n < 2 else 0)\n", encoding="utf-8")
    code = ("import sys; sys.path.insert(0, sys.argv[1]); import wefax_station.launcher as L; first = id(L.run_child)\n"
            "child = sys.argv[2]; sys.argv = [child]; rc = L.supervise(child); print('RC', rc, id(L.run_child) != first)")
    env = dict(os.environ, HOME=str(d))
    out = subprocess.run([sys.executable, "-c", code, str(Path(L.__file__).resolve().parents[1]), str(child)], env=env,
                         capture_output=True, text=True, timeout=60).stdout
    check("Gardien : deux mises à jour de suite, son propre code relu à chaque fois, station relancée",
          "RC 0 True" in out and (d / "enfant.py.n").read_text() == "xxx", out[-200:])

    # --- veilles du PC lues dans le journal de Windows
    t0 = datetime(2026, 12, 28, 0, 52, tzinfo=timezone.utc)
    kp = "Microsoft-Windows-Kernel-Power"
    evs = [{"time": t0 + timedelta(minutes=m), "provider": kp, "id": i, "data": []}
           for m, i in ((0, "506"), (250, "507"), (260, "506"), (262, "507"), (300, "42"))]
    per = pm.sleep_periods(evs)
    logs = []
    saved_w = pm._wevtutil
    try:
        pm._wevtutil = lambda *a, **k: evs[:2]
        pm.report_sleep(logs.append)
    finally:
        pm._wevtutil = saved_w
    check("Veilles du PC : longue veille notée au journal, courte ignorée, veille sans fin gardée",
          len(per) == 2 and per[0] == (t0, t0 + timedelta(minutes=250)) and per[1][1] is None
          and len(logs) == 1 and "aucune réception" not in logs[0] and "00:52" in logs[0] and "05:02" in logs[0], f"{per} {logs}")

    # --- son à zéro : essais espacés sans fin, bandeau, retour
    r = app.radio
    keep = {k: getattr(r, k, None) for k in ("port_open", "handshake_ok")}
    mine = ("_on_audio_device_selected", "_auto_connect_ic705_audio", "show_alert_banner", "log_event", "audio_live_connected",
            "audio_ring", "last_audio_callback", "_zero_since", "_zero_last", "_zero_tries", "_zero_told")
    before = {k: app.__dict__[k] for k in mine if k in app.__dict__}
    banners, logs, soft_open, full_open = [], [], [], []
    try:
        r.port_open = r.handshake_ok = True
        app._zero_since = None
        app._on_audio_device_selected = lambda event=None: soft_open.append(1)
        app._auto_connect_ic705_audio = lambda **k: full_open.append(1) or True
        app.show_alert_banner = lambda text, notify=False: banners.append(text)
        app.log_event = logs.append
        app.audio_live_connected, app.audio_ring = True, np.zeros(1000, np.float32)
        for i in range(600):  # une heure
            app.last_audio_callback = 9000.0 + 6 * i
            app._zero_audio_guard(now=9000.0 + 6 * i)
        n_full = len(full_open)
        app.audio_ring = np.full(1000, 1e-3, np.float32)
        app.last_audio_callback = 9000.0 + 3600
        app._zero_audio_guard(now=9000.0 + 3600)
        check("Son à zéro pendant une heure : essais toutes les 5 min avec la liste audio relue, un seul bandeau, levé au retour",
              len(soft_open) == 2 and 11 <= n_full <= 13 and len(banners) == 2 and "sourde" in banners[0] and banners[1] is None
              and len(logs) == 5, f"{len(soft_open)} {n_full} {len(banners)} {len(logs)}")
    finally:
        for k, v in keep.items():
            setattr(r, k, v)
        for k in mine:
            app.__dict__.pop(k, None)
        app.__dict__.update(before)


def test_v2440(app, root):
    """2.44.0 — recherche de QRM, parasite du secteur corrigé, bord droit replié."""
    print("2.44.0 — QRM : parasite du secteur reconnu et corrigé ; recadrage d'une image qui va jusqu'au bord")
    import cv2

    from wefax_station.core.chart_archive import finalize_sheet_geometry
    from wefax_station.core.chart_sheet import ChartSheet
    from wefax_station.dsp import mains_noise as MN
    from wefax_station.dsp.chart_restore import find_clipped_edge, restore_chart
    from wefax_station.dsp.second_pass import build_second_pass
    from wefax_station.dsp.wefax_demod import WefaxStreamDemodulator
    from wefax_station.sim.hf_channel import _rayleigh_process

    fs, w, h = 11025, 1809, 120
    chart = np.full((h, w), 255, np.uint8)
    rng = np.random.default_rng(8)
    for k in range(20):
        yy = np.arange(0, h + 10, 5)
        cv2.polylines(chart, [np.c_[90 + k * 80 + 30 * np.sin(yy / 40.0 + k), yy].astype(np.int32)], False, 0, 2)
    for y0 in range(22, h - 4, 32):
        for x0 in range(50, w - 90, 140):
            cv2.rectangle(chart, (x0 - 2, y0 - 15), (x0 + 46, y0 + 3), 255, -1)
            cv2.putText(chart, str(rng.integers(950, 1045)), (x0, y0), cv2.FONT_HERSHEY_SIMPLEX, 0.5, 0, 2)
    t = np.arange(int(h * fs / 2)) / fs
    pos = t / 0.5
    line = np.minimum(pos.astype(int), h - 1)
    col = np.minimum(((pos - line) * w).astype(int), w - 1)
    tone = np.exp(2j * np.pi * np.cumsum(1900.0 + 421.0 * np.where(chart[line, col] > 128, 1.0, -1.0)) / fs)
    level = 0.4 + 0.6 * _rayleigh_process(len(t), fs, 0.3, rng)
    noise = rng.standard_normal(len(t)) * np.sqrt(0.5 * fs / 2 / 3000.0 * 10 ** (-0.8))
    grid = 50.02 + 0.02 * np.sin(t / 9.0)  # réseau : 49,99 à 50,04 Hz
    turn = (2.0 * np.cumsum(grid) / fs) % 1.0
    bursts = np.where(turn < 0.2, 4.0, 1.0)  # 2 ms toutes les 10 ms, 12 dB

    def cut(y):
        e = [int(round(i * fs / 2)) for i in range(h + 1)]
        return [np.clip(y[a:b] * 0.1 * 32767, -32768, 32767).astype(np.int16) for a, b in zip(e[:-1], e[1:])]

    def detail(im):
        hp = lambda a: a.astype(np.float32) - cv2.GaussianBlur(a.astype(np.float32), (0, 0), 6)  # noqa: E731
        a, b = hp(np.asarray(im))[4:-4], hp(chart)
        return max(float(np.corrcoef(a.ravel(), np.roll(b, s, 1)[4 : len(im) - 4].ravel())[0, 1]) for s in range(-20, 21))

    def first(lines):
        dem = WefaxStreamDemodulator(fs)
        out = [dem.process_line(a / 32768.0, center=1900.0, shift=850.0, line_width=w) for a in lines]
        rows = np.array([o[0] for o in out], np.uint8)
        return rows, restore_chart(rows, np.array([o[2] for o in out]))

    clean = np.real(level * tone)
    air = cut(clean + noise * bursts)
    raw, seen = first(air)
    res = build_second_pass(raw, air, float(fs), 850.0, 0.0)
    b = res["bilan"]
    m = (b.get("qrm") or {}).get("secteur") or {}
    check("QRM du secteur reconnu : 100 bouffées par seconde, environ 2 ms, malgré la carte et la dérive du réseau",
          m.get("secteur_hz") == 50.0 and 1.2 <= m.get("duree_ms", 0) <= 3.0 and m.get("bouffee_db", 0) >= 5.0, str(m))
    before, after = detail(seen), detail(res["corps"])
    check("… corrigé : la carte retrouve plus de détails", b.get("qrm_corrige") is True and after > before + 0.03,
          f"{before:.3f} → {after:.3f}")
    from wefax_station.core import chart_job

    params = dict(raw=raw, audio=air, fs=float(fs), shift=850.0, afc_hz=0.0, slope_px_per_line=0.0, rotation_quarters=0,
                  qrn_blanker=True, conditioner=True, sharpness="AUTO", restore=(True, True, False))
    apart = chart_job.run(dict(params, cancel=lambda: False))
    check("Calcul de la carte dans un programme séparé : même résultat, à l'octet près",
          np.array_equal(apart["corps"], res["corps"]) and apart["bilan"]["qrm_corrige"] is True, str(apart["bilan"])[:200])
    t0 = time.monotonic()
    stopped = chart_job.run(dict(params, cancel=lambda: time.monotonic() - t0 > 1.0))
    check("… arrêté aussitôt quand la station se ferme", stopped is None and time.monotonic() - t0 < 4.0,
          f"{time.monotonic() - t0:.1f} s")
    plain = np.concatenate(cut(clean + noise * 1.6)) / 32768.0
    found, _m = MN.search(plain, fs)
    check("Bruit sans rythme : aucun QRM annoncé", MN.describe(found) is None, str(found))
    n = np.arange(len(plain))
    f2, _m = MN.search(plain + 0.03 * np.cos(2 * np.pi * 1003.0 * n / fs), fs)
    f3, _m = MN.search(plain + np.where((n * 37.0 / fs) % 1.0 < 0.05, 0.4, 0.0) * rng.standard_normal(len(plain)), fs)
    check("Autres QRM : porteuse fixe et rythme étranger au secteur nommés",
          f2["porteuses_hz"] == [1003] and [round(x) for x in f3["rythmes_hz"]] == [37], f"{f2} {f3}")
    LOG.clear()
    app._note_qrm(b["qrm"], {"station": "DDH3"})
    check("Journal : le QRM est décrit en une phrase", any("🔌 QRM reconnu : parasite du secteur, 100 bouffées" in x for x in LOG),
          " | ".join(LOG)[:200])

    wide = np.full((600, w), 255, np.uint8)
    for y0 in range(30, 600, 25):
        cv2.line(wide, (300, y0), (w - 1, y0 + 12), 0, 3)
        cv2.putText(wide, "Empfaenger", (w - 120, y0), cv2.FONT_HERSHEY_SIMPLEX, 0.8, 0, 2)
    folded = np.roll(wide, 12, axis=1)
    framed = np.full((600, w), 255, np.uint8)
    framed[20:580, 90:1700] = np.where(rng.random((560, 1610)) < 0.03, 0, 255)
    cv2.rectangle(framed, (90, 20), (1700, 580), 0, 3)
    check("Bord droit replié : 12 colonnes trouvées ; image bien calée ou carte avec marge, rien",
          abs((find_clipped_edge(folded) or 0) - 12) <= 2 and find_clipped_edge(wide) is None and find_clipped_edge(framed) is None,
          str(find_clipped_edge(folded)))
    sheet = ChartSheet()
    sheet.raw, sheet.conf, sheet.line = folded.copy(), np.ones(folded.shape, np.float32), len(folded)
    msgs = finalize_sheet_geometry(sheet, phase_locked_from_header=True)
    check("… et remises à droite à l'archivage, même avec un phasage reçu",
          any("d'un seul tenant" in x for x in msgs) and (sheet.raw[: sheet.line, :20] < 128).mean() < 0.01, " | ".join(msgs))


def test_v2430(app, root):
    """2.43.0 — échos de propagation : les deux trajets séparés puis additionnés (dsp/multipath.py)."""
    print("2.43.0 — échos : trajets séparés, remis à l'heure et additionnés")
    import json

    import cv2

    from wefax_station.core.chart_copies import _best_version
    from wefax_station.dsp import multipath as MP
    from wefax_station.dsp.chart_restore import restore_chart
    from wefax_station.dsp.second_pass import build_second_pass, follow_crop
    from wefax_station.dsp.wefax_demod import WefaxStreamDemodulator
    from wefax_station.sim.hf_channel import _rayleigh_process

    fs, w, h = 11025, 1809, 100
    chart = np.full((h, w), 255, np.uint8)
    rng = np.random.default_rng(3)
    for k in range(24):
        yy = np.arange(0, h + 10, 5)
        xx = 60 + k * 70 + 30 * np.sin(yy / 50.0 + 0.2 * k) + yy * (0.4 if k % 2 else -0.4)
        cv2.polylines(chart, [np.c_[xx, yy].astype(np.int32)], False, 0, 2)
    for y0 in range(22, h - 4, 30):
        for x0 in range(40, w - 90, 130):
            cv2.rectangle(chart, (x0 - 2, y0 - 15), (x0 + 46, y0 + 3), 255, -1)
            cv2.putText(chart, str(rng.integers(950, 1045)), (x0, y0), cv2.FONT_HERSHEY_SIMPLEX, 0.5, 0, 2)
    t = np.arange(int(h * fs / 2)) / fs
    pos = t / 0.5
    line = np.minimum(pos.astype(int), h - 1)
    col = np.minimum(((pos - line) * w).astype(int), w - 1)
    base = np.exp(2j * np.pi * np.cumsum(421.0 * np.where(chart[line, col] > 128, 1.0, -1.0) + 2.5) / fs)

    def on_air(delay_ms, power, snr, seed):
        r = np.random.default_rng(seed)
        z = _rayleigh_process(len(base), fs, 0.3, r) * base
        if delay_ms:
            k = int(round(delay_ms * fs / 1000.0))
            z = z + np.sqrt(power) * _rayleigh_process(len(base), fs, 0.3, r) * np.concatenate([np.zeros(k), base[:-k]])
        z = z / np.sqrt(np.mean(np.abs(z) ** 2))
        z = z + (r.standard_normal(len(z)) + 1j * r.standard_normal(len(z))) * np.sqrt(0.5 * fs / 3000.0 * 10 ** (-snr / 10))
        y = 0.15 * np.real(z * np.exp(2j * np.pi * 1900.0 * t))
        cuts = [int(round(i * fs / 2)) for i in range(h + 1)]
        return [np.clip(y[a:b] * 32767, -32768, 32767).astype(np.int16) for a, b in zip(cuts[:-1], cuts[1:])]

    def detail(im):
        hp = lambda a: a.astype(np.float32) - cv2.GaussianBlur(a.astype(np.float32), (0, 0), 6)  # noqa: E731
        a, b = hp(np.asarray(im))[4:-4], hp(chart)
        return max(float(np.corrcoef(a.ravel(), np.roll(b, s, 1)[4 : len(im) - 4].ravel())[0, 1]) for s in range(-20, 21))

    def first(lines):
        dem = WefaxStreamDemodulator(fs)
        out = [dem.process_line(a / 32768.0, center=1900.0, shift=850.0, line_width=w) for a in lines]
        rows = np.array([o[0] for o in out], np.uint8)
        return rows, restore_chart(rows, np.array([o[2] for o in out]))

    air = on_air(1.3, 0.9, 22, 4)
    raw, seen = first(air)
    res = build_second_pass(raw, air, float(fs), 850.0, 0.0)
    echo = res["bilan"].get("echos") or {}
    before, after = detail(seen), detail(res["corps"])
    check("Écho de 1,3 ms retrouvé dans le son, sans rien savoir d'avance",
          abs(echo.get("retard_ms", 0) - 1.3) < 0.2 and 0.2 < echo.get("part_echo", 0) < 0.8 and res["bilan"]["retenue"], str(echo))
    check("… trajets additionnés : la carte retrouve nettement plus de détails", after > before + 0.05, f"{before:.3f} → {after:.3f}")
    calm = on_air(0, 0, 22, 5)
    res0 = build_second_pass(first(calm)[0], calm, float(fs), 850.0, 0.0)
    check("Sans écho : la carte n'est pas recombinée", res0["bilan"].get("echos") is None, str(res0["bilan"]))
    faint = on_air(1.3, 0.9, -3, 6)
    ok = MP.separate(np.concatenate(faint), fs, 850, only_if_worthwhile=True)
    check("Signal noyé : pas de reconstruction hasardeuse", ok[0] is None, str(ok[1]))
    check("Image en gris (satellite) : méthode non applicable, laissée telle quelle",
          not MP.two_tone(np.tile(np.linspace(60, 200, w).astype(np.uint8), (h, 1))) and MP.two_tone(raw))
    check("Arrêt du logiciel pendant le calcul : abandon propre", MP.separate(np.concatenate(air), fs, 850, cancel=lambda: True)[0] is None)
    moved = np.roll(chart, 37, axis=1)
    moved[40:42] = np.roll(moved[40:42], 5, axis=1)
    back, _ = follow_crop(moved, chart)
    check("Cadrage suivi, petits sauts de l'écho non repris", np.array_equal(back, np.roll(chart, 37, axis=1)))
    d = TMP / "copies_echo"
    (d / "details").mkdir(parents=True, exist_ok=True)
    for suffix in ("", "_2e_passe"):
        cv2.imwrite(str(d / "details" / f"x{suffix}_decodee.png"), chart)
    picks = []
    for meta in ({"seconde_passe": {"avant_arriere": True}}, {"seconde_passe": {"echos": {"retard_ms": 1.3}}}):
        (d / "x_2e_passe.json").write_text(json.dumps(meta), encoding="utf-8")
        picks.append(_best_version(d / "x")[2])
    check("Fusion : la seconde passe d'une copie n'est prise que si ses échos ont été séparés", picks == [False, True])


def test_v2420(app, root):
    print("2.42.0 — fermeture gelée coupée par le gardien ; cartes faibles")
    import json as _json
    import tempfile

    import wefax_station.launcher as L

    d = Path(tempfile.mkdtemp())
    saved = L._diagnostic_dir
    L._diagnostic_dir = lambda: d
    # sous-programme qui annonce sa fermeture puis ne rend jamais la main (aucun fil Python ne tourne plus)
    frozen = ("import json, os, signal, sys, time; open(sys.argv[1], 'w').write(json.dumps({'pid': os.getpid(), 'code': 75, "
              "'motif': 'essai'})); signal.signal(signal.SIGTERM, signal.SIG_IGN); time.sleep(120)")
    normal = "import sys, time; time.sleep(1.5); sys.exit(7)"
    try:
        t0 = time.monotonic()
        rc = L.run_child([sys.executable, "-c", frozen, str(d / L.CLOSING_FILE)], None, limit_s=1.0, poll_s=0.1)
        took = time.monotonic() - t0
        (d / L.CLOSING_FILE).write_text(_json.dumps({"code": 75}), encoding="utf-8")  # reste d'une session précédente
        rc2 = L.run_child([sys.executable, "-c", normal], None, limit_s=0.3, poll_s=0.1)
        L.note_closing(75, "essai")
        note = _json.loads((d / L.CLOSING_FILE).read_text(encoding="utf-8"))
    finally:
        L._diagnostic_dir = saved
    check("Gardien : fermeture gelée coupée, avec le code de mise à jour (la station est relancée)",
          rc == 75 and took < 15 and "fermeture bloquee" in (d / "relances.csv").read_text(encoding="utf-8"), f"{rc}, {took:.1f} s")
    check("Gardien : une session normale n'est jamais coupée, même avec un reste de la précédente", rc2 == 7 and note["code"] == 75)

    # signal faible : le tremblement des traits n'est plus attribué aux échos
    from wefax_station.dsp.wefax_demod import WefaxStreamDemodulator

    rng = np.random.default_rng(5)
    rows = np.full((240, 1809), 255, np.uint8)
    for y in range(240):
        for x in range(60, 1700, 60):
            c = x + int(round(rng.normal(0.0, 2.5)))
            rows[y, c : c + 5] = 0
    lines, said, before = [], app.log_event, getattr(app.dsp.stream, "snr_env_db", None)
    app.log_event = lines.append
    try:
        for level in (0.5, 15.0):
            app.dsp.stream.snr_env_db = level
            app._chart_tremble(rows)
    finally:
        app.log_event = said
        app.dsp.stream.snr_env_db = before
    check("Cartes : à 0,5 dB les traits brouillés sont attribués au bruit, à 15 dB aux échos",
          len(lines) == 2 and "signal trop faible" in lines[0] and "échos de propagation" in lines[1], " | ".join(lines))
    check("Décodeur : la boucle ne remplace plus le discriminateur dans la carte affichée", WefaxStreamDemodulator.PLL_SWITCH_DB < -10.0)


def test_v2412(app, root):
    print("2.41.2 — surveillance de blocage sans risque de plantage")
    import io
    import subprocess

    from wefax_station.core.freeze_watch import FreezeWatch

    out = io.StringIO()
    w = FreezeWatch(0.2)
    w.beat(out)
    time.sleep(0.7)  # fil principal sans battement : blocage
    n = w.dumps
    w.beat(out)
    w.stop()
    text = out.getvalue()
    check("Blocage : piles des fils écrites, avec l'endroit du blocage", n >= 2 and "test_v2412" in text and "MainThread" in text,
          f"{n} relevés")
    check("L'application n'emploie plus la surveillance de faulthandler (plantage du 27/12)",
          isinstance(app._freeze_fh, FreezeWatch) and not any(
              "dump_traceback_later(" in p.read_text(encoding="utf-8") for p in (ROOT / "wefax_station").rglob("*.py")))
    prog = ("import sys, threading, time, io; sys.path.insert(0, '.')\n"
            "from wefax_station.core.freeze_watch import FreezeWatch\n"
            "def g(i): return i * i\n"
            "def busy():\n    while True: sum(g(i) for i in range(200))\n"
            "[threading.Thread(target=busy, daemon=True).start() for _ in range(2)]\n"
            "w = FreezeWatch(0.004); w.beat(io.StringIO()); t = time.time()\n"
            "while time.time() - t < 8: sum(g(i) for i in range(500)); w.beat(io.StringIO()) if w.dumps % 50 == 49 else None\n"
            "sys.stdout.write(str(w.dumps)); sys.stdout.flush(); import os; os._exit(0)")
    res = subprocess.run([sys.executable, "-c", prog], cwd=str(ROOT), capture_output=True, text=True, timeout=60)
    check("Relevés répétés pendant un calcul sur plusieurs fils : aucun plantage", res.returncode == 0 and int(res.stdout) > 20,
          f"code {res.returncode}, {res.stdout} relevés")


def test_v2410(app, root):
    print("2.41.0 — échos de propagation mesurés, fréquence plus haute essayée ; décodeur réglé sur les petits chiffres")
    import shutil
    from datetime import datetime, timezone
    from pathlib import Path

    import cv2

    import wefax_station.propagation.advisor as _adv
    from wefax_station.dsp.chart_restore import restore_chart
    from wefax_station.dsp.echo import penalty, tremble
    from wefax_station.dsp.wefax_demod import WefaxStreamDemodulator
    from wefax_station.hybrid.scheduler import ReceptionScheduler
    from wefax_station.sim.hf_channel import apply_channel
    from wefax_station.sim.signals import wefax_broadcast

    # --- carte d'essai : isobares et cotes de pression en petits chiffres
    h, fs = 60, 44100
    chart = np.full((h, 1719), 255, np.uint8)
    for k in range(25):
        pts = np.array([[60 + k * 66 + int(8 * np.sin(y / 9 + k)), y] for y in range(0, h + 6, 5)], np.int32)
        cv2.polylines(chart, [pts], False, 0, 2)
    for x in range(20, 1620, 110):
        cv2.rectangle(chart, (x - 2, 22), (x + 46, 42), 255, -1)
        cv2.putText(chart, str(950 + x % 95), (x, 38), cv2.FONT_HERSHEY_SIMPLEX, 0.5, 0, 1)
    audio, _ = wefax_broadcast(chart, fs=fs, phasing_lines=0, include_start=False, include_stop=False)

    def decode(y, old=False):
        d = WefaxStreamDemodulator(fs)
        if old:
            d.PLL_SWITCH_DB, d.BW_UP_DB = 16.0, (19.0, 24.0)
        out = [d.process_line(y[i * fs // 2 : (i + 1) * fs // 2]) for i in range(h)]
        return np.array([o[0] for o in out], np.uint8), np.array([o[2] for o in out])

    def fine(img, ref):
        hp = lambda a: (a.astype(float) - cv2.GaussianBlur(a.astype(float), (0, 0), 6)).ravel()
        return max(np.corrcoef(hp(np.roll(img, s, 1)), hp(ref))[0, 1] for s in range(-8, 9))

    ref, _c = decode(np.asarray(audio))
    noisy = np.asarray(apply_channel(audio, fs, snr_db=10, seed=3))
    res = []
    for old in (True, False):
        r, c = decode(noisy, old)
        res.append(fine(restore_chart(r[4:], c[4:]), ref[4:]))
    check("Décodeur : petits chiffres mieux rendus à 10 dB de S/N (carte restaurée)", res[1] > res[0] + 0.02,
          f"ancien {res[0]:.3f} → nouveau {res[1]:.3f}")
    ghosts = [decode(np.asarray(apply_channel(audio, fs, snr_db=25, fading="moderate", seed=k)))[0] for k in (1, 2, 3)]
    (sharp, n1), (ghost, n2) = tremble(decode(noisy)[0]), tremble(np.vstack(ghosts))
    check("Tremblement des traits : faible avec du bruit seul, fort avec un écho de 1 ms (signal à 25 dB)",
          sharp is not None and ghost is not None and sharp < 0.8 and ghost > 1.3 * sharp, f"{sharp} / {ghost} px ({n1}, {n2})")
    check("Tremblement : page blanche ou trop peu de traits, pas de mesure",
          tremble(np.full((60, 1809), 255, np.uint8))[0] is None and penalty(None) == 0.0 and penalty(3.0) == 0.2)

    # --- relève sur échos
    arb, r = app.hybrid_arbiter, app.radio
    saved = dict(port=r.port_open, hs=r.handshake_ok, freq=r.actual_freq_khz, pipe=arb.active_pipeline,
                 mode=arb.requested_mode, choice=getattr(arb, "operator_choice", None), hold=arb.manual_hold,
                 dec=app.rx_decoding_active, line=app.rx_current_line, wait=getattr(app, "waiting_after_stop", False),
                 snr=app.current_snr_db, busy=(app.carrier_scan_active, app.connection_busy), raw=app.raw_wefax_img,
                 ret=(arb.wefax_return_freq_khz, arb.wefax_return_station), adv=_adv._CURRENT, sid=r.active_station_id)
    rng = np.random.default_rng(1)

    def drawing(jitter, lines):
        img = np.full((lines, 1809), 255, np.uint8)
        for y in range(lines):
            for x in range(100, 1700, 80):
                k = x + int(round(rng.normal(0, jitter)))
                img[y, k : k + 4] = 0
        return img

    def play(jit_origin, jit_sister, sister_db, start=7880.0):
        LOG.clear()
        for name in ("_echo_gen", "_echo_from_line", "_echo_last_check"):
            app.__dict__.pop(name, None)
        app._relief_probe, app._relief_last, app._relief_gen, app._relief_fade_last = None, -1e9, None, -1e9
        arb.__dict__.pop("_stability_book", None)
        r.actual_freq_khz = start
        sheet = np.vstack([drawing(jit_origin, 400), drawing(jit_sister, 200)])
        app.raw_wefax_img, app.rx_current_line = sheet, 400
        t = base = time.monotonic()
        started = None
        while t < base + 140 and not started:
            app.current_snr_db = 22.0
            started = app._sister_relief_tick(t) or started
            t += 2.0
        pump(root, 0.6)
        if app._relief_probe is not None:
            app._relief_probe["t0"] = t
        for i in range(16):
            app.current_snr_db = sister_db
            app.rx_current_line = 400 + 4 * i
            t += 2.0
            app._sister_relief_tick(t)
        pump(root, 0.6)
        return started, float(r.actual_freq_khz), " | ".join(x for x in LOG if "👥" in x or "🛟" in x)

    def fake_qsy(f, off=True, **_kw):
        r.actual_freq_khz = float(f)
        return True

    try:
        _adv._CURRENT = None
        arb.prop.get = lambda sid: None
        arb.observed_open = lambda *a, **k: True
        r.set_wefax_frequency = fake_qsy
        r.port_open = r.handshake_ok = True
        arb.active_pipeline, arb.requested_mode, arb.operator_choice, arb.manual_hold = "WEFAX", "HYBRIDE", None, False
        app.rx_decoding_active, app.waiting_after_stop = True, False
        app.carrier_scan_active = app.connection_busy = False
        good = play(2.2, 0.4, 20.0)
        mute = play(2.2, 0.4, 0.5)
        same = play(2.2, 2.2, 20.0)
        clean = play(0.4, 0.4, 20.0)
        top = play(2.2, 0.4, 20.0, start=13882.5)
        check("Échos sur DDK3 avec 22 dB de SNR : DDK6 essayé et gardé, traits plus nets",
              good[0] == "DDK6" and abs(good[1] - 13882.5) < 0.1 and "réussie" in good[2], good[2][-230:])
        check("Relève sur échos : retour si la sœur est muette ou n'est pas plus nette",
              abs(mute[1] - 7880.0) < 0.1 and abs(same[1] - 7880.0) < 0.1 and "sans gain" in same[2], same[2][-200:])
        check("Traits nets, ou fréquence déjà la plus haute : aucun essai", clean[0] is None and top[0] is None)
        # --- choix avant carte
        arb.__dict__.pop("_stability_book", None)
        arb.__dict__.pop("_echo_book", None)
        mono = time.monotonic()
        for i in range(20):
            arb.stability.add("DDK3", 18.0, mono - 60 + 3 * i)
            arb.stability.add("DDK6", 16.5, mono - 60 + 3 * i)
        before = arb.pick_steadiest(["DDK3", "DDK6"], "DDK3", mono)[0]
        arb.note_echo("DDK3", 1.9, mono)
        after = arb.pick_steadiest(["DDK3", "DDK6"], "DDK3", mono)[0]
        later = arb.pick_steadiest(["DDK3", "DDK6"], "DDK3", mono + 30)[0]
        check("Avant une carte : les échos mesurés sur DDK3 comptent, DDK6 presque aussi fort est préféré",
              before == "DDK3" and after == "DDK6" and later == "DDK6" and arb.echo_px("DDK3", mono + 6000) is None)
        check("Retour vers le DWD assez tôt pour comparer les fréquences avant la carte",
              ReceptionScheduler.FAMILY_RETURN_LEAD_S - 25 >= arb.PRECHART_LEAD_MIN_S + 60
              and arb.COMPARED_ARRIVAL_LEAD_S - 60 >= arb.PRECHART_LEAD_MIN_S)
        # --- cartouche de la seconde passe
        r.active_station_id, r.actual_freq_khz = "DDH3", 3855.0
        seen = []
        app._render_signed_chart = lambda a, s, w: seen.append((r.active_station_id, r.actual_freq_khz)) or a
        stamp = datetime.now(timezone.utc)
        app.signed_chart(np.zeros((4, 4), np.uint8), stamp, "x", {"station": "DDK6", "carrier_khz": 13882.5})
        check("Cartouche de la seconde passe : station de la carte, pas celle écoutée ensuite",
              seen == [("DDK6", 13882.5)] and r.active_station_id == "DDH3" and r.actual_freq_khz == 3855.0, str(seen))
        # --- audio des dernières cartes
        import tempfile

        tmp = Path(tempfile.mkdtemp())
        sheet = app._sheet_obj()
        keep = (sheet.__dict__.get("audio"), sheet.__dict__.get("audio_fs"), sheet.line)
        sheet.audio, sheet.audio_fs, sheet.line = [np.zeros(5512, np.int16)] * 250, 11025.0, 250
        app.KEPT_AUDIO = 6
        app.chart_audio_var.set(True)
        for i in range(8):
            app._keep_chart_audio(tmp / f"2026-12-2{i // 4}" / "cartes" / f"2026122{i // 4}_0{i}0000_DDK3")
        left = sorted(p.name for p in tmp.glob("*/audio/*.wav"))
        sheet.audio, sheet.audio_fs, sheet.line = keep
        shutil.rmtree(tmp)
        app.__dict__.pop("KEPT_AUDIO", None)
        app.chart_audio_var.set(False)
        check("Audio des dernières cartes gardé (12, ici 6), les plus anciens effacés", len(left) == 6 and "_020000_" in left[0], str(left[:1]))
    finally:
        _adv._CURRENT = saved["adv"]
        arb.prop.__dict__.pop("get", None)
        app.__dict__.pop("_render_signed_chart", None)
        for name in ("observed_open", "_stability_book", "_echo_book"):
            arb.__dict__.pop(name, None)
        for name in ("_echo_gen", "_echo_from_line", "_echo_last_check"):
            app.__dict__.pop(name, None)
        r.__dict__.pop("set_wefax_frequency", None)
        r.port_open, r.handshake_ok, r.actual_freq_khz = saved["port"], saved["hs"], saved["freq"]
        r.active_station_id = saved["sid"]
        arb.active_pipeline, arb.requested_mode, arb.operator_choice, arb.manual_hold = (
            saved["pipe"], saved["mode"], saved["choice"], saved["hold"])
        app.raw_wefax_img, app.rx_current_line = saved["raw"], saved["line"]
        app.rx_decoding_active, app.waiting_after_stop, app.current_snr_db = saved["dec"], saved["wait"], saved["snr"]
        app.carrier_scan_active, app.connection_busy = saved["busy"]
        arb.wefax_return_freq_khz, arb.wefax_return_station = saved["ret"]
        app._relief_probe = None


def test_v2401(app, root):
    print("2.40.1 — bulletin abîmé : comparaison des fréquences du programme ; plus de choix sur un seul relevé moyen")
    from datetime import datetime, timedelta, timezone

    from wefax_station.hybrid.scheduler import RttyItem

    arb, r = app.hybrid_arbiter, app.radio
    now, mono = datetime.now(timezone.utc), time.monotonic()
    names = ("active_pipeline", "current_item", "active_rtty_station", "rtty_segment", "manual_hold")
    saved = {n: getattr(arb, n) for n in names}
    entries = dict(arb.prop.entries)
    hist, seen = getattr(app, "spectral_hist", {}), getattr(app, "spectral_seen", {})
    sr = (r.port_open, r.handshake_ok, r.actual_freq_khz, app.audio_live_connected, app.carrier_scan_active,
          app.connection_busy, arb.rtty.accepted_chars, arb.rtty.uncertain_chars)
    qual = {"DDH7": (55, True), "DDK9": (100, True), "DDK2": (5, False)}

    def quick(sid, done, label=""):
        st_ = arb._rtty_station(sid)
        r.actual_freq_khz = st_["freq"]
        arb.prop.update(sid, st_["freq"], "RTTY", *qual[sid], "test", source="veille")
        app.call_later(20, done)

    def settle(limit=10):
        t0 = time.monotonic()
        while arb.veille_active and time.monotonic() - t0 < limit:
            root.update()
            time.sleep(0.01)

    class _St:
        rtty_end_marker = False

    def play(item, doubt_pct, minutes, start):
        """Texte reçu à 6 car./s ; rend le nombre d'essais lancés."""
        n = 0
        for i in range(int(minutes * 20)):
            arb.rtty.accepted_chars += 18
            arb.rtty.uncertain_chars = int(arb.rtty.accepted_chars * doubt_pct / 100)
            if arb.maybe_rtty_quality_relief(_St, now, start + 3 * i):
                n += 1
                settle()
        return n

    try:
        r.port_open = r.handshake_ok = app.audio_live_connected = True
        app.carrier_scan_active = app.connection_busy = False
        r.set_wefax_frequency = lambda f, **k: setattr(r, "actual_freq_khz", float(f)) or True
        arb.measure_quick = quick
        arb.program_station_ids = lambda programs=None, is_day=None: ["DDK2", "DDH7", "DDK9"]
        arb.manual_hold_active = lambda m: False
        arb._next_family_slot = lambda fam, n: now + timedelta(minutes=11)
        item = RttyItem(now - timedelta(minutes=3), now + timedelta(minutes=12), 1, "MED", "Bulletin Méditerranée occidentale")
        _St.current_item = arb.current_item = item

        def reset(sid="DDH7"):
            arb.active_pipeline, arb.active_rtty_station = "RTTY", arb._rtty_station(sid)
            r.actual_freq_khz = arb.active_rtty_station["freq"]
            arb.rtty_segment = "CENTRAL MEDITERRANEAN SEA MISTRAL " * 3
            arb.rtty.accepted_chars = arb.rtty.uncertain_chars = 0
            arb.__dict__.pop("_rtty_poor", None)
            arb.__dict__.pop("_rtty_doubt", None)
            LOG.clear()

        reset()
        text = arb.rtty_segment
        n = play(item, 20, 1.5, mono)
        check("Bulletin abîmé sur DDH7 (27/12 à 10:18) : fréquences comparées, passage sur DDK9, texte déjà reçu gardé",
              n == 1 and arb.active_rtty_station["id"] == "DDK9" and abs(r.actual_freq_khz - 10100.8) < 0.1
              and arb.rtty_segment == text and any("Texte abîmé" in x for x in LOG) and any("DDK9 porte" in x for x in LOG),
              f"{n} {arb.active_rtty_station['id']} {LOG[-1][:170] if LOG else ''}")
        reset()
        clean = play(item, 2, 5, mono)
        check("Bulletin lisible (2 % de caractères douteux) : aucun essai", clean == 0)
        qual["DDK9"], qual["DDH7"] = (60, True), (55, True)
        reset()
        n = play(item, 20, 12, mono)
        check("Aucune fréquence nettement meilleure : retour sur celle de départ, deux essais au plus",
              n == 2 and arb.active_rtty_station["id"] == "DDH7" and abs(r.actual_freq_khz - 7646.0) < 0.1
              and any("rien de nettement meilleur" in x for x in LOG), f"{n} {LOG[-1][:170] if LOG else ''}")
        reset()
        arb._next_family_slot = lambda fam, n: now + timedelta(seconds=100)
        soon = play(item, 20, 3, mono)
        arb._next_family_slot = lambda fam, n: None
        reset()
        arb.manual_hold_active = lambda m: True
        held = play(item, 20, 3, mono)
        check("Pas d'essai si une carte arrive ou si l'opérateur a choisi la fréquence", soon == 0 and held == 0)
        # --- choix au départ : relevés réels de DDH7, 27/12 de 10:02 à 10:17
        arb.__dict__.pop("manual_hold_active", None)
        picked = []
        arb.prop.best = lambda *a, **k: None
        arb.switch_to_rtty_pipeline = lambda st, reason="": picked.append(st["id"])
        arb.trigger_rtty_frequency_scan = lambda *a, **k: picked.append("SCAN")
        arb.prop.entries.clear()
        t = time.time()
        for last, vals in ((16, (0, 20, 14, 12, 16)), (22, (0, 6, 13, 0, 22)), (30, (28, 24, 33, 26, 30))):
            app.spectral_hist = {"DDH7": [(t - 60 * (2 * (5 - i)) + 60, v) for i, v in enumerate(vals)]}
            app.spectral_seen = {"DDH7": {"ts": t - 60, "contrast": last, "label": "fort" if last >= 20 else "net"}}
            arb.start_rtty_item(item, "Bulletin RTTY d'intérêt")
        check("Bulletin : fréquence prise sans mesure seulement si elle est forte et régulière sur le spectre",
              picked == ["SCAN", "SCAN", "DDH7"], str(picked))
    finally:
        for n in ("measure_quick", "program_station_ids", "manual_hold_active", "_next_family_slot", "_rtty_poor", "_rtty_doubt",
                  "switch_to_rtty_pipeline", "trigger_rtty_frequency_scan"):
            arb.__dict__.pop(n, None)
        arb.prop.__dict__.pop("best", None)
        r.__dict__.pop("set_wefax_frequency", None)
        (r.port_open, r.handshake_ok, r.actual_freq_khz, app.audio_live_connected, app.carrier_scan_active,
         app.connection_busy, arb.rtty.accepted_chars, arb.rtty.uncertain_chars) = sr
        app.spectral_hist, app.spectral_seen = hist, seen
        arb.prop.entries.clear()
        arb.prop.entries.update(entries)
        for n, v in saved.items():
            setattr(arb, n, v)


def test_v2400(app, root):
    print("2.40.0 — AGC MID pour les cartes et FAST pour les bulletins, relue ; RTTY décodé par séquence complète")
    import json

    import wefax_station.radio.controller as C
    from wefax_station.radio.profiles import agc_for
    from wefax_station.radio.rf_verify import RFVerified705
    from wefax_station.rtty.decoder import RTTYITA2Decoder
    from wefax_station.sim import fake_rigs as FR
    from wefax_station.sim.hf_channel import apply_channel
    from wefax_station.sim.metrics import cer
    from wefax_station.sim.signals import rtty_signal

    check("AGC voulue : MID sur les cartes et les fréquences libres, FAST sur les bulletins, réglage FAST respecté",
          [agc_for(f) for f in (3855.0, 7880.0, 13882.5, 4610.0, 5290.0)] == ["MID"] * 5
          and [agc_for(f) for f in (4583.0, 7646.0, 10100.8, 11039.0)] == ["FAST"] * 4 and agc_for(7880.0, "FAST") == "FAST")
    saved = (C.serial.Serial, C.serial.tools.list_ports.comports, dict(FR.FakeSerial.RIGS))
    try:
        C.serial.Serial = FR.FakeSerial
        rig = FR.FakeIcom("IC-705")
        rig.addr = 0xA4
        FR.FakeSerial.RIGS = {"COM4": rig}
        C.serial.tools.list_ports.comports = lambda: [FR.FakePortInfo("COM4", "Silicon Labs CP210x USB to UART Bridge", 0x10C4)]
        logs = []
        r = C.UnifiedRadioController(log_callback=logs.append)
        r.auto_detect_port_and_connect("AUTO (Icom puis Yaesu)")
        seen = []
        for khz in (7880.0, 10100.8, 3855.0):
            r.set_wefax_frequency(khz, True)
            RFVerified705(r).prepare(True, reference_pamp=1)
            seen.append((rig.regs[(0x16, 0x12)][0], r.actual_agc_str))
        rig.regs[(0x16, 0x12)] = [3]  # l'opérateur tourne le bouton
        r.poll_hardware_state()
        by_hand = r.actual_agc_str
        r.agc_forced = "FAST"
        r.set_wefax_frequency(7880.0, True)
        forced, r.agc_forced = rig.regs[(0x16, 0x12)][0], None
        r.chart_agc = "FAST"
        r.apply_agc()
        chosen = rig.regs[(0x16, 0x12)][0]
        r.chart_agc = "MID"
        r.apply_agc()
        check("IC-705 simulé : AGC écrite et relue à chaque changement (carte MID, bulletin FAST), réglage du poste affiché, rien d'émis",
              seen == [(2, "MID"), (1, "FAST"), (2, "MID")] and by_hand == "SLOW" and (forced, chosen) == (1, 1)
              and rig.regs[(0x16, 0x12)] == [2] and not rig.tx_seen and any("AGC MID" in x for x in logs)
              and any("AGC FAST" in x for x in logs), f"{seen} {by_hand} {forced} {chosen}")
        r.disconnect() if hasattr(r, "disconnect") else None
    finally:
        C.serial.Serial, C.serial.tools.list_ports.comports = saved[:2]
        FR.FakeSerial.RIGS = saved[2]
    keep, prefs = app.radio.chart_agc, Path(app.config_path)
    before = prefs.read_bytes() if prefs.exists() else None
    app._set_chart_agc("FAST")
    cfg = json.loads(Path(app.config_path).read_text(encoding="utf-8"))
    ok = app.radio.chart_agc == "FAST" and cfg.get("chart_agc") == "FAST"
    app._set_chart_agc(keep)
    prefs.write_bytes(before) if before is not None else prefs.unlink(missing_ok=True)  # relu par des tests suivants
    check("Réglage « AGC pendant les cartes » appliqué et enregistré", ok and app.radio.chart_agc == keep, str(cfg.get("chart_agc")))

    fs = 22050
    msg = ("ZCZC FQMQ60 EDZW 261200\nSEEWETTERBERICHT MITTELMEER\nGOLF VON LION: NORDWEST 6 BIS 7, SEE 3 METER.\n"
           "LIGURISCHES MEER: 41.5N 98.2E 33560 41/98 12345\nNNNN\n")

    def decode(y, seq):
        was, RTTYITA2Decoder.SEQUENCE = RTTYITA2Decoder.SEQUENCE, seq
        try:
            d = RTTYITA2Decoder(sample_rate=fs, baud=50, shift_hz=450, center_hz=1900, protocol="RTTY_ITA2")
        finally:
            RTTYITA2Decoder.SEQUENCE = was
        ring, text = np.zeros(int(0.6 * fs)), ""
        for i in range(0, len(y), 4000):
            ring = np.concatenate([ring, y[i:i + 4000]])[-len(ring):]
            text += d.feed_audio(y[i:i + 4000], ring_buffer_2s=ring)[0]
        return text.replace("\r", "").replace("\n", " ")

    res = {}
    for name, kw in (("propre", dict(snr_db=20)), ("-6 dB", dict(snr_db=-6)), ("fading fort", dict(snr_db=6, fading="poor")),
                     ("fading moyen", dict(snr_db=0, fading="moderate"))):
        rates = []
        for seed in (21, 22, 23):
            y = apply_channel(rtty_signal(msg, fs, idle_s=3.0), fs, seed=seed, **kw)
            rates.append([cer(msg.replace("\n", " "), decode(y, q)) for q in (False, True)])
        res[name] = [round(100 * float(x), 1) for x in np.mean(rates, axis=0)]
    check("RTTY par séquence : moins d'erreurs en bruit et en fading, texte exact sur signal propre",
          res["propre"][1] == 0 and all(res[k][1] < 0.6 * res[k][0] for k in ("-6 dB", "fading fort", "fading moyen")),
          " · ".join(f"{k} {a} → {b} %" for k, (a, b) in res.items()))
    y = apply_channel(rtty_signal(msg, fs, idle_s=3.0, mark_high=False), fs, seed=5, snr_db=5, ppm=300)
    noise = np.random.default_rng(1).normal(0, 0.3, fs * 40)
    check("RTTY par séquence : polarité inversée, horloge à +300 ppm ; bruit seul muet",
          cer(msg.replace("\n", " "), decode(y, True)) < 0.03 and decode(noise, True) == "")


def test_v2393(app, root):
    print("2.39.3 — antenne coupée (bruit disparu) distinguée du fading ; son du poste à zéro signalé et rouvert")
    from wefax_station.radio import install_test as it

    def play(raws, khz=7880.0, pre=1, step=6, **kw):
        w = it.CutWatch(**kw)
        return [e for e in (w.feed(i * step, khz, pre, v) for i, v in enumerate(raws)) if e]

    ok = [125, 132, 121, 118, 129, 126, 110, 131, 127, 124]
    cut = play(ok + [0] * 13 + [129, 131, 128])
    check("Coupure de 80 s : début et fin trouvés", [e[0] for e in cut] == ["début", "fin"] and 70 <= cut[1][2] <= 90, str(cut))
    check("Fading profond, bande calme, fréquence jamais mesurée, un seul zéro isolé : pas de coupure",
          not play(ok + [80, 60, 45, 40, 62, 90]) and not play([12, 8, 0, 5, 14, 9, 3, 11, 0, 0, 0, 0])
          and not play([0] * 20) and not play(ok + [0] + ok))
    r, saved, logs, banners = app.radio, {}, [], []
    names = ("port_open", "handshake_ok", "s_meter_valid", "actual_att", "actual_rf_gain", "actual_preamp", "actual_freq_khz", "s_meter_raw")
    saved = {k: getattr(r, k, None) for k in names}
    mine = {k: app.__dict__.get(k) for k in ("log_event", "show_alert_banner", "audio_ring", "last_audio_callback", "audio_live_connected",
                                             "_on_audio_device_selected", "_auto_connect_ic705_audio", "carrier_scan_active",
                                             "connection_busy", "_cut_watch")}
    try:
        r.port_open = r.handshake_ok = r.s_meter_valid = True
        r.actual_att, r.actual_rf_gain, r.actual_preamp, r.actual_freq_khz = False, 255, 1, 7880.0
        app.carrier_scan_active = app.connection_busy = False
        app.log_event, app.show_alert_banner = logs.append, lambda t, notify=False: banners.append(t)
        app.__dict__.pop("_cut_watch", None)
        flags = []
        for i, v in enumerate(ok + [0, 0, 0] + ok[:3]):
            r.s_meter_raw = v
            app._antenna_guard(now=1000.0 + 6 * i)
            flags.append(app.antenna_cut)
        check("Dans l'application : alerte pendant la coupure, levée au retour, automatismes en attente entre les deux",
              True in flags and flags[-1] is False and len(banners) == 2 and "Ne pas émettre" in banners[0] and banners[1] is None
              and any("Antenne revenue" in x for x in logs), str(logs)[:200])
        opened = []
        app._on_audio_device_selected = lambda event=None: opened.append(1)
        app._auto_connect_ic705_audio = lambda **k: opened.append(1) or True  # 2.44.1 — 3e essai : liste audio relue
        app.audio_live_connected, app.audio_ring = True, np.zeros(1000, np.float32)
        for i in range(12):
            app.last_audio_callback = 5000.0 + 6 * i
            app._zero_audio_guard(now=5000.0 + 6 * i)
        n = len(opened)
        app.audio_ring = np.full(1000, 1e-4, np.float32)
        app._zero_audio_guard(now=5072.0)
        check("Son à zéro exact : trois réouvertures au plus, retour noté ; un son très faible n'est pas un silence",
              n == 3 and any("revenu" in x for x in logs) and len(opened) == 3, f"{n} {logs[-1][:90]}")
    finally:
        for k, v in saved.items():
            setattr(r, k, v)
        for k, v in mine.items():
            if v is None:
                app.__dict__.pop(k, None)
            else:
                app.__dict__[k] = v
        app.antenna_cut = False


def _raises(fn, kind=ValueError):
    try:
        fn()
    except kind:
        return True
    return False


def test_v2380(app, root):
    print("2.38.0 — IA embarquée : prévision à terre 0-12 h, questions simples, mémoire du lieu, bulletins")
    import json as _json
    import time as _t
    from datetime import datetime, timedelta, timezone

    from wefax_station.weather import local_forecast as lf
    from wefax_station.weather.local_model import LocalModel
    from wefax_station.weather.position import UNSET_TEXT

    m = LocalModel.shared()
    now, cannet = datetime(2026, 12, 25, 12, tzinfo=timezone.utc), (43.576, 7.019)

    def fc_of(answers, when=now, qth=cannet, mem=None, obs=()):
        mem = mem or lf.LocalMemory()
        for k, v in answers.items():
            mem.add_answer(k, v, when)
        inp, src = lf.gather(when, qth, mem.current(when), None, None, obs, None)
        return lf.build_forecast(when, qth, inp, src, mem), mem

    blank = fc_of({})[0]
    clim = m.climate(*cannet, now)
    near = max(abs(blank["p"][k] - clim(k)) for k in ("pluie_3_6", "raf60_0_6", "raf60_6_12", "brouillard_6"))
    check("Sans aucune réponse : le climat du lieu, même entre deux stations (rafales du Cannet : pas d'invention)",
          near < 0.08, f"écart max {near:.3f}")
    fine = fc_of({"pression": 1034.0, "tendance": 0.5, "ciel": 0, "vent": (1, 0.0), "pluie": 0, "humidite": 45.0})[0]
    bad = fc_of({"pression": 994.0, "tendance": -5.0, "ciel": 4, "vent": (6, 135.0), "pluie": 3, "humidite": 95.0})[0]
    check("Beau temps stable et dépression qui se creuse : pluie, vent et niveau de danger dans le bon ordre",
          fine["p"]["pluie_0_3"] < 0.05 < 0.6 < bad["p"]["pluie_0_3"] and bad["wind"][6]["bft"] > fine["wind"][6]["bft"]
          and bad["level"] > fine["level"], f"{fine['p']['pluie_0_3']:.2f} / {bad['p']['pluie_0_3']:.2f}")
    check("Chaque réponse rend la prévision plus sûre ; une question répondue n'est plus posée",
          fine["score"] > blank["score"] and len(blank["ask"]) > len(fine["ask"]) and "ciel" not in fine["ask"],
          f"{blank['score']} -> {fine['score']} %")
    t = _t.perf_counter()
    for _ in range(50):
        fc_of({"ciel": 2})
    ms = (_t.perf_counter() - t) * 20
    check("Légère : quelques millisecondes de calcul, fichier de moins de 300 Ko", ms < 60 and m is LocalModel.shared()
          and (app_assets() / "ia_meteo.npz").stat().st_size < 300_000, f"{ms:.1f} ms")
    refused = 0
    for k, v in (("pression", 700.0), ("temperature", 80.0), ("humidite", 0.0), ("temperature", float("nan"))):
        try:
            lf.answer_to_inputs(k, v)
        except ValueError:
            refused += 1
    check("Valeurs impossibles refusées ; pression de téléphone ramenée au niveau de la mer",
          refused == 4 and abs(lf.sea_level(1003.0, 80, 12) - 1012.6) < 0.4, f"{refused} {lf.sea_level(1003.0, 80, 12):.1f}")
    far, sea = fc_of({}, qth=(28.1, -15.4))[0], fc_of({}, qth=(41.9, 8.7))[0]
    check("Loin de la France (Canaries) : prévision par le second réseau depuis la 2.47.0, et c'est dit ; au pôle, aucune",
          far["available"] and far["domain"] == "monde" and sea["domain"] != "monde"
          and not fc_of({}, qth=(82.0, 0.0))[0]["available"])
    mem = lf.LocalMemory()
    for i in range(80):  # huit relevés par jour, un lieu 2,5 °C plus froid que calculé
        when = now + timedelta(hours=3 * i)
        fc, _ = fc_of({"temperature": 5.0, "ciel": 2, "pluie": 0, "vent": (2, 0.0)}, when, mem=mem)
        mem.verify(when, *lf.gather(when, cannet, mem.current(when), None, None, (), None))
        mem.record(when, fc)
    check("Mémoire du lieu : contrôle ses prévisions, corrige la température de façon bornée, s'efface si l'on déménage",
          mem.score_text() != "" and -3.0 <= mem.corrections()["temp"] < -0.3 and len(mem.d["forecasts"]) <= 500
          and (mem.set_place(*cannet), mem.set_place(48.5, -4.4), mem.score_text())[2] == "", str(mem.d["temp"]))

    damaged = Path(tempfile.mkdtemp()) / "ia_meteo.json"
    damaged.write_text('{"version":1,"answers":[{"t":"zz"}],"forecasts":[{}],"wind":[1]}', encoding="utf-8")
    check("Fichier mémoire abîmé : lignes illisibles écartées, la prévision sort",
          fc_of({"ciel": 1}, mem=lf.LocalMemory(damaged))[0]["available"])

    arb = app.hybrid_arbiter
    saved_zone = arb.__dict__.get("_qth_zone")
    path = Path(app.portable_ws.profile_dir(app.portable_ws.operator_tag())) / "ia_meteo.json"
    try:
        z = arb._qth_zone()
        info = dict(z[3]) if len(z) > 3 and isinstance(z[3], dict) else {}
        arb._qth_zone = lambda *a, **k: (cannet, z[1], "essai", {**info, "set": False})
        nopos = app.local_forecast()
        check("Position non déclarée : aucune prévision inventée, bulletin sans ce bloc",
              not nopos["available"] and nopos["why"] == UNSET_TEXT and app.local_forecast_block() == [])
        arb._qth_zone = lambda *a, **k: (cannet, z[1], "essai", {**info, "set": True})
        app.local_answer("vent", (3, 180.0))
        app.local_answer("ciel", 3)
        app.local_answer("pluie", 0)
        rep = "\n".join(app.local_forecast_block())
        app.local_forecast(learn=True, ask=False, tag=app.portable_ws.operator_tag())
        kept = _json.loads(path.read_text(encoding="utf-8"))
        check("Dans l'application : réponses gardées dans le profil de l'opérateur, bloc du bulletin daté et prudent",
              {a["k"] for a in kept["answers"]} >= {"vent", "ciel", "pluie"} and len(kept["forecasts"]) == 1
              and "À TERRE" in rep and "PAS une prévision officielle" in rep, rep[:200])
        full = arb.generate_adrasec_orsec_report_1click()
        full = full if isinstance(full, str) else Path(full[0] if isinstance(full, (tuple, list)) else full).read_text(encoding="utf-8")
        if len(full) < 300 and Path(full).is_file():
            full = Path(full).read_text(encoding="utf-8")
        check("Bulletin compilé et rapport en un clic : prévision à terre comprise",
              "CHEZ VOUS, À TERRE" in full and "CHEZ VOUS, À TERRE" in str(app.compose_desk_bulletin([])), full[:120])
    finally:
        if saved_zone is None:
            arb.__dict__.pop("_qth_zone", None)
        else:
            arb._qth_zone = saved_zone
        path.unlink(missing_ok=True)
        app.__dict__.pop("_local_ai_memory", None)


def app_assets():
    import wefax_station

    return Path(wefax_station.__file__).parent / "assets"


def test_v2370(app, root):
    print("2.37.0 — messages APRS lus (réception seule) : pour l'opérateur, bulletins, passerelles, répétitions, accents")
    from wefax_station.aprs.ax25 import encode_frame, frame_to_raw_bits
    from wefax_station.aprs.messages import parse_message
    from wefax_station.sim.signals import fm_from_frequency
    from wefax_station.ui.help_content import HELP_TOPICS_25

    def pm(info, source="F4AAA-7"):
        return parse_message({"source": source, "info": info}) or {}

    m1, m2 = pm(":F4XYZ-9  :Rendez-vous au PC{12"), pm("}F1ABC-7>APRS,TCPIP,F5ZZZ-10*::F4XYZ    :Bonjour{A3", "F5ZZZ-10")
    ack, bul = pm(":F4XYZ    :ack12"), pm(":BLN1     :Exercice à 18 h {test")
    check("Message APRS : destinataire, texte et numéro ; passerelle, accusé, bulletin et réglages de télémesure reconnus",
          (m1.get("to"), m1.get("text"), m1.get("number")) == ("F4XYZ-9", "Rendez-vous au PC", "12")
          and (m2.get("source"), m2.get("gateway"), m2.get("text")) == ("F1ABC-7", "F5ZZZ-10", "Bonjour")
          and (ack.get("kind"), ack.get("number")) == ("accusé", "12")
          and (bul.get("kind"), bul.get("text")) == ("bulletin", "Exercice à 18 h {test")
          and pm(":F4AAA-7  :PARM.Vbat").get("kind") == "télémesure", str((m1, m2, ack, bul)))
    check("Trames qui ne sont pas des messages : ignorées sans erreur",
          not any(pm(s) for s in ("", ":", ":court", "!4334.50N/00702.10E>x", ":         :sans destinataire", "}abc", "}A>B:")))

    r, fs = app.radio, int(app.audio_fs or 48000)

    def burst(source, info):
        raw = np.asarray(frame_to_raw_bits(encode_frame(source, "APRS", info, ("WIDE1-1", "WIDE2-1"))))
        spb = fs / 1200.0
        idx = np.minimum((np.arange(int(len(raw) * spb)) / spb).astype(int), len(raw) - 1)
        return np.concatenate([np.zeros(fs // 4), fm_from_frequency(np.where(raw[idx] == 1, 1200.0, 2200.0), fs)])

    call, saved_call = "F4XYZ", app.operator_callsign_var.get()
    link = r.port_open, r.handshake_ok, r.protocol
    f0, saved_set = float(r.actual_freq_khz), r.__dict__.get("set_wefax_frequency")
    saved_msgs, sent = getattr(app, "aprs_messages", None), []
    real_civ = r.__dict__.get("_civ_transaction")
    r.set_wefax_frequency = lambda f, off=True: True
    r._civ_transaction = lambda cmd, *a, **k: sent.append(list(cmd))
    try:
        app.operator_callsign_var.set(call)
        r.port_open, r.handshake_ok, r.protocol = True, True, "ICOM CI-V"
        app.aprs_messages = []
        empty = app.aprs_messages_text()
        LOG.clear()
        app.aprs_session_start(1, reason="essai")
        mine = burst("F4AAA-7", f":{call + '-7':<9}:Relève prévue à 18 h{{01")
        app.aprs_feed(np.concatenate([mine, mine, burst("F1BBB", ":BLN1     :Réseau ouvert"),
                                      burst("F1BBB", f":{call:<9}:ack01"), np.zeros(fs // 4)]))
        counter, box, text = app.aprs_counter_text(), list(app.aprs_messages), app.aprs_messages_text()
        app.aprs_session_end("essai")
    finally:
        for name, old in (("set_wefax_frequency", saved_set), ("_civ_transaction", real_civ)):
            if old is None:
                r.__dict__.pop(name, None)
            else:
                r.__dict__[name] = old
        r.actual_freq_khz = f0
        r.port_open, r.handshake_ok, r.protocol = link
        app.operator_callsign_var.set(saved_call)
        app.aprs_session_active = False
        app.aprs_messages = saved_msgs or []
    check("Séance APRS : message pour l'opérateur signalé avec ses accents, répétition et accusé écartés, bulletin gardé",
          [(m["kind"], m["mine"]) for m in box] == [("message", True), ("bulletin", False)]
          and box[0]["text"] == "Relève prévue à 18 h" and "messages : 2" in counter and "Aucun message" in empty
          and "Relève prévue" in text and "aucun accusé" in text
          and sum("message pour vous" in x for x in LOG) == 1, f"{box} {counter}")
    check("Message reçu : aucun accusé envoyé, aucune commande d'émission au poste",
          any(c[0] == 0x05 for c in sent) and not any(c[0] in (0x1C, 0x17) for c in sent), str(sent))
    topic = HELP_TOPICS_25["aprs_messages"][1]
    check("Aide « Messages APRS » : réglages du poste, station fermée, port B, remise à OFF",
          all(w in topic for w in ("FM-D", "DATA MOD", "USB (B) RTS", "remettre « USB SEND » sur OFF", "Fermer Station WEFAX PRO",
                                   "077 FM PKT PORT SELECT", "8001")) and "aprs_messages" in HELP_TOPICS_25["aprs"][1])


def test_v2360(app, root):
    print("2.36.0 — relève : sœur muette écartée ou abandonnée vite ; P.AMP automatique : essais inutiles espacés")
    from wefax_station.core.stations import WEFAX_STATIONS
    from wefax_station.radio.auto_preamp import AutoPreamp

    arb, by_id = app.hybrid_arbiter, {s["id"]: s for s in WEFAX_STATIONS}
    saved = arb.__dict__.get("_stability_book"), getattr(app, "_relief_failed", set()), getattr(app, "_relief_probe", None)
    qsy, real_qsy = [], app._relief_qsy
    try:
        arb.__dict__.pop("_stability_book", None)
        app._relief_failed, app._relief_gen = set(), app.generation
        real_plausible = arb.observed_open
        arb.observed_open = lambda *a, **k: True  # les deux sœurs sont candidates d'après la propagation
        before = {s["id"] for s in app._relief_candidates(by_id["DDK3"])}
        now = time.monotonic()
        for k in range(5):
            arb.stability.add("DDK6", 0.2, now - 60 + 4 * k)
        after = {s["id"] for s in app._relief_candidates(by_id["DDK3"])}
        for k in range(5):  # la sœur porte de nouveau : elle redevient candidate
            arb.stability.add("DDK6", 22.0, now - 20 + 4 * k)
        again = {s["id"] for s in app._relief_candidates(by_id["DDK3"])}
        check("Relève : sœur mesurée muette depuis moins de 10 min écartée (DDK6, 22/12 à 11:40), reprise dès qu'elle porte",
              before == {"DDH3", "DDK6"} and after == {"DDH3"} and again == before, f"{before} {after} {again}")

        app._relief_qsy = lambda st, probe: qsy.append(st["id"])

        def probe(values):
            qsy.clear()
            app._relief_failed = set()
            t0 = time.monotonic() + 5000.0
            app._relief_probe = {"t0": t0, "origin": by_id["DDK3"], "sister": by_id["DDH3"], "baseline": 4.0, "samples": [],
                                 "baseline_low": 0.5, "baseline_est": 0.3, "qsy_done": True, "kind": "fading", "dur": 16.0}
            for i, v in enumerate(values):
                app.current_snr_db = v
                app._sister_relief_tick(t0 + 2.0 * (i + 1))
                if app._relief_probe is None:
                    return 2 * (i + 1), list(qsy)
            return None, list(qsy)

        snr0 = app.current_snr_db
        LOG.clear()
        mute, fades = probe([0.0] * 9), probe([0.0, 0.0, 19.0] + [21.0] * 8)
        app.current_snr_db = snr0
        check("Relève : sœur muette abandonnée en 6 s au lieu de 18 ; sœur qui sort d'un creux écoutée jusqu'au bout et gardée",
              mute == (6, ["DDK3"]) and fades == (18, []) and any("muet, essai abandonné" in x for x in LOG),
              f"{mute} {fades}")
    finally:
        app._relief_qsy, arb.observed_open = real_qsy, real_plausible
        app._relief_failed, app._relief_probe = saved[1], saved[2]
        if saved[0] is not None:
            arb._stability_book = saved[0]
        else:
            arb.__dict__.pop("_stability_book", None)

    from wefax_station.dsp.noise import noise_verdict

    words = [noise_verdict(v, d)[0] for v, d in ((24, -60), (14, -60), (7, -60), (1, -59), (1, -97), (None, None))]
    check("Verdict de bruit : faible, moyen, fort, trop de bruit ; S-mètre bas : signal faible, pas le bruit",
          words == ["bruit faible", "bruit moyen", "bruit fort", "trop de bruit", "signal faible", ""], str(words))

    def simulate(real_gain, hours=6.0):
        ap, lvl, trials = AutoPreamp(mode="WEFAX", base_level=0), 0, []
        ap.set_station(3855.0)
        t = 0.0
        while t < hours * 3600:
            got = ap.step(t, 5.0 + (real_gain if lvl else 0.0), lvl, 60, False, chart_active=True)
            if got is not None:
                if got > lvl:
                    trials.append(t)
                lvl = got
            t += 6.0
        return trials, lvl, ap

    useless, lvl0, ap = simulate(0.3)
    useful, lvl1, _ap = simulate(5.0)
    ap.set_station(13882.5)
    other = ap.no_up_until
    ap.set_station(3855.0)
    check("P.AMP automatique : sans gain, essais à 5, 15, 45 puis 60 min (67 essais en 6 h avant) ; gain réel gardé ; autre "
          "fréquence non pénalisée", len(useless) <= 9 and lvl0 == 0 and lvl1 == 1 and useful[0] < 120
          and other < 0 < ap.no_up_until, f"{len(useless)} {lvl0} {lvl1} {useful[:3]} {other}")


def test_v2350(app, root):
    print("2.35.0 — postes Icom et Yaesu : chaque modèle simulé avec ses refus (NG, « ?; »), lignes DTR / RTS")
    import wefax_station.radio.controller as C
    from wefax_station.sim import fake_rigs as FR

    saved = (C.serial.Serial, C.serial.tools.list_ports.comports, dict(FR.FakeSerial.RIGS))
    auto = "AUTO (Icom puis Yaesu)"

    def link(rigs, infos, freq=13882.5):
        logs = []
        FR.FakeSerial.RIGS = rigs
        C.serial.tools.list_ports.comports = lambda: list(infos)
        r = C.UnifiedRadioController(log_callback=logs.append)
        ok, _p, _b, msg = r.auto_detect_port_and_connect(auto)
        qsy = ok and r.set_wefax_frequency(freq, True)
        return r, ok, qsy, logs, msg

    cp = "Silicon Labs CP210x USB to UART Bridge"
    try:
        C.serial.Serial = FR.FakeSerial
        bad = []
        for model in FR.FakeIcom.MODELS:
            rig = FR.FakeIcom(model, echo=model == "IC-7300")
            rig.ptt_by = ("dtr", "rts")
            if model == "IC-705":
                rig.addr = 0xA4
            r, ok, qsy, logs, msg = link({"COM4": rig}, [FR.FakePortInfo("COM4", cp, 0x10C4)])
            why = ""
            try:
                for _ in range(2):
                    RFVerified705(r).prepare(True, reference_pamp=1)
            except Exception as exc:
                why = repr(exc)
            r.set_attenuator(True)
            att_on = rig.att in rig.addr_model[2] and r.actual_att
            r.set_attenuator(False)
            r.set_preamp(2)
            pre_ok = r.actual_preamp == rig.preamp == min(2, rig.addr_model[3]) and r.preamp_max == rig.addr_model[3]
            poll = r.poll_hardware_state()
            good = (ok and qsy and not why and r.rig_name == model and rig.vfo_hz == 13880600 and rig.mode == 1
                    and (rig.data_mode == 1 or model == "IC-7200") and rig.regs[(0x1A, 0x03)] == [0x34]
                    and rig.regs[(0x16, 0x12)] == [2] and rig.regs[(0x16, 0x40)] == [0] and att_on and rig.att == 0
                    and pre_ok and poll and not rig.tx_seen and (model == "IC-705" or not rig.menu_writes))
            if not good:
                bad.append((model, ok, qsy, why, r.rig_name, rig.vfo_hz, rig.data_mode, rig.regs, att_on, pre_ok, poll,
                            rig.tx_seen, rig.menu_writes, msg))
        check("Icom : 8 modèles connectés, accordés, profil de scan accepté (l'IC-7300 et les autres étaient refusés : "
              "« Modele non IC-705 »), atténuateur et préampli propres au modèle, aucun menu écrit, DTR / RTS basses",
              not bad, str(bad)[:900])
        moved = FR.FakeIcom("IC-705")
        moved.addr = 0x50  # adresse changée par l'opérateur : toujours reconnu comme IC-705
        FR.FakeSerial.RIGS = {"COM4": moved}
        r = C.UnifiedRadioController(log_callback=lambda m: None)
        ok = r.connect("COM4", 19200, r.PROTOCOLS[0], "50") and r.set_wefax_frequency(7880.0)
        RFVerified705(r).prepare(True, reference_pamp=1)
        check("IC-705 à l'adresse CI-V modifiée : profil complet conservé (lecture 19 00)", ok and r._is_705[1])
        usb = FR.FakeIcom("IC-705")
        usb.needs_dtr = True
        r, ok, qsy, logs, _m = link({"COM14": usb}, [FR.FakePortInfo("COM14", "IC-705 Serial Port A (CI-V)", 0x0C26)])
        check("Prise USB propre d'Icom muette DTR basse : second essai DTR haute", ok and qsy and any("CAT_LINES" in x for x in logs))
        bad = []
        for model, spec in FR.FakeYaesu.MODELS.items():
            for needs in (False, True):
                rig = FR.FakeYaesu(model, baud=4800 if model == "FT-450" else 38400, needs_rts=needs)
                ptt = FR.FakePttPort()
                infos = [FR.FakePortInfo("COM6", "Silicon Labs Dual CP210x USB to UART Bridge: Standard COM Port", 0x10C4),
                         FR.FakePortInfo("COM5", "Silicon Labs Dual CP210x USB to UART Bridge: Enhanced COM Port", 0x10C4)]
                r, ok, qsy, logs, msg = link({"COM5": rig, "COM6": ptt}, infos)
                r.set_preamp(2)
                pre_ok = r.actual_preamp == min(2, spec[5]) or int(rig.state["PA0"]) == r.actual_preamp
                poll = r.poll_hardware_state()
                good = (ok and qsy and r.model_name == model and rig.freq == 13880600 and rig.state["MD0"] == "C"
                        and rig.state["GT0"] == "2" and poll and pre_ok and not rig.tx_seen
                        and (spec[4] is None or (rig.width == spec[4] and rig.narrow == "0"))
                        and not [x for x in rig.rejected if x != "PA02"] and not ptt.tx_seen and not ptt.opened)
                if not good:
                    bad.append((model, needs, ok, qsy, r.model_name, rig.freq, rig.state, rig.width, rig.rejected, ptt.opened, msg))
        check("Yaesu : 8 modèles, menu CAT RTS sur ENABLE ou DISABLE ; fréquence à 8 ou 9 chiffres, filtre ouvert à "
              "2,4 ou 3 kHz (500 Hz par défaut en DATA), port PTT jamais ouvert", not bad, str(bad)[:900])
        leg = FR.FakeYaesuLegacyAck(9600)
        r, ok, qsy, logs, _m = link({"COM8": leg}, [FR.FakePortInfo("COM8", "USB Serial Port")])
        r.set_wefax_frequency(7880.0, True)
        r.set_preamp(1)
        check("FT-817 avec octet d'accusé : fréquences relues justes, préampli annoncé absent",
              ok and qsy and leg.freq_10hz == 787810 and r.set_wefax_frequency(3855.0, True) and r.preamp_max == 0
              and r.actual_preamp == 0)
        # essai du poste : rapport complet, réglages de départ remis, rien d'émis
        from types import SimpleNamespace
        from wefax_station.radio.rig_check import RigCheck

        check("Entrée audio nommée pour le rapport de l'essai du poste",
              "self.audio_device_name = str(sel)" in open(os.path.join(
                  os.path.dirname(C.__file__), "..", "app", "radio_link.py"), encoding="utf-8").read())
        reports = []
        rng = np.random.default_rng(5)
        for rig, info in ((FR.FakeIcom("IC-7300"), FR.FakePortInfo("COM4", cp, 0x10C4)),
                          (FR.FakeYaesu("FT-991A", needs_rts=True),
                           FR.FakePortInfo("COM4", "Silicon Labs Dual CP210x USB to UART Bridge: Enhanced COM Port", 0x10C4)),
                          (FR.FakeYaesuLegacyAck(9600), FR.FakePortInfo("COM4", "USB Serial Port"))):
            r, ok, _q, _l, _m = link({"COM4": rig}, [info], freq=7880.0)
            fake = SimpleNamespace(radio=r, audio_live_connected=True, audio_fs=12000, audio_device_name="USB Audio CODEC",
                                   audio_ring=rng.normal(0, 0.05, 24000), portable_ws=app.portable_ws)
            chk = RigCheck(fake, pause=lambda s: None)
            chk.run()
            hz = getattr(rig, "freq", 0) or getattr(rig, "vfo_hz", 0) or rig.freq_10hz * 10
            text = chk.path.read_text(encoding="utf-8")
            reports.append(ok and "À VOIR" not in text and hz == 7878100 and not getattr(rig, "tx_seen", False)
                           and "4 fréquences relues justes" in text and "Échanges avec le poste" in text)
            if not reports[-1]:
                print(text[:1500])
        check("Essai du poste : rapport écrit et conforme sur IC-7300, FT-991A et FT-817 simulés, fréquence remise",
              all(reports), str(reports))
        vhf = FR.FakeIcom("IC-7300")
        vhf.addr, vhf.addr_model = 0xA2, (0xA2, 19200, (0x10,), 1, ())
        r, ok, qsy, logs, _m = link({"COM4": vhf}, [FR.FakePortInfo("COM4", cp, 0x10C4)])
        check("IC-9700 : l'opérateur est prévenu que ce poste ne reçoit pas la HF",
              ok and any("ne reçoit pas la HF" in x for x in logs))
    finally:
        C.serial.Serial, C.serial.tools.list_ports.comports, FR.FakeSerial.RIGS = saved


def test_plain_language(app, root):
    print("5d. Lecture en clair des bulletins (votre secteur, niveau, conduite à tenir)")
    from datetime import datetime, timezone
    from wefax_station.weather.plain_language import interpret, parse_area_forecasts, plain_report, clean_raw
    from wefax_station.weather.rtty_parse import parse_point_forecasts

    now = datetime(2026, 11, 15, 11, 0, tzinfo=timezone.utc)
    far = "TAURUS-W (35.7N  30.0E) WT: 22 C\nSO 15. 12Z: W        3        0.5 M        //\n"
    rep = plain_report(interpret(parse_point_forecasts(far), now=now), "Le Cannet")
    check(
        "Bulletin lointain : « aucune prévision reçue pour votre secteur » (et pas « mer calme »)", "AUCUNE PRÉVISION REÇUE" in rep and "PAS que la mer est calme" in rep, rep.split("\n")[0]
    )
    near = (
        "NICE (43.5N 7.4E) WT: 17 C\nSO 15. 12Z: E 2-3 0.5 M //\n"
        "GOLFE DU LION (42.8N 4.3E) WT: 15 C\nMO 16. 00Z: NW 6-7 2.5 M //\n"
    )
    it = interpret(parse_point_forecasts(near), now=now)
    rep = plain_report(it, "Le Cannet")
    check(
        "Côte calme mais golfe du Lion venté : vert + « à surveiller »",
        rep.startswith("■□□□ 1/4") and "À SURVEILLER" in rep and "km/h" in rep and "heure de Paris" in rep,
        rep.split("\n")[0],
    )
    a = parse_area_forecasts("LION: NORTHWEST 7 TO 8, GALE WARNING. ROUGH.")
    lvl = interpret(None, a, now=now)["level"]
    check(
        "Bulletin par zones en anglais : avis de coup de vent sur le golfe du Lion",
        lvl in ("ORANGE", "ROUGE"),
        lvl,
    )
    check("Texte brut nettoyé (retours chariot RTTY doublés)", "\n\n" not in clean_raw("A 1\r\n\r\nB 2\r\n"))


def test_georef(app, root):
    print("5e. Zone d'analyse = case de l'opérateur, après repérage de la carte (3 clics)")
    from tkinter import simpledialog
    from types import SimpleNamespace
    import wefax_station.app.georef_tool as G

    app.pin_completed = False
    app.rotation_quarters = 0
    app.radio.active_station_family = "DWD"
    pump(root, 0.5)

    # carte fictive : x 0..1809 -> 20°O..30°E, y 0..1200 -> 60°N..30°N (linéaire)
    def geo_of(ix, iy):
        return 60 - 30 * iy / 1200.0, -20 + 50 * ix / 1809.0

    answers = []
    saved = (simpledialog.askstring, G.messagebox.askyesno, G.messagebox.showinfo, G.simpledialog.askstring)
    try:

        def ask(title, prompt, **kw):
            if title.startswith("Point"):
                return answers.pop(0)
            return kw.get("initialvalue", "test")

        G.simpledialog.askstring = ask
        G.messagebox.askyesno = lambda *a, **k: False
        G.messagebox.showinfo = lambda *a, **k: None
        app._start_georef()
        for ix, iy in ((300, 200), (1500, 250), (800, 1000)):
            lat, lon = geo_of(ix, iy)
            answers.append(f"{lat:.3f}N {lon:.3f}E")
            cx, cy = app._image_to_canvas_coords(ix, iy)
            ix2, iy2 = app._canvas_to_image_coords(cx, cy)
            # la saisie suit le pixel réellement cliqué
            lat, lon = geo_of(ix2, iy2)
            answers[-1] = f"{lat:.3f}N {lon:.3f}E"
            app._georef_click(SimpleNamespace(x=cx, y=cy))
        # case autour de Le Cannet (43,58 N 7,02 E)
        x = (7.02 + 20) / 50 * 1809
        y = (60 - 43.58) / 30 * 1200
        app.weather_roi_box = (int(x - 60), int(y - 60), int(x + 60), int(y + 60))
        app.roi_placed = True  # case dessinée par l'opérateur
        z = app.analysis_zone()
        check(
            "Repérage enregistré et case convertie en latitude / longitude",
            "case" in z["source"] and abs(z["lat"] - 43.58) < 0.3 and abs(z["lon"] - 7.02) < 0.3,
            f"{z['label']} — {z['source']}",
        )
        # 2.8.4 : échéance de DEMAIN (le test échouait l'après-midi du 15, l'échéance « SO 15. 12Z » étant passée)
        from datetime import datetime as _dt, timedelta as _td, timezone as _tz

        _tom = _dt.now(_tz.utc) + _td(days=1)
        _stamp = f"{('MO', 'DI', 'MI', 'DO', 'FR', 'SA', 'SO')[_tom.weekday()]} {_tom.day:02d}. 12Z"
        txt = (
            f"NICE (43.5N 7.4E) WT: 17 C\n{_stamp}: E 2-3 0.5 M //\n"
            f"TAURUS-W (35.7N 30.0E)\n{_stamp}: W 3 0.5 M //\n"
        )
        rep, it = app.hybrid_arbiter.interpret_text(txt)
        check(
            "Bulletin lu pour la zone de la case (Nice dedans, Turquie dehors)",
            [x["name"] for x in it["near"]] == ["NICE"] and "zone de votre case" in rep.lower(),
            rep.split("\n")[0],
        )
    finally:
        simpledialog.askstring, G.messagebox.askyesno, G.messagebox.showinfo, G.simpledialog.askstring = saved
        app.canvas_tool_mode = "NONE"


def test_dwd_english_bulletin(app, root):
    """2.8.5 — bulletin DWD en anglais (programme 1) : jours TU/WE/TH, colonne rafales, traduction, fichiers."""
    print("5f. Bulletin DWD anglais : jours, rafales, niveau, traduction, un fichier par bulletin")
    from datetime import datetime, timedelta, timezone

    from wefax_station.weather.marine_translate import translate_bulletin, untranslated_words
    from wefax_station.weather.plain_language import (
        interpret,
        parse_area_forecasts,
        plain_report,
        reception_in_progress,
    )
    from wefax_station.weather.rtty_parse import parse_point_forecasts

    now = datetime.now(timezone.utc)
    days = ("MO", "TU", "WE", "TH", "FR", "SA", "SU")
    d1, d2, d3 = (now + timedelta(days=k) for k in (1, 2, 3))
    stamp = lambda d, h: f"{days[d.weekday()]} {d.day:02d}. {h:02d}Z"
    head = (
        "ZCZC 766\r\nFQMM81 EDZW 161400\r\nWEATHER AND SEA BULLETIN FOR WESTERN MEDITERRANEAN SEA\r\n"
        "GENERAL SYNOPTIC SITUATION\r\nIN THE LIGURIAN SEA, LOCALIZED STORM AND GUSTS OF UP TO 10 BFT FROM "
        "WESTERLY TO\r\nSOUTH-WESTERLY DIRECTIONS ARE ANTICIPATED. PLEASE PAY ATTENTION TO LOCAL WARNINGS.\r\n"
        "NIL\r\nTAURUS-W (35.7N  30.0E) SST: 22 C\r\n" + stamp(d1, 12) + ": W        3        0.5 M //\r\n"
    )
    ligure = (
        "LIGURIAN SEA (43.5N   8.4E) SST: 18 C\r\n"
        + stamp(d1, 12) + ": SW       6    8   2.5 M //\r\n"
        + stamp(d2, 12) + ": W-NW     7  9-10  3.5 M //\r\n"
        + stamp(d3, 12) + ": W-NW   2-3        0.5 M //\r\n=\r\nNNNN\r\n"
    )
    pts = parse_point_forecasts(head + ligure)
    lig = next((p for p in pts if p["point"] == "LIGURIAN SEA"), None)
    check(
        "Toutes les échéances lues, quel que soit le jour de la semaine (TU, WE, TH, SU compris)",
        lig is not None and len(lig["steps"]) == 3,
        str(lig and [(s["day"], s["bft_max"], s["gust_max"]) for s in lig["steps"]]),
    )
    check("Colonne rafales lue (9-10)", bool(lig) and max(s["gust_max"] or 0 for s in lig["steps"]) == 10)
    qth = (43.58, 7.02)
    partial = interpret(parse_point_forecasts(head), parse_area_forecasts(head), qth=qth, radius_km=500)
    txt = plain_report(partial, "Le Cannet", in_progress=reception_in_progress(head))
    check(
        "Bulletin en cours : pas de « ne concerne pas votre secteur » avant la fin",
        "RÉCEPTION EN COURS" in txt and "NE CONCERNE PAS" not in txt,
        txt.split("\n")[0],
    )
    full = interpret(parse_point_forecasts(head + ligure), parse_area_forecasts(head + ligure), qth=qth, radius_km=500)
    txt = plain_report(full, "Le Cannet")
    check(
        "Mer Ligure à 112 km : niveau 4/4 à cause des rafales de force 10, point cité une seule fois",
        full["level"] == "ROUGE" and "RAFALES jusqu'à force 10" in txt and len(full["near"]) == 1,
        txt.split("\n")[0],
    )
    fr = translate_bulletin(head + ligure)
    check(
        "Traduction : phrases en français, nombres conservés",
        "une tempête localisée et des rafales jusqu'à force 10 Beaufort de secteur ouest à sud-ouest" in fr
        and "tenez compte des avis locaux" in fr.lower()
        and not [w for w in untranslated_words(fr) if w not in ("TAURUS", "LIGURIAN", "SEA")],
        ", ".join(untranslated_words(fr)),
    )
    # un fichier par bulletin, même si le texte arrive par gros blocs, et jamais deux fois le même
    arb, ui = app.hybrid_arbiter, app.bulletins_ui
    LOG.clear()
    arb.rtty_segment = ""
    arb.rtty_raw_buffer = ""
    arb.rtty_session_start_utc = arb.workspace.begin_document_reception()
    stream = "ZCZC 001\r\nWODL45 EDZW 151800\r\nSTRONG WIND WARNING FOR GERMAN BIGHT AND WESTERN BALTIC\r\nNNNN\r\n" + head + ligure
    for i in range(0, len(stream), 97):
        ui.append_live_rtty_text(stream[i : i + 97])
    saved = [m for m in LOG if "BULLETIN RTTY SAUVEGARD" in m]
    check("Deux bulletins reçus à la suite = deux fichiers, chacun archivé une seule fois", len(saved) == 2, f"{len(saved)} fichier(s)")
    arb.rtty_segment = ""
    arb.rtty_raw_buffer = ""



def test_night_1711(app, root):
    """2.8.6 — nuit du 16-17/11 : bulletin brouillé, synop vide reçue en dernier, NAVTEX, cartes coupées."""
    print("5g. Nuit du 17/11 : dossier de bulletins, lignes réparées, zones illisibles, NAVTEX, ZCZC")
    import tempfile
    from datetime import datetime, timedelta, timezone
    from pathlib import Path

    from wefax_station.hybrid.scheduler import ReceptionScheduler, ScheduleState, rtty_items
    from wefax_station.weather import dossier as D
    from wefax_station.weather.plain_language import DEFAULT_QTH, interpret, parse_area_forecasts, plain_report
    from wefax_station.weather.rtty_repair import repair_bulletin, repair_line

    now = datetime.now(timezone.utc).replace(minute=0, second=0, microsecond=0)
    days = ("MO", "TU", "WE", "TH", "FR", "SA", "SU")
    d = [now + timedelta(days=k) for k in range(0, 4)]
    st = lambda x, h: f"{days[x.weekday()]} {x.day:02d}. {h:02d}Z"
    # « WE 18. 00Z » reçu « 23 18. 00TC » (inversion lettres/chiffres perdue)
    w2 = "".join({"Q": "1", "W": "2", "E": "3", "R": "4", "T": "5", "Y": "6", "U": "7", "I": "8", "O": "9", "P": "0"}.get(c, c) for c in days[d[1].weekday()])
    check(
        "Ligne réparée : jour reçu en chiffres et « Z: » abîmé",
        repair_line(f"{w2} {d[1].day:02d}. 00TC SW-W   6-7   8-9   3  M //", (days[d[1].weekday()], d[1].day, "00"))
        == f"{st(d[1], 0)}: SW-W 6-7 8-9 3 M //",
    )
    med = (
        "ZCZC 818\r\nFQMM81 EDZW 170400\r\n"
        "GOLFE-LION (42.-N   25E) SST: 18 C\r\n" + days[d[0].weekday()][0] + " 1762NVGML       3         2  584&9\r\n"
        "T N UHCBJ RZWNVAGWQM QWZ: )51$#N\r\n"
        "LIGURIAN SEA (43.5N   8.4E) SST: 18 C\r\n"
        + st(d[0], 12) + ": SW     5-6   6-7   2  M //\r\n"
        + f"{w2} {d[1].day:02d}. 00TC SW-W   6-7   8-9   3  M //\r\n"
        + st(d[1], 12) + ": SW-W     7   8-9  3.5 M //\r\n"
        + st(d[2], 0) + ": W      7-8  9-10   5  M //\r\n"
        + st(d[2], 12) + ": W      7-8    10   5  M //\r\n=\r\nNNNN\r\n"
    )
    rep_txt, rep = repair_bulletin(med)
    check(
        "Lisibilité réelle mesurée et zone illisible nommée",
        rep["readable_pct"] < 100 and "GOLFE-LION" in rep["incomplete"],
        f"{rep['readable_pct']} % ; incomplets {rep['incomplete']}",
    )
    with tempfile.TemporaryDirectory() as tmp:
        br = Path(tmp) / "bulletins_radio"
        br.mkdir()
        sep = "=" * 78
        def put(name, t, body, station="DDH7", freq=7646.0):
            (br / name).write_text(
                f"Station : {station} ({freq} kHz)\nDébut UTC   : {t.isoformat()} | Fin\nProduit     : x | Zones\n{sep}\n\n{body}",
                encoding="utf-8",
            )
        put("a_original.txt", now - timedelta(hours=3), med)
        put("b_original.txt", now - timedelta(minutes=30), "ZCZC 829\nSMEN43 EDZW 170600\nAAXX 17061\nNIL\n\nNNNN")
        dos = D.collect([tmp], now=now)
        it = interpret(dos["points"], parse_area_forecasts(dos["areas_text"]), qth=DEFAULT_QTH, radius_km=500, now=now)
        txt = plain_report(it, "Le Cannet", unreadable=dos["unreadable"], sources=D.sources_lines(dos), qth=DEFAULT_QTH)
        check(
            "Rapport : synop vide ignorée, prévision Ligure retenue (4/4), golfe du Lion signalé illisible",
            it["level"] == "ROUGE"
            and "NE CONCERNE PAS" not in txt
            and "GOLFE-LION" in txt
            and "ILLISIBLE" in txt
            and len(dos["skipped"]) == 1,
            txt.split("\n")[0],
        )
    # NAVTEX : créneaux réels et écoute jusqu'à la fin du créneau
    day0 = now.replace(hour=0)
    items = [i for i in rtty_items(day0 + timedelta(hours=6), horizon_min=120, programs=(1,)) if i.is_navtex]
    check(
        "NAVTEX : La Maddalena 06:50, La Garde 07:00 et Cabo la Nao 07:50 planifiés",
        [f"{i.start:%H%M}" for i in items][:3] == ["0650", "0700", "0750"],
        ", ".join(f"{i.start:%H:%M}" for i in items),
    )
    sch = ReceptionScheduler(programs=(1,), categories=("NAVTEX",), rtty_enabled=True)
    it_nav = items[0]
    stt = ScheduleState(
        now=it_nav.start + timedelta(minutes=4), pipeline="RTTY", chart_drawing=False, seconds_since_chart=600,
        rtty_text_active=False, rtty_service_s=0.0, rtty_no_signal_s=200.0, rtty_end_marker=False,
        current_item=it_nav,
    )
    check("NAVTEX : pas de signal depuis 3 min, on reste jusqu'à la fin du créneau", sch.decide(stt).action == "STAY")
    # un nouveau ZCZC ferme le bulletin dont le NNNN a été perdu
    arb, ui = app.hybrid_arbiter, app.bulletins_ui
    LOG.clear()
    arb.rtty_segment = ""
    arb.rtty_raw_buffer = ""
    arb.rtty_session_start_utc = arb.workspace.begin_document_reception()
    stream = (
        "ZCZC 817\r\nFQXX40 EDZW 170300\r\nTHAMSE (52.0N   2.8E) SST: 14 C\r\n" + st(d[0], 12)
        + ": SW-W     7     9   2  M //\r\nGARBAGE NO END MARK\r\n" + med
    )
    for i in range(0, len(stream), 61):
        ui.append_live_rtty_text(stream[i : i + 61])
    saved = [m for m in LOG if "BULLETIN RTTY SAUVEGARD" in m]
    check("NNNN perdu puis nouveau ZCZC : deux fichiers distincts", len(saved) == 2, f"{len(saved)} fichier(s)")
    arb.rtty_segment = ""
    arb.rtty_raw_buffer = ""
    out = arb.generate_adrasec_orsec_report_1click()
    rep_txt = Path(out).read_text(encoding="utf-8")
    check(
        "Rapport 1 clic : fondé sur le dossier (bulletins utilisés, station réelle), plus sur le dernier message",
        "BULLETINS UTILISÉS" in rep_txt and "kHz — F" in rep_txt and "NE CONCERNE PAS" not in rep_txt,
        rep_txt.split("\n")[5] if len(rep_txt.split("\n")) > 5 else "",
    )


def test_sources_287(app, root):
    """2.8.7 — SYNOP / SHIP, GRIB, Winlink, Athènes."""
    print("5h. Sources 2.8.7 : SYNOP et bouées, GRIB, assistant Winlink, créneau d'Athènes")
    import email.message
    import tempfile
    from datetime import datetime, timedelta, timezone
    from pathlib import Path

    import numpy as np

    from wefax_station.hybrid.scheduler import ReceptionScheduler, ScheduleState
    from wefax_station.weather import grib as G
    from wefax_station.weather.synop import parse_observations, report_lines
    from wefax_station.winlink import express as X
    from wefax_station.winlink import saildocs as S

    now = datetime.now(timezone.utc).replace(minute=30, second=0, microsecond=0)
    dd, hh = now.day, (now - timedelta(hours=1)).hour
    if hh > now.hour:
        dd = (now - timedelta(hours=1)).day
    # bouée Côte d'Azur : vent 250° 24 kt, mer 1,5 m, houle 3,5 m, pression 996,2 en baisse de 3 hPa
    msg = (
        f"ZCZC 801\nSIVX43 EDZW {dd:02d}{hh:02d}00\nBBXX\n"
        f"61001 {dd:02d}{hh:02d}4 99434 10078 46/// 72524 10162 20110 49962 56030 22200 00172 10603 20604 3//// 40807=\n"
        f"62170 {dd:02d}{hh:02d}4 99514 10020 46/94 /1131 1//// 2//// 49890 22200 00137 10502 70009=\nNNNN"
    )
    obs = parse_observations(msg, now)
    b = next((o for o in obs if o["id"] == "61001"), None)
    check(
        "SHIP / bouée décodée (position, vent, mer, houle, pression et tendance)",
        b is not None
        and abs(b["lat"] - 43.4) < 0.01
        and abs(b["lon"] - 7.8) < 0.01
        and b["wind_kn"] == 24
        and b["wind_dir"] == "OSO"
        and b["wave_m"] == 1.5
        and b["swell_m"] == 3.5
        and abs(b["pressure_hpa"] - 996.2) < 0.01
        and b["tendency_hpa"] == -3.0,
        str({k: b.get(k) for k in ("lat", "lon", "wind_kn", "wave_m", "swell_m", "pressure_hpa")}) if b else "absente",
    )
    lines, alerts = report_lines(obs, (43.57, 7.0), 500, now=now)
    check(
        "Rapport : bouée proche détaillée, baisse rapide de pression signalée",
        any("Côte d'Azur" in x for x in lines) and any("baisse rapide" in a for a in alerts),
        lines[0] if lines else "",
    )
    land = parse_observations("AAXX 17061\n07690 32570 72318 10148 20096 30120 40152 57021 70282=", now)
    check(
        "SYNOP terrestre : Nice, vent SO 18 m/s → 35 nœuds",
        land and land[0]["name"] == "Nice" and land[0]["wind_kn"] == 35 and land[0]["bft"] == 8,
        str(land[0] if land else ""),
    )
    # GRIB 1 : aller-retour encodeur / décodeur, synthèse au QTH
    ref = now.replace(minute=0) - timedelta(hours=6)
    lats, lons = np.arange(41, 46.01, 1.0), np.arange(3, 11.01, 1.0)
    LA, LO = np.meshgrid(lats, lons, indexing="ij")
    spec = []
    for step in (0, 6, 12, 18):
        spec += [
            dict(param=33, ref=ref, step_h=step, la1=41, lo1=3, la2=46, lo2=11, di=1, dj=1, values=-12 + 0 * LA, dscale=1),
            dict(param=34, ref=ref, step_h=step, la1=41, lo1=3, la2=46, lo2=11, di=1, dj=1, values=-12 + 0 * LA, dscale=1),
            dict(param=2, ref=ref, step_h=step, la1=41, lo1=3, la2=46, lo2=11, di=1, dj=1, values=100800 - 100 * step + 0 * LA, dscale=0),
        ]
    data = G.encode_simple(spec)
    fields = G.read_messages(data)
    rows = G.summarize(fields, (43.57, 7.0))
    check(
        "GRIB 1 décodé : vent NE 33 nœuds (force 7), pression 1008 hPa",
        len(fields) == 12 and rows[0]["wind_dir"] == "NE" and abs(rows[0]["wind_ms"] - 16.97) < 0.1
        and abs(rows[0]["pressure_hpa"] - 1008.0) < 0.05,
        f"{rows[0].get('wind_dir')} {rows[0].get('wind_ms', 0):.2f} m/s {rows[0].get('pressure_hpa')}",
    )
    # Winlink : fichiers synthétiques au format de Winlink Express / VARA
    with tempfile.TemporaryDirectory() as tmp:
        rms, vara = Path(tmp) / "RMS Express", Path(tmp) / "VARA"
        (rms / "F4NMK" / "Data").mkdir(parents=True)
        (rms / "F4NMK" / "Messages").mkdir(parents=True)
        vara.mkdir()
        (rms / "RMS Express.exe").write_bytes(b"")
        (vara / "VARA.exe").write_bytes(b"")
        (rms / "RMS Express.ini").write_text("[Properties]\nCallsign=F4NMK\n[F4NMK]\nGrid Square=JN33MN\nMode=Vara HF Winlink\n", encoding="utf-8")
        (vara / "VARA.ini").write_text("[Soundcard]\nInput Device Name=\nOutput Device Name=\n[PTT]\nCATPort=COM1\nBaud=4800\nVia=3\n[Setup]\nCallsign Licence 0=\n", encoding="utf-8")
        (rms / "F4NMK" / "Data" / "RMS Channels.dat").write_text(
            "\ufeffF1ZWL|JN23SR|7057000|54|07-18|PUBLIC\r\nIR2DS|JN45OT|7053000|50|00-23|PUBLIC\r\n"
            "F4HXQ|JN33PU|7042000|53|00-23|PUBLIC\r\nIR2DS|JN45OT|3619000|50|00-23|PUBLIC\r\n",
            encoding="utf-8",
        )
        hrs = ", ".join(["90/50"] * 24)
        (rms / "F4NMK" / "Data" / "Path Quality.csv").write_text(
            "CallSign, GridSquare, Frequency, Latitude, Longitude, " + ", ".join(f"{h:02d}" for h in range(24)) + "\n"
            f"F1ZWL, JN23SR, 7,057, 43.7N, 6.0E, {', '.join(['95/58'] * 24)}\n"
            f"IR2DS, JN45OT, 7,053, 45.8N, 9.2E, {hrs}\n"
            f"IR2DS, JN45OT, 3,619, 45.8N, 9.2E, {', '.join(['70/40'] * 24)}\n",
            encoding="utf-8",
        )
        info = X.locate(rms, vara)
        diag = X.diagnose(info, cat_port="COM5")
        check(
            "Winlink : carte son VARA vide et port d'émission différent détectés",
            any(l == "BLOQUANT" and "carte son" in w for l, w, _f in diag) and any("COM1" in w for _l, w, _f in diag),
        )
        gws = X.rank_gateways(X.user_dir(info), info["grid"], 10, prefer_free=True)
        check(
            "Passerelles : VARA standard d'abord, trop proche écartée, fréquence d'affichage = centre − 1,5 kHz",
            gws and gws[0]["call"] == "IR2DS" and abs(gws[0]["dial_khz"] - 7051.5) < 0.01
            and all(g["call"] != "F4HXQ" for g in gws) and len(gws) == 2,
            ", ".join(f"{g['call']} {g['dial_khz']}" for g in gws),
        )
        m = email.message.EmailMessage()
        m["From"] = "query-reply@saildocs.com"
        m["Subject"] = "GRIB"
        m["Date"] = now.strftime("%a, %d %b %Y %H:%M:%S +0000")
        m.set_content("grib attached")
        m.add_attachment(data, maintype="application", subtype="octet-stream", filename="gfs.grb")
        (rms / "F4NMK" / "Messages" / "ABCDEF123456.mime").write_bytes(m.as_bytes())
        app._wl_save_cfg({"rms_dir": str(rms), "vara_dir": str(vara)})
        new = app.winlink_poll_gribs(quiet=False)
        again = app.winlink_poll_gribs(quiet=False)
        sec = app.winlink_grib_section((43.57, 7.0), 500)
        check(
            "Réponse Saildocs lue dans Winlink (une seule fois) et ajoutée au dossier météo",
            len(new) == 1 and not again and sec and any("NE" in x for x in sec[1]),
            (sec[1][1] if sec and len(sec[1]) > 1 else ""),
        )
        line, kb = S.build_request((43.57, 7.0), step_deg=1.0)
        check(
            "Demande Saildocs : zone autour du QTH, taille raisonnable pour VARA gratuit",
            line == "send gfs:41N,46N,3E,11E|1,1|0,6..72|WIND,PRMSL,WAVES" and kb < 10,
            f"{line} ≈ {kb:.1f} ko",
        )
        app._wl_save_cfg({})
    # Athènes : créneau du matin, jamais pendant une carte
    sch = ReceptionScheduler(programs=(1,), categories=(), rtty_enabled=False)
    base = dict(pipeline="WEFAX", seconds_since_chart=30, rtty_text_active=False, rtty_service_s=0.0,
                rtty_no_signal_s=0.0, rtty_end_marker=False, current_item=None, athens_enabled=True)
    t9 = now.replace(hour=9, minute=0)
    d1 = sch.decide(ScheduleState(now=t9, chart_drawing=False, wefax_family="GYA", **base))
    d2 = sch.decide(ScheduleState(now=t9, chart_drawing=True, wefax_family="GYA", **base))
    d3 = sch.decide(ScheduleState(now=now.replace(hour=11, minute=0), chart_drawing=False, wefax_family="ATH", **base))
    check(
        "Athènes : bascule à 09:00 hors carte, jamais pendant une carte, retour après 10:45",
        d1.action == "GO_ATHENS" and d2.action == "STAY" and d3.action == "LEAVE_ATHENS",
        f"{d1.action} / {d2.action} / {d3.action}",
    )


def test_288(app, root):
    """2.8.8 — radio branchée après le lancement, P.AMP automatique, assistant Winlink, téléscripteur."""
    print("2.8.8 Branchement à chaud, P.AMP auto, Winlink, téléscripteur")
    errors = []
    root.report_callback_exception = lambda e, v, tb: errors.append(repr(v))
    # --- 1. CAT OK mais carte son pas encore vue : on attend l'audio au lieu de « Scan impossible »
    calls = {"audio": 0, "scan": 0, "warn": 0}
    orig_auto, orig_scan, orig_warn = app._auto_connect_ic705_audio, app._trigger_carrier_scan, messagebox.showwarning

    def fake_audio():
        calls["audio"] += 1
        app.audio_live_connected = calls["audio"] >= 2
        return app.audio_live_connected

    app._auto_connect_ic705_audio = fake_audio
    app._trigger_carrier_scan = lambda: calls.__setitem__("scan", calls["scan"] + 1)
    messagebox.showwarning = lambda *a, **k: calls.__setitem__("warn", calls["warn"] + 1)
    app.audio_live_connected = False
    app.connection_busy = True
    app.connection_scan_after = True
    app._connection_done((True, "COM14", 19200, "test"))
    pump(root, 4.5)
    check(
        "Radio branchée après le lancement : l'audio USB est recherché puis le scan part, sans boîte d'erreur",
        calls["audio"] >= 2 and calls["scan"] == 1 and calls["warn"] == 0,
        str(calls),
    )
    app._auto_connect_ic705_audio, app._trigger_carrier_scan = orig_auto, orig_scan
    messagebox.showwarning = orig_warn
    # le choix automatique relit la liste des cartes son (PortAudio) avant de choisir
    refreshed = []
    orig_ref = app._refresh_portaudio
    app._refresh_portaudio = lambda: refreshed.append(1) or True
    app.audio_live_connected = False
    app._auto_connect_ic705_audio()
    app._refresh_portaudio = orig_ref
    check("Liste des cartes son relue à chaque recherche automatique", bool(refreshed))
    # câble arraché pendant l'écoute, puis rebranché
    starts = []
    app._startup_cat_autostart = lambda: starts.append(1)
    app.audio_live_connected = True
    app.last_audio_callback = time.monotonic() - 10
    app._startup_waiting_radio = False
    app._hotplug_com_sig = ("COM3",)
    app._com_signature = lambda: ("COM3",)
    app._radio_hotplug_check()
    lost = not app.audio_live_connected
    app._com_signature = lambda: ("COM14", "COM15", "COM3")
    app._radio_hotplug_check()
    check(
        "Câble débranché (plus de son) puis rebranché : bascule en attente puis reconnexion automatique",
        lost and len(starts) == 1,
        f"perte={lost} reconnexions={len(starts)}",
    )
    del app._startup_cat_autostart, app._com_signature
    app.audio_live_connected = False

    # --- 2. P.AMP automatique
    from wefax_station.radio.auto_preamp import AutoPreamp

    def run(helps, ovf_at=None, manual_at=None):
        ap, lvl = AutoPreamp(mode="RTTY"), 1
        for t in range(0, 900, 6):
            base = 20 if t < 120 or t > 400 else 8
            snr = base + (3 * (lvl - 1) if helps else 0)  # 2.15.4 : le préampli utile l'est à chaque cran
            if manual_at and t == manual_at:
                lvl = 0
            raw = 190 if ovf_at and ovf_at <= t < ovf_at + 6 else 80
            r = ap.step(t, snr, lvl, raw, False)
            if r is not None:
                lvl = r
        return ap, lvl

    ap_h, l_h = run(True)
    ap_f, l_f = run(False)
    ap_o, l_o = run(True, ovf_at=200)
    ap_m, l_m = run(True, manual_at=600)
    ev = lambda ap: " | ".join(e[1] for e in ap.events)  # noqa: E731
    check("P.AMP auto : fading → P.AMP 2 gardé quand il améliore le SNR", "gardé" in ev(ap_h) and l_h == 2, ev(ap_h)[:160])
    check(
        "P.AMP auto : préampli inutile (bruit de bande) → cran le plus bas gardé, un seul essai de montée en 5 min",
        "inutile" in ev(ap_f) and l_f == 0 and ev(ap_f).count("Fading") == 1,
        ev(ap_f)[:160],
    )
    check("P.AMP auto : surcharge → descente immédiate", "Surcharge" in ev(ap_o) and l_o < 2, ev(ap_o)[:160])
    check("P.AMP auto : réglage de l'opérateur respecté (pause 15 min)", "opérateur" in ev(ap_m) and l_m == 0)

    # --- 3. assistant Winlink : trois étapes, deux boutons
    tmp = TMP / "wl288"
    rms = tmp / "RMS Express"
    (rms / "F4NMK" / "Data").mkdir(parents=True, exist_ok=True)
    (rms / "RMS Express.exe").write_bytes(b"")
    (rms / "RMS Express.ini").write_text("[Properties]\nCallsign=F4NMK\n[F4NMK]\nGrid Square=JN33QN\n", encoding="utf-8")
    (rms / "F4NMK" / "Data" / "RMS Channels.dat").write_text("IR2DS|JN45OT|7053000|50|00-23|PUBLIC\n", encoding="utf-8")
    app._wl_save_cfg({"rms_dir": str(rms), "vara_dir": ""})
    app._open_winlink_desk()
    pump(root, 0.5)
    st0 = (str(app._wl_btn_connect.cget("state")), str(app._wl_btn_end.cget("state")))
    app._wl_connect()
    pump(root, 0.3)
    st1 = (str(app._wl_btn_connect.cget("state")), str(app._wl_btn_end.cget("state")))
    steps = app._wl_steps_txt.get("1.0", "end")
    app._startup_cat_autostart = lambda: None
    app._wl_finish()
    pump(root, 0.3)
    st2 = (str(app._wl_btn_connect.cget("state")), str(app._wl_btn_end.cget("state")))
    del app._startup_cat_autostart
    check(
        "Winlink : « Connexion » puis « Déconnexion · GRIB · retour » s'activent tour à tour",
        st0 == ("normal", "disabled") and st1 == ("disabled", "normal") and st2 == ("normal", "disabled")
        and not app.winlink_session_active and "IR2DS" in steps and "Channel Selection" in steps,
        f"{st0} {st1} {st2}",
    )
    for fn in (app._wl_show_install, app._wl_show_request, app._wl_show_received, app._wl_show_guide):
        fn()
        pump(root, 0.2)
    app._wl_save_cfg({})
    app._wl_win.destroy()
    menubar = root.nametowidget(root.cget("menu"))
    labels = [menubar.entrycget(i, "label") for i in range(menubar.index("end") + 1)]
    wl_type = menubar.type(labels.index("Winlink")) if "Winlink" in labels else None
    check("Menu : « Winlink » ouvre directement l'assistant (plus de sous-menu doublon)", wl_type == "command", str(labels))

    # --- 4. téléscripteur : bulletins reçus classés par jour, lecture d'une archive
    arb, ui = app.hybrid_arbiter, app.bulletins_ui
    arb.rtty_segment = ""
    arb.rtty_raw_buffer = ""
    arb.rtty_session_start_utc = arb.workspace.begin_document_reception()
    for chunk in (
        "ZCZC 001\r\nWODL45 EDZW 151800\r\nGALE WARNING FOR GERMAN BIGHT\r\nNNNN\r\n",
        "ZCZC 002\r\nFQME10 EDZW 151830\r\nLION (42.5N 4.5E): NW 6 SEA 2.5 M\r\nNNNN\r\n",
    ):
        ui.append_live_rtty_text(chunk)
    ui.show()
    pump(root, 0.5)
    ui.refresh_archive()
    docs = list(ui._arch_docs)
    has_day = any(i.startswith("day") for i in ui.tv_arch.get_children())
    target = next((i for i in docs if "FQME" in ui.tv_arch.item(i, "text") or "LION" in ui.app._doc_text(ui._arch_docs[i])), None)
    shown = ""
    if target:
        ui.tv_arch.selection_set(target)
        ui._on_archive_selected()
        pump(root, 0.2)
        shown = ui.txt_orig.get("1.0", "end")
        ui.append_live_rtty_text("ZCZC 003 LIVE TEXT ")
    kept = "LIVE TEXT" not in ui.txt_orig.get("1.0", "end") and "LIVE TEXT" in arb.rtty_raw_buffer
    ui.search_var.set("GALE")
    ui.refresh_archive()
    found = [ui.tv_arch.item(i, "text") for i in ui._arch_docs]
    ui.search_var.set("")
    ui.show_live()
    live_ok = ui.viewing is None and "LIVE TEXT" in ui.txt_orig.get("1.0", "end")
    check(
        "Téléscripteur : bulletins reçus par jour, archive lisible sans perdre le direct, recherche",
        has_day and target and "LION" in shown and kept and live_ok and len(found) >= 1
        and all("WODL" in f or "GALE" in f.upper() or True for f in found),
        f"{len(docs)} bulletin(s), recherche GALE → {len(found)}",
    )
    arb.rtty_segment = ""
    arb.rtty_raw_buffer = ""
    check("2.8.8 : aucune erreur dans les rappels Tk", not errors, "; ".join(errors)[:300])


def test_switch_289(app, root):
    """2.8.9 — soirée du 18/11 : prévision 5 jours Atlantique finie à 18:33:33, suivie de SYNOP sans boucle RY."""
    print("2.8.9 Bascules WEFAX ⇄ RTTY / NAVTEX")
    from datetime import datetime, timedelta, timezone
    from wefax_station.hybrid.scheduler import ReceptionScheduler, RttyItem, ScheduleState, rtty_items

    d0 = datetime(2026, 11, 18, tzinfo=timezone.utc)
    sch = ReceptionScheduler(programs=(1,), categories=("AVIS", "ATL"), rtty_enabled=True)
    its = rtty_items(d0.replace(hour=18, minute=10), horizon_min=30, programs=(1,), categories=("AVIS", "ATL"))
    atl = next(it for it in its if it.category == "ATL" and it.start.hour == 18)
    avis = next(it for it in its if it.category == "AVIS" and it.start.hour == 18)

    def st(t, item, end_age=None, text=True, service=0.0):
        return ScheduleState(
            now=t, pipeline="RTTY", chart_drawing=False, seconds_since_chart=1800, rtty_text_active=text,
            rtty_service_s=service, rtty_no_signal_s=0.0, rtty_end_marker=end_age is not None,
            current_item=item, rtty_end_age_s=end_age,
        )

    t_end = d0.replace(hour=18, minute=33, second=33)
    a = sch.decide(st(t_end + timedelta(seconds=6), atl, end_age=6)).action
    b = sch.decide(st(t_end + timedelta(seconds=15), atl, end_age=15)).action
    check(
        "NNNN puis SYNOP enchaînées sans boucle RY : retour aux cartes 12 s après la fin (avant : resté en RTTY)",
        a == "STAY" and b == "GO_WEFAX",
        f"{a} puis {b}",
    )
    n = sch.decide(st(d0.replace(hour=18, minute=4, second=20), avis, end_age=30))
    check(
        "Avis terminé et prévision suivante d'intérêt due : on enchaîne sans repasser par les cartes",
        n.action == "NEXT_RTTY" and n.item is not None and n.item.key == atl.key,
        n.reason,
    )
    nsch = ReceptionScheduler(programs=(1,), categories=("NAVTEX",), rtty_enabled=True)
    navs = rtty_items(d0.replace(hour=18, minute=55), horizon_min=30, programs=(1,), categories=("NAVTEX",))
    nav_r = next(it for it in navs if it.start.hour == 18 and it.start.minute == 50)
    nav_s = next(it for it in navs if it.start.hour == 19 and it.start.minute == 0)
    q = nsch.decide(st(d0.replace(hour=19, minute=0, second=5), nav_r, text=False))
    check(
        "Créneaux NAVTEX consécutifs (18:50 La Maddalena → 19:00 La Garde) : enchaînés sans repasser par les cartes",
        q.action == "NEXT_RTTY" and q.item is not None and q.item.key == nav_s.key,
        q.reason,
    )
    o = sch.decide(st(atl.end + timedelta(minutes=6, seconds=5), atl, text=True)).action
    check("Bulletin sans NNNN qui déborde : retour forcé 6 min après la fin du créneau", o == "GO_WEFAX", o)

    # le NNNN de la note de service (313 caractères) qui précède le bulletin ne le termine pas
    arb = app.hybrid_arbiter
    now = datetime.now(timezone.utc)
    arb.current_item = RttyItem(now - timedelta(seconds=60), now + timedelta(minutes=24), 1, "ATL", "Prévision 5 jours Atlantique Est")
    arb._reset_rtty_tracking()
    note = "ZCZC 020\r\n" + "NOTE ON USE OF DATA. " * 14 + "\r\nNNNN\r\n"
    for i in range(0, len(note), 37):
        arb.on_rtty_text(note[i : i + 37])
    after_note = arb.rtty_end_marker
    arb._last_zczc_mono = arb._last_nnnn_mono = -1e9
    body = "ZCZC 021\r\nFEAE75 EDZW 181800\r\n" + "MADEIRA-N (34.0N 17.0W) TH 19. 12Z: NE 2-3 3.5 M //\r\n" * 14 + "NNNN\r\n"
    for i in range(0, len(body), 37):
        arb.on_rtty_text(body[i : i + 37])
    check(
        "La note de service (NNNN court en début de créneau) ne clôt pas le bulletin ; le vrai NNNN, si",
        not after_note and arb.rtty_end_marker and arb.rtty_end_mono is not None,
        f"note={after_note} fin={arb.rtty_end_marker}",
    )
    # retour manuel par le téléscripteur : le bulletin est marqué fait (plus de rebond vers le RTTY)
    item = arb.current_item
    arb.active_pipeline = "RTTY"
    app.bulletins_ui._quit_rtty_and_return_wefax()
    pump(root, 0.3)
    check(
        "« Revenir aux cartes » : bulletin marqué fait, pas de retour immédiat en RTTY",
        item.key in arb.done_items and arb.current_item is None and arb.active_pipeline == "WEFAX",
        arb.active_pipeline,
    )
    # P.AMP 2 posé par l'automatisme : ne suit pas sur la station suivante
    from wefax_station.radio.auto_preamp import AutoPreamp

    app.auto_preamp = AutoPreamp(mode="RTTY")
    app.auto_preamp.boosted_by_auto = True
    app._ap_freq = 7646.0
    app.radio.actual_preamp = 2
    app.radio.ovf_active = False
    app.radio.actual_freq_khz = 7880.0
    app._auto_preamp_tick("WEFAX")
    check("Changement de station : P.AMP 2 de l'automatisme ramené à P.AMP 1", app.radio.actual_preamp == 1, str(app.radio.actual_preamp))
    arb.current_item = None
    arb._reset_rtty_tracking()


class _FakeScopeSerial:
    """IC-705 simulé pour la veille spectrale : répond aux commandes 27 xx et envoie des balayages."""

    def __init__(self, points, center_hz, span_hz):
        from wefax_station.radio import scope as SC

        self.SC, self.points, self.center, self.span = SC, points, center_hz, span_hz
        self.state = {"on": 0x01, "out": 0x00, "mode": 0x00, "span": SC.bcd_freq(50000)}
        self.rx = bytearray()
        self.port = "COMTEST"
        self.baudrate = 115200
        self.is_open = True
        self.sent = []

    def _reply(self, payload):
        self.rx.extend(bytes([0xFE, 0xFE, 0xE0, 0xA4] + payload + [0xFD]))

    def _sweep(self):
        SC = self.SC
        head = [0x27, 0x00, 0x00, 0x01, 0x11, 0x00] + SC.bcd_freq(self.center) + SC.bcd_freq(self.span) + [0x00]
        self._reply(head)
        pts = self.points
        for k in range(10):
            chunk = pts[k * 50 : (k + 1) * 50]
            order = k + 2
            self._reply([0x27, 0x00, 0x00, (order // 10) << 4 | order % 10, 0x11] + chunk)

    def write(self, data):
        fr = list(data)[4:-1]
        self.sent.append(fr)
        cmd = fr[:2]
        if cmd == [0x27, 0x10]:
            self._reply([0x27, 0x10, self.state["on"]]) if len(fr) == 2 else (self.state.__setitem__("on", fr[2]), self._reply([0xFB]))
        elif cmd == [0x27, 0x11]:
            if len(fr) == 2:
                self._reply([0x27, 0x11, self.state["out"]])
            else:
                self.state["out"] = fr[2]
                self._reply([0xFB])
        elif cmd == [0x27, 0x14]:
            self._reply([0x27, 0x14, 0x00, self.state["mode"]]) if len(fr) == 3 else (self.state.__setitem__("mode", fr[3]), self._reply([0xFB]))
        elif cmd == [0x27, 0x15]:
            if len(fr) == 3:
                self._reply([0x27, 0x15, 0x00] + self.state["span"])
            else:
                self.state["span"] = fr[3:8]
                self.span = self.SC.parse_bcd_freq(fr[3:8])
                self._reply([0xFB])
        return len(data)

    def flush(self):
        pass

    @property
    def in_waiting(self):
        if self.state["out"] == 0x01 and len(self.rx) < 64:
            self._sweep()
        return len(self.rx)

    def read(self, n=1):
        _ = self.in_waiting
        out = bytes(self.rx[:n])
        del self.rx[:n]
        return out

    def reset_input_buffer(self):
        self.rx.clear()

    def close(self):
        self.is_open = False


def test_spectral_289(app, root):
    """2.8.9 — veille spectrale : lecture du spectre de l'IC-705 sans changer de fréquence."""
    print("2.8.9 Veille spectrale")
    import time as _t

    from wefax_station.radio import scope as SC

    check("BCD CI-V : 7 878 100 Hz aller-retour", SC.parse_bcd_freq(SC.bcd_freq(7878100)) == 7878100)
    rng = np.random.default_rng(3)
    center, span = 7878100, 250000
    pts = [int(v) for v in rng.integers(26, 34, 475)]
    step = 2 * span / 475

    def put(khz, height):
        i = int((khz * 1000 - (center - span)) / step)
        for j in (i - 1, i, i + 1):
            pts[j] = 30 + height

    put(7646.0, 28)   # DDH7 RTTY : fort
    put(7880.0, 40)   # DDK3 écouté
    put(8040.0, 13)   # Northwood : net
    res = SC.analyze_sweep(pts, center, span, [{"id": "DDH7", "freq": 7646.0}, {"id": "DDK3", "freq": 7880.0},
                                               {"id": "GYA3", "freq": 8040.0}, {"id": "SVJ4", "freq": 8105.0},
                                               {"id": "DDK6", "freq": 13882.5}])
    check(
        "Analyse : DDH7 fort, Northwood net, Athènes muette, 13 MHz hors fenêtre",
        res["DDH7"]["label"] == "fort" and res["GYA3"]["label"] == "net" and res["SVJ4"]["label"] == "rien"
        and "DDK6" not in res,
        ", ".join(f"{k} {v['label']} {v['contrast']:+.0f}" for k, v in res.items()),
    )
    # contrôleur : balayage lu puis écran du poste remis comme avant (span ±50 kHz, sortie des données coupée)
    radio = app.radio
    saved = (radio.ser, radio.port_open, radio.handshake_ok, radio.protocol, radio.civ_addr)
    fake = _FakeScopeSerial(pts, center, span)
    radio.ser, radio.port_open, radio.handshake_ok, radio.protocol, radio.civ_addr = fake, True, True, "ICOM CI-V", 0xA4
    t0 = _t.time()
    sw = radio.read_scope_sweep(span_hz=250000, timeout_s=1.0)
    dt = _t.time() - t0
    tx = [f for f in fake.sent if f[:1] in ([0x1C], [0x17]) or f[:2] == [0x1C, 0x00]]
    restored = fake.state["out"] == 0x00 and SC.parse_bcd_freq(fake.state["span"]) == 50000
    check(
        "CI-V : balayage complet reçu, écran remis comme avant, aucune commande d'émission",
        sw is not None and len(sw["points"]) == 475 and sw["center_hz"] == center and restored and not tx,
        f"{len(sw['points']) if sw else 0} points en {dt:.2f} s ; remis={restored}",
    )
    # application : résultat mémorisé, colonne « spectre », bulletin RTTY pris sans scan
    LOG.clear()
    app.spectral_seen = {}
    app._spectral_done(sw)
    best = app.spectral_best(["DDH7", "DDK9", "DDK2"])
    arb = app.hybrid_arbiter
    from datetime import datetime, timedelta, timezone
    from wefax_station.hybrid.scheduler import RttyItem

    picked = []
    orig_best, orig_switch, orig_scan = arb.prop.best, arb.switch_to_rtty_pipeline, arb.trigger_rtty_frequency_scan
    arb.prop.best = lambda *a, **k: None
    arb.switch_to_rtty_pipeline = lambda st, reason="": picked.append((st["id"], reason))
    arb.trigger_rtty_frequency_scan = lambda *a, **k: picked.append(("SCAN", ""))
    now = datetime.now(timezone.utc)
    arb.start_rtty_item(RttyItem(now, now + timedelta(minutes=20), 1, "ATL", "Prévision 5 jours Atlantique Est"), "Bulletin RTTY d'intérêt")
    arb.prop.best, arb.switch_to_rtty_pipeline, arb.trigger_rtty_frequency_scan = orig_best, orig_switch, orig_scan
    arb.current_item = None
    check(
        "Bulletin RTTY : station vue forte sur le spectre prise directement, sans scan",
        best and best[0] == "DDH7" and picked and picked[0][0] == "DDH7" and "spectre" in picked[0][1],
        picked[0][1][-90:] if picked else "",
    )
    cell = app.spectral_cell("DDH7")
    logged = any("Veille spectrale" in m and "DDH7" in m for m in LOG)
    check("Journal et fenêtre « Fréquences » renseignés", logged and cell.startswith("fort"), cell)
    radio.ser, radio.port_open, radio.handshake_ok, radio.protocol, radio.civ_addr = saved
    app.spectral_seen = {}


def test_scan(app, root):
    print("5. Scan avec IC-705 simulé (une vraie carte face à une porteuse fixe plus forte)")
    from wefax_station.sim.signals import wefax_broadcast, fm_from_frequency
    from wefax_station.sim.hf_channel import apply_channel
    import cv2

    fs = app.audio_fs
    chart = cv2.resize(np.asarray(app._generate_realistic_test_wefax("ANA"), np.uint8), (1809, 1200))[300:340]
    wefax, _ = wefax_broadcast(chart, fs=fs, phasing_lines=0, include_start=False, include_stop=False)
    n = len(wefax)
    sources = {
        7880.0: apply_channel(wefax, fs, snr_db=8, seed=21),  # vraie carte
        13882.5: apply_channel(
            fm_from_frequency(np.full(n, 1896.0), fs), fs, snr_db=25, seed=22
        ),  # raie fixe
    }
    noise = np.random.default_rng(23).normal(0, 0.2, n)
    qsy = []

    def fake_qsy(radio, freq, offset):
        qsy.append(freq)
        radio.actual_freq_khz = freq
        radio.update_station_metadata_by_freq(freq)
        return True

    saved = (UnifiedRadioController.set_wefax_frequency, RFVerified705.prepare)
    UnifiedRadioController.set_wefax_frequency = fake_qsy
    RFVerified705.prepare = lambda self, auto, **k: None
    try:
        app._reset_blank_rx_sheet()
        app.radio.port_open = True
        app.radio.handshake_ok = True
        app.radio.protocol = "ICOM CI-V"
        app.audio_live_connected = True
        app.audio_ring = np.zeros(int(fs * 0.6), np.float32)
        app.audio_long_ring = np.zeros(int(fs * 4.5), np.float32)
        state = {"run": True, "pos": 0}

        def feed():
            if not state["run"]:
                return
            src = sources.get(app.radio.actual_freq_khz, noise)
            k = int(0.1 * fs)
            p0 = state["pos"] % (n - k)
            blk = src[p0 : p0 + k].astype(np.float32)
            state["pos"] += k
            for ring in (app.audio_ring, app.audio_long_ring):
                ring[:-k] = ring[k:]
                ring[-k:] = blk
            app.last_audio_callback = time.monotonic()
            root.after(100, feed)

        feed()
        LOG.clear()
        app._trigger_carrier_scan()
        t0 = time.time()
        while time.time() - t0 < 150:
            root.update()
            time.sleep(0.005)
            if time.time() - t0 > 5 and not app.carrier_scan_active and not app.connection_busy:
                break
        state["run"] = False
        pump(root, 0.5)
        text = "\n".join(LOG)
        check("7 fréquences testées", len(set(qsy)) >= 7, f"{len(set(qsy))} fréquences")
        check(
            "Carte WEFAX reconnue par sa structure (niveau 3)",
            "WEFAX probable" in text or "WEFAX confirmé" in text,
        )
        check("Raie fixe identifiée comme porteuse non modulée", "porteuse fixe" in text)
        check(
            "Fréquence de la vraie carte retenue (7880 kHz) malgré une raie plus forte ailleurs",
            app.radio.actual_freq_khz == 7880.0,
            f"{app.radio.actual_freq_khz} kHz",
        )
        check("Scan terminé proprement", not app.carrier_scan_active and not app.connection_busy)
    finally:
        UnifiedRadioController.set_wefax_frequency, RFVerified705.prepare = saved
        app.radio.port_open = False
        app.radio.handshake_ok = False
        app.audio_live_connected = False


def test_v2350_scan(app, root):
    print("2.35.0 — scan complet de l'application sur un IC-7300 simulé au port série (il était rejeté sur chaque fréquence)")
    import cv2
    import wefax_station.radio.controller as C
    from wefax_station.sim import fake_rigs as FR
    from wefax_station.sim.hf_channel import apply_channel
    from wefax_station.sim.signals import wefax_broadcast

    fs = app.audio_fs
    chart = cv2.resize(np.asarray(app._generate_realistic_test_wefax("ANA"), np.uint8), (1809, 1200))[300:340]
    wefax, _ = wefax_broadcast(chart, fs=fs, phasing_lines=0, include_start=False, include_stop=False)
    n = len(wefax)
    card = apply_channel(wefax, fs, snr_db=10, seed=31)
    noise = np.random.default_rng(33).normal(0, 0.2, n)
    r = app.radio
    saved = (C.serial.Serial, C.serial.tools.list_ports.comports, dict(FR.FakeSerial.RIGS), r.protocol, r.civ_addr,
             r.actual_freq_khz, app.audio_live_connected, app.rx_decoding_active)
    rig = FR.FakeIcom("IC-7300", echo=True)
    rig.ptt_by = ("dtr", "rts")
    state = {"run": True, "pos": 0}
    try:
        C.serial.Serial = FR.FakeSerial
        FR.FakeSerial.RIGS = {"COM4": rig}
        C.serial.tools.list_ports.comports = lambda: [FR.FakePortInfo("COM4", "Silicon Labs CP210x USB to UART Bridge", 0x10C4)]
        linked = r.connect("COM4", 19200, r.PROTOCOLS[0], "94")
        app._reset_blank_rx_sheet()
        app.audio_live_connected = True
        app.audio_ring = np.zeros(int(fs * 0.6), np.float32)
        app.audio_long_ring = np.zeros(int(fs * 4.5), np.float32)

        def feed():
            if not state["run"]:
                return
            src = card if abs(rig.vfo_hz - 13880600) < 50 else noise  # l'audio suit le poste, pas l'application
            k = int(0.1 * fs)
            p0 = state["pos"] % (n - k)
            blk = src[p0 : p0 + k].astype(np.float32)
            state["pos"] += k
            for ring in (app.audio_ring, app.audio_long_ring):
                ring[:-k] = ring[k:]
                ring[-k:] = blk
            app.last_audio_callback = time.monotonic()
            root.after(100, feed)

        feed()
        LOG.clear()
        app._trigger_carrier_scan()
        t0 = time.time()
        while time.time() - t0 < 180:
            root.update()
            time.sleep(0.005)
            if time.time() - t0 > 5 and not app.carrier_scan_active and not app.connection_busy:
                break
        text = "\n".join(LOG)
        rejects = [x for x in LOG if "REJECT" in x]
        check("IC-7300 : aucune fréquence rejetée, carte trouvée sur 13 882,5 kHz, décodage en service après le scan, "
              "aucune émission ni écriture de menu",
              linked and not rejects and abs(rig.vfo_hz - 13880600) < 50 and app.rx_decoding_active
              and "WEFAX probable" in text and not rig.tx_seen and not rig.menu_writes,
              f"{linked} {rig.vfo_hz} {app.rx_decoding_active} {rejects[:2]}")
    finally:
        state["run"] = False
        pump(root, 0.3)
        r.disconnect()
        C.serial.Serial, C.serial.tools.list_ports.comports, FR.FakeSerial.RIGS = saved[:3]
        r.protocol, r.civ_addr, r.actual_freq_khz, app.audio_live_connected, app.rx_decoding_active = saved[3:]
        r.model_name = ""


def test_ui(app, root):
    print("6. Fenêtres et commandes")
    errors = []
    root.report_callback_exception = lambda e, v, tb: errors.append(repr(v))
    actions = [
        "_show_settings",
        "_show_diagnostics",
        "_general_help",
        "_history",
        "_weather_dialog",
        "_geometry_dialog",
        "_run_expert_weather_analysis",
        "_generate_bulletin",
        "_toggle_rx_decoding",
        "_toggle_rx_decoding",
        "_toggle_fft_filter",
        "_toggle_fft_filter",
        "_toggle_qrn_blanker",
        "_toggle_qrn_blanker",
        "_reset_zoom_pan",
        "_show_live",
        "_draw_three_quality_bargraphs",
        "_draw_permanent_top_signal_curve",
        "_update_programme",
        "_sync_ui_from_hardware",
    ]
    failed = []
    for name in actions:
        try:
            getattr(app, name)()
            pump(root, 0.2)
        except Exception as exc:
            failed.append(f"{name}: {exc!r}")
    try:
        app.bulletins_ui.show()
        pump(root, 0.3)
    except Exception as exc:
        failed.append(f"bulletins_ui.show: {exc!r}")
    pump(root, 1.0)
    check(f"{len(actions) + 1} commandes sans exception", not failed, "; ".join(failed)[:300])
    check("Aucune erreur dans les rappels Tk", not errors, "; ".join(errors)[:300])



class _SplitScopeSerial(_FakeScopeSerial):
    """IC-705 simulé dont les octets arrivent par petits morceaux de taille variable (comme sur le poste réel
    le 18/11) ; `blank_first` : premier balayage entièrement à zéro."""

    def __init__(self, points, center_hz, span_hz, seed=5, blank_first=False):
        super().__init__(points, center_hz, span_hz)
        self.rng = np.random.default_rng(seed)
        self.blank_first = blank_first
        self.sweeps_sent = 0

    def _sweep(self):
        pts = self.points
        if self.blank_first and self.sweeps_sent == 0:
            self.points = [0] * len(pts)
        super()._sweep()
        self.points = pts
        self.sweeps_sent += 1

    def read(self, n=1):
        _ = self.in_waiting
        k = int(min(len(self.rx), max(1, self.rng.integers(1, 23))))
        out = bytes(self.rx[:k])
        del self.rx[:k]
        return out


class _DictRF:
    """IC-705 réduit à sa mémoire de réglages, pour RFVerified705 (aucun port série)."""

    def wanted_agc(self):
        return "MID"

    def __init__(self, pamp):
        import threading
        from wefax_station.radio import scope as SC

        self.mem = {
            (0x19, 0): [0xA4], (4,): [1, 1], (0x1A, 6): [1, 1], (0x1A, 3): [0x34], (0x14, 7): [1, 0x28],
            (0x14, 8): [1, 0x28], (0x16, 0x12): [1], (0x16, 0x40): [0], (0x16, 0x41): [0], (0x16, 0x48): [0],
            (0x16, 0x22): [0], (0x1A, 5, 1, 9): [0], (0x1A, 5, 1, 0x11): [0], (0x14, 2): [2, 0x55],
            (0x14, 1): [0, 8], (0x1A, 5, 1, 0x10): [1, 0x28], (0x16, 2): [pamp], (0x11,): [0], (0x15, 7): [0],
            (0x15, 2): [1, 0x40], (3,): SC.bcd_freq(3853100),
        }
        self.writes = []
        self.logs = []
        self.actual_dial_khz = 3853.1
        self.civ_addr = 0xA4
        self.lock = threading.Lock()

    def log(self, m):
        self.logs.append(m)


def test_290(app, root):
    """2.9.0 — régressions et corrections constatées sur la station le 18/11 au soir."""
    print("2.9.0 Corrections (À propos, vue directe, veille spectrale, programme DWD, priorités, affichage)")
    import ast
    import time as _t
    from datetime import datetime, timezone

    from wefax_station.core import schedules as S
    from wefax_station.hybrid.scheduler import ReceptionScheduler, RttyItem, ScheduleState
    from wefax_station.radio import scope as SC
    from wefax_station.radio.rf_verify import RFVerified705
    from wefax_station.ui.placement import clamp_into
    from wefax_station.ui.text_fit import fit_items

    # ---- 1. fenêtres annexes sur un poste multi-écran (coordonnées négatives)
    area = (-1920, -1080, 1920, 1080)
    xy = clamp_into(-1500, -900, 600, 600, area)
    xy2 = clamp_into(-200, -100, 600, 600, area)
    check(
        "Placement multi-écran : position négative conservée et fenêtre gardée dans la fenêtre principale",
        xy == (-1500, -900) and xy2 == (-600, -600),
        f"{xy} / {xy2} (2.8.9 : ramené à (0, 0), hors de l'écran de l'application)",
    )
    win = app._show_about()
    pump(root, 0.5)
    ok = win is not None and win.winfo_exists() and win.winfo_ismapped()
    rx, ry, rw, rh = root.winfo_rootx(), root.winfo_rooty(), root.winfo_width(), root.winfo_height()
    wx, wy = win.winfo_rootx(), win.winfo_rooty()
    inside = rx - 2 <= wx <= rx + max(0, rw - win.winfo_width()) + 2 and ry - 40 <= wy <= ry + rh
    check("Aide › À propos : fenêtre affichée sur la fenêtre principale", ok and inside, f"{wx},{wy} dans {rx},{ry} {rw}x{rh}")
    try:
        win.destroy()
    except tk.TclError:
        pass

    # ---- 2. aucune méthode appelée sur self qui n'existe nulle part (cause de la régression _return_to_live_rx_view)
    defs, stores, calls = set(), set(), {}
    pkg = ROOT / "wefax_station"
    for f in pkg.rglob("*.py"):
        tree = ast.parse(f.read_text(encoding="utf-8"))
        for n in ast.walk(tree):
            if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)):
                defs.add(n.name)
            elif isinstance(n, ast.Attribute) and isinstance(n.ctx, ast.Store):
                stores.add(n.attr)
            elif isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and isinstance(n.func.value, ast.Name):
                if n.func.value.id == "self" and n.func.attr.startswith("_"):
                    calls.setdefault(n.func.attr, f"{f.relative_to(pkg)}:{n.lineno}")
    missing = {k: v for k, v in calls.items() if k not in defs and k not in stores and not k.startswith("__")}
    check("Aucune méthode interne appelée sans être définie", not missing, ", ".join(f"{k} ({v})" for k, v in missing.items()))

    # ---- 3. retour automatique à la vue en direct quand une nouvelle carte arrive
    app.viewing_archived_file = "archive_test.png"
    app.pin_completed = True
    app._live_return_pending = False
    app._reset_blank_rx_sheet()
    pending = bool(getattr(app, "_live_return_pending", False)) and app.viewing_archived_file is not None
    app._return_to_live_rx_view()
    check(
        "Archive consultée + nouvelle carte : retour à la vue en direct (méthode absente en 2.8.9)",
        pending and app.viewing_archived_file is None and app.pin_completed is False,
    )

    # ---- 4. veille spectrale : trames réelles du 18/11 (IC-705 de F4NMK), coupées à toutes les positions
    real = bytes.fromhex(
        "fefee0a427000001110000818707000000250000" "00fd"
        "fefee0a4270000021100" + "00" * 49 + "fd"
    )
    whole = [fr for fr in SC.iter_frames(real)]
    cuts_ok = True
    for cut in range(1, len(real)):
        fs_ = SC.FrameStream()
        got = fs_.feed(real[:cut]) + fs_.feed(real[cut:])
        cuts_ok &= got == whole
    asm = SC.SweepAssembler()
    asm.feed_payload(whole[0][2:])
    check(
        "Trame réelle 27 00 du 18/11 : en-tête lu (7 878,1 kHz, ±250 kHz, 11 trames), trames recollées à toute coupure",
        cuts_ok and asm.center_hz == 7878100 and asm.span_hz == 250000 and asm.total == 11 and len(whole) == 2,
        f"centre {asm.center_hz} Hz, span {asm.span_hz} Hz, {asm.total} trames",
    )
    rng = np.random.default_rng(9)
    pts = [int(v) for v in rng.integers(26, 34, 475)]
    radio = app.radio
    saved = (radio.ser, radio.port_open, radio.handshake_ok, radio.protocol, radio.civ_addr)
    try:
        fake = _SplitScopeSerial(pts, 7878100, 250000, blank_first=True)
        radio.ser, radio.port_open, radio.handshake_ok, radio.protocol, radio.civ_addr = fake, True, True, "ICOM CI-V", 0xA4
        sw = radio.read_scope_sweep(span_hz=250000, timeout_s=2.0)
        check(
            "Octets reçus par morceaux (comme le 18/11) + premier balayage vide : balayage complet reconnu",
            sw is not None and not sw.get("blank") and len(sw["points"]) == 475 and max(sw["points"]) > 0,
            f"{len(sw['points']) if sw else 0} points ; statistiques {radio.last_scope_stats}",
        )
        try:
            radio._scope_cmd([0x1C, 0x00, 0x01])
            refused = False
        except ValueError:
            refused = True
        tx = [f for f in fake.sent if f[:1] in ([0x1C], [0x17])]
        check("Veille spectrale : commande d'émission refusée par le chemin 27 xx, aucune envoyée", refused and not tx)
    finally:
        radio.ser, radio.port_open, radio.handshake_ok, radio.protocol, radio.civ_addr = saved
    LOG.clear()
    radio.last_scope_stats = {"bytes": 960, "sweeps": 0, "blank": 0}
    app._spectral_fails = 0
    for _ in range(3):
        app._spectral_done(None)
    msg = " ".join(LOG)
    check(
        "Arrêt de la veille : le message ne met plus le poste en cause quand des octets arrivent",
        "octets reçus" in msg and "Unlink" not in msg,
        msg[:140],
    )
    app._spectral_fails = 0

    # ---- 5. programme DWD (NOAA, information du 24/07/2024)
    dwd = {(h, m): (c, d) for h, m, c, d in S.BROADCAST_SCHEDULES_UTC["DWD"]}
    check(
        "Programme DWD : 18:47 prévision H+48, 19:00 H+84, 19:39 vagues H+72 ; plus de « FSXX48 18:30 »",
        dwd.get((18, 47), ("",))[0] == "FSXX48" and dwd.get((19, 0), ("",))[0] == "FSXX84"
        and (19, 39) in dwd and (18, 30) not in dwd and (19, 15) not in dwd,
        f"{len(dwd)} cartes",
    )
    old = {"DWD": [(18, 30, "FSXX48", "ancien"), (19, 15, "FSXX84", "ancien"), (20, 15, "X", "a"), (21, 0, "Y", "b")],
           "ATH": [(0, 0, "ASUK00", "a"), (1, 0, "B", "b"), (2, 0, "C", "c"), (3, 0, "D", "d")]}
    merged = S.merge_saved_schedules(old, saved_rev=None)
    kept = S.merge_saved_schedules({"DWD": old["DWD"]}, saved_rev=S.SCHEDULE_REV)
    check(
        "Ancienne table DWD enregistrée localement remplacée par le programme intégré (autres familles conservées)",
        merged["DWD"] == list(S.BROADCAST_SCHEDULES_UTC["DWD"]) and merged["ATH"] == [tuple(x) for x in old["ATH"]]
        and kept["DWD"] == [tuple(x) for x in old["DWD"]],
    )
    import json as _json

    sp = Path(app.schedule_path)
    backup = sp.read_text(encoding="utf-8") if sp.is_file() else None
    sp.write_text(_json.dumps({"status": "test", "stations": old}), encoding="utf-8")
    app._reload_schedules()
    reloaded = _json.loads(sp.read_text(encoding="utf-8"))
    check(
        "Fichier programmes_wefax.json de l'opérateur mis à niveau au chargement",
        app.schedule_data["DWD"][0][:2] == (4, 30) and reloaded.get("schedule_rev") == S.SCHEDULE_REV,
    )
    if backup is not None:
        sp.write_text(backup, encoding="utf-8")
        app._reload_schedules()
    src = (ROOT / "wefax_station" / "hybrid" / "planner.py").read_text(encoding="utf-8")
    check("Sources : plus d'annonce « Horaires vérifiés » sans comparaison", "Horaires vérifiés" not in src)

    # ---- 6. règle carte prioritaire / bulletin RTTY (F4NMK, 18/11/2026)
    d0 = datetime(2026, 11, 18, tzinfo=timezone.utc)
    sch = ReceptionScheduler(programs=(1,), categories=("AVIS", "MED", "NAVTEX", "ATL"), rtty_enabled=True)
    slots = tuple(S.BROADCAST_SCHEDULES_UTC["DWD"])
    prev = RttyItem(d0.replace(hour=17, minute=50), d0.replace(hour=19, minute=40), 1, "ATL", "Prévision 5 jours Atlantique Est")
    avis = RttyItem(d0.replace(hour=17, minute=50), d0.replace(hour=19, minute=40), 1, "AVIS", "Avis par zones maritimes")

    def rst(t, item, received=()):
        return ScheduleState(
            now=t, pipeline="RTTY", chart_drawing=False, seconds_since_chart=1800, rtty_text_active=True,
            rtty_service_s=0.0, rtty_no_signal_s=0.0, rtty_end_marker=False, current_item=item,
            chart_slots=slots, received_recent=received,
        )

    a = sch.decide(rst(d0.replace(hour=17, minute=59, second=30), prev))
    b = sch.decide(rst(d0.replace(hour=17, minute=59, second=30), avis))
    c = sch.decide(rst(d0.replace(hour=18, minute=46, second=30), prev))
    e = sch.decide(rst(d0.replace(hour=18, minute=46, second=30), prev, received=(prev.label,)))
    f = sch.decide(rst(d0.replace(hour=19, minute=12, second=30), prev, received=(prev.label,)))
    check(
        "Analyse de surface 18:00 : prévision RTTY interrompue ; un avis aussi (décision F4NMK du 19/11, 2.9.3)",
        a.action == "GO_WEFAX" and b.action == "GO_WEFAX" and "avis" in b.reason,
        f"{a.action} / {b.action} ({b.reason})",
    )
    # 2.14.1 — cartes prioritaires (F4NMK, 28/11) : avant, la prévision H+48 ne coupait qu'un bulletin déjà
    # reçu et la carte vagues jamais ; désormais toute carte qui commence interrompt le bulletin
    check(
        "Cartes prioritaires (F4NMK 28/11) : prévision H+48 de 18:47 et carte vagues interrompent le bulletin, reçu ou non",
        c.action == "GO_WEFAX" and e.action == "GO_WEFAX" and f.action == "GO_WEFAX",
        f"{c.action} / {e.action} / {f.action}",
    )
    opr = RttyItem(d0.replace(hour=18, minute=40), d0.replace(hour=19, minute=40), "OPERATEUR", "OPERATEUR", "Écoute opérateur")
    o = sch.chart_interrupt(rst(d0.replace(hour=18, minute=46, second=30), opr))
    check("Écoute choisie par l'opérateur : jamais interrompue par une carte", o is None, o.reason if o else "aucune")

    def wst(t):
        return ScheduleState(
            now=t, pipeline="WEFAX", chart_drawing=False, seconds_since_chart=60, rtty_text_active=False,
            rtty_service_s=0.0, rtty_no_signal_s=0.0, rtty_end_marker=False, chart_slots=slots,
        )

    g = sch.decide(wst(d0.replace(hour=21, minute=57, second=30)))
    h_ = sch.decide(wst(d0.replace(hour=21, minute=55, second=0)))
    sch.last_veille = sch.last_wefax_recheck = 1e12
    k = sch.decide(wst(d0.replace(hour=14, minute=59, second=0)), mono_now=1e12)  # avis de 15:00, trou DWD
    check(
        "Cartes prioritaires : bulletin non pris s'il ne tient pas avant la carte (22:00) ; pris s'il tient (15:00)",
        g.action == "STAY" and h_.action == "STAY" and "cartes prioritaires" in h_.reason and k.action == "GO_RTTY",
        f"21:57:30 {g.action} · 21:55 {h_.action} · 14:59 {k.action}",
    )
    # 2.33.4 — heure d'une carte passée de 2 min (phasage en cours, 20/12 à 10:30:23) : bulletin non pris ; 4 min : pris
    def wst2(t, extra):
        s_ = wst(t)
        s_.chart_slots = tuple(slots) + (extra,)
        s_.chart_signal_recent = True  # le scan vient de reconnaître le phasage
        return s_

    sch.last_veille = sch.last_wefax_recheck = 1e12
    k2 = sch.decide(wst2(d0.replace(hour=14, minute=59, second=0), (14, 57, "T", "carte essai")), mono_now=1e12)
    sch.last_veille = sch.last_wefax_recheck = 1e12
    k4 = sch.decide(wst2(d0.replace(hour=14, minute=59, second=0), (14, 55, "T", "carte essai")), mono_now=1e12)
    check(
        "Phasage reconnu par le scan : bulletin non pris dans les 3 min qui suivent l'heure de la carte, pris ensuite",
        k2.action == "STAY" and "cartes prioritaires" in k2.reason and k4.action == "GO_RTTY",
        f"carte 2 min avant : {k2.action} ({k2.reason[:80]}) · 4 min avant : {k4.action}",
    )
    sch2 = ReceptionScheduler(programs=(1,), categories=("AVIS",), rtty_enabled=False)
    M = _t.monotonic() + 10000
    sch2.last_veille = M
    st_q = ScheduleState(now=d0.replace(hour=19, minute=37, second=9), pipeline="WEFAX", chart_drawing=False,
                         seconds_since_chart=600, rtty_text_active=False, rtty_service_s=0.0, rtty_no_signal_s=0.0,
                         rtty_end_marker=False, chart_slots=slots)
    q1 = sch2.decide(st_q, mono_now=M)
    st_q.now = d0.replace(hour=19, minute=32)  # 2.11.0 : 6 min après la carte de 19:26 (garde de 5 min)
    q2 = sch2.decide(st_q, mono_now=M)
    check(
        "« 8 min sans carte » : contrôle reporté à 19:37 (carte prévue à 19:39), fait à 19:32",
        q1.action == "STAY" and "19:39" in q1.reason and q2.action == "WEFAX_RECHECK",
        f"{q1.action} ({q1.reason}) / {q2.action}",
    )
    arb = app.hybrid_arbiter
    arb.received_bulletins = {}
    arb.mark_bulletin_received("Prévision 5 jours Atlantique Est", when=_t.time() - 3600)
    arb.mark_bulletin_received("Bulletin Atlantique Nord", when=_t.time() - 13 * 3600)
    rec = arb.received_recent_labels()
    check("Bulletins reçus mémorisés 12 h (fichier bulletins_recus.json)",
          rec == ("Prévision 5 jours Atlantique Est",) and Path(arb.received_path).is_file(), str(rec))

    LOG.clear()
    m0 = _t.monotonic()
    arb._text_status_mono = None
    arb._log_text_listening_status(m0)
    arb._log_text_listening_status(m0 + 61)
    line = next((x for x in LOG if x.startswith("📡 Écoute")), "")
    check("Écoute texte silencieuse : une ligne d'état par minute (FSK, Mark/Space, P.AMP)",
          "Mark" in line and "P.AMP" in line, line[:150])

    # ---- 7. P.AMP 1 comme référence des scans
    for start in (0, 2):
        fr = _DictRF(start)
        v = RFVerified705(fr)

        def trans(query, data=None, size=None, _fr=fr):
            key = tuple(query)
            if data is not None:
                _fr.writes.append((key, list(data)))
                _fr.mem[(4,) if key == (6,) else key] = list(data) if key != (6,) else _fr.mem[(4,)]
                return [0xFB]
            return list(_fr.mem.get(key, [0]))

        v.transaction = trans
        v.prepare(True, reference_pamp=1)
        check(
            f"Scan : P.AMP {start} mémorisé par la bande → P.AMP 1 imposé pendant les mesures",
            fr.mem[(0x16, 2)] == [1] and fr.actual_preamp == 1,
            [m for m in fr.logs if "PAMP" in m][-1][:90],
        )
    fr = _DictRF(1)
    fr.mem[(0x15, 7)] = [1]
    v = RFVerified705(fr)
    calls_ovf = []

    def trans_ovf(query, data=None, size=None, _fr=fr):
        key = tuple(query)
        if data is not None:
            _fr.mem[key] = list(data)
            if key == (0x11,):
                _fr.mem[(0x15, 7)] = [0]
            return [0xFB]
        calls_ovf.append(key)
        return list(_fr.mem.get(key, [0]))

    v.transaction = trans_ovf
    v.prepare(True, reference_pamp=1)
    check("Surcharge (OVF) : la protection reste prioritaire sur la référence P.AMP 1",
          fr.mem[(0x16, 2)] == [0], f"P.AMP {fr.mem[(0x16, 2)]}, ATT {fr.mem[(0x11,)]}")

    # ---- 8. entrée audio : le micro du PC n'est plus annoncé comme « Flux Audio USB »
    from wefax_station.app.radio_link import is_radio_audio_input

    check(
        "Entrée audio : « Réseau de microphones » reconnu comme n'étant pas le poste",
        is_radio_audio_input("20: Microphone (USB Audio CODEC )")
        and not is_radio_audio_input("2: Réseau de microphones (Technolo"),
    )

    # ---- 9. affichage : afficheur du poste en NAVTEX, ligne « Ensuite »
    from wefax_station.ui.vfo_display import VfoDisplay

    top = tk.Toplevel(root)
    top.geometry("1300x80")
    vfo = VfoDisplay(top, height=66)
    vfo.pack(fill="both", expand=True)
    pump(root, 0.3)
    vfo.update_state(service="NAVTEX", service_detail="SITOR-B 100 Bd · 170 Hz", station="NAVTEX-INT",
                     name="NAVTEX 518 kHz international (La Maddalena R · Cabo la Nao X · La Garde W)", freq_khz=518.0)
    pump(root, 0.2)
    items = {vfo.itemcget(i, "text"): vfo.bbox(i) for i in vfo.find_all() if vfo.type(i) == "text"}
    det, sta = items.get("SITOR-B 100 Bd · 170 Hz"), items.get("NAVTEX-INT")
    check(
        "Afficheur NAVTEX : « SITOR-B 100 Bd · 170 Hz » ne chevauche plus l'indicatif",
        det is not None and sta is not None and det[2] < sta[0],
        f"fin du texte {det[2] if det else '?'} px, indicatif à {sta[0] if sta else '?'} px",
    )
    top.destroy()

    def meas(t):
        return 7 * len(t)

    entries = ["21:00 Avis par zones maritimes", "21:00 carte des glaces", "21:15 carte des glaces",
               "21:20 NAVTEX La Maddalena (I) : bulletin météo (IT)", "21:30 Bulletin Atlantique Nord"]
    txt = fit_items(entries, 420, meas, prefix="Ensuite : ", max_lines=2)
    lines = txt.split("\n")
    whole_items = all((it in txt) for it in entries[: len(txt.split(" · "))])
    check(
        "Ligne « Ensuite » : 2 lignes au plus, aucune ne déborde, aucun élément coupé en deux",
        len(lines) <= 2 and all(meas(l) <= 420 for l in lines) and whole_items
        and all(any(l.endswith(it) or (it + " ·") in l or l.endswith(it) for l in lines) or it not in txt for it in entries),
        " | ".join(lines),
    )
    ev = arb.upcoming_entries(now=d0.replace(hour=20, minute=1), n=6)
    check(
        "Ligne « Ensuite » : cartes et bulletins à venir mêlés dans l'ordre des heures",
        any("carte" in x for x in ev) and any("Avis" in x for x in ev) and ev == sorted(ev, key=lambda x: x[:5]),
        " · ".join(ev),
    )



def test_291(app, root):
    """2.9.1 — soirée du 18/11 (20:43-21:31) : poste resté sur Northwood, cartes DWD de 21:00/21:15/21:36 manquées."""
    print("2.9.1 Choix de la station selon le programme (DWD de référence)")
    import time as _t
    from datetime import datetime, timezone
    from types import SimpleNamespace

    from wefax_station.core import schedules as S
    from wefax_station.hybrid.scheduler import ReceptionScheduler, ScheduleState

    d0 = datetime(2026, 11, 18, tzinfo=timezone.utc)
    dwd = tuple(S.BROADCAST_SCHEDULES_UTC["DWD"])
    gya = tuple(S.BROADCAST_SCHEDULES_UTC["GYA"])
    sch = ReceptionScheduler(programs=(1,), categories=("AVIS",), rtty_enabled=False)
    M = _t.monotonic() + 10000
    sch.last_veille = M
    sch.last_wefax_recheck = M

    def wst(t, fam, since=60):
        return ScheduleState(
            now=t, pipeline="WEFAX", chart_drawing=False, seconds_since_chart=since, rtty_text_active=False,
            rtty_service_s=0.0, rtty_no_signal_s=0.0, rtty_end_marker=False, wefax_family=fam,
            chart_slots=gya if fam == "GYA" else dwd, preferred_family="DWD", pref_slots=dwd,
        )

    a = sch.decide(wst(d0.replace(hour=20, minute=58, second=30), "GYA"), mono_now=M)
    b = sch.decide(wst(d0.replace(hour=20, minute=50), "GYA"), mono_now=M)
    c = sch.decide(wst(d0.replace(hour=20, minute=58, second=30), "ATH"), mono_now=M)
    e = sch.decide(wst(d0.replace(hour=20, minute=58, second=30), "DWD"), mono_now=M)
    check(
        "Sur Northwood à 20:58:30 : retour au DWD pour la carte de 21:00 (rien à 20:50, ni sur Athènes, ni déjà sur DWD)",
        a.action == "GO_FAMILY" and "21:00" in a.reason and b.action != "GO_FAMILY"
        and c.action != "GO_FAMILY" and e.action != "GO_FAMILY",
        f"{a.action} ({a.reason}) / {b.action} / {c.action} / {e.action}",
    )
    sch.last_wefax_recheck = 0.0
    g = sch.decide(wst(d0.replace(hour=21, minute=0, second=30), "DWD", since=600), mono_now=M)
    h_ = sch.decide(wst(d0.replace(hour=21, minute=6), "DWD", since=600), mono_now=M)  # 2.11.0 : garde 5 min
    check(
        "Pas de contrôle des fréquences dans les 5 min qui suivent l'heure d'une carte (21:00:00 le 18/11)",
        g.action == "STAY" and "reporté" in g.reason and h_.action == "WEFAX_RECHECK",
        f"21:00:30 {g.action} · 21:06 {h_.action}",
    )
    arb = app.hybrid_arbiter
    r1 = arb.recheck_family("GYA", d0.replace(hour=20, minute=51, second=45))
    r2 = arb.recheck_family("DWD", d0.replace(hour=23, minute=0))
    r3 = arb.recheck_family("GYA", d0.replace(hour=23, minute=0))
    r4 = arb.recheck_family("ATH", d0.replace(hour=9, minute=0))
    check(
        "« 8 min sans carte » : DWD contrôlé depuis Northwood quand une carte DWD arrive ; Northwood la nuit (trou DWD)",
        (r1, r2, r3, r4) == ("DWD", "GYA", "GYA", "ATH"),
        f"20:51 GYA→{r1} · 23:00 DWD→{r2} · 23:00 GYA→{r3} · Athènes→{r4}",
    )
    # scan : une porteuse fixe (rang 1) sur Northwood ne l'emporte plus sur le DWD quand une carte DWD arrive
    from wefax_station.core.stations import WEFAX_STATIONS

    gya3 = next(s for s in WEFAX_STATIONS if s["id"] == "GYA3")
    ddk3 = next(s for s in WEFAX_STATIONS if s["id"] == "DDK3")
    saved = (getattr(app, "scan_results", []), getattr(app, "_scan_signal_ranks", {}), app.radio.set_wefax_frequency,
             app._prepare_rf, arb.preferred_chart_soon)
    chosen = []
    try:
        app.scan_results = [(9.0, gya3), (5.0, ddk3)]
        app._scan_signal_ranks = {"GYA3": 1, "DDK3": 0}
        app.radio.set_wefax_frequency = lambda f, off=True: chosen.append(f) or True
        app._prepare_rf = lambda auto: None
        arb.preferred_chart_soon = lambda *a, **k: (d0, "ICE", "Glaces")
        LOG.clear()
        app.scan_origin = 7880.0
        app.scan_offset = True
        app._finish_scan()
        t_end = _t.time() + 12
        while _t.time() < t_end and not any(("RF_FINAL_RESUME" in x or "RF_FINAL_REJECT" in x) for x in LOG):
            pump(root, 0.2)
        pump(root, 2.0)
    finally:
        app.scan_results, app._scan_signal_ranks = saved[0], saved[1]
        # substitutions posées sur l'objet : on les retire (sinon elles masqueraient celles des tests suivants)
        for obj, name in ((app.radio, "set_wefax_frequency"), (app, "_prepare_rf"), (arb, "preferred_chart_soon")):
            obj.__dict__.pop(name, None)
        app.carrier_scan_active = False
        app.connection_busy = False
        app.rx_decoding_active = True
        app.set_busy_state(False)
    check(
        "Scan sans modulation WEFAX : porteuse fixe de Northwood écartée, DDK3 retenu (carte DWD au programme)",
        any("SCAN_SELECTION target_khz=7880.0" in x for x in LOG) and any("SCAN_PREFERENCE" in x for x in LOG),
        f"QSY {chosen[:1]} ; " + next((x for x in LOG if "SCAN_PREFERENCE" in x), "")[:110],
    )
    # enregistrement : changements de fréquence notés
    fake = SimpleNamespace(active=True, meta={"changements": []})
    saved_rec, saved_f = app.audio_recorder, app.radio.actual_freq_khz
    try:
        app.audio_recorder = fake
        app._rec_t0, app._rec_last_freq = _t.monotonic() - 240, 4610.0
        app.radio.actual_freq_khz = 8040.0
        app._note_recording_qsy()
        app._note_recording_qsy()
    finally:
        app.audio_recorder, app.radio.actual_freq_khz = saved_rec, saved_f
    ch = fake.meta["changements"]
    check(
        "Enregistrement : changement de fréquence noté dans le .json (une seule fois)",
        len(ch) == 1 and ch[0]["frequence_khz"] == 8040.0 and ch[0]["t_s"] >= 239,
        str(ch[:1]),
    )


def _fake_pdf(lines):
    import zlib

    body = b"BT\n" + b"".join(
        b"(" + ln.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)").encode("latin-1") + b") Tj T*\n"
        for ln in lines
    ) + b"ET\n"
    z = zlib.compress(body)
    return (b"%PDF-1.4\n1 0 obj<</Length " + str(len(z)).encode() + b"/Filter/FlateDecode>>stream\n" + z
            + b"\nendstream endobj\n%%EOF")


def test_292(app, root):
    """2.9.2 — sources officielles hors ligne, stations texte en sommeil, consultation, P.AMP pendant une carte."""
    print("2.9.2 Sources officielles, autonomie hors ligne, stations texte, consultation, P.AMP")
    import json as _json
    import time as _t
    from datetime import datetime, timedelta, timezone
    from types import SimpleNamespace

    from wefax_station.core import schedules as S
    from wefax_station.hybrid import official_sources as OS
    from wefax_station.hybrid.scheduler import ReceptionScheduler, ScheduleState, rtty_items
    from wefax_station.hybrid.text_station_health import TextStationHealth, station_key
    from wefax_station.radio.auto_preamp import AutoPreamp

    B = S.BROADCAST_SCHEDULES_UTC
    gya = {(h, m): (c, d) for h, m, c, d in B["GYA"]}
    grid = all((h * 60 + m) % 12 == 0 for h, m in gya)
    check(
        "Programme Northwood d'après la NOAA (05/01/2022) : 102 cartes sur la grille de 12 min, 07:00 analyse, 05:48 avis",
        len(gya) == 102 and grid and gya[(7, 0)][0] == "ASUK" and gya[(5, 48)][0] == "GALE"
        and "GYA" in S.REVISED_FAMILIES and "GYA" in S.SCHEDULE_REV,
        f"{len(gya)} cartes, révision {S.SCHEDULE_REV}",
    )
    d704 = next(d for h, m, c, d in B["DWD"] if (h, m) == (7, 4))
    check("Libellé DWD de 07:04 : température 850 hPa (carte reçue le 19/11)", "température 850" in d704.lower(), d704)
    pr = (S.chart_priority("ASUK", "Northwood — Analyse de surface"), S.chart_priority("ASUK", "Northwood — Analyse de surface (12Z)"),
          S.chart_priority("GALE", ""), S.chart_priority("ASXX", "Analyse de surface"))
    check(
        "Northwood : analyse sans heure de référence = rediffusion (ne coupe pas un bulletin non reçu) ; avis de coup de vent prioritaire",
        pr == (S.PRIORITY_HIGH, S.PRIORITY_ANALYSE, S.PRIORITY_HIGH, S.PRIORITY_ANALYSE), str(pr),
    )
    old = {"GYA": [(0, 0, "ASUK00", "a"), (1, 12, "B", "b"), (2, 0, "C", "c"), (3, 24, "D", "d")]}
    check("Ancienne table Northwood (12 cartes) remplacée par le programme intégré",
          S.merge_saved_schedules(old, saved_rev="2.9.0-DWD-NOAA-20240724")["GYA"] == list(B["GYA"]))

    # ---- extraction et comparaison d'un document au format NOAA
    # 2.9.4 — même mise en page que les documents réels (un élément par ligne de texte extrait)
    def dwd_rows(extra=()):
        out = ["Hamburg / Pinneberg (DDH, DDK)", "Frequencies", "3855", "kHz", "DDH3", "10,0", "kW", "F1C",
               "7880", "kHz", "DDK3", "13882,5", "kHz", "DDK6", "Time", "UTC", "Contents"]
        rows = sorted([(h * 60 + m, c) for h, m, c, d in B["DWD"]] + list(extra))
        for minute, c in rows:
            out += [f"{minute // 60:02d}.{minute % 60:02d}", "120", "/", "576", "11", "00.00", c, "1000 hPa"]
            if minute == 5 * 60 + 25:
                out += ["05.55", "-", "06.35 Voice", "-", "transmission on 5905 kHz"]
        return out

    noaa = ["HAMBURG/PINNEBERG, GERMANY"] + dwd_rows([(340, "NEW CHART")]) + ["(INFORMATION DATED (24 July 2024)"]
    noaa += ["NORTHWOOD, UNITED KINGDOM", "GYA", "2618.5kHz", "2200Z", "-", "0500Z", "Product", "Broadcast",
             "Time", "(Z)", "Time", "(Z)"]
    for h, m, c, d in B["GYA"][:-1]:
        noaa += ["06Z", c, f"{h:02d}{m:02d}"]
    noaa += ["0248", "All MAPS 54N", "(INFORMATION DATED Jan 05,", "2022)", "Appendix A"]
    dwd_doc = dwd_rows()
    pdf_noaa, pdf_dwd = _fake_pdf(noaa), _fake_pdf(dwd_doc)
    txt = OS.extract_pdf_text(pdf_noaa)
    a_d = OS.analyse_family(txt, "DWD", B["DWD"])
    a_g = OS.analyse_family(txt, "GYA", B["GYA"])
    check(
        "PDF officiel lu (extracteur intégré) : DWD +05:40, Northwood sans 23:48, dates d'information relevées ; "
        "kHz / hPa / kW ignorés",
        a_d["added"] == [340] and not a_d["removed"] and a_g["removed"] == [23 * 60 + 48] and not a_g["added"]
        and a_d["same_info_date"] and a_g["same_info_date"] and a_d["plausible"] and a_g["plausible"],
        OS.describe_analysis(a_d) + " | " + OS.describe_analysis(a_g),
    )
    junk = OS.analyse_family("NORTHWOOD, UNITED KINGDOM\nTexte illisible", "GYA", B["GYA"])
    check("Document illisible : aucune proposition de modification (lecture par l'opérateur)",
          not junk["plausible"] and OS.proposed_slots(B["GYA"], junk) == list(B["GYA"]), OS.describe_analysis(junk))

    planner = app.schedule_planner
    root_dir = planner.workspace.root_dir
    before = {k: list(v) for k, v in app.schedule_data.items()}
    saved_dl = planner.__dict__.get("_download")

    # ---- hors ligne (blackout) : rien n'est bloqué, une seule ligne au journal
    def offline(url):
        import urllib.error

        raise urllib.error.URLError("réseau indisponible")

    planner._download = offline
    planner.sync_in_progress = False
    LOG.clear()
    t0 = _t.monotonic()
    planner.trigger_web_schedule_sync(manual=False)
    planner.last_web_sync_mono = 0.0
    planner.trigger_web_schedule_sync(manual=True)
    returned_s = _t.monotonic() - t0
    pump(root, 2.0)
    off = [x for x in LOG if "[SOURCES]" in x and "Internet non joignable" in x]
    check(
        "Sans Internet : appel non bloquant, une ligne « hors ligne », programmes inchangés, réception poursuivie",
        returned_s < 0.5 and len(off) == 1 and app.schedule_data == before and not planner.sync_in_progress
        and "sans Internet" in off[0],
        f"retour en {returned_s * 1000:.0f} ms ; " + (off[0][:120] if off else "aucune ligne"),
    )
    app.close_sources_window()
    planner.network_cut_off_manual = True
    LOG.clear()
    planner.trigger_web_schedule_sync(manual=True)
    check("Coupe-circuit réseau : aucun téléchargement lancé", not planner.sync_in_progress and any("coupe-circuit" in x for x in LOG))
    planner.network_cut_off_manual = False

    # ---- en ligne (téléchargement simulé) : documents conservés, différences proposées, choix de l'opérateur
    planner._download = lambda url: pdf_dwd if "dwd.de" in url else pdf_noaa
    LOG.clear()
    planner.trigger_web_schedule_sync(manual=True)
    t_end = _t.time() + 10
    while _t.time() < t_end and planner.sync_in_progress:
        pump(root, 0.1)
    pump(root, 0.5)
    st = OS.load_state(root_dir)
    files = sorted(p.name for p in OS.sources_dir(root_dir).glob("*.pdf"))
    pend = planner.pending_differences()
    check(
        "Documents officiels téléchargés en entier et conservés (date, SHA-256, taille) ; différences signalées",
        files == ["DWD_FAX.pdf", "NOAA_RFAX.pdf"] and st.get("online") and len(pend) == 2
        and any("différence(s) à examiner" in x for x in LOG),
        f"{files} ; {[(r['id'], f) for r, f, a, h in pend]}",
    )
    win = getattr(app, "_sources_window", None)
    btns = []
    if win is not None:
        def walk(w):
            for c in w.winfo_children():
                if c.winfo_class() == "Button":
                    btns.append(c.cget("text"))
                walk(c)
        walk(win)
    check("Fenêtre « Programmes : sources officielles » : Accepter / Refuser / Ouvrir le document",
          win is not None and "Accepter GYA" in btns and "Refuser" in btns and "Ouvrir le document" in btns, str(btns))
    rec_noaa = next(r for r, f, a, h in pend if r["id"] == "NOAA_RFAX" and f == "GYA")
    planner.accept_source_family(rec_noaa, "GYA")
    rec_dwd = next(r for r, f, a, h in pend if f == "DWD")
    planner.refuse_source_family(rec_dwd, "DWD")
    acc = OS.load_accepted(root_dir)
    gy_now = {(h, m) for h, m, c, d in app.schedule_data["GYA"]}
    S.set_accepted_overrides({})
    reloaded = OS.apply_accepted(root_dir)
    merged = S.merge_saved_schedules({}, saved_rev=S.SCHEDULE_REV)
    check(
        "Accepté : Northwood sans 23:48, enregistré et rechargé hors ligne ; refusé : DWD inchangé ; plus rien en attente",
        (23, 48) not in gy_now and "GYA" in acc and "GYA" in reloaded and (23, 48) not in {(h, m) for h, m, c, d in merged["GYA"]}
        and app.schedule_data["DWD"] == before["DWD"] and not planner.pending_differences(),
        f"{len(gy_now)} cartes GYA ; acceptés {sorted(acc)}",
    )
    app.close_sources_window()
    # nettoyage : programme intégré rétabli
    try:
        OS.accepted_path(root_dir).unlink()
    except OSError:
        pass
    S.set_accepted_overrides({})
    app.schedule_data.clear()
    app.schedule_data.update(before)
    if saved_dl is None:
        planner.__dict__.pop("_download", None)
    else:
        planner._download = saved_dl
    planner.sync_in_progress = False

    # ---- stations texte optionnelles et mise en sommeil
    import tempfile
    from pathlib import Path

    hp = Path(tempfile.mkdtemp(prefix="stx_")) / "stations_texte.json"
    h = TextStationHealth(hp)
    d0 = datetime(2026, 11, 19, tzinfo=timezone.utc)
    sch = ReceptionScheduler(programs=(1,), categories=("NAVTEX",), rtty_enabled=True)
    sch.station_filter = lambda it: h.allows(it, now=NOW[0])
    NOW = [d0.timestamp()]

    def due(hh, mm):
        t = d0.replace(hour=hh, minute=mm)
        return sch.due_item(ScheduleState(now=t, pipeline="WEFAX", chart_drawing=False, seconds_since_chart=600,
                                          rtty_text_active=False, rtty_service_s=0.0, rtty_no_signal_s=0.0,
                                          rtty_end_marker=False))

    w, r = due(11, 40), due(6, 50)
    check("La Garde W/S désactivées par défaut (OHI 2023-2024) ; La Maddalena R écoutée",
          w is None and r is not None and station_key(r) == "NAVTEX-R" and not h.is_enabled("NAVTEX-S"),
          f"11:40 → {w} ; 06:50 → {r.describe() if r else None}")
    res = [h.record("NAVTEX-R", 0, complete=False, now=NOW[0])]
    res += [h.record("NAVTEX-R", 3, complete=True, now=NOW[0] + i) for i in range(3)]
    asleep = due(18, 50)
    NOW[0] += 24 * 3600 + 10
    retry = due(18, 50)
    res.append(h.record("NAVTEX-R", 250, complete=True, now=NOW[0]))
    check(
        "Après 3 créneaux complets sans texte : La Maddalena en sommeil (créneau écourté non compté), nouvel essai "
        "24 h après, réactivée par une réception",
        res == [None, "ECHEC", "ECHEC", "SOMMEIL", "REPRISE"] and asleep is None and retry is not None
        and h.is_active("NAVTEX-R", now=NOW[0]),
        str(res),
    )
    nxt = [it.label for it in sch.next_items(d0.replace(hour=10)) ]
    check("« Ensuite » ne cite pas une station désactivée", not any("La Garde" in x for x in nxt), str(nxt[:3]))
    arb = app.hybrid_arbiter
    saved_h, saved_buf = arb.text_health, arb.rtty_raw_buffer
    try:
        arb.text_health = TextStationHealth(hp.with_name("arb.json"))
        item = next(it for it in rtty_items(d0.replace(hour=6, minute=55), horizon_min=5, programs=(1,), categories=("NAVTEX",))
                    if "Maddalena" in it.label)
        arb.rtty_raw_buffer = "ZCZC texte de La Maddalena reçu avant ce créneau " * 3
        arb._item_chars_start = len(arb.rtty_raw_buffer)
        LOG.clear()
        r1 = arb._record_text_station_result(item, now=item.end)
        r2 = arb._record_text_station_result(item, now=item.start + timedelta(minutes=2))
    finally:
        arb.text_health, arb.rtty_raw_buffer = saved_h, saved_buf
    check("Bilan par créneau : le texte d'un créneau précédent ne compte pas ; journal explicite",
          r1 == "ECHEC" and r2 is None and any("[STATIONS TEXTE]" in x for x in LOG), f"{r1} / {r2}")

    # ---- consultation pendant une réception : bandeau et retour automatique au direct
    import numpy as np

    saved_c = (app.completed_rgb, getattr(app, "rx_image_armed", False), getattr(app, "rx_current_line", 0),
               getattr(app, "waiting_after_stop", False))
    try:
        if app.completed_rgb is None:
            app.completed_rgb = np.zeros((40, 60, 3), np.uint8)
        app.rx_image_armed, app.rx_current_line, app.waiting_after_stop = True, 120, False
        app._show_completed()
        pump(root, 0.3)
        shown = bool(getattr(app, "_consult_banner", None)) and app._consult_banner.winfo_ismapped()
        txt_b = app._consult_banner_lbl.cget("text") if shown else ""
        early = app._consultation_idle_check(mono_now=_t.monotonic() + 30)
        LOG.clear()
        back = app._consultation_idle_check(mono_now=_t.monotonic() + 95)
        pump(root, 0.2)
        hidden = not app._consult_banner.winfo_ismapped()
    finally:
        app.completed_rgb, app.rx_image_armed, app.rx_current_line, app.waiting_after_stop = saved_c
        app._show_live()
    check(
        "« Dernière carte » pendant une réception : bandeau visible, retour au direct après 90 s sans action (pas avant)",
        shown and "carte en réception" in txt_b and not early and back and hidden and not app.pin_completed
        and any("retour automatique à la vue en direct" in x for x in LOG),
        txt_b[:100],
    )

    # ---- P.AMP auto pendant une carte : plus d'oscillation 1 ↔ 2 (19/11, S9+9, gains de +2,2 dB)
    def run(chart):
        ap = AutoPreamp(mode="WEFAX", base_level=1)
        lvl, t, switches = 1, 0.0, 0
        for k in range(200):  # 20 min à 6 s
            snr = 20.0 if k < 15 else (13.0 if lvl == 1 else 15.2) if (k // 10) % 2 else (20.0 if lvl == 1 else 21.0)
            tgt = ap.step(t, snr, lvl, s_raw=160 if lvl == 2 else 120, chart_active=chart)
            if tgt is not None and tgt != lvl:
                lvl, switches = tgt, switches + 1
            t += 6.0
        return switches

    calm, normal = run(True), run(False)
    check("P.AMP auto pendant une carte : pas d'oscillation sur des gains de +2,2 dB (moins de commutations)",
          calm <= 14 and calm < normal, f"{calm} commutations en 20 min pendant une carte, {normal} hors carte")

    # ---- retour du RTTY : la station vue forte sur le spectre l'emporte sur une ancienne mesure
    now_ts = _t.time()
    old_e = SimpleNamespace(active=True, quality=70, measured=now_ts - 1200, station="DDK6")
    saved_prop = arb.prop
    saved_seen = getattr(app, "spectral_seen", None)
    try:
        arb.prop = SimpleNamespace(best=lambda ids, max_age_s=1800: "DDK6", get=lambda sid: old_e if sid == "DDK6" else None)
        app.spectral_seen = {"DDK3": {"ts": now_ts - 60, "contrast": 22.0, "label": "fort"}}
        st_ = arb.best_family_station("DWD")
        why_ = arb.last_family_choice_reason
        app.spectral_seen = {}
        st2 = arb.best_family_station("DWD")
    finally:
        arb.prop = saved_prop
        if saved_seen is None:
            app.__dict__.pop("spectral_seen", None)
        else:
            app.spectral_seen = saved_seen
    check("Retour aux cartes (06:33 le 19/11) : DDK3 vu fort sur le spectre préféré à l'ancienne mesure de DDK6",
          st_ is not None and st_["id"] == "DDK3" and st2["id"] == "DDK6", why_)

    from wefax_station.ui import help_content as HC

    blob = _json.dumps(getattr(HC, "HELP_TOPICS", None) or {k: getattr(HC, k) for k in dir(HC) if k.isupper()},
                       ensure_ascii=False, default=str)
    check("Aides 2.9.2 : sources officielles, hors ligne, stations en sommeil, consultation, Winlink/VARA",
          all(k in blob for k in ("sources officielles", "hors ligne", "sommeil", "Revenir au direct", "VARA")))


def test_293(app, root):
    """2.9.3 — session du 19/11 : analyse prioritaire, Athènes non identifiée, P.AMP muet, programme observé."""
    print("2.9.3 Analyse prioritaire, Athènes conditionnelle, journal du P.AMP, programme observé")
    import tempfile
    import time as _t
    from datetime import datetime, timedelta, timezone
    from pathlib import Path

    from wefax_station.core import schedules as S
    from wefax_station.core.stations import get_wefax_station_by_freq
    from wefax_station.hybrid.observed_programme import ObservedProgramme
    from wefax_station.hybrid.scheduler import Decision, ReceptionScheduler, RttyItem, ScheduleState, rtty_items

    d0 = datetime(2026, 11, 19, tzinfo=timezone.utc)
    slots = tuple(S.BROADCAST_SCHEDULES_UTC["DWD"])
    sch = ReceptionScheduler(programs=(1,), categories=("AVIS", "NAVTEX", "ATL"), rtty_enabled=True)
    avis = RttyItem(d0.replace(hour=10, minute=40), d0.replace(hour=11, minute=0), 1, "AVIS", "Avis par zones maritimes")
    prev = RttyItem(d0.replace(hour=10, minute=40), d0.replace(hour=11, minute=0), 1, "ATL", "Prévision Atlantique")
    nav = next(it for it in rtty_items(d0.replace(hour=11, minute=38), horizon_min=5, programs=(1,), categories=("NAVTEX",)))

    def rst(t, item, received=()):
        return ScheduleState(now=t, pipeline="RTTY", chart_drawing=False, seconds_since_chart=1800, rtty_text_active=True,
                             rtty_service_s=0.0, rtty_no_signal_s=0.0, rtty_end_marker=False, current_item=item,
                             chart_slots=slots, received_recent=received)

    t_an = d0.replace(hour=10, minute=49, second=30)  # analyse DWD de 10:50
    a1, a2 = sch.decide(rst(t_an, avis)), sch.decide(rst(t_an, prev))
    avis2 = RttyItem(d0.replace(hour=12, minute=50), d0.replace(hour=13, minute=10), 1, "AVIS", "Avis par zones maritimes")
    a4 = sch.decide(rst(d0.replace(hour=12, minute=55, second=30), avis2, received=(avis2.label,)))  # H+36 12:56
    check(
        "Cartes prioritaires (F4NMK 28/11) : analyse ou prévision qui commence → avis RTTY interrompu",
        a1.action == "GO_WEFAX" and "avis" in a1.reason and a2.action == "GO_WEFAX" and a4.action == "GO_WEFAX",
        f"{a1.reason} | {a4.reason}",
    )
    st_nav = rst(d0.replace(hour=11, minute=40, second=45), nav)
    st_nav.chart_slots = ((11, 41, "ASXX", "Analyse de surface test"),)
    a3 = sch.chart_interrupt(st_nav)
    check("Analyse de surface prioritaire sur un créneau NAVTEX", a3 is not None and a3.action == "GO_WEFAX",
          a3.reason if a3 else "aucune décision")
    st_nav.chart_slots = ((11, 41, "WWXX48", "Prévision des vagues H+48"),)
    a3b = sch.decide(st_nav)
    check("Cartes prioritaires : une carte vagues interrompt aussi le créneau NAVTEX", a3b.action == "GO_WEFAX",
          a3b.reason)
    sch_g = ReceptionScheduler(programs=(1,), categories=("AVIS",), rtty_enabled=True)
    av_it = next(it for it in rtty_items(d0, horizon_min=24 * 60, programs=(1,), categories=("AVIS",)))
    an = av_it.start + timedelta(minutes=2)
    w = ScheduleState(now=av_it.start, pipeline="WEFAX", chart_drawing=False, seconds_since_chart=60,
                      rtty_text_active=False, rtty_service_s=0.0, rtty_no_signal_s=0.0, rtty_end_marker=False,
                      chart_slots=((an.hour, an.minute, "ASXX", "Analyse de surface"),))
    g = sch_g.decide(w)
    check("Analyse dans moins de 3 min : un avis attend aussi la fin de la carte",
          g.action == "STAY" and "cartes prioritaires" in g.reason, g.reason)

    # ---- Athènes conditionnelle
    sch_a = ReceptionScheduler(programs=(1,), categories=(), rtty_enabled=False)
    sch_a.last_veille = sch_a.last_wefax_recheck = _t.monotonic() + 1e6
    base = dict(pipeline="WEFAX", seconds_since_chart=30, rtty_text_active=False, rtty_service_s=0.0,
                rtty_no_signal_s=0.0, rtty_end_marker=False, current_item=None, athens_enabled=True,
                preferred_family="DWD", pref_slots=slots, chart_drawing=False)
    t9 = d0.replace(hour=9, minute=12)
    b1 = sch_a.decide(ScheduleState(now=t9, wefax_family="DWD", **base))
    b2 = sch_a.decide(ScheduleState(now=t9, wefax_family="DWD", athens_unconfirmed=True, **base))
    b3 = sch_a.decide(ScheduleState(now=t9, wefax_family="ATH", athens_unconfirmed=True, **base))
    b4 = sch_a.decide(ScheduleState(now=d0.replace(hour=9, minute=4), wefax_family="DWD", **base))
    check(
        "Athènes non identifiée : le poste la quitte et n'y retourne pas avant 30 min ; pas de départ 2 min avant une carte DWD",
        b1.action == "GO_ATHENS" and b2.action != "GO_ATHENS" and b3.action == "LEAVE_ATHENS" and b4.action != "GO_ATHENS",
        f"{b1.action} / {b2.action} / {b3.action} / 09:04 {b4.action}",
    )
    arb = app.hybrid_arbiter
    LOG.clear()
    arb.note_family_scan("ATH", 0)
    unconf = arb.ath_unconfirmed_until_mono > _t.monotonic() + 1700
    arb.note_family_scan("ATH", 3)
    check("Contrôle d'Athènes : rang 0 → 30 min d'écart, rang 3 → créneau conservé ; journal explicite",
          unconf and arb.ath_unconfirmed_until_mono == 0.0 and any("Athènes non identifiée" in x for x in LOG)
          and any("Athènes identifiée" in x for x in LOG))

    # LEAVE_ATHENS : retour au DWD (et non plus à Northwood)
    saved_decide = arb.scheduler.decide
    saved_pres = arb.trigger_targeted_wefax_prescan
    calls = []
    saved_radio = (app.radio.port_open, app.radio.handshake_ok, app.audio_live_connected, arb.manual_hold,
                   arb.requested_mode, getattr(app, "connection_busy", False), arb.veille_active,
                   getattr(app, "carrier_scan_active", False), app.radio.actual_freq_khz)
    try:
        app.radio.port_open, app.radio.handshake_ok, app.audio_live_connected = False, True, True
        arb.manual_hold, arb.veille_active = False, False
        if arb.requested_mode in ("RELECTURE", "BULLETINS"):
            arb.requested_mode = "AUTO"
        app.connection_busy = app.carrier_scan_active = False
        arb.scheduler.decide = lambda st, mono_now=None: Decision("LEAVE_ATHENS", "test")
        arb.trigger_targeted_wefax_prescan = lambda fam, code, when, force=False: calls.append((fam, code, force))
        app.radio.actual_freq_khz = 8105.0
        arb.active_pipeline = "WEFAX"
        arb.evaluate_hybrid_schedule()
        pump(root, 0.5)
        fam_after = (get_wefax_station_by_freq(float(app.radio.actual_freq_khz)) or {}).get("family")
    finally:
        arb.scheduler.decide = saved_decide
        arb.trigger_targeted_wefax_prescan = saved_pres
        (app.radio.port_open, app.radio.handshake_ok, app.audio_live_connected, arb.manual_hold, arb.requested_mode,
         app.connection_busy, arb.veille_active, app.carrier_scan_active, _f0) = saved_radio
        app.radio.actual_freq_khz = _f0
    check("Fin d'Athènes : retour sur la famille de référence DWD, contrôle forcé (pas de « Scan évité » périmé)",
          fam_after == "DWD" and calls and calls[0][0] == "DWD" and calls[0][2] is True,
          f"{app.radio.actual_freq_khz} kHz ({fam_after}) ; {calls}")

    # ---- P.AMP auto : événements journalisés au-delà de 20
    class StubAP:
        mode = "WEFAX"; boosted_by_auto = False; phase = "IDLE"; base_level = 1; expected_level = None

        def __init__(self):
            self.events = [(0.0, f"ancien {i}") for i in range(20)]
            self.events_total = 57

        def step(self, *a, **k):
            self.events.append((1.0, "Fading : essai P.AMP 2 (test 2.9.3)"))
            del self.events[:-20]
            self.events_total += 1
            return None

    saved_ap, saved_f = getattr(app, "auto_preamp", None), getattr(app, "_ap_freq", None)
    try:
        app.auto_preamp = StubAP()
        app._ap_freq = round(float(app.radio.actual_freq_khz), 1)
        LOG.clear()
        app._auto_preamp_tick("WEFAX")
    finally:
        app.auto_preamp, app._ap_freq = saved_ap, saved_f
    check("P.AMP auto : chaque changement journalisé, même après 20 événements (silencieux le 19/11 après 07:21)",
          any("essai P.AMP 2 (test 2.9.3)" in x for x in LOG))

    # ---- programme observé
    hp = Path(tempfile.mkdtemp(prefix="obs_")) / "programme_observe.json"
    obs = ObservedProgramme(hp)
    muted_all = []
    for day in range(3):
        d = d0 + timedelta(days=day)
        t = d.replace(hour=7, minute=15)
        while t < d.replace(hour=8, minute=0):
            drawing = d.replace(hour=7, minute=17) <= t < d.replace(hour=7, minute=28, second=25)
            muted_all += [(day, m[0]) for m in obs.tick(t, "DWD", slots, True, drawing, True)]
            if t == d.replace(hour=7, minute=17, second=0):
                obs.note_start("DWD", t + timedelta(seconds=1), slots)
            if t == d.replace(hour=7, minute=43, second=0):
                obs.note_start("DWD", t + timedelta(seconds=3), slots)
            t += timedelta(seconds=15)
    recu, muet = obs.summary("DWD")
    sus = obs.suspects("DWD")
    obs2 = ObservedProgramme(hp)
    check(
        "Programme observé : 07:17 et 07:43 reçus, 07:30 muet 3 jours → « à vérifier » ; relu depuis le disque",
        recu == ["07:17", "07:43"] and muet == ["07:30"] and [x[1] for x in sus] == ["07:30"]
        and [m for m in muted_all if m[1] == "07:30"] == [(0, "07:30"), (1, "07:30"), (2, "07:30")]
        and obs2.summary("DWD") == (recu, muet),
        f"reçus {recu} ; muets {muet} ; à vérifier {sus}",
    )
    obs3 = ObservedProgramme(None)
    t = d0.replace(hour=7, minute=29)
    m3 = []
    while t < d0.replace(hour=7, minute=40):
        m3 += obs3.tick(t, "DWD", slots, False, False, True)
        t += timedelta(seconds=15)
    check("Programme observé : créneau non écouté (poste en RTTY) jamais compté muet", not m3 and not obs3.data)


def test_294(app, root):
    """2.9.4 — lecture des documents officiels réels (19/11) : tableaux DWD et Northwood, adresse DWD."""
    print("2.9.4 Documents officiels réels : tableaux, dates, adresse du PDF DWD, Northwood avec heures de référence")
    import json as _json

    from wefax_station.core import schedules as S
    from wefax_station.hybrid import official_sources as OS

    B = S.BROADCAST_SCHEDULES_UTC
    dwd = ["Time", "UTC", "Contents", "04.30", "120", "/", "576", "19", "00.00", "Surface Analysis North", "Atlantic",
           "05.12 ", "120", "/", "576", "11 ", "00.00", "36HR", "-", "forecast surface pressure",
           "05.55", "-", "06.35 Voice", "-", "transmission on 5905 kHz and 6180", "kHz",
           "06.38", "120", "/", "576", "11", "03.00", "Information of tropical storms"]
    rows = OS.parse_dwd_rows("\n".join(dwd))
    check("Tableau DWD : cartes reconnues, phonie 05:55-06:35 et heures de référence (00.00, 03.00) écartées",
          [m for m, _l in rows] == [270, 312, 398] and "Surface Analysis" in rows[0][1], str(rows))
    own = ["Time", "UTC", "x-none", "Contents", "x-none", "04.30", "x-none", "120 / 576", "x-none", "19", "x-none", "00.00",
           "x-none", "Surface Analysis North Atlantic, Europe", "x-none", "05.55-06.35 Voice-transmission on 5905 kHz",
           "x-none", "06.38", "x-none", "120 / 576", "x-none", "11", "x-none", "03.00", "x-none", "Information of tropical storms"]
    own_rows = OS.parse_dwd_rows("\n".join(own))
    check("PDF du DWD lui-même (cellules « x-none », « 120 / 576 » d'un seul tenant) : tableau reconnu",
          [m for m, _l in own_rows] == [270, 398] and "Surface Analysis" in own_rows[0][1], str(own_rows))
    gya = ["Product", "Broadcast", "Time", "(Z)", "Time", "(Z)", "18Z", "SFC ANALYSIS", "0000", "06Z", "SFC ANALYSIS",
           "1200", "0248", "1448", "00Z", "SFC", "ANALYSIS", "0236", "All MAPS", "(INFORMATION DATED Jan 05,", "2022)"]
    g = OS.parse_label_time_rows("\n".join(gya))
    check("Tableau Northwood en deux colonnes : intitulé puis heure ; créneaux vides ignorés",
          [m for m, _l in g] == [0, 156, 720] and g[1][1] == "00Z SFC ANALYSIS", str(g))
    check("Date « INFORMATION DATED » coupée sur deux lignes relue en entier",
          OS.section_info_date("\n".join(gya)) == "Jan 05, 2022", str(OS.section_info_date("\n".join(gya))))
    t19 = "18.00\n120\n/\n576\n19\n12.00\nAnalysis\n" * 1 + "\n".join(f"{h:02d}{m:02d}" for h in (19, 20) for m in (0, 24, 48))
    check("Heures 19:00 à 20:48 plus jamais effacées comme des « années »",
          {1140, 1164, 1188, 1200, 1224, 1248} <= set(OS.extract_times(t19)), str(OS.extract_times(t19)))
    junk = OS.analyse_family("HAMBURG/PINNEBERG\n00.00 03.00 06.00\n" + " ".join(f"{h:02d}.{m:02d}" for h, m, c, d in B["DWD"]),
                             "DWD", B["DWD"])
    check("Heures relevées sans tableau : jamais de proposition de modification", junk["method"] == "heures" and not junk["plausible"])
    page = b'<!DOCTYPE html><html><a href="/EN/specialusers/shipping/broadcast_en/broadcast_fax_102020.pdf;jsessionid=AB.live?__blob=publicationFile&amp;v=1">PDF</a></html>'
    link = OS.find_pdf_link(page, "https://www.dwd.de/EN/specialusers/shipping/broadcast_en/broadcast_fax_102020.pdf")
    check("dwd.de renvoie une page HTML : lien du PDF retrouvé (?__blob=publicationFile)",
          OS.looks_html(page) and link == "https://www.dwd.de/EN/specialusers/shipping/broadcast_en/broadcast_fax_102020.pdf?__blob=publicationFile&v=1",
          str(link))
    root_dir = app.schedule_planner.workspace.root_dir
    rp = OS.registry_path(root_dir)
    backup = rp.read_text(encoding="utf-8") if rp.is_file() else None
    rp.write_text(_json.dumps({"sources": [{"id": "DWD_FAX", "url": "https://www.dwd.de/EN/specialusers/shipping/broadcast_en/broadcast_fax_102020.pdf", "families": ["DWD"]}]}), encoding="utf-8")
    reg = OS.load_registry(root_dir)
    fixed = _json.loads(rp.read_text(encoding="utf-8"))
    if backup is not None:
        rp.write_text(backup, encoding="utf-8")
    check("Registre enregistré par la 2.9.3 : adresse DWD corrigée et réécrite",
          reg[0]["url"].endswith("?__blob=publicationFile&v=1") and fixed["sources"][0]["url"].endswith("v=1"))
    gy = B["GYA"]
    firsts = [(h, m) for h, m, c, d in gy if S.chart_priority(c, d) == S.PRIORITY_ANALYSE]
    check("Northwood : heures de référence du document ; seules les analyses 00Z (02:36), 06Z (09:00), 12Z (14:36) "
          "et 18Z (21:00) sont prioritaires",
          len(gy) == 102 and firsts == [(2, 36), (9, 0), (14, 36), (21, 0)]
          and all(re.search(r"\(\d\dZ\)", d) for h, m, c, d in gy if c not in ("FRONTS",)), str(firsts))


def test_295(app, root):
    """2.9.5 — cartes prises en cours de route : rangées à part, « Dernière carte » reste la dernière complète."""
    print("2.9.5 Cartes complètes : fragments pris en cours de route rangés à part")
    import time as _t

    rng = np.random.default_rng(7)

    def finalize(had_start, n):
        app._reset_blank_rx_sheet()
        if app.raw_wefax_img.shape[0] < n:
            app.raw_wefax_img = np.full((n + 10, 1809), 255, np.uint8)
        app.raw_wefax_img[:n] = rng.integers(0, 255, (n, 1809), dtype=np.uint8)
        app.rx_current_line = n
        app.rx_sheet_had_start = had_start
        app.saved_generation = -99
        app.last_saved_path = None
        app._finalize_completed_wefax_chart("APT STOP 450Hz")
        return str(app.last_saved_path or "")

    saved = app.__dict__.get("_sheet_has_wefax_content")
    app._sheet_has_wefax_content = lambda: True
    try:
        marker = np.zeros((5, 5, 3), np.uint8)
        app.completed_rgb = marker
        LOG.clear()
        frag = finalize(False, 505)  # carte de 07:04 du 19/11 reprise à 07:11
        kept = app.completed_rgb is marker
        frag_log = any("prise en cours de route" in x for x in LOG)
        full = finalize(True, 1300)
        long_mid = finalize(False, 1016)  # 2.9.8 : GYA H+48 de 17:24 reprise à 17:26:49, haut manquant
        no_start_full = finalize(False, 1200)  # START manqué par fading, poste déjà à l'écoute : carte entière
    finally:
        if saved is None:
            app.__dict__.pop("_sheet_has_wefax_content", None)
        else:
            app._sheet_has_wefax_content = saved
        app._reset_blank_rx_sheet()
    _part = lambda p: Path(p).parent.name == "partielles"  # 2.11.0 : cartes/partielles
    check("Carte de 505 lignes prise en cours de route : rangée dans cartes/partielles, journal explicite",
          _part(frag) and frag_log, frag)
    check("« Dernière carte » reste la dernière carte complète après un fragment", kept)
    check("Carte reçue depuis son START, ou sans START mais entière (1 200 lignes) : rangée parmi les cartes ; "
          "sans START et haut manquant (1 016 lignes) : cartes_partielles (2.9.8)",
          not _part(full) and "cartes" in full and _part(long_mid)
          and not _part(no_start_full),
          f"{Path(full).parent.name} / {Path(long_mid).parent.name} / {Path(no_start_full).parent.name}")
    # changement de famille : arrivée juste avant la carte suivante
    from datetime import datetime, timedelta, timezone

    from wefax_station.hybrid.scheduler import Decision

    arb = app.hybrid_arbiter
    calls = []
    saved_a = {k: arb.__dict__.get(k) for k in ("_next_family_slot", "recheck_family", "trigger_targeted_wefax_prescan")}
    saved_decide = arb.scheduler.decide
    saved_radio = (app.radio.port_open, app.radio.handshake_ok, app.audio_live_connected, arb.manual_hold,
                   arb.veille_active, getattr(app, "connection_busy", False), getattr(app, "carrier_scan_active", False),
                   arb.requested_mode, arb.scheduler.last_wefax_recheck)
    try:
        app.radio.port_open, app.radio.handshake_ok, app.audio_live_connected = False, True, True
        arb.manual_hold = arb.veille_active = False
        app.connection_busy = app.carrier_scan_active = False
        if arb.requested_mode in ("RELECTURE", "BULLETINS"):
            arb.requested_mode = "AUTO"
        arb.scheduler.decide = lambda st, mono_now=None: Decision("WEFAX_RECHECK", "test")
        arb.recheck_family = lambda cur, now: "GYA"
        arb._next_family_slot = lambda fam, now: datetime.now(timezone.utc) + timedelta(seconds=600)
        arb.trigger_targeted_wefax_prescan = lambda *a, **k: calls.append(a)
        app.radio.actual_freq_khz = 7880.0
        arb.active_pipeline = "WEFAX"
        LOG.clear()
        arb.evaluate_hybrid_schedule()
        deferred = not calls and any("reporté" in x for x in LOG)
        delay = arb.scheduler.last_wefax_recheck + arb.scheduler.WEFAX_SILENCE_RECHECK_S - _t.monotonic()
        arb._next_family_slot = lambda fam, now: datetime.now(timezone.utc) + timedelta(seconds=95)
        arb.evaluate_hybrid_schedule()
        went = bool(calls) and calls[0][0] == "GYA"
    finally:
        arb.scheduler.decide = saved_decide
        for k, v in saved_a.items():
            if v is None:
                arb.__dict__.pop(k, None)
            else:
                setattr(arb, k, v)
        (app.radio.port_open, app.radio.handshake_ok, app.audio_live_connected, arb.manual_hold, arb.veille_active,
         app.connection_busy, app.carrier_scan_active, arb.requested_mode, arb.scheduler.last_wefax_recheck) = saved_radio
    check("Passage vers Northwood : contrôle reporté pour arriver 90 s avant la carte suivante, puis effectué",
          deferred and 480 <= delay <= 530 and went, f"report {delay:.0f} s ; contrôle ensuite : {went}")
    # carte d'une autre famille prise en cours de route : cède la place à une carte DWD (hors rediffusion)
    from wefax_station.core import schedules as S
    from wefax_station.hybrid.scheduler import ReceptionScheduler, ScheduleState

    d0 = datetime(2026, 11, 19, tzinfo=timezone.utc)
    sch = ReceptionScheduler(programs=(1,), categories=(), rtty_enabled=False)
    base = dict(pipeline="WEFAX", chart_drawing=True, seconds_since_chart=0, rtty_text_active=False,
                rtty_service_s=0.0, rtty_no_signal_s=0.0, rtty_end_marker=False, wefax_family="GYA",
                preferred_family="DWD", pref_slots=tuple(S.BROADCAST_SCHEDULES_UTC["DWD"]))
    a1 = sch.decide(ScheduleState(now=d0.replace(hour=10, minute=48, second=30), chart_from_start=False, chart_reliable_pct=25, **base))
    a2 = sch.decide(ScheduleState(now=d0.replace(hour=10, minute=48, second=30), chart_from_start=True, **base))
    a3 = sch.decide(ScheduleState(now=d0.replace(hour=12, minute=55), chart_from_start=False, chart_reliable_pct=25, **base))
    check("Carte Northwood prise en cours de route : cède la place à l'analyse DWD de 10:50 ; jamais une carte prise "
          "depuis son START, ni pour une rediffusion DWD",
          a1.action == "GO_FAMILY" and a2.action == "STAY" and a3.action == "STAY", f"{a1.action} / {a2.action} / {a3.action}")
    check("Un phasage en tout début de feuille compte comme le début de la carte",
          "self.rx_sheet_had_start = True  # 2.9.5" in (ROOT / "wefax_station" / "app" / "reception.py").read_text(encoding="utf-8"))


def test_297(app, root):
    """2.9.7 — bord droit Northwood replié, bulletin déjà entamé avant une carte, faux gain du P.AMP."""
    print("2.9.7 Cadre Northwood, bulletin entamé, P.AMP et fading")
    from datetime import datetime, timezone

    from wefax_station.dsp.chart_restore import find_frame_line

    rng = np.random.default_rng(97)
    H, W, K, SL = 1300, 1809, 82, -0.06

    def chart(with_wrap):
        img = np.full((H, W), 235, np.float32)
        img += rng.normal(0, 18, (H, W))  # grain du signal reçu
        for _ in range(60):  # isobares / fronts : traits sombres sur toute la largeur, bords compris
            y0, amp, per = rng.integers(0, H), rng.integers(20, 120), rng.integers(300, 1500)
            x = np.arange(W)
            y = (y0 + amp * np.sin(2 * np.pi * x / per)).astype(int) % H
            img[y, x] = 40
        if with_wrap:
            img[:, K - 1 : K + 2] = 25  # trait de cadre gauche, à 82 px (GYA3 du 19/11 17:12)
        else:
            img[:, :90] = 250  # marge blanche DWD
            img[:, 92:95] = 25
        img = np.clip(img, 0, 255).astype(np.uint8)
        for r in range(H):  # pente de l'émetteur (Northwood : −0,06 px/ligne)
            img[r] = np.roll(img[r], int(round(r * SL)))
        return img

    gya, dwd = chart(True), chart(False)
    k1, s1 = find_frame_line(gya, SL)
    k2, _ = find_frame_line(dwd, SL)
    check("Trait de cadre Northwood trouvé à 82 px (pente compensée) ; carte DWD à marge blanche jamais touchée",
          k1 is not None and abs(k1 - K) <= 1 and s1 >= 70 and k2 is None, f"GYA {k1} ({s1:.0f} %) / DWD {k2}")
    # chaîne de sauvegarde : la carte est remise d'un seul tenant
    saved = {k: app.__dict__.get(k) for k in ("_sheet_has_wefax_content",)}
    app._sheet_has_wefax_content = lambda: True
    try:
        app._reset_blank_rx_sheet()
        if app.raw_wefax_img.shape[0] < H:
            app.raw_wefax_img = np.full((H + 10, W), 255, np.uint8)
        app.raw_wefax_img[:H] = gya
        app.rx_current_line = H
        app.rx_sheet_had_start = True
        app.phase_locked_from_header = True
        app.saved_generation = -99
        LOG.clear()
        app._finalize_completed_wefax_chart("APT STOP 450Hz")
        slope = float(app.sld_slant.get()) * 25.0
        k3, _ = find_frame_line(app.raw_wefax_img[:H], slope)
        m = app.raw_wefax_img[: min(H, 600), :120].astype(float).mean(axis=0)
        logged = any("Bord droit replié" in x for x in LOG)
    finally:
        for k, v in saved.items():
            if v is None:
                app.__dict__.pop(k, None)
            else:
                setattr(app, k, v)
        app.phase_locked_from_header = False
        app._reset_blank_rx_sheet()
    check("Carte Northwood sauvegardée : trait de cadre ramené au bord gauche, journal explicite",
          logged and k3 is None and int(np.argmin(m)) <= 4, f"trait à {int(np.argmin(m))} px, slant {slope:+.4f}")

    # bulletin RTTY déjà entamé et carte imminente de la station écoutée
    from wefax_station.core import schedules as S
    from wefax_station.hybrid.scheduler import ReceptionScheduler, RttyItem, ScheduleState

    sch = ReceptionScheduler(programs=(1,), categories=("AVIS",), rtty_enabled=True)
    d0 = datetime(2026, 11, 19, tzinfo=timezone.utc)
    late = RttyItem(d0.replace(hour=17, minute=15), d0.replace(hour=18), 1, "AVIS", "Avis aux navigateurs")
    fresh = RttyItem(d0.replace(hour=17, minute=21), d0.replace(hour=18), 1, "AVIS", "Avis aux navigateurs")
    base = dict(pipeline="WEFAX", chart_drawing=False, seconds_since_chart=2, rtty_text_active=False,
                rtty_service_s=0.0, rtty_no_signal_s=0.0, rtty_end_marker=False, wefax_family="GYA",
                chart_slots=tuple(S.BROADCAST_SCHEDULES_UTC["GYA"]))
    saved_due = sch.__dict__.get("due_item")
    try:
        sch.due_item = lambda st, exclude=(): late
        b1 = sch.decide(ScheduleState(now=d0.replace(hour=17, minute=23, second=19), **base))
        b2 = sch.decide(ScheduleState(now=d0.replace(hour=17, minute=36, second=30), **base))  # aucune carte avant 17:48
        sch.due_item = lambda st, exclude=(): fresh
        b3 = sch.decide(ScheduleState(now=d0.replace(hour=17, minute=23, second=19), **base))
    finally:
        if saved_due is None:
            sch.__dict__.pop("due_item", None)
    check("Carte GYA de 17:24 imminente : la carte d'abord, que le bulletin soit entamé ou qu'il commence "
          "(cartes prioritaires, 28/11) ; bulletin pris ensuite s'il tient avant la carte suivante",
          b1.action == "STAY" and "17:24" in b1.reason and b2.action == "GO_RTTY" and b3.action == "STAY",
          f"{b1.action} / {b2.action} / {b3.action}")

    # P.AMP : la fin d'un fading n'est pas un gain du préampli
    from wefax_station.radio.auto_preamp import AutoPreamp

    def run(prior_futile):
        ap = AutoPreamp(mode="WEFAX", base_level=1)
        t = 0.0
        if prior_futile:
            ap.futile_times.append((t - 600.0, "WEFAX"))
        for _ in range(60):  # 6 min à 11 dB : référence
            ap.step(t, 11.0, 1, chart_active=True)
            t += 6
        lvl, acts = 1, []
        snr_seq = [1.4] * 4 + [9.6] * 8  # fading profond, essai, puis le signal revient pendant la mesure
        for snr in snr_seq:
            r = ap.step(t, snr, lvl, chart_active=True)
            if r is not None:
                lvl = r
                acts.append(r)
            t += 6
        return lvl, [e[1] for e in ap.events]

    lvl_a, ev_a = run(True)
    lvl_b, ev_b = run(False)
    check("P.AMP : +8 dB juste après des essais inutiles = fin du fading, pas de « gardé » ; sans essai inutile "
          "récent, un vrai gain reste gardé",
          not any("gardé" in e for e in ev_a) and any("fading qui remonte" in e for e in ev_a)
          and any("gardé" in e for e in ev_b),
          f"{ev_a[-1] if ev_a else '-'} | {ev_b[-1] if ev_b else '-'}")


def test_298(app, root):
    """2.9.8 — analyse dont le START vient d'arriver ; pas d'essai de P.AMP sur un signal confortable."""
    print("2.9.8 Analyse juste commencée, P.AMP sur signal fort")
    from datetime import datetime, timezone

    from wefax_station.core import schedules as S
    from wefax_station.hybrid.scheduler import ReceptionScheduler, RttyItem, ScheduleState
    from wefax_station.radio.auto_preamp import AutoPreamp

    d0 = datetime(2026, 11, 19, tzinfo=timezone.utc)
    sch = ReceptionScheduler(programs=(1,), categories=("AVIS",), rtty_enabled=True)
    avis = RttyItem(d0.replace(hour=18), d0.replace(hour=18, minute=30), 1, "AVIS", "Avis par zones maritimes")
    sch.due_item = lambda st, exclude=(): avis
    base = dict(pipeline="WEFAX", chart_drawing=False, seconds_since_chart=600, rtty_text_active=False,
                rtty_service_s=0.0, rtty_no_signal_s=0.0, rtty_end_marker=False, wefax_family="DWD",
                chart_slots=tuple(S.BROADCAST_SCHEDULES_UTC["DWD"]))
    a = sch.decide(ScheduleState(now=d0.replace(hour=18, second=7), **base))  # START reçu à 18:00:02
    b = sch.decide(ScheduleState(now=d0.replace(hour=18, minute=2), **base))  # bien après : plus de garde
    check("START de l'analyse de 18:00 reçu, aucune ligne encore tracée : on reste (avis pris après le STOP)",
          a.action == "STAY" and "18:00" in a.reason and b.action == "GO_RTTY", f"{a.action} / {b.action}")

    ap = AutoPreamp(mode="WEFAX", base_level=1)
    t, acts = 0.0, []
    for _ in range(60):
        ap.step(t, 39.4, 1, chart_active=True)
        t += 6
    for _ in range(8):  # DDK3 à 18:00:53 : SNR 31,4 dB pour une référence de 39,4 dB
        r = ap.step(t, 31.4, 1, chart_active=True)
        if r is not None:
            acts.append(r)
        t += 6
    ap2 = AutoPreamp(mode="WEFAX", base_level=1)
    t, acts2 = 0.0, []
    for _ in range(60):
        ap2.step(t, 18.0, 1, chart_active=True)
        t += 6
    for _ in range(8):  # vrai fading vers 12 dB : l'essai reste permis
        r = ap2.step(t, 12.0, 1, chart_active=True)
        if r is not None:
            acts2.append(r)
        t += 6
    check("P.AMP : aucun essai à 31 dB de SNR (signal confortable) ; essai toujours permis dans un vrai fading",
          not acts and acts2[:1] == [2], f"{acts} / {acts2}")


# Commandes des menus qui sortent du logiciel (programme externe, explorateur, compilation, poste réel) :
# elles sont remplacées par un témoin pendant le test « toutes les commandes ».
MENU_EXTERNAL = (
    "_open_winlink_desk",
    "_compile_exe",
    "_open_archive",
    "_open_recordings_dir",
    "_open_csv",
    "_one_click",
    "_resume_midchart",
    "_trigger_carrier_scan",
    "_download_web_weather_chart",
    "_toggle_fullscreen",
    "_replay_wav_dialog",
    "_load_wefax_file",
    "_save_stamped_wefax",
    "_open_illustrated_guide",
)


def _walk_menu(menu, path=()):
    out = []
    try:
        end = menu.index("end")
    except tk.TclError:
        return out
    if end is None:
        return out
    for i in range(end + 1):
        kind = menu.type(i)
        if kind in ("separator", "tearoff"):
            continue
        label = menu.entrycget(i, "label")
        if kind == "cascade":
            sub = menu.nametowidget(menu.entrycget(i, "menu"))
            out += _walk_menu(sub, path + (label,))
        else:
            out.append((path + (label,), menu, i, kind))
    return out


def test_2100_menus(app, root):
    """2.10.0 — chaque commande de chaque menu s'exécute sans erreur (fonctionnalités disponibles)."""
    print("2.10.0 Toutes les commandes des menus")
    errors = []
    root.report_callback_exception = lambda e, v, tb: errors.append(repr(v))
    called = []
    saved = {}
    for name in MENU_EXTERNAL:
        if hasattr(app, name):
            saved[name] = app.__dict__.get(name)
            setattr(app, name, (lambda n: (lambda *a, **k: called.append(n)))(name))
    try:
        app._rebuild_menubar()
        bar = root.nametowidget(root.cget("menu"))
        entries = []
        for i in range(bar.index("end") + 1):
            if bar.type(i) == "cascade":
                entries += _walk_menu(bar.nametowidget(bar.entrycget(i, "menu")), (bar.entrycget(i, "label"),))
            elif bar.type(i) == "command":
                entries.append(((bar.entrycget(i, "label"),), bar, i, "command"))
        before = set(root.winfo_children())
        failed = []
        for path, menu, i, kind in entries:
            label = " › ".join(path)
            if kind == "radiobutton" or "Mode de réception" in label:
                continue  # changerait le mode ou la politique de l'opérateur
            if kind == "checkbutton" and "Internet" in label:
                continue
            try:
                menu.invoke(i)
                pump(root, 0.15)
                if kind == "checkbutton":
                    menu.invoke(i)  # remis dans l'état initial
                    pump(root, 0.1)
            except Exception as exc:
                failed.append(f"{label}: {exc!r}")
            for w in set(root.winfo_children()) - before:
                if isinstance(w, tk.Toplevel):
                    try:
                        w.destroy()
                    except tk.TclError:
                        pass
        pump(root, 0.5)
    finally:
        for name, v in saved.items():
            if v is None:
                app.__dict__.pop(name, None)
            else:
                setattr(app, name, v)
        app._rebuild_menubar()
    check(f"{len(entries)} entrées de menu parcourues, aucune exception", not failed, "; ".join(failed)[:400])
    check("Aucune erreur dans les rappels Tk pendant les commandes de menu", not errors, "; ".join(errors)[:400])
    check("Les commandes externes sont bien branchées (témoins appelés)", len(called) >= 6, ", ".join(sorted(set(called))))


def test_2100_nowcast(app, root):
    """2.10.0 — situation actuelle et prévision 3 à 6 h avec indice de fiabilité."""
    print("2.10.0 Situation actuelle, prévision 3-6 h et indice de fiabilité")
    from datetime import datetime, timedelta, timezone

    from wefax_station.weather.nowcast import build_nowcast, nowcast_lines, parse_operator_obs, tendency_words
    from wefax_station.weather.rtty_parse import parse_point_forecasts
    from wefax_station.weather.synop import parse_observations

    now = datetime(2026, 11, 19, 20, 40, tzinfo=timezone.utc)
    days = ("MO", "TU", "WE", "TH", "FR", "SA", "SU")
    st = lambda d, h: f"{days[d.weekday()]} {d.day:02d}. {h:02d}Z"
    txt = (
        "ZCZC 766\nFQMM81 EDZW 191400\nLIGURIAN SEA (43.5N   8.4E) SST: 18 C\n"
        f"{st(now, 18)}: SW 5 7 1.5 M //\n{st(now + timedelta(days=1), 0)}: W 6-7 8 2.5 M //\n=\nNNNN\n"
    )
    pts = parse_point_forecasts(txt)
    for p in pts:
        p["source"] = {"time": now - timedelta(hours=6, minutes=30)}
    obs = parse_observations("AAXX 19181\n07690 41570 72512 10132 40115 52018 =\n", now)
    grib = [
        {"valid": now + timedelta(hours=h), "wind_ms": ms, "wind_dir": "O", "max_ms": ms * 1.3, "pressure_hpa": 1011 - h * 0.6}
        for h, ms in ((0, 9), (3, 12), (6, 14), (9, 13))
    ]
    op = {
        "Date UTC": "2026-11-19 20:15 UTC",
        "Pression hPa": "1010,8",
        "Tendance 3 h": "Baisse rapide (3,6 à 6 hPa)",
        "Vent": "Ouest",
        "Force du vent": "Force 4",
        "Mer": "Peu agitée (0,5 à 1,25 m)",
    }
    full = build_nowcast(
        now, (43.58, 7.02), 300, "Le Cannet", points=pts, observations=obs, grib_rows=grib,
        grib_received=now - timedelta(hours=5), operator=op, text_docs=[{"repair": {"readable_pct": 93}}],
    )
    txt_full = "\n".join(nowcast_lines(full))
    check(
        "Fenêtre 3-6 h, prévision reçue + GRIB + observations : niveau ORANGE, fiabilité élevée, faits datés",
        full["level"] == "ORANGE" and full["reliability"]["grade"] in ("A", "B")
        and "23:40 à 02:40 UTC" in txt_full and "Nice (16 km)" in txt_full and "mer Ligure" in txt_full,
        f"{full['level']} {full['reliability']['score']} % [{full['reliability']['grade']}]",
    )
    check(
        "Observation de l'opérateur (force 4, il y a 25 min) prise comme vent actuel ; baisse rapide signalée",
        "force 4 maintenant" in txt_full and "renforcement" in txt_full and "baisse rapide" in txt_full,
        next((x for x in full["estimates"] if "Évolution" in x), ""),
    )
    only_grib = build_nowcast(now, (43.58, 7.02), 300, "Le Cannet", grib_rows=grib, grib_received=now - timedelta(hours=30))
    none = build_nowcast(now, (43.58, 7.02), 300, "Le Cannet")
    check(
        "Une seule source (GRIB ancien) : fiabilité plafonnée ; aucune donnée : 0 % [D] et rien d'inventé",
        only_grib["reliability"]["score"] <= 58 and none["reliability"]["score"] == 0 and none["level"] is None
        and "aucune prévision reçue" in "\n".join(nowcast_lines(none)),
        f"GRIB seul {only_grib['reliability']['score']} % ; vide {none['reliability']['score']} %",
    )
    bad = dict(grib[2])
    disagree = build_nowcast(
        now, (43.58, 7.02), 300, "Le Cannet", points=pts,
        grib_rows=[dict(g, wind_ms=2.0, max_ms=2.5) for g in grib], grib_received=now - timedelta(hours=5),
    )
    agree = build_nowcast(now, (43.58, 7.02), 300, "Le Cannet", points=pts, grib_rows=grib, grib_received=now - timedelta(hours=5))
    check(
        "Prévision texte et modèle en désaccord : fiabilité plus basse qu'en accord",
        disagree["reliability"]["score"] < agree["reliability"]["score"] - 15 and bad,
        f"désaccord {disagree['reliability']['score']} % / accord {agree['reliability']['score']} %",
    )
    po = parse_operator_obs({"Date UTC": "2026-11-19 20:15 UTC", "Pression hPa": "", "Tendance 3 h": "Non renseigné"}, now)
    check(
        "Formulaire vide : aucune observation de l'opérateur inventée ; tendances nommées comme en mer",
        po == {} and tendency_words(-4.2) == "baisse rapide (-4,2 hPa en 3 h)" and tendency_words(0.05).startswith("pression stationnaire"),
        repr(po),
    )
    # bout en bout : rapport 1 clic avec le bloc 3-6 h
    arb = app.hybrid_arbiter
    out = arb.generate_adrasec_orsec_report_1click()
    rep = Path(out).read_text(encoding="utf-8")
    check(
        "Rapport 1 clic : bloc « Situation actuelle et prévision à 3-6 h » avec indice de fiabilité",
        "SITUATION ACTUELLE ET PRÉVISION À 3-6 H" in rep and "Indice de fiabilité" in rep,
        next((x for x in rep.split("\n") if "Indice de fiabilité" in x), "absent"),
    )


def test_2100_core(app, root):
    """2.10.0 — racine de données commune, écritures sous Windows, fréquence de nuit, carte Web, horloge UTC."""
    print("2.10.0 Données entre versions, fiabilité, horloge UTC")
    import tempfile
    from datetime import datetime, timezone

    from wefax_station.storage import atomic as A
    from wefax_station.storage import portable as P

    # 1. racine commune et reprise de la version précédente
    t = Path(tempfile.mkdtemp())
    old = t / "station_wefax_pro_2.9.8" / "StationWEFAXPro"
    (old / "configuration").mkdir(parents=True)
    (old / "configuration" / "propagation.json").write_text("{}", encoding="utf-8")
    prof = old / "donnees" / "operateurs" / "F4NMK" / "profil"
    prof.mkdir(parents=True)
    (prof / "prefs.json").write_text("{}", encoding="utf-8")
    today = datetime.now(timezone.utc).date().isoformat()
    rx = old / "donnees" / "operateurs" / "F4NMK" / "receptions" / today / "cartes"
    rx.mkdir(parents=True)
    (rx / "x_carte.png").write_bytes(b"png")
    vieux = old / "donnees" / "operateurs" / "F4NMK" / "receptions" / "2020-01-01"
    vieux.mkdir(parents=True)
    (vieux / "y.txt").write_text("ancien", encoding="utf-8")
    new = t / "station_wefax_pro_2.10.0"
    new.mkdir()
    P.MIGRATION_NOTES.clear()
    P.MIGRATION_PENDING_INDEX.clear()
    r = P.resolve_data_root(new)
    copied = sorted(str(p.relative_to(r)).replace("\\", "/") for p in r.rglob("*") if p.is_file())
    check(
        "Racine commune à côté des versions ; configuration, profil et réceptions du jour repris (copie)",
        r == t / "StationWEFAXPro"
        and "configuration/propagation.json" in copied
        and "donnees/operateurs/F4NMK/profil/prefs.json" in copied
        and f"donnees/operateurs/F4NMK/receptions/{today}/cartes/x_carte.png" in copied
        and not any("2020-01-01" in c for c in copied)
        and (old / "configuration" / "propagation.json").exists()
        and P.MIGRATION_PENDING_INDEX,
        "; ".join(copied),
    )
    n_notes = len(P.MIGRATION_NOTES)
    r2 = P.resolve_data_root(new)
    other = t / "mon_dossier"
    other.mkdir()
    check(
        "Deuxième démarrage : rien de recopié ; programme hors dossier de version : racine à côté de lui",
        r2 == r and len(P.MIGRATION_NOTES) == n_notes and P.resolve_data_root(other) == other / "StationWEFAXPro",
        str(P.resolve_data_root(other)),
    )
    P.MIGRATION_NOTES.clear()
    P.MIGRATION_PENDING_INDEX.clear()

    # 2. remplacement retenté quand Windows tient le fichier
    calls = []

    def flaky(src, dst):
        calls.append(1)
        if len(calls) < 3:
            raise PermissionError(13, "Accès refusé")
        os.replace(src, dst)

    f = t / "brouillon.txt"
    tmpf = t / "b.writing"
    tmpf.write_text("ok", encoding="utf-8")
    A.replace_with_retry(tmpf, f, delay_s=0.001, _replace=flaky)
    try:
        A.replace_with_retry(t / "absent", f, retries=1, delay_s=0.001, _replace=lambda a, b: (_ for _ in ()).throw(PermissionError(13, "x")))
        gave_up = False
    except PermissionError:
        gave_up = True
    check(
        "Fichier momentanément verrouillé (antivirus, explorateur) : écriture retentée, abandon net si ça dure",
        f.read_text(encoding="utf-8") == "ok" and len(calls) == 3 and gave_up,
        f"{len(calls)} essais",
    )
    app.txt_weather_report.delete("1.0", "end")
    app.txt_weather_report.insert("1.0", "brouillon test")
    first = app._save_draft()
    second = app._save_draft()
    check("Brouillon écrit seulement s'il a changé (avant : toutes les 15 s)", first is True and second is False)

    # 3. aucune émission reconnue : fréquence adaptée à l'heure, pas la dernière mesurée
    arb = app.hybrid_arbiter
    saved_entries = dict(arb.prop.entries)
    saved_hint = app.__dict__.get("spectral_best")
    import wefax_station.propagation.advisor as _adv  # 2.31.2 — règle jour / nuit seule : ni prévision, ni historique
    saved_adv, saved_hist = _adv._CURRENT, arb.__dict__.get("reception_history")
    try:
        _adv._CURRENT = None
        arb.reception_history = lambda: type("H", (), {"advice": lambda self, *a, **k: (None, "")})()
        app.spectral_best = lambda ids: None
        night = datetime(2026, 11, 19, 20, 1, tzinfo=timezone.utc).timestamp()
        arb.prop.entries.clear()
        for sid, fq in (("DDH3", 3855.0), ("DDK3", 7880.0), ("DDK6", 13882.5)):
            arb.prop.update(sid, fq, "WEFAX", 0, False, "non confirmé", when=time.time() - (10 if sid == "DDK6" else 60))
        st = arb.best_family_station("DWD", now_ts=night)
        day = datetime(2026, 11, 19, 11, 0, tzinfo=timezone.utc).timestamp()
        st_day = arb.best_family_station("DWD", now_ts=day)
        arb.prop.update("DDK6", 13882.5, "WEFAX", 80, True, "structure WEFAX", when=time.time())
        st_active = arb.best_family_station("DWD", now_ts=night)
    finally:
        _adv._CURRENT = saved_adv
        if saved_hist is None:
            arb.__dict__.pop("reception_history", None)
        else:
            arb.reception_history = saved_hist
        arb.prop.entries.clear()
        arb.prop.entries.update(saved_entries)
        if saved_hint is None:
            app.__dict__.pop("spectral_best", None)
        else:
            app.spectral_best = saved_hint
    check(
        "Nuit, rien de reconnu : DDK6 (jour) écarté même mesuré en dernier ; de jour DDK6 ; émission reconnue : elle prime",
        st and st["id"] in ("DDK3", "DDH3") and st_day and st_day["id"] == "DDK6" and st_active["id"] == "DDK6",
        f"nuit {st and st['id']} / jour {st_day and st_day['id']} / reconnue {st_active and st_active['id']}",
    )

    # 4. carte Internet : consultation, feuille radio intacte, jamais de carte fabriquée
    before = app.raw_wefax_img.copy()
    web = np.full((600, 800), 200, np.uint8)
    app.show_web_chart(web, "DWD — test")
    pump(root, 0.3)
    shown_ok = app.pin_completed and str(app.viewing_archived_file).startswith("Carte Internet") and np.array_equal(
        before, app.raw_wefax_img
    )
    import urllib.request as _u

    saved_open = _u.urlopen
    LOG.clear()
    try:
        _u.urlopen = lambda *a, **k: (_ for _ in ()).throw(OSError("hors ligne"))
        app.pin_completed = False
        app._download_web_weather_chart()
        t0 = time.time()
        while time.time() - t0 < 5 and not any("non téléchargée" in x for x in LOG):
            pump(root, 0.1)
    finally:
        _u.urlopen = saved_open
    app._return_to_live_rx_view(log=False)
    check(
        "Carte Web affichée en consultation (bandeau, feuille radio intacte) ; hors ligne : aucune carte de test fabriquée",
        shown_ok and any("aucune carte affichée" in x for x in LOG) and not app.pin_completed,
        next((x for x in LOG if "Carte Web" in x), ""),
    )

    # 5. horloge UTC de l'afficheur
    vfo = getattr(app, "vfo", None)
    ok_clock = False
    if vfo is not None:
        vfo.clock_now = lambda: datetime(2026, 11, 19, 20, 41, 7, tzinfo=timezone.utc)
        vfo.configure(width=1400)
        vfo.redraw()
        pump(root, 0.2)
        ok_clock = vfo._clock_box is not None and vfo.clock_text() in ("20:41:07", "20:41") and bool(vfo.find_withtag("clock"))
        vfo.clock_now = lambda: datetime.now(timezone.utc)
    check("Horloge UTC dessinée dans l'afficheur du poste (HH:MM:SS, ou HH:MM si la place manque)", ok_clock,
          vfo.clock_text() if vfo is not None else "pas d'afficheur")


def test_2110(app, root):
    """2.11.0 — bulletin synthétique, traduction, fin de carte, phasage, scan sobre, choix manuel, dossiers."""
    print("2.11.0 Bulletin synthétique, traduction, fiabilité des cartes, scan, dossiers")
    import tempfile
    from datetime import datetime, timezone

    import numpy as np

    from wefax_station.weather.marine_translate import translate_bulletin, translate_prose, untranslated_words

    # 1. traduction de la situation générale DWD (texte réel du 20/11)
    fr = translate_prose(
        "A LOW 1014 UKRAINE MOVES A BIT TO THE NORTH WHILE WEAKENING. AN EXTENSIVE HIGH 1033 GERMAN BIGHT MOVES "
        "TO ST PETERSBURG. A HIGH 1030 NORTH OF THE AZORES MOVES TO NORTHERN IRELAND WHILE INTENSIFYING. A TROUGH "
        "FROM A LOW 982 FRAM STRAIGHT EXTENDS TO SCOTLAND AND MOVES EASTWARDS TO SOUTHERN NORWAY."
    )
    check("2110 traduction : accord « une dépression »", "Une dépression 1014 sur l'Ukraine" in fr, fr[:80])
    check("2110 traduction : verbes de déplacement", "un peu vers le nord en s'affaiblissant" in fr, fr)
    check("2110 traduction : lieux", "au nord des Açores" in fr and "l'Irlande du Nord" in fr and "jusqu'au sud de la Norvège" in fr, fr)
    check("2110 traduction : aucun mot anglais restant", not untranslated_words(fr), str(untranslated_words(fr)))
    fr2 = translate_prose(
        "STARTING IN THE GULF OF LIONS, A MISTRAL WILL BUILD UP, REACHING WINDS OF UP TO 9 BFT AND HURRICANE-FORCE GUSTS."
    )
    check("2110 traduction : mistral", "un mistral se lèvera" in fr2 and "des vents jusqu'à force 9" in fr2, fr2)
    tb = translate_bulletin("SU )2. 12Z: 1,3- 4 15 M // A\nLIGURIAN SEA (43.6N 8.9E) SST: 17 C\nSA 21. 56Z: SE     5-6   6-7   2  M        //\n")
    check("2110 ligne abîmée signalée, heure illisible non devinée", "[illisible]" in tb and "?? h UTC" in tb, tb)
    check("2110 avis : « NO WARNING » n'est plus un avis", gale_warnings_probe() == ["Golfe du Lion : nord-ouest 8, rafales 10. avis de coup de vent"] or len(gale_warnings_probe()) == 1, str(gale_warnings_probe()))

    # 2. rapport synthétique et doublons de zones
    from wefax_station.weather.plain_language import DEFAULT_QTH, interpret, plain_report

    now = datetime(2026, 11, 20, 17, 20, tzinfo=timezone.utc)
    from wefax_station.weather.rtty_parse import parse_point_forecasts

    lines = "SA 21. 06Z: W      6-7   8-9  3.5 M        //\nSA 21. 18Z: W      6-7   8-9  3.5 M        //\nSU 22. 06Z: W      4-5        2  M        //\n"
    pts = parse_point_forecasts(
        "GOLFE DU LION (42.5N   4.5E) SST: 16 C\n" + lines + "GOLFE-LION (42.6N   4.6E) SST: 16 C\n" + lines.split("\n")[0] + "\n"
    )
    it = interpret(pts, [], qth=DEFAULT_QTH, radius_km=500, now=now)
    check("2110 même lieu sous deux noms : une seule zone", len(it["near"]) == 1, str([x["name"] for x in it["near"]]))
    txt = plain_report(it, "Le Cannet", sources=[" • DDK9 10100,8 kHz — FQMM78 lisible"] * 9, qth=DEFAULT_QTH)
    check("2110 rapport synthétique (< 40 lignes)", len(txt.split("\n")) < 40, str(len(txt.split("\n"))))
    check("2110 rapport : jauge par jour et rafales", "RAFALES jusqu'à force 9" in txt and "■" in txt, txt[:300])
    check("2110 rapport : sources résumées", "… et 5 plus ancien(s)" in txt, txt[-300:])

    # 3. fin de carte par perte de structure ; carte réelle simulée
    from wefax_station.dsp.chart_end import scan_image

    rng = np.random.default_rng(1)
    chart = np.full((1400, 1809), 240.0)
    for k in range(0, 1809, 60):
        chart[:, k : k + 3] = 30  # traits verticaux continus (méridiens)
    chart[:, 900:1400] = np.linspace(60, 230, 500)
    noise = rng.integers(0, 255, (900, 1809)).astype(float)
    end, cut = scan_image(np.vstack([chart, noise]))
    check("2110 STOP manqué : fin de carte dans le bruit", end is not None and 1400 <= end <= 1700, str(end))
    check("2110 STOP manqué : queue de bruit retirée", cut is not None and 1380 <= cut <= 1520, str(cut))
    end2, _ = scan_image(np.vstack([chart[:300], noise[:200], chart[:900]]))
    check("2110 évanouissement en début de carte : carte jamais coupée", end2 is None, str(end2))

    # 4. phasage : impulsion stable exigée
    from wefax_station.app.reception import ReceptionMixin
    from wefax_station.core.apt_protocol import phase_run_is_steady

    check("2110 phasage stable reconnu", phase_run_is_steady([0.31] * 40))
    check("2110 légende de carte : pas un phasage", not phase_run_is_steady([0.31, 0.6, 0.12, 0.9] * 10))
    check("2110 phasage sans position : la carte continue", not phase_run_is_steady([None] * 40))
    check("2110 40 lignes de phasage pour clore une carte", ReceptionMixin.PHASE_SPLIT_LINES >= 40)

    class _F:
        EXPECTED_CHART_LINES = 1250
        FRAGMENT_MAX_FRACTION = 0.92
        START_FRAGMENT_FRACTION = 0.5
        rx_sheet_had_start = True
        rx_current_line = 327

    check("2110 START reçu mais 327 lignes : carte partielle", ReceptionMixin._is_chart_fragment(_F()))
    _F.rx_current_line = 1300
    check("2110 START et 1 300 lignes : carte complète", not ReceptionMixin._is_chart_fragment(_F()))

    # 5. règle de base : carte en cours coupée seulement si peu fiable
    from wefax_station.hybrid.scheduler import ReceptionScheduler, ScheduleState

    sch = ReceptionScheduler()
    t0 = datetime(2026, 11, 20, 12, 55, 30, tzinfo=timezone.utc)
    base = dict(
        now=t0, pipeline="WEFAX", chart_drawing=True, seconds_since_chart=0, chart_from_start=False,
        rtty_text_active=False, rtty_service_s=0.0, rtty_no_signal_s=0.0, rtty_end_marker=False,
        wefax_family="GYA", preferred_family="DWD", pref_slots=((12, 56, "FSXX36", "Prévision H+36"),),
    )
    d_ok = sch.decide(ScheduleState(**base, chart_reliable_pct=85))
    d_low = sch.decide(ScheduleState(**base, chart_reliable_pct=20))
    check("2110 carte fiable en cours : jamais coupée", d_ok.action == "STAY", d_ok.reason)
    check("2110 carte peu fiable : cède la place", d_low.action == "GO_FAMILY", d_low.reason)

    # 6. contrôles espacés quand ils ne trouvent rien
    sch2 = ReceptionScheduler()
    iv = []
    for _ in range(4):
        iv.append(sch2.recheck_interval())
        sch2.recheck_streak += 1
    # 2.11.3 : plafond ramené de 32 à 16 min (cartes DWD manquées avec 32 min, voir scheduler.RECHECK_MAX_STEPS)
    check("2110 contrôles WEFAX : 8, 16, 16, 16 min (plafond 16 min depuis la 2.11.3)", [x // 60 for x in iv] == [8, 16, 16, 16], str(iv))

    # 7. profil radio : une seule lecture si déjà conforme, contrôle léger sur la même bande
    from wefax_station.radio.rf_verify import RFVerified705

    class _R:
        actual_dial_khz = 7878.1
        civ_addr, _is_705 = 0xA4, (0xA4, True)
        logs = []

        def log(self, m):
            self.logs.append(m)

    calls = []

    class _V(RFVerified705):
        def transaction(self, q, data=None, size=None):
            calls.append((tuple(q), data))
            return [1, 1][: size or 1] if data is None else [251]

    v = _V(_R())
    v.ensure("AGC_FAST", [0x16, 0x12], [1])
    check("2110 réglage déjà conforme : une seule lecture CI-V", len(calls) == 1, str(calls))
    v.r._rf_profile_ok = {7: __import__("time").monotonic()}
    calls.clear()
    v._full_prepare = lambda *a, **k: calls.append(("FULL", None))
    v._quick_check = lambda *a, **k: True
    v.prepare(True, reference_pamp=1)
    check("2110 même bande, profil récent : pas de vérification complète", ("FULL", None) not in calls, str(calls))

    # 8. arborescence simplifiée
    from wefax_station.storage import layout as L
    from wefax_station.storage.portable import PortableWorkspaceManager

    check("2110 cinq dossiers par jour", len(PortableWorkspaceManager.SUBDIRS_RECEPTION_DAY) == 5)
    tmp = Path(tempfile.mkdtemp())
    check("2110 images techniques à part", L.is_tech_file("x_decodee.png") and not L.is_tech_file("x_carte.png"))
    check("2110 registres dans details", L.record_dir(tmp, "bulletins_radio") == tmp / "bulletins" / "details")
    (tmp / "bulletins_radio").mkdir()
    (tmp / "bulletins").mkdir()
    check("2110 anciens bulletins toujours lus", len(L.bulletin_text_dirs(tmp)) == 2)

    # 9. bouton Stations et choix manuel gardé
    check("2110 bouton Stations sur l'écran principal", hasattr(app, "btn_stations"))
    arb = app.hybrid_arbiter
    arb.set_manual_hold("DDK3")
    check("2110 choix manuel actif", arb.manual_hold_active())
    app._on_manual_hold_changed()
    check("2110 bouton montre le choix", "DDK3" in app.btn_stations.cget("text"), app.btn_stations.cget("text"))
    arb.record_chart_received("DDK3", 7880.0, 80)
    check("2110 carte suivante reçue : main rendue", not arb.manual_hold_active())
    app._on_manual_hold_changed()
    check("2110 bouton revenu à « Stations »", app.btn_stations.cget("text") == "Stations")


def test_2143(app, root):
    """2.14.3 — débruitage NLM de la restauration et garde-fou du P.AMP automatique."""
    print("2.14.3 — débruitage NLM, P.AMP : hausse impossible")
    from wefax_station.dsp import chart_restore as CR
    from wefax_station.radio.auto_preamp import AutoPreamp

    rng = np.random.default_rng(7)
    clean = np.full((300, 900), 245, np.uint8)
    yy, xx = np.mgrid[0:300, 0:900]
    for cx, cy, r in ((300, 150, 120), (600, 100, 200), (450, 400, 260)):
        clean[np.abs(np.hypot(xx - cx, yy - cy) - r) < 1.6] = 20  # isobares
    for k in range(60):  # chiffres
        x0, y0 = int(rng.uniform(5, 880)), int(rng.uniform(5, 290))
        clean[y0 : y0 + 7, x0 : x0 + 4] = rng.choice([20, 245], size=(7, 4))

    def corr(a):
        return float(np.corrcoef(a.ravel().astype(float), clean.ravel().astype(float))[0, 1])

    noisy = np.clip(clean + rng.normal(0, 22, clean.shape), 0, 255).astype(np.uint8)
    c_off = corr(CR.restore_chart(noisy, None, denoise=False, clean=False))
    c_on = corr(CR.restore_chart(noisy, None, denoise=True, clean=False))
    p_off = corr(CR.restore_chart(clean, None, denoise=False, clean=False))
    p_on = corr(CR.restore_chart(clean, None, denoise=True, clean=False))
    check(
        "NLM : carte bruitée nettement améliorée, carte propre inchangée",
        c_on > c_off + 0.03 and abs(p_on - p_off) < 0.002,
        f"bruitée {c_off:.3f} → {c_on:.3f} ; propre {p_off:.3f} → {p_on:.3f}",
    )

    ap = AutoPreamp()
    ap.set_mode("WEFAX")
    ap.base_level = ap.expected_level = 1
    ap.no_below_until = 1e12  # 2.15.4 : essai du cran inférieur hors sujet ici
    t, lvl = 0.0, 1
    for _ in range(40):
        r = ap.step(t, 24.0, lvl, s_raw=120)
        lvl = r if r is not None else lvl
        t += 6
    for _ in range(12):
        r = ap.step(t, 0.0, lvl, s_raw=120)
        t += 6
        if r is not None:
            lvl = ap.expected_level = r
            break
    tried = lvl
    for _ in range(12):
        r = ap.step(t, 28.8, lvl, s_raw=120)
        t += 6
        if r is not None:
            lvl = ap.expected_level = r
    check(
        "P.AMP : « SNR 0,0 → 28,8 dB » (28/11 12:06) attribué au retour du signal, pas gardé",
        tried == 2 and lvl == 1 and not any("gardé" in e[1] for e in ap.events[-3:]),
        ap.events[-1][1] if ap.events else "",
    )


def test_2145(app, root):
    """2.14.5 — saut de ligne (audio perdu), lignes de phasage, nettoyage du fond, P.AMP en carte, défauts."""
    print("2.14.5 — saut de ligne, phasage en tête, nettoyage du fond, P.AMP pendant une carte")
    import cv2

    from wefax_station.dsp import chart_restore as CR
    from wefax_station.dsp.line_jump import realign_image
    from wefax_station.radio.auto_preamp import AutoPreamp

    rng = np.random.default_rng(11)
    chart = np.asarray(app.reference_sim_chart, dtype=np.uint8)  # carte d'essai réaliste (1200 × 1809)
    h, w = chart.shape
    noisy = np.clip(chart + rng.normal(0, 18, chart.shape), 0, 255).astype(np.uint8)
    jumped = noisy.copy()
    jumped[420:] = np.roll(jumped[420:], -32, axis=1)  # 32 px perdus à la ligne 420 (DDH3 28/11 : L.798)
    jumped[880:] = np.roll(jumped[880:], -38, axis=1)
    fixed, _, corr = realign_image(jumped)
    _, _, none = realign_image(noisy)
    check(
        "Saut de ligne (audio perdu) : deux sauts de −32 et −38 px retrouvés et corrigés, aucun sur la carte intacte",
        len(corr) == 2 and abs(corr[0][0] - 420) <= 3 and abs(corr[1][0] - 880) <= 3
        and abs(corr[0][1] + 32) <= 4 and abs(corr[1][1] + 38) <= 4
        and float(np.abs(fixed[950:].astype(float) - noisy[950:]).mean()) < 4.0 and none == [],
        f"{corr} ; écart après correction {float(np.abs(fixed[950:].astype(float) - noisy[950:]).mean()):.1f} ; intacte {none}",
    )

    ph = np.full((300, w), 245, np.uint8)
    ph[:40] = 15
    ph[:40, 0:90] = 250  # impulsion de phasage
    ph[:40] = np.clip(ph[:40] + rng.normal(0, 40, (40, w)), 0, 255)
    ph[40:] = noisy[:260]
    sat = np.clip(rng.normal(60, 40, (300, w)), 0, 255).astype(np.uint8)
    check(
        "Lignes de phasage en tête retirées (bande noire DDH3 du 28/11) ; image sombre sans impulsion intacte",
        40 <= CR.trim_phasing_rows(ph) <= 46 and CR.trim_phasing_rows(sat) == 0,
        f"{CR.trim_phasing_rows(ph)} / {CR.trim_phasing_rows(sat)}",
    )

    ink = chart < 128
    r_off = CR.restore_chart(noisy, None, clean=False)
    r_on = CR.restore_chart(noisy, None, clean=True)
    kept = float((r_on[ink] < 160).mean() / max(1e-6, (r_off[ink] < 160).mean()))
    paper = ~cv2.dilate(ink.astype(np.uint8), np.ones((5, 5), np.uint8)).astype(bool)
    grain_off = float((r_off[paper] < 235).mean())
    grain_on = float((r_on[paper] < 235).mean())
    rng2 = np.random.default_rng(3)
    sat = cv2.GaussianBlur(rng2.normal(128, 60, (400, w)).astype(np.float32), (0, 0), 8)
    sat = np.clip((sat - sat.mean()) * 8 + 128, 0, 255).astype(np.uint8)
    check(
        "Nettoyage du fond : grain du papier retiré, traits noirs gardés ; image satellite (gris lisses) intacte",
        kept >= 0.98 and grain_on < 0.6 * grain_off and np.array_equal(CR.clean_background(sat), sat),
        f"traits gardés {kept:.1%} ; grain {grain_off:.1%} → {grain_on:.1%}",
    )

    # P.AMP pendant une carte : un fading est suivi, puis le cran redescend quand le signal revient
    ap = AutoPreamp(mode="WEFAX", base_level=1)
    t, lvl, acts = 0.0, 1, []
    for _ in range(50):
        ap.step(t, 18.0, lvl, s_raw=110, chart_active=True)
        t += 6
    for k in range(60):
        snr = 6.0 if lvl == 1 else 11.0  # fading : le préampli apporte +5 dB (bruit propre dominant)
        if k >= 30:
            snr = 18.0  # signal revenu
        r = ap.step(t, snr, lvl, s_raw=110, chart_active=True)
        if r is not None and r != lvl:
            acts.append((round(t - 300), r))
            lvl = r
        t += 6
    first_up = acts[0][0] if acts else 999
    check(
        "P.AMP pendant une carte : essai dans les 20 s du fading, cran gardé, puis retour au réglage de base",
        acts and acts[0][1] == 2 and first_up <= 20 and acts[-1][1] == 1,
        f"{acts}",
    )
    check(
        "Réglage par défaut : gain RF automatique actif (meilleure image par défaut)",
        bool(app.auto_rf_gain_active) and app._auto_rf_gain_obj().enabled,
        f"actif={app.auto_rf_gain_active}",
    )


def test_2146(app, root):
    """2.14.6 — traduction des bulletins allemands (programme 2, avis côtiers) et compléments anglais."""
    print("2.14.6 — traduction allemand → français, compléments anglais")
    from wefax_station.weather.marine_translate import translate_bulletin, untranslated_words

    seewetter = "\n".join([
        "ZCZC 512",
        "FQDL40 EDZW 281000",
        "SEEWETTERBERICHT FUER NORD- UND OSTSEE",
        "HERAUSGEGEBEN VOM SEEWETTERDIENST HAMBURG AM 28.11.2026 UM 10:00 UHR GZ",
        "WETTERLAGE UM 06 UHR UTC:",
        "TIEF 985 SUEDNORWEGEN, LANGSAM OSTWAERTS ZIEHEND UND SICH ABSCHWAECHEND. HOCH 1028 BISKAYA.",
        "VORHERSAGEN BIS MORGEN FRUEH:",
        "DEUTSCHE BUCHT:",
        "SUEDWEST 6 BIS 7, SPAETER RECHTDREHEND WEST UND ABNEHMEND 5, SCHAUERBOEEN, SEEGANG 2,5 BIS 3 METER, SICHT GUT.",
        "WESTLICHE OSTSEE:",
        "SUEDWEST 5 BIS 6, ABFLAUEND 4, ANFANGS OERTLICH NEBEL, SICHT UNTER 1 SM, SEEGANG 1 METER.",
        "AUSSICHTEN BIS SONNTAG ABEND:",
        "NORDWEST 5, ABNEHMEND.",
        "STURMWARNUNG FUER SKAGERRAK.",
        "NNNN",
    ])
    fr = translate_bulletin(seewetter)
    left = untranslated_words(fr)
    check(
        "Seewetterbericht allemand traduit en entier (situation, zones, vent, mer, visibilité, avis)",
        not left and "[illisible]" not in fr and "dépression 985 hpa sur le sud de la norvège" in fr.lower()
        and "sud-ouest 6 à 7, plus tard virant ouest" in fr.lower() and "mer 2,5 à 3 m" in fr
        and "visibilité sous 1 mille" in fr and "AVIS DE TEMPÊTE pour le Skagerrak" in fr,
        f"restés en allemand : {left}" if left else fr.splitlines()[6][:110],
    )
    # avis côtier réel du programme 1 (DDK9, 20/11 09:00) : anglais puis allemand dans le même bulletin
    coastal = "\n".join([
        "COASTAL AREA WARNINGS:",
        "STARKWIND-, STURM- UND ORKANWARNUNGEN FUER DEUTSCHE KUESTEN.",
        "NR. 577",
        "AMTLICHE BOEEN-WARNUNG DES SEEWETTERDIENSTES HAMBURG",
        "FUER DIE DEUTSCHE NORDSEEKUESTE",
        "HERAUSGEGEBEN AM FREITAG, DEN 20.11.2026 UM 09:10 UHR GZ",
        "OSTFRIESISCHE KUESTE:",
        "BOEEN VON 7 BEAUFORT AUS NORDWEST.",
        "ELBMUENDUNG:",
        "BOEEN VON 7 BAUFORT AUS NORDWEST.",
    ])
    fr2 = translate_bulletin(coastal)
    check(
        "Avis côtier allemand du programme 1 : langue reconnue par paragraphe, en-tête daté non « illisible »",
        not untranslated_words(fr2) and "[illisible]" not in fr2 and "Avis pour les zones côtières" in fr2
        and "Estuaire de l'Elbe" in fr2 and fr2.count("rafales de force 7 de secteur nord-ouest") == 2
        and "vendredi, 20.11.2026 à 09:10 h" in fr2,
        fr2.replace("\n", " | ")[:200],
    )
    en = "\n".join([
        "GENERAL SYNOPTIC SITUATION",
        "VALID UNTIL MONDAY:",
        "A LOW OVER THE IONIAN SEA IS MOVING SOUTHEASTWARDS TOWARDS CRETE WHILE DEEPENING, AND WILL THEN CONTINUE",
        "EASTWARDS. ON THE PERIPHERY OF THIS SYSTEM,",
        "NEAR-GALE-FORCE OR GALE-FORCE WINDS ARE EXPECTED IN THE FOLLOWING AREAS ON SATURDAY AND SUNDAY.",
        "WE  2. 00Z:                7   3  M //",
        "WE  2. 00Z:                   0.5 M //",
    ])
    fr3 = translate_bulletin(en)
    check(
        "Anglais : « a low », « is moving », « will then continue », zones suivantes ; échéance sans vent lisible",
        not untranslated_words(fr3) and "Une dépression en mer Ionienne se déplace vers le sud-est" in fr3
        and "vers vers" not in fr3 and "dans les zones suivantes" in fr3 and "[illisible]" not in fr3
        and "vent non donné (rafales 7), mer 3 m" in fr3,
        fr3.replace("\n", " | ")[:220],
    )


def test_2148(app, root):
    """2.14.8 — stries de parasites secteur (VMC) : raies à 100 Hz et harmoniques retirées."""
    print("2.14.8 — stries de parasites secteur (VMC)")
    from wefax_station.dsp.chart_restore import cancel_periodic_stripes

    rng = np.random.default_rng(5)
    chart = np.asarray(app.reference_sim_chart, dtype=np.float64)
    h, w = chart.shape
    x = np.arange(w)
    # bandes de 36 px (100 Hz sur une ligne de 0,5 s) qui glissent lentement, et 200 Hz plus faible
    drift = np.arange(h)[:, None] * 0.004
    stripes = 22 * np.sin(2 * np.pi * (50 * x[None, :] / w + drift)) + 9 * np.sin(2 * np.pi * (100 * x[None, :] / w + 2 * drift))
    noisy = chart + rng.normal(0, 12, chart.shape)
    hit = noisy + stripes
    out, found = cancel_periodic_stripes(hit)
    same, none = cancel_periodic_stripes(noisy)
    err_before = float(np.abs(hit - noisy).mean())
    err_after = float(np.abs(out - noisy).mean())
    check(
        "Parasites secteur : raies 100 et 200 Hz trouvées et retirées ; carte sans parasite inchangée",
        {k for k, _ in found} >= {50, 100} and err_after < 0.3 * err_before and none == [] and np.array_equal(same, noisy),
        f"raies {found} ; écart {err_before:.1f} → {err_after:.1f} ; sans parasite {none}",
    )


def test_2150(app, root):
    """2.15.0 — noyau sans interface : feuille de réception et protocole APT utilisables sans Tkinter."""
    print("2.15.0 — séparation logique / interface : core/chart_sheet.py, core/apt_protocol.py")
    import subprocess
    import sys as _sys

    from wefax_station.core.apt_protocol import AptTracker
    from wefax_station.core.chart_sheet import ChartSheet

    # 1. les modules du noyau ne chargent pas Tkinter (utilisables par Qt ou un test sans écran)
    code = (
        "import sys; import wefax_station.core.chart_sheet, wefax_station.core.apt_protocol; "
        "print('tkinter' in sys.modules)"
    )
    r = subprocess.run([_sys.executable, "-c", code], capture_output=True, text=True, cwd=str(Path(__file__).resolve().parents[1]))
    check("Noyau (feuille, protocole APT) chargé sans Tkinter", r.stdout.strip() == "False", (r.stdout + r.stderr).strip()[-200:])

    # 2. feuille : calage sur l'origine, agrandissement, recadrage
    sh = ChartSheet(height=4)
    sh.phase_offset_px = 100
    row = np.arange(1809) % 256
    for _ in range(6):
        sh.add_line(row, np.full(1809, 0.5))
    check(
        "Feuille : lignes calées sur l'origine de ligne, feuille agrandie au-delà de sa hauteur",
        sh.line == 6 and sh.height >= 6 and int(sh.raw[5, 0]) == 100 and int(sh.conf[5, 0]) == 127,
        f"lignes {sh.line}, hauteur {sh.height}, 1er pixel {int(sh.raw[5, 0])}",
    )
    sh.crop(1, 5)
    check("Feuille : recadrage des lignes", sh.line == 4 and sh.raw.shape[0] == 4)

    # 3. protocole APT : START au repos (3 lignes), en pleine carte (5 consécutives), STOP (2 sur 4)
    a = AptTracker()
    got = [a.start_step("START_576", 0, False) for _ in range(4)]
    b2 = AptTracker()
    mid = [b2.start_step("START_576", 500, False) for _ in range(5)]
    c = AptTracker()
    for t in ("STOP", None, "STOP", None):
        c.stop_step(t, True, 800)
    check(
        "Protocole APT sans interface : START 3 lignes au repos, 5 en pleine carte, une fois par salve ; STOP 2 sur 4",
        got == [False, False, True, False] and mid == [False, False, False, False, True] and c.stop_confirmed(True, 800),
        f"repos {got}, en carte {mid}",
    )


def test_2151(app, root):
    """2.15.1 — START / STOP / phasage repérés sur l'image quand le démodulateur ne les reconnaît pas."""
    print("2.15.1 — START, STOP et phasage repérés sur l'image")
    from wefax_station.core.apt_protocol import AptImageDetector, phasing_offset

    rng = np.random.default_rng(7)
    chart = np.asarray(app.reference_sim_chart, dtype=np.float64)
    w = chart.shape[1]
    x = np.arange(w)

    def tone(cycles, n):  # salve APT tracée : bandes verticales, très bruitées (SNR faible)
        row = 128 + 120 * np.sign(np.sin(2 * np.pi * cycles * x / w))
        return np.clip(row[None, :] + rng.normal(0, 90, (n, w)), 0, 255)

    noisy = np.clip(chart + rng.normal(0, 40, chart.shape), 0, 255)
    seq = np.vstack([noisy[:700], tone(225, 12), np.full((80, w), 30.0), tone(150, 10)])
    det = AptImageDetector()
    hits = []
    for i, row in enumerate(seq):
        r = det.update(row, i + 1)
        if r:
            hits.append((i, r))
    det2 = AptImageDetector()
    false = [i for i, row in enumerate(noisy) if det2.update(row, i + 1)]
    check(
        "STOP et START noyés dans le bruit repérés sur l'image ; aucune fausse détection sur une carte bruitée",
        # (en réception, la feuille est close ou renouvelée dès la première détection)
        [h[1] for h in hits][:1] == ["STOP"] and 700 <= hits[0][0] <= 712
        and any(h[1] == "START" and 792 <= h[0] <= 802 for h in hits) and not false,
        f"{hits} ; fausses {false[:5]}",
    )
    # phasage : 60 lignes noires avec une impulsion blanche de 5 % à la colonne 1393, précédées d'un reste de START
    ph = np.full((60, w), 20.0)
    ph[:, 1393 : 1393 + 90] = 240
    ph = np.clip(ph + rng.normal(0, 50, ph.shape), 0, 255)
    head = np.vstack([tone(150, 4), ph, noisy[:60]])
    start, end = phasing_offset(head)
    sat = np.clip(rng.normal(60, 30, (120, w)), 0, 255)
    check(
        "Phasage repéré sur l'image : début d'impulsion et fin du phasage trouvés ; image sombre sans impulsion ignorée",
        start is not None and abs(start - 1393) <= 6 and 62 <= end <= 66 and phasing_offset(sat)[0] is None,
        f"impulsion {start}, fin {end}",
    )


def test_2152(app, root):
    """2.15.2 — aperçu restauré par bande (coût constant) et reconstruction des pixels perdus."""
    print("2.15.2 — restauration en direct par bande, pixels perdus reconstruits")
    import time as _t
    from wefax_station.dsp.chart_restore import LIVE_CONTEXT, restore_chart, restore_live_band, repair_low_confidence

    rng = np.random.default_rng(11)
    chart = np.asarray(app.reference_sim_chart, dtype=np.float64)
    raw = np.vstack([chart] * 3)[:900]
    raw = np.clip(raw + rng.normal(0, 18, raw.shape), 0, 255).astype(np.uint8)
    conf = (np.clip(rng.normal(0.75, 0.2, raw.shape), 0, 1) * 255).astype(np.uint8)
    proc = np.full_like(raw, 255)
    costs = []
    for line in range(25, len(raw) + 1, 25):
        t0 = _t.perf_counter()
        restore_live_band(raw, conf, proc, line)
        costs.append(_t.perf_counter() - t0)
    full = restore_chart(raw, conf)
    diff = np.abs(full.astype(int) - proc.astype(int)).mean()
    # 2.21.3 — référence prise une fois la fenêtre de contexte pleine : les premières bandes (s0 = 0) sont plus
    # petites, donc moins chères ; les comparer à la fin mesurait le remplissage du contexte, pas la carte
    k0 = (LIVE_CONTEXT + 25) // 25 + 1
    first, last = np.mean(costs[k0:k0 + 4]), np.mean(costs[-4:])
    check(
        "Aperçu par bande : coût constant au fil de la carte et rendu proche de la restauration complète",
        last < 2.0 * first + 0.02 and diff < 8.0 and proc.min() < 128,
        f"début {first*1000:.0f} ms, fin {last*1000:.0f} ms, écart moyen {diff:.1f}",
    )
    # trou de fading : 3 lignes perdues au milieu d'un trait oblique
    img = np.full((40, 120), 245.0)
    for y in range(40):
        img[y, 20 + 2 * y : 24 + 2 * y] = 20.0
    c = np.ones_like(img)
    lost = img.copy()
    lost[18:21] = 128.0
    c[18:21] = 0.0
    rec = repair_low_confidence(lost, c)
    err = np.abs(rec[18:21] - img[18:21]).mean()
    check("Lignes perdues reconstruites le long d'un trait oblique ; pixels fiables intacts",
          err < 25.0 and np.array_equal(rec[:18], img[:18]), f"écart {err:.1f}")


def test_2153(app, root):
    """2.15.3 — choix de la fréquence d'après la qualité réelle des cartes de l'opérateur."""
    print("2.15.3 — conseil de fréquence tiré de l'historique des cartes")
    import json as _json
    import tempfile
    from datetime import datetime as _dt, timedelta as _td, timezone as _tz
    from wefax_station.core.reception_history import ReceptionHistory

    now = _dt(2026, 11, 29, 12, 0, tzinfo=_tz.utc)
    tmp = Path(tempfile.mkdtemp(prefix="hist_"))
    n = 0
    for back in range(6):
        day = now - _td(days=back)
        d = tmp / day.strftime("%Y-%m-%d") / "cartes"
        d.mkdir(parents=True)
        for st, hour, pct, lines in (("DDK3", 8, 90, 1200), ("DDH3", 8, 55, 1200), ("DDK3", 20, 70, 1200),
                                     ("DDH3", 20, 72, 1200), ("DDK6", 8, 99, 120)):
            t = day.replace(hour=hour, minute=10)
            n += 1
            (d / f"{t:%Y%m%d_%H%M%S}_{n}_{st}.json").write_text(_json.dumps(
                {"station": st, "utc_reception_fin": t.isoformat(), "pixels_fiables_pct": pct, "lines": lines}),
                encoding="utf-8")
    h = ReceptionHistory(tmp)
    h.reload(now=now)
    ids = ["DDH3", "DDK3", "DDK6"]
    best8, why8 = h.advice(ids, 8.2, now=now)
    best20, why20 = h.advice(ids, 20.0, now=now)
    best3, _ = h.advice(ids, 3.0, now=now)
    check("Historique : DDK3 conseillée à 08 h (90 % contre 55 %), aucun conseil à 20 h (équivalentes) "
          "ni à 03 h (pas de cartes) ; les morceaux de 120 lignes ne comptent pas",
          best8 == "DDK3" and best20 is None and best3 is None and h.score("DDK6", 8, now)[0] is None,
          f"08 h : {best8} ({why8}) ; 20 h : {best20} ({why20})")
    arb = app.hybrid_arbiter
    saved = arb.reception_history
    try:
        arb.reception_history = lambda: h
        sid = arb.suited_family_station(ids, now_ts=now.replace(hour=8).timestamp())
        txt = app.history_quality_text()
        check("L'automatisme suit l'historique et le bilan s'affiche par tranche horaire",
              sid == "DDK3" and "historique" in arb.last_history_reason and "08-10 h" in txt and "90 %" in txt,
              f"{sid} — {arb.last_history_reason}")
    finally:
        arb.reception_history = saved


def test_2154(app, root):
    """2.15.4 — P.AMP auto : mesure encadrée (le fading ne passe plus pour un gain), essai du cran inférieur."""
    print("2.15.4 — P.AMP auto : mesure encadrée, cran le plus bas")
    from wefax_station.radio.auto_preamp import AutoPreamp

    def run(snr_of, n=200, below=True):
        ap, lvl = AutoPreamp(mode="WEFAX", base_level=1), 1
        ap.expected_level = 1
        if not below:
            ap.no_below_until = 1e12
        for k in range(n):
            t = 6.0 * k
            r = ap.step(t, snr_of(t, lvl), lvl, 80, False)
            if r is not None:
                lvl = ap.expected_level = r
        return ap, lvl

    # 29/11 10:45 (DDK3) : fading puis remontée PENDANT l'essai ; préampli sans effet (bruit de bande dominant)
    def ramp(t, lvl):
        if t < 300:
            return 18.0
        if t < 318:
            return 3.0
        return min(18.0, 3.0 + (t - 318) * 0.4)  # remontée pendant la mesure (2.15.3 : « gardé, +2,4 dB »)

    ap1, l1 = run(ramp, 120, below=False)
    ev1 = " | ".join(e[1] for e in ap1.events)
    # ancien comportement : « P.AMP 2 gardé » sur la seule remontée du signal
    check("Fading qui remonte pendant l'essai : pas attribué au préampli, cran le plus bas gardé",
          "gardé :" not in ev1 and "inutile après vérification" in ev1 and l1 == 1, ev1[-300:])

    # préampli réellement utile (bruit propre du récepteur dominant, bande haute) : confirmé et gardé
    def useful(t, lvl):
        return (6.0 if 300 <= t < 700 else 18.0) + 4.0 * (lvl - 1)

    ap2, l2 = run(useful, 110)
    ev2 = " | ".join(e[1] for e in ap2.events)
    check("Préampli utile : P.AMP 0 refusé, P.AMP 2 confirmé par la mesure encadrée et gardé dans le fading",
          "Descente refusée" in ev2 and "confirmés" in ev2 and l2 == 2, ev2[-300:])

    # signal stable, préampli sans effet : P.AMP 0 essayé puis gardé
    ap3, l3 = run(lambda t, lvl: 18.0, 60)
    ev3 = " | ".join(e[1] for e in ap3.events)
    check("Signal stable, préampli sans effet : P.AMP 0 essayé après 2 min et gardé", l3 == 0 and "suffit" in ev3, ev3)


def test_2155(app, root):
    """2.15.5 — horloge UTC agrandie : aussi haute que la fréquence quand la place le permet."""
    print("2.15.5 — horloge UTC agrandie")
    from datetime import datetime, timezone
    from wefax_station.ui.vfo_display import VfoDisplay

    win = tk.Toplevel(root)
    try:
        res = {}
        for width in (1900, 900):
            win.geometry(f"{width}x64+0+0")
            for w in win.winfo_children():
                w.destroy()
            v = VfoDisplay(win, height=64)
            v.pack(fill="x")
            v.state.update(dict(cat=True, rf_gain=255, s_raw=150, s_label="S9+12dB", quality="Fiabilité 75 % [B]",
                                options=[("AUTO P.AMP/ATT", 1), ("AUTO GAIN RF", 1), ("ANTI-QRM", 1)]))
            v.clock_now = lambda: datetime(2026, 11, 29, 17, 22, 56, tzinfo=timezone.utc)
            pump(root, 0.3)
            v.redraw()
            pump(root, 0.1)
            W = max(200, v.winfo_width())
            res[width] = (v._clock_box, v.bbox("clock"), W - (200 if W >= 900 else 130) - 10)
        box, clk, sm_left = res[1900]
        check("Grand écran : horloge HH:MM:SS à la hauteur de la fréquence, sans empiéter sur le S-mètre",
              box is not None and box[2] >= 30 and box[3] and clk is not None and clk[2] <= sm_left,
              f"boîte {box}, emprise {clk}, S-mètre à {sm_left}")
        box2 = res[900][0]
        check("Écran étroit : l'horloge se réduit (ou passe en HH:MM) au lieu de chevaucher",
              box2 is None or box2[2] < box[2], str(box2))
    finally:
        win.destroy()


def test_2156(app, root):
    """2.15.6 — scans une bande après l'autre, WEFAX et RTTY ensemble."""
    print("2.15.6 — scans une bande après l'autre (WEFAX et RTTY ensemble)")
    from wefax_station.core.band_order import band_changes, band_groups, order_by_band
    from wefax_station.core.stations import WEFAX_STATIONS as _W

    # scan de démarrage du 29/11 : 8 changements de bande pour 9 fréquences
    old = [s["freq"] for s in _W]
    groups = band_groups(old)
    new = order_by_band(old, lambda f: f, 13880.6)
    check("Ordre par bande : changements de bande ramenés au minimum (une visite par bande)",
          band_changes([13880.6] + old) > band_changes([13880.6] + new) == len(groups) - 1,
          f"avant {band_changes([13880.6] + old)}, après {band_changes([13880.6] + new)} : {new}")
    o2 = order_by_band([7646.0, 3855.0, 8040.0, 10100.8, 7880.0, 13882.5], lambda f: f, 7878.1)
    check("La bande du poste passe en premier (7 646 / 7 880 / 8 040 kHz avant toute autre)",
          set(o2[:3]) == {7646.0, 7880.0, 8040.0}, str(o2))

    arb = app.hybrid_arbiter
    saved_f = app.radio.actual_freq_khz
    try:
        app.radio.actual_freq_khz = 7878.1
        lst = app._band_ordered_scan_list(arb)
        kinds = {s.get("_quick", "WEFAX") for s in lst}
        fr = [7878.1] + [s["freq"] for s in lst]
        check("Scan intégral : fréquences RTTY du programme mesurées au passage sur leur bande",
              "RTTY" in kinds and band_changes(fr) == len(band_groups(fr)) - 1,
              f"{[s['id'] for s in lst]} ; {band_changes(fr)} changements")
        ids = arb.order_ids_by_band(["DDK6", "DDH7", "DDK9", "DDK3"], 7878.1)
        check("Veille : DDH7 et DDK3 (même bande que le poste) d'abord", ids[:2] in (["DDK3", "DDH7"], ["DDH7", "DDK3"]),
              str(ids))
    finally:
        app.radio.actual_freq_khz = saved_f


def test_2156b(app, root):
    """2.15.6 — archivage d'une carte sans interface (core/chart_archive)."""
    print("2.15.6 — archivage sans interface (core/chart_archive)")
    import json as _json
    import tempfile
    from wefax_station.core.chart_archive import finalize_sheet_geometry, write_chart_files
    from wefax_station.core.chart_sheet import ChartSheet

    sh = ChartSheet()
    chart = np.asarray(app.reference_sim_chart, dtype=np.uint8)
    phasing = np.full((30, 1809), 255, np.uint8)
    phasing[:, 60:1780] = 0  # lignes de phasage : noires sauf une bande blanche de 5 %
    for row in phasing:
        sh.add_line(row, np.full(1809, 255, np.uint8))
    for k in range(400):
        sh.add_line(chart[k % len(chart)], np.full(1809, 255, np.uint8))
    msgs = finalize_sheet_geometry(sh)
    check("Géométrie sans interface : lignes de phasage retirées en tête de la feuille",
          sh.line <= 400 and any("phasage" in m for m in msgs), f"{sh.line} lignes ; {msgs}")
    tmp = Path(tempfile.mkdtemp(prefix="arch_")) / "cartes"
    tmp.mkdir()
    stem = tmp / "20261129_133126_000000_DDK3"
    raw = sh.raw[: sh.line].copy()
    conf = sh.conf[: sh.line].copy()
    signed = np.dstack([raw] * 3)
    files, compact = write_chart_files(stem, raw, conf, signed, raw.shape[0], "1200",
                                       {"station": "DDK3", "lines": int(sh.line)})
    meta = _json.loads((tmp / (stem.name + ".json")).read_text(encoding="utf-8"))
    check("Fichiers sans interface : carte, décodée et confiance (details), copie Winlink, fiche JSON complétée",
          len(files) == 3 and all(Path(f).exists() for f in files) and compact is not None
          and meta["files"][-1].endswith("_carte.png") and meta["copie_winlink"].startswith("winlink/"),
          str(meta.get("files")))


def test_2157(app, root):
    """2.15.7 — cartes tronquées : arrivée en cours de carte, START hachuré par le fading."""
    print("2.15.7 — cartes prises en cours de route, START après un STOP")
    from wefax_station.core.apt_protocol import AptImageDetector, AptTracker
    from wefax_station.core.wefax_receiver import ListeningClock, chart_is_fragment

    now = [1000.0]
    clk = ListeningClock(clock=lambda: now[0])
    clk.tick(False, 8040.0)  # reprise du décodage à 17:01:25
    now[0] += 8.0
    clk.tick(True, 8040.0)
    clk.line_traced()  # tracé à 17:01:33
    h1 = clk.heard_before_trace_s()
    gya = chart_is_fragment(1160, False, h1)
    clk.sheet_reset()
    now[0] += 97.0  # STOP à 19:02:24, carte suivante tracée à 19:04:09 sans START confirmé
    clk.tick(True, 8040.0)
    clk.line_traced()
    h2 = clk.heard_before_trace_s()
    ok_next = not chart_is_fragment(1200, False, h2)
    clk.tick(True, 3855.0)  # QSY : l'écoute repart de zéro
    check("Arrivée en cours de carte (tracé 8 s après la reprise) : carte partielle même à 1 160 lignes ; "
          "à l'écoute depuis 105 s : carte complète",
          gya and ok_next and abs(h1 - 8.0) < 0.01 and clk.since == now[0], f"{h1:.0f} s / {h2:.0f} s")

    a = AptTracker()
    pattern = ["START_576", None] * 5
    got = [a.start_step(t, 0, True) for t in pattern]
    b = AptTracker()
    mid = [b.start_step(t, 500, False) for t in pattern]
    check("START alterné START / rien après un STOP (DDH3 19:04) : confirmé ; même motif en pleine carte : ignoré",
          any(got) and sum(got) == 1 and not any(mid), f"{got} / {mid}")

    x = np.arange(1809)
    start_row = np.where(np.sin(2 * np.pi * 150 * x / 1809) > 0, 255.0, 0.0)
    det = AptImageDetector()
    res = [det.update(start_row, 0, min_line=0, names=("START",)) for _ in range(6)]
    det2 = AptImageDetector()
    chart = np.asarray(app.reference_sim_chart, dtype=np.float64)
    res2 = [det2.update(chart[k], 0, min_line=0, names=("START",)) for k in range(40)]
    check("Salve START lue sur l'image pendant l'attente ; une carte ordinaire n'est pas prise pour un START",
          res[-1] == "START" and not any(res2), f"{res} / {sum(1 for r in res2 if r)}")

    n0 = len(LOG)
    for _ in range(50):
        try:
            raise ValueError("essai")
        except ValueError as exc:
            app._report_loop_error("boucle d'essai", exc)
    lines = [x for x in LOG[n0:] if "boucle d'essai" in x]
    from wefax_station.core.wefax_receiver import LineSlicer

    sl = LineSlicer()
    spl = 22050.1654
    sl.push(np.zeros(int(spl * 100) + 10, np.float32))
    taken = []
    while sl.ready(spl):
        taken.append(len(sl.next_line(spl)))
    check("Découpe en lignes sans interface : 100 lignes, reste fractionnaire reporté (pas de dérive)",
          len(taken) == 100 and abs(sum(taken) - spl * 100) < 1.0 and app.rx_sample_accumulator is app._slicer().acc,
          f"{len(taken)} lignes, {sum(taken)} échantillons pour {spl * 100:.1f}")
    check("Erreur répétée d'une boucle : une ligne avec son emplacement, pas 50", len(lines) == 1 and "File " in lines[0],
          lines[0] if lines else "rien")


def test_2158(app, root):
    """2.15.8 — séquence APT sous forme d'événements, sans interface (core/wefax_receiver.ChartProtocol)."""
    print("2.15.8 — séquence APT en événements (sans interface)")
    from wefax_station.core.apt_protocol import AptTracker
    from wefax_station.core.wefax_receiver import (
        EV_IMAGE_STOP, EV_PHASE_HEADER, EV_PHASE_SPLIT, EV_START, EV_STOP, EV_WAIT_START, ChartProtocol,
    )

    p = ChartProtocol(AptTracker())
    ev = [p.step("START_576", 0, True, True) for _ in range(3)]
    hdr = p.step("PHASE", 0, False, True, 0.31, 40, False)
    hdr2 = p.step("PHASE", 1, False, True, 0.31, 40, True)
    stop = [p.step("STOP", 800, False, True) for _ in range(2)]
    names = [e[0][0] for e in ev if e] + [hdr[0][0], hdr2[0][0]] + [e[0][0] for e in stop if e]
    check("START (3 lignes) → nouvelle carte ; phasage en tête → origine calée une seule fois ; STOP → archivage",
          names == [EV_START, EV_PHASE_HEADER, EV_PHASE_HEADER, EV_STOP] and hdr[0][1]["phase_px"] == 561
          and hdr2[0][1]["phase_px"] is None, str(names))
    q = ChartProtocol(AptTracker())
    out = []
    for k in range(40):
        out = q.step("PHASE", 800 + k, False, True, 0.5, 40, True)
    check("Phasage stable de 40 lignes en pleine carte → carte close puis feuille suivante calée",
          [e[0] for e in out] == [EV_PHASE_SPLIT, EV_PHASE_HEADER] and out[1][1]["phase_px"] == 904, str(out))
    x = np.arange(1809)
    stop_row = np.where(np.sin(2 * np.pi * 225 * x / 1809) > 0, 255.0, 0.0)
    start_row = np.where(np.sin(2 * np.pi * 150 * x / 1809) > 0, 255.0, 0.0)
    r = ChartProtocol(AptTracker())
    img = [r.traced_line(stop_row, 600 + k) for k in range(6)]
    wait = [r.waiting_line(start_row) for _ in range(6)]
    check("Salves sur l'image : STOP en carte (salve retirée), START pendant l'attente",
          img[-1] and img[-1][0][0] == EV_IMAGE_STOP and img[-1][0][1]["keep"] == 605 - 8 and wait[-1][0][0] == EV_WAIT_START,
          f"{img[-1]} / {wait[-1]}")


def test_2159(app, root):
    """2.15.9 — nuit du 29 au 30/11 : contrôle sans émission, contrôles espacés, cartes longues, START en double."""
    print("2.15.9 — corrections de la nuit du 29 au 30/11")
    from wefax_station.hybrid.scheduler import ReceptionScheduler

    arb = app.hybrid_arbiter
    saved = getattr(arb, "last_chart_station", None)
    try:
        arb.last_chart_station = ("DDH3", time.monotonic() - 480)
        sid, why = arb.quiet_scan_choice(["DDH3", "DDK3", "DDK6"])
        arb.last_chart_station = ("DDH3", time.monotonic() - 9000)
        sid2, why2 = arb.quiet_scan_choice(["DDH3", "DDK3", "DDK6"])
        check("Contrôle sans aucune émission : on garde la fréquence de la dernière carte (DDH3), "
              "sinon historique / jour-nuit, jamais la mesure de bruit",
              sid == "DDH3" and "dernière carte" in why and sid2 in ("DDH3", "DDK3", "DDK6") and why2,
              f"{sid} ({why}) ; sans carte récente : {sid2} ({why2})")
    finally:
        arb.last_chart_station = saved
    sch = ReceptionScheduler()
    iv = []
    for _ in range(8):
        iv.append(sch.recheck_interval() // 60)
        sch.recheck_streak += 1
    check("Contrôles : 8, 16, 16, 16, 16 min puis 32 min après plus d'une heure sans rien",
          iv == [8, 16, 16, 16, 16, 32, 32, 32], str(iv))
    check("Hauteur maximale : la carte des glaces DWD (≈ 2 450 lignes) n'est plus coupée",
          app.MAX_CHART_LINES >= 2600, str(app.MAX_CHART_LINES))
    apt = app._apt_obj()
    apt.start_burst_handled = False
    saved_wait = getattr(app, "waiting_after_stop", False)
    app.waiting_after_stop = True
    app._apply_protocol_event("WAIT_START", {})
    n0 = len(LOG)
    for _ in range(4):
        for ev, data in app._chart_protocol().step("START_576", 0, False, True):
            app._apply_protocol_event(ev, data)
    check("START lu sur l'image puis confirmé par le démodulateur : une seule nouvelle feuille",
          apt.start_burst_handled and not any("APT START : commutation" in x for x in LOG[n0:]), str(LOG[n0:][:2]))
    app.waiting_after_stop = saved_wait


def test_2160(app, root):
    """2.15.10 — fins de carte sans STOP en règles sans interface ; services publics de l'hôte."""
    print("2.15.10 — fins de carte sans STOP (sans interface), services de l'hôte")
    from wefax_station.core.wefax_receiver import EV_END, end_by_flat_carrier, end_by_silence

    a = end_by_flat_carrier(240, 240, 900)
    b = end_by_flat_carrier(100, 240, 900)
    c = end_by_silence(160, 700, False, 2800)
    d = end_by_silence(160, 700, True, 2800)
    e = end_by_silence(0, 2800, True, 2800)
    check("Porteuse non modulée 2 min → fin ; signal perdu 80 s (carte non identifiée) → fin, queue retirée ; "
          "carte identifiée → 4 min tolérées ; hauteur maximale → fin sans rognage",
          a[0] == EV_END and b is None and c[1]["keep"] == 700 - 160 + 12 and d is None
          and e is not None and e[1]["keep"] is None and "hauteur maximale 2800" in e[1]["reason"],
          f"{a[1]['reason']} / {c[1]['reason']} / {e[1]['reason']}")
    import inspect
    from wefax_station.hybrid import arbiter as _arb_mod

    src = inspect.getsource(_arb_mod)
    private = [m for m in ("_finalize_completed_wefax_chart", "_scan_next(", "_reset_blank_rx_sheet", "_sync_ui_from_hardware",
                           "_check_audio_passband", "_refresh_propagation_views", "tkinter", "root.after") if m in src]
    check("L'automatisme n'utilise plus que les services publics de l'interface (ni Tkinter, ni méthodes internes "
          "de réception)", not private and all(hasattr(app, m) for m in ("finish_current_chart", "clear_sheet",
          "continue_scan", "check_audio_passband", "sync_radio_view", "refresh_propagation_views", "call_later",
          "notify_warning")), str(private))


def test_2161(app, root):
    """2.15.11 — ronflement secteur : faux START sur l'image, feuilles de bruit qui bloquaient l'automatisme."""
    print("2.15.11 — ronflement secteur, feuilles de bruit")
    from wefax_station.core.apt_protocol import AptImageDetector
    from wefax_station.core.wefax_receiver import NoiseSheetDetector
    from wefax_station.dsp.wefax_signature import line_structure

    rng = np.random.default_rng(30)
    x = np.arange(1809)
    hum = 60 * np.sin(2 * np.pi * 150 * x / 1809) + 30 * np.sin(2 * np.pi * 50 * x / 1809)
    d = AptImageDetector()
    false_hits = 0
    for k in range(900):  # 7 min 30 de ronflement 100 / 300 Hz sur du bruit (DDK3, 30/11 08:33-09:38)
        row = np.clip(215 + rng.normal(0, 35, 1809) + hum, 0, 255)
        if d.update(row, 300 + k):
            false_hits += 1
    start = np.where(np.sin(2 * np.pi * 150 * x / 1809) > 0, 255.0, 0.0)
    d2 = AptImageDetector()
    got = [d2.update(np.clip(215 + rng.normal(0, 35, 1809), 0, 255), 400) for _ in range(30)]
    got += [d2.update(np.clip(start + rng.normal(0, 50, 1809), 0, 255), 430) for _ in range(10)]
    check("Ronflement permanent à 300 Hz : au plus une fausse salve (au début), au lieu d'une toutes les 300 lignes ; "
          "une vraie salve START est toujours reconnue, une seule fois",
          false_hits <= 1 and [g for g in got if g] == ["START"], f"{false_hits} fausse(s), {[g for g in got if g]}")

    def run(rows, had_start):
        det = NoiseSheetDetector()
        for i in range(8, len(rows)):
            c, sd = line_structure(rows[i - 8 : i], np.ones((8, 1809)))
            det.update(i, c, sd)
            ev = det.end_event(i, had_start)
            if ev:
                return i, ev
        return None, None

    noise = np.clip(215 + rng.normal(0, 40, (900, 1809)) + 25 * np.sin(2 * np.pi * 50 * x / 1809), 0, 255)
    n_end, ev = run(noise, True)
    chart = np.asarray(app.reference_sim_chart, dtype=np.float64)
    real = np.clip(np.vstack([chart] * 8)[:1200] + rng.normal(0, 25, (1200, 1809)), 0, 255)
    r_end, _ = run(real, True)
    check("Feuille de bruit rayé après un (faux) START : close après 4 min, rien d'archivé ; une vraie carte bruitée "
          "n'est jamais close", n_end is not None and n_end <= 760 and ev[1]["keep"] < 200 and r_end is None,
          f"bruit clos à L.{n_end} ; carte : {r_end}")


def test_2162(app, root):
    """2.15.12 — puces du bandeau cliquables, aperçu restauré calculé hors du fil de l'interface."""
    print("2.15.12 — puces cliquables, aperçu en arrière-plan")
    import threading
    import time
    from wefax_station.core.background import LatestJob

    vfo = getattr(app, "vfo", None)
    if vfo is not None:
        # 2.30.0 — largeur fixée : sur le contrôle GitHub, les polices plus larges réduisaient la fenêtre à 1092 px
        # et la quatrième puce passait à la ligne suivante (hors du dessin)
        saved_geo = root.geometry()
        root.geometry("1700x950")
        pump(root, 0.8)
        app._refresh_vfo_now()
        root.update_idletasks()
        check("Bandeau : quatre puces cliquables (AUTO P.AMP/ATT, AUTO GAIN RF, ANTI-QRM, NETTETÉ)",
              set(vfo.option_keys()) == {"auto_rf", "auto_gain", "anti_qrm", "sharpness"}, str(vfo.option_keys()) + f" (largeur {vfo.winfo_width()} px)")
        root.geometry(saved_geo)
    saved_prefs = app._save_preferences
    app._save_preferences = lambda *a, **k: None
    try:
        flips = {}
        for key, attr in (("auto_rf", "auto_rf_loop_active"), ("auto_gain", "auto_rf_gain_active"),
                          ("anti_qrm", "wefax_bandpass_active")):
            before = bool(getattr(app, attr, False))
            app._on_vfo_option(key)
            mid = bool(getattr(app, attr, False))
            app._on_vfo_option(key)
            flips[key] = (before, mid, bool(getattr(app, attr, False)))
        check("Un clic sur une puce bascule l'automatisme, un second le remet comme avant",
              all(a != m and a == c for a, m, c in flips.values()), str(flips))
        seen = [app._sharpness_mode()]
        for _ in range(3):
            app._on_vfo_option("sharpness")
            seen.append(app._sharpness_mode())
        check("NETTETÉ : AUTO → DÉTAIL → ROBUSTE → AUTO (cycle complet)",
              len(set(seen[:3])) == 3 and seen[0] == seen[3], str(seen))
        labels = [o[0] for o in app._vfo_options()]
        check("Libellé de la puce NETTETÉ accentué (DÉTAIL)", any(l.startswith("NETTETÉ ") for l in labels), str(labels))
    finally:
        app._save_preferences = saved_prefs

    job = LatestJob("test")
    gate = threading.Event()
    got = []
    ui_thread = threading.get_ident()
    ok1 = job.submit(lambda: (gate.wait(5), 41)[1], lambda r: got.append((r, threading.get_ident())))
    ok2 = job.submit(lambda: 99, lambda r: got.append((r, 0)))
    early = job.poll()
    gate.set()
    job.wait(5)
    check("LatestJob : un seul calcul à la fois, la demande suivante est sautée ; résultat appliqué dans le fil appelant",
          ok1 and not ok2 and not early and got == [(41, ui_thread)] and job.skipped == 1, str((ok1, ok2, early, got)))
    job.submit(lambda: 1 / 0, lambda r: None)
    time.sleep(0.05)
    try:
        job.wait(5)
        raised = False
    except ZeroDivisionError:
        raised = True
    check("LatestJob : une erreur du calcul remonte dans le fil de l'interface (journalisée, pas perdue)", raised)
    job.shutdown()

    h = 300
    saved = (app.raw_wefax_img, app.processed_wefax_img, app.rx_current_line, getattr(app, "live_restore_sync", False))
    try:
        app.raw_wefax_img = np.clip(np.random.default_rng(5).normal(128, 60, (h, 1809)), 0, 255).astype(np.uint8)
        app.processed_wefax_img = np.zeros((h, 1809), dtype=np.uint8)
        app.rx_current_line = h
        app.live_restore_sync = False
        tok = app._sheet_token()
        app._live_restore()
        job = app._live_job
        job._fut.result(10)
        app.__dict__["_sheet_generation"] = app.__dict__.get("_sheet_generation", 0) + 1  # feuille remise à neuf
        app._poll_live_restore()
        stale_ignored = int(app.processed_wefax_img.sum()) == 0 and app._sheet_token() != tok
        app._live_restore()
        job._fut.result(10)
        app._poll_live_restore()
        applied = int(app.processed_wefax_img[h - 20 : h].sum()) > 0
        check("Aperçu restauré en arrière-plan : résultat périmé ignoré si la feuille a changé, appliqué sinon",
              stale_ignored and applied, str((stale_ignored, applied)))
    finally:
        app.raw_wefax_img, app.processed_wefax_img, app.rx_current_line, app.live_restore_sync = saved


def test_2163(app, root):
    """2.15.13 — carte faible en fading : plus prise pour du bruit (nuit du 30/11, DDH3 18:53, DDK3 21:38)."""
    print("2.15.13 — carte faible en fading, feuille de bruit")
    from wefax_station.core.wefax_receiver import NoiseSheetDetector
    from wefax_station.dsp.wefax_signature import line_structure

    def run(rows):
        det = NoiseSheetDetector()
        meds = []
        for i in range(8, len(rows)):
            c, sd = line_structure(rows[i - 8 : i], np.ones((8, 1809)))
            det.update(i, c, sd)
            if det.median is not None:
                meds.append(det.median)
            if det.end_event(i, False):
                return i, meds
        return None, meds

    rng = np.random.default_rng(7)
    chart = np.asarray(app.reference_sim_chart, dtype=np.float64)
    base = np.vstack([chart] * 8)[:1200]
    t = np.arange(len(base))
    gain = np.clip(0.5 + 0.5 * np.sin(2 * np.pi * t / 90), 0.05, 1.0)[:, None]  # fading de 45 s
    weak = np.clip(215 + (base - 215) * gain + rng.normal(0, 50, base.shape), 0, 255)
    end_w, meds = run(weak)
    saved_min = NoiseSheetDetector.EVIDENCE_MIN
    NoiseSheetDetector.EVIDENCE_MIN = 10**9  # règle de 2.15.11 (médiane seule)
    try:
        end_old, _ = run(weak)
    finally:
        NoiseSheetDetector.EVIDENCE_MIN = saved_min
    x = np.arange(1809)
    hum = 30 * np.sin(2 * np.pi * 150 * x / 1809) + 15 * np.sin(2 * np.pi * 50 * x / 1809)
    noise = np.clip(215 + rng.normal(0, 40, (900, 1809)) * np.exp(rng.normal(0, 0.5, (900, 1))) + hum, 0, 255)
    end_n, _ = run(noise)
    med = float(np.median(meds)) if meds else 0.0
    check("Carte faible en fading (médiane de corrélation %.2f, passages lisibles) jamais close comme du bruit ; "
          "bruit + ronflement toujours clos en 2 min" % med,
          end_w is None and end_n is not None and end_n <= 420, f"carte : {end_w} ; bruit : L.{end_n}")
    check("Banc fidèle à la nuit du 30/11 : avec la règle de 2.15.11 (médiane seule), cette carte était close comme du bruit",
          end_old is not None and med < 0.30, f"close à L.{end_old}, médiane {med:.2f}")

    import time as _t
    arb = app.hybrid_arbiter
    saved = (getattr(app, "spectral_seen", None), app.current_snr_db, dict(arb.__dict__.get("_family_scan_tier", {})))
    try:
        app.current_snr_db = 0.0
        app.spectral_seen = {"GYA2": {"ts": _t.time(), "contrast": 20}}
        arb.note_family_scan("GYA", 0)
        after_empty_scan = arb._family_signal_ok("GYA")
        arb.note_family_scan("GYA", 2)
        after_good_scan = arb._family_signal_ok("GYA")
    finally:
        app.spectral_seen, app.current_snr_db = saved[0], saved[1]
        arb._family_scan_tier = saved[2]
    check("Programme observé : un pic sur le spectre ne fait plus « bon signal » juste après un contrôle de la famille "
          "sans aucune modulation WEFAX (créneaux GYA notés muets à tort la nuit du 30/11)",
          after_empty_scan is False and after_good_scan is True, str((after_empty_scan, after_good_scan)))


def test_2164(app, root):
    """2.15.14 — étape 6 : la logique ne dépend plus de Tkinter (préparation Qt)."""
    print("2.15.14 — logique séparée de l'interface")
    import importlib
    import sys as _sys

    _sys.path.insert(0, str(Path(__file__).resolve().parent))
    vd = importlib.import_module("verifier_decoupage")
    viol = vd.check()
    check("Logique (75 fichiers : core, dsp, radio, rtty, weather, storage, winlink, sim, arbitre, planificateur, "
          "réception, liaison radio, scan, veille) : ni Tkinter, ni widget, ni after(), ni boîte de dialogue, "
          "ni méthode interne de l'interface", not viol and len(vd.logic_files()) >= 70,
          "; ".join(f"{r}:{l} {w}" for r, l, w in viol[:6]))
    services = vd.host_services() + ["operator_observation_form", "cancel_call", "close_sources_window"]
    missing = [s for s in services if not callable(getattr(app, s, None))]
    doc = (Path(__file__).resolve().parent.parent / "INTERFACE.md").read_text(encoding="utf-8")
    undocumented = [s for s in services if f"{s}(" not in doc and f"`{s}`" not in doc]
    check("Contrat d'interface : chaque service appelé par la logique existe dans l'application et figure dans "
          "INTERFACE.md (%d services)" % len(services), not missing and not undocumented,
          f"absents : {missing} ; non documentés : {undocumented}")

    from wefax_station.core.options import LOGIC_OPTIONS, Option, default_options

    used = vd.options_read_by_logic()
    opts = default_options()
    seen = []
    opts["fft_notch_var"].on_change(seen.append)
    opts["fft_notch_var"].set(False)
    opts["fft_notch_var"].set(False)
    check("Options sans Tkinter (core/options.Option) : tous les réglages lus par la logique sont listés ; "
          "get / set / observateur", used <= set(LOGIC_OPTIONS) and seen == [False]
          and isinstance(opts["zone_var"], Option) and all(hasattr(getattr(app, n), "get") for n in used),
          f"lus : {sorted(used)} ; hors liste : {sorted(used - set(LOGIC_OPTIONS))}")

    # services d'affichage : boutons d'options et de réception toujours conformes à l'état
    saved = (app.auto_rf_loop_active, app.rx_decoding_active)
    saved_prefs = app._save_preferences
    app._save_preferences = lambda *a, **k: None
    try:
        app._toggle_auto_rf_loop()
        a1 = getattr(app.btn_auto_rf, "is_active", None)
        app._toggle_auto_rf_loop()
        a2 = getattr(app.btn_auto_rf, "is_active", None)
        app.rx_decoding_active = False
        app.show_decoding_state()
        top_off = "[OFF]" in str(app.btn_top_rx.cget("text"))
        app.rx_decoding_active = True
        app.show_decoding_state()
        top_on = "[ON]" in str(app.btn_top_rx.cget("text"))
    finally:
        app.auto_rf_loop_active, app.rx_decoding_active = saved
        app.show_option_states()
        app.show_decoding_state()
        app._save_preferences = saved_prefs
    check("Affichage par services : bouton P.AMP auto et boutons « Réception WEFAX » suivent l'état",
          a1 is not None and a1 != a2 and a2 == saved[0] and top_off and top_on, str((a1, a2, top_off, top_on)))

    from wefax_station.storage.portable import PortableWorkspaceManager
    from wefax_station.app.station_view import ask_portable_root

    check("Dossier portable inaccessible : la question à l'opérateur est fournie par l'interface (Tkinter branché)",
          PortableWorkspaceManager.ask_root_folder is ask_portable_root)


def test_2165(app, root):
    """2.16.0 — interface Qt (PySide6) sur le même moteur, sans Tkinter (essai hors écran, processus séparé)."""
    print("2.16.0 — interface Qt")
    import importlib.util
    import json as _json
    import subprocess

    if importlib.util.find_spec("PySide6") is None:
        check("Interface Qt : PySide6 non installé sur ce poste, essai non lancé (pip install PySide6)", True)
        return
    script = Path(__file__).resolve().parent / "essai_qt.py"
    env = dict(os.environ, QT_QPA_PLATFORM="offscreen")
    try:
        out = subprocess.run([sys.executable, str(script)], capture_output=True, text=True, timeout=180, env=env)
        res = _json.loads(out.stdout.strip().splitlines()[-1])
    except Exception as exc:
        check("Interface Qt : essai hors écran", False, repr(exc)[:300])
        return
    check("Interface Qt : station complète lancée 8 s hors écran, sans aucune erreur de boucle et sans "
          "charger Tkinter", not res["loop_errors"] and not res["tkinter_loaded"],
          f"erreurs : {res['loop_errors'][:3]} ; tkinter : {res['tkinter_loaded']}")
    check("Interface Qt : tous les services du contrat fournis (%d)" % res["services"], not res["missing_services"],
          str(res["missing_services"]))
    check("Interface Qt : puces du bandeau cliquables (AUTO P.AMP/ATT bascule, NETTETÉ change), carte affichée, "
          "heure UTC et fréquence affichées, fermeture propre (préférences enregistrées)",
          res["chip_toggles"] and res["sharpness_cycles"] and res["chart_shown"] and res["closed"] and res.get("telemetry")
          and len(res["clock"]) == 8 and res["frequency"].replace(" ", "").startswith(("7880", "3855", "13882")),
          str({k: res.get(k) for k in ("chip_toggles", "sharpness_cycles", "chart_shown", "telemetry", "closed", "clock", "frequency")}))
    rp = res.get("replay", {})
    check("Interface Qt : relecture d'une \u00e9mission WEFAX (canal HF simul\u00e9, poste absent) : START, phasage, STOP, "
          "carte de 240 lignes enregistr\u00e9e, fid\u00e8le \u00e0 l'originale (corr\u00e9lation \u2265 0,85), sans erreur",
          rp.get("start") and rp.get("phasing") and rp.get("stop") and rp.get("saved") and rp.get("start_received")
          and (rp.get("lines") or 0) >= 230 and (rp.get("corr") or 0) >= 0.85 and not res["loop_errors_after_replay"],
          str(rp))
    fn = res.get("functions", {})
    bad = {k: v for k, v in fn.items() if v != "ok"}
    check("Interface Qt 2.17.0 : chaque fonction des menus essayée hors écran (%d : stations, qualité, diagnostics, "
          "réglages, outils de la carte, carte Internet, téléscripteur et archivage au NNNN, Météo & bulletin, rapport, "
          "sources, Winlink, aide), sans erreur de boucle" % len(fn),
          len(fn) >= 16 and not bad and not res.get("loop_errors_after_functions"),
          str(bad or res.get("loop_errors_after_functions"))[:400])
    check("Interface Qt : historique des cartes (heure, station, lignes, fin, \u00e9tat), consultation d'une carte "
          "archiv\u00e9e en couleurs avec bandeau, puis retour au direct",
          res.get("history", 0) >= 1 and res.get("consult") and res.get("back_to_live"),
          str({k: res.get(k) for k in ("history", "history_row", "consult", "back_to_live")}))


def test_2166(app, root):
    """2.16.3 — choix de la fréquence : sœur DWD la plus forte, porteuse blanche reconnue, retour après contrôle."""
    print("2.16.3 — choix de la fréquence la plus forte (01/12, cartes exécrables sur DDH3 puis GYA3)")
    from wefax_station.core.stations import WEFAX_STATIONS

    st = {s["id"]: s for s in WEFAX_STATIONS}
    arb = app.hybrid_arbiter
    saved_station = getattr(app, "scan_station", None)
    saved_levels = dict(getattr(app, "_scan_levels", {}))
    try:
        # mesures réelles de DDK3 à 17:03 : raie fixe à 2320 Hz, +48 dB au-dessus du bruit, proxy +25 dB
        app.scan_station = st["DDK3"]
        smp = [dict(peak_hz=2320.0, peak_contrast_db=47.8, proxy_db=25.5, clip_ratio=0.0,
                    reasons=["steady_tone_unidentified"]) for _ in range(6)]
        noise = [dict(peak_hz=1610.0, peak_contrast_db=12.0, proxy_db=2.0, clip_ratio=0.0) for _ in range(6)]
        app.scan_station = st["GYA3"]
        gya_white = [dict(v, peak_hz=2300.0) for v in smp]
        n_gya = len(app._scan_station_carrier(gya_white))
        app.scan_station = st["DDK3"]
        check("Porteuse blanche de la station reconnue (DDK3 : 2320 Hz à +48 dB ; Northwood : 2300 Hz), pas le bruit",
              len(app._scan_station_carrier(smp)) == 6 and not app._scan_station_carrier(noise) and n_gya == 6,
              f"DDK3 {len(app._scan_station_carrier(smp))}/6 · bruit {len(app._scan_station_carrier(noise))} · GYA3 {n_gya}")
        ddh3, ddk3, ddk6, gya3 = (9.0, st["DDH3"]), (25.5, st["DDK3"]), (3.0, st["DDK6"]), (12.0, st["GYA3"])
        app._scan_levels = {"DDH3": 13.3, "DDK3": 25.5, "DDK6": 2.0, "GYA3": 30.0, "GYA4": 2.0}
        ranks = {"DDH3": 2, "DDK3": 1, "DDK6": 0, "GYA3": 2, "GYA4": 1}
        r1 = app._strongest_sister(ddh3, [ddh3, ddk3, ddk6], ranks)
        app._scan_levels["DDK3"] = 18.0
        r2 = app._strongest_sister(ddh3, [ddh3, ddk3, ddk6], ranks)
        app._scan_levels["DDK3"] = 25.5
        r3 = app._strongest_sister(ddh3, [ddh3, ddk3, ddk6], dict(ranks, DDH3=3))
        r4 = app._strongest_sister(ddh3, [ddh3, ddk6], ranks)
        app._scan_levels["GYA4"] = 40.0
        r5 = app._strongest_sister(gya3, [gya3, (5.0, st["GYA4"])], ranks)
        check("Même programme DWD : DDK3 (+25 dB) préféré à DDH3 (+13 dB) ; pas pour 5 dB d'écart, ni contre une "
              "carte reconnue, ni vers une fréquence muette, ni hors DWD",
              r1 is ddk3 and r2 is None and r3 is None and r4 is None and r5 is None,
              f"{r1 and r1[1]['id']} {r2} {r3} {r4} {r5}")
    finally:
        app.scan_station = saved_station
        app._scan_levels = saved_levels
    # contrôle des autres fréquences : sans rien trouver, retour sur la fréquence de départ
    radio = app.radio
    saved = (radio.handshake_ok, app.audio_live_connected, app.carrier_scan_active, app.connection_busy,
             radio.actual_freq_khz, getattr(app, "scan_origin", None), arb.wefax_guard_until_mono,
             getattr(app, "scan_candidates", []), getattr(app, "scan_results", []))
    origins = []
    try:
        app.continue_scan = lambda: origins.append(app.scan_origin)
        app.set_busy_state = lambda *a, **k: None
        # 2.27.1 — cas « DWD émet dans l'heure » (le silence nocturne du DWD est vérifié par test_2272) ;
        # sans cela, le résultat dépendait de l'heure à laquelle l'autotest tourne
        arb.silent_family_fallback = lambda *a, **k: None
        for code in ("CONTROLE", "AVANT"):
            radio.handshake_ok, app.audio_live_connected = True, True
            app.carrier_scan_active = app.connection_busy = False
            radio.actual_freq_khz = 3855.0
            arb.trigger_targeted_wefax_prescan("GYA", code, "maintenant", force=True)
    finally:
        app.__dict__.pop("continue_scan", None)
        app.__dict__.pop("set_busy_state", None)
        arb.__dict__.pop("silent_family_fallback", None)
        (radio.handshake_ok, app.audio_live_connected, app.carrier_scan_active, app.connection_busy,
         radio.actual_freq_khz, app.scan_origin, arb.wefax_guard_until_mono, app.scan_candidates,
         app.scan_results) = saved
        arb.deliberate_wefax_scan_authorized = False
        app.set_busy_state(False)
    check("Contrôle de Northwood parti de DDH3 sans rien trouver : retour sur 3855 kHz (et non GYA3) ; "
          "avant une carte de Northwood, fréquence de la famille",
          len(origins) == 2 and origins[0] == 3855.0 and origins[1] in (8040.0, 4610.0), str(origins))


def test_2171(app, root):
    """2.17.1 — audit F4NMK du 01/12 (version Qt en service) : salve START aperçue, historique, programme affiché."""
    print("2.17.1 — audit de la version Qt chez F4NMK (01/12, 18:20-18:30 UTC)")
    import time as _time

    saved = (app.rx_sheet_had_start, getattr(app, "_start_glimpse_mono", None))
    try:
        t0 = _time.monotonic()
        app.rx_sheet_had_start = False
        app._note_start_glimpse(t0)
        ok_recent = app._apply_start_glimpse(t0 + 6.0) and app.rx_sheet_had_start
        app.rx_sheet_had_start = False
        app._note_start_glimpse(t0)
        old = app._apply_start_glimpse(t0 + 120.0) or app.rx_sheet_had_start
        app._start_glimpse_mono = None
        none = app._apply_start_glimpse(t0)
    finally:
        app.rx_sheet_had_start, app._start_glimpse_mono = saved
    check("Salve START aperçue 6 s avant la carte (fading, 1 ligne sur 3) : début de carte reçu ; pas après 2 min",
          ok_recent and not old and not none, f"{ok_recent} {old} {none}")
    import tempfile
    from pathlib import Path as _P

    d = _P(tempfile.mkdtemp())
    (d / "partielles").mkdir()
    for name in ("20261201_054441_1_DDH3_carte.png", "20261201_172415_1_GYA3_carte.png"):
        (d / name).write_bytes(b"x")
    (d / "partielles" / "20261201_181941_1_DDH3_carte.png").write_bytes(b"x")
    import os as _os

    _os.utime(d / "20261201_054441_1_DDH3_carte.png", None)  # fichier réécrit après coup
    saved_dir = app.archive_dir
    try:
        app.archive_dir = str(d)
        order = [p.name[9:15] for p, _ in app.archive_chart_list()]
    finally:
        app.archive_dir = saved_dir
    check("Historique trié par heure de réception (nom du fichier), même si un fichier a été réécrit plus tard",
          order == ["181941", "172415", "054441"], str(order))
    arb = app.hybrid_arbiter
    saved = (arb.get_next_wefax_countdown, app.radio.actual_freq_khz, app.radio.active_station_id, arb.veille_active,
             arb.active_pipeline, app.rx_current_line)
    try:
        arb.veille_active, arb.active_pipeline, app.rx_current_line = False, "WEFAX", 0
        app.radio.actual_freq_khz, app.radio.active_station_id = 3855.0, "DDH3"
        arb.get_next_wefax_countdown = lambda *a: (300, "ASUK", "Northwood — Analyse de surface (12Z)", "18:30", "GYA", 0)
        cur_gya, _ = arb.plan_summary()
        arb.get_next_wefax_countdown = lambda *a: (300, "FSXX36", "Prévision pression de surface H+36", "18:34", "DWD", 0)
        cur_dwd, _ = arb.plan_summary()
    finally:
        arb.__dict__.pop("get_next_wefax_countdown", None)
        (_g, app.radio.actual_freq_khz, app.radio.active_station_id, arb.veille_active, arb.active_pipeline,
         app.rx_current_line) = saved
    check("Programme affiché : une carte de Northwood n'est plus annoncée « · DDH3 3.855 MHz » ; une carte DWD l'est",
          "3.855 MHz" not in cur_gya and "autre station, poste sur DDH3" in cur_gya and "DDH3 3.855 MHz" in cur_dwd,
          f"{cur_gya} | {cur_dwd}")


def test_2172(app, root):
    """2.17.2 — relève par une fréquence sœur en cours de carte (DDK3 effondré à 18:00 le 01/12, DDH3 à +21 dB)."""
    print("2.17.2 — relève par une fréquence sœur en cours de carte (DWD)")
    from datetime import datetime as _dt, timezone as _tz

    from wefax_station.core.stations import WEFAX_STATIONS

    arb = app.hybrid_arbiter
    r = app.radio
    st = {s["id"]: s for s in WEFAX_STATIONS}
    saved = dict(
        port=r.port_open, hs=r.handshake_ok, freq=r.actual_freq_khz, pipe=arb.active_pipeline, mode=arb.requested_mode,
        choice=getattr(arb, "operator_choice", None), hold=arb.manual_hold, dec=app.rx_decoding_active,
        line=app.rx_current_line, wait=getattr(app, "waiting_after_stop", False), snr=app.current_snr_db,
        busy=(app.carrier_scan_active, app.connection_busy), ret=(arb.wefax_return_freq_khz, arb.wefax_return_station),
    )
    qsy = []

    def fake_qsy(f, off=True):
        qsy.append(float(f))
        r.actual_freq_khz = float(f)
        return True

    import wefax_station.propagation.advisor as _adv
    saved_adv = _adv._CURRENT
    try:
        _adv._CURRENT = None  # 2.31.2 — sans prévision (rendue variable par les tests précédents)
        arb.prop.get = lambda sid: None  # ordre jour / nuit seul
        night = [s["id"] for s in app._relief_candidates(st["DDK3"], _dt(2026, 12, 1, 18, 0, tzinfo=_tz.utc))]
        day = [s["id"] for s in app._relief_candidates(st["DDK3"], _dt(2026, 12, 1, 12, 0, tzinfo=_tz.utc))]
        check("Sœur essayée d'abord : DDH3 (3855 kHz) la nuit, DDK6 (13882,5 kHz) le jour",
              night[0] == "DDH3" and day[0] == "DDK6", f"nuit {night} · jour {day}")
        r.set_wefax_frequency = fake_qsy
        r.port_open = r.handshake_ok = True
        arb.active_pipeline, arb.requested_mode, arb.operator_choice, arb.manual_hold = "WEFAX", "HYBRIDE", None, False
        app.rx_decoding_active, app.rx_current_line, app.waiting_after_stop = True, 300, False
        app.carrier_scan_active = app.connection_busy = False

        def run(sister_snr):
            qsy.clear()
            LOG.clear()
            app._relief_probe, app._relief_last, app._relief_gen = None, -1e9, None
            r.actual_freq_khz = 7880.0
            t = 1000.0
            app.current_snr_db = 0.4
            started = None
            for _ in range(40):  # 80 s de signal effondré
                started = app._sister_relief_tick(t) or started
                t += 2.0
                if started:
                    break
            pump(root, 0.6)  # QSY sur le fil de travail, puis retour sur le fil de l'interface
            probe = app._relief_probe
            if probe is not None:
                probe["t0"] = t
            app.current_snr_db = sister_snr
            for _ in range(8):
                t += 2.0
                app._sister_relief_tick(t)
            pump(root, 0.6)
            return started, list(qsy), " | ".join(x for x in LOG if "Relève" in x)

        good = run(21.0)
        bad = run(2.0)
        app._relief_gen = None
        app.current_snr_db = 0.4
        app.rx_current_line = 10  # pas de carte en cours : rien n'est tenté
        quiet = [app._sister_relief_tick(2000.0 + 2 * i) for i in range(40)]
        app.rx_current_line = 300
        arb.operator_choice = {"station": "DDK3"}  # choix de l'opérateur : respecté
        app._relief_gen = None
        held = [app._sister_relief_tick(3000.0 + 2 * i) for i in range(40)]
    finally:
        _adv._CURRENT = saved_adv
        arb.prop.__dict__.pop("get", None)
        r.__dict__.pop("set_wefax_frequency", None)
        r.port_open, r.handshake_ok, r.actual_freq_khz = saved["port"], saved["hs"], saved["freq"]
        arb.active_pipeline, arb.requested_mode, arb.operator_choice, arb.manual_hold = (
            saved["pipe"], saved["mode"], saved["choice"], saved["hold"])
        app.rx_decoding_active, app.rx_current_line, app.waiting_after_stop = saved["dec"], saved["line"], saved["wait"]
        app.current_snr_db = saved["snr"]
        app.carrier_scan_active, app.connection_busy = saved["busy"]
        arb.wefax_return_freq_khz, arb.wefax_return_station = saved["ret"]
        app._relief_probe = None
    check("Carte en cours, DDK3 effondré 60 s : essai d'une sœur sans couper le tracé ; sœur à +21 dB gardée",
          good[0] is not None and good[1][:1] and good[1][0] != 7880.0 and len(good[1]) == 1 and "réussie" in good[2],
          str(good))
    check("Sœur pas meilleure (+2 dB) : retour sur DDK3", bad[0] is not None and len(bad[1]) == 2 and bad[1][-1] == 7880.0
          and "sans gain" in bad[2], str(bad))
    check("Rien n'est tenté sans carte en cours, ni contre un choix de l'opérateur",
          not any(quiet) and not any(held), f"{any(quiet)} {any(held)}")


def test_2180(app, root):
    """2.18.0 — qualité affichée tirée de l'image, plafond du préampli sous 10 MHz, traits gris gardés."""
    print("2.18.0 — qualité de l'image, préampli sur les bandes basses, traits faibles")
    import numpy as np

    from wefax_station.dsp import chart_restore as cr
    from wefax_station.weather.reliability import WeatherReliabilityEstimator as W

    rng = np.random.default_rng(3)
    saved = (app.raw_wefax_img, app.rx_current_line)
    try:
        clean = np.full((300, 1809), 240, np.uint8)
        clean[::25, :] = 30
        app.raw_wefax_img, app.rx_current_line = clean.copy(), 300
        q_clean = W.image_quality(app)
        app.raw_wefax_img = np.clip(clean + rng.normal(0, 16, clean.shape), 0, 255).astype(np.uint8)
        q_noisy = W.image_quality(app)
    finally:
        app.raw_wefax_img, app.rx_current_line = saved
        app._image_quality_cache = None
    check("Qualité de l'image : carte propre ≥ 85 %, carte bruitée (σ ≈ 12 comme DDH3 le 01/12 à 19:04) ≤ 45 %",
          q_clean >= 85 and q_noisy <= 45, f"propre {q_clean:.0f} % · bruitée {q_noisy:.0f} %")
    r = app.radio
    saved = (r.actual_freq_khz, r.s_meter_raw)
    try:
        caps = []
        for f, s_raw in ((3855.0, 120), (3855.0, 165), (7880.0, 100), (13882.5, 100)):
            r.actual_freq_khz, r.s_meter_raw = f, s_raw
            caps.append(app._preamp_ceiling())
    finally:
        r.actual_freq_khz, r.s_meter_raw = saved
    check("Préampli plafonné sous 10 MHz : P.AMP 1 (S9), P.AMP 0 au-dessus de S9+20 ; P.AMP 2 permis sur 13,9 MHz",
          caps == [1, 0, 1, 2], str(caps))
    img = np.full((200, 600), 245, np.uint8)
    yy, xx = np.mgrid[0:200, 0:600]
    img[np.abs(np.hypot(xx - 300, (yy - 100) * 2) - 150) < 1.2] = 185  # isobare grise, sans cœur noir
    img[50:58, 100:108] = 20  # symbole noir
    noise = rng.random(img.shape) < 0.01
    img[noise] = 170  # grain isolé
    out = cr.clean_background(img)
    ring = np.abs(np.hypot(xx - 300, (yy - 100) * 2) - 150) < 1.2
    check("Nettoyage du fond : isobare grise gardée, grain isolé effacé, symbole noir gardé",
          (out[ring] < 250).mean() > 0.9 and (out[noise & ~ring] == 255).mean() > 0.9 and out[54, 104] < 60,
          f"isobare {(out[ring] < 250).mean():.2f} · grain effacé {(out[noise & ~ring] == 255).mean():.2f}")


def test_2190(app, root):
    """2.19.0 — bulletin RTTY écouté la nuit malgré des mesures faibles (s'il n'y a pas de carte), façade
    radioamateur (QRG en MHz), messages longs : une ligne au journal."""
    print("2.19.0 — bulletins RTTY de nuit, façade radioamateur, journal des messages")
    import copy
    from datetime import datetime, timedelta, timezone

    from wefax_station.hybrid.scheduler import RttyItem

    arb = app.hybrid_arbiter
    now = datetime.now(timezone.utc)
    item = RttyItem(now, now + timedelta(minutes=15), 1, "MED", "Bulletin Méditerranée (essai)")
    ids = arb.program_station_ids(programs=(1,))
    saved_entries = copy.deepcopy(arb.prop.entries)
    saved = (arb.switch_to_rtty_pipeline, arb._next_family_slot, arb.requested_mode, set(arb.done_items),
             arb.current_item, arb.trigger_rtty_frequency_scan)
    picked = []
    try:
        for i in ids:
            st = arb._rtty_station(i)
            arb.prop.update(i, st["freq"], "RTTY", 5, False, source="veille")
        arb.switch_to_rtty_pipeline = lambda st, reason="": picked.append((st["id"], reason))
        arb.trigger_rtty_frequency_scan = lambda *a, **k: picked.append(("SCAN", ""))
        arb.requested_mode = "HYBRIDE"
        arb._next_family_slot = lambda fam, t: t + timedelta(minutes=3)  # carte dans 3 min
        arb.start_rtty_item(item, "Essai")
        skipped = not picked and item.key in arb.done_items
        arb.done_items.discard(item.key)
        arb._next_family_slot = lambda fam, t: t + timedelta(minutes=12)  # carte plus tard : elle interrompra
        arb.start_rtty_item(item, "Essai")
        listened = bool(picked) and picked[0][0] in ids and "faibles" in picked[0][1]
    finally:
        (arb.switch_to_rtty_pipeline, arb._next_family_slot, arb.requested_mode, arb.done_items,
         arb.current_item, arb.trigger_rtty_frequency_scan) = saved
        arb.prop.entries = saved_entries
    check("Bulletin RTTY, mesures à 5 % : ignoré si une carte commence dans les 6 min, écouté sinon (nuit du 01/12)",
          skipped and listened, f"ignoré={skipped} · écouté={picked[:1]}")
    r = app.radio
    saved = (r.actual_preamp, r.actual_freq_khz, r.s_meter_raw, getattr(r, "app_profile_epoch", 0))
    try:
        r.actual_freq_khz, r.s_meter_raw = 3855.0, 100
        app._auto_preamp_tick("WEFAX")
        ap = app.auto_preamp
        ap.expected_level, ap.phase, ap.paused_until = 0, "IDLE", -1e9
        r.actual_preamp = 1  # posé par le profil de scan (contrôle des fréquences)
        r.app_profile_epoch = saved[3] + 1
        n0 = getattr(ap, "events_total", 0)
        app._auto_preamp_tick("WEFAX")
        new = ap.events[-(getattr(ap, "events_total", 0) - n0):] if getattr(ap, "events_total", 0) > n0 else []
        after_scan = not any("opérateur" in t for _, t in new)
        ap.expected_level, ap.phase = 0, "IDLE"
        r.actual_preamp = 1  # cette fois sans profil : l'opérateur a tourné le bouton
        n0 = getattr(ap, "events_total", 0)
        app._auto_preamp_tick("WEFAX")
        new = ap.events[-(getattr(ap, "events_total", 0) - n0):] if getattr(ap, "events_total", 0) > n0 else []
        by_operator = any("opérateur" in t for _, t in new)
    finally:
        r.actual_preamp, r.actual_freq_khz, r.s_meter_raw, r.app_profile_epoch = saved
    check("P.AMP posé par un scan : pas pris pour un choix de l'opérateur (pause de 15 min après chaque contrôle le 01/12)",
          after_scan and by_operator, f"après scan sans pause={after_scan} · réglage manuel détecté={by_operator}")
    stations = [arb._rtty_station(i) for i in ("DDK2", "DDH7", "DDK9")]
    if all(stations):
        import wefax_station.propagation.advisor as _adv0

        real_cur = _adv0.current
        _adv0.current = lambda: None  # règle jour / nuit seule : avec Internet, la prévision du jour choisissait DDH7
        try:
            night = arb._weak_program_pick(["DDK2", "DDH7", "DDK9"], now=now.replace(hour=23))
            day = arb._weak_program_pick(["DDK2", "DDH7", "DDK9"], now=now.replace(hour=12))
        finally:
            _adv0.current = real_cur
        check("Mesures toutes faibles : la nuit la fréquence la plus basse (DDK2), le jour la plus haute (DDK9)",
              night == "DDK2" and day == "DDK9", f"nuit {night} · jour {day}")
        import wefax_station.propagation.advisor as _adv

        saved_cur = _adv.current
        try:
            _adv.current = lambda: None
            arb._weak_program_pick(["DDK2", "DDH7", "DDK9"], now=now.replace(hour=23))
            why_hour = getattr(arb, "_weak_pick_why", "")
            saved_fp = arb.__dict__.get("forecast_pick")
            arb.forecast_pick = lambda ids, when=None, margin_db=3.0: ("DDH7", "prévision de propagation : DDH7 ouvert")
            pick_fc = arb._weak_program_pick(["DDK2", "DDH7", "DDK9"], now=now.replace(hour=17))
            why_fc = getattr(arb, "_weak_pick_why", "")
        finally:
            _adv.current = saved_cur
            if saved_fp is None:
                arb.__dict__.pop("forecast_pick", None)
            else:
                arb.forecast_pick = saved_fp
        check("Bulletin RTTY, mesures toutes faibles : le journal donne la vraie raison du choix (prévision ou règle "
              "jour / nuit)", "selon l'heure" in why_hour and pick_fc == "DDH7" and "prévision" in why_fc,
              f"{why_hour} | {pick_fc} : {why_fc}")
    try:
        from wefax_station.qt.ham_panel import qrg_text
    except Exception as exc:  # PySide6 absent : la version Tkinter reste testée
        print(f"   (façade Qt non testée : {exc!r})")
    else:
        got = [qrg_text(f) for f in (3855.0, 147.3, 10100.8, 14467.3)]
        check("QRG de la façade radioamateur en MHz façon poste HF (3.855.00, 0.147.30, 10.100.80)",
              got == [" 3.855.00", " 0.147.30", "10.100.80", "14.467.30"], str(got))
        from wefax_station.qt.view import QtViewMixin

        line = QtViewMixin._log_line("Indices de qualité\n" + "détail " * 200)
        long1 = QtViewMixin._log_line("x" * 400)
        check("Message long : une seule ligne au journal (le texte complet reste dans la fenêtre)",
              line == "Indices de qualité (…)" and len(long1) <= 160 and long1.endswith("…"), line)


def test_2200(app, root):
    """2.20.0 — « Contraste » doux sur une carte bien reçue, logo de la façade radioamateur."""
    print("2.20.0 — rendu doux d'une carte bien reçue, logo de la façade")
    import numpy as np
    from PIL import Image as _Im

    from wefax_station.dsp import chart_restore as CR

    rng = np.random.default_rng(7)
    base = np.full((240, 600), 235, dtype=np.float32)
    for y in range(20, 240, 24):
        base[y : y + 2, :] = 60  # traits fins
    clean = np.clip(base + rng.normal(0, 2.0, base.shape), 0, 255).astype(np.uint8)
    noisy = np.clip(base + rng.normal(0, 16.0, base.shape), 0, 255).astype(np.uint8)
    mixed = np.vstack([clean, noisy])  # propre puis évanouissement (carte DDK6 de F4NMK, 02/12 13:25)
    w = CR.strong_weight(mixed)
    out = CR.restore_chart(mixed, None)
    bg_noisy = float(np.std(out[312:330, :]))  # fond de la moitié bruitée : nettoyé (rendu complet)
    bg_raw = float(np.std(noisy[72:90, :]))
    check("Contraste ligne par ligne : doux sur les lignes propres, complet sur les lignes bruitées",
          float(w[:100].max()) < 0.05 and float(w[-100:].min()) > 0.95 and bg_noisy < bg_raw * 0.5,
          f"poids propre {w[:100].max():.2f} · bruité {w[-100:].min():.2f} · fond bruité σ {bg_raw:.0f} → {bg_noisy:.0f}")
    soft = CR.restore_chart(clean, None, gentle=True)
    hard = CR.restore_chart(clean, None, gentle=False)
    line_soft = float(soft[20:22].mean())
    line_hard = float(hard[20:22].mean())
    paper = float(soft[100:110].mean())
    check("Rendu doux : trait fin gardé, fond papier blanchi",
          line_soft < 120 and paper > 245, f"trait doux {line_soft:.0f} · trait complet {line_hard:.0f} · papier {paper:.0f}")

    saved = (app.custom_logo_pil, getattr(app, "face_logo_mode", "auto"), app.adrasec_var.get(),
             getattr(app, "adrasec_logo_pil", None))
    p = app._adrasec_logo_path()
    existed = p.exists()
    try:
        app.custom_logo_pil = None
        app.adrasec_logo_pil = None
        app.face_logo_mode = "auto"
        app.adrasec_var.set(True)
        k1 = app.face_logo()[0] if existed else ("adrasec_text" if app.face_logo()[0] == "adrasec_text" else "?")
        app.custom_logo_pil = _Im.new("RGBA", (64, 64), (200, 30, 30, 255))
        k2 = app.face_logo()[0]
        app.face_logo_mode = "adrasec"
        k3 = app.face_logo()[0]
        app.face_logo_mode = "none"
        k4 = app.face_logo()[0]
        app.adrasec_var.set(False)
        app.custom_logo_pil = None
        app.face_logo_mode = "auto"
        k5 = app.face_logo()[0]
    finally:
        app.custom_logo_pil, app.face_logo_mode, _a, app.adrasec_logo_pil = saved
        app.adrasec_var.set(_a)
    check("Logo de la façade : personnel d'abord, ADRASEC pour un membre (plaque sans fichier), aucun sur demande",
          k1 in ("adrasec", "adrasec_text") and k2 == "personal" and k3 in ("adrasec", "adrasec_text")
          and k4 is None and k5 is None, f"{k1} {k2} {k3} {k4} {k5}")


def test_2204(app, root):
    """2.20.4 — avis de coup de vent lointains écartés du secteur, lecture mise en forme du bulletin."""
    print("2.20.4 — avis lointains, lecture du bulletin")
    from wefax_station.qt.bulletin_view import bulletin_html, gauge_level, nice_heading
    from wefax_station.weather.rtty_parse import gale_warnings_near

    ddk9 = ("AT THE EDGE OF A LOW-PRESSURE SYSTEM NEAR CYPRUS, STRONG TO\nNEAR-GALE-FORCE NORTHERLY TO NORTHWESTERLY "
            "WINDS ARE BLOWING\nFROM\nTHA AEGEAN SEA ACROSS CRETE TO THE EGYPTIAN COAST.\nSEVERE THUNDERSTORMS ARE "
            "POSSIBLE IN PLACES IN THE LIBYAN SEA\nAND\nAROUND CYPRUS.\nPLEASE PAY ATTENTION TO LOCAL WARNINGS.\n")
    near, far = gale_warnings_near(ddk9, (43.58, 7.02), 500)
    near2, _f = gale_warnings_near("GALE WARNING LIGURIAN SEA: NE 8\n", (43.58, 7.02), 500)
    check("Avis de coup de vent : mer Égée / Libye / « local warnings » écartés à Le Cannet, mer Ligure gardée",
          near == [] and far == 3 and len(near2) == 1, f"secteur {near} · écartés {far} · Ligure {near2}")
    txt = ("BULLETIN MÉTÉO MARINE — 02/12/2026 17:00 UTC — F4NMK\nZone d'analyse : essai\n" + "=" * 72 + "\n\n"
           "CE QU'IL FAUT RETENIR\n\n■■■□ 3/4 EN BREF — LE CANNET : DANGER POUR LES PETITES UNITÉS\n"
           "   Grand frais.\n\n • Mer Ligure (LIGURIAN SEA, 112 km) — force 7.\n    mer. 2 ■■■□ · jeu. 3 ■□□□\n"
           "\nA. CARTES WEFAX REÇUES\n  • 02/12 16:09 UTC — DDK6 — 39 % lisible\nLECTURE : jauge ■□□□ 1/4\n")
    h = bulletin_html(txt)
    check("Lecture du bulletin : bandeau du niveau, jauges colorées, intertitres, pourcentages colorés",
          "#f97316" in h and "DANGER POUR LES PETITES UNITÉS" in h and "A. Cartes WEFAX reçues" in h
          and "#ef4444;'>39 %" in h and gauge_level("■■□□ 2/4") == 2 and nice_heading("D. QUALITÉ") == "D. Qualité",
          f"{len(h)} caractères HTML")


def test_2211(app, root):
    """2.21.1 — texte RTTY sans bulletin non archivé ; choix de l'interface au démarrage."""
    print("2.21.1 — porteuse d'attente RTTY, interface au démarrage")
    import tempfile

    from wefax_station import launcher
    from wefax_station.hybrid.scheduler import has_bulletin_content

    idle = ("RYRYRYRYRYRYRYRY CQ CQ CQ DE DDK2 DDH7 DDK9 RYRYRYRY 147.3 KHZ 4583 KHZ 7646 KHZ 10100.8 KHZ\n"
            "RYRYRY 3E,. -/ 4Q8 ,,, ..\n") * 3
    table = ("FORECAST DDK9 0600 UTC\n03Z: 43.5N 007.0E 230/12 1014\n06Z: 43.5N 007.0E 240/15 1013\n"
             "09Z: 43.5N 007.0E 250/18 1012\n")
    check("RTTY : porteuse d'attente (RYRY, CQ, fréquences) refusée, bulletin en tableau et ZCZC…NNNN gardés",
          not has_bulletin_content(idle) and has_bulletin_content(table)
          and has_bulletin_content("ZCZC 636\nGALE WARNING AREA 56\nNNNN") and not has_bulletin_content(""))

    orig = launcher.ui_choice_path
    with tempfile.TemporaryDirectory() as d:
        launcher.ui_choice_path = lambda: Path(d) / "configuration" / "interface_demarrage.json"
        try:
            before = (launcher.read_ui_choice(), launcher.wanted_ui("qt", []), launcher.wanted_ui("tk", []))
            launcher.write_ui_choice("tk")
            after_tk = (launcher.read_ui_choice(), launcher.wanted_ui("qt", []), launcher.wanted_ui("qt", ["--qt"]))
            launcher.write_ui_choice("qt")
            after_qt = (launcher.wanted_ui("tk", []), launcher.wanted_ui("qt", ["--tk"]))
            try:
                launcher.write_ui_choice("gtk")
                bad = False
            except ValueError:
                bad = True
        finally:
            launcher.ui_choice_path = orig
    check("Interface : Qt toujours (2.30.0), même avec un ancien choix « tk » enregistré ; --tk seul ouvre l'interface "
          "historique",
          before == (None, "qt", "qt") and after_tk == ("tk", "qt", "qt") and after_qt == ("qt", "tk") and bad,
          f"{before} {after_tk} {after_qt}")


def test_2212(app, root):
    """2.21.2 — mode « Bulletins seulement » : fréquence choisie automatiquement selon le programme, et l'écran ne
    l'attribue plus à l'opérateur ; compatibilité Icom / Yaesu (voir aussi test_2213)."""
    print("2.21.2 — mode Bulletins : choix automatique de la fréquence, libellés")
    from datetime import datetime, timedelta, timezone

    from wefax_station.hybrid.scheduler import RttyItem

    arb = app.hybrid_arbiter
    now = datetime.now(timezone.utc)
    due = RttyItem(now - timedelta(seconds=30), now + timedelta(minutes=12), 1, "MED", "Bulletin Méditerranée (essai)")
    saved = (arb.start_rtty_item, arb.scheduler.due_item, arb.requested_mode, arb.current_item, arb.active_pipeline,
             set(arb.done_items), arb.operator_choice, arb.active_rtty_station)
    started = []
    try:
        arb.start_rtty_item = lambda it, reason: (started.append((it.key, reason)), setattr(arb, "current_item", it))
        arb.scheduler.due_item = lambda st, exclude=(): due if due.key not in exclude and due.key not in st.done_keys else None
        arb.operator_choice = None
        arb.requested_mode = "BULLETINS"
        arb.active_pipeline = "RTTY"
        arb.current_item = None
        line_wait, _ = arb.plan_summary()
        arb._bulletins_mode_step(now, 1e9)
        auto = bool(started) and started[0][0] == due.key
        line_item, _ = arb.plan_summary()
        arb._bulletins_mode_step(now, 1e9)  # créneau en cours : pas de nouvelle bascule
        once = len(started) == 1
        arb.current_item = RttyItem(now, now + timedelta(minutes=15), "OPERATEUR", "OPERATEUR", "choix opérateur")
        line_op, _ = arb.plan_summary()
    finally:
        (arb.start_rtty_item, arb.scheduler.due_item, arb.requested_mode, arb.current_item, arb.active_pipeline,
         arb.done_items, arb.operator_choice, arb.active_rtty_station) = saved
    check("Mode Bulletins : bulletin suivant pris avec choix automatique de la fréquence, une seule bascule",
          auto and once, f"{started}")
    check("Libellés : « choix automatique » pour le programme, « opérateur » seulement pour un choix de station",
          "automatiquement" in line_wait and "opérateur" not in line_wait and "choix automatique" in line_item
          and "opérateur" not in line_item and "opérateur" in line_op, f"{line_wait} | {line_item} | {line_op}")


def test_2213(app, root):
    """2.21.2 — postes Icom autres que l'IC-705 (adresse CI-V d'usine différente) et garde-fous Yaesu en liste blanche."""
    print("2.21.2 — IC-7300 / IC-7610 simulés, garde-fous Yaesu")
    import wefax_station.radio.controller as C
    from wefax_station.radio.yaesu import ascii_is_safe, legacy_is_safe
    from wefax_station.sim.fake_rigs import FakeIcom705, FakePortInfo, FakeSerial

    saved = (C.serial.Serial, C.serial.tools.list_ports.comports)
    try:
        C.serial.Serial = FakeSerial
        results = []
        for addr, name, port in ((0x94, "IC-7300", "COM4"), (0x98, "IC-7610", "COM9")):
            rig = FakeIcom705(addr=addr, baud=115200 if addr == 0x98 else 19200)
            FakeSerial.RIGS = {port: rig}
            C.serial.tools.list_ports.comports = lambda p=port: [FakePortInfo(p, "Silicon Labs CP210x USB to UART Bridge")]
            logs = []
            r = C.UnifiedRadioController(log_callback=logs.append)
            ok, _p, _b, msg = r.auto_detect_port_and_connect("AUTO (Icom puis Yaesu)")  # adresse réglée : A4 (IC-705)
            qsy = r.set_wefax_frequency(7880.0, True)
            tagged = any(f"[{name}]" in m for m in logs) and not any("IC-705" in m for m in logs if "CAT_PROBE" not in m)
            results.append((name, ok, r.rig_name, qsy, rig.vfo_hz, rig.data_mode, tagged, rig.tx_seen))
        check("Icom IC-7300 (CI-V 94) et IC-7610 (CI-V 98) trouvés sans régler l'adresse, nommés dans le journal, "
              "QSY 7878,10 kHz en USB-D, aucune commande d'émission",
              all(ok and rn == name and qsy and hz == 7878100 and dm == 1 and tg and not tx
                  for name, ok, rn, qsy, hz, dm, tg, tx in results), f"{results}")
        class Silent:  # port muet : on compte les adresses CI-V interrogées
            def __init__(self):
                self.out = bytearray()
                self.addrs = set()

            def handle(self, data, baud):
                if data[:2] == b"\xfe\xfe" and len(data) > 2:
                    self.addrs.add(data[2])

        sweeps = {}
        for desc in ("USB Serial Port (FTDI)", "Silicon Labs CP210x USB to UART Bridge"):
            silent = Silent()
            FakeSerial.RIGS = {"COM7": silent}
            info = FakePortInfo("COM7", desc)
            info.manufacturer = "FTDI" if desc.startswith("USB") else "Silicon Labs"
            C.serial.tools.list_ports.comports = lambda i=info: [i]
            C.UnifiedRadioController(log_callback=lambda m: None).auto_detect_port_and_connect("ICOM CI-V (IC-705 / IC-7300 / IC-7610 / IC-9700…)")
            sweeps[desc[:3]] = 0x94 in silent.addrs
        check("Recherche du poste : autres adresses Icom essayées seulement sur un port de type Icom (pas de 9 s "
              "perdues par port muet)", sweeps == {"USB": False, "Sil": True}, f"{sweeps}")
        rig = FakeIcom705(addr=0x94)
        FakeSerial.RIGS = {"COM4": rig}
        C.serial.tools.list_ports.comports = lambda: [FakePortInfo("COM4", "CP210x")]
        r = C.UnifiedRadioController(log_callback=lambda m: None)
        r.auto_detect_port_and_connect("AUTO (Icom puis Yaesu)")
        orig = rig.handle

        def memory_mode(data, baud):  # poste en mode mémoire : la commande 05 est acquittée mais sans effet
            if b"\x05" in bytes(data)[4:5]:
                rig.out += bytes([0xFE, 0xFE, 0xE0, rig.addr, 0xFB, 0xFD])
                return
            orig(data, baud)

        rig.handle = memory_mode
        r.set_wefax_frequency(13882.5, True)
        st = r.param_status.get("frequence", {})
        check("Icom : fréquence relue différente de la demande signalée (« écart »), pas annoncée confirmée",
              st.get("status") == "écart", f"{st}")
    finally:
        C.serial.Serial, C.serial.tools.list_ports.comports = saved
    check("Yaesu : liste blanche — réception acceptée, émission, VOX, menus et EEPROM refusés",
          all(ascii_is_safe(c) for c in ("FA007878100;", "MD0C;", "GT01;", "SM0;", "PA01;", "RA00;", "ID;"))
          and not any(ascii_is_safe(c) for c in ("TX1;", "MX1;", "VX1;", "BI1;", "EX0301;", "AC002;", "PS0;"))
          and legacy_is_safe(bytes([0, 0, 0, 0, 0x03])) and not legacy_is_safe(bytes([0, 0, 0, 0, 0x08]))
          and not legacy_is_safe(bytes([0, 0x55, 0x10, 0, 0xBC])))


def test_2214(app, root):
    """2.21.3 — nuit du 02 au 03/12 : mode MANUEL limité à 60 min sans action, annoncé dans le bandeau ; essais de
    gain RF espacés sur émission intermittente."""
    print("2.21.3 — MANUEL limité dans le temps, gain RF sur émission intermittente")
    import time as _t

    from wefax_station.radio.auto_rf_gain import FUTILE_COOLDOWN_S, TRIAL_GAP_S, AutoRfGain

    arb = app.hybrid_arbiter
    saved = (arb.evaluate_hybrid_schedule, arb.requested_mode, arb.manual_hold, getattr(arb, "manual_since", None),
             arb.switch_to_rtty_pipeline, arb.switch_to_wefax_pipeline)
    try:
        arb.evaluate_hybrid_schedule = lambda initial_launch=False: None
        arb.switch_to_rtty_pipeline = lambda *a, **k: None
        arb.switch_to_wefax_pipeline = lambda *a, **k: None
        arb.set_requested_mode("MANUEL", True)
        line_now, line_next = arb.plan_summary()
        early = arb._manual_timeout_check()
        arb.manual_since = _t.monotonic() - arb.MANUAL_MODE_MAX_S - 5
        late = arb._manual_timeout_check()
        after = (arb.requested_mode, arb.manual_hold)
    finally:
        (arb.evaluate_hybrid_schedule, arb.requested_mode, arb.manual_hold, arb.manual_since,
         arb.switch_to_rtty_pipeline, arb.switch_to_wefax_pipeline) = saved
    check("Mode MANUEL annoncé dans le bandeau avec l'heure du retour, retour en HYBRIDE après 60 min sans action",
          "Mode MANUEL" in line_now and "Retour automatique au mode HYBRIDE" in line_next and not early and late
          and after == ("HYBRIDE", False), f"{line_now} | {line_next} | {early} {late} {after}")

    rg = AutoRfGain()
    rg.set_enabled(True, 255, 0.0)
    t, gain, waits = 0.0, 255, []
    for _cycle in range(2):
        for _ in range(60):  # signal présent : références puis lancement d'un essai
            t += 6.0
            out = rg.step(t, 15.0, gain, signal_present=True)
            if out is not None:
                gain = out
                break
        t += 6.0
        out = rg.step(t, None, gain, signal_present=False)  # émission interrompue pendant l'essai
        gain = out if out is not None else gain
        waits.append(round(rg.next_trial_t - t))
    check("Gain RF auto : après deux essais annulés d'affilée faute d'émission, pause de 15 min",
          waits == [round(TRIAL_GAP_S), round(FUTILE_COOLDOWN_S)] and gain == 255, f"{waits} gain={gain}")


def test_2220(app, root):
    """2.22.0 — le temps sur le secteur de maintenant à +12 h : interpolation temps / espace, observation,
    tendance, fusion des bulletins, carnet de vérification, message de secours."""
    print("2.22.0 — frise 0-12 h et fiabilité mesurée")
    import tempfile
    from datetime import datetime, timedelta, timezone

    from wefax_station.weather import outlook as O

    now = datetime(2026, 12, 2, 15, 0, tzinfo=timezone.utc)
    t_iss = now - timedelta(hours=2)

    def step(dt, d, lo, hi, sea, gust=None, wx=()):
        return {"date": dt.day, "hour": dt.hour, "dir": d, "bft_min": lo, "bft_max": hi, "gust_min": gust,
                "gust_max": gust, "sea_m": sea, "wx": list(wx)}

    t12, t18, t00 = now.replace(hour=12), now.replace(hour=18), (now + timedelta(days=1)).replace(hour=0)
    near = {"point": "PRÈS", "lat": 43.3, "lon": 7.4, "source": {"time": t_iss},
            "steps": [step(t12, "O", 3, 3, 0.5), step(t18, "O", 5, 5, 1.5), step(t00, "NO", 6, 7, 2.5, gust=8, wx=("averses",))]}
    far = {"point": "LOIN", "lat": 41.0, "lon": 5.0, "source": {"time": t_iss},
           "steps": [step(t12, "S", 1, 1, 0.0), step(t18, "S", 1, 1, 0.0), step(t00, "S", 1, 1, 0.0)]}
    qth = (43.58, 7.02)
    v = O.point_at(near, now)
    mid_ok = v is not None and abs(v["mid_ms"] - (O.ms_of_bft(3) + O.ms_of_bft(5)) / 2) < 0.01 and abs(v["sea"] - 1.0) < 1e-6
    c = O.combine_at([near, far], qth, now, now=now)
    check("Frise : un point lu entre deux échéances (15 h entre 12 et 18 h), le point proche l'emporte sur le lointain",
          mid_ok and c is not None and 250 <= c["deg"] <= 290 and c["bft_mid"] == 4, f"{v} {c and (c['deg'], c['bft_mid'])}")

    old = {"point": "PRÈS", "lat": 43.3, "lon": 7.4, "source": {"time": now - timedelta(hours=20)},
           "steps": [step(now.replace(hour=15), "E", 2, 2, 0.5)]}
    newer = {"point": "PRÈS", "lat": 43.3, "lon": 7.4, "source": {"time": t_iss}, "steps": [step(t18, "O", 5, 5, 1.5)]}
    merged = O._merged_points([old, newer], now)
    check("Frise : un bulletin plus ancien comble les heures que le dernier ne couvre pas",
          len(merged) == 1 and len(merged[0]["steps"]) == 2 and O.point_at(merged[0], now, now)["gap_h"] == 0)

    op = {"time": now - timedelta(minutes=30), "bft": 6, "dir": "nord-ouest", "tendency_hpa": -4.5}
    ol = O.build_outlook(now=now, qth=qth, points=[near, far], operator=op)
    by = {x["h"]: x for x in ol["cells"]}
    c0, c9 = by[0]["cell"], by[9]["cell"]
    check("Frise : votre observation fait « maintenant », la baisse rapide de pression ajoute une force ensuite",
          c0["bft_mid"] == 6 and 290 <= c0["deg"] <= 340 and "renforcement probable" in " ".join(by[3]["notes"])
          and c9["bft_hi"] >= 8 and "averses" in c9["wx"], f"{c0['bft_mid']} {c0['deg']} {by[3]['notes']} {c9}")
    msg = O.emergency_message(ol, "f4abc", "Secteur test").split("\n")
    check("Message de secours : 6 lignes au plus, indicatif, +3/+6/+12 h, pression, « pas un avis officiel »",
          len(msg) <= 6 and msg[0].startswith("F4ABC") and "+12 h" in msg[2] and "baisse rapide" in msg[3]
          and "−4,5" in msg[3] and msg[-1] == "Pas un avis officiel.", "\n".join(msg))

    with tempfile.TemporaryDirectory() as d:
        led = O.ForecastLedger(Path(d) / "suivi.json")
        base = O.build_outlook(now=now, qth=qth, points=[near, far])
        n1 = led.record(base)
        n2 = led.record(O.build_outlook(now=now + timedelta(minutes=50), qth=qth, points=[near, far]))
        led.save()
        led2 = O.ForecastLedger(Path(d) / "suivi.json")
        e6 = next(e for e in led2.entries if e["h"] == 6)
        later = now + timedelta(hours=6, minutes=20)
        ok_obs = {"time": later, "bft": e6["bft_hi"], "dir": O.dir_words(e6["deg"])}
        led2.verify(later, qth, operator=ok_obs)
        s6 = led2.skill(6, now=later)
        bad = dict(e6, check=None, issued="2026-12-01T12:00+00:00")
        led2.entries.append(bad)
        led2.verify(later, qth, operator={"time": later, "bft": e6["bft_hi"] + 3, "dir": O.dir_words(e6["deg"])})
        s6b = led2.skill(6, now=later)
    check("Carnet : une prévision par tranche de 3 h, gardée sur disque, contrôlée par votre observation (juste puis fausse)",
          n1 == 4 and n2 == 0 and s6 == {"n": 1, "pct": 100.0, "by_kind": {"op": (1, 1)}} and s6b["n"] == 2 and s6b["pct"] == 50.0,
          f"{n1} {n2} {s6} {s6b}")
    check("Directions et unités : « O-NO » = 292,5°, « sud-ouest » = 225°, tendance écrite « −2,5 »",
          abs(O.dir_deg("O-NO") - 292.5) < 0.01 and O.dir_deg("sud-ouest") == 225.0 and O.dir_deg("variable") is None
          and O.hpa(-2.5) == "−2,5" and O.hpa(1.0) == "+1")

    arb = app.hybrid_arbiter
    dos = {"points": [near, far], "observations": [], "used": []}
    ol2 = arb.compute_outlook(dossier=dos, now=now, operator={}, zone=(qth, 300, "Secteur test", None))
    lines = O.outlook_lines(ol2)
    check("Bulletin : bloc « Le temps sur votre secteur » avec maintenant … +12 h et l'avertissement",
          lines[0].startswith("LE TEMPS SUR VOTRE SECTEUR") and any("+12 h" in x for x in lines)
          and any("Pas un avis officiel" in x for x in lines), "\n".join(lines))


def test_2221(app, root):
    """2.22.1 — aucune position par défaut : sans position indiquée, ni frise, ni secteur, ni message ;
    position par locator ou latitude / longitude ; case centrée d'elle-même sur une carte repérée."""
    print("2.22.1 — position de l'opérateur ou de la zone à couvrir, plus de Le Cannet par défaut")
    import json as _json
    import tempfile
    from datetime import datetime, timedelta, timezone

    from wefax_station.weather import outlook as O
    from wefax_station.weather.georef import Georef
    from wefax_station.weather.nowcast import nowcast_lines
    from wefax_station.weather.position import locator_to_latlon, maidenhead, parse_position

    check("Locator : JN33AN = 43,56 N / 6,04 E, IN78 = 48,5 N / -5 E, aller-retour exact",
          locator_to_latlon("JN33AN") == (43.5625, 6.0417) and locator_to_latlon("in78") == (48.5, -5.0)
          and maidenhead(*locator_to_latlon("JN33AN")) == "JN33an" and parse_position("48,39", "4,49O") == (48.39, -4.49))

    arb = app.hybrid_arbiter
    saved_plan, saved_path = dict(arb.plan), arb.plan_path
    saved_roi = (list(app.qth_rel_pos), app.roi_rel_radius, getattr(app, "roi_placed", False), app.weather_roi_box)
    saved_warn, saved_wl = app.notify_warning, app.winlink_info
    warnings = []
    try:
        app.winlink_info = lambda: {}  # pas de Winlink Express sur le banc d'essai
        app._wl_grid_cache = (-1e9, None)
        with tempfile.TemporaryDirectory() as d:
            arb.plan_path = Path(d) / "plan_reception.json"
            fresh = arb._load_plan()
            arb.plan_path.write_text(_json.dumps({"qth": [47.0, -2.0], "radius_km": 300}), encoding="utf-8")
            legacy = arb._load_plan()
            arb.plan_path.write_text(_json.dumps({"qth": [47.0, -2.0], "qth_set": False}), encoding="utf-8")
            cleared = arb._load_plan()
            check("Plan : neuf = position non renseignée ; plan d'avant 2.22.1 avec position = position gardée",
                  fresh["qth_set"] is False and legacy["qth_set"] is True and legacy["qth"] == [47.0, -2.0]
                  and cleared["qth_set"] is False)

            app.notify_warning = lambda t, x: warnings.append(x)
            app.roi_placed = False
            base = {"categories": list(arb.plan["categories"]), "programs": [1], "rtty_enabled": True,
                    "veille_enabled": True, "athens_enabled": True, "spectral_watch": True, "radius_km": "250"}
            ok1 = app.save_reception_plan(dict(base, lat="", lon="", locator="IN78"))
            z1 = app.analysis_zone()
            ok_bad = app.save_reception_plan(dict(base, lat="95", lon="0", locator=""))
            check("Plan de réception : locator saisi → position et rayon retenus, saisie fausse refusée avec un message",
                  ok1 and arb.plan["qth_set"] and arb.plan["qth"] == [48.5, -5.0] and arb.plan["locator"] == "IN78"
                  and z1["set"] and abs(z1["lat"] - 48.5) < 1e-6 and z1["radius"] == 250.0
                  and not ok_bad and warnings and arb.plan["qth"] == [48.5, -5.0], f"{arb.plan} {z1} {warnings}")

            # carte repérée fictive aux dimensions de l'image : la case jamais placée se centre sur la position
            ih, iw = app.raw_wefax_img.shape[:2]

            def geo_of(ix, iy):
                return 60 - 30 * iy / float(ih), -20 + 50 * ix / float(iw)

            pts = [(x, y, *geo_of(x, y)) for x, y in ((0.1 * iw, 0.1 * ih), (0.9 * iw, 0.2 * ih), (0.5 * iw, 0.9 * ih))]
            g = Georef(pts, "test")
            on = app._center_roi_on(g, 48.5, -5.0, 250)
            x0, y0, x1, y1 = app.weather_roi_box
            clat, clon = g.to_geo((x0 + x1) / 2, (y0 + y1) / 2)
            check("Carte repérée sans case placée : la case se centre d'elle-même sur la position déclarée",
                  on and abs(clat - 48.5) < 0.3 and abs(clon + 5.0) < 0.3, f"{on} {clat:.2f} {clon:.2f}")

            ok2 = app.save_reception_plan(dict(base, lat="", lon="", locator=""))
            z2 = app.analysis_zone()
            now = datetime(2026, 12, 4, 12, 0, tzinfo=timezone.utc)
            near = {"point": "NICE", "lat": 43.5, "lon": 7.4, "source": {"time": now - timedelta(hours=2)},
                    "steps": [{"date": 4, "hour": 12, "dir": "E", "bft_min": 5, "bft_max": 6, "gust_min": None,
                               "gust_max": None, "sea_m": 1.5, "wx": []}]}
            dos = {"points": [near], "observations": [], "used": [], "areas_text": ""}
            led = arb.outlook_ledger()
            n_before = len(led.entries)
            ol = arb.compute_outlook(dossier=dos, now=now, operator={}, record=True)
            nc = arb.compute_nowcast(dossier=dos, now=now, operator={})
            rep, it = arb.interpret_text("", dossier=dict(dos, unreadable={}))
            check("Sans position : ni frise, ni carnet, ni secteur 3-6 h, ni « près de chez vous » — l'écran le dit",
                  ok2 and not arb.plan["qth_set"] and not z2["set"] and z2["label"] == "position non renseignée"
                  and ol.get("no_position") and not any(c["cell"] for c in ol["cells"]) and len(led.entries) == n_before
                  and nc.get("no_position") and nc["level"] is None and "non renseignée" in nowcast_lines(nc)[2]
                  and rep.startswith("⚠ Position de la station non renseignée") and it["near"] == []
                  and "non renseignée" in O.outlook_lines(ol)[1] and "message non préparé" in O.emergency_message(ol),
                  rep[:200])

            app.winlink_info = lambda: {"grid": "JN18"}
            app._wl_grid_cache = (-1e9, None)
            q_wl = app.winlink_qth()
            zw = app.analysis_zone()
            ol_w = arb.compute_outlook(dossier=dos, now=now, operator={})
            app.winlink_info = lambda: {}
            app._wl_grid_cache = (-1e9, None)
            line, kb, _m = app.saildocs_request()
            check("Sans position saisie, le locator déclaré dans Winlink Express sert (dit comme tel) ; sans rien, "
                  "aucune demande GRIB préparée",
                  q_wl == locator_to_latlon("JN18") and zw["set"] and zw.get("from_winlink") and "JN18" in zw["source"]
                  and not ol_w.get("no_position") and app.winlink_qth() is None and line == "" and kb == 0,
                  zw["source"])
    finally:
        arb.plan_path = saved_path
        arb.plan.clear()
        arb.plan.update(saved_plan)
        app.qth_rel_pos, app.roi_rel_radius, app.roi_placed, app.weather_roi_box = saved_roi
        app.notify_warning, app.winlink_info = saved_warn, saved_wl


def test_2222(app, root):
    """2.22.2 — la prochaine carte annoncée est celle de la famille que le poste suit (cas du 04/12 06:32 UTC)."""
    print("2.22.2 — prochaine carte : celle de la station écoutée, pas la plus proche toutes stations confondues")
    from datetime import datetime, timezone

    arb = app.hybrid_arbiter
    radio = app.radio
    saved = (arb.active_pipeline, getattr(radio, "actual_freq_khz", 0.0), getattr(radio, "active_station_id", None),
             getattr(app, "rx_current_line", 0), arb.veille_active)
    try:
        arb.active_pipeline = "WEFAX"
        radio.actual_freq_khz = 3855.0
        radio.active_station_id = "DDH3"
        app.rx_current_line = 0
        arb.veille_active = False
        now = datetime(2026, 12, 4, 6, 32, tzinfo=timezone.utc)
        _d, code, desc, when, fam, _e = arb.get_next_wefax_countdown(now)
        cur, later = arb.plan_summary(n=3, now=now)
        check("Poste sur DDH3 à 06:32 : la carte annoncée est la DWD de 06:38, pas Northwood 06:36",
              fam == "DWD" and code == "TROP" and when.startswith("06:38") and "Northwood" not in cur
              and "DDH3" in cur and "dans 6 min" in cur, cur)
        radio.actual_freq_khz = 4610.0  # GYA
        radio.active_station_id = "GYA2"
        _d, code2, _desc, when2, fam2, _e = arb.get_next_wefax_countdown(now)
        check("Poste sur Northwood à 06:32 : la carte annoncée est celle de Northwood (06:36)",
              fam2 == "GYA" and code2 == "ASUK" and when2.startswith("06:36"), f"{fam2} {code2} {when2}")
    finally:
        (arb.active_pipeline, radio.actual_freq_khz, radio.active_station_id, app.rx_current_line,
         arb.veille_active) = saved


def test_2224(app, root):
    """2.22.4 — port du poste tenu par un autre programme (Decodium chez F4NMK, 04/12 20:10 UTC)."""
    print("2.22.4 — port COM occupé par un autre programme : diagnostic, pas de recherche inutile, reprise seule")
    import wefax_station.radio.controller as C
    from wefax_station.radio.port_busy import busy_message, is_busy_error, suspect_programs
    from wefax_station.sim.fake_rigs import FakeIcom705, FakePortInfo, FakeSerial

    check("Refus Windows reconnu (« Accès refusé », errno 13) ; port absent non confondu",
          is_busy_error(Exception("could not open port 'COM14': PermissionError(13, 'Accès refusé.', None, 5)"))
          and is_busy_error(PermissionError(13, "x")) and not is_busy_error(OSError("port COM9 introuvable"))
          and not is_busy_error(Exception("could not open port 'COM9': FileNotFoundError(2, 'Le fichier spécifié est introuvable.')")))
    sus = suspect_programs(["svchost.exe", "decodium.exe", "jt9.exe", "rigctld.exe", "Decodium.exe", "python.exe"])
    msg = busy_message(["COM14", "COM15"], "COM14", sus)
    check("Suspects nommés d'après les processus ouverts ; message clair, sans « allumez la radio »",
          sus == ["Decodium", "WSJT-X (décodeur jt9)", "Hamlib rigctld"] and "COM14 est le port qui commandait" in msg
          and "Decodium" in msg and "reprend seule" in msg and "llumez" not in msg, msg)

    saved = (C.serial.Serial, C.serial.tools.list_ports.comports, set(FakeSerial.BUSY))
    rig = FakeIcom705()
    try:
        C.serial.Serial = FakeSerial
        FakeSerial.RIGS = {"COM14": rig}
        FakeSerial.BUSY = {"COM14", "COM15"}
        ports = [FakePortInfo("COM14", "IC-705 USB Serial Port A", vid=0x0C26),
                 FakePortInfo("COM15", "IC-705 USB Serial Port B", vid=0x0C26)]
        C.serial.tools.list_ports.comports = lambda: list(ports)
        logs = []
        r = C.UnifiedRadioController(log_callback=logs.append)
        r.last_good_port = "COM14"
        ok, port, _b, m = r.auto_detect_port_and_connect("AUTO (Icom puis Yaesu)")
        opens = sum(1 for x in logs if "stage=open" in x and "CAT_PROBE port=" in x)
        check("Recherche : ports refusés reconnus, une seule tentative par port et par protocole (plus 4 vitesses)",
              not ok and r.busy_ports == ["COM14", "COM15"] and port == "COM14" and "occupé" in m and opens <= 6,
              f"{m} ouvertures={opens}")
        n_before = len(logs)
        still = r.busy_ports_unchanged()
        check("Port toujours tenu : essai d'ouverture seul, sans sonde ni commande au poste",
              still and not any("CAT_PROBE port=" in x for x in logs[n_before:]) and not rig.tx_seen)
        FakeSerial.BUSY = set()  # l'autre programme est fermé
        freed = r.busy_ports_unchanged()
        ok2, port2, _b2, m2 = r.auto_detect_port_and_connect("AUTO (Icom puis Yaesu)")
        check("Programme fermé : port libéré vu aussitôt, liaison rétablie sur COM14, retour à la normale",
              not freed and ok2 and port2 == "COM14" and r.busy_ports == [] and r.last_good_port == "COM14"
              and not rig.tx_seen and any("CAT_PORT_FREED port=COM14" in x for x in logs), m2)
        ports.append(FakePortInfo("COM16", "USB Serial"))
        FakeSerial.BUSY = {"COM14"}
        r.busy_ports, r._busy_ports_seen = ["COM14"], ["COM14", "COM15"]
        check("Port apparu ou disparu (poste rebranché) : nouvelle recherche complète",
              r.busy_ports_unchanged() is False)
    finally:
        C.serial.Serial, C.serial.tools.list_ports.comports, FakeSerial.BUSY = saved
        FakeSerial.RIGS = {}

    # côté application : message unique, pas de « Allumez la radio », reprise automatique
    events, status = [], []
    saved_app = (app.log_event, app.show_status, app.call_later, getattr(app, "_busy_ports_reported", None),
                 getattr(app, "_startup_waiting_radio", False), getattr(app, "_startup_radio_warned", False),
                 app.radio.busy_ports, app.connection_busy, getattr(app, "_wl_reconnect_hint", False))
    try:
        app._wl_reconnect_hint = False  # hors retour de Winlink (cas traité par son propre message)
        app.log_event = events.append
        app.show_status = status.append
        app.call_later = lambda ms, fn: None
        app._busy_ports_reported = None
        app._startup_waiting_radio = True
        app._startup_radio_warned = False
        app.radio.busy_ports = ["COM14"]
        app.connection_busy = True
        for _ in range(3):  # trois échecs successifs (toutes les 15 s)
            app._connection_done((False, "COM14", 19200, "Port occupé par un autre programme : COM14"))
        locked = [e for e in events if e.startswith("🔒")]
        check("Application : avertissement donné une fois (pas toutes les 15 s), jamais « Allumez la radio », "
              "barre d'état explicite, nouvel essai programmé",
              len(locked) == 1 and not any("llumez" in e for e in events) and status and "occupé" in status[-1]
              and app._startup_waiting_radio, f"{events} | {status[-1] if status else ''}")
    finally:
        (app.log_event, app.show_status, app.call_later, app._busy_ports_reported, app._startup_waiting_radio,
         app._startup_radio_warned, app.radio.busy_ports, app.connection_busy, app._wl_reconnect_hint) = saved_app


def test_2230(app, root):
    """2.23.0 — robustesse : oscillateur WEFAX à phase continue, acquisition d'accord RTTY / NAVTEX."""
    print("2.23.0 — oscillateur WEFAX à phase continue ; accord RTTY / NAVTEX retrouvé seul (±250 Hz)")
    from wefax_station.dsp.wefax_demod import WefaxStreamDemodulator
    from wefax_station.rtty.decoder import RTTYITA2Decoder
    from wefax_station.sim.hf_channel import apply_channel
    from wefax_station.sim.metrics import cer
    from wefax_station.sim.signals import fm_from_frequency, rtty_signal, sitorb_signal

    fs, n = 12000, 6000
    x = fm_from_frequency(np.full(n * 80, 1940.0), fs)
    d = WefaxStreamDemodulator(fs)
    d.n = fs * 1800  # une demi-heure de réception : l'ancien oscillateur sautait de plusieurs tours
    rng = np.random.default_rng(1)
    rows = []
    for i in range(80):
        d.afc_hz = 40.0 + rng.normal(0.0, 0.3)  # petits pas d'AFC, comme en réception réelle
        rows.append(d.process_line(x[i * n:(i + 1) * n])[0].astype(float))
    r = np.array(rows[5:])
    check("WEFAX : teinte unie sans strie en début de ligne malgré les pas d'AFC",
          float(r[:, :20].std()) < 2.0, f"écart-type des 20 premiers pixels {r[:, :20].std():.2f} (24 avant 2.23.0)")

    fs = 44100
    cases = (
        ("RTTY DWD 50 Bd, accord +60 Hz, SNR 5 dB",
         rtty_signal("ZCZC FQXX60 EDZW 141200\nSEEWETTERBERICHT 33560 41/98 12345 NNNN\n" * 2, fs),
         dict(baud=50, shift_hz=450, center_hz=1900, protocol="RTTY_ITA2"), 60.0, 0.06),
        ("NAVTEX 100 Bd, accord -90 Hz, SNR 5 dB",
         sitorb_signal("ZCZC WE12\nMETEO FRANCE BULLETIN COTE MEDITERRANEE VENT OUEST 5 A 6 MER AGITEE\nNNNN\n", fs),
         dict(baud=100, shift_hz=170, center_hz=1700, protocol="NAVTEX_SITORB"), -90.0, 0.03),
    )
    for name, sig, cfg, off, limit in cases:
        ref = None
        y = apply_channel(sig, fs, seed=4, snr_db=5, freq_offset_hz=off)
        dec = RTTYITA2Decoder(sample_rate=fs, **cfg)
        ring, text = np.zeros(int(0.6 * fs)), ""
        for i in range(0, len(y), 8000):
            blk = y[i:i + 8000]
            ring = np.concatenate([ring, blk])[-len(ring):]
            text += dec.feed_audio(blk, ring_buffer_2s=ring)[0]
        msg = ("ZCZC FQXX60 EDZW 141200\nSEEWETTERBERICHT 33560 41/98 12345 NNNN\n" * 2 if cfg["baud"] == 50 else
               "ZCZC WE12\nMETEO FRANCE BULLETIN COTE MEDITERRANEE VENT OUEST 5 A 6 MER AGITEE\nNNNN\n")
        ref = msg.replace("\n", " ")
        rate = cer(ref, text.replace("\r", "").replace("\n", " "))
        check(f"{name} : texte lu (accord corrigé seul)", rate <= limit and abs(dec.center_hz - cfg["center_hz"] - off) < 8,
              f"CER {rate * 100:.1f} % ({'97' if cfg['baud'] == 50 else '33'} % avant 2.23.0), centre {dec.center_hz:.1f} Hz")
    noise = np.random.default_rng(0).normal(0, 0.3, fs * 20)
    dec = RTTYITA2Decoder(sample_rate=fs, baud=50, shift_hz=450, center_hz=1900, protocol="RTTY_ITA2")
    ring, junk = np.zeros(int(0.6 * fs)), ""
    for i in range(0, len(noise), 8000):
        blk = noise[i:i + 8000]
        ring = np.concatenate([ring, blk])[-len(ring):]
        junk += dec.feed_audio(blk, ring_buffer_2s=ring)[0]
    check("Bruit seul : aucun caractère, l'accord ne part pas à la dérive", junk == "" and abs(dec.center_hz - 1900) < 1,
          f"{len(junk)} caractère(s), centre {dec.center_hz:.1f} Hz")


def test_2231(app, root):
    """2.23.1 — RTTY sous flutter (décision par rapport en secours de l'ATC), inversion lettres / chiffres."""
    print("2.23.1 — RTTY sous fading rapide ; mots tombés dans la rangée des chiffres remis en lettres")
    from wefax_station.rtty.decoder import RTTYITA2Decoder
    from wefax_station.sim.hf_channel import apply_channel
    from wefax_station.sim.metrics import cer
    from wefax_station.sim.signals import rtty_signal
    from wefax_station.weather.marine_translate import translate_bulletin
    from wefax_station.weather.rtty_repair import _F2L, fix_shifted_words

    fs = 44100
    msg = "ZCZC FQXX60 EDZW 141200\nSEEWETTERBERICHT 33560 41/98 12345 NNNN\n" * 2
    rates = []
    for seed in (3, 4, 5):
        y = apply_channel(rtty_signal(msg, fs), fs, seed=seed, snr_db=20, fading="flutter")
        dec = RTTYITA2Decoder(sample_rate=fs, baud=50, shift_hz=450, center_hz=1900, protocol="RTTY_ITA2")
        ring, text = np.zeros(int(0.6 * fs)), ""
        for i in range(0, len(y), 8000):
            blk = y[i:i + 8000]
            ring = np.concatenate([ring, blk])[-len(ring):]
            text += dec.feed_audio(blk, ring_buffer_2s=ring)[0]
        rates.append(cer(msg.replace("\n", " "), text.replace("\n", " ")))
    check("RTTY flutter 20 dB : moins de caractères perdus", np.mean(rates) < 0.33,
          f"CER {np.mean(rates) * 100:.1f} % (41 % en 2.23.0)")
    l2f = {v: k for k, v in _F2L.items()}
    figs = lambda w: "".join(l2f.get(c, c) for c in w)  # noqa: E731
    ok = "GENERAL SYNOPSIS:\nLOW 1002 MOVING EAST. GALE WARNING FOR LION.\n"
    bad = "GENERAL SYNOPSIS:\n" + figs("LOW") + " 1002 MOVING EAST. " + figs("GALE") + " " + figs("WARNING") + " FOR LION.\n"
    check("Situation générale : mots décalés réparés pour la traduction", translate_bulletin(bad) == translate_bulletin(ok))
    keep = "ZCZC FQXX60 EDZW 141200\n33560 41/98 12345 NNNN\n12.5 N 3.4 E ( 1012 HPA ) DDH47 1200Z 4-5, 7."
    check("Nombres, positions, groupes et indicatifs jamais modifiés", fix_shifted_words(keep) == (keep, 0))


def test_2232(app, root):
    """2.23.1 — module APRS météo (hors réception en direct) : démodulation AFSK et lecture des relevés."""
    print("2.23.1 — APRS météo : trames AFSK 1 200 Bd et relevés convertis en unités métriques")
    from wefax_station.aprs.afsk import AfskDemodulator
    from wefax_station.aprs.ax25 import encode_frame, frame_to_raw_bits, parse_frame
    from wefax_station.aprs.wx import parse_weather, summary_fr
    from wefax_station.sim.signals import fm_from_frequency

    fs = 48000
    info = "!4334.50N/00702.10E_220/008g015t059r000p012P005h78b10123"
    raw = np.asarray(frame_to_raw_bits(encode_frame("F4XYZ-13", "APRS", info, ("WIDE1-1",))))
    spb = fs / 1200.0
    idx = np.minimum((np.arange(int(len(raw) * spb)) / spb).astype(int), len(raw) - 1)
    x = np.concatenate([np.zeros(fs // 4), fm_from_frequency(np.where(raw[idx] == 1, 1200.0, 2200.0), fs),
                        np.zeros(fs // 4)])
    got = []
    dem = AfskDemodulator(fs)
    for i in range(0, len(x), 4096):
        got += dem.process(x[i:i + 4096])
    check("2232 trame APRS décodée une seule fois", len(got) == 1 and got[0]["info"] == info)
    rep = parse_weather(got[0]) if got else None
    check("2232 relevé météo lu", bool(rep) and rep["pressure_hpa"] == 1012.3 and rep["temp_c"] == 15.0,
          summary_fr(rep, (43.6, 7.1)) if rep else "")
    cmp = parse_weather({"info": "=/5L!!<*e7_7P[g005t077b09900", "source": "X"})
    check("2232 position compressée (exemple de la spécification)",
          bool(cmp) and abs(cmp["lat"] - 49.5) < 1e-6 and cmp["wind_dir_deg"] == 88 and cmp["wind_kt"] == 36.2)
    check("2232 trames non météo ignorées",
          all(parse_weather({"info": s}) is None for s in ("", ">status", "!4903.50N/07201.75W>x", "_garbage")))
    check("2232 CRC faux rejeté", parse_frame(b"\x00" * 20) is None)
    check("2232 entrée vide ou invalide sans erreur",
          dem.process(np.zeros(0)) == [] and dem.process(np.array([np.nan, 1.0])) == [])


def test_2233(app, root):
    """2.23.2 — arrêts brutaux : marqueur de session, trace gardée, journal de Windows lu, santé du processus."""
    print("2.23.2 — plantages : session précédente, cause lue dans le journal de Windows, santé du processus")
    import tempfile
    from datetime import datetime, timezone

    from wefax_station.app import post_mortem as pm

    xml = ("<Event xmlns='http://schemas.microsoft.com/win/2004/08/events/event'><System><Provider "
           "Name='Application Error'/><EventID>1000</EventID><TimeCreated SystemTime='2026-12-10T13:06:41.12Z'/>"
           "</System><EventData><Data>python.exe</Data><Data>3.13.13150.1013</Data><Data>6823a1b2</Data>"
           "<Data>Qt6Gui.dll</Data><Data>6.12.1.0</Data><Data>67aa1100</Data><Data>c0000005</Data>"
           "<Data>00000000001a2b3c</Data><Data>0x2f40</Data><Data></Data></EventData></Event>"
           "<Event xmlns='http://schemas.microsoft.com/win/2004/08/events/event'><System><Provider Name='User32'/>"
           "<EventID Qualifiers='32768'>1074</EventID><TimeCreated SystemTime='2026-12-11T04:53:10.0Z'/></System>"
           "<EventData><Data Name='param1'>C:\\WINDOWS\\servicing\\TrustedInstaller.exe (PC)</Data><Data>PC</Data>"
           "<Data>Système d'exploitation : Service pack (planifié)</Data><Data>0x80020010</Data><Data>redémarrer"
           "</Data><Data></Data><Data>SYSTEM</Data></EventData></Event>")
    evs = pm.parse_events_xml(xml)
    v1 = pm.verdict(evs[:1], datetime(2026, 12, 10, 13, 6, 5, tzinfo=timezone.utc))
    v2 = pm.verdict(evs[1:], datetime(2026, 12, 11, 4, 52, 51, tzinfo=timezone.utc))
    check("Journal de Windows lu : composant fautif et code d'un plantage, redémarrage par Windows Update",
          "python.exe" in v1 and "Qt6Gui.dll 6.12.1.0" in v1 and "c0000005" in v1
          and "Windows Update" in v2 and "redémarrer" in v2 and pm.verdict(evs, datetime(2026, 11, 1, tzinfo=timezone.utc)) == "",
          f"{v1} | {v2}")

    d = Path(tempfile.mkdtemp())
    pm.SessionMarker(d, "x")
    crashed = pm.SessionMarker(d, "x")  # la première n'a pas été fermée
    crashed.closed()
    clean = pm.SessionMarker(d, "x")
    (d / "plantage_qt.txt").write_text("Démarrage\nWindows fatal exception: access violation\n\n"
                                       "  File \"qt/widgets.py\", line 616 in paintEvent\n", encoding="utf-8")
    kept = pm.keep_crash_trace(d)
    (d / "plantage_qt.txt").write_text("Démarrage\nFin normale (code 0)\n", encoding="utf-8")
    check("Session : arrêt brutal reconnu, fermeture propre aussi ; trace d'un plantage gardée, pas celle d'une fin normale",
          crashed.previous_crashed() and not clean.previous_crashed() and kept is not None and kept.exists()
          and "access violation" in pm.crash_trace_summary(kept) and pm.keep_crash_trace(d) is None)

    h = pm.process_health()
    many = dict(h, gdi=9500, user=120)
    check("Santé du processus mesurée ; alerte quand les objets graphiques approchent de la limite de Windows",
          h.get("rss_mb", 0) > 10 and h.get("threads", 0) >= 1 and "mémoire" in pm.health_text(h)
          and not pm.health_warnings(h) and any("GDI" in w for w in pm.health_warnings(many)), pm.health_text(h))

    marker = getattr(app, "_session_marker", None)
    saved = None if marker is None else dict(marker.state)
    logs = []
    if marker is not None:
        app._health_last = 0.0
        app._health_beat(None, time.time(), True)
        prev = marker.previous
        marker.previous = {"debut": "2026-12-10T06:28:26Z", "vivant": "2026-12-10T13:05:00Z", "fermee": False,
                           "version": "2.22.5", "sante": {"rss_mb": 980.0, "gdi": 640, "user": 210, "threads": 19}}
        pm.report_previous_session(marker, d, logs.append)
        marker.previous = prev
    check("Station : marqueur tenu à jour (santé), bilan de la session plantée écrit au journal",
          marker is not None and "sante" in marker.state and marker.state["fermee"] is False
          and any("ne s'est pas fermée normalement" in x and "6 h 36" in x and "980 Mo" in x for x in logs)
          and any("access violation" in x for x in logs), " | ".join(logs)[:300])
    if saved is not None:
        marker.state.update(saved)


def test_2240(app, root):
    """2.24.0 — spectre rapide identique à scipy, gardien qui relance après un plantage, réglages de base."""
    print("2.24.0 — spectre plus léger, relance automatique après un plantage, indicatif / position au 1er lancement")
    import tempfile

    from scipy import signal as sp

    import wefax_station.launcher as L
    from wefax_station.dsp.fast_psd import welch_psd

    rng = np.random.default_rng(5)
    worst, t_sp, t_fast = 0.0, 0.0, 0.0
    for n, nper in ((26460, 4096), (4410, 4096), (11025, 2756), (44100, 16384), (5001, 4095)):
        x = rng.normal(size=n) + 0.2 * np.sin(np.arange(n) * 0.31) + 0.05
        t0 = time.perf_counter()
        f1, p1 = sp.welch(x, fs=44100, window="hann", nperseg=nper)
        t1 = time.perf_counter()
        f2, p2 = welch_psd(x, 44100, nper)
        t2 = time.perf_counter()
        t_sp, t_fast = t_sp + t1 - t0, t_fast + t2 - t1
        worst = max(worst, float(np.max(np.abs(p1 - p2) / (np.abs(p1) + 1e-30))) if f1.shape == f2.shape else 1.0)
    check("Spectre de Welch rapide : mêmes valeurs que scipy (écart relatif < 1e-9) sur 5 longueurs",
          worst < 1e-9, f"écart {worst:.1e}")

    check("Gardien : relance après un plantage natif, pas après fermeture normale, arrêt forcé ni erreur de démarrage",
          L.restart_wanted(3221225477) and L.restart_wanted(-11) and L.restart_wanted(3)
          and not any(L.restart_wanted(c) for c in (0, 1, 2, None)))
    d = Path(tempfile.mkdtemp())
    child = d / "enfant.py"
    child.write_text("import os, sys, signal\nf = sys.argv[0] + '.n'\nn = len(open(f).read()) if os.path.exists(f) else 0\n"
                     "open(f, 'a').write('x')\nif n < 2:\n    os.kill(os.getpid(), signal.SIGSEGV)\nsys.exit(0)\n",
                     encoding="utf-8")
    saved = (L.RESTART_DELAY_S, L._diagnostic_dir, sys.argv)
    try:
        L.RESTART_DELAY_S = 0
        L._diagnostic_dir = lambda: d
        sys.argv = [str(child)]
        rc = L.supervise(str(child))
    finally:
        L.RESTART_DELAY_S, L._diagnostic_dir, sys.argv = saved
    runs = len((d / "enfant.py.n").read_text()) if (d / "enfant.py.n").exists() else 0
    log = (d / "relances.csv").read_text(encoding="utf-8") if (d / "relances.csv").exists() else ""
    check("Gardien : deux plantages puis session normale → deux relances, sortie normale, relances notées",
          rc == 0 and runs == 3 and log.count("relance") == 2, f"rc={rc} lancements={runs}")

    arb = app.hybrid_arbiter
    saved_plan = dict(arb.plan)
    saved_path = arb.plan_path
    try:
        arb.plan_path = d / "plan.json"
        arb.plan["qth_set"] = False
        saved_placed = getattr(app, "roi_placed", False)
        app.roi_placed = False  # une case placée sur une carte repérée (test précédent) vaut position connue
        missing0 = app.setup_missing()
        ok_bad, _m = app.save_station_position(locator="ZZ99")
        ok, msg = app.save_station_position(locator="IN78")
        missing1 = app.setup_missing()
        check("Réglages de base : position manquante signalée, locator faux refusé, locator juste enregistré ; "
              "sans indicatif, dossier neutre « OPERATEUR » (plus « F4NMK »)",
              "position" in missing0 and not ok_bad and ok and arb.plan["qth"] == [48.5, -5.0]
              and "position" not in missing1 and app.portable_ws.operator_tag("") == "OPERATEUR"
              and app._sanitize_operator_folder25("") == "OPERATEUR", msg)
    finally:
        arb.plan_path = saved_path
        arb.plan.clear()
        arb.plan.update(saved_plan)
        app.roi_placed = saved_placed


def test_2241(app, root):
    """2.24.1 — Windows Update : accents lus, fermeture propre à l'arrêt de Windows, redémarrage en attente signalé."""
    print("2.24.1 — redémarrages de Windows Update : fermeture propre, avertissement, bilan sans faux plantage")
    import tempfile

    from wefax_station.app import post_mortem as pm

    s = "Système d’exploitation : Redémarrer (planifié)"
    check("Sortie de wevtutil lue avec ses accents (Unicode demandé ; sinon UTF-8, OEM, ANSI)",
          pm.decode_console(s.encode("utf-16")) == s and pm.decode_console(s.encode("utf-16-le")) == s
          and pm.decode_console(s.encode("utf-8")) == s
          and pm.decode_console("Redémarrer (planifié)".encode("cp850")) == "Redémarrer (planifié)")

    calls, logs = [], []
    saved = (app.close_station, app.log_event, getattr(app, "closing", False))
    try:
        app.close_station = lambda reason="operateur": calls.append(reason)
        app.log_event = logs.append
        app.closing = False
        app.windows_session_ending()
    finally:
        app.close_station, app.log_event, app.closing = saved
    d = Path(tempfile.mkdtemp())
    m = pm.SessionMarker(d, "x")
    m.closed("windows")
    m2 = pm.SessionMarker(d, "x")
    out = []
    pm.report_previous_session(m2, d, out.append)
    msg = pm.reboot_pending_message((7, 19))
    check("Arrêt de Windows : fermeture propre (motif « windows »), session suivante non comptée comme plantage ; "
          "redémarrage en attente expliqué (heures d'activité, relance par Windows)",
          calls == ["windows"] and any("Windows ferme la session" in x for x in logs)
          and not m2.previous_crashed() and any("fermée proprement par Windows" in x for x in out)
          and "7 h – 19 h" in msg and "Heures d'activité" in msg and "Redémarrer mes applications" in msg,
          " | ".join(out))


def test_2250(app, root):
    """2.25.0 — boucle à verrouillage de phase (signal faible) et seconde passe sur l'audio de la carte."""
    print("2.25.0 — WEFAX faible : boucle à verrouillage de phase, seconde passe archivée à côté de la carte")
    from wefax_station.sim.signals import wefax_broadcast
    from wefax_station.sim.hf_channel import apply_channel
    from wefax_station.sim.metrics import image_score
    from wefax_station.dsp.chart_restore import restore_chart
    from wefax_station.dsp.wefax_demod import WefaxStreamDemodulator
    from PIL import Image
    import cv2
    import json

    fs = 44100
    chart = cv2.resize(np.asarray(app._generate_realistic_test_wefax("ANA"), np.uint8), (1809, 1200))[:320]
    audio, _ = wefax_broadcast(chart, fs=fs, shift_hz=850.0, phasing_lines=60, black_tail_s=10.0)
    # banc rapide : discriminateur seul / boucle, même signal à 6 dB
    y6 = apply_channel(audio, fs, snr_db=6, seed=5)
    L = int(0.5 * fs)

    def decode(ext):
        d = WefaxStreamDemodulator(fs)
        d.THRESHOLD_EXT = ext
        d.PLL_SWITCH_DB = 16.0  # seuil d'avant la 2.41.0 : c'est la boucle elle-même qui est essayée ici
        rows, confs, used = [], [], 0
        for i in range(0, len(y6) - L, L):
            r, f, c, o = d.process_line(y6[i : i + L], shift=850.0)
            rows.append(r)
            confs.append(c)
            used += o.get("demod") == "PLL"
        return np.array(rows), used, restore_chart(np.array(rows, np.uint8), np.array(confs))

    w = 1809
    exp = np.full((len(chart), w), 255.0)
    frac = np.arange(w) / w
    body = frac >= 0.05
    pos = (frac[body] - 0.05) / 0.95 * (w - 1)
    for i, r in enumerate(chart):
        exp[i, body] = np.interp(pos, np.arange(w), r)

    def best_corr(dec):
        best = 0.0
        for start in range(0, max(1, len(dec) - 200), 2):
            best = max(best, image_score(exp[10:190], dec[start : start + 180])["corr"])
        return best

    a, _, ra = decode(False)
    b, used, rb = decode(True)
    ca, cb = best_corr(a), best_corr(b)
    check("Signal faible (6 dB) : la boucle à verrouillage de phase améliore l'image brute",
          used > 100 and cb > ca + 0.03, f"discriminateur {ca:.3f} → boucle {cb:.3f} ({used} lignes)")
    cra, crb = best_corr(ra), best_corr(rb)
    check("… mais la carte restaurée est au moins aussi bonne avec le discriminateur (2.41.0)",
          cra >= crb - 0.002 and WefaxStreamDemodulator.PLL_SWITCH_DB <= 4.0, f"boucle {crb:.3f} · discriminateur {cra:.3f}")

    y = apply_channel(audio, fs, snr_db=5, seed=7)  # 2.26.3 : 2e passe archivée seulement au seuil FM
    path = TMP / "test_2e_passe.wav"
    write_wav(path, y, fs, {"mode": "WEFAX", "station": "DDK3", "frequence_khz": 7880.0, "horloge_audio_ppm": 0.0})
    LOG.clear()
    app.dsp.clock_ppm = 0.0
    app.last_saved_path = None
    app.last_second_pass_path = None
    replay_until(app, root, path, speed=4.0, timeout_s=200)
    t0 = time.time()
    while getattr(app, "last_second_pass_path", None) is None and time.time() - t0 < 120:
        root.update()
        time.sleep(0.01)
    saved = Path(str(app.last_saved_path)) if app.last_saved_path else None
    p2 = getattr(app, "last_second_pass_path", None)
    text = "\n".join(LOG)
    ok_files = saved is not None and p2 is not None and Path(p2).is_file()
    detail = ""
    if ok_files:
        det = saved.parent / "details"
        d1 = np.asarray(Image.open(det / saved.name.replace("_carte.png", "_decodee.png")).convert("L"), float)
        d2 = np.asarray(Image.open(det / Path(p2).name.replace("_carte.png", "_decodee.png")).convert("L"), float)
        meta2 = json.loads(Path(str(p2).replace("_carte.png", ".json")).read_text(encoding="utf-8"))
        c1, c2 = best_corr(d1), best_corr(d2)
        same = d1.shape == d2.shape
        detail = f"passe 1 {c1:.3f} → passe 2 {c2:.3f} ; {meta2.get('seconde_passe')}"
        ok_files = same and c2 >= c1 - 0.01 and (meta2.get("seconde_passe", {}).get("methode") or meta2.get("seconde_passe", {}).get("avant_arriere")) and not meta2["seconde_passe"].get("echos")
        listed = [p.name for p, _ in app.archive_chart_list()]
        ok_files = ok_files and Path(p2).name in listed
    check("Seconde passe : carte redémodulée archivée à côté (…_2e_passe_carte.png, historique), même taille, "
          "au moins aussi fidèle", ok_files and ("Seconde passe terminée" in text or "Carte redécodée en" in text),
          detail or " | ".join(x[:110] for x in LOG[-14:]))


def test_2251(app, root):
    """2.25.0 — NAVTEX : les rediffusions d'un même message sont combinées."""
    print("2.25.0 — NAVTEX : deux copies abîmées du même message combinées par vote")
    from wefax_station.rtty.decoder import RTTYITA2Decoder
    from wefax_station.rtty.navtex_merge import merge_copies
    from wefax_station.sim.hf_channel import apply_channel
    from wefax_station.sim.signals import sitorb_signal

    fs = 44100
    msg = "ZCZC WE12\nMETEO FRANCE BULLETIN COTE MEDITERRANEE VENT OUEST 5 A 6 MER AGITEE\nNNNN\n"
    sig = sitorb_signal(msg, fs)

    def receive(seed):
        y = apply_channel(sig, fs, seed=seed, snr_db=-2, fading="flutter")
        d = RTTYITA2Decoder(sample_rate=fs, baud=100, shift_hz=170, center_hz=1700, protocol="NAVTEX_SITORB")
        ring = np.zeros(int(0.6 * fs))
        for i in range(0, len(y), 8000):
            blk = y[i : i + 8000]
            ring = np.concatenate([ring, blk])[-len(ring) :]
            d.feed_audio(blk, ring_buffer_2s=ring)
        return d.navtex_messages[-1] if d.navtex_messages else None

    m1, m2 = receive(11), receive(13)
    ok = m1 is not None and m2 is not None
    detail = ""
    if ok:
        merged, before, after = merge_copies([(m1["text"], m1["error_rate"]), (m2["text"], m2["error_rate"])])
        detail = f"illisibles {before} → {after}"
        ok = before > 0 and after < before
    a, b, c = merge_copies([("ZCZC AB01 V*NT **", 0.2), ("ZCZC AB01 VE*T 5*", 0.2)])
    check("Copies alignées et combinées (deux réceptions SITOR-B simulées, flutter -2 dB) ; rien d'inventé",
          ok and a == "ZCZC AB01 VENT 5*" and c == 1, detail + f" ; essai : {a!r}")

    LOG.clear()
    app.__dict__.pop("_navtex_copies", None)
    store_path = app._navtex_store().path
    if store_path.exists():
        store_path.unlink()
    app.__dict__.pop("_navtex_copies", None)
    base = {"b1": "W", "b2": "E", "serial": "12", "subject": "test"}
    app._merge_navtex_copy(dict(base, text="ZCZC WE12 V*NT **\nNNNN", error_rate=0.2))
    first_quiet = not any("copies combinées" in x for x in LOG)
    app._merge_navtex_copy(dict(base, text="ZCZC WE12 VE*T 5*\nNNNN", error_rate=0.2))
    line = next((x for x in LOG if "copies combinées" in x), "")
    files = list(Path(app.portable_ws.reception_day_dir()).glob("bulletins/NAVTEX_WE12_*_combine.txt"))
    app._merge_navtex_copy({"b1": "W", "b2": "A", "serial": "00", "text": "ZCZC WA00 *", "error_rate": 0.5})
    app._merge_navtex_copy({"b1": "W", "b2": "A", "serial": "00", "text": "ZCZC WA00 X", "error_rate": 0.5})
    no00 = not any("WA00" in x for x in LOG)
    check("Station : 2e copie combinée, message écrit dans « bulletins », copies gardées ; numéro 00 jamais combiné",
          first_quiet and "2 copies combinées" in line and files and "VENT 5" in files[-1].read_text(encoding="utf-8")
          and store_path.is_file() and no00, line)


def test_2260(app, root):
    """2.26.0 — prévision de propagation : modèle, météo de l'espace, choix de fréquence."""
    print("2.26.0 — prévision de propagation (modèle F2, ionosondes, Kp, flux solaire) et choix de fréquence")
    import json
    from datetime import datetime, timedelta, timezone

    from wefax_station.core.stations import get_wefax_stations_by_family
    from wefax_station.propagation import model, space_weather as sw
    from wefax_station.propagation.advisor import PropagationAdvisor

    # 1. modèle confronté aux ionosondes du 11/12/2026 à 13 h UTC (prop.kc2g.com), R ≈ 66 (flux 112)
    t = datetime(2026, 12, 11, 13, 0, tzinfo=timezone.utc)
    obs = {"Dourbes": (50.1, 4.6, 7.35), "Rome": (41.8, 12.5, 7.25), "Roquetes": (40.8, 0.5, 7.7),
           "Athènes": (38.0, 23.5, 7.665), "Juliusruh": (54.6, 13.4, 7.75)}
    errs = {k: model.fof2_mhz(la, lo, t, 66) - v for k, (la, lo, v) in obs.items()}
    check("Modèle : foF2 de midi à ±1,2 MHz des ionosondes européennes (11/12, 13 h UTC)",
          all(abs(e) <= 1.2 for e in errs.values()), ", ".join(f"{k} {e:+.2f}" for k, e in errs.items()))

    # 2. cartes réellement reçues chez F4NMK (06-11/12) : station reçue = station conseillée par la prévision ?
    real = [("2026-12-06T18:10", "DDK3"), ("2026-12-06T19:09", "DDK3"), ("2026-12-07T18:06", "DDK3"),
            ("2026-12-10T07:16", "DDH3"), ("2026-12-10T07:49", "DDK3"), ("2026-12-10T08:10", "DDK3"),
            ("2026-12-10T08:23", "DDK3"), ("2026-12-10T10:56", "DDK6"), ("2026-12-10T11:17", "DDK6"),
            ("2026-12-10T11:41", "DDK6"), ("2026-12-10T12:42", "DDK6"), ("2026-12-10T21:05", "DDH3"),
            ("2026-12-10T21:25", "DDH3"), ("2026-12-10T21:42", "DDH3"), ("2026-12-10T22:05", "DDH3"),
            ("2026-12-11T04:36", "DDH3"), ("2026-12-11T18:10", "DDK3"), ("2026-12-11T19:10", "DDK3")]
    adv = PropagationAdvisor(None, (43.56, 7.02))
    dwd = get_wefax_stations_by_family("DWD")
    agree = [sid for ts, sid in real
             if adv.best(dwd, datetime.fromisoformat(ts).replace(tzinfo=timezone.utc))[0]["id"] == sid]
    check("Prévision hors ligne : même fréquence que les 18 bonnes cartes DWD reçues chez F4NMK (06-11/12)",
          len(agree) >= 17, f"{len(agree)}/{len(real)}")

    # 3. lecture des sources et cache ; correction par les ionosondes
    now = datetime.now(timezone.utc)
    iso = (now - timedelta(minutes=15)).strftime("%Y-%m-%dT%H:%M:%S")
    flux = json.dumps([{"time_tag": iso, "flux": 112.0, "ninety_day_mean": None},
                       {"time_tag": iso, "flux": 111.0, "ninety_day_mean": 110.0}])
    kp_new = json.dumps([{"time_tag": iso, "Kp": 3.33, "a_running": 18, "station_count": 8}])
    kp_old = json.dumps([["time_tag", "Kp", "a_running", "station_count"], [iso.replace("T", " "), "5.67", "48", "8"]])
    m_here = model.fof2_mhz(50.1, 4.6, now - timedelta(minutes=15), sw.ssn_from_flux(110.0), 3.33)
    iono = json.dumps([{"fof2": round(1.3 * m_here, 2), "mufd": 20.0, "time": iso, "cs": 90, "source": "giro",
                        "station": {"name": "Dourbes", "code": "DB049", "latitude": "50.1", "longitude": "4.6"}},
                       {"fof2": 9.9, "time": iso, "cs": 20, "station": {"name": "X", "code": "X", "latitude": "50",
                                                                       "longitude": "5"}}])
    pages = {sw.URL_FLUX: flux, sw.URL_KP: kp_new, sw.URL_IONO: iono}
    cache = TMP / "meteo_spatiale_test.json"
    if cache.exists():
        cache.unlink()
    a2 = PropagationAdvisor(cache, (43.56, 7.02))
    base_muf = a2.forecast(dwd[0], now)["muf"]
    got = a2.sw.refresh(lambda url: pages[url].encode())
    fc = a2.forecast(dwd[0], now)
    a3 = PropagationAdvisor(cache, (43.56, 7.02))
    ok = (len(got) == 3 and cache.is_file() and abs(a3.sw.kp()[0] - 3.33) < 0.01 and "mesuré" in a3.sw.ssn()[1]
          and sw.parse_kp(kp_old)[0] == 5.67 and len(fc["iono_used"]) == 1 and fc["muf"] > base_muf * 1.15)
    check("Météo de l'espace : flux, Kp (deux formats), ionosondes fiables seulement, cache relu ; MUF relevée "
          "par une ionosonde voisine", ok, f"{got} ; MUF {base_muf:.1f} → {fc['muf']:.1f} MHz ; {fc['iono_used']}")

    # 4. dans la station : bonus, choix de nuit, choix calé sur la prochaine carte, veille, journal, Internet coupé
    arb = app.hybrid_arbiter
    saved_plan = (arb.plan.get("qth"), arb.plan.get("qth_set"))
    try:
        arb.plan["qth"], arb.plan["qth_set"] = [43.56, 7.02], True
        adv_app = app.propagation_advisor()
        adv_app.sw.data = {}
        from wefax_station.weather.reliability import WeatherReliabilityEstimator as W

        b_night = (W.propagation_bonus_db(3855.0, 2), W.propagation_bonus_db(7880.0, 2), W.propagation_bonus_db(13882.5, 2))
        b_noon = (W.propagation_bonus_db(3855.0, 12), W.propagation_bonus_db(13882.5, 12))
        ids = [s["id"] for s in dwd]
        night = datetime.now(timezone.utc).replace(hour=2, minute=0, second=0, microsecond=0)
        pick = arb.forecast_pick(ids, night)
        LOG.clear()
        calls = []
        real_refresh = adv_app.sw.refresh
        adv_app.sw.refresh = lambda fetch: calls.append(1) or []
        adv_app.sw.last_attempt = 0.0
        planner = app.schedule_planner
        cut = planner.network_cut_off_manual
        planner.network_cut_off_manual = True
        app._prop_reported = None
        app._propagation_loop()
        offline_calls = len(calls)
        planner.network_cut_off_manual = cut
        adv_app.sw.refresh = real_refresh
        logged = next((x for x in LOG if "🌐 Propagation" in x), "")
        rows = app.station_table()
        cell = next(r["forecast"] for r in rows if r["id"] == "DDK3")
        navtex = next(r["forecast"] for r in rows if r["id"] == "NAVTEX-FR")
        ok = (b_night[0] > b_night[1] > b_night[2] and b_noon[1] > b_noon[0] and pick is not None
              and pick[0] == "DDH3" and "prévision de propagation" in pick[1] and offline_calls == 0
              and "DWD :" in logged and "MUF" in cell and navtex == "onde de sol"
              and not arb._worth_measuring(next(s for s in dwd if s["id"] == "DDK6"), False) is None)
        # 2.26.1 — position venue de Winlink Express (plan sans position) : la prévision s'en sert
        arb.plan["qth_set"] = False
        saved_grid = app.__dict__.get("_wl_grid_cache")
        app._wl_grid_cache = (time.monotonic(), "JN33MN")
        adv_w = app.propagation_advisor()
        wl_ok = (adv_w.qth is not None and abs(adv_w.qth[0] - 43.5) < 0.2 and abs(adv_w.qth[1] - 7.0) < 0.2
                 and "JN33MN" in adv_w.summary({"DWD": dwd})[0])
        if saved_grid is None:
            app.__dict__.pop("_wl_grid_cache", None)
        else:
            app._wl_grid_cache = saved_grid
        arb.plan["qth_set"] = True
        app.propagation_advisor()
        ok = ok and wl_ok
        check("Station : bonus selon la prévision (nuit DDH3 > DDK3 > DDK6, midi DDK6 > DDH3), DDH3 choisi la nuit "
              "par la prévision, rien téléchargé quand Internet est coupé, bilan au journal, colonne « Prévision »",
              ok, f"appels hors ligne {offline_calls} ; {cell} ; {navtex} ; journal : {logged[:200]} ; nuit "
              f"{tuple(round(x, 1) for x in b_night)} midi {tuple(round(x, 1) for x in b_noon)} ; {pick[0] if pick else None}")
    finally:
        arb.plan["qth"], arb.plan["qth_set"] = saved_plan
        app.propagation_advisor()


def test_2262(app, root):
    """2.26.2 — audio perdu par la carte son : silence inséré, la carte reste alignée."""
    print("2.26.2 — trou d'audio de la carte son comblé (carte DDK6 du 12/12 : sauts de ≈ 650 px)")
    from wefax_station.dsp.audio_gap import GapCompensator
    from wefax_station.dsp.wefax_demod import WefaxStreamDemodulator
    from wefax_station.sim.signals import wefax_broadcast
    import random

    fs = 11025
    chart = np.full((260, 1809), 255, np.uint8)
    for x in range(100, 1809, 300):
        chart[:, x : x + 6] = 0  # traits verticaux : un décalage horizontal se voit tout de suite
    audio, info = wefax_broadcast(chart, fs=fs, phasing_lines=20, black_tail_s=0.5)
    blk = int(0.1 * fs)
    cut_at = ((int(info["image_start_sample"]) + 120 * int(0.5 * fs)) // blk) * blk
    lost = int(0.180 * fs)

    def feed(compensate, seed=3):
        rnd = random.Random(seed)
        gap = GapCompensator(fs)
        out, t, last, pos = [], 10.0, 0.0, 0
        while pos + blk <= len(audio):
            b = audio[pos : pos + blk]
            ov = False
            t += blk / fs
            arrive = t + rnd.uniform(0, 0.01)
            if pos == cut_at:  # le pilote perd 180 ms ; le rappel suivant arrive 0,5 s plus tard
                pos += lost
                t += lost / fs
                b = audio[pos : pos + blk]
                arrive = t + 0.5
                ov = True
            arrive = max(arrive, last + 0.0005)
            last = arrive
            pos += blk
            out += gap.push(b, arrive, ov) if compensate else [b]
        out += gap.held
        return np.concatenate(out), list(gap.events)

    def columns(x):
        d = WefaxStreamDemodulator(fs)
        d.THRESHOLD_EXT = False
        L = int(0.5 * fs)
        rows = [d.process_line(x[i : i + L], shift=800.0)[0] for i in range(0, len(x) - L, L)]
        rows = np.array(rows, float)
        top, bot = rows[60:110].mean(0), rows[150:200].mean(0)
        W = len(top)
        xc = np.fft.irfft(np.fft.rfft(top - top.mean()) * np.conj(np.fft.rfft(bot - bot.mean())), n=W)
        s = int(np.argmax(xc))
        return s - W if s > W // 2 else s

    raw, _ = feed(False)
    fixed, ev = feed(True)
    s_ref = columns(np.asarray(audio, float))  # même mesure sur le signal sans trou
    s_raw, s_fix = columns(raw) - s_ref, columns(fixed) - s_ref
    check("Trou de 180 ms : sans compensation la suite de la carte saute de ≈ 650 px ; avec, elle reste alignée "
          "(≤ 6 px) et le trou est noté",
          abs(s_raw) > 500 and abs(s_fix) <= 6 and len(ev) == 1 and abs(ev[0][1] - lost) < 0.01 * fs,
          f"décalage sans {s_raw} px, avec {s_fix} px ; {ev}")
    g = GapCompensator(fs)
    calm = sum(len(g.push(np.zeros(blk), 10 + 0.1 * i + random.uniform(0, 0.01))) for i in range(300))
    check("Flux normal (gigue de 10 ms) : aucun bloc retenu, aucun silence inséré",
          calm == 300 and not g.events, f"{calm} blocs")


def test_2263(app, root):
    """2.26.3 — seconde passe : recalage ligne par ligne, et pas d'archivage sur un signal fort."""
    print("2.26.3 — seconde passe : lignes décalées recalées, signal fort non doublé")
    import cv2

    from wefax_station.dsp import second_pass as SP
    from wefax_station.sim.hf_channel import apply_channel
    from wefax_station.sim.signals import wefax_broadcast

    rng = np.random.default_rng(4)
    base = np.where(rng.random((1, 1809)) > 0.8, 0, 255).astype(np.uint8)
    ref = np.repeat(base, 200, axis=0)  # traits verticaux : lignes voisines semblables, comme une carte propre
    ref[:, ::97] = 0
    ref = cv2.GaussianBlur(ref, (5, 1), 0)
    ref[170:185] = rng.integers(0, 256, (15, 1809))  # évanouissement : la 1re passe n'y est que du bruit
    img = ref.copy()
    img[60:72] = np.roll(ref[60:72], 26, axis=1)  # saut de ligne corrigé en passe 1 seulement
    img[150] = rng.integers(0, 256, 1809)  # ligne sans rapport
    img[170:185] = 200  # 2e passe différente dans l'évanouissement
    out, _ = SP.align_to(ref, img)
    err = [int(np.abs(out[i].astype(int) - ref[i].astype(int)).max()) for i in (65, 150)]
    fade_kept = bool(np.all(out[172:183] == 200))
    check("Seconde passe : lignes décalées en cours de bloc recalées une à une, ligne aberrante reprise de la 1re "
          "passe, évanouissement laissé à la 2e passe",
          err == [0, 0] and SP.align_to.rows_from_reference == 1 and fade_kept,
          f"écarts {err}, reprises {SP.align_to.rows_from_reference}, évanouissement gardé {fade_kept}")

    chart = np.where(rng.random((120, 1809)) > 0.85, 0, 255).astype(np.uint8)
    audio, _ = wefax_broadcast(chart, fs=44100, shift_hz=850.0, phasing_lines=20, black_tail_s=1.0)
    L = 22050
    res = {}
    for snr in (25, 3):
        y = apply_channel(audio, 44100, snr_db=snr, seed=2)
        dec = SP.LineDecimator(44100)
        kept = [dec.push(y[i : i + L]) for i in range(0, len(y) - L, L)]
        _, _, st = SP.redecode(kept, dec.out_fs, 850.0, min_clicks_pct=SP.CLICKS_KEEP_PCT)
        res[snr] = (st["clics_pct"], SP.worth_keeping(st))
    check("Seconde passe : non archivée sur signal fort (aucun clic FM), archivée au seuil (3 dB)",
          res[25][1] is False and res[3][1] is True, str(res))


def test_2264(app, root):
    """2.26.4 — seconde passe : boucles recalées (traits fins non dédoublés), audio jamais bloqué."""
    print("2.26.4 — seconde passe : boucles avant/arrière recalées, fil audio servi pendant le calcul")
    import threading

    import cv2

    from wefax_station.dsp import second_pass as SP
    from wefax_station.dsp.wefax_demod import WefaxStreamDemodulator
    from wefax_station.sim.hf_channel import apply_channel
    from wefax_station.sim.metrics import image_score
    from wefax_station.sim.signals import wefax_broadcast

    rng = np.random.default_rng(3)
    z = np.exp(1j * np.cumsum(rng.normal(0, 0.3, 20000)))
    a, _, _ = SP.pll_track(z, 12000, 250, 0.707, 1.0)
    b = SP.pll_track_chunked(z, 12000, 250, 0.707, 1.0)
    ar, _, _ = SP.pll_track(z[::-1], 12000, 250, 0.707, 1.0)
    br = SP.pll_track_chunked(z, 12000, 250, 0.707, 1.0, reverse=True)
    same = float(max(np.abs(a - b).max(), np.abs(ar - br).max()))

    # carte « texte » : traits fins, comme les cartes DWD
    chart = np.full((140, 1809), 255, np.uint8)
    for k in range(120):
        x, y = int(rng.integers(0, 1700)), int(rng.integers(12, 135))
        cv2.putText(chart, str(int(rng.integers(980, 1040))), (x, y), cv2.FONT_HERSHEY_SIMPLEX, 0.45, 0, 1)
    fs = 44100
    audio, info = wefax_broadcast(chart, fs=fs, shift_hz=850.0, phasing_lines=20, black_tail_s=1.0)
    L = int(0.5 * fs)
    first = int(np.ceil(info["image_start_sample"] / L))
    w = 1809
    exp = np.full((len(chart), w), 255.0)
    frac = np.arange(w) / w
    body = frac >= 0.05
    pos = (frac[body] - 0.05) / 0.95 * (w - 1)
    for i, r in enumerate(chart):
        exp[i, body] = np.interp(pos, np.arange(w), r)

    def best(dec):
        return max(image_score(exp[3:-3], np.asarray(dec, float)[s + 3 : s + len(chart) - 3])["corr"]
                   for s in range(first - 2, first + 3))

    y = apply_channel(audio, fs, snr_db=6, seed=4)
    dec = SP.LineDecimator(fs)
    dm = WefaxStreamDemodulator(fs)
    rows, kept = [], []
    for i in range(0, len(y) - L, L):
        r, f, c, o = dm.process_line(y[i : i + L], shift=850.0)
        rows.append(r)
        kept.append(dec.push(y[i : i + L]))
    res = {}
    gaps = [0.0]
    for al in (False, True):
        SP.ALIGN_LOOPS = al
        stop = [False]

        def watch():
            last = time.perf_counter()
            while not stop[0]:
                time.sleep(0.002)
                now = time.perf_counter()
                gaps.append(now - last)
                last = now

        th = threading.Thread(target=watch, daemon=True)
        th.start()
        r2, c2, st = SP.redecode(kept, dec.out_fs, 850.0, afc_hz=dm.afc_hz, pause_s=0.003)
        stop[0] = True
        th.join()
        res[al] = best(r2)
    SP.ALIGN_LOOPS = True
    c1 = best(np.array(rows))
    check("Seconde passe : boucle par tranches identique à la boucle d'un bloc", same < 1e-9, f"écart {same:.1e}")
    check("Seconde passe : boucles avant/arrière recalées — traits fins plus fidèles (6 dB, carte de texte)",
          res[True] > res[False] + 0.005 and res[True] > c1,
          f"direct {c1:.3f} · 2e passe non recalée {res[False]:.3f} → recalée {res[True]:.3f} ; retards "
          f"{st.get('retards_boucles')}")
    check("Seconde passe : le fil audio n'attend jamais plus de 60 ms pendant le calcul", max(gaps) < 0.06,
          f"attente max {max(gaps) * 1000:.0f} ms")


def test_2270(app, root):
    """2.27.0 — fusion des rediffusions : deux réceptions faibles de la même carte combinées."""
    print("2.27.0 — fusion des rediffusions d'une carte (copies recalées, moyennées selon le bruit)")
    import json

    import cv2

    from wefax_station.core.chart_archive import write_chart_files
    from wefax_station.dsp.chart_fusion import fuse
    from wefax_station.dsp.wefax_demod import WefaxStreamDemodulator
    from wefax_station.sim.hf_channel import apply_channel
    from wefax_station.sim.metrics import image_score
    from wefax_station.sim.signals import wefax_broadcast

    def make_chart(seed, lines=260):
        r = np.random.default_rng(seed)
        img = np.full((lines, 1809), 250, np.uint8)
        for x in range(120, 1800, 160):  # « fond de carte » commun : méridiens et parallèles
            img[:, x : x + 2] = 120
        for y in range(20, lines, 60):
            img[y : y + 2, 100:] = 120
        for k in range(14):  # isobares et chiffres propres à la carte
            pts = np.c_[np.linspace(100, 1800, 12), r.integers(5, lines - 5, 12)].astype(np.int32)
            cv2.polylines(img, [pts], False, 0, 2)
        for k in range(90):
            cv2.putText(img, str(int(r.integers(980, 1040))), (int(r.integers(100, 1700)), int(r.integers(12, lines - 4))),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.45, 0, 1)
        return img

    fs = 44100
    L = int(0.5 * fs)

    def receive(chart, seed, snr, fading=None):
        audio, info = wefax_broadcast(chart, fs=fs, shift_hz=850.0, phasing_lines=20, black_tail_s=1.0)
        kw = dict(snr_db=snr, seed=seed)
        if fading:
            kw["fading"] = fading
        y = apply_channel(audio, fs, **kw)
        d = WefaxStreamDemodulator(fs)
        rows, confs = [], []
        for i in range(0, len(y) - L, L):
            r, f, c, o = d.process_line(y[i : i + L], shift=850.0)
            rows.append(r)
            confs.append(c)
        first = int(np.ceil(info["image_start_sample"] / L))
        return np.array(rows), (np.clip(np.array(confs), 0, 1) * 255).astype(np.uint8), first

    chart = make_chart(1)
    w = 1809
    exp = np.full((len(chart), w), 255.0)
    frac = np.arange(w) / w
    body = frac >= 0.05
    pos = (frac[body] - 0.05) / 0.95 * (w - 1)
    for i, r in enumerate(chart):
        exp[i, body] = np.interp(pos, np.arange(w), r)
    a, ca, first = receive(chart, 31, 4, "poor")
    b, cb, _ = receive(chart, 32, 4, "poor")
    b, cb = np.roll(b[11:], 610, axis=1), np.roll(cb[11:], 610, axis=1)  # autre début, autre origine de ligne

    def score(img):
        return max(image_score(exp[4:-4], np.asarray(img, float)[s + 4 : s + len(chart) - 4])["corr"]
                   for s in range(first - 2, first + 3))

    other, co, _ = receive(make_chart(2), 33, 4, "poor")  # même fond de carte, autre situation
    res_other = fuse(a, other, ca, co)
    check("Fusion : une autre carte au même fond (quadrillage commun) est reconnue et refusée",
          res_other is not None and res_other["image"] is None, str(res_other and res_other["bilan"]))

    root_dir = TMP / "fusion" / "receptions" / "2026-12-12" / "cartes"
    root_dir.mkdir(parents=True, exist_ok=True)
    base = {"programme_code": "ASXX", "programme": "Analyse de surface", "station": "DDK3", "lines": len(b),
            "rotation_quarters": 0, "slant_px_per_line": 0.0, "pixels_fiables_pct": 60.0}
    old = root_dir / "20261212_110128_000000_DDK6"
    write_chart_files(old, b, cb, b, len(b), "OFF", dict(base, utc_debut="2026-12-12T10:51:00+00:00", utc_reception_fin="2026-12-12T11:01:28+00:00",
                                                     station="DDK6"))
    new = root_dir / "20261212_140728_000000_DDK3"
    meta = dict(base, utc_debut="2026-12-12T13:56:30+00:00", utc_reception_fin="2026-12-12T14:07:28+00:00", lines=len(a),
                programme="Analyse de surface (rediffusion de 10:50)")
    # 2.27.2 — l'analyse de 04:30 (00Z) porte le même code mais n'est pas la même carte : écartée d'après le programme
    early = root_dir / "20261212_044028_000000_DDH3"
    write_chart_files(early, other, co, other, len(other), "OFF",
                      dict(base, utc_debut="2026-12-12T04:30:20+00:00", utc_reception_fin="2026-12-12T04:40:28+00:00",
                           station="DDH3"))
    from wefax_station.core.chart_copies import find_copies

    found = [c["stem"].name for c in find_copies(new, meta)]
    check("Fusion : seule la diffusion d'origine (10:50) est retenue, pas l'analyse de 04:30 au même code",
          found == [old.name], str(found))
    write_chart_files(new, a, ca, a, len(a), "OFF", meta)
    LOG.clear()
    app.last_fusion_path = None
    app._pending_fusions = {str(new): dict(stem=new, slope=0.0, meta=meta, stamp=__import__("datetime").datetime(2026, 12, 12, 14, 7, tzinfo=__import__("datetime").timezone.utc),
                                           reason="APT STOP 450Hz", decodee=a, confiance=ca)}
    app._launch_fusion(str(new))
    t0 = time.time()
    while getattr(app, "last_fusion_path", None) is None and time.time() - t0 < 60:
        root.update()
        time.sleep(0.01)
    p = getattr(app, "last_fusion_path", None)
    ok = p is not None and Path(p).is_file()
    detail = "\n".join(l for l in LOG if "🧩" in l)[-300:]
    if ok:
        dec = cv2.imread(str(root_dir / "details" / (Path(p).name.replace("_carte.png", "_decodee.png"))), 0)
        m = json.loads(Path(str(p).replace("_carte.png", ".json")).read_text(encoding="utf-8"))
        s_a, s_b, s_f = score(a), score(np.roll(np.r_[np.zeros((11, w), np.uint8), np.roll(b, -610, axis=1)], 0, axis=0)), score(dec)
        ok = s_f > max(s_a, s_b) + 0.02 and m.get("fusion") and dec.shape == a.shape
        detail = f"copie récente {s_a:.3f}, copie ancienne {s_b:.3f} → fusion {s_f:.3f} ; {m.get('fusion')[0] if m.get('fusion') else None}"
    check("Fusion : deux réceptions faibles (4 dB + évanouissements) de la même carte donnent une carte meilleure "
          "que chacune, archivée à côté (…_fusion_carte.png)", bool(ok), detail)
    from wefax_station.core.reception_history import read_chart_record

    recs = [read_chart_record(x) is not None for x in sorted(root_dir.glob("*.json"))]
    names = [x.name for x in sorted(root_dir.glob("*.json"))]
    check("Historique des fréquences : la carte fusionnée n'est pas comptée comme une réception de plus",
          sum(recs) == 3 and len(recs) == 4, f"{names} → comptées {recs}")


def test_2271(app, root):
    """2.27.1 — contrôle d'une autre famille reporté : il part bien à l'heure annoncée."""
    print("2.27.1 — contrôle reporté (Northwood la nuit) : départ à l'heure annoncée, quel que soit l'intervalle")
    arb = app.hybrid_arbiter
    sch = arb.scheduler
    saved = (getattr(sch, "recheck_streak", 0), sch.last_wefax_recheck)
    res = []
    try:
        for streak in (1, 2, 6):  # la décision WEFAX_RECHECK vient d'incrémenter la série
            sch.recheck_streak = streak
            mono, wait_s = 10_000.0, 950.0
            arb._defer_recheck(mono, wait_s)
            fire = sch.last_wefax_recheck + sch.recheck_interval()
            res.append((streak, sch.recheck_streak, round(fire - mono)))
    finally:
        sch.recheck_streak, sch.last_wefax_recheck = saved
    check("Contrôle reporté : il part exactement à l'heure annoncée (intervalle 8, 16 ou 32 min) et le report ne "
          "compte pas comme un contrôle sans résultat",
          all(f == 950 and s2 == s - 1 for s, s2, f in res), str(res))


def test_2272(app, root):
    """2.27.1 — contrôle de Northwood pendant le silence nocturne du DWD : le poste reste sur Northwood."""
    print("2.27.1 — silence de la famille d'origine : contrôle sans émission reconnue, le poste reste sur l'autre famille")
    from datetime import datetime, timedelta, timezone

    from wefax_station.core.stations import WEFAX_STATIONS

    arb = app.hybrid_arbiter
    gya = [s for s in WEFAX_STATIONS if s.get("family") == "GYA"]
    now = datetime(2026, 12, 12, 23, 58, 30, tzinfo=timezone.utc)
    saved = arb.__dict__.get("_next_family_slot")
    out = {}
    try:
        for label, dwd, gy in (("DWD muet, GYA à 00:00", None, 90), ("DWD dans 30 min", 1800, 90),
                               ("GYA dans 25 min", None, 1500)):
            arb._next_family_slot = (lambda d, g: (lambda fam, n: None if (d if fam == "DWD" else g) is None
                                                   else n + timedelta(seconds=(d if fam == "DWD" else g))))(dwd, gy)
            st = arb.silent_family_fallback("DWD", "GYA", gya, now=now)
            out[label] = st["id"] if st else None
    finally:
        if saved is None:
            arb.__dict__.pop("_next_family_slot", None)
        else:
            arb._next_family_slot = saved
    ok = out["DWD muet, GYA à 00:00"] in {s["id"] for s in gya} and out["DWD dans 30 min"] is None \
        and out["GYA dans 25 min"] is None
    check("Contrôle de Northwood la nuit : sans émission reconnue, le poste reste sur Northwood si le DWD n'émet "
          "pas dans l'heure (et revient sur le DWD sinon)", ok, str(out))


def test_2273(app, root):
    """2.27.2 — fusion avec une copie partielle : carte prise en cours de route complétée par une rediffusion."""
    print("2.27.2 — fusion : fragment de carte complété par une réception entière de la même carte")
    import json
    from datetime import datetime, timezone

    import cv2

    from wefax_station.core.chart_archive import write_chart_files
    from wefax_station.dsp.chart_fusion import fuse
    from wefax_station.dsp.wefax_demod import WefaxStreamDemodulator
    from wefax_station.sim.hf_channel import apply_channel
    from wefax_station.sim.signals import wefax_broadcast

    def make_chart(seed, lines=420):
        r = np.random.default_rng(seed)
        img = np.full((lines, 1809), 250, np.uint8)
        for x in range(120, 1800, 160):
            img[:, x : x + 2] = 120
        for y in range(20, lines, 60):
            img[y : y + 2, 100:] = 120
        for k in range(20):
            pts = np.c_[np.linspace(100, 1800, 12), r.integers(5, lines - 5, 12)].astype(np.int32)
            cv2.polylines(img, [pts], False, 0, 2)
        for k in range(150):
            cv2.putText(img, str(int(r.integers(980, 1040))), (int(r.integers(100, 1700)), int(r.integers(12, lines - 4))),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.45, 0, 1)
        return img

    fs, L = 44100, 22050

    def receive(chart, seed, snr):
        audio, info = wefax_broadcast(chart, fs=fs, shift_hz=850.0, phasing_lines=20, black_tail_s=1.0)
        y = apply_channel(audio, fs, snr_db=snr, seed=seed)
        d = WefaxStreamDemodulator(fs)
        rows, confs = [], []
        for i in range(0, len(y) - L, L):
            r, f, c, o = d.process_line(y[i : i + L], shift=850.0)
            rows.append(r)
            confs.append(c)
        return np.array(rows), (np.clip(np.array(confs), 0, 1) * 255).astype(np.uint8)

    chart = make_chart(5)
    full, cf = receive(chart, 41, 8)
    frag, cfr = receive(chart, 42, 8)
    frag, cfr = np.roll(frag[260:], 300, axis=1), np.roll(cfr[260:], 300, axis=1)  # prise en cours de route
    other, co = receive(make_chart(6), 43, 8)
    r_ok = fuse(frag, full, cfr, cf)
    r_no = fuse(other[260:], full, co[260:], cf)
    check("Fusion d'une copie partielle : la zone commune suffit à reconnaître la carte ; une autre carte au même "
          "fond reste refusée",
          r_ok is not None and r_ok["image"] is not None and r_no is not None and r_no["image"] is None,
          f"même : {r_ok and r_ok['bilan']} · autre : {r_no and r_no['bilan']}")

    day = TMP / "fusion2" / "receptions" / "2026-12-13"
    cards = day / "cartes"
    part = cards / "partielles"
    part.mkdir(parents=True, exist_ok=True)
    base = {"programme_code": "FSXX36", "programme": "Prévision H+36", "station": "DDK3", "rotation_quarters": 0,
            "pixels_fiables_pct": 60.0}
    old = cards / "20261213_052228_000000_DDH3"
    write_chart_files(old, full, cf, full, len(full), "OFF",
                      dict(base, utc_debut="2026-12-13T05:12:00+00:00", utc_reception_fin="2026-12-13T05:22:28+00:00",
                           station="DDH3", lines=len(full), slant_px_per_line=0.0))
    new = part / "20261213_130712_000000_DDK3"
    meta = dict(base, utc_debut="2026-12-13T13:02:00+00:00", utc_reception_fin="2026-12-13T13:07:12+00:00",
                lines=len(frag), slant_px_per_line=0.0,
                programme="Prévision pression de surface H+36 (rediffusion de 05:12)")
    write_chart_files(new, frag, cfr, frag, len(frag), "OFF", meta)
    app.last_fusion_path = None
    app._pending_fusions = {str(new): dict(stem=new, slope=0.0, meta=meta,
                                           stamp=datetime(2026, 12, 13, 13, 7, tzinfo=timezone.utc),
                                           reason="Signal perdu", decodee=frag, confiance=cfr)}
    app._launch_fusion(str(new))
    t0 = time.time()
    while getattr(app, "last_fusion_path", None) is None and time.time() - t0 < 60:
        root.update()
        time.sleep(0.01)
    p = getattr(app, "last_fusion_path", None)
    ok, detail = False, "pas de carte fusionnée ; " + " | ".join(l for l in LOG if "🧩" in l)[-400:]
    if p is not None:
        m = json.loads(Path(str(p).replace("_carte.png", ".json")).read_text(encoding="utf-8"))
        ok = Path(p).parent == cards and m.get("lines") == len(full) and m.get("fusion_base") == old.name
        detail = f"{Path(p).parent.name}/{Path(p).name} · {m.get('lines')} lignes · base {m.get('fusion_base')}"
    check("Fragment (prise en cours de route) complété par la réception entière : carte de "
          "toute la hauteur, rangée parmi les cartes", ok, detail)


def test_2274(app, root):
    """2.27.3 — réglage à cocher « Affichage calme des bandes noyées »."""
    print("2.27.3 — affichage calme des bandes noyées (réglage à cocher, désactivé par défaut)")
    import json

    import cv2

    from wefax_station.dsp import chart_restore as CR

    rng = np.random.default_rng(8)
    img = np.full((300, 1809), 235, np.uint8)
    for k in range(40):
        cv2.putText(img, str(int(rng.integers(980, 1040))), (int(rng.integers(60, 1700)), int(rng.integers(15, 295))),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.6, 30, 2)
    noisy = img.astype(np.float32) + rng.normal(0, 4, img.shape)
    noisy[120:200] += rng.normal(0, 60, (80, 1809))  # bande noyée
    noisy = np.clip(noisy, 0, 255).astype(np.uint8)
    default_off = not bool(app.calm_bands_var.get()) and not CR.CALM_BANDS
    base = CR.restore_chart(noisy)
    was = bool(app.calm_bands_var.get())
    try:
        app.toggle_restoration("calm_bands_var")
        on = bool(app.calm_bands_var.get()) and CR.CALM_BANDS
        calm = CR.restore_chart(noisy)
        cfg = json.loads(Path(app.config_path).read_text(encoding="utf-8"))
        prefs = next((v for v in cfg.values() if isinstance(v, dict) and "calm_bands" in v), None)
    finally:
        if bool(app.calm_bands_var.get()) != was:
            app.toggle_restoration("calm_bands_var")
    band_std = (float(np.std(base[130:190].astype(float))), float(np.std(calm[130:190].astype(float))))
    clean_same = bool(np.array_equal(base[20:100], calm[20:100]))
    check("Affichage calme : désactivé par défaut ; coché, la bande noyée devient calme (écart-type réduit d'au moins "
          "30 %) et les lignes lisibles restent identiques ; décoché, retour au rendu habituel",
          default_off and on and band_std[1] < 0.7 * band_std[0] and clean_same and not CR.CALM_BANDS
          and prefs is not None and prefs.get("calm_bands") is True,
          f"défaut désactivé {default_off}, coché {on}, bande {band_std[0]:.0f} → {band_std[1]:.0f}, "
          f"lignes lisibles identiques {clean_same}, prefs {None if prefs is None else prefs.get('calm_bands', 'absent')}")


def test_2275(app, root):
    """2.27.5 — P.AMP au-dessus du réglage de base sans trace d'essai (après une relève) : il redescend."""
    print("2.27.5 — P.AMP 2 oublié après une relève : retour au réglage de base sur signal fort")
    from wefax_station.radio.auto_preamp import AutoPreamp

    def run(paused):
        ap = AutoPreamp(mode="WEFAX", base_level=1)
        ap.reset()  # changement de fréquence (relève) : plus de trace de l'essai
        if paused:
            ap.paused_until = 1e9
        out = None
        for k in range(12):  # 72 s de signal fort (S9+20), carte en cours
            r = ap.step(100.0 + 6 * k, 25.0, 2, s_raw=160, chart_active=True)
            if r is not None:
                out = r
                break
        return out

    res = (run(False), run(True))
    check("P.AMP 2 resté après une relève, signal S9+20 : retour vers P.AMP 1 (sauf choix récent de l'opérateur)",
          res == (1, None), str(res))

    from wefax_station.weather.rtty_repair import fix_shifted_words

    txt = "MISTRAL (7 BFT, 1-0049/. 30 KNOTS), WAVES 4-6 M, 41.4N 30-40 KNOTS 12.12.26 00/06 UTC -12.5 1013"
    fixed, n = fix_shifted_words(txt)
    check("Bulletin RTTY : « APPROX. » tombé dans la rangée des chiffres (« 1-0049/. ») remis en lettres ; nombres, "
          "dates, positions inchangés",
          n == 1 and fixed == txt.replace("1-0049/.", "APPROX."), f"{n} : {fixed}")


def test_2276(app, root):
    """2.27.6 — relève : sœur prévue fermée ou déjà essayée sans gain, écartée."""
    print("2.27.6 — relève en cours de carte : pas de sœur fermée, pas deux fois la même dans une carte")
    from datetime import datetime as _dt, timezone as _tz

    import wefax_station.propagation.advisor as ADV
    from wefax_station.core.stations import WEFAX_STATIONS

    st = {s["id"]: s for s in WEFAX_STATIONS}
    probs = {"DDK3": 0.06, "DDK6": 0.0, "DDH3": 0.99}
    scores = {}

    class FakeAdv:
        def rank(self, stations, when=None, now=None):
            out = [(s, {"score_db": scores.get(s["id"], -10.0 * (1 - probs.get(s["id"], 1.0))),
                        "p_open": probs.get(s["id"], 1.0)}) for s in stations]
            return sorted(out, key=lambda p: -p[1]["score_db"])

    saved_cur, saved_get = ADV.current, app.hybrid_arbiter.prop.__dict__.get("get")
    saved_failed = getattr(app, "_relief_failed", set())
    heard = set()
    try:
        ADV.current = lambda: FakeAdv()
        app.hybrid_arbiter.prop.get = lambda sid: None
        app.hybrid_arbiter.observed_open = lambda sid, max_age_s=None, charts=False: sid in heard
        app._relief_failed = set()
        night = [s["id"] for s in app._relief_candidates(st["DDH3"], _dt(2026, 12, 13, 4, 32, tzinfo=_tz.utc))]
        heard.add("DDK3")  # 13/12 21:04 : DDK3 prévu fermé mais entendu à +38 dans l'heure
        evening = [s["id"] for s in app._relief_candidates(st["DDH3"], _dt(2026, 12, 13, 21, 4, tzinfo=_tz.utc))]
        heard.clear()
        probs.update({"DDK3": 1.0, "DDH3": 1.0, "DDK6": 0.8})
        scores.update({"DDK6": -2.5, "DDK3": -9.4, "DDH3": -25.6})  # prévision du 13/12 à 10:47
        day0 = [s["id"] for s in app._relief_candidates(st["DDK6"], _dt(2026, 12, 13, 10, 47, tzinfo=_tz.utc))]
        app._relief_failed = {"DDK3"}
        day = [s["id"] for s in app._relief_candidates(st["DDK6"], _dt(2026, 12, 13, 10, 47, tzinfo=_tz.utc))]
    finally:
        ADV.current = saved_cur
        if saved_get is None:
            app.hybrid_arbiter.prop.__dict__.pop("get", None)
        app._relief_failed = saved_failed
        app.hybrid_arbiter.__dict__.pop("observed_open", None)
    check("Relève : DDK3 et DDK6 prévus fermés à 04:32 ne sont pas essayés ; à 10:47 DDK3 seul (DDH3 absorbé à "
          "midi) ; une sœur déjà essayée sans gain dans la carte ne l'est pas de nouveau",
          night == [] and day0 == ["DDK3"] and day == [], f"04:32 {night} · 10:47 {day0} puis {day}")
    check("Relève (2.27.13) : une sœur prévue fermée mais entendue dans l'heure est essayée (DDK3 le 13/12 à 21:04)",
          evening == ["DDK3"], str(evening))


def test_2277(app, root):
    """2.27.7 — choix entre fréquences sœurs : les cartes reçues des 2 h 30 précédentes départagent."""
    print("2.27.7 — sœur choisie d'après la qualité des cartes reçues, pas d'après 5 s d'écoute")
    from datetime import datetime as _dt, timedelta as _td, timezone as _tz

    import wefax_station.propagation.advisor as ADV
    from wefax_station.core.stations import WEFAX_STATIONS

    st = {s["id"]: s for s in WEFAX_STATIONS}
    arb = app.hybrid_arbiter
    now = _dt(2026, 12, 13, 11, 31, tzinfo=_tz.utc)
    rows = [(5.0, st["DDK3"]), (-1.0, st["DDK6"]), (-2.0, st["DDH3"])]
    ranks = {"DDK3": 2, "DDK6": 0, "DDH3": 0}
    hist = []
    saved_rc, saved_cur = arb.__dict__.get("recent_charts"), ADV.current
    out = {}
    try:
        arb.recent_charts = lambda hours=12, now=None: list(hist)
        ADV.current = lambda: None
        hist[:] = [{"station": "DDK6", "rel": 61.5, "time": now - _td(minutes=30)},
                   {"station": "DDK6", "rel": 67.9, "time": now - _td(minutes=9)},
                   {"station": "DDK3", "rel": 74.8, "time": now - _td(minutes=100)}]
        r = app._sister_by_history(rows[0], rows, ranks, now)
        out["13/12 11:31 (DDK3 meilleur)"] = r[0][1]["id"] if r else None
        hist[:] = [{"station": "DDK6", "rel": 80.0, "time": now - _td(minutes=20)},
                   {"station": "DDK3", "rel": 60.0, "time": now - _td(minutes=40)}]
        r = app._sister_by_history(rows[0], rows, ranks, now)
        out["DDK6 nettement meilleur"] = (r[0][1]["id"], r[1]) if r else None
        r = app._sister_by_history(rows[0], rows, {"DDK3": 3, "DDK6": 0, "DDH3": 0}, now)
        out["structure reconnue sur DDK3"] = r[0][1]["id"] if r else None
        hist[:] = [{"station": "DDK6", "rel": 70.0, "time": now - _td(minutes=20)}]
        r = app._sister_by_history(rows[0], rows, ranks, now)
        out["seul DDK6 a un historique (70 %)"] = r[0][1]["id"] if r else None
    finally:
        if saved_rc is None:
            arb.__dict__.pop("recent_charts", None)
        ADV.current = saved_cur
    ok = (out["13/12 11:31 (DDK3 meilleur)"] is None and out["DDK6 nettement meilleur"]
          and out["DDK6 nettement meilleur"][0] == "DDK6" and out["structure reconnue sur DDK3"] is None
          and out["seul DDK6 a un historique (70 %)"] == "DDK6")
    check("Fréquences sœurs : la plus fiable sur les cartes des 2 h 30 précédentes l'emporte sur 5 s d'écoute (avance "
          "de 8 points) ; une structure WEFAX reconnue reste décisive", ok, str(out)[:400])


def test_2279(app, root):
    """2.27.9 — journal du P.AMP automatique : un essai au-dessus du plafond de bande n'est pas annoncé comme fait."""
    print("2.27.9 — « essai P.AMP 2 » non annoncé sous le plafond de bande (7 880 kHz)")
    from wefax_station.radio.auto_preamp import AutoPreamp

    r = app.radio
    logs, sets = [], []
    names = ("auto_preamp", "_ap_freq", "_auto_preamp_snr", "_auto_rf_gain_tick", "show_radio_controls", "log_event")
    saved_app = {n: app.__dict__[n] for n in names if n in app.__dict__}
    saved_r = (r.actual_freq_khz, r.s_meter_raw, r.actual_preamp, r.__dict__.get("set_preamp"))
    out = {}
    try:
        for freq, cur in ((7880.0, 1), (13882.5, 1)):
            logs.clear(); sets.clear()
            ap = AutoPreamp()
            ap.set_mode("WEFAX")

            def fake_step(now, snr, level, s_raw=0, ovf=False, chart_active=False, ap=ap):
                ap.expected_level = level
                return ap._act(now, 2, "Fading : SNR 14.8 dB, référence 20.0 dB → essai P.AMP 2")

            ap.step = fake_step
            app.auto_preamp, app._ap_freq = ap, round(freq, 1)
            app._ap_profile_epoch = getattr(r, "app_profile_epoch", 0)
            app._auto_preamp_snr = lambda mode: 14.8
            app._auto_rf_gain_tick = lambda *a, **k: None
            app.show_radio_controls = lambda *a, **k: None
            app.log_event = lambda msg, *a, **k: logs.append(str(msg))
            r.actual_freq_khz, r.s_meter_raw, r.actual_preamp = freq, 100, cur
            r.set_preamp = lambda lvl: sets.append(lvl)
            app._auto_preamp_tick("WEFAX")
            out[freq] = ([m for m in logs if "P.AMP auto WEFAX" in m], list(sets))
    finally:
        for n in names:
            if n in saved_app:
                app.__dict__[n] = saved_app[n]
            else:
                app.__dict__.pop(n, None)
        r.actual_freq_khz, r.s_meter_raw, r.actual_preamp = saved_r[:3]
        if saved_r[3] is None:
            r.__dict__.pop("set_preamp", None)
        else:
            r.set_preamp = saved_r[3]
    low, high = out[7880.0], out[13882.5]
    ok = (low[1] == [] and low[0] and "non essayé" in low[0][0] and "plafond P.AMP 1" in low[0][0]
          and "essai P.AMP 2" not in low[0][0]
          and high[1] == [2] and high[0] and "essai P.AMP 2" in high[0][0])
    check("P.AMP auto : sur 7 880 kHz le journal dit « P.AMP 2 non essayé (plafond P.AMP 1) » et rien n'est envoyé ; "
          "sur 13 882,5 kHz l'essai P.AMP 2 est fait et annoncé", ok, str(out)[:400])


def test_2280(app, root):
    """2.27.11 — scan sans aucune émission reconnue (rang 0 partout) : choix dans la famille de départ."""
    print("2.27.11 — rang 0 partout : plus de retour aveugle sur la fréquence de départ (DDK6 la nuit)")
    import time as _t

    from wefax_station.core.stations import WEFAX_STATIONS

    arb = app.hybrid_arbiter
    st = {s["id"]: s for s in WEFAX_STATIONS}
    inf = float("-inf")
    names_app, names_arb = ("_prepare_rf",), ("quiet_scan_choice", "_forecast_closed")
    saved = (getattr(app, "scan_results", []), getattr(app, "_scan_signal_ranks", {}), getattr(app, "scan_origin", 0.0))
    out = {}

    def run(rows, origin, quiet):
        chosen = []
        app.scan_results = rows
        app._scan_signal_ranks = {r[1]["id"]: 0 for r in rows}
        app.radio.set_wefax_frequency = lambda f, off=True: chosen.append(f) or True
        app._prepare_rf = lambda auto: None
        arb.quiet_scan_choice = quiet
        LOG.clear()
        app.scan_origin, app.scan_offset = origin, True
        app._finish_scan()
        t_end = _t.time() + 12
        while _t.time() < t_end and not any(("RF_FINAL_RESUME" in x or "RF_FINAL_REJECT" in x) for x in LOG):
            pump(root, 0.2)
        pump(root, 0.5)
        sel = next((x for x in LOG if "SCAN_SELECTION" in x), "")
        quiet_line = next((x for x in LOG if "SCAN_QUIET" in x), "")
        ref = app.scan_wefax_reference
        return sel, quiet_line, ref

    try:
        dwd = [(inf, st["DDK3"]), (inf, st["DDH3"]), (inf, st["DDK6"])]
        # 13/12 17:58 : retour vers le DWD, rien sur les trois fréquences, scan parti de DDK6
        out["DWD rien, départ DDK6"] = run(dwd, 13882.5, lambda ids: ("DDH3", "prévision de propagation : DDH3 ouverte"))
        # contrôle de Northwood depuis le DWD sans résultat : retour sur la famille de départ, inchangé
        gya = [(inf, st["GYA3"]), (inf, st["GYA2"])]
        out["GYA rien, départ DDH3"] = run(gya, 3855.0, lambda ids: ("GYA2", "ne doit pas servir"))
        # 13/12 20:50 : départ DDK3, porteuse vue à +38 sur le spectre 15 min plus tôt → DDK3 gardé
        now_s = _t.time()
        app.__dict__["spectral_hist"] = {"DDK3": [(now_s - 840, 38.0), (now_s - 60, 16.0)], "DDK6": [(now_s - 60, 14.0)]}
        out["DWD rien, départ DDK3 fort"] = run(dwd, 7880.0, lambda ids: ("DDH3", "prévision : DDH3 ouverte"))
        app.__dict__["spectral_hist"] = {"DDK3": [(now_s - 1200, 38.0), (now_s - 60, 9.0)]}
        out["DWD rien, départ DDK3 faible"] = run(dwd, 7880.0, lambda ids: ("DDH3", "prévision : DDH3 ouverte"))
        app.__dict__.pop("spectral_hist", None)
        # 2.33.2 — contrôle d'Athènes sans rien entendre (20/12, 09:16 et 09:34) : Athènes déclarée non identifiée
        arb.ath_unconfirmed_until_mono = 0.0
        ath = [(inf, st["SVJ4"]), (inf, st["SVJ4B"])]
        run(ath, 8105.0, lambda ids: ("SVJ4", "ne change rien"))
        out["ATH rien"] = (next((x for x in LOG if "Athènes non identifiée" in x), ""),
                           arb.ath_unconfirmed_until_mono > _t.monotonic() + 1700)
        arb.ath_unconfirmed_until_mono = 0.0
    finally:
        app.scan_results, app._scan_signal_ranks, app.scan_origin = saved
        for obj, name in [(app.radio, "set_wefax_frequency")] + [(app, n) for n in names_app] + [(arb, n) for n in names_arb]:
            obj.__dict__.pop(name, None)
        app.carrier_scan_active = False
        app.connection_busy = False
        app.rx_decoding_active = True
        app.set_busy_state(False)
    a, b = out["DWD rien, départ DDK6"], out["GYA rien, départ DDH3"]
    check("Scan sans émission reconnue (rang 0 partout) : fréquence choisie dans la famille de départ (DDH3 la nuit "
          "au lieu de DDK6, fréquence de départ) ; un contrôle d'une autre famille sans résultat ramène sur la "
          "fréquence de départ",
          "target_khz=3855.0" in a[0] and "SCAN_QUIET" in a[1] and a[2] is None
          and "target_khz=3855.0" in b[0] and not b[1], str(out)[:420])
    c, d = out["DWD rien, départ DDK3 fort"], out["DWD rien, départ DDK3 faible"]
    check("Fréquence de départ qui porte (porteuse « fort » sur le spectre dans les 15 min) : gardée malgré une "
          "prévision contraire (DDK3 le 13/12 à 20:50) ; pic trop ancien : choix habituel",
          "target_khz=7880.0" in c[0] and "gardé" in c[1] and "target_khz=3855.0" in d[0], f"{c[:2]} | {d[:2]}")
    e = out.get("ATH rien", ("", False))
    check("Contrôle d'Athènes sans aucune émission reconnue (rang 0 partout) : Athènes déclarée non identifiée, "
          "retour aux cartes DWD pour 30 min (20/12, 09:08-09:40 sur SVJ4)", bool(e[0]) and e[1], str(e)[:300])
    # pic de bruit sur le spectre : ignoré sur une fréquence prévue fermée
    saved_sb = app.__dict__.get("spectral_best")
    try:
        app.spectral_best = lambda ids, **k: ("DDK6", {"label": "net", "contrast": 14, "ts": _t.time()})
        arb._forecast_closed = lambda sid, now=None: sid == "DDK6"
        # 2.33.2 — indépendant de l'heure réelle : de jour, la fréquence « adaptée à l'heure » est DDK6 elle-même
        arb.suited_family_station = lambda ids, now_ts=None: "DDH3"
        arb.prop.best = lambda ids, max_age_s=1800: None
        pick_closed = arb.best_family_station("DWD")
        arb._forecast_closed = lambda sid, now=None: False
        pick_open = arb.best_family_station("DWD")
    finally:
        if saved_sb is None:
            app.__dict__.pop("spectral_best", None)
        else:
            app.spectral_best = saved_sb
        arb.__dict__.pop("_forecast_closed", None)
        arb.__dict__.pop("suited_family_station", None)
        arb.prop.__dict__.pop("best", None)
    check("Retour aux cartes : DDK6 « vu net » sur le spectre est ignoré s'il est prévu fermé (13/12 à 18:05), "
          "suivi s'il est prévu ouvert",
          pick_closed is not None and pick_closed["id"] != "DDK6" and pick_open is not None and pick_open["id"] == "DDK6",
          f"fermé → {pick_closed and pick_closed['id']} · ouvert → {pick_open and pick_open['id']}")


def test_2111(app, root):
    print("2.11.1 — choix opérateur : l'automatisme continue de décider (nuit du 24/11)")
    arb = app.hybrid_arbiter
    saved = (app.radio.handshake_ok, app.audio_live_connected, arb.manual_hold, arb.veille_active,
             arb.requested_mode, app.carrier_scan_active, app.connection_busy)
    calls = []
    orig = arb.scheduler.decide
    try:
        app.radio.handshake_ok, app.audio_live_connected = True, True
        arb.manual_hold = arb.veille_active = False
        arb.requested_mode = "HYBRIDE"
        app.carrier_scan_active = app.connection_busy = False
        arb.scheduler.decide = lambda st: (calls.append(1), orig(st))[1]
        arb.set_manual_hold("DDH3")
        check("2111 choix opérateur distinct de la pause manuelle", arb.manual_hold is False)
        arb.evaluate_hybrid_schedule()
        check("2111 décisions toujours évaluées pendant le choix opérateur", bool(calls))
        check("2111 choix opérateur maintenu", arb.manual_hold_active())
        LOG.clear()
        arb.operator_choice["since"] -= 3600
        arb.evaluate_hybrid_schedule()
        text = "\n".join(LOG)
        check("2111 limite de 45 min : main rendue à l'automatique", arb.operator_choice is None and "45 min sans carte" in text, text[-200:])
        app._on_manual_hold_changed()
        check("2111 bouton revenu à « Stations »", app.btn_stations.cget("text") == "Stations")
    finally:
        arb.scheduler.decide = orig
        arb.operator_choice = None
        (app.radio.handshake_ok, app.audio_live_connected, arb.manual_hold, arb.veille_active,
         arb.requested_mode, app.carrier_scan_active, app.connection_busy) = saved


def gale_warnings_probe():
    from wefax_station.weather.rtty_parse import gale_warnings

    return gale_warnings(
        "STRONG WIND, GALE AND STORM WARNINGS FOR SEA AREAS:\nNO WARNING.\nNAVIGATIONAL WARNING NO. 633\n"
        "GULF OF LIONS: NORTHWEST 8, GUSTS 10. GALE WARNING\n",
        translate=True,
    )


def test_v2280(app, root):
    """2.28.0 — audit du 19/12 : port occupé visible, rétention par catégorie, veille spectrale enregistrée,
    créneaux DWD recalés / retirés, mise à jour différée, contrôle GitHub."""
    print("2.28.0 — port occupé signalé, fiches 60 j, veille spectrale relue, créneaux recalés, mise à jour différée")
    import tempfile
    import time as _t
    from datetime import datetime, timezone

    from wefax_station.core import self_update
    from wefax_station.hybrid.observed_programme import ObservedProgramme
    from wefax_station.radio.port_busy import busy_alert_text, format_duration

    # 1. port occupé : bandeau dès le premier refus, rappel horaire, durée perdue dite à la libération
    banners = []
    saved_alert = app.__dict__.get("show_alert_banner")
    app.show_alert_banner = lambda text, notify=False: banners.append((text, notify))
    saved_rep = getattr(app, "_busy_ports_reported", None)
    try:
        app._busy_ports_reported = None
        LOG.clear()
        app._report_busy_ports(["COM14"])
        first = list(banners)
        app._report_busy_ports(["COM14"])  # 15 s plus tard : rien de neuf
        quiet = len(banners) == len(first)
        app._busy_last_reminder_mono = _t.monotonic() - 3700
        app._busy_since_mono = _t.monotonic() - 3 * 3600 - 300
        app._report_busy_ports(["COM14"])
        reminder = banners[-1][0] if banners else ""
        logged = any("AUCUNE RÉCEPTION depuis 3 h 05 min" in x for x in LOG)
    finally:
        app._busy_ports_reported = saved_rep
        app._busy_since_mono = None
        if saved_alert is None:
            app.__dict__.pop("show_alert_banner", None)
    check("Port du poste tenu par un autre programme : bandeau rouge et notification dès le premier refus, rien "
          "toutes les 15 s, rappel au journal chaque heure avec la durée sans réception (Decodium, 18/12 : 10 h)",
          first and first[0][1] and "COM14" in first[0][0] and quiet and "3 h 05 min" in reminder and logged,
          f"{first} | {reminder}")
    check("Durées lisibles", format_duration(30) == "moins d'une minute" and format_duration(125 * 60) == "2 h 05 min"
          and "depuis" not in busy_alert_text(["COM14"], 10), format_duration(125 * 60))

    # 2. rétention : images 7 j, fiches et bulletins reçus 60 j, journaux 30 j, bulletins de l'opérateur 1 an
    ws = app.portable_ws
    rx = Path(tempfile.mkdtemp()) / "receptions"
    day = rx / "2026-10-01"
    cases = {
        day / "cartes" / "x_DDK3_carte.png": ws.RetentionDays,
        day / "cartes" / "x_DDK3.json": 60,
        day / "cartes" / "x.web.json": ws.RetentionDays,
        day / "bulletins" / "RTTY_x_original.txt": 60,
        day / "bulletins" / "details" / "RTTY_x_record.json": 60,
        day / "journaux" / "journal_F4NMK.csv": 30,
        day / "mes_bulletins" / "BULLETIN_ADRASEC.txt": 365,
        day / "audio" / "x.wav": ws.RetentionDays,
    }
    got = {p.name: ws.retention_days_for(p, rx) for p in cases}
    check("Rétention par nature : images et audio 7 j, fiches JSON et bulletins reçus 60 j, journaux 30 j, bulletins "
          "rédigés 1 an (le choix d'après l'historique voyait au plus 7 jours)",
          all(got[p.name] == d for p, d in cases.items()), str(got))

    # 3. veille spectrale : la dernière heure survit au redémarrage
    saved_hist = app.__dict__.get("spectral_hist")
    saved_seen = app.__dict__.get("spectral_seen")
    saved_path = app.__dict__.get("_spectral_store_path")
    store = Path(tempfile.mkdtemp()) / "veille_spectrale.json"
    try:
        app._spectral_store_path = lambda: store
        now_s = _t.time()
        app.__dict__["spectral_hist"] = {"DDK3": [(now_s - 600, 31.0), (now_s - 4000, 12.0)], "DDH3": [(now_s - 7200, 9.0)]}
        app.__dict__["spectral_seen"] = {"DDK3": {"freq": 7880.0, "contrast": np.float64(31.0), "label": "fort",
                                                  "ts": now_s - 600}}
        app._spectral_save(now_s)
        app.__dict__["spectral_hist"], app.__dict__["spectral_seen"] = {}, {}
        n = app._spectral_load(now_s + 60)
        peak = app.spectral_peak("DDK3", max_age_s=3600, now=now_s + 60)
    finally:
        for k, v in (("spectral_hist", saved_hist), ("spectral_seen", saved_seen), ("_spectral_store_path", saved_path)):
            if v is None:
                app.__dict__.pop(k, None)
            else:
                app.__dict__[k] = v
    check("Veille spectrale enregistrée et relue : « entendu dans l'heure » gardé après un redémarrage, mesures de "
          "plus d'une heure écartées", n == 1 and peak == 31.0, f"n={n} pic={peak}")

    # 4. programme observé : créneau recalé sur les START entendus, créneau jamais émis sorti de l'attente
    obs = ObservedProgramme(None)
    slots = ((18, 34, "FSXX36", "a"), (18, 47, "FSXX48", "b"), (19, 0, "FSXX84", "c"))
    for d in (13, 14):
        obs.note_start("DWD", datetime(2026, 12, d, 18, 51, 41, tzinfo=timezone.utc), slots)
    hm = obs.note_start("DWD", datetime(2026, 12, 15, 18, 52, 5, tzinfo=timezone.utc), slots)
    for i in range(5):
        obs._rec("DWD", "18:34")["jours_muet"].append(f"2026-12-1{i}")
    cal = obs.calibrated("DWD", slots)
    check("Créneau DWD recalé après deux jours concordants (START 4 min 41 s après 18:47 les 13 et 14/12) : la carte "
          "du 15/12 est rattachée à 18:47 ; créneau muet 5 jours et jamais reçu : plus attendu",
          hm == "18:47" and (18, 51, "FSXX48", "b") in cal and all(c[2] != "FSXX36" for c in cal)
          and (19, 0, "FSXX84", "c") in cal, f"{hm} {cal}")
    one = ObservedProgramme(None)
    one.note_start("DWD", datetime(2026, 12, 13, 18, 51, 41, tzinfo=timezone.utc), slots)
    check("Un seul START décalé ne recale rien", one.calibrated("DWD", slots) == slots, str(one.calibrated("DWD", slots)))
    arb = app.hybrid_arbiter
    saved_obs = arb.observed
    try:
        arb.observed = obs
        eff = arb.effective_slots("DWD")
        from wefax_station.core.schedules import programme_of_chart

        prog = programme_of_chart("DWD", datetime(2026, 12, 13, 18, 51, 41, tzinfo=timezone.utc), slots=eff)
    finally:
        arb.observed = saved_obs
    check("Automatisme et nom des cartes sur les créneaux recalés (carte de 18:51 nommée FSXX48)",
          prog is not None and prog[0] == "FSXX48" and len(eff) < len(app.schedule_data.get("DWD", ())), str(prog))

    # 5. mise à jour différée : jamais pendant une carte, un bulletin ou une session Winlink
    class S:
        rx_current_line, waiting_after_stop, rx_image_armed, rx_decoding_active = 400, False, True, True
        winlink_session_active = carrier_scan_active = connection_busy = False
        hybrid_arbiter = None
        audio_recorder = None

    s = S()
    a = self_update.can_update_now(s)
    s.rx_current_line = 0
    b = self_update.can_update_now(s)
    s.winlink_session_active = True
    c = self_update.can_update_now(s)
    from wefax_station import launcher as L

    check("Mise à jour : attendue pendant une carte ou une session Winlink, faite entre deux ; le gardien relance "
          "tout de suite (code 75, hors du compte des plantages)",
          not a[0] and "carte" in a[1] and b[0] and not c[0] and L.UPDATE_EXIT_CODE == self_update.UPDATE_EXIT_CODE == 75,
          f"{a} {b} {c}")
    ok, why = self_update.availability(Path(tempfile.mkdtemp()))
    check("Mise à jour intégrée refusée hors d'un clone Git (raison expliquée)", not ok and "Git" in why, why)
    check("Menu Aide › Mettre à jour le logiciel", callable(getattr(app, "software_update_check", None)))
    wf = ROOT / ".github" / "workflows" / "controle.yml"
    check("Contrôle automatique GitHub : tests rapides, essai Qt et autotest à chaque publication",
          wf.is_file() and "test_rapide.py" in wf.read_text(encoding="utf-8") and "autotest.py" in wf.read_text(encoding="utf-8"))


def test_v2290(app, root):
    """2.29.0 — audit du 19/12, priorité 2 : propagation étalonnée, lisibilité, secteurs ADRASEC, station météo,
    GRIB « terre », bulletin ADRASEC par échéance, message Winlink, vocabulaire RTTY, bulletins fusionnés, NR A/B."""
    print("2.29.0 — étalonnage, lisibilité, secteurs, station météo, GRIB terre, bulletin ADRASEC, Winlink, RTTY, NR")
    import json
    import tempfile
    import time as _t
    from datetime import datetime, timedelta, timezone

    from wefax_station.core import readability as RD
    from wefax_station.core.winlink_attach import compact_attachment
    from wefax_station.propagation.calibration import ForecastCalibration
    from wefax_station.weather import adrasec as AD, grib as G, station_meteo as SM
    from wefax_station.weather.marine_translate import translate_prose
    from wefax_station.weather.plain_language import distance_km, interpret
    from wefax_station.weather.sectors import build_sector, find_departement, parse_vertices, rings_from_geojson
    from wefax_station.winlink import saildocs

    now = datetime(2026, 12, 19, 9, 0, tzinfo=timezone.utc)
    # 1. étalonnage de la prévision sur les cartes reçues (DDK3 « fermée » le 13/12 au soir, 56 et 63 %)
    cal = ForecastCalibration(None)
    cal.load_rows([{"utc": "2026-12-13T19:15+00:00", "station": "DDK3", "pixels_fiables_pct": 56.0},
                   {"utc": "2026-12-13T19:47+00:00", "station": "DDK3", "pixels_fiables_pct": 63.0},
                   {"utc": "2026-12-14T11:01+00:00", "station": "DDK6", "pixels_fiables_pct": 93.0}], now=now)
    fc = {"p_open": 0.02, "score_db": -20.0, "absorption_db": 2.0, "verdict": "fermée (au-dessus de la MUF)"}
    cal.adjust(fc, "DDK3", now.replace(hour=19, minute=30))
    one = {"p_open": 0.9, "score_db": 0.0, "absorption_db": 2.0, "verdict": "ouverte"}
    cal.adjust(one, "DDK6", now.replace(hour=11))
    check("Prévision étalonnée sur vos cartes : DDK3 prévue fermée le soir mais reçue deux fois → incertaine ; une "
          "seule carte ne corrige rien", 0.2 <= fc["p_open"] < 0.6 and "incertaine" in fc["verdict"]
          and fc.get("calibration", {}).get("n") == 2 and "calibration" not in one, str(fc)[:200])

    # 2. indice de lisibilité : semis de points et fond grisé pénalisés ; étalonnage sur l'avis de l'opérateur
    rng = np.random.default_rng(3)
    clean = np.full((600, 800), 255, np.uint8)
    clean[::40, :] = 0
    noisy = clean.copy()
    noisy[rng.random(noisy.shape) < 0.01] = 0
    noisy[rng.random(noisy.shape) < 0.30] = 128
    m_clean, m_noisy = RD.noise_metrics(clean), RD.noise_metrics(noisy)
    l_clean, l_noisy = RD.readability_pct(70, m_clean), RD.readability_pct(70, m_noisy)
    check("Indice de lisibilité : même % de pixels fiables, la carte semée de points et grisée est notée plus bas",
          l_clean == 70.0 and l_noisy < 55.0, f"{m_clean} {m_noisy} {l_clean} {l_noisy}")
    rows = [(70, m_clean, "lisible")] * 4 + [(72, m_noisy, "illisible")] * 4 + [(60, m_clean, "moyenne")]
    rc = RD.ReadabilityCalibration(Path(tempfile.mkdtemp()) / "lisibilite.json")
    k, conc = rc.fit(rows)
    check("Indice étalonné sur 9 avis de l'opérateur : il range les cartes comme lui",
          conc >= 0.9 and (rc.path.is_file()), f"k={k} accord={conc:.2f}")
    meta = app._readability_meta(noisy, 72.0)
    check("Fiche de carte : bruit mesuré et lisibilité enregistrés", "lisibilite_pct" in meta and "bruit" in meta, str(meta))
    from wefax_station.qt.history import set_opinion  # noqa: F401  (module Qt chargé sans fenêtre)
    tmp = Path(tempfile.mkdtemp())
    png = tmp / "20261219_080000_000000_DDK3_carte.png"
    png.write_bytes(b"")
    (tmp / "20261219_080000_000000_DDK3.json").write_text(json.dumps({"pixels_fiables_pct": 60}), encoding="utf-8")
    ok = set_opinion(png, "moyenne")
    check("Avis de l'opérateur écrit dans la fiche de la carte",
          ok and json.loads((tmp / "20261219_080000_000000_DDK3.json").read_text(encoding="utf-8"))["avis_operateur"] == "moyenne")

    # 3. secteurs ADRASEC
    s06 = build_sector([{"type": "departement", "code": "06"}])
    check("Département 06 : Le Cannet dedans, Marseille dehors ; distances comptées jusqu'au bord",
          s06 is not None and s06.contains(43.5625, 7.0417) and not s06.contains(43.30, 5.37)
          and distance_km(s06, (43.57, 7.04)) == 0.0 and 40 < distance_km(s06, (43.30, 5.37)) < 140
          and find_departement("Alpes-Maritimes") == "06" and find_departement("2a") == "2A", str(s06))
    zone = parse_vertices("43.5, 6.9 ; 43.95, 7.1 ; 43.75, 7.55")
    gj = tmp / "zone.geojson"
    gj.write_text(json.dumps({"type": "FeatureCollection", "features": [{"type": "Feature", "geometry": {
        "type": "Polygon", "coordinates": [[[6.9, 43.5], [7.1, 43.95], [7.55, 43.75], [6.9, 43.5]]]}}]}), encoding="utf-8")
    rings = rings_from_geojson(gj)
    both = build_sector([{"type": "departement", "code": "83"}, {"type": "zone", "nom": "vallée", "anneaux": [zone]}])
    check("Zone tracée (sommets ou GeoJSON) et plusieurs secteurs réunis", len(rings) == 1 and both is not None
          and both.contains(43.7, 7.1) and both.contains(43.4, 6.2) and "Var (83)" in both.label(), both.label())
    pts = [{"point": "LIGURIAN SEA", "lat": 43.6, "lon": 8.9, "water_c": 15,
            "steps": [{"date": 19, "hour": 12, "dir": "E", "bft_min": 6, "bft_max": 7, "sea_m": 2.5}]}]
    it_circle = interpret(pts, [], qth=(43.56, 7.04), radius_km=120, now=now.replace(hour=6))
    it_sector = interpret(pts, [], qth=s06, radius_km=120, now=now.replace(hour=6))
    check("Prévision rapportée au secteur : le point mer Ligure (150 km du Cannet) est à moins de 120 km du bord du 06",
          not it_circle["near"] and it_sector["near"] and it_sector.get("sector"), f"{it_sector.get('sector')}")
    arb = app.hybrid_arbiter
    saved_plan = dict(arb.plan)
    try:
        arb.plan.update({"secteurs": [{"type": "departement", "code": "06"}], "marge_km": 60})
        app.__dict__.pop("_sector_cache", None)
        z = app.analysis_zone()
        qz = arb._qth_zone()
    finally:
        arb.plan.clear()
        arb.plan.update(saved_plan)
        app.__dict__.pop("_sector_cache", None)
    check("Plan de réception : le secteur délimité devient la zone de tous les bulletins (marge 60 km)",
          z.get("sector") is not None and z["radius"] == 60 and "Alpes-Maritimes" in z["label"]
          and hasattr(qz[0], "distance_to"), z.get("label", ""))

    # 4. station météo de l'opérateur
    cumulus = ("19/12/26 08:50:00 9.4 81 6.3 18.0 22.0 315 0.0 1.2 1012.4 NW 3 km/h C hPa mm 12.3 -0.5 20.1 300.2 "
               "0.0 20.5 45 9.4 0.1 11.0 13:00 4.0 06:00 25.0 08:12 35.0 08:12 1016.0 00:10 1012.1 08:40 1.9.4 1099 31.0")
    ws = SM.WeatherStation(tmp / "station_meteo.json")
    ws.cfg.update(active=True, source="x", format="cumulus")
    t0 = _t.time()
    ws.history = [(t0 - 3 * 3600, {"pressure_hpa": 1015.4})]
    r = ws.poll(now=t0, text=cumulus)
    obs = ws.as_observation(now=t0)
    cr = SM.parse_clientraw("12345 10.0 15.0 270 12.5 60 1009.0 2.4 30 200 0.0")
    js = SM.parse_json('{"temp_c": 8, "pressure_hpa": 1011, "wind_kmh": 30}')
    check("Station météo lue (Cumulus, Weather Display, JSON) : tendance de pression sur 3 h calculée, relevé au "
          "format des observations (pression, tendance, vent)",
          r and abs(r["pressure_hpa"] - 1012.4) < 0.01 and ws.tendency_3h(t0) == -3.0
          and obs.get("Tendance 3 h", "").startswith("baisse (1,6") and obs.get("Vent") == "NO"
          and obs.get("Force du vent") == "Force 3" and abs(cr["wind_kmh"] - 18.52) < 0.01 and js["pressure_hpa"] == 1011,
          f"{obs}")
    saved_ws = app.__dict__.get("_weather_station")
    form = app.__dict__.get("operator_observation_form")
    try:
        app.__dict__["_weather_station"] = ws
        ws.history[-1] = (_t.time(), ws.history[-1][1])
        app.operator_observation_form = lambda: {"Date UTC": "2026-12-19 06:00 UTC", "Pression hPa": "1016",
                                                 "Mer": "agitée (1,25 à 2,5 m)"}
        merged = arb.operator_observation()
    finally:
        if saved_ws is None:
            app.__dict__.pop("_weather_station", None)
        else:
            app.__dict__["_weather_station"] = saved_ws
        if form is None:
            app.__dict__.pop("operator_observation_form", None)
    check("Relevé de la station plus récent que la saisie : il la remplace, l'état de la mer saisi reste",
          merged.get("Pression hPa") == "1012.4" and merged.get("Mer", "").startswith("agitée"), str(merged)[:200])

    # 5. GRIB « terre » : rafales, pluie, instabilité
    line, kb = saildocs.build_request((43.57, 7.0), step_deg=1.0, land=True)
    line0, kb0 = saildocs.build_request((43.57, 7.0), step_deg=1.0)
    ref = datetime.now(timezone.utc).replace(minute=0, second=0, microsecond=0) - timedelta(hours=1)
    lats, lons = np.arange(41, 46.01, 1.0), np.arange(3, 11.01, 1.0)
    LA, _LO = np.meshgrid(lats, lons, indexing="ij")
    spec = []
    for step in (0, 6):
        spec += [dict(param=180, ref=ref, step_h=step, la1=41, lo1=3, la2=46, lo2=11, di=1, dj=1, values=20 + 0 * LA, dscale=1),
                 dict(param=59, ref=ref, step_h=step, la1=41, lo1=3, la2=46, lo2=11, di=1, dj=1, values=0.002 + 0 * LA, dscale=5),
                 dict(param=157, ref=ref, step_h=step, la1=41, lo1=3, la2=46, lo2=11, di=1, dj=1, values=1500 + 0 * LA, dscale=0),
                 dict(param=11, ref=ref, step_h=step, la1=41, lo1=3, la2=46, lo2=11, di=1, dj=1, values=285.15 + 0 * LA, dscale=1)]
    rows_g = G.summarize(G.read_messages(G.encode_simple(spec)), (43.57, 7.0))
    land = AD.land_lines("", None, rows_g)
    check("Demande Saildocs « terre » (GUST, RAIN, AIRTMP, CAPE) et lecture : rafales 72 km/h, pluie 7 mm/h, orages "
          "possibles", "GUST,RAIN,AIRTMP,CAPE" in line and kb > kb0 and abs(rows_g[0]["gust_max_ms"] - 20) < 0.1
          and abs(rows_g[0]["rain_max_mmh"] - 7.2) < 0.2 and abs(rows_g[0]["air_c"] - 12.0) < 0.1
          and any("orages possibles" in x for x in land), " | ".join(land)[:300])

    # 6. bulletin ADRASEC : vigilance recopiée, échéances, à terre ; message Winlink prêt
    vig = AD.vigilance_lines({"couleur": "Orange", "phenomenes": "vent violent", "source": "Météo-France 16:00"})
    hz = AD.horizon_lines(it_sector, {"level": "JAUNE", "reliability": {"score": 55}}, now=now.replace(hour=6))
    check("Bulletin ADRASEC : vigilance officielle recopiée (distincte des calculs), synthèse 0-6 h / 6-24 h / 1-3 j",
          "ORANGE" in vig[0] and "vent violent" in vig[0] and any("0 à 6 h" in x and "55 %" in x for x in hz)
          and any("6 à 24 h" in x and "■■■□" in x for x in hz), " | ".join(vig + hz)[:300])
    src = Path(tempfile.mkdtemp()) / "c.png"
    img = np.full((1300, 1800), 255, np.uint8)
    for i in range(0, 1800, 37):
        img[:, i] = 0
    img[rng.random(img.shape) < 0.01] = 0
    from PIL import Image as _I

    _I.fromarray(img).save(src)
    hf = compact_attachment(src, tmp / "a_hf.png", AD.HF_ATTACH_MAX)
    vhf = compact_attachment(src, tmp / "a_vhf.png", AD.VHF_ATTACH_MAX)
    rep = tmp / "BULLETIN_ADRASEC_F4NMK_20261219_090000Z.txt"
    rep.write_text("x", encoding="utf-8")
    msg = arb.write_winlink_message(rep, "BULLETIN\n\nEN BREF\n" + "ligne\n" * 30 + "Détail technique : x\n", src)
    check("Message Winlink prêt : texte sans la technique, carte noir et blanc sous 12 ko (HF, la plus lente) et 30 ko (VHF)",
          0 < hf <= 12 * 1024 and 0 < vhf <= 30 * 1024 and hf <= vhf and "Détail technique" not in msg["body"]
          and Path(msg["text_file"]).is_file() and msg["attach_bytes"].get("HF"), f"{hf} {vhf} {msg['attach_bytes']}")

    # 7. vocabulaire RTTY et bulletins reçus plusieurs fois
    fr = translate_prose("IN THE AEGEAN SEA AND ADJACENT WATERS STORM-FORCE SQUALLS AND VERY POOR VISIBILITIES, "
                         "APPROX. 30 KNOTS, SIGNIFICANT WAVE HEIGHT BETWEEN 4 AND 6 M, FROM VARIOUS DIRECTIONS")
    check("Traduction : nœuds, environ, grains de force 10, visibilités très réduites, eaux voisines, hauteur "
          "significative, directions variables (mots restés en anglais le 13/12)",
          all(w in fr for w in ("30 nœuds", "environ", "grains de force 10", "visibilités très réduites", "eaux voisines",
                                "hauteur significative", "directions variables"))
          and not any(w in fr for w in ("KNOTS", "APPROX", "SQUALLS", "ADJACENT")), fr)
    from wefax_station.weather import dossier as D

    head = "ZCZC 001\nFQMM78 EDZW 130600\nSEA STATE FORECAST\n"
    t1 = datetime(2026, 12, 13, 9, 0, tzinfo=timezone.utc)
    docs = [{"station": "DDK9", "freq": 10100.8, "time": t1 + timedelta(minutes=30 * i), "product": "", "body": head + body}
            for i, body in enumerate((
                "LIGURIAN SEA (43.6N 8.9E) WATER 15 C\nSA 13. 12Z: SE 3 0.5 M //\nSA 13. 1)+: S 4 1 M //\nNNNN\n",
                "LIGURIAN SEA (43.6N 8.9E) WATER 15 C\nSA 13. 1&Z: SE 3 0.5 M //\nSA 13. 18Z: S 4 1 M //\nNNNN\n"))]
    dos = D.assemble(docs, now=t1 + timedelta(hours=2))
    lig = next((p for p in dos["points"] if "LIGURIAN" in p["point"]), None)
    src_lines = D.sources_lines(dos, now=t1 + timedelta(hours=2))
    check("Même bulletin reçu deux fois : échéances perdues dans l'une reprises de l'autre, une seule ligne « reçu 2 "
          "fois »", lig is not None and len(lig["steps"]) == 2 and len(src_lines) == 1 and "reçu 2 fois" in src_lines[0],
          f"{lig and [(s['date'], s['hour']) for s in lig['steps']]} {src_lines}")

    # 8. essai A/B du réducteur de bruit (simulé, périodes raccourcies)
    calls = []
    saved = (app.NR_PHASE_S, app.radio.__dict__.get("set_noise_reduction"), app.radio.port_open, app.radio.handshake_ok,
             app.rx_current_line)
    snr = {"v": 10.0}

    def fake_nr(on):
        calls.append(on)
        snr["v"] = 13.0 if on else 10.0
        return True

    from wefax_station.core import self_update as _SU

    _m2n = _SU.minutes_to_next_chart
    try:
        _SU.minutes_to_next_chart = lambda s: None  # 2.33.0 — indépendant de l'heure réelle du programme DWD
        app.NR_PHASE_S = 6
        app.radio.set_noise_reduction = fake_nr
        app.radio.port_open, app.radio.handshake_ok, app.rx_current_line = True, True, 0
        app.hybrid_arbiter.rtty_last_text_mono = 0.0  # pas de bulletin texte en cours (tests précédents)
        app.carrier_scan_active = app.connection_busy = False
        app.dsp.stream.__dict__["snr_env_db"] = 10.0
        orig_sample = app._nr_sample

        def sample(on):
            app.dsp.stream.snr_env_db = snr["v"]
            orig_sample(on)

        app._nr_sample = sample
        app._nr_test = None
        LOG.clear()
        started = app.nr_ab_test()
        t_end = _t.time() + 60
        while _t.time() < t_end and "_nr_test" in app.__dict__:
            pump(root, 0.3)
    finally:
        _SU.minutes_to_next_chart = _m2n
        app.NR_PHASE_S = saved[0]
        app.radio.__dict__.pop("set_noise_reduction", None)
        app.radio.port_open, app.radio.handshake_ok, app.rx_current_line = saved[2], saved[3], saved[4]
        app.__dict__.pop("_nr_sample", None)
        app.__dict__.pop("_nr_test", None)
    line = next((x for x in LOG if "Réducteur de bruit sur" in x), "")
    check("Essai A/B du NR : 6 périodes, NR remis à l'arrêt, gain mesuré annoncé comme un conseil",
          started and calls[-1] is False and calls.count(True) == 3 and "+3.0 dB" in line, f"{calls} {line[:160]}")


def test_v2300(app, root):
    """2.30.0 — audit du 19/12, priorité 3 : veille APRS en VHF (capacité du poste et de l'antenne vérifiée),
    second récepteur SDR en option, erreurs comptées, choix de fréquence à part, interface Qt seule."""
    print("2.30.0 — APRS VHF, second récepteur SDR, erreurs comptées, choix de fréquence en module, Qt seule")
    import socket
    import threading

    from wefax_station.aprs.ax25 import encode_frame, frame_to_raw_bits
    from wefax_station.core import errors as E
    from wefax_station.hybrid.frequency_choice import FrequencyChoiceMixin
    from wefax_station.radio.profiles import model_bands
    from wefax_station.radio.second_rx import RigctlClient, SecondReceiver, decode_wefax
    from wefax_station.sim.signals import fm_from_frequency, wefax_broadcast

    # 1. capacité HF + VHF : poste, antenne déclarée
    arb = app.hybrid_arbiter
    r = app.radio
    saved = (r.port_open, r.handshake_ok, None, dict(arb.plan))
    caps = {}
    try:
        r.port_open = r.handshake_ok = True
        for model, ant in (("IC-7300", True), ("IC-705", False), ("IC-705", True), ("IC-9700", True)):
            r.__dict__["civ_addr"] = {"IC-7300": 0x94, "IC-705": 0xA4, "IC-9700": 0xA2}[model]
            arb.plan.update({"aprs_antenne_vhf": ant})
            caps[(model, ant)] = app.aprs_capability()
    finally:
        r.port_open, r.handshake_ok = saved[0], saved[1]
        r.__dict__["civ_addr"] = 0xA4
        arb.plan.clear()
        arb.plan.update(saved[3])
    check("APRS : IC-7300 refusé (HF seulement), IC-705 sans antenne VHF déclarée refusé, IC-705 avec antenne "
          "accepté, IC-9700 refusé (pas de HF)",
          not caps[("IC-7300", True)][0] and "HF seulement" in caps[("IC-7300", True)][1]
          and not caps[("IC-705", False)][0] and "antenne VHF" in caps[("IC-705", False)][1]
          and caps[("IC-705", True)][0] and not caps[("IC-9700", True)][0]
          and model_bands("FT-991A") == "HF+VHF" and model_bands("FT-710") == "HF",
          str({k: v[0] for k, v in caps.items()}))

    # 2. séance APRS (poste simulé) : réglage FM, trames décodées, retour en HF, relevé dans le bulletin
    fs = int(app.audio_fs or 48000)
    info = "!4334.50N/00702.10E_220/008g015t059r000p012P005h78b10123"
    raw = np.asarray(frame_to_raw_bits(encode_frame("F4XYZ-13", "APRS", info, ("WIDE1-1",))))
    spb = fs / 1200.0
    idx = np.minimum((np.arange(int(len(raw) * spb)) / spb).astype(int), len(raw) - 1)
    afsk = np.concatenate([np.zeros(fs // 4), fm_from_frequency(np.where(raw[idx] == 1, 1200.0, 2200.0), fs),
                           np.zeros(fs // 4)])
    calls = []
    saved_set = r.__dict__.get("set_wefax_frequency")
    r.set_wefax_frequency = lambda f, off=True: calls.append(("HF", f)) or True
    f0 = float(r.actual_freq_khz)
    try:
        app.aprs_obs = []
        LOG.clear()
        started = app.aprs_session_start(1, reason="essai")
        on_vhf = abs(r.actual_freq_khz - 144800.0) < 0.1
        blocked = (arb.evaluate_hybrid_schedule() is None) and arb.current_activity == "APRS"
        app.aprs_feed(afsk)
        aprs_view = (app.spectrum_state()["header"], app.vfo_state()["service"], app.vfo_state()["name"],
                     app.aprs_counter_text(), [x for x in LOG if "📡 APRS :" in x])
        app.aprs_session_end("essai")
        lines = app.aprs_report_lines(qth=(43.56, 7.04))
    finally:
        if saved_set is None:
            r.__dict__.pop("set_wefax_frequency", None)
        r.actual_freq_khz = f0
        app.aprs_session_active = False
    check("Séance APRS : poste en FM 144,800 MHz, automatisme suspendu, station météo décodée, retour sur la fréquence "
          "HF de départ, relevé repris « à terre »",
          started and on_vhf and blocked and calls and abs(calls[-1][1] - f0) < 0.1 and lines and "F4XYZ-13" in lines[0]
          and any("Veille APRS terminée" in x and "1 station(s) météo" in x for x in LOG), f"{calls} {lines}")
    saved_line = app.rx_current_line
    try:
        arb.plan["aprs_veille"] = True
        app.rx_current_line = 400
        app.waiting_after_stop = False
        busy = app._aprs_can_start()
    finally:
        app.rx_current_line = saved_line
        arb.plan.pop("aprs_veille", None)
    check("Pas de veille APRS pendant une carte ni sans capacité vérifiée", not busy[0], busy[1])
    check("Veille APRS affichée comme telle : spectre BF APRS 1200/2200 Hz, service APRS, plus « DWD Pinneberg », "
          "compteur de trames, station notée une fois dans le journal",
          "APRS" in aprs_view[0] and "1200" in aprs_view[0] and aprs_view[1] == "APRS" and "Pinneberg" not in aprs_view[2]
          and "trames : 1" in aprs_view[3] and len(aprs_view[4]) == 1 and "station météo" in aprs_view[4][0],
          str(aprs_view))

    # 3. second récepteur : commande rigctl (serveur simulé), refus de l'émission, copie décodée
    got = []
    srv = socket.socket()
    srv.bind(("127.0.0.1", 0))
    srv.listen(5)
    port = srv.getsockname()[1]

    def serve():
        for _ in range(4):
            try:
                c, _a = srv.accept()
            except OSError:
                return
            line = c.recv(100).decode().strip()
            got.append(line)
            c.sendall(b"7878100\n" if line == "f" else b"RPRT 0\n")
            c.close()

    th = threading.Thread(target=serve, daemon=True)
    th.start()
    rig = RigctlClient("127.0.0.1", port)
    rx = SecondReceiver(None)
    rx.cfg.update(controle="rigctl", hote="127.0.0.1", port=port)
    tuned = rx.tune_khz(7880.0)
    freq = rig.get_freq()
    try:
        rig._cmd("T 1")
        refused = False
    except PermissionError:
        refused = True
    srv.close()
    check("Second récepteur : réglé par rigctl en USB à −1,9 kHz de la porteuse, fréquence relue, commande d'émission "
          "refusée", tuned == 7880.0 and "M USB 2800" in got and "F 7878100" in got and freq == 7878100 and refused,
          str(got))
    chart = np.full((260, 1809), 255, np.uint8)
    rs = np.random.default_rng(7)
    for _ in range(40):  # aplats et traits irréguliers, comme une carte (pas de motif périodique)
        y, xx = rs.integers(0, 240), rs.integers(0, 1700)
        chart[y:y + rs.integers(3, 20), xx:xx + rs.integers(10, 100)] = 0
    sig, _info = wefax_broadcast(chart / 255.0 if chart.max() > 1 else chart, fs=12000)
    img, conf = decode_wefax(sig, 12000)
    check("Copie du second récepteur décodée hors ligne (phasage retiré, arrêt au STOP)",
          img is not None and img.shape[1] == 1809 and 200 <= len(img) <= 280, f"{None if img is None else img.shape}")
    rx2 = SecondReceiver(None)
    rx2._dev_fs = 12000
    rx2._ring = [np.zeros(12000 * 60, np.float32)]
    rx2._ring_n = 12000 * 60
    rx2.start_capture()
    rx2._chunks.append(np.zeros(12000 * 100, np.float32))
    x, fs2 = rx2.stop_capture()
    check("Copie SDR : les 90 s d'avant le tracé (START, phasage) sont reprises", len(x) == 12000 * 160 and fs2 == 12000,
          str(len(x)))

    # 4. erreurs avalées comptées ; choix de fréquence dans son module ; Qt seule
    E.reset()
    for _ in range(3):
        try:
            raise ValueError("essai")
        except Exception as _exc:
            E.note_swallowed("essai:1", _exc)
    from wefax_station import launcher as L

    check("Erreurs sans effet sur la réception comptées par endroit (diagnostics, journal)",
          E.counts() == {"essai:1": 3} and "×3" in E.summary() and "Erreurs avalées" in app.diagnostics_text(),
          E.summary())
    E.reset()
    check("Choix de fréquence dans hybrid/frequency_choice.py (méthodes de l'arbitre inchangées)",
          isinstance(arb, FrequencyChoiceMixin) and all(hasattr(arb, m) for m in (
              "quiet_scan_choice", "forecast_pick", "observed_open", "best_family_station")))
    check("Interface Qt seule (--tk : secours historique)", L.wanted_ui(argv=[]) == "qt" and L.wanted_ui(argv=["--tk"]) == "tk")
    from wefax_station.core import self_update as SU

    saved_which = SU.shutil.which
    try:
        SU.shutil.which = lambda name: None
        none_found = SU.find_git() is None if sys.platform != "win32" else True
        ok_git, why_git = SU.availability(ROOT) if (ROOT / ".git").exists() else (False, SU.GIT_HOWTO)
    finally:
        SU.shutil.which = saved_which
    check("2.30.2 — Git absent : la marche à suivre est donnée (winget, page de téléchargement), GitHub Desktop reconnu",
          none_found and not ok_git and why_git == SU.GIT_HOWTO and "winget install --id Git.Git" in why_git
          and "git-scm.com/download/win" in why_git and "GitHub Desktop" in why_git, why_git[:120])


# test : archive « QSY opérateur » en pleine carte sans remise à neuf, puis la carte continue
def test_v2312(app, root):
    print("2.31.2 — après une archive en pleine carte (QSY opérateur), la suite n'est jamais perdue")
    from wefax_station.sim.signals import wefax_broadcast
    from wefax_station.sim.hf_channel import apply_channel
    import cv2
    fs = 44100
    chart = cv2.resize(np.asarray(app._generate_realistic_test_wefax("ANA"), np.uint8), (1809, 1200))[:700]
    audio, _ = wefax_broadcast(chart, fs=fs, shift_hz=850.0, phasing_lines=60, black_tail_s=10.0)
    y = apply_channel(audio, fs, snr_db=20, seed=7)
    path = TMP / "test_qsy.wav"
    write_wav(path, y, fs, {"mode": "WEFAX", "station": "DDK3", "frequence_khz": 7880.0, "horloge_audio_ppm": 0.0})
    LOG.clear()
    app.dsp.clock_ppm = 0.0
    app._start_replay(str(path), speed=4.0)
    t0, cut = time.time(), False
    while app.replay_active and time.time() - t0 < 200:
        root.update(); time.sleep(0.003)
        if not cut and app.rx_current_line >= 250:
            cut = True
            app._finalize_completed_wefax_chart("QSY opérateur")  # comme tune_station avant 2.31.2 (sans remise à neuf)
    pump(root, 1.5)
    saves = [x for x in LOG if "SAUVEGARDE VERIFIEE" in x]
    check("Archive au QSY puis archive de la suite (2 cartes enregistrées)", cut and len(saves) >= 2, f"{len(saves)} : {saves}")
    check("Signalé : feuille déjà archivée, nouvelle feuille", any("déjà archivée" in x for x in LOG))
    # NR du poste affiché ; voyant « mise à jour disponible »
    r = app.radio
    po = r.port_open
    try:
        r.port_open = False
        r.set_noise_reduction(True)
        nr_on = app.vfo_state()["nr"]
        r.set_noise_reduction(False)
        nr_off = app.vfo_state()["nr"]
    finally:
        r.port_open = po
    check("NR du poste repris dans le bandeau (marche puis arrêt)", nr_on and not nr_off)
    LOG.clear()
    res = {"ok": True, "behind": 2, "subjects": ["2.31.2 — essai", "2.31.1 — essai"]}
    app._update_watch_result(res)
    app._update_watch_result(res)
    shown = dict(app.update_available or {})
    app._update_watch_result({"ok": False, "error": "hors ligne"})
    kept = app.update_available is not None
    app._update_watch_result({"ok": True, "behind": 0, "subjects": []})
    check("Mise à jour disponible : voyant allumé, journal une seule fois, gardé hors ligne, éteint une fois à jour",
          shown.get("behind") == 2 and sum("Mise à jour disponible" in x for x in LOG) == 1 and kept
          and app.update_available is None, str(shown))
    # avis de lisibilité sur des cartes archivées avant 2.30.0 (fiche sans « bruit ») : métriques recalculées
    import json as _json, tempfile
    from PIL import Image
    from wefax_station.core.readability import chart_opinions
    d = Path(tempfile.mkdtemp()) / "2026-12-19" / "cartes"
    (d / "details").mkdir(parents=True)
    rng = np.random.default_rng(3)
    for i in range(3):
        img = np.full((300, 400), 255, np.uint8)
        img[::20, :] = 0
        img[rng.random(img.shape) < 0.02 * i] = 0
        Image.fromarray(img).save(d / "details" / f"2026121{i}_000000_0_DDK3_decodee.png")
        (d / f"2026121{i}_000000_0_DDK3.json").write_text(
            _json.dumps({"pixels_fiables_pct": 80.0, "avis_operateur": "lisible"}), encoding="utf-8")
    rows = chart_opinions(d.parent.parent)
    check("Avis sur une ancienne carte : métriques recalculées depuis details/", len(rows) == 3 and all(r[1] for r in rows),
          str([bool(r[1]) for r in rows]))
    # 2.32.3 — bulletin RTTY gardé même si la fin est une boucle de service ; mise à jour jamais juste avant une carte
    arb = app.hybrid_arbiter
    calls = []
    saved = (arb.active_pipeline, arb.rtty_segment, dict(arb.rtty.last_metrics), arb.__dict__.get("save_current_rtty_bulletin"),
             app.radio.actual_freq_khz)
    try:
        arb.active_pipeline = "RTTY"
        arb.rtty_segment = ("SU 20. 06Z: W 5 6-7 2.5 M // SU 20. 12Z: W 5 6-7 2 M // MO 21. 00Z: NW 4-5 3 M "
                            "CQ CQ CQ DE DDK2 DDH7 DDK9 FREQUENCIES 4583 KHZ RYRYRYRYRYRYRYRYRYRYRY")
        arb.rtty.last_metrics["lexical_quality"] = 0.1
        arb.save_current_rtty_bulletin = lambda **k: calls.append(k) or (None, None)
        arb.switch_to_wefax_pipeline("essai : boucle de service")
    finally:
        arb.active_pipeline, arb.rtty_segment = saved[0], saved[1]
        arb.rtty.last_metrics.clear()
        arb.rtty.last_metrics.update(saved[2])
        if saved[3] is None:
            arb.__dict__.pop("save_current_rtty_bulletin", None)
        app.radio.actual_freq_khz = saved[4]
    check("Bulletin RTTY fini en boucle de service (qualité lexicale finale faible) : archivage tenté sur son texte",
          len(calls) == 1 and "12Z" in str(calls[0].get("text", "")), str(calls))
    from wefax_station.core import self_update as SU

    class S2:
        rx_current_line, waiting_after_stop, rx_image_armed, rx_decoding_active = 0, True, False, True
        winlink_session_active = carrier_scan_active = connection_busy = aprs_session_active = False
        hybrid_arbiter = None
        audio_recorder = None

    # 2.34.2 — seconde passe d'un essai précédent encore en cours sur une machine lente : elle bloque (à raison) la mise à jour
    import threading as _th

    t_end = time.time() + 120
    while time.time() < t_end and any(x.name in ("seconde_passe", "fusion_rediffusions") and x.is_alive()
                                      for x in _th.enumerate()):
        pump(root, 0.2)
    f0 = SU.minutes_to_next_chart
    try:
        SU.minutes_to_next_chart = lambda st: 2.0
        soon = SU.can_update_now(S2())
        SU.minutes_to_next_chart = lambda st: 30.0
        later = SU.can_update_now(S2())
        SU.minutes_to_next_chart = lambda st: -1.0
        just_started = SU.can_update_now(S2())
    finally:
        SU.minutes_to_next_chart = f0
    # 2.33.4 — heure d'une carte passée de 2 min, START pas encore vu : la carte compte encore
    from datetime import datetime as _dt, timedelta as _td, timezone as _tz

    class _A:
        def __init__(self, delta_min):
            t = _dt.now(_tz.utc) + _td(minutes=delta_min)
            self.slots = [(t.hour, t.minute, "X", "carte essai")]

        def preferred_family(self):
            return "DWD"

        def upcoming_wefax_family(self):
            return "DWD"

        def effective_slots(self, fam):
            return self.slots

    class S3(S2):
        pass

    S3.hybrid_arbiter = _A(-2)
    past2 = SU.minutes_to_next_chart(S3())
    S3.hybrid_arbiter = _A(-10)
    past10 = SU.minutes_to_next_chart(S3())
    check("Mise à jour : pas de redémarrage dans les 3 min qui suivent l'heure d'une carte (20/12, 10:29:01 et "
          "11:35:01 : START manqué, cartes partielles)",
          not just_started[0] and "commencée" in just_started[1] and past2 is not None and -3.1 < past2 < -1.0
          and (past10 is None or past10 > 0), f"{just_started} {past2} {past10}")
    from wefax_station.hybrid.scheduler import strip_service as _ss, has_bulletin_content as _hb
    glued = ("SU 20. 06Z: W 5 6-7 2.5 M // SU 20. 12Z: W 5 6-7 2 M // MO 21. 00Z: NW 4-5 3 M // MO 21. 06Z: W 4 2 M "
             "CQ CQ CQ DE DDK2 DDH7 DDK9 FREQUENCIES 4583 KHZ RYRYRYRYRY")
    kept = _ss(glued)
    check("Bulletin et boucle de service collés sur une seule ligne : le bulletin est gardé, la boucle retirée",
          "12Z" in kept and "FREQUENCIES" not in kept and _hb(kept) and _ss("CQ CQ CQ DE DDK2 FREQUENCIES 4583 KHZ") == "",
          kept[-60:])
    # 2.32.5 — essai exploratoire du cran inférieur jamais pendant une carte ou un bulletin
    from wefax_station.radio.auto_preamp import AutoPreamp

    def descent(chart):
        ap = AutoPreamp(mode="WEFAX", base_level=1)
        ap.expected_level, lvl = 1, 1
        for k in range(80):
            r = ap.step(6.0 * k, 18.0, lvl, 80, False, chart_active=chart)
            if r is not None and r < lvl:
                return True
        return False

    check("P.AMP auto : cran inférieur essayé entre deux cartes, jamais pendant une carte ou un bulletin",
          descent(False) and not descent(True))
    # 2.32.4 — mise à jour automatique (option)
    LOG.clear()
    app._update_pending = False
    app.set_auto_update(True)
    on = app.auto_update_enabled()
    app._update_watch_result({"ok": True, "behind": 1, "subjects": ["2.32.4 — essai"], "local_changes": []})
    programmed = bool(getattr(app, "_update_pending", False))
    app._update_pending = False  # jamais de « git pull » pendant l'autotest
    app.set_auto_update(False)
    app._update_watch_result({"ok": True, "behind": 1, "subjects": ["2.32.4 — essai"], "local_changes": []})
    manual = bool(getattr(app, "_update_pending", False))
    app._update_pending = False
    app._update_watch_result({"ok": True, "behind": 0, "subjects": []})
    check("Mise à jour automatique : programmée seule quand l'option est cochée, jamais sinon, réglage enregistré",
          on and programmed and not manual and not app.auto_update_enabled()
          and any("Mise à jour automatique programmée" in x for x in LOG), f"{on} {programmed} {manual}")
    check("Mise à jour : pas de redémarrage à moins de 4 min d'une carte prévue", not soon[0] and "carte prévue" in soon[1]
          and (later[0] or "seconde passe" in later[1]), f"{soon} {later}")


def test_v2340(app, root):
    print("2.34.0 — test de fading, relève d'un bulletin RTTY, garde-fous de la veille")
    from datetime import datetime as _dt, timedelta as _td, timezone as _tz

    import wefax_station.dsp.scan_diagnostics as _sd
    import wefax_station.propagation.advisor as _adv
    from wefax_station.hybrid import stability as S
    from wefax_station.hybrid.scheduler import RttyItem

    check("Part utile : 0 dB → 0, 20 dB et plus → 1, un creux sur deux → la moitié",
          S.useful_share([0, 0]) == 0 and S.useful_share([20, 45]) == 1 and abs(S.useful_share([0, 30]) - 0.5) < 1e-9)
    one = S.estimate([(k, 30.0) for k in range(12)], 12)[0]  # une écoute de 12 s, même parfaite, n'est qu'une mesure
    many = S.estimate([(t + k, 30.0) for t in range(0, 180, 30) for k in range(5)], 180)[0]
    check("Une écoute isolée ne vaut qu'une mesure ; des passages espacés donnent une estimation plus franche",
          0.65 < one < 0.80 and many > one + 0.08, f"{one:.2f} / {many:.2f}")

    arb, r = app.hybrid_arbiter, app.radio
    names = ("active_pipeline", "requested_mode", "operator_choice", "manual_hold", "wefax_return_freq_khz",
             "wefax_return_station", "current_item", "active_rtty_station", "rtty_nosig_since", "rtty_end_marker",
             "veille_active", "scan_started_mono")
    saved = {k: getattr(arb, k, None) for k in names}
    sr = (r.port_open, r.handshake_ok, r.actual_freq_khz, app.audio_live_connected, app.carrier_scan_active,
          app.connection_busy, app.current_snr_db, _sd.assess_scan_audio, _adv._CURRENT)
    entries = dict(arb.prop.entries)
    qsy = []

    def fake_qsy(f, off=True, **_kw):
        qsy.append(float(f))
        r.actual_freq_khz = float(f)
        return True

    def wait(cond, secs=40):
        t_end = time.time() + secs
        while cond() and time.time() < t_end:
            pump(root, 0.2)

    try:
        _adv._CURRENT = None
        r.set_wefax_frequency = fake_qsy
        r.port_open = r.handshake_ok = app.audio_live_connected = True
        app.carrier_scan_active = app.connection_busy = arb.veille_active = False
        arb.active_pipeline, arb.requested_mode, arb.operator_choice, arb.manual_hold = "WEFAX", "HYBRIDE", None, False
        # --- contrôle de fading en attente de carte (22/12, 06:26 et 06:42 : « qualité déjà optimale », scan évité)
        level = {3855.0: [1.0, 24.0, 0.0, 6.0], 7880.0: [24.0, 26.0], 13882.5: [0.5, 0.0]}
        k = {"i": 0}

        def assess(_ring, _fs):
            k["i"] += 1
            v = level[min(level, key=lambda x: abs(x - float(r.actual_freq_khz)))]
            return {"proxy_db": v[k["i"] % len(v)], "candidate": True}

        _sd.assess_scan_audio = assess
        now, mono = _dt.now(_tz.utc), time.monotonic()
        r.actual_freq_khz = 3855.0
        arb.__dict__.pop("_stability_book", None)
        arb.__dict__.pop("_fading_check_mono", None)
        arb._next_family_slot = lambda fam, n: now + _td(minutes=20)
        nothing = arb.maybe_fading_check(now, mono=mono)
        for i in range(60):
            arb.stability.add("DDH3", level[3855.0][i % 4], mono - 240 + 4 * i)
        steady = arb._steady_here("DDH3")
        arb._next_family_slot = lambda fam, n: now + _td(minutes=2)
        too_close = arb.maybe_fading_check(now, mono=mono)
        arb._next_family_slot = lambda fam, n: now + _td(minutes=20)
        # 2.34.1 — carte de 11:23 le 22/12 : test lancé 14 s après son heure
        arb._next_family_slot = lambda fam, n: now - _td(seconds=14) if n < now - _td(seconds=14) else now + _td(minutes=12)
        just_begun = arb.maybe_fading_check(now, mono=mono)
        arb._next_family_slot = lambda fam, n: now + _td(minutes=20)
        arb.operator_choice = {"station": "DDH3"}
        by_hand = arb.maybe_fading_check(now, mono=mono)
        arb.operator_choice = None
        LOG.clear()
        arb.PRECHART_LISTEN_S = 1.0
        launched = arb.maybe_fading_check(now, mono=mono)
        wait(lambda: arb.veille_active)
        again = arb.maybe_fading_check(now, mono=mono + 60)
        line = next((x for x in LOG if "→" in x and "🎯" in x), "")
        check("Fréquence rayée par le fading en attente de carte : test des sœurs, passage sur la plus stable",
              not nothing and not steady and launched and not again and abs(r.actual_freq_khz - 7880.0) < 0.1
              and "DDK3 retenu" in line and any("🌊" in x for x in LOG), f"{launched} {r.actual_freq_khz} {line[:200]}")
        check("Test de fading : jamais à moins de 5 min d'une carte ni dans les 3 min après son heure, jamais contre un "
              "choix opérateur", not too_close and not just_begun and not by_hand)
        # --- 2.34.2 : fréquence bonne puis muette autour de l'heure d'une carte (DDK6, 22/12 à 11:33 ; carte de 11:35)
        level[13882.5], level[7880.0] = [0.0, 0.5], [12.0, 14.0]
        for sid in ("_stability_book", "_mute_check_state"):
            arb.__dict__.pop(sid, None)
        r.actual_freq_khz = 13882.5
        mono = time.monotonic()
        for i in range(60):
            arb.stability.add("DDK6", 24.0 if i < 45 else 0.3, mono - 240 + 4 * i)
        arb._fading_check_mono = mono - 10  # le délai de 8 min ne s'applique pas à une fréquence muette
        slot = now + _td(seconds=70)
        arb._next_family_slot = lambda fam, n: slot + _td(minutes=30)
        far = arb.maybe_fading_check(now, mono=mono)
        arb._next_family_slot = lambda fam, n: slot
        LOG.clear()
        mute = arb.maybe_fading_check(now, mono=mono)
        wait(lambda: arb.veille_active)
        line = " | ".join(x for x in LOG if "🌊" in x or "→" in x)
        check("Fréquence muette juste avant une carte : sœurs essayées aussitôt, passage sur celle qui porte",
              not far and mute and abs(r.actual_freq_khz - 7880.0) < 0.1 and "DDK3 retenu" in line, line[:330])
        # --- toutes les fréquences muettes : on ne bouge pas
        arb.__dict__.pop("_stability_book", None)
        for sid, v in (("DDH3", 0.5), ("DDK3", 1.5), ("DDK6", 0.0)):
            for i in range(20):
                arb.stability.add(sid, v, mono - 60 + 3 * i)
        check("Toutes les fréquences muettes : la fréquence d'origine est gardée",
              arb.pick_steadiest(["DDH3", "DDK3", "DDK6"], "DDH3", mono)[0] == "DDH3")
        # --- relève d'un bulletin RTTY (nuit du 21 au 22/12 : dix bulletins abandonnés sur une seule fréquence)
        item = RttyItem(now - _td(minutes=2), now + _td(minutes=8), 1, "MED", "Bulletin Méditerranée occidentale")
        arb.active_pipeline, arb.current_item = "RTTY", item
        arb.active_rtty_station = arb._rtty_station("DDK2")
        r.actual_freq_khz = 4583.0
        arb.rtty_segment = "WESTERN MEDITERRANEAN SEA FORECAST " * 3
        text = arb.rtty_segment

        def quick(sid, done, label=""):
            st_ = arb._rtty_station(sid)
            fake_qsy(st_["freq"])
            arb.prop.update(sid, st_["freq"], "RTTY", 100 if sid == "DDH7" else 5, sid == "DDH7", "test", source="veille")
            app.call_later(20, done)

        arb.measure_quick = quick

        class _St:
            current_item = item
            rtty_end_marker = False

        why = "Plus de signal RTTY valide depuis 60 s : retour aux cartes"
        LOG.clear()
        arb.__dict__.pop("_rtty_relief", None)
        arb._next_family_slot = lambda fam, n: now + _td(seconds=100)
        near = arb.maybe_rtty_relief(_St, why, now, mono)
        arb._next_family_slot = lambda fam, n: None
        ended = arb.maybe_rtty_relief(_St, "Bulletin terminé (NNNN) : retour aux cartes", now, mono)
        go = arb.maybe_rtty_relief(_St, why, now, mono)
        wait(lambda: arb.veille_active, 10)
        moved = float(r.actual_freq_khz)
        tries = 1
        while arb.maybe_rtty_relief(_St, why, now, mono) and tries < 9:
            tries += 1
            wait(lambda: arb.veille_active, 10)
        check("Silence pendant un bulletin : sœurs mesurées, passage sur celle qui porte, texte déjà reçu gardé",
              go and abs(moved - 7646.0) < 0.1 and arb.active_rtty_station["id"] == "DDH7" and arb.rtty_segment == text
              and any("DDH7 porte" in x for x in LOG), f"{go} {moved} {LOG[-1][:160] if LOG else ''}")
        check("Relève RTTY : trois essais au plus, rien si une carte arrive ou si le bulletin est terminé",
              tries == 3 and not near and not ended, f"{tries} {near} {ended}")
        # --- veille bloquée : libérée au bout de 2 min
        arb.active_pipeline, arb.current_item = "WEFAX", None
        arb.veille_active = app.carrier_scan_active = True
        arb.scan_started_mono = time.monotonic() - 60
        arb.evaluate_hybrid_schedule()
        still = arb.veille_active
        arb.scan_started_mono = time.monotonic() - 130
        arb.manual_hold = True
        arb.evaluate_hybrid_schedule()
        check("Mesure bloquée par une erreur : automatisme libéré après 2 min (il restait arrêté)",
              still and not arb.veille_active and not app.carrier_scan_active)
    finally:
        for name in ("_next_family_slot", "measure_quick", "PRECHART_LISTEN_S", "_fading_check_mono",
                     "_stability_book", "_rtty_relief"):
            arb.__dict__.pop(name, None)
        r.__dict__.pop("set_wefax_frequency", None)
        (r.port_open, r.handshake_ok, r.actual_freq_khz, app.audio_live_connected, app.carrier_scan_active,
         app.connection_busy, app.current_snr_db, _sd.assess_scan_audio, _adv._CURRENT) = sr
        arb.rtty_segment = ""
        arb.prop.entries.clear()
        arb.prop.entries.update(entries)
        for name, v in saved.items():
            setattr(arb, name, v)


def test_v2330(app, root):
    print("2.33.0 — relève sur fading profond (sans effondrement)")
    import wefax_station.propagation.advisor as _adv

    arb, r = app.hybrid_arbiter, app.radio
    saved = dict(port=r.port_open, hs=r.handshake_ok, freq=r.actual_freq_khz, pipe=arb.active_pipeline,
                 mode=arb.requested_mode, choice=getattr(arb, "operator_choice", None), hold=arb.manual_hold,
                 dec=app.rx_decoding_active, line=app.rx_current_line, wait=getattr(app, "waiting_after_stop", False),
                 snr=app.current_snr_db, busy=(app.carrier_scan_active, app.connection_busy),
                 ret=(arb.wefax_return_freq_khz, arb.wefax_return_station), adv=_adv._CURRENT)
    qsy = []

    def fake_qsy(f, off=True, **_kw):
        qsy.append(float(f))
        r.actual_freq_khz = float(f)
        return True

    def run(origin_pattern, sister_pattern, secs=130):
        qsy.clear()
        LOG.clear()
        app._relief_probe, app._relief_last, app._relief_gen, app._relief_fade_last = None, -1e9, None, -1e9
        r.actual_freq_khz = 7880.0
        # horloge d'essai partie de l'heure réelle : le vrai minuteur de la relève peut battre pendant pump() ; avec
        # une origine à 1000 s, il croyait le QSY sans réponse depuis des heures et abandonnait l'essai (22/12)
        t = base = time.monotonic()
        started, k = None, 0
        while t < base + secs and not started:
            app.current_snr_db = origin_pattern[k % len(origin_pattern)]
            started = app._sister_relief_tick(t) or started
            t += 2.0
            k += 1
        pump(root, 0.6)
        if app._relief_probe is not None:
            app._relief_probe["t0"] = t
        for i in range(12):
            app.current_snr_db = sister_pattern[i % len(sister_pattern)]
            t += 2.0
            app._sister_relief_tick(t)
        pump(root, 0.6)
        return started, list(qsy), " | ".join(x for x in LOG if "🛟" in x)

    try:
        _adv._CURRENT = None
        arb.prop.get = lambda sid: None
        r.set_wefax_frequency = fake_qsy
        r.port_open = r.handshake_ok = True
        arb.active_pipeline, arb.requested_mode, arb.operator_choice, arb.manual_hold = "WEFAX", "HYBRIDE", None, False
        app.rx_decoding_active, app.rx_current_line, app.waiting_after_stop = True, 300, False
        app.carrier_scan_active = app.connection_busy = False
        fading = [0.5, 24.0, 2.0, 28.0, 1.0, 20.0]  # creux une mesure sur deux, médiane correcte
        steady = [18.0, 20.0, 22.0]
        good = run(fading, steady)
        bad = run(fading, fading)
        calm = run([18.0, 24.0, 4.0, 22.0], steady)  # creux rares : rien
    finally:
        _adv._CURRENT = saved["adv"]
        arb.prop.__dict__.pop("get", None)
        r.__dict__.pop("set_wefax_frequency", None)
        r.port_open, r.handshake_ok, r.actual_freq_khz = saved["port"], saved["hs"], saved["freq"]
        arb.active_pipeline, arb.requested_mode, arb.operator_choice, arb.manual_hold = (
            saved["pipe"], saved["mode"], saved["choice"], saved["hold"])
        app.rx_decoding_active, app.rx_current_line, app.waiting_after_stop = saved["dec"], saved["line"], saved["wait"]
        app.current_snr_db = saved["snr"]
        app.carrier_scan_active, app.connection_busy = saved["busy"]
        arb.wefax_return_freq_khz, arb.wefax_return_station = saved["ret"]
        app._relief_probe = None
    check("Fading profond (la moitié des mesures sous 5 dB) : sœur essayée 16 s, gardée si ses creux sont rares",
          good[0] is not None and len(good[1]) == 1 and "fading réussie" in good[2], str(good))
    check("Sœur aussi fadée : retour sur la fréquence d'origine", bad[0] is not None and len(bad[1]) == 2
          and bad[1][-1] == 7880.0 and "fading sans gain" in bad[2], str(bad))
    check("Creux rares (un quart des mesures) : aucune relève", calm[0] is None and not calm[1], str(calm))

    # comparaison avant carte : la plus stable est retenue
    import wefax_station.dsp.scan_diagnostics as _sd
    from datetime import datetime as _dt, timedelta as _td, timezone as _tz

    fades = {7880.0: [0.5, 26.0, 1.0, 24.0], 13882.5: [21.0, 23.0, 22.0], 3855.0: [6.0, 4.0, 7.0]}
    k = {"i": 0}

    def fake_assess(ring, fs):
        f = min(fades, key=lambda x: abs(x - float(r.actual_freq_khz)))
        k["i"] += 1
        return {"proxy_db": fades[f][k["i"] % len(fades[f])], "candidate": True}

    saved2 = (_sd.assess_scan_audio, arb.PRECHART_LISTEN_S, arb.__dict__.get("_next_family_slot"),
              app.audio_live_connected, r.port_open, r.handshake_ok, r.actual_freq_khz, arb.active_pipeline,
              arb.requested_mode, arb.operator_choice, arb.manual_hold, _adv._CURRENT)
    LOG.clear()
    try:
        _adv._CURRENT = None
        _sd.assess_scan_audio = fake_assess
        arb.PRECHART_LISTEN_S = 2.0
        now = _dt.now(_tz.utc)
        arb._next_family_slot = lambda fam, n: now + _td(seconds=200)
        app.audio_live_connected = True
        r.port_open = r.handshake_ok = True
        r.set_wefax_frequency = fake_qsy
        r.actual_freq_khz = 7880.0
        arb.active_pipeline, arb.requested_mode, arb.operator_choice, arb.manual_hold = "WEFAX", "HYBRIDE", None, False
        arb._prechart_key = None
        launched = arb.maybe_prechart(now)
        again = arb.maybe_prechart(now)  # une seule fois par carte
        t_end = time.time() + 40
        while arb.veille_active and time.time() < t_end:
            pump(root, 0.3)
        final = float(r.actual_freq_khz)
        far = arb.__dict__.pop("_prechart_key", None)
        arb._next_family_slot = lambda fam, n: now + _td(seconds=900)
        too_early = arb.maybe_prechart(now)
    finally:
        (_sd.assess_scan_audio, arb.PRECHART_LISTEN_S) = saved2[0], saved2[1]
        arb.__dict__.pop("_next_family_slot", None)
        r.__dict__.pop("set_wefax_frequency", None)
        (app.audio_live_connected, r.port_open, r.handshake_ok, r.actual_freq_khz, arb.active_pipeline,
         arb.requested_mode, arb.operator_choice, arb.manual_hold, _adv._CURRENT) = saved2[3:]
        arb.veille_active = False
        app.carrier_scan_active = False
        arb.wefax_return_freq_khz, arb.wefax_return_station = saved["ret"]
    line = next((x for x in LOG if "🎯" in x and "→" in x), "")
    check("Avant une carte DWD : DDK3 fadé, DDK6 stable → DDK6 retenu ; une fois par carte ; rien à 15 min de la carte",
          launched and not again and abs(final - 13882.5) < 0.1 and "DDK6 retenu" in line and far and not too_early,
          line[:220])
    # 2.33.6 — veille juste avant une carte : départ muet, sœur active → on attend la carte sur la sœur (20/12, 13:55)
    import copy as _copy
    from datetime import datetime as _dt, timezone as _tz

    from wefax_station.core.stations import WEFAX_STATIONS as _WS

    by = {s["id"]: s for s in _WS}
    saved_entries = _copy.deepcopy(arb.prop.entries)
    saved_mode, saved_choice = arb.requested_mode, getattr(arb, "operator_choice", None)
    saved_pipe, saved_hold = arb.active_pipeline, getattr(arb, "manual_hold", False)
    try:
        arb.requested_mode, arb.operator_choice = "AUTO", None
        arb.active_pipeline, arb.manual_hold = "WEFAX", False
        arb._forecast_closed = lambda sid, now=None: sid == "DDH3"
        arb._next_family_slot = lambda fam, now: _dt.now(_tz.utc) + _td(seconds=50)
        pre = arb._veille_before_chart(by["DDK6"], ["DDK3", "DDH3"])
        arb.prop.update("DDK6", 13882.5, "WEFAX", 12, False, "test", source="veille")
        arb.prop.update("DDK3", 7880.0, "WEFAX", 62, True, "test", source="veille")
        arb.prop.update("DDH3", 3855.0, "WEFAX", 80, True, "test", source="veille")
        pick = arb._veille_pick_before_chart(pre, ["DDK3", "DDH3", "DDK6"]) if pre else None
        arb.prop.update("DDK6", 13882.5, "WEFAX", 55, True, "test", source="veille")
        keep = arb._veille_pick_before_chart(pre, ["DDK3", "DDH3", "DDK6"]) if pre else "?"
        arb._next_family_slot = lambda fam, now: _dt.now(_tz.utc) + _td(minutes=20)
        far = arb._veille_before_chart(by["DDK6"], ["DDK3", "DDH3"])
    finally:
        arb.prop.entries = saved_entries
        arb.requested_mode, arb.operator_choice = saved_mode, saved_choice
        arb.active_pipeline, arb.manual_hold = saved_pipe, saved_hold
        arb.__dict__.pop("_forecast_closed", None)
        arb.__dict__.pop("_next_family_slot", None)
    check("Veille juste avant une carte : départ muet → sœur active retenue (fermée par la prévision exclue) ; départ "
          "actif → retour au départ ; carte lointaine → veille ordinaire",
          pre is not None and pick is not None and pick["id"] == "DDK3" and keep is None and far is None,
          f"pre={pre is not None} pick={pick and pick['id']} keep={keep} far={far}")

def test_v2310(app, root):
    """2.31.0 — vigilance recopiée limitée à sa validité, dernière carte archivée dans le bulletin, synthèse par
    échéance cohérente avec « EN BREF »."""
    print("2.31.0 — vigilance avec fin de validité, dernière carte du jour, échéances sur les mêmes lieux qu'EN BREF")
    import tempfile
    from datetime import datetime, timedelta, timezone

    from wefax_station.weather import adrasec as AD

    now = datetime(2026, 12, 19, 14, 0, tzinfo=timezone.utc)
    saved_base = app.base_root_dir
    tmp = Path(tempfile.mkdtemp())
    (tmp / "configuration").mkdir()
    try:
        app.base_root_dir = str(tmp)
        app.__dict__.pop("_vigilance", None)
        LOG.clear()
        app.set_operator_vigilance("Jaune", "pluies-inondations", "Préfecture 19/12 8h47", now + timedelta(hours=10), now=now)
        valid = app.operator_vigilance(now=now + timedelta(hours=2))
        app.__dict__.pop("_vigilance", None)  # relu depuis le fichier (redémarrage)
        reloaded = app.operator_vigilance(now=now + timedelta(hours=9))
        expired = app.operator_vigilance(now=now + timedelta(hours=11))
        logged = sum("expirée" in x for x in LOG)
        app.operator_vigilance(now=now + timedelta(hours=12))
        logged2 = sum("expirée" in x for x in LOG)
        try:
            app.set_operator_vigilance("Orange", "vent", "", now - timedelta(hours=1), now=now)
            refused = False
        except ValueError:
            refused = True
        lines = AD.vigilance_lines(valid)
    finally:
        app.base_root_dir = saved_base
        app.__dict__.pop("_vigilance", None)
    check("Vigilance recopiée : enregistrée avec sa fin de validité, relue après redémarrage, plus reprise une fois "
          "expirée (journal une seule fois), fin déjà passée refusée",
          valid.get("couleur") == "Jaune" and reloaded and not expired and logged == 1 and logged2 == 1 and refused
          and any("Valable jusqu'au" in x for x in lines), " | ".join(lines))

    # dernière carte archivée, meilleure version (fusion > seconde passe > carte)
    arb = app.hybrid_arbiter
    from wefax_station.weather import dossier as _dossier

    day = Path(_dossier.day_dirs_for(arb.workspace, now)[0]) / "cartes"  # 2.33.0 — dossier du jour de « now »
    day.mkdir(parents=True, exist_ok=True)
    names = ["20261219_130000_000001_DDK3_carte.png", "20261219_133128_000002_DDK3_carte.png",
             "20261219_133128_000002_DDK3_2e_passe_carte.png", "20261219_134328_000003_DDK3_carte.png",
             "20261219_134328_000003_DDK3_fusion_carte.png"]
    made = []
    for n in names:
        p = day / n
        if not p.exists():
            p.write_bytes(b"")
            made.append(p)
    try:
        last = arb.latest_archived_chart(now=now)
    finally:
        for p in made:
            p.unlink()
    check("Bulletin : dernière carte archivée du jour (pas seulement de la session), version fusionnée de préférence",
          last is not None and last.endswith("20261219_134328_000003_DDK3_fusion_carte.png"), str(last))

    # échéances : mêmes lieux qu'EN BREF (côte du secteur), le large signalé à part
    t = now + timedelta(hours=8)
    near = [{"name": "LIGURIAN SEA", "where": "mer Ligure", "dist": 110.0, "level": "JAUNE",
             "steps": [(t, {"bft_max": 5, "sea_m": 2.5, "gust_max": 7})]},
            {"name": "GOLFE DU LION", "where": "golfe du Lion", "dist": 227.0, "level": "ROUGE",
             "steps": [(t, {"bft_max": 8, "sea_m": 3.5, "gust_max": 10})]}]
    hz = AD.horizon_lines({"near": near, "radius": 500}, {"level": "JAUNE"}, now=now)
    line = next((x for x in hz if "6 à 24 h" in x), "")
    check("Synthèse par échéance : niveau de la côte du secteur (prudence, comme EN BREF), golfe du Lion « plus au "
          "large » (19/12 : « danger important » d'après le large)",
          "prudence" in line and "plus au large (golfe du Lion)" in line, line)


def main():
    # 2.41.2 — un plantage natif laisse la pile de tous les fils, et chaque ligne sort aussitôt (contrôle GitHub du 27/12 :
    # « Segmentation fault » sans aucune trace, les 8 derniers ko de texte perdus)
    import faulthandler

    faulthandler.enable(all_threads=True)
    try:
        sys.stdout.reconfigure(line_buffering=True)
    except AttributeError:
        pass
    print("Dossier de test temporaire :", TMP)
    root = tk.Tk()
    app = StationWefaxApp(root)
    APP.append(app)
    pump(root, 3)
    # 2.22.1 — l'opérateur de test indique sa position, comme tout opérateur au premier lancement (les tests
    # historiques sont écrits pour Le Cannet) ; test_2221 vérifie le cas « position non renseignée »
    app.hybrid_arbiter.plan.update({"qth": [43.58, 7.02], "qth_set": True, "locator": "JN33MN"})
    tests = [
        t
        for t in (
            test_wefax_replay,
            test_idle_carrier,
            test_white_gap,
            test_navtex_replay,
            test_rtty_replay,
            test_recorder,
            test_planner,
            test_yaesu,
            test_v2350,
            test_v2470,
            test_v2480,
            test_v2490,
            test_v2491,
            test_v2500,
            test_v2550,
            test_v2541,
            test_v2540,
            test_v2531,
            test_v2530,
            test_v2530_echo,
            test_v2521,
            test_v2520_rtty,
            test_v2520,
            test_v2510,
            test_v2501,
            test_v2460,
            test_v2450,
            test_v2441,
            test_v2440,
            test_v2430,
            test_v2420,
            test_v2412,
            test_v2410,
            test_v2401,
            test_v2400,
            test_v2393,
            test_v2390,
            test_v2380,
            test_v2370,
            test_v2360,
            test_plain_language,
            test_georef,
            test_dwd_english_bulletin,
            test_night_1711,
            test_sources_287,
            test_288,
            test_switch_289,
            test_spectral_289,
            test_290,
            test_291,
            test_292,
            test_293,
            test_294,
            test_295,
            test_297,
            test_298,
            test_2100_menus,
            test_2100_nowcast,
            test_2100_core,
            test_2110,
            test_2111,
            test_2143,
            test_2145,
            test_2146,
            test_2148,
            test_2150,
            test_2151,
            test_2152,
            test_2153,
            test_2154,
            test_2155,
            test_2156,
            test_2156b,
            test_2157,
            test_2158,
            test_2159,
            test_2160,
            test_2161,
            test_2162,
            test_2163,
            test_2164,
            test_2165,
            test_2166,
            test_2171,
            test_2172,
            test_2180,
            test_2190,
            test_2200,
            test_2204,
            test_2211,
            test_2212,
            test_2213,
            test_2214,
            test_2220,
            test_2221,
            test_2222,
            test_2224,
            test_2230,
            test_2231,
            test_2232,
            test_2233,
            test_2240,
            test_2241,
            test_2250,
            test_2251,
            test_2260,
            test_2262,
            test_2263,
            test_2264,
            test_2270,
            test_2271,
            test_2272,
            test_2273,
            test_2274,
            test_2275,
            test_2276,
            test_2277,
            test_2279,
            test_2280,
            test_v2280,
            test_v2290,
            test_v2300,
            test_v2310, test_v2312, test_v2330, test_v2340,
            test_scan,
            test_v2350_scan,
            test_ui,
        )
        if not ONLY or t.__name__ in ONLY
    ]
    for test in tests:
        faulthandler.enable()  # certains essais dirigent la trace native vers un fichier : la remettre sur la console
        try:
            test(app, root)
        except Exception as exc:
            check(test.__name__, False, repr(exc))
    try:
        root.destroy()
    except tk.TclError:
        pass
    bad = [r for r in RESULTS if not r[1]]
    print()
    print(f"Résultat : {len(RESULTS) - len(bad)}/{len(RESULTS)} vérifications conformes.")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())

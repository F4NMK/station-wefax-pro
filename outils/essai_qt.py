"""Essai hors écran de l'interface Qt (2.16.0) : python outils/essai_qt.py [capture.png]

Construit la station Qt complète dans un dossier temporaire (sans poste ni carte son), la laisse tourner
quelques secondes puis vérifie : aucune erreur de boucle, Tkinter jamais chargé, tous les services du contrat
présents, puces du bandeau cliquables, carte affichée, fermeture propre (préférences enregistrées).
Affiche un résultat JSON sur la dernière ligne (repris par l'autotest).
"""

import faulthandler
import json
import os
import sys
import tempfile
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "outils"))
TMP = Path(tempfile.mkdtemp(prefix="wefax_essai_qt_"))
os.environ["LOCALAPPDATA"] = str(TMP)


def main():
    faulthandler.dump_traceback_later(int(os.environ.get("ESSAI_QT_DELAI", "100")), exit=True)
    from wefax_station.storage import portable as P

    P.PortableWorkspaceManager._resolve_explicit_portable_root = lambda self: TMP / "StationWEFAXPro"
    P.default_portable_root = lambda: TMP / "StationWEFAXPro"
    from PySide6.QtCore import QTimer
    from PySide6.QtWidgets import QApplication

    from wefax_station.qt.app import QtStationApp, StationWindow
    from wefax_station.qt.widgets import STYLE
    import verifier_decoupage as vd

    app = QApplication([])
    app.setStyleSheet(STYLE)
    win = StationWindow()
    st = QtStationApp(win)
    win.show()
    QTimer.singleShot(8000, lambda: app.exit(0))  # exit : sans fermer la fenêtre (quit la fermerait)
    app.exec()

    res = {}
    res["loop_errors"] = [f"{k[0]}: {k[1]} {k[2]}" for k in getattr(st, "_loop_errors", {})]
    res["tkinter_loaded"] = sorted(m for m in sys.modules if m == "tkinter" or m.startswith("tkinter."))
    services = vd.host_services() + ["operator_observation_form", "cancel_call", "close_sources_window", "append_teleprinter"]
    res["missing_services"] = [s for s in services if not callable(getattr(st, s, None))]
    res["services"] = len(services)
    before = bool(st.auto_rf_loop_active)
    win.vfo.option_buttons["auto_rf"].click()
    res["chip_toggles"] = (bool(st.auto_rf_loop_active) != before) and (
        win.vfo.option_buttons["auto_rf"].isChecked() == bool(st.auto_rf_loop_active)
    )
    win.vfo.option_buttons["auto_rf"].click()
    sharp0 = st._sharpness_mode()
    win.vfo.option_buttons["sharpness"].click()
    res["sharpness_cycles"] = st._sharpness_mode() != sharp0 and win.vfo.option_buttons["sharpness"].text().startswith("NETTETÉ")
    win.vfo.option_buttons["sharpness"].click()
    win.vfo.option_buttons["sharpness"].click()
    n = 600
    st.raw_wefax_img[:n] = st.reference_sim_chart[:n]
    st.processed_wefax_img[:n] = st.reference_sim_chart[:n]
    st.rx_current_line = n
    st.refresh_image_view()
    img = win.chart._img
    res["chart_shown"] = img is not None and (img.width(), img.height()) == (1809, st.processed_wefax_img.shape[0])
    st.refresh_signal_views()
    res["telemetry"] = len(win.bargraphs.rows) == 5 and win.spectrum.state is not None and bool(win.spectrum.state.get("markers"))
    res["clock"] = win.vfo.lbl_clock.text()
    res["frequency"] = win.vfo.lbl_freq.text()
    res["journal_lines"] = win.txt_log.blockCount()
    if len(sys.argv) > 1:
        win.resize(1400, 860)
        app.processEvents()
        win.grab().save(sys.argv[1])
    # relecture d'une émission WEFAX conforme (START, phasage, 240 lignes, STOP) à travers un canal HF simulé
    import time as _time

    import cv2
    import numpy as np
    from scipy.io import wavfile

    from wefax_station.sim.hf_channel import apply_channel
    from wefax_station.sim.signals import wefax_broadcast

    st.rx_current_line = 0
    st.saved_generation = st.generation  # feuille d'essai ci-dessus : ne pas l'archiver
    st.clear_sheet()
    fs = 44100
    chart = cv2.resize(np.asarray(st._generate_realistic_test_wefax("ANA"), np.uint8), (1809, 1200))[:240]
    audio, _ = wefax_broadcast(chart, fs=fs, shift_hz=850.0, phasing_lines=60, black_tail_s=10.0)
    y = apply_channel(audio, fs, snr_db=15, freq_offset_hz=25, ppm=0, impulses_per_s=5, impulse_amp=12, seed=11)
    wav = TMP / "essai_qt_wefax.wav"
    wavfile.write(str(wav), fs, (y / (float(np.max(np.abs(y))) or 1.0) * 0.7 * 32767).astype(np.int16))
    wav.with_suffix(".json").write_text(json.dumps({"mode": "WEFAX", "station": "DDK3", "frequence_khz": 7880.0,
                                                    "horloge_audio_ppm": 0.0}), encoding="utf-8")
    st.last_saved_path = None
    st._start_replay(str(wav), speed=4.0)
    t_end = _time.time() + 150
    while st.replay_active and _time.time() < t_end:
        app.processEvents()
        _time.sleep(0.003)
    t_end = _time.time() + 3
    while _time.time() < t_end:
        app.processEvents()
        _time.sleep(0.01)
    log = win.txt_log.toPlainText()
    saved = Path(str(st.last_saved_path)) if st.last_saved_path else None
    res["replay"] = {
        "start": "APT START" in log, "phasing": "Synchro Phasage" in log, "stop": "APT STOP" in log,
        "saved": bool(saved and saved.is_file()), "file": saved.name if saved else "",
    }
    if saved is not None and saved.is_file():
        from PIL import Image

        from wefax_station.sim.metrics import image_score

        meta = json.loads(Path(str(saved).replace("_carte.png", ".json")).read_text(encoding="utf-8"))
        res["replay"]["lines"] = meta.get("lines")
        res["replay"]["start_received"] = meta.get("debut_recu")
        dec_path = saved.parent / "details" / saved.name.replace("_carte.png", "_decodee.png")
        dec = np.asarray(Image.open(dec_path).convert("L"), dtype=np.float64)
        w = 1809
        exp = np.full((len(chart), w), 255.0)
        frac = np.arange(w) / w
        body = frac >= 0.05
        pos = (frac[body] - 0.05) / 0.95 * (w - 1)
        for i, r in enumerate(chart):
            exp[i, body] = np.interp(pos, np.arange(w), r)
        best = 0.0
        for start in range(0, max(1, len(dec) - 200), 2):
            best = max(best, image_score(exp[10:190], dec[start : start + 180])["corr"])
            if best > 0.9:
                break
        res["replay"]["corr"] = round(best, 3)
    # consultation : historique, carte archivée affichée (couleur), retour au direct
    listing = st.archive_chart_list()
    res["history"] = len(listing)
    if listing:
        from wefax_station.qt.history import chart_row

        res["history_row"] = list(chart_row(*listing[0]))
        st.consult_archive(listing[0][0])
        app.processEvents()
        shown = win.chart._img
        res["consult"] = (
            shown is not None and shown.format() == shown.Format.Format_RGB888 and win.lbl_consult.isVisibleTo(win)
        )
        if len(sys.argv) > 3:
            win.grab().save(sys.argv[3])
        win.btn_live.click()
        app.processEvents()
        res["back_to_live"] = not st.pin_completed and not win.lbl_consult.isVisibleTo(win)
    res["loop_errors_after_replay"] = [f"{k[0]}: {k[1]} {k[2]}" for k in getattr(st, "_loop_errors", {})]
    if len(sys.argv) > 2:
        st.refresh_image_view()
        app.processEvents()
        win.grab().save(sys.argv[2])

    t_end = _time.time() + 40  # fermeture refusée pendant une connexion CAT (comme la version Tkinter)
    while (st.connection_busy or st.carrier_scan_active) and _time.time() < t_end:
        app.processEvents()
        _time.sleep(0.05)
    prefs = Path(st.config_path)
    t0 = prefs.stat().st_mtime if prefs.exists() else 0
    win.close()
    res["closed"] = bool(getattr(st, "closing", False)) and prefs.exists() and prefs.stat().st_mtime >= t0
    print(json.dumps(res, ensure_ascii=False))


if __name__ == "__main__":
    main()

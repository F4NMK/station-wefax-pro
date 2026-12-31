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
os.environ["WEFAX_NO_UPDATE_WATCH"] = "1"  # 2.31.2 — pas d'interrogation de GitHub pendant les essais


def main():
    faulthandler.dump_traceback_later(int(os.environ.get("ESSAI_QT_DELAI", "180")), exit=True)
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
    win.chips.option_buttons["auto_rf"].click()
    res["chip_toggles"] = (bool(st.auto_rf_loop_active) != before) and (
        win.chips.option_buttons["auto_rf"].isChecked() == bool(st.auto_rf_loop_active)
    )
    win.chips.option_buttons["auto_rf"].click()
    sharp0 = st._sharpness_mode()
    win.chips.option_buttons["sharpness"].click()
    res["sharpness_cycles"] = st._sharpness_mode() != sharp0 and win.chips.option_buttons["sharpness"].text().startswith("NETTETÉ")
    win.chips.option_buttons["sharpness"].click()
    win.chips.option_buttons["sharpness"].click()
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
    res["functions"] = exercise_all(st, win, app)  # 2.17.0 — chaque fonction des menus, hors écran
    res["loop_errors_after_functions"] = [f"{k[0]}: {k[1]} {k[2]}" for k in getattr(st, "_loop_errors", {})]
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
    state = {"busy": st.connection_busy, "scan": st.carrier_scan_active}
    win.close()
    res["closed"] = bool(getattr(st, "closing", False)) and prefs.exists() and prefs.stat().st_mtime >= t0
    res["close_state"] = dict(state, closing=bool(getattr(st, "closing", False)), prefs=prefs.exists(),
                              fresh=prefs.exists() and prefs.stat().st_mtime >= t0)
    print(json.dumps(res, ensure_ascii=False))


SAMPLE_BULLETIN = (
    "ZCZCFQXX60 EDZW 140830\n"
    "DWD PINNEBERG SHIPPING FORECAST AND GALE WARNING\n"
    "ISSUED AT 140830 UTC\n"
    "GALE WARNING IN EFFECT FOR GERMAN BIGHT AND DOGGER.\n"
    "GENERAL SYNOPSIS: LOW PRESSURE 986 HPA OVER NORTH SEA MOVING NE RAPIDLY AND DEEPENING.\n"
    "FORECAST FOR GERMAN BIGHT AND FISHER:\n"
    "WIND SW TO W 28 TO 34 KT (7 TO 8 BFT), VEERING NW LATER, GUSTS 45 KT.\n"
    "SEA STATE ROUGH TO VERY ROUGH, SWELL 4.0 M.\n"
    "NNNN\n"
)


def exercise_all(st, win, app):
    """2.17.0 — essaie chaque fonction de la version Qt (menus, fenêtres, boutons) sans poste ni Internet.
    Renvoie {fonction: "ok" ou cause de l'échec}. Aucune fenêtre modale : hors écran, les messages vont au journal."""
    import numpy as np

    out = {}

    def run(name, fn):
        try:
            r = fn()
            app.processEvents()
            out[name] = "ok" if r is not False else "refusé"
        except Exception as exc:  # résultat de l'essai
            import traceback

            out[name] = f"{exc!r} @ {traceback.format_exc().strip().splitlines()[-3].strip()[:120]}"

    def expect(cond, why):
        if not cond:
            raise AssertionError(why)
        return True

    menus = [a.text() for a in win.menuBar().actions()]
    run("menus", lambda: expect(menus == ["Réception", "Cartes", "Affichage", "Bulletins", "Réglages", "Aide"]
                                and len(win.actions) >= 40, f"{menus} {len(win.actions)}"))
    run("mode de réception", lambda: (st.set_reception_mode("WEFAX"), expect(st.reception_mode() == "WEFAX", "WEFAX"),
                                      st.set_reception_mode("HYBRIDE"), expect(st.reception_mode() == "HYBRIDE", "HYBRIDE")))

    def stations():
        d = win.open_stations()
        from wefax_station.core.stations import RTTY_WEATHER_STATIONS, WEFAX_STATIONS

        expect(d.table.rowCount() == len(WEFAX_STATIONS) + len(RTTY_WEATHER_STATIONS), "lignes du tableau")
        expect(st.tune_station("DDK3") is False, "accord refusé sans poste")
        d.close()

    run("stations et choix de fréquence", stations)
    run("qualité par heure", lambda: (expect("Qualité de VOS cartes" in win.open_quality().txt.toPlainText(), "texte"),
                                      win.dialogs["quality"].close()))
    run("diagnostics", lambda: (expect("Station WEFAX PRO" in win.open_diagnostics().txt.toPlainText(), "texte"),
                                win.dialogs["diagnostics"].close()))

    def settings():
        d = win.open_settings("RADIO")
        for tab in ("IMAGE", "METEO", "PLAN", "RADIO"):
            d.select(tab)
            app.processEvents()
        v0 = st.fft_notch_var.get()
        d._restoration("fft_notch_var")
        d._restoration("fft_notch_var")
        expect(st.fft_notch_var.get() == v0, "lissage")
        sharp0 = st._sharpness_mode()
        d.g_sharp.button(2).click()
        expect(st._sharpness_mode() == "ROBUSTE", "netteté")
        d.g_sharp.button(["AUTO", "DETAIL", "ROBUSTE"].index(sharp0)).click()
        d.obs_fields["Pression hPa"].setText("1013")
        expect(st.operator_observation_form().get("Pression hPa") == "1013", "observations")
        # 2.22.1 — installation neuve : aucune position par défaut, rien n'est calculé ; locator saisi → position
        expect(d.e_lat.text() == "" and st.hybrid_arbiter.compute_outlook().get("no_position"),
               "position non renseignée au premier lancement")
        d.e_rad.setText("400")
        d.e_loc.setText("JN33MN")
        expect(d.save_plan() and int(st.hybrid_arbiter.plan["radius_km"]) == 400 and st.hybrid_arbiter.plan["qth_set"]
               and d.e_lat.text() == "43.56" and d.e_loc.text() == "", "plan de réception (locator)")
        # 2.24.0 — accueil du premier lancement : position réglée ci-dessus, locator faux refusé sans rien changer
        from wefax_station.qt.welcome import WelcomeDialog

        wd = WelcomeDialog(st, win)
        wd.e_call.setText("")
        wd.e_loc.setText("ZZ99")
        expect("position" not in st.setup_missing() and wd.save() is False and "Locator" in wd.l_err.text()
               and st.hybrid_arbiter.plan["locator"] == "JN33MN", "accueil : locator faux refusé")
        wd.reject()
        # 2.29.0 — secteur délimité (département + zone tracée), station météo (essai d'un fichier), vigilance
        d.e_depts.setText("06 Alpes-Maritimes")
        d.e_margin.setText("60")
        d.e_zone.setText("43.5, 6.9 ; 43.95, 7.1 ; 43.75, 7.55")
        expect(d.save_plan() and len(st.hybrid_arbiter.plan["secteurs"]) == 2 and st.hybrid_arbiter.plan["marge_km"] == 60
               and "Alpes-Maritimes" in d.l_sector.text(), "secteur délimité")
        z = st.analysis_zone()
        expect(z.get("sector") is not None and z["radius"] == 60, "zone d'analyse = secteur")
        rt = TMP / "realtime.txt"
        rt.write_text("19/12/26 08:50:00 9.4 81 6.3 18.0 22.0 315 0.0 1.2 1012.4 NW 3 km/h C hPa mm 12.3 -0.5",
                      encoding="utf-8")
        d.e_ws.setText(str(rt))
        d._ws_test()
        expect("1012.4 hPa" in d.l_ws.text(), "station météo : essai")
        d.e_depts.setText("")
        d.e_zone.setText("")
        d._clear_zones()
        expect(d.save_plan() and not st.hybrid_arbiter.plan["secteurs"], "secteur retiré")
        # 2.30.0 — veille APRS (poste non relié : refusée, raison dite) et second récepteur
        d.k_aprs.setChecked(True)
        d._aprs_save()
        expect(st.hybrid_arbiter.plan.get("aprs_veille") is True and "non relié" in d.l_aprs.text(), "veille APRS")
        d.k_aprs.setChecked(False)
        d._aprs_save()
        d._rx2_test()
        expect("Second récepteur" in d.l_rx2.text(), "second récepteur")
        d.sync()
        d.close()

    run("réglages (4 onglets)", settings)

    def side_column():
        # 2.24.1 — titre du spectre avec un long nom d'entrée audio Windows : la colonne de droite ne déborde plus
        from PySide6.QtCore import QPoint
        from PySide6.QtWidgets import QPushButton

        long_title = "SPECTRE BF [WEFAX 120 RPM · 1500N / 2300B] (1: Microphone (Realtek(R) Audio) — USB Audio CODEC)"
        for mode in ("standard", "radioamateur"):
            win.set_presentation(mode, save=False)
            win.lbl_spectrum.setText(long_title)
            app.processEvents()
            vp, inner = win.side_box.viewport(), win.side_box.widget()
            cut = [b.text() for b in inner.findChildren(QPushButton)
                   if b.isVisible() and b.mapTo(vp, QPoint(b.width(), 0)).x() > vp.width()]
            lab = win.lbl_spectrum  # le rafraîchissement de la station peut réécrire le titre entre-temps
            expect(inner.minimumSizeHint().width() <= vp.width() and not cut
                   and lab.toolTip() == lab.full_text() and lab.fontMetrics().horizontalAdvance(lab.text()) <= lab.width(),
                   f"colonne de droite ({mode}) : {cut} {inner.minimumSizeHint().width()}/{vp.width()}")
        win.set_presentation("standard", save=False)

    run("colonne de droite (titre long)", side_column)

    def propagation():
        # 2.26.0 — fenêtre Prévision de propagation (position du plan réglée plus haut : JN33MN)
        d = win.open_propagation()
        app.processEvents()
        expect(d.chart.data is not None and len(d.chart.data["times"]) > 90 and "DWD" in d.text.toPlainText()
               and "Fréquence conseillée" in d.text.toPlainText(), "prévision affichée")
        for i in range(d.combo.count()):
            d.combo.setCurrentIndex(i)
            app.processEvents()
        d.grab()
        d.close()

    run("prévision de propagation", propagation)

    def text_fit():
        # 2.33.3 — texte dessiné qui tient dans sa case (le 20/12, « abilité D · mesurée 33 % (12 » dans la frise
        # des 12 prochaines heures) et libellés du bandeau raccourcis par « … »
        from PySide6.QtCore import QRectF
        from PySide6.QtGui import QFont, QFontMetricsF, QImage, QPainter

        from wefax_station.qt.textfit import ElidedLabel, fit_text

        img = QImage(400, 100, QImage.Format_ARGB32)
        p = QPainter(img)
        f = QFont(p.font())
        f.setPointSizeF(10)
        p.setFont(f)
        full = "fiabilité D · mesurée 33 % (12)"
        alts = [full, "fiabilité D · 33 % (12)", "D · 33 % (12)"]
        wide = fit_text(p, QRectF(0, 0, QFontMetricsF(f).horizontalAdvance(full) + 10, 20), full)
        narrow = fit_text(p, QRectF(0, 0, QFontMetricsF(f).horizontalAdvance(alts[1]) + 4, 20), alts)
        tiny = fit_text(p, QRectF(0, 0, 30, 20), alts)
        kept = p.font().pointSizeF() == 10
        p.end()
        expect(wide == "plein" and narrow in ("plein", "réduit") and tiny == "abrégé" and kept,
               f"case : {wide} / {narrow} / {tiny} / police rendue {kept}")
        lab = ElidedLabel("Ensuite : 11:11 carte altitude 850 hPa [DDK3] · 11:15 Bulletin Méditerranée orientale")
        lab.resize(160, 20)
        lab.show()
        app.processEvents()
        lab.hide()
        expect(lab.text().endswith("…") and lab.toolTip().startswith("Ensuite"), f"libellé : {lab.text()!r}")
        for w in win.findChildren(ElidedLabel):
            expect(w.sizeHint().width() == 0, "un libellé raccourci n'impose pas sa largeur")

    run("texte dans sa case", text_fit)

    def lighter_menus():
        # 2.34.0 — menus et réglages allégés : rien ne disparaît, tout reste accessible
        titles = [a.text() for a in win.menuBar().actions()]
        expect("Winlink" not in titles and len(titles) == 6, f"menus : {titles}")
        for key in ("winlink", "wl_message", "noise_tests", "aprs_test", "diag", "csv", "archive_dir", "help_ind", "desk", "last"):
            expect(key in win.actions, f"commande de menu absente : {key}")
        keys = [a.shortcut().toString() for a in win.actions.values() if a.shortcut().toString()]
        expect(len(keys) == len(set(keys)) and {"Ctrl+B", "Ctrl+L"} <= set(keys), f"raccourcis : {keys}")
        win.open_settings("PLAN")
        app.processEvents()
        d = win.dialogs["settings"]
        folds = d.folds
        expect({"Veille APRS", "Stations texte", "Second récepteur"} <= set(folds), f"sections : {list(folds)}")
        f = folds["Stations texte"]
        before = f.is_open
        f.head.click()
        expect(f.is_open != before and f.box.isHidden() == before, "section repliable")
        f.head.click()
        d.close()
        titles = [r[0] for r in st.quality_rows()]
        expect("Stabilité" in titles and len(titles) == 5, f"mesures : {titles}")

    run("menus et réglages allégés", lighter_menus)

    def tables():
        # 2.34.0 — colonnes assez larges à 125 % (« compl… », « 1388… » chez F4NMK) ; l'historique s'ouvre
        from wefax_station.qt.history import HistoryDialog
        from wefax_station.qt.textfit import RoomyDelegate

        h = HistoryDialog(st, win)
        h.show()
        app.processEvents()
        expect(isinstance(h.table.itemDelegate(), RoomyDelegate), "historique : colonnes élargies")
        h.close()
        win.open_bulletin_desk()
        app.processEvents()
        d = next(x for x in win.dialogs.values() if hasattr(x, "table") and hasattr(x, "included"))
        expect(isinstance(d.table.itemDelegate(), RoomyDelegate), "réceptions : colonnes élargies")
        d.close()

    run("tableaux : colonnes assez larges", tables)

    def rig_check_window():
        # 2.35.0 — essai du poste : fenêtre ouverte, refus clair sans poste connecté, rien de lancé
        d = win.open_rig_check()
        app.processEvents()
        from PySide6.QtWidgets import QPushButton
        launch = next(b for b in d.findChildren(QPushButton) if "Lancer" in b.text())
        launch.click()
        app.processEvents()
        expect("non commencé" in d.txt.toPlainText() and not st.carrier_scan_active, "refus expliqué sans poste")
        d.close()

    run("essai du poste", rig_check_window)

    def install_window():
        # 2.46.0 — chasse au parasite : mesure de départ, débranché, rebranché, verdict au journal, poste rendu à la fermeture
        d = win.open_qrm_hunt()
        expect("Pas de mesure" in d.level.text() and not d.b_off.isEnabled(), "chasse au parasite : rien sans son du poste")
        d.timer.stop()
        saved_log, lines = st.log_event, []
        st.log_event = lines.append
        t = __import__("time").monotonic()  # 2.52.0 — « 5000.0 » échouait sur un ordinateur allumé depuis plus de 83 min
        try:
            for phase, db in (("avant", 7.0), ("coupe", 1.0), ("remis", 7.0)):
                clock = __import__("time").monotonic
                if phase != "avant":
                    d.name.setEditText("Box Internet")
                    (d.hunt.unplug(t, d.name.currentText()) if phase == "coupe" else d.hunt.replug(t))
                for k in range(9):
                    t += 4.6
                    d._opened = t
                    d.tick(t, {"db": db + 0.2 * (k % 3), "gain_db": 2.0, "khz": 3855.0, "usable": True, "why": ""})
                if phase == "avant":
                    expect(d.b_off.isEnabled() and not d.b_on.isEnabled(), "prêt après la mesure de départ")
                if phase == "coupe":
                    expect("Rebranchez" in d.step.text() and d.b_on.isEnabled(), "baisse vue : rebrancher demandé")
            app.processEvents()
            if os.environ.get("ESSAI_QT_IMAGES"):
                d.grab().save(os.path.join(os.environ["ESSAI_QT_IMAGES"], "parasite.png"))
            expect("C'est lui" in d.table.toPlainText() and any("Box Internet" in x for x in lines) and st.qrm_hold_until > clock() - 1,
                   "coupable désigné et noté au journal")
        finally:
            st.log_event = saved_log
        # 2.48.0 — une seule fenêtre pour les essais de bruit : quitter l'onglet rend le poste et garde les essais faits
        host = win.dialogs["noise_tests"]
        expect(host.tabs.count() == 3 and win.open_install_tests() is host.install and st.qrm_hold_until == 0.0
               and not d.timer.isActive(), "onglet quitté : poste rendu à l'automatisme")
        expect(win.open_qrm_hunt() is d and len(d.hunt.trials) == 1 and d.timer.isActive(), "retour sur l'onglet : essais gardés")
        host.select("NR")
        host.run_nr()
        expect("non commencé" in host.nr_status.text(), "essai du NR refusé sans poste")
        if os.environ.get("ESSAI_QT_IMAGES"):
            for which in host.ORDER:
                host.select(which)
                app.processEvents()
                host.grab().save(os.path.join(os.environ["ESSAI_QT_IMAGES"], f"bruit_{which}.png"))
        host.close()
        expect(st.qrm_hold_until == 0.0 and not d.timer.isActive(), "fenêtre fermée : poste rendu à l'automatisme")
        # 2.39.0 — essais de l'installation : montage noté après coup, refus clair sans poste, comparaison affichée
        from datetime import datetime, timezone
        from wefax_station.qt.install_view import parse_since
        from wefax_station.radio import install_test as it

        def fake(label, minute, noise):
            rel = [{"tour": n, "type": k, "zone": z, "id": i, "khz": f, "raw": [v] * 6} for n in (1, 2) for k, z, i, f, v in
                   [("bruit", z, "", f, noise) for z, fs in it.NOISE_ZONES for f in fs]
                   + [("station", z, i, f, 125) for i, f, z in it.STATIONS]]
            return {"t": f"2026-12-25T10:{minute:02d}:00+00:00", "label": label, "poste": "IC-705", "version": "x", "s9": 120,
                    "conditions": {"preampli": 1, "gain_rf": 255, "mode": "USB-D", "filtre": "FIL1"}, "releves": rel}

        t = datetime(2026, 12, 25, 12, 0, tzinfo=timezone.utc)
        expect(parse_since("11h05", t).hour == 11 and parse_since("24/12 15:20", t).day == 24
               and parse_since("23:00", t).day == 24 and parse_since("") is None, "heure de pose comprise")
        d = win.open_install_tests()
        expect(d.tuner.isVisible() and "BYPASS" in d.tuner.text(), "rappel de l'accordeur en BYPASS")
        d.label.setEditText("sans choke")
        d.since.setText("00:01")
        d.declare()
        expect(st.install_label() == "sans choke" and not d.since.text(), "montage noté avec son heure")
        d.measure()
        expect("non commencé" in d.status.text() and not st.carrier_scan_active, "mesure refusée sans poste")
        # 2.39.1 — moment occupé : attente puis départ seul, passage en force refusé si une carte est en cours
        from wefax_station.core import self_update as su
        keep, r = su.can_update_now, st.radio
        state, started = {"why": "carte prévue dans 1 min"}, []
        flags = (r.port_open, r.handshake_ok)
        saved_start = it.InstallTest.start
        try:
            su.can_update_now = lambda s, m=None: ((m == 0 and "prévue" in state["why"]) or not state["why"], state["why"])
            r.port_open = r.handshake_ok = True
            it.InstallTest.start = lambda self, force=False: (not self.blocked(force) and (started.append(force) or False)) or bool(
                setattr(self, "message", self.blocked(force)))
            d._launch()
            expect(not d.choice.isHidden() and not d.b_force.isHidden(), "choix proposé avant une carte")
            state["why"] = "carte en cours (ligne 41)"
            d._launch()
            expect(d.b_force.isHidden(), "carte en cours jamais coupée")
            d.wait()
            expect(d.waiter.isActive() and "En attente" in d.status.text() and not started, "attente d'un créneau")
            state["why"] = ""
            d._try()
            expect(not d.waiter.isActive() and started == [False], "mesure lancée dès que possible")
        finally:
            su.can_update_now, it.InstallTest.start = keep, saved_start
            r.port_open, r.handshake_ok = flags
            d.choice.hide()
        for m in (fake("sans choke", 5, 80), fake("choke simple", 20, 55)):
            st.add_install_measure(m)
        d.reload()
        for i in range(4):
            d.tabs.setCurrentIndex(i)
            app.processEvents()
        d.tabs.setCurrentIndex(1)
        app.processEvents()
        expect("Gain réel" in d.v_cmp.toPlainText() and d.list.count() == 2 and "DDK3" in d.v_raw.toPlainText()
               and "Bruit" in d.v_one.toPlainText(), "comparaison de deux montages")
        win.dialogs["noise_tests"].close()
        st._install_path().unlink(missing_ok=True)
        st.__dict__.pop("_install_cache", None)

    run("essais de l'installation", install_window)

    def text_layout():
        # 2.27.4 — bulletin texte en cours : le téléscripteur s'agrandit, puis reprend sa hauteur
        arb = st.hybrid_arbiter
        saved = arb.active_pipeline
        h0 = win.dock_teleprinter.height()
        try:
            arb.active_pipeline = "RTTY"
            st.refresh_signal_views()
            app.processEvents()
            h1 = win.dock_teleprinter.height()
            arb.active_pipeline = "WEFAX"
            st.refresh_signal_views()
            app.processEvents()
            h2 = win.dock_teleprinter.height()
        finally:
            arb.active_pipeline = saved
        expect(h1 > h0 + 40 and abs(h2 - h0) <= 6, f"téléscripteur {h0} → {h1} → {h2} px")

    run("téléscripteur agrandi pendant un bulletin", text_layout)

    def image_tools():
        n = 400
        st.raw_wefax_img[:n] = st.reference_sim_chart[:n]
        st.processed_wefax_img[:n] = st.reference_sim_chart[:n]
        st.rx_current_line = n
        path = TMP / "export_essai.png"
        expect(win.export_png(str(path)) and path.is_file(), "export PNG")
        win.auto_geometry()
        st.rotate_view(1)
        st.rotate_view(-1)
        g = win.geometry_dialog()
        g.margin.setValue(12)
        g.show_preview()
        cpath = TMP / "copie_corrigee.png"
        g.save(str(cpath))
        expect(cpath.is_file() and cpath.with_suffix(".json").is_file(), "copie corrigée")
        g.close()
        st.show_live_view()
        st.rx_current_line = 0
        st.saved_generation = st.generation

    run("outils de la carte (export, recalage, géométrie, rotation)", image_tools)

    def web_chart():
        planner = st.schedule_planner
        cut = planner.network_cut_off_manual
        planner.set_manual_network_cutoff(True)
        expect(st.download_web_chart() is False, "Internet coupé : rien n'est tenté")
        planner.set_manual_network_cutoff(cut)
        st.show_web_chart(np.full((300, 400), 200, np.uint8), "essai")
        app.processEvents()
        expect(win.lbl_consult.isVisibleTo(win) and "Carte Internet" in win.lbl_consult.text(), "bandeau")
        st.show_live_view()

    run("carte Internet (consultation)", web_chart)
    win.toggle_dashboard(True)
    win.toggle_dashboard(False)
    run("tableau de bord replié / déplié", lambda: expect(win.side_box.isVisibleTo(win), "colonne"))

    def teleprinter():
        arb = st.hybrid_arbiter
        if not arb.rtty_session_start_utc:
            arb.rtty_session_start_utc = arb.workspace.begin_document_reception()
        d = win.open_teleprinter()
        before = len([x for x in st.desk_documents(hours=24) if x["kind"] != "Carte WEFAX"])
        for i in range(0, len(SAMPLE_BULLETIN), 40):  # texte reçu par morceaux, comme en réception
            st.append_bulletin_text(SAMPLE_BULLETIN[i : i + 40])
        app.processEvents()
        docs = [x for x in st.desk_documents(hours=24) if x["kind"] != "Carte WEFAX"]
        expect(len(docs) == before + 1, f"bulletin archivé à son NNNN ({before} → {len(docs)})")
        expect("GALE WARNING" in win.txt_teleprinter.toPlainText(), "téléscripteur")
        d.refresh_archive()
        expect(d.show_document(docs[0]["id"]) and "GALE" in d.t_orig.toPlainText(), "lecture du bulletin archivé")
        expect(len(d.t_trad.toPlainText()) > 50, "lecture en français")
        d.show_live()
        d.e_search.setText("GALE")
        d.refresh_archive()
        expect(len(d.docs) >= 1, "recherche")
        d.close()

    run("téléscripteur et bulletins reçus (archivage au NNNN)", teleprinter)

    def desk():
        d = win.open_bulletin_desk()
        d.refresh()
        d.compile()
        txt = d.text.toPlainText()
        full = st.compose_desk_bulletin([x for x in d.docs.values() if x["id"] in d.included])  # 2.51.0 — la fenêtre montre le court
        expect("BULLETIN MÉTÉO MARINE" in txt and "L'ESSENTIEL" in txt and "B. BULLETINS TEXTE REÇUS" in full, "bulletin compilé")
        bpath = TMP / "bulletin_essai.txt"
        expect(d.save(str(bpath)) and bpath.read_text(encoding="utf-8").startswith("BULLETIN"), "bulletin enregistré")
        expect("RÉCEPTIONS DES DERNIÈRES 24 H" in d.stats.toPlainText(), "statistiques")
        d.close()

    run("Météo & bulletin (compilation, enregistrement, statistiques)", desk)
    run("rapport en un clic", lambda: expect(Path(str(win.one_click_report())).is_file(), "fichier du rapport"))

    def winlink_message():  # 2.29.0
        st.adrasec_var.set(True) if hasattr(st, "adrasec_var") else None
        d = win.open_winlink_message()
        app.processEvents()
        expect(d.msg is None or ("Objet" in d.l_head.text() and d.txt.toPlainText()), "message préparé")
        d.e_to.setText("F1ABC")
        d._save_to()
        expect(st.hybrid_arbiter.plan.get("winlink_destinataires") == "F1ABC", "destinataire enregistré")
        d.close()
        from wefax_station.qt.dialogs import ReportDoneDialog  # 2.31.0

        rep = Path(str(win.one_click_report()))
        rd = ReportDoneDialog(st, rep, win)
        expect(rep.name in rd.l_title.text() and rd.b_open.isEnabled(), "accès rapide au bulletin")
        rd.close()
        st.show_alert_banner("⛔ essai", notify=False)
        app.processEvents()
        expect(win.lbl_alert.isVisibleTo(win), "bandeau d'alerte")
        st.show_alert_banner(None)
        expect(not win.lbl_alert.isVisibleTo(win), "bandeau d'alerte retiré")
        r = st.radio  # 2.53.0 — VFO déplacé à la main
        keep = r.port_open, r.handshake_ok, r.actual_dial_khz, r.dial_target_khz
        r.port_open, r.handshake_ok, r.actual_dial_khz, r.dial_target_khz = True, True, 3853.0, 3853.1
        st.refresh_vfo_moved()
        expect(win.vfo_bar.isVisibleTo(win) and "3 853,00 kHz au lieu de 3 853,10" in win.lbl_vfo_moved.text()
               and "3 853,10" in win.btn_vfo_restore.text(), "VFO déplacé : bonne fréquence affichée")
        win.btn_vfo_keep.click()
        expect(not win.vfo_bar.isVisibleTo(win) and r.dial_target_khz == 3853.0, "VFO déplacé : Garder")
        r.port_open, r.handshake_ok, r.actual_dial_khz, r.dial_target_khz = keep
        st.refresh_vfo_moved()
        st.show_update_indicator({"behind": 3, "subjects": ["2.31.2 — essai"]})  # 2.31.2
        app.processEvents()
        expect(win.btn_update.isVisibleTo(win) and "3" in win.btn_update.text(), "voyant mise à jour")
        st.show_update_indicator(None)
        expect(not win.btn_update.isVisibleTo(win), "voyant mise à jour éteint")
        st.radio.actual_nr = True
        st._refresh_vfo_now() if hasattr(st, "_refresh_vfo_now") else None
        app.processEvents()
        expect("NR" in win.vfo.radio_chips.text() if hasattr(win, "vfo") else True, "NR dans le bandeau")
        st.radio.actual_nr = False
        # 2.31.4 — rotation en consultation : la vue tourne, la carte archivée et la réception gardent leur sens
        import numpy as _np
        st.completed_rgb = _np.zeros((300, 200, 3), _np.uint8)
        st.consult_last_chart()
        rq = st.rotation_quarters
        st.rotate_view(1)
        app.processEvents()
        turned = (win.chart._img.width(), win.chart._img.height()) == (300, 200)
        exp = st.chart_image_for_export().shape[:2] == (200, 300)
        st.rotate_view(-1)
        expect(turned and exp and st.rotation_quarters == rq and st.completed_rgb.shape[:2] == (300, 200),
               "rotation d'une carte consultée")
        st.show_live_view()

    run("message Winlink du bulletin, bandeau d'alerte (2.28-2.29)", winlink_message)

    def sources():
        d = win.open_sources()
        d.fill()
        st.refresh_sources_window()
        st.close_sources_window()

    run("sources officielles des programmes", sources)

    def winlink():
        d = win.open_winlink()
        r = d.show_request()
        expect("saildocs" in r.txt.toPlainText().lower() and r.line, "demande GRIB")
        r.close()
        i = d.show_install()
        expect("Diagnostic" in i.txt.toPlainText(), "diagnostic de l'installation")
        i.close()
        g = d.show_received()
        expect("GRIB" in g.txt.toPlainText(), "GRIB reçus")
        g.close()
        gw = {"call": "TEST", "grid": "JN33", "dist_km": 400.0, "bearing": 270.0, "dial_khz": 7101.0, "center_khz": 7102.5,
              "modes": ["VARA HF"]}
        st.show_winlink_session(gw)
        app.processEvents()
        expect(win.lbl_winlink.isVisibleTo(win), "bandeau de session")
        st.show_winlink_session(None)
        expect(not win.lbl_winlink.isVisibleTo(win), "bandeau retiré")
        d.close()

    run("Winlink (assistant, demande GRIB, installation, GRIB reçus, bandeau)", winlink)

    def help_():
        d = win.open_help("scan")
        expect(d.current == "scan" and "Scan" in d.body.toPlainText(), "rubrique")
        d.search.setText("marge")
        expect(0 < len(d.keys) < len(d.topics), "recherche")
        d.show_topic("apt")
        d.close()
        about = win.open_about()
        from PySide6.QtGui import QDesktopServices
        from wefax_station.qt import dialogs as qd

        opened, real_open = [], QDesktopServices.openUrl
        QDesktopServices.openUrl = staticmethod(lambda u: opened.append(u.toString()) or True)  # aucun navigateur ouvert
        try:
            expect(not opened, "rien ne s'ouvre sans clic")
            about.b_donate.click()
        finally:
            QDesktopServices.openUrl = real_open
        expect(opened == [qd.DONATE_URL] and not about.b_donate.isDefault(), f"lien de don : {opened}")
        about.close()

    run("aide et à propos", help_)
    run("relecture : arrêt sans relecture en cours", lambda: st._stop_replay("essai"))

    def display():  # 2.18.0
        win.dock_journal.close()  # croix du panneau, comme F4NMK
        app.processEvents()
        expect(not win.dock_journal.isVisibleTo(win), "journal fermé")
        win.actions["view_journal"].trigger()
        app.processEvents()
        expect(win.dock_journal.isVisibleTo(win), "journal remis par le menu Affichage")
        n = 300
        st.processed_wefax_img[:n] = st.reference_sim_chart[:n]
        st.rx_current_line = n
        st.refresh_image_view()
        from PySide6.QtCore import QPointF

        win.chart.set_zoom(3.0, QPointF(100, 100))
        expect(abs(win.chart.zoom - 3.0) < 1e-6, "zoom")
        win.chart.reset_view()
        expect(win.chart.zoom == 1.0, "carte entière")
        win.set_presentation("radioamateur", save=False)
        app.processEvents()
        st._refresh_vfo_now()
        expect("QTH " in win.vfo.radio_chips.text() and win.vfo.lbl_khz.text() == "kHz QRG"
               and win.quick.g_radio.title().startswith("TRX"), "présentation radioamateur")
        win.set_presentation("standard", save=False)
        expect(win.vfo.lbl_khz.text() == "kHz" and win.quick.g_radio.title() == "POSTE", "présentation standard")
        v0 = st.fft_notch_var.get()
        win.quick.b_smooth.click()
        win.quick.b_smooth.click()
        expect(st.fft_notch_var.get() == v0 and win.quick.b_smooth.isChecked() == v0, "lissage depuis le panneau")
        win.quick.display.button(1).click()
        expect(st.display_mode == "RAW", "image brute")
        win.quick.display.button(0).click()
        expect(st.display_mode == "PROCESSED", "image restaurée")
        expect(win.vfo.lbl_now.text() != "", "programme dans le bandeau")
        st.rx_current_line = 0
        st.saved_generation = st.generation

    run("affichage (journal remis, zoom, présentations, panneau de commandes, programme dans le bandeau)", display)

    def ham_and_screens():  # 2.19.0
        from PySide6.QtWidgets import QApplication, QDialog, QPushButton, QWidget

        from wefax_station.qt.app import fit_to_screen
        from wefax_station.qt.dialogs import MessageDialog, help_html
        from wefax_station.qt.ham_panel import STYLE_HAM
        from wefax_station.qt.widgets import STYLE, FlowLayout

        win.set_presentation("radioamateur", save=False)
        app.processEvents()
        st._refresh_vfo_now()
        lcd = win.vfo.ham.lcd
        expect(win.vfo.ham.isVisibleTo(win) and not win.vfo.std.isVisibleTo(win), "façade de transceiver affichée")
        expect(QApplication.instance().styleSheet() == STYLE_HAM and win.spectrum.theme["segmented"], "thème châssis")
        expect(abs(float(lcd.state.get("freq_khz", 0)) - float(st.radio.actual_freq_khz)) < 0.01
               and lcd.state.get("band"), "QRG et bande sur l'afficheur")
        names = [t for t, _on in lcd.annunciators()]
        expect("CAT" in names and any(n.startswith("AGC") for n in names), "annonciateurs")
        win.vfo.tick_clock()
        expect(win.vfo.ham.clock.now is not None, "horloge Z")
        # 2.20.0 — chute d'eau, logo, téléscripteur du bas, bandeau de consultation
        import numpy as np

        expect(win.waterfall.isVisibleTo(win) != win.vfo.ham.lcd.inline_wf, "chute d'eau : panneau ou afficheur")
        fr = np.linspace(0, 4000, 256)
        for i in range(5):
            win.waterfall.push({"freqs": fr, "psd_db": -80 + 30 * np.exp(-((fr - 1900) / 50) ** 2) + i, "markers": ()})
        expect(win.waterfall.rows is not None and win.waterfall.rows[0].max() > 0, "lignes de la chute d'eau")
        saved_adr = st.adrasec_var.get()
        st.adrasec_var.set(True)
        st._refresh_vfo_now()
        expect(win.vfo.ham.logo.isVisibleTo(win) and win.vfo.ham.logo.kind in ("adrasec", "adrasec_text", "personal"),
               "logo de la façade")
        st.adrasec_var.set(saved_adr)
        win.txt_teleprinter.append("RYRYRYRYRY\nZCZC 001\nGALE WARNING\nNNNN\n")
        expect("GALE WARNING" in win.txt_teleprinter.toPlainText(), "téléscripteur du bas")
        st.refresh_teleprinter_panel()
        expect(win.txt_teleprinter.lbl_state.text() != "", "en-tête du téléscripteur")
        # 2.21.0 — bouton Bulletin météo, lecture mise en forme, S-mètre du bandeau standard
        win.btn_weather.click()
        app.processEvents()
        dk = win.dialogs.get("desk")
        expect(dk is not None and "BULLETIN" in dk.view.toHtml().upper() and dk.l_level.text() != "",
               "bulletin météo depuis l'écran d'accueil")
        dk.close()
        st._refresh_vfo_now()
        expect(hasattr(win.vfo, "signal_meter") and win.vfo.lbl_date is not None, "bandeau standard : S-mètre et date")
        win.show_consult("essai")
        shown = win.consult_bar.isVisibleTo(win)
        win.show_consult(None)
        expect(shown and not win.consult_bar.isVisibleTo(win), "bandeau de consultation")
        expect(win.vfo.ham.grab().width() > 0, "dessin de la façade")
        # 2.21.1 — logo à la hauteur de l'afficheur ; journal et téléscripteur côte à côte ; indicatif mis en valeur
        expect(abs(win.vfo.ham.logo.height() - win.vfo.ham.lcd.height()) <= 2, "logo cadré sur l'afficheur")
        dj, dt = win.dock_journal, win.dock_teleprinter
        expect(dj.isVisible() and dt.isVisible() and not dt.isFloating()
               and abs(dj.y() - dt.y()) <= 4 and dt.x() > dj.x() + dj.width() // 2, "bandeau du bas en deux colonnes")
        saved_call = win.vfo.callsign
        win.vfo.callsign = "F4XYZ"
        st._refresh_vfo_now()
        win.vfo.callsign = "F4XYZ"
        win.vfo.update_state(win.vfo._last_state)
        badge = not win.vfo.lbl_call.isHidden() and "F4XYZ" in win.vfo.lbl_call.text()
        win.vfo.callsign = ""
        win.vfo.update_state(win.vfo._last_state)
        expect(badge and win.vfo.lbl_call.isHidden(), "indicatif affiché seulement s'il est saisi")
        # 2.21.3 — la molette sur le sélecteur de mode (même avec le focus) ne change plus le mode
        from PySide6.QtCore import QPoint, QPointF, Qt
        from PySide6.QtGui import QWheelEvent
        cm = win.quick.c_mode
        mode_before, idx_before = st.hybrid_arbiter.requested_mode, cm.currentIndex()
        cm.setFocus()
        for _ in range(3):
            ev = QWheelEvent(QPointF(5, 5), QPointF(cm.mapToGlobal(QPoint(5, 5))), QPoint(0, 0), QPoint(0, -120),
                             Qt.NoButton, Qt.NoModifier, Qt.NoScrollPhase, False)
            QApplication.sendEvent(cm, ev)
            app.processEvents()
        expect(cm.currentIndex() == idx_before and st.hybrid_arbiter.requested_mode == mode_before,
               "molette sans effet sur le sélecteur de mode")
        # 2.22.0 — onglet du bulletin : frise 0-12 h et message de secours (même sans bulletin reçu)
        dk = win.open_bulletin_desk()
        app.processEvents()
        expect(dk.tabs.tabText(1).endswith("Les 12 prochaines heures") and dk.strip.grab().width() > 0
               and dk.msg.toPlainText().strip().endswith("Pas un avis officiel."), "frise 12 h et message de secours")
        # 2.51.0 — premier onglet : l'essentiel seul ; « Tout le détail » ajoute le reste
        short = dk.text.toPlainText()
        dk.c_detail.setChecked(True)
        app.processEvents()
        whole = dk.text.toPlainText()
        dk.c_detail.setChecked(False)
        app.processEvents()
        expect(dk.tabs.tabText(0) == "L'essentiel" and "L'ESSENTIEL" in short and "DÉTAIL" not in short and len(short.split("\n")) <= 20
               and "DÉTAIL" in whole.split("\n") and dk.text.toPlainText().startswith("BULLETIN") and "DÉTAIL" not in dk.text.toPlainText(),
               "bulletin court, détail à la demande")
        # 2.38.0 — onglet « Chez vous » : questions, réponse au clavier et à la liste, prévision refaite aussitôt
        arb_, z_ = st.hybrid_arbiter, st.hybrid_arbiter._qth_zone()
        arb_._qth_zone = lambda *a, **k: ((43.576, 7.019), z_[1], "essai", {"set": True})
        dk = win.open_local_forecast()
        loc = dk.local
        loc.cards["ciel"].boxes[0].setCurrentIndex(3)
        loc.cards["ciel"].send()
        loc.cards["pression"].edits[0].setText("1003,5")
        loc.cards["pression"].boxes[0].setCurrentIndex(1)
        loc.cards["pression"].send()
        no_alt = not loc.cards["pression"].error.isHidden()
        loc.cards["pression"].edits[1].setText("80")
        loc.cards["pression"].send()
        app.processEvents()
        expect(no_alt and loc.cards["pression"].error.isHidden() and abs(loc.fc["inputs"]["pression"] - 1013.1) < 0.6
               and loc.fc["inputs"]["ciel"] == 1 and "Pluie" in loc.view.toPlainText()
               and st._qt_obs.get("Pression hPa") == "1013" and dk.tabs.currentIndex() == dk.local_tab,
               "prévision chez vous : questions et calcul")
        w_ = loc.scroll.widget()
        expect(w_.minimumSizeHint().width() <= loc.scroll.viewport().width() + 2, "questions entières, sans coupure à droite")
        del arb_._qth_zone
        st._qt_obs.clear()
        dk.close()
        win.vfo.callsign = saved_call
        win.set_presentation("standard", save=False)
        expect(QApplication.instance().styleSheet() == STYLE and win.vfo.std.isVisibleTo(win), "retour au standard")
        # barre de boutons : abrégée sur fenêtre étroite, complète sinon
        import time as _time

        def settle(cond, limit_s=3.0):  # 2.30.0 — machine chargée (contrôle GitHub) : la mise en page peut tarder
            t_end = _time.monotonic() + limit_s
            while not cond() and _time.monotonic() < t_end:
                app.processEvents()
                _time.sleep(0.05)
            app.processEvents()

        win.resize(1000, 700)
        settle(lambda: win.bar_compact)
        compact = win.bar_compact and win.btn_history.text() == "🗂" and "Historique" in win.btn_history.toolTip()
        # largeur suffisante quelles que soient les polices du système (contrôle GitHub : polices plus larges)
        win.resize(max(1700, win._bar_needed_width() + 120), 950)
        settle(lambda: not win.bar_compact)
        expect(compact and not win.bar_compact and win.btn_history.text() == "🗂 Historique", "barre abrégée / complète")
        # fenêtre trop grande ramenée à l'écran ; boutons qui passent à la ligne
        d = QDialog(win)
        d.resize(5000, 4000)
        fit_to_screen(d)
        avail = (d.screen() or QApplication.primaryScreen()).availableGeometry()
        expect(d.width() <= avail.width() and d.height() <= avail.height(), "fenêtre ramenée à l'écran")
        holder = QWidget()
        flow = FlowLayout(holder)
        for i in range(8):
            flow.addWidget(QPushButton(f"Bouton {i}"))
        expect(flow.heightForWidth(200) > flow.heightForWidth(2000), "boutons à la ligne")
        m = MessageDialog("Indices", "ligne\n" * 80, "info", win)
        expect("ligne" in m.body.toPlainText(), "message long à défilement")
        html = help_html("Titre", "Intro\n• un\n• deux\nFin [[scan|Scan]]")
        expect("<li>un</li>" in html and 'href="help:scan"' in html, "aide en paragraphes et listes")

    run("façade radioamateur, barre adaptée à la largeur, fenêtres ramenées à l'écran (2.19.0)", ham_and_screens)

    def condensed():  # 2.32.0
        win.set_presentation("standard", save=False)
        win.resize(1900, 1000)
        app.processEvents()
        st.log_event("CAT_PROBE essai condensé")
        st.hybrid_arbiter.active_pipeline = "WEFAX"
        st.hybrid_arbiter.rtty_last_text_mono = 0.0  # aucun bulletin texte récent
        win.set_condensed(True, save=False)
        app.processEvents()
        st.refresh_signal_views()
        app.processEvents()
        expect(not win.btn_history.isVisibleTo(win) and win.btn_cards.isVisibleTo(win)
               and win.btn_cards.menu() is not None and len(win.btn_cards.menu().actions()) == 3, "bouton Cartes")
        expect("CAT_PROBE essai condensé" not in win.txt_log.toPlainText(), "journal sans lignes techniques")
        expect(len(win.bargraphs.rows) == 5, "une seule qualité (mode en cours)")
        expect(not win.dock_teleprinter.isVisible() or win.dock_teleprinter.isFloating(), "téléscripteur replié")
        win.set_presentation("radioamateur", save=False)
        app.processEvents()
        st.refresh_signal_views()
        lcd = win.vfo.ham.lcd
        if lcd.inline_wf:
            expect(lcd.split_spectrum and not win.spectrum.isVisibleTo(win), "spectre dans la façade")
        p0 = int(st.radio.actual_preamp or 0)
        win._annunciator_clicked("preamp")
        expect(int(st.radio.actual_preamp or 0) == (p0 + 1) % 3, "puce P.AMP cliquable")
        st._set_rf_preamp(p0)
        win.set_condensed(False, save=False)
        win.set_presentation("standard", save=False)
        app.processEvents()
        expect(win.btn_history.isVisibleTo(win) and not win.btn_cards.isVisibleTo(win)
               and win.dock_teleprinter.isVisible() and "CAT_PROBE essai condensé" in win.txt_log.toPlainText()
               and win.spectrum.isVisibleTo(win), "retour à l'affichage complet")

    run("affichage condensé : barre, journal, qualité, téléscripteur, façade radioamateur (2.32.0)", condensed)

    def stations_window():
        from wefax_station.qt.dialogs import STATION_COLUMNS, StationsDialog, short_station_cell

        arb = st.hybrid_arbiter
        saved = dict(arb.prop.entries)
        arb.prop.update("DDH3", 3855.0, "WEFAX", 50, True, "relevé 3 passages : 52 % utile, creux 8 %", source="veille")
        d = StationsDialog(st, win)
        d.show()
        app.processEvents()
        try:
            t = d.table
            for width in (1480, 1240, 1000):
                d.resize(width, d.height())
                app.processEvents()
                used = sum(t.columnWidth(c) for c in range(len(STATION_COLUMNS)))
                expect(t.horizontalScrollBar().maximum() == 0 and used <= t.viewport().width(), f"dix colonnes visibles à {width} px")
                last = len(STATION_COLUMNS) - 1
                expect(t.columnViewportPosition(last) + t.columnWidth(last) <= t.viewport().width(), f"colonne Spectre à {width} px")
            expect(t.item(0, 1).text() != "" and all(t.item(r, 3).toolTip() for r in range(t.rowCount())), "texte complet en infobulle")
        finally:
            d.close()
            arb.prop.entries.clear()
            arb.prop.entries.update(saved)
        expect(short_station_cell("station", "DWD Pinneberg (HF 4.5 MHz · Soir/Nuit Europe)") == "DWD Pinneberg (Soir/Nuit Europe)"
               and short_station_cell("forecast", "🔴 fermée (au-dessus de la MUF) · MUF 5.3 MHz · abs. 0 dB") == "🔴 fermée · MUF 5.3"
               and short_station_cell("forecast", "🟠 absorbée · MUF 9.0 MHz · abs. 12 dB").endswith("abs. 12 dB"), "textes raccourcis")

    run("résultats du scan : toutes les colonnes visibles sans défiler (2.42.0)", stations_window)

    def exit_guard():
        import subprocess

        codes = []
        st.start_exit_guard(75, "essai", delay_s=0.05, leave=codes.append).join(5)
        expect(codes == [75], "sortie forcée avec le code de mise à jour")
        expect(not getattr(st, "exit_guard", False), "garde inactive pendant les essais")
        # programme réellement bloqué (fil principal dans un appel qui ne rend pas la main) : il sort quand même
        prog = ("import sys, time; sys.path.insert(0, '.'); from wefax_station.qt.view import QtViewMixin as V; "
                "s = type('S', (), {'EXIT_GUARD_S': 0.5})(); V.start_exit_guard(s, 75, 'essai'); time.sleep(60)")
        rc = subprocess.run([sys.executable, "-c", prog], cwd=str(ROOT), timeout=40).returncode
        expect(rc == 75, f"programme bloqué : code {rc}")

    run("fermeture bloquée : sortie garantie, relance par le gardien (2.41.1)", exit_guard)
    return out


if __name__ == "__main__":
    main()

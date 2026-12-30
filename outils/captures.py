#!/usr/bin/env python3
"""Captures des fenêtres de l'interface Qt pour le guide illustré, sans poste radio ni écran.

Usage : python outils/captures.py DOSSIER_SORTIE [DOSSIER_JOUR [CARTE.png]]
DOSSIER_JOUR : une journée de réception (receptions/AAAA-MM-JJ), copiée dans un espace temporaire pour remplir les fenêtres.
CARTE.png : carte montrée à l'écran principal (par défaut la dernière de la journée). Rien n'est écrit dans la journée d'origine.
Après une nouvelle série : copier les images dans docs/img, puis python outils/construire_guide.py.
"""

import os
import shutil
import sys
import tempfile
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
TMP = Path(tempfile.mkdtemp(prefix="wefax_captures_"))
os.environ["LOCALAPPDATA"] = str(TMP)
os.environ["WEFAX_NO_UPDATE_WATCH"] = "1"
CALLSIGN, LOCATOR = "F4NMK", "IN89"  # exemple en Manche : zone couverte par les bulletins de la journée choisie


def main():
    out = Path(sys.argv[1] if len(sys.argv) > 1 else "captures")
    day = Path(sys.argv[2]) if len(sys.argv) > 2 else None
    chart = Path(sys.argv[3]).name if len(sys.argv) > 3 else None
    out.mkdir(parents=True, exist_ok=True)

    from wefax_station.storage import portable as P

    P.PortableWorkspaceManager._resolve_explicit_portable_root = lambda self: TMP / "StationWEFAXPro"
    P.default_portable_root = lambda: TMP / "StationWEFAXPro"
    from PySide6.QtCore import QEventLoop, QTimer
    from PySide6.QtWidgets import QApplication

    from wefax_station.qt.app import QtStationApp, StationWindow
    from wefax_station.qt.widgets import STYLE

    app = QApplication([])
    app.setStyleSheet(STYLE)
    win = StationWindow()
    st = QtStationApp(win)
    win.resize(1500, 880)
    win.show()

    def wait(seconds):
        loop = QEventLoop()
        QTimer.singleShot(int(seconds * 1000), loop.quit)
        loop.exec()

    def shot(name, widget, size=None):
        if size:
            widget.resize(*size)
        wait(0.7)
        pix = widget.grab()
        ok = pix.save(str(out / f"{name}.jpg"), "JPG", 88)
        print("capture" if ok else "ÉCHEC", name, pix.width(), "x", pix.height())

    st.operator_callsign_var.set(CALLSIGN)
    st._switch_operator_workspace25(CALLSIGN)
    wait(3)
    st.save_station_position(locator=LOCATOR)
    pick = None
    if day is not None:
        target = Path(st.portable_ws.reception_day_dir()).parent / day.name
        shutil.copytree(day, target, dirs_exist_ok=True, ignore=shutil.ignore_patterns("*.wav", "journaux"))
        st.portable_ws.rebuild_operator_index()
        charts = sorted((target / "cartes").glob("*_carte.png"))
        pick = next((p for p in charts if p.name == chart), charts[-1] if charts else None)
    wait(2)
    nc = st.hybrid_arbiter.compute_nowcast()
    if nc:
        st._sector_outlook_done(nc)
    if pick is not None:
        st.consult_archive(pick)
    st.refresh_signal_views()
    for _ in range(120):  # fin de la recherche du poste (aucun ici)
        if not st.connection_busy:
            break
        wait(0.5)
    win.txt_log.clear()
    shot("main", win)
    shot("vfo", win.vfo)
    shot("telemetry", win.side_box)
    if pick is not None:
        import cv2

        im = cv2.imread(str(pick))
        im = cv2.resize(im, (900, round(im.shape[0] * 900 / im.shape[1])), interpolation=cv2.INTER_AREA)
        cv2.imwrite(str(out / "carte_dwd.jpg"), im, [cv2.IMWRITE_JPEG_QUALITY, 85])
    win.set_presentation("radioamateur", save=False)
    shot("qt_radioamateur", win)
    win.set_presentation("standard", save=False)

    for name, tab in (("radio", "RADIO"), ("operateur", "METEO"), ("plan", "PLAN")):
        shot(name, win.open_settings(tab), (1000, 740))
    win.dialogs["settings"].hide()
    desk = win.open_bulletin_desk()
    shot("bulletin", desk, (1050, 720))
    shot("chez_vous", win.open_local_forecast(), (1050, 720))
    desk.hide()
    tele = win.open_teleprinter()
    wait(1)
    best = max(tele.docs.values(), key=lambda d: d.get("rel") or 0, default=None)  # le mieux reçu
    if best:
        tele.show_document(best["id"])
    shot("teleprinter", tele, (1150, 720))
    for name, opener, size in (("scan", win.open_stations, (1100, 560)), ("winlink", win.open_winlink, (900, 860)),
                               ("bruit", win.open_noise_tests, (1000, 700)), ("aide", win.open_help, (980, 640))):
        shot(name, opener(), size)
    os._exit(0)  # captures faites : la station temporaire n'a rien à enregistrer


if __name__ == "__main__":
    main()

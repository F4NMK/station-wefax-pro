"""Station WEFAX Pro — fenêtre Qt (PySide6), sur le même moteur que la version Tkinter (2.16.0).

L'application Qt réunit les mixins de logique (app/station_core.py, chart_stamp.py, operator_profile.py,
radio_link.py, scanner.py, reception.py, spectral_watch.py), sans aucun widget Tkinter, et la vue Qt
(qt/view.py) qui fournit les services d'affichage (INTERFACE.md, section 2).

Lancement : python -m wefax_station.qt
"""

import os
import sys

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (
    QApplication,
    QDockWidget,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QPlainTextEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from wefax_station.app.archive_access import ArchiveAccessMixin
from wefax_station.app.audio_recording import AudioRecordingMixin
from wefax_station.app.chart_stamp import ChartStampMixin
from wefax_station.app.operator_profile import OperatorProfileMixin
from wefax_station.app.radio_link import RadioLinkMixin
from wefax_station.app.reception import ReceptionMixin
from wefax_station.app.scanner import ScannerMixin
from wefax_station.app.spectral_watch import SpectralWatchMixin
from wefax_station.app.station_core import StationCoreMixin
from wefax_station.qt.view import QtViewMixin
from wefax_station.qt.widgets import STYLE, BargraphWidget, ChartView, SpectrumWidget, VfoHeader
from wefax_station.version import SOFTWARE_BRAND, SOFTWARE_VERSION


class StationWindow(QMainWindow):
    """Fenêtre principale : bandeau du poste, carte en cours, journal, téléscripteur, état de la réception."""

    def __init__(self):
        super().__init__()
        self.station = None
        self.setWindowTitle(f"{SOFTWARE_BRAND} {SOFTWARE_VERSION} — interface Qt (aperçu)")
        self.resize(1400, 900)
        central = QWidget()
        lay = QVBoxLayout(central)
        lay.setContentsMargins(6, 6, 6, 6)
        lay.setSpacing(6)

        self.vfo = VfoHeader()
        lay.addWidget(self.vfo)

        bar = QHBoxLayout()
        self.btn_connect = QPushButton("🔌 Connexion + scan")
        self.btn_rx = QPushButton("[ON] 🟢 Réception WEFAX")
        self.btn_rx.setCheckable(True)
        self.btn_auto = QPushButton("⟳ Auto")
        self.btn_auto.setStyleSheet("background:#b45309; color:#fff; font-weight:bold;")
        self.btn_auto.setToolTip("Rendre la main à l'automatique (choix de station ou pause de l'opérateur en cours)")
        self.btn_auto.setVisible(False)
        self.btn_archives = QPushButton("📂 Dossier des cartes")
        self.btn_rec = QPushButton("⏺ REC")
        self.btn_rec.setCheckable(True)
        self.btn_replay = QPushButton("▶ Rejouer un WAV…")
        self.btn_history = QPushButton("🗂 Historique")
        self.btn_last = QPushButton("🗺 Dernière carte")
        for b in (self.btn_connect, self.btn_rx, self.btn_auto, self.btn_rec, self.btn_replay, self.btn_history,
                  self.btn_last, self.btn_archives):
            bar.addWidget(b)
        bar.addStretch(1)
        self.lbl_daynight = QLabel("")
        self.lbl_net = QLabel("")
        self.lbl_snr = QLabel("SNR —")
        for w in (self.lbl_daynight, self.lbl_net, self.lbl_snr):
            w.setObjectName("badge")
            bar.addWidget(w)
        lay.addLayout(bar)

        self.lbl_programme = QLabel("")
        self.lbl_programme.setStyleSheet("color:#a7f3d0; font-size:9pt;")
        self.lbl_programme.setWordWrap(True)
        lay.addWidget(self.lbl_programme)

        consult = QHBoxLayout()
        self.lbl_consult = QLabel("")
        self.lbl_consult.setStyleSheet("background:#7c2d12; color:#fed7aa; padding:3px 8px; font-weight:bold;")
        self.btn_live = QPushButton("📡 Retour au direct")
        self.btn_live.setStyleSheet("background:#0e7490; color:#fff; font-weight:bold;")
        consult.addWidget(self.lbl_consult, 1)
        consult.addWidget(self.btn_live)
        self.lbl_consult.hide()
        self.btn_live.hide()
        lay.addLayout(consult)
        self.chart = ChartView()
        middle = QHBoxLayout()
        middle.addWidget(self.chart, 1)
        side = QVBoxLayout()
        side.setSpacing(4)
        self.lbl_spectrum = QLabel("SPECTRE BF")
        self.lbl_spectrum.setStyleSheet("color:#93c5fd; font-weight:bold; font-size:8pt;")
        side.addWidget(self.lbl_spectrum)
        self.spectrum = SpectrumWidget()
        side.addWidget(self.spectrum, 3)
        tl = QLabel("TÉLÉMÉTRIE")
        tl.setStyleSheet("color:#93c5fd; font-weight:bold; font-size:8pt;")
        side.addWidget(tl)
        self.bargraphs = BargraphWidget()
        side.addWidget(self.bargraphs, 3)
        side.addStretch(1)
        side_box = QWidget()
        side_box.setLayout(side)
        side_box.setFixedWidth(380)
        middle.addWidget(side_box, 0)
        lay.addLayout(middle, 1)

        st = QHBoxLayout()
        self.lbl_busy = QLabel("🟢 ARMÉ 120 RPM")
        self.lbl_stage = QLabel("Étape APT : PORTEUSE")
        self.lbl_counter = QLabel("")
        self.lbl_archive = QLabel("")
        self.lbl_audio = QLabel("")
        self.lbl_outlook = QLabel("")
        for w in (self.lbl_busy, self.lbl_stage, self.lbl_counter):
            st.addWidget(w)
        st.addStretch(1)
        for w in (self.lbl_outlook, self.lbl_archive):
            w.setStyleSheet("color:#94a3b8; font-size:8pt;")
            st.addWidget(w)
        lay.addLayout(st)
        self.setCentralWidget(central)

        self.txt_log = QPlainTextEdit()
        self.txt_log.setReadOnly(True)
        self.txt_log.setMaximumBlockCount(1500)
        dock = QDockWidget("Journal CAT / audio / scan", self)
        dock.setObjectName("journal")
        dock.setWidget(self.txt_log)
        self.addDockWidget(Qt.BottomDockWidgetArea, dock)

        self.txt_teleprinter = QPlainTextEdit()
        self.txt_teleprinter.setReadOnly(True)
        self.txt_teleprinter.setMaximumBlockCount(3000)
        self.dock_teleprinter = QDockWidget("Téléscripteur RTTY / NAVTEX", self)
        self.dock_teleprinter.setObjectName("teleprinter")
        self.dock_teleprinter.setWidget(self.txt_teleprinter)
        self.addDockWidget(Qt.RightDockWidgetArea, self.dock_teleprinter)
        self.dock_teleprinter.hide()  # affiché au début d'un bulletin RTTY / NAVTEX (show_teleprinter)
        self.statusBar().addPermanentWidget(self.lbl_audio)

        self._clock = QTimer(self)
        self._clock.timeout.connect(lambda: self.vfo.tick_clock())
        self._clock.start(1000)
        self.vfo.tick_clock()

    def attach(self, station):
        self.station = station
        self.vfo.option_clicked.connect(station._on_vfo_option)
        self.btn_connect.clicked.connect(lambda: station._one_click())
        self.btn_rx.clicked.connect(lambda: station._toggle_rx_decoding())
        self.btn_auto.clicked.connect(lambda: station._give_back_to_auto())
        self.btn_archives.clicked.connect(self._open_archives)
        self.btn_rec.clicked.connect(lambda: station._toggle_recording())
        self.btn_replay.clicked.connect(self._replay_dialog)
        self.btn_history.clicked.connect(self._history_dialog)
        self.btn_last.clicked.connect(lambda: station.consult_last_chart())
        self.btn_live.clicked.connect(lambda: station.show_live_view())

    def _history_dialog(self):
        from wefax_station.qt.history import HistoryDialog

        HistoryDialog(self.station, self).exec()

    def _replay_dialog(self):
        from PySide6.QtWidgets import QFileDialog

        st = self.station
        path, _ = QFileDialog.getOpenFileName(
            self, "Rejouer un enregistrement audio", str(st._recordings_dir()), "Audio WAV (*.wav);;Tous (*.*)"
        )
        if path:
            st._start_replay(path)

    def _open_archives(self):
        path = getattr(self.station, "archive_dir", "")
        try:
            if hasattr(os, "startfile"):
                os.startfile(path)  # Windows
            else:
                from PySide6.QtCore import QUrl
                from PySide6.QtGui import QDesktopServices

                QDesktopServices.openUrl(QUrl.fromLocalFile(str(path)))
        except Exception as exc:
            self.station.log_event(f"Dossier des cartes : {exc!r}")

    def closeEvent(self, event):
        s = self.station
        if s is not None and not getattr(s, "closing", False):
            if s.connection_busy:
                s.notify_warning("Connexion", "Attendre la fin de la connexion.")
                event.ignore()
                return
            if s.carrier_scan_active and not s.ask_yes_no("Scan", "Fermer pendant le scan ?"):
                event.ignore()
                return
            if s.rx_current_line > 25 and s.saved_generation != s.generation:
                s.finish_current_chart("Fermeture ; fragment")
            s.close_station()
            s._qt_closed = True
        event.accept()


class QtStationApp(
    StationCoreMixin,
    ChartStampMixin,
    ArchiveAccessMixin,
    AudioRecordingMixin,
    OperatorProfileMixin,
    RadioLinkMixin,
    ScannerMixin,
    ReceptionMixin,
    SpectralWatchMixin,
    QtViewMixin,
):
    """Station complète (même moteur que la version Tkinter) affichée dans une fenêtre Qt."""

    def __init__(self, window):
        self.window = window
        # 1. état initial (identique à la version Tkinter)
        self._init_state_help_and_workspace()
        self._init_state_geometry()
        self._init_state_reception()
        self._init_state_supervision()
        self._init_options()
        self._init_engine_state()
        self._init_audio_recording()
        window.attach(self)
        # 2. journal, feuille, programmes, préférences, espace de l'opérateur, services
        self._init_session_files()
        self.clear_sheet()
        self.rx_sheet_initialized_for_live = False
        self._init_schedules_and_preferences()
        self._init_operator_workspace_on_startup()
        self._init_station_services()
        self._switch_operator_workspace25(self.operator_callsign_var.get(), load_prefs=True)
        try:
            self.portable_ws.enforce_retention_and_quota()
        except Exception as exc:
            self.log_event("Archives : rétention non appliquée : " + repr(exc))
        self._set_wefax_protocol_stage("PORTEUSE")
        self.show_day_night()  # appelle aussi _sync_ui_from_hardware
        self.refresh_programme_view()
        self.refresh_image_view()
        self.log_event(
            f"🚀 {SOFTWARE_BRAND} {SOFTWARE_VERSION} — interface Qt (aperçu) prête : même moteur que la version "
            f"Tkinter ; archives {self.portable_ws.root_dir}"
        )
        # 3. toutes les tâches périodiques (mêmes délais que la version Tkinter)
        self.start_station_loops()


def main(argv=None):
    app = QApplication.instance() or QApplication(list(argv or sys.argv))
    app.setStyleSheet(STYLE)
    win = StationWindow()
    QtStationApp(win)
    win.show()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())

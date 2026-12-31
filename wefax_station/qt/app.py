"""Station WEFAX Pro — fenêtre Qt (PySide6), sur le même moteur que la version Tkinter (2.16.0 ; 2.17.0 : menus
et toutes les fenêtres secondaires).

L'application Qt réunit les mixins de logique (app/station_core.py, chart_stamp.py, operator_profile.py,
radio_link.py, scanner.py, reception.py, spectral_watch.py), sans aucun widget Tkinter, et la vue Qt
(qt/view.py) qui fournit les services d'affichage (INTERFACE.md, section 2).

Lancement : python -m wefax_station.qt
"""

from wefax_station.core.errors import note_swallowed
import os
import sys

from PySide6.QtCore import QEvent, QObject, Qt, QTimer, Signal
from PySide6.QtGui import QAction, QActionGroup, QKeySequence
from PySide6.QtWidgets import (
    QAbstractScrollArea,
    QAbstractSpinBox,
    QApplication,
    QComboBox,
    QSlider,
    QDialog,
    QScrollArea,
    QDockWidget,
    QSizePolicy,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QMenu,
    QPlainTextEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from wefax_station.app.aprs_watch import AprsWatchMixin
from wefax_station.app.install_watch import InstallWatchMixin
from wefax_station.app.local_ai import LocalAiMixin
from wefax_station.app.second_receiver import SecondReceiverMixin
from wefax_station.app.archive_access import ArchiveAccessMixin
from wefax_station.app.audio_recording import AudioRecordingMixin
from wefax_station.app.bulletin_compose import BulletinComposeMixin
from wefax_station.app.chart_stamp import ChartStampMixin
from wefax_station.app.operator_profile import OperatorProfileMixin
from wefax_station.app.radio_link import RadioLinkMixin
from wefax_station.app.reception import ReceptionMixin
from wefax_station.app.scanner import ScannerMixin
from wefax_station.app.spectral_watch import SpectralWatchMixin
from wefax_station.app.station_actions import RECEPTION_MODES, QSY_POLICIES, StationActionsMixin
from wefax_station.app.station_core import StationCoreMixin
from wefax_station.app.winlink_link import WinlinkLinkMixin
from wefax_station.qt.ham_panel import STYLE_HAM
from wefax_station.qt.view import QtViewMixin
from wefax_station.qt.widgets import (
    PRESENTATIONS,
    STYLE,
    THEMES,
    BargraphWidget,
    ChartView,
    ElidedLabel,
    OptionChips,
    SpectrumWidget,
    VfoHeader,
    WaterfallWidget,
)
from wefax_station.qt.tele_panel import TeleprinterPanel
from wefax_station.version import SOFTWARE_BRAND


def fit_to_screen(win, ratio_w=0.96, ratio_h=0.92):
    """2.19.0 — fenêtre jamais plus grande que l'écran (zone utile, barre des tâches exclue) et ramenée dedans."""
    screen = win.screen() or QApplication.primaryScreen()
    parent = win.parentWidget()
    if parent is not None and parent.screen() is not None:
        screen = parent.screen()
    if screen is None:
        return
    avail = screen.availableGeometry()
    # listes déroulantes aux libellés très longs : elles ne fixent plus la largeur de la fenêtre
    for combo in win.findChildren(QComboBox):
        if combo.minimumSizeHint().width() > 420:
            combo.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
            combo.setMinimumContentsLength(28)
            combo.setMinimumWidth(260)  # sinon la largeur mémorisée de la liste reste imposée
            combo.updateGeometry()
    if win.layout() is not None:
        win.layout().invalidate()
        win.layout().activate()
    w = min(win.width(), int(avail.width() * ratio_w))
    h = min(win.height(), int(avail.height() * ratio_h))
    if (w, h) != (win.width(), win.height()):
        win.resize(w, h)
    g = win.frameGeometry()
    x = min(max(g.x(), avail.x()), avail.right() - min(g.width(), avail.width()) + 1)
    y = min(max(g.y(), avail.y()), avail.bottom() - min(g.height(), avail.height()) + 1)
    if (x, y) != (g.x(), g.y()):
        win.move(x, y)


class ScreenFitter(QObject):
    """Toute boîte de dialogue qui s'ouvre est ramenée à la taille de l'écran (petits écrans, portables).

    2.21.3 — garde-molette : une liste déroulante fermée ne change JAMAIS de valeur à la molette (on l'ouvre
    d'un clic pour choisir) ; un champ numérique ou un curseur seulement s'il a été cliqué (focus). Sinon la
    molette fait défiler le panneau qui les contient. Nuit du 02 au 03/12 chez F4NMK : en faisant défiler le
    panneau de gauche, trois crans passés sur le sélecteur de mode (qui gardait le focus d'un choix fait à
    19:25) ont mis la station en MANUEL de 21:17 à 06:30 UTC, sans aucune carte."""

    WHEEL_GUARDED = (QComboBox, QAbstractSpinBox, QSlider)

    def eventFilter(self, obj, event):
        et = event.type()
        if et == QEvent.Wheel and isinstance(obj, self.WHEEL_GUARDED) and (
            isinstance(obj, QComboBox) or not obj.hasFocus()
        ):
            p = obj.parentWidget()
            while p is not None and not isinstance(p, QAbstractScrollArea):
                p = p.parentWidget()
            if p is not None:  # la molette fait défiler le panneau qui contient le contrôle
                sb = p.verticalScrollBar()
                sb.setValue(sb.value() - round(event.angleDelta().y() / 120 * 3 * sb.singleStep()))
            event.accept()
            return True
        if et == QEvent.Show and isinstance(obj, QDialog):
            fit_to_screen(obj)
        return False


class ClickableLabel(QLabel):
    """2.23.0 — étiquette de la barre d'état qui réagit au clic (main en survol)."""

    clicked = Signal()

    def __init__(self, text=""):
        super().__init__(text)
        self.setCursor(Qt.PointingHandCursor)

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.LeftButton:
            self.clicked.emit()
        super().mouseReleaseEvent(event)


class StationWindow(QMainWindow):
    """Fenêtre principale : bandeau du poste, carte en cours, journal, téléscripteur, état de la réception."""

    def __init__(self):
        super().__init__()
        self.station = None
        self.setWindowTitle(f"{SOFTWARE_BRAND} — interface Qt")
        self.dialogs = {}
        self.resize(1400, 900)
        self._fitter = ScreenFitter(self)
        if QApplication.instance() is not None:
            QApplication.instance().installEventFilter(self._fitter)
        central = QWidget()
        lay = QVBoxLayout(central)
        lay.setContentsMargins(6, 6, 6, 6)
        lay.setSpacing(6)

        self.vfo = VfoHeader()
        lay.addWidget(self.vfo)

        # 2.19.0 — barre de boutons : libellés abrégés quand la fenêtre est étroite (bulle = libellé complet)
        self.bar_widget = QWidget()
        self.bar_widget.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
        bar = QHBoxLayout(self.bar_widget)
        bar.setContentsMargins(0, 0, 0, 0)
        self.btn_connect = QPushButton("🔌 Connexion + scan")
        self.btn_rx = QPushButton("[ON] 🟢 Réception WEFAX")
        self.btn_rx.setCheckable(True)
        # 2.23.0 — rôles de bouton du thème (au lieu de couleurs écrites bouton par bouton) : l'action principale
        # se repère d'un coup d'œil, verte quand la réception tourne
        self.btn_rx.setObjectName("primary")
        self.btn_connect.setToolTip("Connexion au poste puis recherche de la meilleure fréquence (Ctrl+K)")
        self.btn_rx.setToolTip("Démarrer / arrêter la réception des cartes (Ctrl+R)")
        self.btn_auto = QPushButton("⟳ Auto")
        self.btn_auto.setObjectName("warn")
        self.btn_auto.setToolTip("Rendre la main à l'automatique (choix de station ou pause de l'opérateur en cours)")
        self.btn_auto.setVisible(False)
        self.btn_archives = QPushButton("📂 Dossier des cartes")
        self.btn_rec = QPushButton("⏺ REC")
        self.btn_rec.setCheckable(True)
        self.btn_replay = QPushButton("▶ Rejouer un WAV…")
        self.btn_history = QPushButton("🗂 Historique")
        self.btn_last = QPushButton("🗺 Dernière carte")
        # 2.20.4 — accès direct au bulletin météo (F4NMK, 02/12 : il n'y avait pas de bouton sur l'écran d'accueil)
        # 2.32.0 — affichage condensé : Historique, Dernière carte et Dossier réunis dans un seul bouton à menu
        self.btn_cards = QPushButton("🗂 Cartes")
        self.btn_cards.setToolTip("Historique, dernière carte reçue, dossier des cartes")
        self.btn_cards.setVisible(False)
        self.btn_weather = QPushButton("🌦 Bulletin météo")
        self.btn_weather.setToolTip("Bulletin météo : synthèse des cartes et bulletins reçus, à lire, enregistrer ou "
                                    "envoyer par Winlink")
        for b in (self.btn_connect, self.btn_rx, self.btn_auto, self.btn_rec, self.btn_replay, self.btn_history,
                  self.btn_last, self.btn_archives, self.btn_cards, self.btn_weather):
            bar.addWidget(b)
        bar.addStretch(1)
        # 2.20.0 — zoom de la carte dans la barre (avant : sur une ligne à lui, au-dessus de la carte)
        self.btn_zoom_out = QPushButton("🔍−")
        self.btn_zoom_in = QPushButton("🔍+")
        self.btn_zoom_fit = QPushButton("⤢")
        for b, tip in ((self.btn_zoom_out, "Zoom arrière (Ctrl+−)"), (self.btn_zoom_in, "Zoom avant (Ctrl++, ou molette)"),
                       (self.btn_zoom_fit, "Carte entière dans la fenêtre (Ctrl+0, ou double-clic sur la carte)")):
            b.setObjectName("chip")
            b.setToolTip(tip)
            bar.addWidget(b)
        bar.addSpacing(6)
        self.lbl_daynight = QLabel("")
        self.lbl_net = QLabel("")
        self.lbl_snr = QLabel("SNR —")
        # 2.31.2 — voyant « mise à jour disponible » (caché tant que GitHub n'a rien de nouveau) ; un clic lance la
        # mise à jour habituelle (faite entre deux cartes, sans rien couper)
        self.btn_update = QPushButton("⬆ Mise à jour")
        self.btn_update.setObjectName("chip")
        self.btn_update.setStyleSheet("QPushButton{background:#854d0e;color:#fef08a;border:1px solid #facc15;"
                                      "font-weight:bold;}")
        self.btn_update.hide()
        self.btn_update.clicked.connect(self._update_clicked)
        bar.addWidget(self.btn_update)
        for w in (self.lbl_daynight, self.lbl_net, self.lbl_snr):
            w.setObjectName("badge")
            bar.addWidget(w)
        lay.addWidget(self.bar_widget)
        self.bar_compact = False
        self.bar_full_text = {}
        self.bar_short_text = {self.btn_rec: "⏺ REC", self.btn_replay: "▶ WAV", self.btn_history: "🗂",
                               self.btn_last: "🗺", self.btn_archives: "📂", self.btn_weather: "🌦 Météo",
                               self.btn_cards: "🗂"}
        for b in (self.btn_connect, self.btn_rx, self.btn_auto, self.btn_rec, self.btn_replay, self.btn_history,
                  self.btn_last, self.btn_archives, self.btn_cards, self.btn_weather):
            self.bar_full_text[b] = b.text()
        self.bar_tips = {b: b.toolTip() for b in self.bar_full_text}

        self.consult_bar = QWidget()  # 2.20.0 — n'occupe de place qu'en consultation
        consult = QHBoxLayout(self.consult_bar)
        consult.setContentsMargins(0, 0, 0, 0)
        self.lbl_consult = QLabel("")
        self.lbl_consult.setStyleSheet("background:#7c2d12; color:#fed7aa; padding:3px 8px; font-weight:bold;")
        self.btn_live = QPushButton("📡 Retour au direct")
        self.btn_live.setObjectName("primary")
        consult.addWidget(self.lbl_consult, 1)
        consult.addWidget(self.btn_live)
        self.consult_bar.hide()
        lay.addWidget(self.consult_bar)
        self.vfo_bar = QWidget()  # 2.53.0 — VFO déplacé à la main : bonne fréquence et bouton pour la remettre
        moved = QHBoxLayout(self.vfo_bar)
        moved.setContentsMargins(0, 0, 0, 0)
        self.lbl_vfo_moved = QLabel("")
        self.lbl_vfo_moved.setWordWrap(True)
        self.lbl_vfo_moved.setStyleSheet("background:#7c2d12; color:#fed7aa; padding:3px 8px; font-weight:bold;")
        self.btn_vfo_restore = QPushButton("↩ Remettre")
        self.btn_vfo_restore.setObjectName("primary")
        self.btn_vfo_restore.setToolTip("Remettre la fréquence sur le poste. La carte en cours continue, elle n'est pas coupée.")
        self.btn_vfo_keep = QPushButton("Garder")
        self.btn_vfo_keep.setToolTip("Vous avez changé de fréquence exprès : ne plus afficher ce message.")
        self.btn_vfo_restore.clicked.connect(lambda: self.station.restore_vfo())
        self.btn_vfo_keep.clicked.connect(lambda: self.station.keep_vfo())
        moved.addWidget(self.lbl_vfo_moved, 1)
        moved.addWidget(self.btn_vfo_restore)
        moved.addWidget(self.btn_vfo_keep)
        self.vfo_bar.hide()
        lay.addWidget(self.vfo_bar)
        # 2.28.0 — bandeau rouge « aucune réception » (port du poste tenu par un autre programme…)
        self.lbl_alert = QLabel("")
        self.lbl_alert.setWordWrap(True)
        self.lbl_alert.setObjectName("alert")
        self.lbl_alert.setStyleSheet("background:#991b1b; color:#fff; border:1px solid #fecaca; padding:6px 10px;"
                                     " font-weight:bold;")
        self.lbl_alert.hide()
        lay.addWidget(self.lbl_alert)
        wl = QHBoxLayout()  # 2.17.0 — bandeau de session Winlink (poste libéré pour VARA HF)
        self.lbl_winlink = QLabel("")
        self.lbl_winlink.setWordWrap(True)
        self.lbl_winlink.setStyleSheet("background:#0b1324; color:#e2e8f0; border:1px solid #334155; padding:8px;")
        self.btn_winlink_end = QPushButton("⏹  Terminer la session Winlink (retour météo)")
        self.btn_winlink_end.setObjectName("success")
        wl.addWidget(self.lbl_winlink, 1)
        wl.addWidget(self.btn_winlink_end)
        self.lbl_winlink.hide()
        self.btn_winlink_end.hide()
        lay.addLayout(wl)
        self.chart = ChartView()
        self.btn_zoom_out.clicked.connect(self.chart.zoom_out)
        self.btn_zoom_in.clicked.connect(self.chart.zoom_in)
        self.btn_zoom_fit.clicked.connect(self.chart.reset_view)
        middle = QHBoxLayout()
        middle.addWidget(self.chart, 1)
        side = QVBoxLayout()
        side.setContentsMargins(0, 0, 4, 0)
        side.setSpacing(4)
        self.lbl_spectrum = ElidedLabel("SPECTRE BF")  # 2.24.1 — ne doit plus élargir la colonne
        self.lbl_spectrum.setObjectName("sidetitle")
        side.addWidget(self.lbl_spectrum)
        self.spectrum = SpectrumWidget()
        side.addWidget(self.spectrum, 2)
        self.waterfall = WaterfallWidget()  # 2.20.0 — chute d'eau, présentation « radioamateur »
        self.waterfall.hide()
        side.addWidget(self.waterfall, 3)
        tl = QLabel("TÉLÉMÉTRIE")
        tl.setObjectName("sidetitle")
        self.lbl_telemetry = tl
        side.addWidget(tl)
        self.bargraphs = BargraphWidget()
        side.addWidget(self.bargraphs, 3)
        self.chips = OptionChips()  # 2.18.0 — automatismes sous les bargraphes (avant : dans le bandeau)
        side.addWidget(self.chips)
        self.quick_slot = QVBoxLayout()  # panneau de commandes rapides, construit avec la station (attach)
        side.addLayout(self.quick_slot)
        side.addStretch(1)
        side_inner = QWidget()
        side_inner.setLayout(side)
        side_box = QScrollArea()
        side_box.setWidget(side_inner)
        side_box.setWidgetResizable(True)
        side_box.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        side_box.setFrameShape(QScrollArea.NoFrame)
        side_box.setFixedWidth(392)
        self.side_box = side_box
        middle.addWidget(side_box, 0)
        lay.addLayout(middle, 1)

        st = QHBoxLayout()
        self.lbl_busy = QLabel("🟢 ARMÉ 120 RPM")
        self.lbl_stage = QLabel("Étape APT : PORTEUSE")
        self.lbl_counter = QLabel("")
        self.lbl_archive = QLabel("")
        self.lbl_audio = QLabel("")
        self.lbl_outlook = ClickableLabel("")  # 2.23.0 — cliquable : réglage de la position ou bulletin
        for w in (self.lbl_busy, self.lbl_stage, self.lbl_counter):
            st.addWidget(w)
        st.addStretch(1)
        for w in (self.lbl_outlook, self.lbl_archive):
            w.setStyleSheet("color:#94a3b8; font-size:8pt;")
            st.addWidget(w)
        self.lbl_outlook.setStyleSheet("color:#cbd5e1; font-size:9pt; font-weight:bold;")  # 2.22.0 — vent à 12 h
        lay.addLayout(st)
        self.setCentralWidget(central)

        self.txt_log = QPlainTextEdit()
        self.txt_log.setReadOnly(True)
        self.txt_log.setMaximumBlockCount(1500)
        dock = QDockWidget("Journal CAT / audio / scan", self)
        dock.setObjectName("journal")
        dock.setWidget(self.txt_log)
        self.addDockWidget(Qt.BottomDockWidgetArea, dock)
        self.dock_journal = dock

        # 2.20.0 — téléscripteur en onglet à côté du journal, en bas : une ligne RTTY (69 caractères) y tient en
        # entier ; à droite, il coupait le texte tous les 11 caractères (capture de F4NMK du 02/12).
        self.txt_teleprinter = TeleprinterPanel()
        self.dock_teleprinter = QDockWidget("Téléscripteur RTTY / NAVTEX", self)
        self.dock_teleprinter.setObjectName("teleprinter_bas")  # nouveau nom : l'ancienne place (à droite) est oubliée
        self.dock_teleprinter.setWidget(self.txt_teleprinter)
        self.addDockWidget(Qt.BottomDockWidgetArea, self.dock_teleprinter)
        # 2.21.1 — journal et téléscripteur côte à côte (bandeau du bas coupé en deux colonnes) : leurs lignes sont
        # courtes, la largeur suffit (F4NMK, 02/12). D'autres panneaux peuvent s'y glisser en onglet (glisser-déposer).
        self.splitDockWidget(self.dock_journal, self.dock_teleprinter, Qt.Horizontal)
        self.statusBar().addPermanentWidget(self.lbl_audio)

        self._clock = QTimer(self)
        self._clock.timeout.connect(lambda: self.vfo.tick_clock())
        self._clock.start(1000)
        self.vfo.tick_clock()

    def attach(self, station):
        from wefax_station.qt.quick_panel import QuickPanel

        self.station = station
        self.chips.option_clicked.connect(station._on_vfo_option)
        self.quick = QuickPanel(station, self)
        self.quick_slot.addWidget(self.quick)
        self.btn_connect.clicked.connect(lambda: station._one_click())
        self.btn_rx.clicked.connect(lambda: station._toggle_rx_decoding())
        self.btn_auto.clicked.connect(lambda: station._give_back_to_auto())
        self.btn_archives.clicked.connect(self._open_archives)
        self.btn_rec.clicked.connect(lambda: station._toggle_recording())
        self.btn_replay.clicked.connect(self._replay_dialog)
        self.btn_history.clicked.connect(self._history_dialog)
        self.btn_last.clicked.connect(lambda: station.consult_last_chart())
        self.btn_weather.clicked.connect(self.open_bulletin_desk)
        cards = QMenu(self.btn_cards)
        cards.addAction("🗂 Historique…", self._history_dialog)
        cards.addAction("🗺 Dernière carte reçue", lambda: station.consult_last_chart())
        cards.addAction("📂 Dossier des cartes", self._open_archives)
        self.btn_cards.setMenu(cards)
        self.vfo.ham.lcd.on_annunciator = self._annunciator_clicked
        self.lbl_outlook.clicked.connect(self._outlook_clicked)
        # 2.20.4 — la chute d'eau s'affiche dans l'afficheur de la façade quand il est assez large
        self.vfo.ham.lcd.waterfall = self.waterfall
        self.waterfall.listeners.append(self.vfo.ham.lcd.update)
        self.vfo.ham.lcd.on_inline_change = lambda _on: self._place_waterfall()
        self.btn_live.clicked.connect(lambda: station.show_live_view())
        self.txt_teleprinter.btn_window.clicked.connect(self.open_teleprinter)
        self.txt_teleprinter.btn_save.clicked.connect(self._tele_save)
        self.txt_teleprinter.btn_clear.clicked.connect(self._tele_clear)
        self.btn_winlink_end.clicked.connect(self._winlink_end_from_banner)
        self.build_menus()

    def _outlook_clicked(self):
        """2.23.0 — l'invite « Position non renseignée » ouvre directement le bon onglet ; la frise, le bulletin."""
        if self.lbl_outlook.objectName() == "hint":
            self.open_settings("PLAN")
        else:
            self.open_bulletin_desk()

    # ------------------------------------------------------------------ préférences d'affichage (2.18.0)
    def ui_prefs_path(self):
        from pathlib import Path

        return Path(self.station.portable_ws.root_dir) / "configuration" / "interface_qt.json"

    def load_ui_prefs(self):
        """Présentation, panneaux visibles, taille et disposition des fenêtres (dossier portable de l'application)."""
        import base64
        import json

        try:
            prefs = json.loads(self.ui_prefs_path().read_text(encoding="utf-8"))
        except (OSError, ValueError, AttributeError):
            prefs = {}
        # 2.20.1 — une disposition enregistrée avant la 2.20.0 n'est pas reprise (seules la taille et la place de la
        # fenêtre le sont) : le téléscripteur reste en onglet à côté du journal, tel que construit. Le 02/12, chez
        # F4NMK (Windows, PySide6 6.12.1), regrouper à nouveau les deux panneaux après restoreState() arrêtait
        # Qt net (« Fatal Python error: Aborted » dans tabifyDockWidget) : on ne le fait plus jamais après coup.
        state_ok = prefs.get("layout") == 3 and bool(prefs.get("state"))  # 3 : deux colonnes en bas (2.21.1)
        try:
            if prefs.get("geometry"):
                self.restoreGeometry(base64.b64decode(prefs["geometry"]))
            if state_ok:
                self.restoreState(base64.b64decode(prefs["state"]))
        except Exception as _exc:
            note_swallowed("qt.app:391", _exc)
        if not state_ok:  # 1re fois : journal bas et compact, la carte garde la place
            self.resizeDocks([self.dock_journal], [170], Qt.Vertical)
            self.resizeDocks([self.dock_journal, self.dock_teleprinter], [55, 45], Qt.Horizontal)
        fit_to_screen(self, 1.0, 1.0)
        self.side_box.setVisible(bool(prefs.get("panel", True)))
        self.set_presentation(prefs.get("presentation", "standard"), save=False)
        self.set_condensed(bool(prefs.get("condense", False)), save=False)
        return prefs

    # 2.27.4 — bulletin texte en cours : le téléscripteur s'agrandit (capture de F4NMK du 13/12, bulletin
    # Méditerranée occidentale sur DDK9 : 5 lignes de texte visibles sous une feuille de carte vide qui occupait
    # l'écran). Au retour aux cartes, le bandeau du bas reprend sa hauteur.
    TEXT_MODE_SHARE = 0.42
    _text_layout_saved_h = None

    def text_mode_layout(self, active):
        """Agrandit (active=True) ou rend sa hauteur (False) au bandeau du bas (journal + téléscripteur)."""
        dock = self.dock_teleprinter
        try:
            if dock.isFloating() or not dock.isVisible():
                return
            if active and self._text_layout_saved_h is None:
                self._text_layout_saved_h = int(dock.height())
                target = max(self._text_layout_saved_h, int(self.height() * self.TEXT_MODE_SHARE))
                if target > self._text_layout_saved_h:
                    self.resizeDocks([dock], [target], Qt.Vertical)
            elif not active and self._text_layout_saved_h is not None:
                self.resizeDocks([dock], [self._text_layout_saved_h], Qt.Vertical)
                self._text_layout_saved_h = None
        except Exception:
            self._text_layout_saved_h = None

    def save_ui_prefs(self):
        import base64
        import json

        if self._text_layout_saved_h is not None:
            self.text_mode_layout(False)  # la disposition enregistrée est celle des cartes
        hidden_tele = self._tele_hidden
        if hidden_tele:  # la disposition enregistrée garde le téléscripteur (caché seulement par le mode condensé)
            self.dock_teleprinter.show()
        try:
            p = self.ui_prefs_path()
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(json.dumps({
                "presentation": self.presentation,
                "panel": self.side_box.isVisible(),
                "condense": bool(self.condensed),
                "layout": 3,
                "geometry": base64.b64encode(bytes(self.saveGeometry())).decode(),
                "state": base64.b64encode(bytes(self.saveState())).decode(),
            }, indent=1), encoding="utf-8")
        except Exception as exc:
            self.station.log_event(f"Disposition de l'écran non enregistrée : {exc!r}")
        if hidden_tele:
            self.dock_teleprinter.hide()

    presentation = "standard"

    # ------------------------------------------------------------------ affichage condensé (2.32.0)
    # Demande de F4NMK du 19/12 : « une option pour un affichage condensé dans un premier temps ». Rien n'est
    # retiré de l'application : ce qui est masqué reste dans les menus (Réception, Cartes, Affichage).
    condensed = False
    _tele_hidden = False
    TELE_KEEP_S = 300  # téléscripteur gardé 5 min après le dernier caractère reçu

    @property
    def CONDENSED_HIDDEN(self):
        return (self.btn_connect, self.btn_rec, self.btn_replay, self.btn_history, self.btn_last, self.btn_archives)

    def set_condensed(self, on, save=True):
        self.condensed = bool(on)
        c = self.condensed
        for b in self.CONDENSED_HIDDEN:
            b.setVisible(not c)
        self.btn_cards.setVisible(c)
        self.lbl_audio.setVisible(not c)  # source audio : déjà dans le titre du spectre
        a = getattr(self, "actions", {}).get("condensed")
        if a is not None and a.isChecked() != c:
            a.blockSignals(True)
            a.setChecked(c)
            a.blockSignals(False)
        self._apply_ham_inline()
        self.teleprinter_auto(False, force=True)
        self._apply_bar_texts()
        if self.station is not None:
            if hasattr(self, "quick"):
                self.quick.sync()
            if hasattr(self.station, "refresh_log_view"):
                self.station.refresh_log_view()
            self.station.refresh_signal_views()
            self.station._refresh_vfo_now()
            if save:
                self.save_ui_prefs()

    def ham_inline(self):
        """Façade radioamateur condensée sur grand écran : spectre et mesures dans l'afficheur du haut."""
        return bool(self.condensed and self.presentation == "radioamateur" and self.vfo.ham.lcd.inline_wf)

    def _apply_ham_inline(self):
        on = self.ham_inline()
        self.vfo.ham.lcd.split_spectrum = on
        self.vfo.ham.lcd.setMinimumHeight(168 if on else 104)  # 2.32.1 — spectre et chute d'eau plus hauts
        for w in (self.lbl_spectrum, self.spectrum, self.lbl_telemetry, self.bargraphs):
            w.setVisible(not on)
        self.vfo.ham.lcd.update()

    def teleprinter_auto(self, active, force=False):
        """Mode condensé : le téléscripteur n'apparaît que pendant un bulletin texte (et 5 min après)."""
        dock = self.dock_teleprinter
        if not self.condensed:
            if self._tele_hidden:
                self._tele_hidden = False
                dock.show()
            return
        if dock.isFloating():
            return
        if active and self._tele_hidden:
            self._tele_hidden = False
            dock.show()
        elif not active and (dock.isVisible() or force) and not self._tele_hidden:
            if dock.isVisible():
                self._tele_hidden = True
                dock.hide()

    def _annunciator_clicked(self, key):
        """Puces de la façade radioamateur : P.AMP (0 → 1 → 2), filtre FI (FIL1 → 2 → 3), ATT. Réception seule."""
        s = self.station
        if s is None:
            return
        r = s.radio
        if key == "preamp":
            s._set_rf_preamp((int(r.actual_preamp or 0) + 1) % 3)
        elif key == "filter":
            fil = 3 if "3" in str(r.actual_filter_str) else (2 if "2" in str(r.actual_filter_str) else 1)
            s._on_if_filter_changed(fil % 3 + 1)
        elif key == "att":
            s._toggle_rf_att()
        else:
            return
        if hasattr(self, "quick"):
            self.quick.sync()
        s._refresh_vfo_now()

    def set_presentation(self, mode, save=True):
        """« standard » (par défaut) ou « radioamateur » : vocabulaire du trafic (QRG, bande, QTH, S-mètre, copie)."""
        mode = mode if mode in PRESENTATIONS else "standard"
        self.presentation = mode
        p = PRESENTATIONS[mode]
        arb = getattr(self.station, "hybrid_arbiter", None) if self.station else None
        self.vfo.qth = tuple(arb.plan["qth"]) if arb is not None and arb.plan.get("qth_set") else None
        self.vfo.set_presentation(mode)
        try:
            self.vfo.callsign = self.station.operator_callsign_var.get().strip().upper() if self.station else ""
        except Exception:
            self.vfo.callsign = ""
        self.bargraphs.rename = p["bargraphs"]
        # 2.19.0 — thème de toute la fenêtre : « standard » marine ou façade de transceiver (radioamateur)
        theme = THEMES[mode]
        self.chart.theme = self.spectrum.theme = self.bargraphs.theme = theme
        self._place_waterfall()
        self.txt_teleprinter.set_theme(mode)
        if hasattr(self, "quick"):
            self.quick.sync()
        qapp = QApplication.instance()
        if qapp is not None:
            qapp.setStyleSheet(STYLE_HAM if mode == "radioamateur" else STYLE)
        self.lbl_telemetry.setText(p["telemetry"])
        self.dock_journal.setWindowTitle(p["journal"])
        self.set_bar_text(self.btn_connect, p["connect"])
        self.set_bar_text(self.btn_last, p["last"])
        self.set_bar_text(self.btn_weather, p["weather"])
        for w in (self.chart, self.spectrum, self.bargraphs):
            w.update()
        if hasattr(self, "quick"):
            self.quick.set_presentation(mode)
        for key, a in getattr(self, "presentation_actions", {}).items():
            a.setChecked(key == mode)
        if self.station is not None:
            self.station.show_decoding_state()
            self.station.refresh_programme_view()
            self.station._refresh_vfo_now()
            if save:
                self.save_ui_prefs()

    def _place_waterfall(self):
        """Chute d'eau : dans l'afficheur de la façade si elle y tient (grand écran), sinon sous le spectre."""
        ham = self.presentation == "radioamateur"
        self.waterfall.setVisible(ham and not self.vfo.ham.lcd.inline_wf)
        self._apply_ham_inline()

    def show_consult(self, text):
        """Bandeau de consultation (archive, carte Internet) au-dessus de la carte ; None le retire."""
        on = bool(text)
        if on:
            self.lbl_consult.setText(text)
        self.lbl_consult.setVisible(on)
        self.btn_live.setVisible(on)
        self.consult_bar.setVisible(on)

    def _tele_save(self):
        arb = self.station.hybrid_arbiter
        orig_p, _trad = arb.save_current_rtty_bulletin(trigger_reason="Archivage manuel opérateur", manual=True)
        if orig_p:
            self.station.log_event(f"💾 Bulletin archivé : {orig_p.name}")
        else:
            self.station.log_event("💾 Rien à archiver : aucun texte reçu depuis le dernier bulletin.")

    def _tele_clear(self):
        arb = self.station.hybrid_arbiter
        arb.rtty_raw_buffer = ""
        arb.rtty_segment = ""
        arb.rtty.reset()
        self.txt_teleprinter.clear()

    # ------------------------------------------------------------------ barre de boutons adaptée à la largeur
    def set_bar_text(self, btn, full):
        """Libellé complet d'un bouton de la barre ; abrégé si la fenêtre est étroite (complet en bulle d'aide)."""
        self.bar_full_text[btn] = full
        self._apply_bar_texts()

    def _short_text(self, btn):
        p = PRESENTATIONS[self.presentation]
        if btn is self.btn_connect:
            return p["connect_short"]
        if btn is self.btn_rx:
            return p["rx_on_short"] if btn.isChecked() else p["rx_off_short"]
        return self.bar_short_text.get(btn, self.bar_full_text.get(btn, btn.text()))

    def _bar_needed_width(self):
        lay = self.bar_widget.layout()
        total = lay.spacing() * max(0, lay.count() - 1)
        for b, full in self.bar_full_text.items():
            if self.condensed and b in self.CONDENSED_HIDDEN:
                continue
            if b is self.btn_cards and not self.condensed:
                continue
            if b.isVisibleTo(self) or b is not self.btn_auto:
                total += b.fontMetrics().horizontalAdvance(full) + 34
        for w in (self.lbl_daynight, self.lbl_net, self.lbl_snr, self.btn_zoom_out, self.btn_zoom_in, self.btn_zoom_fit):
            total += w.sizeHint().width()
        if self.btn_update.isVisibleTo(self):
            total += self.btn_update.sizeHint().width()
        return total + 6

    def _apply_bar_texts(self):
        compact = self.bar_widget.width() > 0 and self._bar_needed_width() > self.bar_widget.width()
        self.bar_compact = compact
        for b, full in self.bar_full_text.items():
            text = self._short_text(b) if compact else full
            if b.text() != text:
                b.setText(text)
            tip = self.bar_tips.get(b, "")
            b.setToolTip((f"{full} — {tip}" if tip else full) if compact else tip)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._apply_bar_texts()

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

    # ------------------------------------------------------------------ menus (2.17.0, comme la version Tkinter)
    def build_menus(self):
        st = self.station
        bar = self.menuBar()
        bar.clear()
        self.actions = {}

        def act(menu, key, text, fn, shortcut=None, checkable=False, checked=False):
            a = QAction(text, self)
            if shortcut:
                a.setShortcut(QKeySequence(shortcut))
            if checkable:
                a.setCheckable(True)
                a.setChecked(bool(checked))
                a.toggled.connect(lambda on: fn(on))
            else:
                a.triggered.connect(lambda _=False: fn())
            menu.addAction(a)
            self.actions[key] = a
            return a

        m = bar.addMenu("Réception")
        # 2.23.0 — raccourcis des actions de tous les jours (mêmes commandes que les boutons de la barre)
        act(m, "one_click", "Démarrer en auto (connexion et meilleure fréquence)", st._one_click, "Ctrl+K")
        act(m, "rx_toggle", "Démarrer / arrêter la réception des cartes", st._toggle_rx_decoding, "Ctrl+R")
        act(m, "resume", "Reprendre en milieu de carte", st._resume_midchart)
        m.addSeparator()
        act(m, "scan", "Chercher la meilleure fréquence des cartes (scan WEFAX)", st._trigger_carrier_scan)
        act(m, "stations", "Résultats du dernier scan / choisir la fréquence…", self.open_stations)
        act(m, "quality", "Qualité des cartes par fréquence et par heure…", self.open_quality)
        act(m, "propagation", "Prévision de propagation (fréquences conseillées sur 24 h)…", self.open_propagation)
        m.addSeparator()
        mode = m.addMenu("Mode de réception")
        group = QActionGroup(self)
        self.mode_actions = {}
        for value, label in RECEPTION_MODES:
            a = QAction(label, self, checkable=True)
            a.setChecked(st.reception_mode() == value)
            a.triggered.connect(lambda _=False, v=value: st.set_reception_mode(v))
            group.addAction(a)
            mode.addAction(a)
            self.mode_actions[value] = a
        mode.aboutToShow.connect(self._sync_mode_menu)
        rec = m.addMenu("Enregistrement audio")
        act(rec, "rec", "Démarrer / arrêter l'enregistrement", st._toggle_recording)
        act(rec, "auto_rec", "Enregistrer automatiquement chaque carte (START → fin)",
            lambda on: (st.auto_record_var.set(bool(on)), st.save_preferences()), checkable=True, checked=st.auto_record_var.get())
        act(rec, "chart_audio", "Garder le son des cartes archivées (WAV, 13 Mo pour 10 min, les 12 dernières)",
            lambda on: (st.chart_audio_var.set(bool(on)), st.save_preferences()), checkable=True, checked=st.chart_audio_var.get())
        rec.addSeparator()
        act(rec, "replay", "Rejouer un enregistrement WAV dans le décodeur…", self._replay_dialog)
        act(rec, "stop_replay", "Arrêter la relecture", lambda: st._stop_replay("Arrêt opérateur"))
        rec.addSeparator()
        act(rec, "rec_dir", "Ouvrir le dossier des enregistrements", lambda: st.open_path(st._recordings_dir()))
        tests = m.addMenu("Essais (entre deux cartes)")  # 2.34.0 — menus allégés : essais regroupés
        # 2.48.0 — une seule ligne pour tous les essais de bruit (demande F4NMK)
        act(tests, "noise_tests", "Bruit et antenne : mesurer, comparer, trouver l'appareil…", self.open_noise_tests)
        act(tests, "aprs_test", "Réception APRS en VHF (10 min)", st.aprs_test)

        m = bar.addMenu("Cartes")
        act(m, "live", "Réception directe", st.show_live_view)
        act(m, "last", "Dernière carte reçue", st.consult_last_chart, "Ctrl+L")
        act(m, "history", "Historique…", self._history_dialog)
        m.addSeparator()
        act(m, "open_image", "Ouvrir une image…", self.open_image)
        act(m, "export", "Exporter en PNG…", self.export_png)
        act(m, "web", "Télécharger la carte Web (Internet)", lambda: st.download_web_chart())
        m.addSeparator()
        act(m, "auto_geom", "Recaler automatiquement (marge et inclinaison)", self.auto_geometry)
        act(m, "geometry", "Corriger à la main (marge, inclinaison, rotation)…", self.geometry_dialog)
        act(m, "rot_left", "Tourner de 90° à gauche", lambda: st.rotate_view(-1))
        act(m, "rot_right", "Tourner de 90° à droite", lambda: st.rotate_view(1))
        m.addSeparator()
        act(m, "raw", "Afficher l'image brute (décodée, sans restauration)",
            lambda on: st.show_display_mode("RAW" if on else "PROCESSED"), checkable=True, checked=getattr(st, "display_mode", "") == "RAW")
        act(m, "archives", "Dossier des cartes", self._open_archives)

        # ---- Affichage (2.18.0) : panneaux à remettre, zoom, présentation
        m = bar.addMenu("Affichage")
        for key, dock, text in (("view_journal", self.dock_journal, "Journal CAT / audio / scan"),
                                ("view_teleprinter", self.dock_teleprinter, "Téléscripteur RTTY / NAVTEX")):
            a = dock.toggleViewAction()
            a.setText(text)
            m.addAction(a)
            self.actions[key] = a
        act(m, "view_panel", "Panneau de droite (spectre, télémétrie, commandes)", self._toggle_panel, "F8",
            checkable=True, checked=True)
        act(m, "condensed", "Affichage condensé (moins de boutons, journal simplifié)", self.set_condensed, "F7",
            checkable=True, checked=self.condensed)
        m.addSeparator()
        act(m, "zoom_in", "Zoom avant sur la carte", self.chart.zoom_in, "Ctrl++")
        act(m, "zoom_out", "Zoom arrière", self.chart.zoom_out, "Ctrl+-")
        act(m, "zoom_fit", "Carte entière dans la fenêtre", self.chart.reset_view, "Ctrl+0")
        m.addSeparator()
        act(m, "dashboard", "Replier le tableau de bord (carte agrandie)", self.toggle_dashboard, "F9", checkable=True)
        act(m, "fullscreen", "Plein écran", self.toggle_fullscreen, "F11")
        m.addSeparator()
        pres = m.addMenu("Présentation")
        group = QActionGroup(self)
        self.presentation_actions = {}
        for key, label in (("standard", "Standard (par défaut)"), ("radioamateur", "Radioamateur (QRG, bande, QTH, S-mètre, copie)")):
            a = QAction(label, self, checkable=True)
            a.setChecked(key == self.presentation)
            a.triggered.connect(lambda _=False, k=key: self.set_presentation(k))
            group.addAction(a)
            pres.addAction(a)
            self.presentation_actions[key] = a
        act(m, "layout_reset", "Rétablir la disposition par défaut", self.reset_layout)
        # 2.21.1 — interface ouverte au démarrage (launch.bat comme launchQt.bat)

        self.ui_actions = {}  # 2.30.0 — plus de choix d'interface : Qt seule

        m = bar.addMenu("Bulletins")
        act(m, "desk", "Bulletin météo (12 prochaines heures, analyse, rédaction)", self.open_bulletin_desk, "Ctrl+B")
        act(m, "local_ai", "Le temps chez vous : questions et prévision locale (IA)", self.open_local_forecast)
        act(m, "teleprinter", "Téléscripteur RTTY / NAVTEX (direct et bulletins reçus)", self.open_teleprinter)
        act(m, "report", st.report_label() + " (1 clic)", self.one_click_report)
        act(m, "aprs_messages", "Messages APRS reçus…", st.aprs_messages_show)
        m.addSeparator()
        # 2.34.0 — l'ancien menu « Winlink » (deux entrées, dont une en double) est ici
        act(m, "wl_message", "Message Winlink du bulletin (texte + carte réduite)…", self.open_winlink_message)
        act(m, "winlink", "Assistant Winlink par VARA HF…", self.open_winlink)
        m.addSeparator()
        act(m, "sources", "Programmes : sources officielles (télécharger et comparer)…", lambda: st.show_sources_window(refresh=True))

        m = bar.addMenu("Réglages")
        act(m, "set_radio", "Radio…", lambda: self.open_settings("RADIO"))
        act(m, "set_image", "Image…", lambda: self.open_settings("IMAGE"))
        act(m, "set_op", "Opérateur && observations…", lambda: self.open_settings("METEO"))
        act(m, "set_plan", "Plan de réception (bulletins à recevoir, veille)…", lambda: self.open_settings("PLAN"))
        m.addSeparator()
        qsy = m.addMenu("Nouveau scan quand le signal se perd")
        group = QActionGroup(self)
        for val in QSY_POLICIES:
            a = QAction(val, self, checkable=True)
            a.setChecked(st.qsy_policy.get() == val)
            a.triggered.connect(lambda _=False, v=val: (st.qsy_policy.set(v), st.save_preferences()))
            group.addAction(a)
            qsy.addAction(a)
        act(m, "sleep", "Empêcher la mise en veille de l'ordinateur",
            lambda on: (st.prevent_sleep.set(bool(on)), st.save_preferences()), checkable=True, checked=st.prevent_sleep.get())
        planner = getattr(st, "schedule_planner", None)
        act(m, "net", "Autoriser l'accès Internet (horaires, cartes Web)", self._net_toggled, checkable=True,
            checked=not getattr(planner, "network_cut_off_manual", False))
        m.addSeparator()
        files = m.addMenu("Diagnostics et fichiers")
        act(files, "diag", "Diagnostics", self.open_diagnostics)
        act(files, "rig_check", "Essai du poste (40 s, réception seule)…", self.open_rig_check)
        act(files, "csv", "Ouvrir le journal (CSV)", lambda: st.open_path(st.csv_path))
        act(files, "archive_dir", "Ouvrir le dossier des archives", lambda: st.open_path(st.portable_ws.root_dir))

        m = bar.addMenu("Aide")
        act(m, "help", "Sommaire et recherche", lambda: self.open_help("demarrage"), "F1")
        act(m, "guide", "Guide illustré (français / English)", st.open_illustrated_guide)
        more = m.addMenu("Explications")
        act(more, "help_ind", "Lire les indicateurs", lambda: self.open_help("spectre"))
        act(more, "help_prog", "Prochaine carte / programme UTC", lambda: self.open_help("programmes"))
        act(more, "help_rel", "Indices de qualité et choix de fréquence", self._reliability_help)
        m.addSeparator()
        act(m, "update", "Mettre à jour le logiciel (après la carte en cours)…", st.software_update_check)
        act(m, "auto_update", "Mise à jour automatique (nouvelle version installée entre deux cartes)",
            st.set_auto_update, checkable=True, checked=st.auto_update_enabled())
        act(m, "about", "À propos de Station WEFAX PRO…", self.open_about)

    def _sync_mode_menu(self):
        a = self.mode_actions.get(self.station.reception_mode())
        if a is not None:
            a.setChecked(True)

    def _net_toggled(self, on):
        planner = getattr(self.station, "schedule_planner", None)
        if planner is not None:
            planner.set_manual_network_cutoff(not on)
            self.station._sync_ui_from_hardware()

    def _reliability_help(self):
        from wefax_station.weather.reliability import WeatherReliabilityEstimator

        self.station.notify_info("Indices de qualité et choix de la fréquence", WeatherReliabilityEstimator.HELP_TEXT_FR)

    # ------------------------------------------------------------------ fenêtres secondaires (une seule de chaque)
    def _dialog(self, key, factory):
        d = self.dialogs.get(key)
        try:
            if d is not None and d.isVisible():
                d.raise_()
                d.activateWindow()
                return d
        except RuntimeError:  # fenêtre détruite
            pass
        d = factory()
        d.setAttribute(Qt.WA_DeleteOnClose, False)
        self.dialogs[key] = d
        d.show()
        return d

    def open_propagation(self):
        from wefax_station.qt.propagation_view import PropagationDialog

        return self._dialog("propagation", lambda: PropagationDialog(self.station, self))

    def open_stations(self):
        from wefax_station.qt.dialogs import StationsDialog

        return self._dialog("stations", lambda: StationsDialog(self.station, self))

    def open_quality(self):
        from wefax_station.qt.dialogs import TextDialog

        return self._dialog("quality", lambda: TextDialog("Qualité des cartes par fréquence et par heure",
                                                           self.station.history_quality_text, self, size=(780, 580)))

    def open_diagnostics(self):
        from wefax_station.qt.dialogs import TextDialog

        st = self.station
        return self._dialog("diagnostics", lambda: TextDialog(
            "Diagnostics — état de la station", st.diagnostics_text, self, size=(900, 520), refresh_ms=2000,
            buttons=(("Ouvrir le journal (CSV)", lambda: st.open_path(st.csv_path)),
                     ("Journal tournant", lambda: st.open_path(st.portable_ws.reception_day_dir() / "journaux")),
                     ("Recharger les horaires", st._reload_schedules)),
        ))

    def open_rig_check(self):
        """2.35.0 — essai complet du poste (radio/rig_check.py) et rapport à transmettre."""
        from wefax_station.qt.dialogs import TextDialog
        from wefax_station.radio.rig_check import RigCheck

        st = self.station
        box = {"check": RigCheck(st)}

        def launch():
            if not box["check"].running:
                box["check"] = RigCheck(st)
                box["check"].start()
            dlg.refresh()

        def folder():
            path = box["check"].path
            st.open_path(path.parent if path else st.portable_ws.reception_day_dir().parent.parent / "essais_poste")

        dlg = self._dialog("rig_check", lambda: TextDialog(
            "Essai du poste", lambda: box["check"].text(), self, size=(900, 460), refresh_ms=700,
            buttons=(("🧪 Lancer l'essai", launch), ("📂 Dossier des rapports", folder)),
        ))
        return dlg

    def open_noise_tests(self, tab="MESURE"):
        """2.48.0 — tous les essais de bruit dans une fenêtre, un onglet par question (qt/noise_view.py)."""
        from wefax_station.qt.noise_view import NoiseDialog

        d = self._dialog("noise_tests", lambda: NoiseDialog(self.station, self))
        return d.select(tab)

    def open_install_tests(self):
        """2.39.0 — antenne, câble, choke : mesurer et comparer deux montages (qt/install_view.py)."""
        return self.open_noise_tests("MESURE")

    def open_qrm_hunt(self):
        """2.46.0 — parasite du secteur en direct, un appareil débranché à la fois (qt/qrm_view.py)."""
        return self.open_noise_tests("APPAREIL")

    def open_settings(self, tab="RADIO"):
        from wefax_station.qt.settings import SettingsDialog

        d = self._dialog("settings", lambda: SettingsDialog(self.station, self, tab))
        d.select(tab)
        return d

    def open_teleprinter(self, doc_id=None):
        from wefax_station.qt.bulletins import TeleprinterDialog

        d = self._dialog("teleprinter", lambda: TeleprinterDialog(self.station, self))
        if doc_id is not None:
            d.show_document(doc_id)
        return d

    def open_bulletin_desk(self):
        from wefax_station.qt.bulletins import BulletinDeskDialog

        return self._dialog("desk", lambda: BulletinDeskDialog(self.station, self))

    def open_local_forecast(self):
        """2.38.0 — prévision à terre par l'IA embarquée : onglet « Chez vous » du bulletin météo."""
        d = self.open_bulletin_desk()
        d.tabs.setCurrentIndex(d.local_tab)
        d.local.refresh()
        return d

    def open_winlink(self):
        from wefax_station.qt.winlink import WinlinkDialog

        d = self._dialog("winlink", lambda: WinlinkDialog(self.station, self))
        d.update_steps()
        return d

    def open_help(self, topic="demarrage"):
        from wefax_station.qt.dialogs import HelpDialog

        d = self._dialog("help", lambda: HelpDialog(self.station, self, topic))
        d.show_topic(topic)
        return d

    def open_about(self):
        from wefax_station.qt.dialogs import AboutDialog

        return self._dialog("about", lambda: AboutDialog(self))

    def open_sources(self):
        from wefax_station.qt.dialogs import SourcesDialog

        d = self._dialog("sources", lambda: SourcesDialog(self.station, self))
        d.fill()
        return d

    def open_winlink_message(self):
        from wefax_station.qt.winlink import WinlinkMessageDialog

        d = self._dialog("wl_message", lambda: WinlinkMessageDialog(self.station, self))
        return d

    def one_click_report(self):
        st = self.station
        path = st.hybrid_arbiter.generate_adrasec_orsec_report_1click()
        from wefax_station.qt.dialogs import show_report_done

        show_report_done(st, path, self)  # 2.31.0 — boutons d'accès au bulletin, au dossier, au message Winlink
        return path

    # ------------------------------------------------------------------ cartes
    def open_image(self, path=None):
        from PySide6.QtWidgets import QFileDialog

        st = self.station
        if path is None:
            path, _ = QFileDialog.getOpenFileName(self, "Ouvrir une image", str(st.archive_dir), "Images (*.png *.jpg *.jpeg *.bmp *.tif)")
        if path:
            st.consult_archive(path)

    def export_png(self, path=None):
        from pathlib import Path

        from PySide6.QtWidgets import QFileDialog

        st = self.station
        if path is None:
            path, _ = QFileDialog.getSaveFileName(self, "Exporter la carte en PNG", str(Path(st.archive_dir) / st.default_export_name()), "PNG (*.png)")
        return bool(path) and st.export_chart_png(path)

    def auto_geometry(self):
        st = self.station
        if st.pin_completed:
            return self.geometry_dialog()
        ok, msg = st.auto_margin_and_slant()
        st.show_status(msg, "#34d399" if ok else "#fbbf24")
        return ok

    def geometry_dialog(self, initial_rotation=0):
        from wefax_station.qt.dialogs import GeometryDialog

        st = self.station
        original = st.geometry_source()
        if original is None or len(original) < 2:
            st.notify_info("Géométrie", "Ouvrir l'image décodée associée (ou attendre quelques lignes) pour la corriger.")
            return None
        d = GeometryDialog(st, original, self, initial_rotation)
        self.dialogs["geometry"] = d
        d.show()
        return d

    def toggle_dashboard(self, folded):
        self.side_box.setVisible(not folded)
        self.vfo.setVisible(not folded)
        self.actions["view_panel"].setChecked(not folded)

    def _toggle_panel(self, on):
        self.side_box.setVisible(bool(on))
        self.save_ui_prefs()

    def reset_layout(self):
        # 2.21.1 — pas de nouvel ajout de panneau en cours de route (Qt s'arrêtait net sous Windows le 02/12 en
        # regroupant des panneaux après coup) : chacun revient à sa place amarrée.
        for dock in (self.dock_journal, self.dock_teleprinter):
            dock.show()
            dock.setFloating(False)
        self.side_box.show()
        self.vfo.show()
        self.actions["view_panel"].setChecked(True)
        self.actions["dashboard"].setChecked(False)
        self.chart.reset_view()
        self.save_ui_prefs()

    def toggle_fullscreen(self):
        self.showNormal() if self.isFullScreen() else self.showFullScreen()

    # ------------------------------------------------------------------ alerte (2.28.0)
    def show_update_indicator(self, info):
        if not info:
            self.btn_update.hide()
            return
        self.btn_update.setText(f"⬆ Mise à jour ({info['behind']})")
        self.btn_update.setToolTip("Nouvelle version sur GitHub :\n" + "\n".join("• " + s for s in info.get("subjects", []))
                                   + "\n\nCliquer pour la programmer : elle sera faite entre deux cartes.")
        self.btn_update.show()

    def _update_clicked(self):
        if self.station is not None:
            self.station.software_update_check()

    def show_vfo_moved(self, dials):
        if not dials:
            if not self.vfo_bar.isHidden():
                self.vfo_bar.hide()
            return
        now, want = (f"{k:,.2f}".replace(",", " ").replace(".", ",") for k in dials)
        self.lbl_vfo_moved.setText(f"🎛️ VFO déplacé : {now} kHz au lieu de {want}")
        self.btn_vfo_restore.setText(f"↩ Remettre {want}")
        self.vfo_bar.show()

    def show_alert_banner(self, text, notify=False):
        """Bandeau rouge sous la barre d'outils ; notification Windows et clignotement de la barre des tâches."""
        if not text:
            self.lbl_alert.hide()
            self.lbl_alert.setText("")
            return
        self.lbl_alert.setText(str(text))
        self.lbl_alert.show()
        if not notify:
            return
        try:
            QApplication.alert(self, 0)
        except Exception as _exc:
            note_swallowed("qt.app:953", _exc)
        try:
            from PySide6.QtWidgets import QSystemTrayIcon

            if not QSystemTrayIcon.isSystemTrayAvailable():
                return
            tray = getattr(self, "_tray", None)
            if tray is None:
                tray = self._tray = QSystemTrayIcon(self.windowIcon(), self)
                tray.setToolTip("Station WEFAX PRO")
                tray.show()
            tray.showMessage("Station WEFAX PRO", str(text), QSystemTrayIcon.MessageIcon.Warning, 15000)
        except Exception as _exc:
            note_swallowed("qt.app:966", _exc)

    # ------------------------------------------------------------------ Winlink
    def show_winlink_banner(self, gw):
        if gw is None:
            self.lbl_winlink.hide()
            self.btn_winlink_end.hide()
            return
        self.lbl_winlink.setText(
            f"📮  SESSION WINLINK — poste libéré pour VARA HF · passerelle {gw['call']} ({gw.get('grid', '?')}, "
            f"{gw['dist_km']:.0f} km, azimut {gw['bearing']:.0f}°) · {gw['dial_khz']:.1f} kHz USB-D · réception météo en "
            "pause, port CI-V et carte son libres. Les étapes sont dans l'assistant Winlink."
        )
        self.lbl_winlink.show()
        self.btn_winlink_end.show()

    def _winlink_end_from_banner(self):
        d = self.dialogs.get("winlink")
        if d is not None:
            d.finish_session()
            d.show()
            d.raise_()
        else:
            self.station.winlink_session_end()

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
            self.save_ui_prefs()
            for d in list(self.dialogs.values()):
                try:
                    d.close()
                except RuntimeError:
                    pass
            if getattr(s, "exit_guard", False):
                s.start_exit_guard(0, "operateur")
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
    StationActionsMixin,
    BulletinComposeMixin,
    WinlinkLinkMixin,
    AprsWatchMixin,
    LocalAiMixin,
    InstallWatchMixin,
    SecondReceiverMixin,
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
        window.load_ui_prefs()
        self.log_event(
            f"🚀 {SOFTWARE_BRAND} — interface Qt prête ; "
            f"archives {self.portable_ws.root_dir}"
        )
        # 3. toutes les tâches périodiques (mêmes délais que la version Tkinter)
        self.start_station_loops()
        self.call_later(2500, self.maybe_welcome)  # 2.24.0 — accueil si indicatif ou position manquent
        # 2.24.1 — arrêt / redémarrage de Windows (mise à jour) : fermeture propre (WM_QUERYENDSESSION)
        try:
            from PySide6.QtGui import QGuiApplication

            QGuiApplication.instance().commitDataRequest.connect(lambda _mgr: self._qt_session_end())
        except Exception as exc:
            self.log_event("Fin de session Windows non suivie : " + repr(exc))

    def _qt_session_end(self):
        if getattr(self, "closing", False):
            return
        try:
            self.window.save_ui_prefs()
        except Exception as _exc:
            note_swallowed("qt.app:1082", _exc)
        self.windows_session_ending()
        self._qt_closed = True

    def maybe_welcome(self):
        """Accueil du premier lancement : seulement s'il manque l'indicatif ou la position (jamais hors écran)."""
        if self.headless or not self.setup_missing():
            return False
        from wefax_station.qt.welcome import WelcomeDialog

        WelcomeDialog(self, self.window).exec()
        return True


def main(argv=None):
    app = QApplication.instance() or QApplication(list(argv or sys.argv))
    app.setStyleSheet(STYLE)  # remplacé par STYLE_HAM si la présentation « radioamateur » est choisie
    win = StationWindow()
    QtStationApp(win).exit_guard = True  # 2.41.1 — une fermeture bloquée ne laisse plus la station arrêtée
    win.show()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())

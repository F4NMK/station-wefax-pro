"""Widgets Qt de la station (PySide6) : bandeau du poste, image de la carte, thème sombre."""

from datetime import datetime, timezone
from pathlib import Path

import numpy as np
from PySide6.QtCore import QPoint, QPointF, QRect, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QFont, QFontMetrics, QImage, QPainter, QPen
from PySide6.QtWidgets import (
    QFrame, QGridLayout, QHBoxLayout, QLabel, QLayout, QPushButton, QSizePolicy, QVBoxLayout, QWidget,
)

from wefax_station.qt.ham_panel import STYLE_HAM, HamFacePanel  # noqa: F401  (STYLE_HAM : thème de la fenêtre)

# 2.23.0 — thème « standard » refait : toute l'interface est couverte (menus, listes, tableaux, onglets, champs,
# cases, barres de défilement, fenêtres de réglages), coins arrondis, contrôles plus hauts (souris ou écran tactile),
# un seul accent cyan, et trois rôles de bouton nommés : « primary » (action principale), « warn » (reprendre la
# main), « success » (retour à la normale). Les couleurs restent celles de la station (fond ardoise, cyan, ambre).
PALETTE = dict(
    bg="#0b1120", surface="#111a2e", raised="#16213a", line="#22304a", line_hi="#33476b",
    text="#e2e8f0", muted="#94a3b8", faint="#64748b", accent="#22d3ee", accent_bg="#0e3a4a",
    primary="#0891b2", primary_hi="#06b6d4", warn="#b45309", warn_hi="#d97706", ok="#047857", ok_hi="#059669",
    danger="#b91c1c", sel="#164e63",
    # coche des cases (Qt veut un chemin avec des « / », y compris sous Windows ; aussi dans le .exe : assets inclus)
    check=(Path(__file__).resolve().parent.parent / "assets" / "coche.svg").as_posix(),
)
STYLE = """
QWidget { background: %(bg)s; color: %(text)s; font-family: 'Segoe UI', 'Noto Sans', sans-serif; font-size: 10pt; }
QMainWindow::separator { background: %(line)s; width: 4px; height: 4px; }
QMainWindow::separator:hover { background: %(accent)s; }
QDialog { background: %(bg)s; }

QMenuBar { background: %(surface)s; border-bottom: 1px solid %(line)s; padding: 2px 4px; }
QMenuBar::item { background: transparent; padding: 5px 10px; border-radius: 6px; }
QMenuBar::item:selected { background: %(raised)s; color: %(accent)s; }
QMenu { background: %(surface)s; border: 1px solid %(line_hi)s; border-radius: 8px; padding: 6px; }
QMenu::item { padding: 6px 26px 6px 22px; border-radius: 6px; }
QMenu::item:selected { background: %(sel)s; color: #ecfeff; }
QMenu::item:disabled { color: %(faint)s; }
QMenu::separator { height: 1px; background: %(line)s; margin: 5px 8px; }
QMenu::indicator { width: 14px; height: 14px; left: 4px; }

QPushButton { background: %(raised)s; color: %(text)s; border: 1px solid %(line_hi)s; border-radius: 8px;
              padding: 6px 12px; min-height: 18px; }
QPushButton:hover { background: #1e2b48; border-color: %(accent)s; }
QPushButton:pressed { background: %(surface)s; }
QPushButton:checked { background: %(accent_bg)s; border-color: %(accent)s; color: #a5f3fc; font-weight: bold; }
QPushButton:disabled { color: %(faint)s; background: %(surface)s; border-color: %(line)s; }
QPushButton#primary { background: %(primary)s; border-color: %(primary_hi)s; color: #ffffff; font-weight: bold; }
QPushButton#primary:hover { background: %(primary_hi)s; }
QPushButton#primary:checked { background: %(ok)s; border-color: #34d399; color: #ecfdf5; }
QPushButton#primary:checked:hover { background: %(ok_hi)s; }
QPushButton#warn { background: %(warn)s; border-color: %(warn_hi)s; color: #fff; font-weight: bold; }
QPushButton#warn:hover { background: %(warn_hi)s; }
QPushButton#success { background: %(ok)s; border-color: %(ok_hi)s; color: #fff; font-weight: bold; }
QPushButton#success:hover { background: %(ok_hi)s; }
QPushButton#chip { font-size: 8pt; font-weight: bold; padding: 3px 9px; border-radius: 12px; color: %(muted)s;
                   min-height: 14px; }
QPushButton#chip:checked { background: %(accent_bg)s; border: 1px solid %(accent)s; color: #67e8f9; }
QPushButton#quick { font-size: 8pt; padding: 4px 4px; border-radius: 6px; min-height: 14px; }
QPushButton#quick:checked { background: %(accent_bg)s; border-color: %(accent)s; color: #a5f3fc; }
QToolButton { background: transparent; border: 1px solid transparent; border-radius: 6px; padding: 3px; }
QToolButton:hover { background: %(raised)s; border-color: %(line_hi)s; }

QLabel { background: transparent; }
QLabel#badge { background: %(raised)s; border: 1px solid %(line)s; border-radius: 10px; padding: 3px 9px;
               font-size: 8pt; color: #cbd5e1; }
QLabel#sidetitle { color: #7dd3fc; font-weight: bold; font-size: 8pt; letter-spacing: 1px; padding-top: 4px; }
QLabel#hint { color: #fde68a; background: #3b2a0b; border: 1px solid #a16207; border-radius: 10px;
              padding: 2px 10px; font-size: 9pt; font-weight: bold; }
QLabel#hint:hover { background: #4a340c; border-color: #fbbf24; }

QLineEdit, QComboBox, QSpinBox, QDoubleSpinBox, QDateEdit, QTimeEdit, QDateTimeEdit {
    background: #070d1a; border: 1px solid %(line_hi)s; border-radius: 6px; padding: 4px 8px; min-height: 18px;
    selection-background-color: %(sel)s; }
QLineEdit:focus, QComboBox:focus, QSpinBox:focus, QDoubleSpinBox:focus { border-color: %(accent)s; }
QLineEdit:disabled, QComboBox:disabled, QSpinBox:disabled, QDoubleSpinBox:disabled { color: %(faint)s; }
QComboBox::drop-down { border: 0; width: 22px; }
QComboBox QAbstractItemView { background: %(surface)s; border: 1px solid %(line_hi)s; border-radius: 6px;
                              selection-background-color: %(sel)s; outline: 0; padding: 4px; }
QComboBox#quick { font-size: 8pt; padding: 2px 6px; }
QSpinBox::up-button, QDoubleSpinBox::up-button, QSpinBox::down-button, QDoubleSpinBox::down-button { width: 16px; border: 0; }

QCheckBox, QRadioButton { spacing: 8px; background: transparent; }
QCheckBox::indicator, QRadioButton::indicator { width: 16px; height: 16px; border: 1px solid %(line_hi)s;
                                                background: #070d1a; }
QCheckBox::indicator { border-radius: 4px; }
QRadioButton::indicator { border-radius: 9px; }
QCheckBox::indicator:hover, QRadioButton::indicator:hover { border-color: %(accent)s; }
QCheckBox::indicator:checked { background: %(primary)s; border-color: %(accent)s; image: url(%(check)s); }
QRadioButton::indicator:checked { background: qradialgradient(cx:0.5, cy:0.5, radius:0.5, fx:0.5, fy:0.5,
    stop:0 %(accent)s, stop:0.45 %(accent)s, stop:0.55 #070d1a, stop:1 #070d1a); border-color: %(accent)s; }

QPlainTextEdit { background: #020617; color: #7dd3fc; border: 1px solid %(line)s; border-radius: 6px;
                 font-family: 'Consolas', 'DejaVu Sans Mono', monospace; font-size: 9pt;
                 selection-background-color: %(sel)s; }
QTextEdit, QTextBrowser { background: #070d1a; border: 1px solid %(line)s; border-radius: 6px;
                          selection-background-color: %(sel)s; }

QTabWidget::pane { border: 1px solid %(line)s; border-radius: 8px; top: -1px; background: %(bg)s; }
QTabBar::tab { background: transparent; color: %(muted)s; padding: 7px 14px; margin-right: 2px;
               border-bottom: 2px solid transparent; }
QTabBar::tab:hover { color: %(text)s; }
QTabBar::tab:selected { color: #ecfeff; border-bottom: 2px solid %(accent)s; font-weight: bold; }

QHeaderView::section { background: %(surface)s; color: %(muted)s; border: 0; border-bottom: 1px solid %(line)s;
                       padding: 5px 8px; font-weight: bold; }
QTableWidget, QTableView, QListWidget, QListView, QTreeWidget, QTreeView {
    background: #070d1a; alternate-background-color: #0c1426; border: 1px solid %(line)s; border-radius: 6px;
    gridline-color: %(line)s; selection-background-color: %(sel)s; selection-color: #ecfeff; outline: 0; }
QTableView::item, QListView::item, QTreeView::item { padding: 3px; }
QTableView::item:hover, QListView::item:hover, QTreeView::item:hover { background: #12203a; }
QTableCornerButton::section { background: %(surface)s; border: 0; }

QGroupBox { border: 1px solid %(line)s; border-radius: 8px; margin-top: 16px; padding: 10px 8px 8px 8px;
            font-weight: bold; color: #93c5fd; }
QGroupBox::title { subcontrol-origin: margin; left: 10px; padding: 0 4px; }
QGroupBox#panel { margin-top: 14px; padding: 6px 4px 4px 4px; font-size: 8pt; background: %(surface)s; }
QGroupBox#panel::title { left: 8px; color: #7dd3fc; }

QScrollArea { border: 0; background: transparent; }
QScrollBar:vertical { background: transparent; width: 10px; margin: 2px; }
QScrollBar:horizontal { background: transparent; height: 10px; margin: 2px; }
QScrollBar::handle:vertical { background: %(line_hi)s; border-radius: 4px; min-height: 28px; }
QScrollBar::handle:horizontal { background: %(line_hi)s; border-radius: 4px; min-width: 28px; }
QScrollBar::handle:hover { background: #4b6491; }
QScrollBar::add-line, QScrollBar::sub-line { width: 0; height: 0; }
QScrollBar::add-page, QScrollBar::sub-page { background: transparent; }

QProgressBar { background: #070d1a; border: 1px solid %(line)s; border-radius: 6px; text-align: center;
               min-height: 14px; }
QProgressBar::chunk { background: %(primary)s; border-radius: 5px; }
QSlider::groove:horizontal { height: 4px; background: %(line_hi)s; border-radius: 2px; }
QSlider::handle:horizontal { background: %(accent)s; width: 14px; height: 14px; margin: -6px 0; border-radius: 7px; }
QSlider::sub-page:horizontal { background: %(primary)s; border-radius: 2px; }

QDockWidget { color: #93c5fd; font-weight: bold; }
QDockWidget::title { background: %(surface)s; padding: 6px 8px; border-bottom: 1px solid %(line)s; }
QStatusBar { background: #020617; color: #cbd5e1; border-top: 1px solid %(line)s; }
QStatusBar::item { border: 0; }
QToolTip { background: %(surface)s; color: %(text)s; border: 1px solid %(line_hi)s; border-radius: 6px; padding: 6px; }
QSplitter::handle { background: %(line)s; }
QSplitter::handle:hover { background: %(accent)s; }
""" % PALETTE

# 2.19.0 — couleurs des zones dessinées (spectre, bargraphes, carte) selon la présentation
THEMES = {
    "standard": dict(bg="#020617", grid="#18222f", trace="#38bdf8", track="#232f3e", edge="#2e3d4f", value="#e6edf3",
                     muted="#64748b", zoom="#93c5fd", segmented=False),
    "radioamateur": dict(bg="#0f1112", grid="#2b2618", trace="#ffb238", track="#1a1c1e", edge="#33393e",
                         value="#f0d29a", muted="#7f888f", zoom="#ffd28a", segmented=True),
}

# 2.18.0 — deux présentations : « standard » (par défaut) et « radioamateur » (vocabulaire du trafic : QRG,
# bande, QTH / locator, S-mètre, copie). Seuls les libellés changent ; le fonctionnement est le même.
PRESENTATIONS = {
    "standard": {
        "freq_unit": "kHz", "utc": "UTC", "bargraphs": {}, "journal": "Journal CAT / audio / scan",
        "connect": "🔌 Connexion + scan", "rx_on": "[ON] 🟢 Réception WEFAX", "rx_off": "[OFF] ⚪ Réception WEFAX",
        "last": "🗺 Dernière carte", "programme": "▶", "next": "Ensuite :", "weather": "🌦 Bulletin météo",
        "connect_short": "🔌 Connexion", "rx_on_short": "🟢 Réception", "rx_off_short": "⚪ Réception",
        "spectrum": "SPECTRE BF", "telemetry": "TÉLÉMÉTRIE",
    },
    "radioamateur": {
        "freq_unit": "kHz QRG", "utc": "UTC (Z)",
        "bargraphs": {"RF brut": "S-mètre", "Bande / réf.": "S/N bande", "Pic / réf.": "Porteuse",
                      "Qualité WEFAX": "Copie WEFAX", "Qualité RTTY": "Copie RTTY"},
        "journal": "Journal CAT / CI-V", "connect": "🔌 CAT + QSY auto", "rx_on": "[ON] 🟢 RX WEFAX",
        "rx_off": "[OFF] ⚪ RX WEFAX", "last": "🗺 Dernier fax", "programme": "QRV ▶", "next": "Puis :", "weather": "🌦 Bulletin WX",
        "connect_short": "🔌 CAT", "rx_on_short": "🟢 RX", "rx_off_short": "⚪ RX",
        "spectrum": "SPECTRE AF", "telemetry": "MESURES",
    },
}


def band_name(khz):
    """Bande radioamateur ou de radiodiffusion la plus proche, pour la présentation « radioamateur »."""
    for lo, hi, name in ((100, 200, "LF"), (400, 600, "MF 600 m"), (1800, 2000, "160 m"), (2000, 3200, "120/90 m"),
                         (3200, 4000, "80 m"), (4000, 5000, "75/60 m"), (6900, 7300, "40 m"), (7300, 8800, "41/37 m"),
                         (9900, 10200, "30 m"), (10200, 11300, "27/26 m"), (13500, 14500, "20 m"), (15000, 18200, "17 m")):
        if lo <= khz < hi:
            return name
    return f"{khz / 1000:.1f} MHz"


def maidenhead(lat, lon):
    """Locator Maidenhead (6 caractères) d'une position."""
    lon += 180.0
    lat += 90.0
    a = chr(ord("A") + int(lon // 20)) + chr(ord("A") + int(lat // 10))
    b = str(int((lon % 20) // 2)) + str(int(lat % 10))
    c = chr(ord("a") + int((lon % 2) * 12)) + chr(ord("a") + int((lat % 1) * 24))
    return a + b + c

LCD = "#ffb000"
# chiffres de la fréquence et de l'heure UTC : grands et lisibles (F4NMK, 30/11)
BIG_DIGITS = "font-family: 'Consolas', 'DejaVu Sans Mono', monospace; font-size: 28pt; font-weight: bold;"


class SignalMeter(QWidget):
    """2.20.4 — S-mètre à barreaux du bandeau standard : S1…S9 en cyan, au-delà de S9 en ambre (lecture CI-V brute
    0-241 de l'IC-705 : S9 = 120). Gris quand la liaison CAT est coupée."""

    SEGMENTS = 30

    def __init__(self, parent=None):
        super().__init__(parent)
        self.raw = None
        self.cat = False
        self.setMinimumHeight(40)
        self.setToolTip("S-mètre lu sur le poste (CI-V) : S1 à S9, puis +20 / +40 / +60 dB")

    def set_level(self, raw, cat=True):
        if (raw, cat) != (self.raw, self.cat):
            self.raw, self.cat = raw, bool(cat)
            self.update()

    def paintEvent(self, _event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        w, h = self.width(), self.height()
        scale_h = int(h * 0.38)
        p.setFont(QFont("Segoe UI", 7, QFont.Bold))
        for frac, txt in ((1 / 9, "1"), (3 / 9, "3"), (5 / 9, "5"), (7 / 9, "7"), (1.0, "9")):
            x = int(w * 0.5 * frac)
            p.setPen(QColor("#7dd3fc"))
            p.drawText(QRect(x - 12, 0, 24, scale_h), Qt.AlignCenter, txt)
        for frac, txt in ((1 / 3, "+20"), (2 / 3, "+40"), (1.0, "+60")):
            x = int(w * (0.5 + 0.5 * frac))
            p.setPen(QColor("#fbbf24"))
            p.drawText(QRect(x - 30, 0, 30, scale_h), Qt.AlignRight | Qt.AlignVCenter, txt)
        ratio = None if self.raw is None else max(0.0, min(1.0, float(self.raw) / 241.0))
        lit = 0 if ratio is None else int(round(ratio * self.SEGMENTS))
        step = w / self.SEGMENTS
        y0, bh = scale_h + 2, h - scale_h - 4
        for i in range(self.SEGMENTS):
            hot = i >= self.SEGMENTS // 2
            if i < lit:
                color = QColor("#fbbf24" if hot else "#22d3ee") if self.cat else QColor("#64748b")
            else:
                color = QColor("#1e293b")
            p.fillRect(QRectF(i * step + 1, y0, step - 2.5, bh), color)
        p.end()


class VfoHeader(QFrame):
    """Bandeau du poste : service, fréquence, station, crans, puces cliquables, grande heure UTC, S-mètre."""

    option_clicked = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setStyleSheet("QFrame { background: #070b14; } QWidget#vfostd { background: #070b14; } "
                           "QWidget#sigbox { background: #0b1626; border: 1px solid #1e293b; border-radius: 6px; } "
                           "QLabel { background: transparent; }")
        self.setFrameShape(QFrame.NoFrame)
        # 2.19.0 — deux façades : « standard » (self.std) et « radioamateur » (self.ham, façade de transceiver)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
        self.std = QWidget()
        self.std.setObjectName("vfostd")
        outer.addWidget(self.std)
        self.ham = HamFacePanel()
        self.ham.hide()
        outer.addWidget(self.ham)
        lay = QHBoxLayout(self.std)
        lay.setContentsMargins(12, 6, 12, 6)
        lay.setSpacing(18)
        # 2.20.4 — bandeau standard en quatre blocs qui occupent toute la largeur (F4NMK, 02/12 : place perdue à
        # gauche de l'heure, fréquence et heure trop petites) : FRÉQUENCE | STATION et PROGRAMME | SIGNAL | HEURE.
        left = QVBoxLayout()
        left.setSpacing(0)
        self.lbl_service = QLabel("WEFAX")
        self.lbl_service.setStyleSheet("color:#e0f2fe; background:#0e7490; padding:1px 6px; font-weight:bold; font-size:9pt;")
        self.lbl_service.setSizePolicy(QSizePolicy.Maximum, QSizePolicy.Maximum)
        self.lbl_detail = QLabel("120 lpm · IOC 576")
        self.lbl_detail.setStyleSheet("color:#94a3b8; font-size:8pt;")
        top = QHBoxLayout()
        top.addWidget(self.lbl_service)
        top.addWidget(self.lbl_detail)
        top.addStretch(1)
        left.addLayout(top)
        self.lbl_freq = QLabel("----.--")
        self.lbl_freq.setStyleSheet(f"color:{LCD}; {BIG_DIGITS}")
        f_row = QHBoxLayout()
        f_row.setSpacing(4)
        f_row.addWidget(self.lbl_freq)
        self.lbl_khz = QLabel("kHz")
        self.lbl_khz.setStyleSheet("color:#c9a66b; font-weight:bold; font-size:12pt; padding-bottom:6px;")
        f_row.addWidget(self.lbl_khz, 0, Qt.AlignBottom)
        f_row.addStretch(1)
        left.addLayout(f_row)
        self.radio_chips = QLabel("")
        self.radio_chips.setStyleSheet("color:#94a3b8; font-size:8pt;")
        left.addWidget(self.radio_chips)
        lay.addLayout(left, 0)

        mid = QVBoxLayout()
        mid.setSpacing(3)
        name_row = QHBoxLayout()
        self.lbl_station = QLabel("—")
        self.lbl_station.setStyleSheet("color:#fef3c7; font-size:20pt; font-weight:bold;")
        self.lbl_name = QLabel("")
        self.lbl_name.setStyleSheet("color:#94a3b8; font-size:10pt;")
        self.lbl_name.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        name_row.addWidget(self.lbl_station)
        name_row.addWidget(self.lbl_name, 1, Qt.AlignBottom)
        mid.addLayout(name_row)
        # 2.18.0 — programme dans le bandeau : ce qui est en cours et ce qui vient (cartes et bulletins)
        self.lbl_now = QLabel("")
        self.lbl_now.setStyleSheet("color:#a7f3d0; font-size:10pt; font-weight:bold;")
        self.lbl_next = QLabel("")
        self.lbl_next.setStyleSheet("color:#94a3b8; font-size:9pt;")
        for w in (self.lbl_now, self.lbl_next):
            w.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
            mid.addWidget(w)
        mid.addStretch(1)
        lay.addLayout(mid, 1)

        sig = QVBoxLayout()
        sig.setSpacing(2)
        self.signal_meter = SignalMeter()
        sig.addWidget(self.signal_meter)
        sig_row = QHBoxLayout()
        self.lbl_smeter = QLabel("S —")
        self.lbl_smeter.setStyleSheet("color:#e2e8f0; font-weight:bold; font-size:11pt;")
        self.lbl_quality = QLabel("")
        self.lbl_quality.setStyleSheet("color:#86efac; font-size:9pt;")
        sig_row.addWidget(self.lbl_smeter)
        sig_row.addStretch(1)
        sig_row.addWidget(self.lbl_quality)
        sig.addLayout(sig_row)
        sig.addStretch(1)
        sig.setContentsMargins(10, 6, 10, 4)
        self.sig_box = QWidget()
        self.sig_box.setObjectName("sigbox")
        self.sig_box.setLayout(sig)
        self.sig_box.setFixedWidth(300)
        lay.addWidget(self.sig_box, 0)

        clock_box = QVBoxLayout()
        clock_box.setSpacing(0)
        # 2.21.1 — indicatif de l'opérateur mis en valeur au-dessus de l'heure (masqué sans indicatif)
        top = QHBoxLayout()
        top.setSpacing(8)
        self.lbl_call = QLabel("")
        self.lbl_call.setObjectName("callbadge")
        self.lbl_call.setStyleSheet(
            "QLabel#callbadge { color:#f1f5f9; background:#1e293b; border:1px solid #334155;"
            " border-bottom:2px solid #f59e0b; border-radius:4px; padding:1px 8px;"
            " font-size:11pt; font-weight:bold; letter-spacing:1px; }")
        self.lbl_call.setToolTip("Indicatif de l'opérateur (Réglages › Opérateur)")
        self.lbl_call.hide()
        top.addWidget(self.lbl_call, 0, Qt.AlignVCenter)
        top.addStretch(1)
        self.lbl_utc = QLabel("UTC")
        self.lbl_utc.setStyleSheet("color:#7dd3fc; font-size:9pt; font-weight:bold;")
        top.addWidget(self.lbl_utc, 0, Qt.AlignRight | Qt.AlignVCenter)
        clock_box.addLayout(top)
        self.lbl_clock = QLabel("--:--:--")
        self.lbl_clock.setStyleSheet(f"color:#7dd3fc; {BIG_DIGITS}")
        clock_box.addWidget(self.lbl_clock, 0, Qt.AlignRight)
        self.lbl_date = QLabel("")
        self.lbl_date.setStyleSheet("color:#64748b; font-size:9pt;")
        clock_box.addWidget(self.lbl_date, 0, Qt.AlignRight)
        lay.addLayout(clock_box, 0)

    presentation = "standard"
    qth = None  # (lat, lon) pour le locator de la présentation « radioamateur »
    callsign = ""  # indicatif de l'opérateur (plaque de la façade radioamateur)
    face_logo = (None, None)  # 2.20.0 — (genre, image PIL) du logo de la façade radioamateur
    digits_css = BIG_DIGITS
    compact = False

    def set_presentation(self, mode):
        self.presentation = mode if mode in PRESENTATIONS else "standard"
        p = PRESENTATIONS[self.presentation]
        self.lbl_khz.setText(p["freq_unit"])
        self.lbl_utc.setText(p["utc"])
        ham = self.presentation == "radioamateur"
        self.std.setVisible(not ham)
        self.ham.setVisible(ham)

    def set_programme(self, now_text, next_text):
        p = PRESENTATIONS[self.presentation]
        self.lbl_now.setText(f"{p['programme']} {now_text}")
        self.lbl_next.setText(f"{p['next']} {next_text}")
        self.lbl_now.setToolTip(now_text)
        self.lbl_next.setToolTip(next_text)
        self.ham.set_programme(self.lbl_now.text(), self.lbl_next.text())
        self.ham.lbl_now.setToolTip(now_text)
        self.ham.lbl_next.setToolTip(next_text)

    def tick_clock(self, now=None):
        now = now or datetime.now(timezone.utc)
        self.lbl_clock.setText(now.strftime("%H:%M:%S"))
        jours = ("lun.", "mar.", "mer.", "jeu.", "ven.", "sam.", "dim.")
        self.lbl_date.setText(f"{jours[now.weekday()]} {now:%d/%m/%Y}")
        if self.ham.isVisible():
            self.ham.tick(now)

    def locator(self):
        return maidenhead(*self.qth) if self.qth else ""

    def resizeEvent(self, event):
        """2.19.0 — écran étroit : chiffres et nom de station plus petits, nom complet masqué (bulle d'aide)."""
        w = self.width()
        tier = 0 if w < 1180 else (1 if w < 1560 else 2)  # 2.20.4 — trois tailles : étroit, moyen, grand écran
        if tier != getattr(self, "_tier", None):
            self._tier = tier
            compact = tier == 0
            self.compact = compact
            size = (20, 30, 38)[tier]
            self.digits_css = BIG_DIGITS.replace("28pt", f"{size}pt")
            self.lbl_clock.setStyleSheet(f"color:#7dd3fc; {self.digits_css}")
            self.lbl_station.setStyleSheet(f"color:#fef3c7; font-size:{(14, 18, 22)[tier]}pt; font-weight:bold;")
            self.lbl_name.setVisible(not compact)
            self.lbl_detail.setVisible(not compact)
            self.signal_meter.setVisible(not compact)
            self.sig_box.setFixedWidth((150, 250, 320)[tier])
            self.lbl_date.setVisible(not compact)
            if getattr(self, "_last_state", None):
                self.update_state(self._last_state)
        super().resizeEvent(event)

    def update_state(self, st):
        self._last_state = st
        self.lbl_station.setToolTip(st.get("name", ""))
        call = (self.callsign or "").strip().upper()
        loc = self.locator()
        self.lbl_call.setText(f"{call}  <span style='color:#fbbf24; font-weight:normal;'>{loc}</span>" if loc else call)
        self.lbl_call.setVisible(bool(call))
        if self.presentation == "radioamateur":
            ham_st = dict(st)
            ham_st["band"] = band_name(st["freq_khz"])
            self.ham.update_state(ham_st, self.locator(), self.callsign, self.face_logo)
        self.lbl_service.setText(st.get("service", "WEFAX"))
        self.lbl_detail.setText(st.get("service_detail", ""))
        self.lbl_freq.setText(f"{st['freq_khz']:,.2f}".replace(",", " "))
        self.lbl_freq.setStyleSheet(f"color:{LCD if st.get('cat') else '#c58f1c'}; {self.digits_css}")
        self.lbl_station.setText(st.get("station", ""))
        self.lbl_name.setText(st.get("name", ""))
        parts = [
            f"VFO {st['dial_khz']:,.2f}".replace(",", " "),
            st.get("mode", ""),
            st.get("filter", ""),
            f"AGC {st.get('agc', '')}",
            "P.AMP " + (str(st["preamp"]) if st.get("preamp") else "OFF"),
        ]
        if st.get("att"):
            parts.append("ATT")
        if st.get("rf_gain") is not None:
            parts.append(f"RF {round(int(st['rf_gain']) * 100 / 255)} %")
        if self.presentation == "radioamateur":
            parts.insert(0, band_name(st["freq_khz"]))
            if self.qth:
                parts.append("QTH " + maidenhead(*self.qth))
        self.radio_chips.setText("  ·  ".join(p for p in parts if p))
        self.lbl_smeter.setText((st.get("s_label") or "S —") if st.get("s_raw") is not None else "S n/d")
        self.signal_meter.set_level(st.get("s_raw"), st.get("cat"))
        self.lbl_quality.setText(st.get("quality", ""))


class OptionChips(QWidget):
    """2.18.0 — puces des automatismes d'usage courant (sous les bargraphes) : un clic les bascule."""

    option_clicked = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        grid = QGridLayout(self)
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setSpacing(4)
        self.option_buttons = {}
        tips = {
            "auto_rf": "Préampli et atténuateur réglés tout seuls (essais mesurés, surcharge)",
            "auto_gain": "Gain RF réglé tout seul, jamais au-dessus de votre réglage",
            "anti_qrm": "Filtre 1250–2550 Hz contre une station voisine et les parasites d'appareils",
            "sharpness": "Netteté de la réception : AUTO → DÉTAIL → ROBUSTE",
        }
        for i, key in enumerate(("auto_rf", "auto_gain", "anti_qrm", "sharpness")):
            b = QPushButton(key)
            b.setObjectName("chip")
            b.setCheckable(True)
            b.setCursor(Qt.PointingHandCursor)
            b.setToolTip(tips[key])
            b.clicked.connect(lambda _=False, k=key: self.option_clicked.emit(k))
            grid.addWidget(b, i // 2, i % 2)
            self.option_buttons[key] = b

    def update_state(self, st):
        for label, on, key in [o for o in st.get("options", ()) if len(o) > 2]:
            b = self.option_buttons.get(key)
            if b is not None:
                b.setText(label)
                b.setChecked(bool(on))


class ChartView(QWidget):
    """Image de la carte (niveaux de gris ou couleurs), sans déformation. 2.18.0 : molette = zoom autour du
    pointeur, glisser = déplacer, double-clic = carte entière dans la fenêtre."""

    ZOOM_MIN, ZOOM_MAX = 1.0, 12.0

    def __init__(self, parent=None):
        super().__init__(parent)
        self._img = None
        self._data = None
        self.zoom = 1.0  # 1 = carte entière dans la fenêtre
        self.center = QPointF(0.5, 0.5)  # point de la carte au centre de la vue (0-1)
        self._drag = None
        self.setMinimumSize(320, 150)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self.setCursor(Qt.OpenHandCursor)
        self.setToolTip("Molette : zoom · glisser : déplacer · double-clic : carte entière")

    # ---------------------------------------------------------------- géométrie de la vue
    def _geometry(self):
        """(échelle, x0, y0) : position de l'image dans le widget."""
        iw, ih = self._img.width(), self._img.height()
        fit = min(self.width() / iw, self.height() / ih)
        scale = fit * self.zoom
        w, h = iw * scale, ih * scale
        if self.zoom <= 1.0:
            return scale, (self.width() - w) / 2, (self.height() - h) / 2
        x0 = self.width() / 2 - self.center.x() * w
        y0 = self.height() / 2 - self.center.y() * h
        # pas de vide inutile : la carte reste collée aux bords quand elle déborde
        x0 = (self.width() - w) / 2 if w <= self.width() else min(0.0, max(self.width() - w, x0))
        y0 = (self.height() - h) / 2 if h <= self.height() else min(0.0, max(self.height() - h, y0))
        return scale, x0, y0

    def _clamp_center(self):
        self.center = QPointF(min(1.0, max(0.0, self.center.x())), min(1.0, max(0.0, self.center.y())))

    def set_zoom(self, zoom, anchor=None):
        """Zoom (1 = carte entière) ; anchor : point du widget qui reste sous le pointeur."""
        if self._img is None:
            self.zoom = 1.0
            return
        zoom = min(self.ZOOM_MAX, max(self.ZOOM_MIN, float(zoom)))
        if anchor is not None:
            scale, x0, y0 = self._geometry()
            px = (anchor.x() - x0) / (self._img.width() * scale)
            py = (anchor.y() - y0) / (self._img.height() * scale)
            self.zoom = zoom
            scale2 = min(self.width() / self._img.width(), self.height() / self._img.height()) * zoom
            w2, h2 = self._img.width() * scale2, self._img.height() * scale2
            self.center = QPointF(px + (self.width() / 2 - anchor.x()) / w2, py + (self.height() / 2 - anchor.y()) / h2)
        else:
            self.zoom = zoom
        self._clamp_center()
        self.update()

    def zoom_in(self):
        self.set_zoom(self.zoom * 1.4)

    def zoom_out(self):
        self.set_zoom(self.zoom / 1.4)

    def reset_view(self):
        self.zoom = 1.0
        self.center = QPointF(0.5, 0.5)
        self.update()

    def wheelEvent(self, event):
        steps = event.angleDelta().y() / 120.0
        if steps:
            self.set_zoom(self.zoom * (1.25 ** steps), event.position())
        event.accept()

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton and self._img is not None:
            self._drag = (event.position(), QPointF(self.center))
            self.setCursor(Qt.ClosedHandCursor)

    def mouseMoveEvent(self, event):
        if self._drag is None or self._img is None or self.zoom <= 1.0:
            return
        start, c0 = self._drag
        scale, _x0, _y0 = self._geometry()
        d = event.position() - start
        self.center = QPointF(c0.x() - d.x() / (self._img.width() * scale), c0.y() - d.y() / (self._img.height() * scale))
        self._clamp_center()
        self.update()

    def mouseReleaseEvent(self, _event):
        self._drag = None
        self.setCursor(Qt.OpenHandCursor)

    def mouseDoubleClickEvent(self, _event):
        self.reset_view()

    def set_array(self, arr):
        """Image en niveaux de gris (H×L) ou en couleurs (H×L×3, carte archivée avec son cartouche)."""
        a = np.ascontiguousarray(np.asarray(arr, dtype=np.uint8))
        if a.size == 0 or a.ndim not in (2, 3) or (a.ndim == 3 and a.shape[2] != 3):
            return
        self._data = a  # QImage ne copie pas : garder le tableau vivant
        h, w = a.shape[:2]
        if a.ndim == 2:
            self._img = QImage(a.data, w, h, w, QImage.Format_Grayscale8)
        else:
            self._img = QImage(a.data, w, h, 3 * w, QImage.Format_RGB888)
        self.update()

    theme = THEMES["standard"]

    def paintEvent(self, _event):
        p = QPainter(self)
        p.fillRect(self.rect(), QColor(self.theme["bg"]))
        if self._img is not None:
            scale, x0, y0 = self._geometry()
            p.setRenderHint(QPainter.SmoothPixmapTransform, self.zoom < 3.0)
            p.drawImage(QRectF(x0, y0, self._img.width() * scale, self._img.height() * scale), self._img)
            if self.zoom > 1.0:
                p.setPen(QColor(self.theme["zoom"]))
                p.setFont(QFont("Segoe UI", 8))
                p.drawText(QRect(6, 4, 220, 16), Qt.AlignLeft, f"Zoom ×{self.zoom:.1f} · double-clic : carte entière")
        p.end()


class ElidedLabel(QLabel):
    """Titre sur une ligne raccourci par « … » quand la place manque, texte complet en infobulle.

    2.24.1 — chez F4NMK, le titre du spectre (avec le nom Windows de l'entrée audio, « 1: Microphone (…) »)
    imposait sa largeur à toute la colonne de droite en affichage standard (lettres espacées) : la colonne
    débordait de son cadre et les boutons du bord droit (ATT −20, Stations, Contraste, Réglages) étaient
    coupés. Un titre ne doit jamais élargir la colonne qui le contient."""

    def __init__(self, text="", parent=None):
        super().__init__(parent)
        self._full = ""
        self.setText(text)

    def setText(self, text):
        self._full = str(text)
        self.setToolTip(self._full)
        self._elide()

    def full_text(self):
        return self._full

    def minimumSizeHint(self):
        return QSize(0, super().minimumSizeHint().height())

    def sizeHint(self):
        return QSize(0, super().sizeHint().height())

    def _elide(self):
        m = self.contentsMargins()
        width = max(0, self.width() - m.left() - m.right() - 2)
        shown = QFontMetrics(self.font()).elidedText(self._full, Qt.ElideRight, width) if width else self._full
        QLabel.setText(self, shown)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._elide()

    def changeEvent(self, event):
        super().changeEvent(event)
        if event.type() in (event.Type.FontChange, event.Type.StyleChange):
            self._elide()


class SpectrumWidget(QWidget):
    """Spectre BF 0-3 000 Hz avec les repères du mode (WEFAX : 1500 / 1900 / blanc ; RTTY : S / M)."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.state = None
        self.setMinimumHeight(96)

    theme = THEMES["standard"]

    def set_state(self, state):
        self.state = state
        self.update()

    def paintEvent(self, _event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        w, h = self.width(), self.height()
        th = self.theme
        p.fillRect(self.rect(), QColor(th["bg"]))
        p.setPen(QColor(th["grid"]))
        for frac in (0.25, 0.5, 0.75):
            p.drawLine(0, int(h * frac), w, int(h * frac))
        st = self.state or {}
        freqs, psd = st.get("freqs"), st.get("psd_db")
        if freqs is not None and psd is not None and len(freqs) > 8:
            psd = np.asarray(psd, dtype=float)
            p_min = float(np.percentile(psd, 10))
            p_max = max(p_min + 20.0, float(np.max(psd)))
            xs = np.arange(0, w, 2)
            vals = np.interp(xs / float(w) * 3000.0, freqs, psd)
            ys = np.clip(h - (vals - p_min) / (p_max - p_min) * (h - 18), 14, h - 3)
            pen = QPen(QColor(th["trace"]))
            pen.setWidthF(1.5)
            p.setPen(pen)
            for i in range(1, len(xs)):
                p.drawLine(int(xs[i - 1]), int(ys[i - 1]), int(xs[i]), int(ys[i]))
        else:
            p.setPen(QColor(th["muted"]))
            p.drawText(self.rect(), Qt.AlignCenter, "pas d'audio du poste")
        small = QFont("Consolas", 7)
        p.setFont(small)
        for hz, label, color in st.get("markers", ()):
            x = int(w * hz / 3000.0)
            pen = QPen(QColor(color))
            pen.setStyle(Qt.DashLine)
            p.setPen(pen)
            p.drawLine(x, 12, x, h)
            if label:
                p.setPen(QColor(color))
                p.drawText(x + 3, 10, label)
        badge = st.get("badge")
        if badge:
            p.fillRect(4, 2, 86, 14, QColor("#b45309" if st.get("rtty") else "#92400e"))
            p.setPen(QColor("#ffffff"))
            p.setFont(QFont("Segoe UI", 7, QFont.Bold))
            p.drawText(QRect(4, 2, 86, 14), Qt.AlignCenter, badge)
        p.end()


class WaterfallWidget(QWidget):
    """2.20.0 — chute d'eau (waterfall) du spectre audio 0-3 000 Hz, présentation « radioamateur ».

    Une ligne par mise à jour du spectre (≈ 5 par seconde), la plus récente en haut. Niveau ramené chaque fois
    entre le plancher de bruit (10e centile) et 35 dB au-dessus, lissés d'une ligne à l'autre pour que les
    couleurs ne « pompent » pas. Repères du mode en haut (WEFAX 1500 / 1900 / blanc ; RTTY S / M)."""

    SPAN_HZ = 3000.0
    RANGE_DB = 35.0
    COLS, ROWS = 480, 150  # 2.20.4 — résolution interne fixe : la même chute d'eau sert au panneau et à l'afficheur

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMinimumHeight(110)
        self.rows = None
        self.markers = ()
        self.listeners = []  # 2.20.4 — afficheur LCD de la façade (chute d'eau intégrée sur grand écran)
        self._last_id = None
        self._floor = None
        # palette : noir → bleu nuit → bleu → ambre → blanc chaud
        stops = [(0.0, (0, 0, 0)), (0.3, (11, 26, 58)), (0.55, (31, 95, 191)), (0.8, (255, 178, 56)),
                 (1.0, (255, 243, 214))]
        lut = np.zeros((256, 3), dtype=np.uint8)
        for i in range(256):
            x = i / 255.0
            for (x0, c0), (x1, c1) in zip(stops, stops[1:]):
                if x0 <= x <= x1:
                    t = (x - x0) / (x1 - x0)
                    lut[i] = [int(c0[k] + (c1[k] - c0[k]) * t) for k in range(3)]
                    break
        self.lut = lut

    def clear(self):
        self.rows = None
        self._floor = None
        self.update()

    def push(self, state):
        """Ajoute une ligne si le spectre a changé (même dictionnaire que SpectrumWidget.set_state)."""
        st = state or {}
        freqs, psd = st.get("freqs"), st.get("psd_db")
        self.markers = st.get("markers", ())
        if freqs is None or psd is None or len(freqs) < 8 or id(psd) == self._last_id:
            return
        self._last_id = id(psd)
        w, h = self.COLS, self.ROWS
        psd = np.asarray(psd, dtype=float)
        vals = np.interp(np.linspace(0.0, self.SPAN_HZ, w), freqs, psd)
        floor = float(np.percentile(psd, 10))
        self._floor = floor if self._floor is None else 0.9 * self._floor + 0.1 * floor
        idx = np.clip((vals - self._floor) / self.RANGE_DB * 255.0, 0, 255).astype(np.uint8)
        row = self.lut[idx]
        if self.rows is None or self.rows.shape[1] != w or self.rows.shape[0] != h:
            self.rows = np.zeros((h, w, 3), dtype=np.uint8)
        self.rows[1:] = self.rows[:-1]
        self.rows[0] = row
        if self.isVisible():
            self.update()
        for cb in self.listeners:
            cb()

    def qimage(self, max_rows=None):
        """Image des lignes les plus récentes (None tant qu'aucune ligne n'est arrivée)."""
        if self.rows is None:
            return None
        a = np.ascontiguousarray(self.rows[: max_rows or self.ROWS])
        return QImage(a.data, a.shape[1], a.shape[0], 3 * a.shape[1], QImage.Format_RGB888).copy()

    def paintEvent(self, _event):
        p = QPainter(self)
        w, h = self.width(), self.height()
        p.fillRect(self.rect(), QColor("#000000"))
        top = 12
        img = self.qimage()
        if img is not None:
            p.drawImage(QRect(0, top, w, h - top), img)
        else:
            p.setPen(QColor("#7f888f"))
            p.drawText(self.rect(), Qt.AlignCenter, "chute d'eau : en attente de l'audio du poste")
        p.fillRect(0, 0, w, top, QColor("#0f1112"))
        p.setFont(QFont("Consolas", 7))
        for hz, label, color in self.markers or ():
            x = int(w * hz / self.SPAN_HZ)
            p.setPen(QColor(color))
            p.drawLine(x, 0, x, top - 1)
            if label:
                p.drawText(x + 3, top - 2, label)
        p.setPen(QColor("#7f888f"))
        for khz in (1, 2):
            x = int(w * khz * 1000 / self.SPAN_HZ)
            p.drawLine(x, top - 3, x, top - 1)
        p.end()


class BargraphWidget(QWidget):
    """Barres de télémétrie : RF brut, bande / réf., pic / réf., qualité WEFAX, qualité RTTY."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.rows = []
        self.setMinimumHeight(104)

    rename = {}  # 2.18.0 — libellés de la présentation « radioamateur »
    theme = THEMES["standard"]
    dimmed = ()  # 2.19.0 — barres du mode inactif (copie RTTY pendant une carte, copie WEFAX pendant un bulletin)

    def set_rows(self, rows):
        rows = [(self.rename.get(r[0], r[0]),) + tuple(r[1:]) + (r[0] in self.dimmed,) for r in (rows or [])]
        if rows != self.rows:
            self.rows = rows
            self.update()

    def paintEvent(self, _event):
        p = QPainter(self)
        w, h = self.width(), self.height()
        th = self.theme
        p.fillRect(self.rect(), QColor(th["bg"]))
        if not self.rows:
            p.end()
            return
        row_h = h / len(self.rows)
        fsize = int(max(7, min(11, row_h * 0.5)))
        f_lab = QFont("Segoe UI", fsize)
        f_val = QFont("Consolas", fsize)
        fm_lab, fm_val = QFontMetrics(f_lab), QFontMetrics(f_val)
        label_w = max(fm_lab.horizontalAdvance(r[0]) for r in self.rows) + 8
        value_w = max(fm_val.horizontalAdvance(r[2]) for r in self.rows) + 10
        bar_x0 = label_w + 4
        bar_w = max(30, w - bar_x0 - value_w - 6)
        bar_h = max(6, min(14, int(row_h * 0.45)))
        for i, (title, ratio, value, color, title_color, dim) in enumerate(self.rows):
            yc = int(row_h * (i + 0.5))
            p.setOpacity(0.38 if dim else 1.0)
            p.setFont(f_lab)
            p.setPen(QColor(title_color))
            p.drawText(QRect(2, int(yc - row_h / 2), label_w, int(row_h)), Qt.AlignVCenter | Qt.AlignLeft, title)
            p.fillRect(bar_x0, yc - bar_h // 2, bar_w, bar_h, QColor(th["track"]))
            p.setPen(QColor(th["edge"]))
            p.drawRect(bar_x0, yc - bar_h // 2, bar_w, bar_h)
            fill = int(bar_w * max(0.0, min(1.0, ratio or 0.0)))
            if fill and th["segmented"]:  # barreaux de LED (présentation radioamateur)
                step = 6
                for x in range(0, fill - 2, step):
                    p.fillRect(bar_x0 + 1 + x, yc - bar_h // 2 + 1, min(4, fill - x), bar_h - 1, QColor(color))
            elif fill:
                p.fillRect(bar_x0, yc - bar_h // 2, fill, bar_h, QColor(color))
            p.setFont(f_val)
            p.setPen(QColor(th["value"]))
            p.drawText(QRect(bar_x0 + bar_w + 5, int(yc - row_h / 2), value_w, int(row_h)), Qt.AlignVCenter | Qt.AlignLeft, value)
        p.setOpacity(1.0)
        p.end()


class FlowLayout(QLayout):
    """2.19.0 — rangée de boutons qui passe à la ligne quand la fenêtre est étroite (petits écrans) au lieu
    d'imposer sa largeur à toute la fenêtre."""

    def __init__(self, parent=None, spacing=6):
        super().__init__(parent)
        self._items = []
        self.setSpacing(spacing)
        self.setContentsMargins(0, 0, 0, 0)

    def addItem(self, item):
        self._items.append(item)

    def count(self):
        return len(self._items)

    def itemAt(self, i):
        return self._items[i] if 0 <= i < len(self._items) else None

    def takeAt(self, i):
        return self._items.pop(i) if 0 <= i < len(self._items) else None

    def expandingDirections(self):
        return Qt.Orientations(0)

    def hasHeightForWidth(self):
        return True

    def heightForWidth(self, width):
        return self._do_layout(QRect(0, 0, width, 0), True)

    def setGeometry(self, rect):
        super().setGeometry(rect)
        self._do_layout(rect, False)

    def sizeHint(self):
        return self.minimumSize()

    def minimumSize(self):
        size = QSize()
        for it in self._items:
            size = size.expandedTo(it.minimumSize())
        m = self.contentsMargins()
        return size + QSize(m.left() + m.right(), m.top() + m.bottom())

    def _do_layout(self, rect, test_only):
        m = self.contentsMargins()
        r = rect.adjusted(m.left(), m.top(), -m.right(), -m.bottom())
        x, y, line_h = r.x(), r.y(), 0
        sp = self.spacing()
        for it in self._items:
            if it.widget() is not None and it.widget().isHidden():
                continue
            hint = it.sizeHint()
            if x + hint.width() > r.right() + 1 and line_h > 0:
                x, y, line_h = r.x(), y + line_h + sp, 0
            if not test_only:
                it.setGeometry(QRect(QPoint(x, y), hint))
            x += hint.width() + sp
            line_h = max(line_h, hint.height())
        return y + line_h - rect.y() + m.bottom()

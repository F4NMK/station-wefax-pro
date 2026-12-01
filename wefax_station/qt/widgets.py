"""Widgets Qt de la station (PySide6) : bandeau du poste, image de la carte, thème sombre."""

from datetime import datetime, timezone

import numpy as np
from PySide6.QtCore import QRect, Qt, Signal
from PySide6.QtGui import QColor, QImage, QPainter
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QPushButton, QSizePolicy, QVBoxLayout, QWidget

STYLE = """
QWidget { background: #0b1120; color: #e2e8f0; font-family: 'Segoe UI', 'Noto Sans', sans-serif; font-size: 10pt; }
QMainWindow::separator { background: #1e293b; width: 4px; height: 4px; }
QPlainTextEdit { background: #020617; color: #7dd3fc; border: 1px solid #1e293b;
                 font-family: 'Consolas', 'DejaVu Sans Mono', monospace; font-size: 9pt; }
QPushButton { background: #1e293b; color: #e2e8f0; border: 1px solid #334155; border-radius: 4px; padding: 5px 10px; }
QPushButton:hover { background: #334155; }
QPushButton:checked { background: #064e3b; border-color: #22d3ee; color: #a5f3fc; }
QPushButton#chip { font-size: 8pt; font-weight: bold; padding: 2px 8px; border-radius: 3px; color: #94a3b8; }
QPushButton#chip:checked { background: #0b1120; border: 1px solid #22d3ee; color: #67e8f9; }
QLabel#badge { background: #1e293b; border-radius: 3px; padding: 2px 6px; font-size: 8pt; color: #cbd5e1; }
QDockWidget { color: #93c5fd; font-weight: bold; }
QDockWidget::title { background: #111827; padding: 4px; }
QStatusBar { background: #020617; color: #cbd5e1; }
"""

LCD = "#ffb000"
# chiffres de la fréquence et de l'heure UTC : grands et lisibles (F4NMK, 30/11)
BIG_DIGITS = "font-family: 'Consolas', 'DejaVu Sans Mono', monospace; font-size: 28pt; font-weight: bold;"


class VfoHeader(QFrame):
    """Bandeau du poste : service, fréquence, station, crans, puces cliquables, grande heure UTC, S-mètre."""

    option_clicked = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setStyleSheet("QFrame { background: #070b14; } QLabel { background: transparent; }")
        self.setFrameShape(QFrame.NoFrame)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(10, 6, 10, 6)
        lay.setSpacing(14)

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
        f_row.addWidget(self.lbl_freq)
        khz = QLabel("kHz")
        khz.setStyleSheet("color:#c9a66b; font-weight:bold; font-size:11pt;")
        f_row.addWidget(khz, 0, Qt.AlignBottom)
        f_row.addStretch(1)
        left.addLayout(f_row)
        lay.addLayout(left, 0)

        mid = QVBoxLayout()
        mid.setSpacing(4)
        name_row = QHBoxLayout()
        self.lbl_station = QLabel("—")
        self.lbl_station.setStyleSheet("color:#fef3c7; font-size:18pt; font-weight:bold;")
        self.lbl_name = QLabel("")
        self.lbl_name.setStyleSheet("color:#94a3b8; font-size:10pt;")
        name_row.addWidget(self.lbl_station)
        name_row.addWidget(self.lbl_name, 1)
        mid.addLayout(name_row)
        chips = QHBoxLayout()
        chips.setSpacing(4)
        self.radio_chips = QLabel("")
        self.radio_chips.setObjectName("badge")
        chips.addWidget(self.radio_chips)
        self.option_buttons = {}
        for key in ("auto_rf", "auto_gain", "anti_qrm", "sharpness"):
            b = QPushButton(key)
            b.setObjectName("chip")
            b.setCheckable(True)
            b.setCursor(Qt.PointingHandCursor)
            b.clicked.connect(lambda _=False, k=key: self.option_clicked.emit(k))
            chips.addWidget(b)
            self.option_buttons[key] = b
        chips.addStretch(1)
        mid.addLayout(chips)
        lay.addLayout(mid, 1)

        right = QHBoxLayout()
        clock_box = QVBoxLayout()
        utc = QLabel("UTC")
        utc.setStyleSheet("color:#7dd3fc; font-size:9pt; font-weight:bold;")
        clock_box.addWidget(utc)
        self.lbl_clock = QLabel("--:--:--")
        self.lbl_clock.setStyleSheet(f"color:#7dd3fc; {BIG_DIGITS}")
        clock_box.addWidget(self.lbl_clock)
        right.addLayout(clock_box)
        meter = QVBoxLayout()
        self.lbl_smeter = QLabel("S —")
        self.lbl_smeter.setStyleSheet("color:#e2e8f0; font-weight:bold; font-size:11pt;")
        self.lbl_quality = QLabel("")
        self.lbl_quality.setStyleSheet("color:#86efac; font-size:9pt;")
        meter.addWidget(self.lbl_smeter, 0, Qt.AlignRight)
        meter.addWidget(self.lbl_quality, 0, Qt.AlignRight)
        right.addLayout(meter)
        lay.addLayout(right, 0)

    def tick_clock(self, now=None):
        now = now or datetime.now(timezone.utc)
        self.lbl_clock.setText(now.strftime("%H:%M:%S"))

    def update_state(self, st):
        self.lbl_service.setText(st.get("service", "WEFAX"))
        self.lbl_detail.setText(st.get("service_detail", ""))
        self.lbl_freq.setText(f"{st['freq_khz']:,.2f}".replace(",", " "))
        self.lbl_freq.setStyleSheet(f"color:{LCD if st.get('cat') else '#c58f1c'}; {BIG_DIGITS}")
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
        self.radio_chips.setText("   ".join(p for p in parts if p))
        for label, on, key in [o for o in st.get("options", ()) if len(o) > 2]:
            b = self.option_buttons.get(key)
            if b is not None:
                b.setText(label)
                b.setChecked(bool(on))
        self.lbl_smeter.setText((st.get("s_label") or "S —") if st.get("s_raw") is not None else "S n/d")
        self.lbl_quality.setText(st.get("quality", ""))


class ChartView(QWidget):
    """Image de la carte (niveaux de gris), mise à l'échelle dans la place disponible, sans déformation."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._img = None
        self._data = None
        self.setMinimumSize(320, 200)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)

    def set_array(self, arr):
        a = np.ascontiguousarray(np.asarray(arr, dtype=np.uint8))
        if a.ndim != 2 or a.size == 0:
            return
        self._data = a  # QImage ne copie pas : garder le tableau vivant
        h, w = a.shape
        self._img = QImage(a.data, w, h, w, QImage.Format_Grayscale8)
        self.update()

    def paintEvent(self, _event):
        p = QPainter(self)
        p.fillRect(self.rect(), QColor("#020617"))
        if self._img is not None:
            iw, ih = self._img.width(), self._img.height()
            scale = min(self.width() / iw, self.height() / ih)
            w, h = int(iw * scale), int(ih * scale)
            x, y = (self.width() - w) // 2, (self.height() - h) // 2
            p.setRenderHint(QPainter.SmoothPixmapTransform, True)
            p.drawImage(QRect(x, y, w, h), self._img)
        p.end()

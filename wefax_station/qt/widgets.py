"""Widgets Qt de la station (PySide6) : bandeau du poste, image de la carte, thème sombre."""

from datetime import datetime, timezone

import numpy as np
from PySide6.QtCore import QPointF, QRect, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QFont, QFontMetrics, QImage, QPainter, QPen
from PySide6.QtWidgets import QFrame, QGridLayout, QHBoxLayout, QLabel, QPushButton, QSizePolicy, QVBoxLayout, QWidget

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
QGroupBox#panel { border: 1px solid #1e293b; border-radius: 4px; margin-top: 14px; padding: 6px 4px 4px 4px;
                  font-size: 8pt; font-weight: bold; color: #93c5fd; }
QGroupBox#panel::title { subcontrol-origin: margin; left: 6px; padding: 0 3px; }
QPushButton#quick { font-size: 8pt; padding: 3px 4px; }
QPushButton#quick:checked { background: #064e3b; border-color: #22d3ee; color: #a5f3fc; }
QComboBox#quick { font-size: 8pt; }
"""

# 2.18.0 — deux présentations : « standard » (par défaut) et « radioamateur » (vocabulaire du trafic : QRG,
# bande, QTH / locator, S-mètre, copie). Seuls les libellés changent ; le fonctionnement est le même.
PRESENTATIONS = {
    "standard": {
        "freq_unit": "kHz", "utc": "UTC", "bargraphs": {}, "journal": "Journal CAT / audio / scan",
        "connect": "🔌 Connexion + scan", "rx_on": "[ON] 🟢 Réception WEFAX", "rx_off": "[OFF] ⚪ Réception WEFAX",
        "last": "🗺 Dernière carte", "programme": "▶", "next": "Ensuite :",
    },
    "radioamateur": {
        "freq_unit": "kHz QRG", "utc": "UTC (Z)",
        "bargraphs": {"RF brut": "S-mètre", "Bande / réf.": "S/N bande", "Pic / réf.": "Porteuse",
                      "Qualité WEFAX": "Copie WEFAX", "Qualité RTTY": "Copie RTTY"},
        "journal": "Journal CAT / CI-V", "connect": "🔌 CAT + QSY auto", "rx_on": "[ON] 🟢 RX WEFAX",
        "rx_off": "[OFF] ⚪ RX WEFAX", "last": "🗺 Dernier fax", "programme": "QRV ▶", "next": "Puis :",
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
        self.lbl_khz = QLabel("kHz")
        self.lbl_khz.setStyleSheet("color:#c9a66b; font-weight:bold; font-size:11pt;")
        f_row.addWidget(self.lbl_khz, 0, Qt.AlignBottom)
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
        chips.addStretch(1)
        mid.addLayout(chips)
        # 2.18.0 — programme dans le bandeau : ce qui est en cours et ce qui vient (cartes et bulletins)
        self.lbl_now = QLabel("")
        self.lbl_now.setStyleSheet("color:#a7f3d0; font-size:9pt; font-weight:bold;")
        self.lbl_next = QLabel("")
        self.lbl_next.setStyleSheet("color:#94a3b8; font-size:8pt;")
        for w in (self.lbl_now, self.lbl_next):
            w.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
            mid.addWidget(w)
        lay.addLayout(mid, 1)

        right = QHBoxLayout()
        clock_box = QVBoxLayout()
        self.lbl_utc = QLabel("UTC")
        self.lbl_utc.setStyleSheet("color:#7dd3fc; font-size:9pt; font-weight:bold;")
        clock_box.addWidget(self.lbl_utc)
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

    presentation = "standard"
    qth = None  # (lat, lon) pour le locator de la présentation « radioamateur »

    def set_presentation(self, mode):
        self.presentation = mode if mode in PRESENTATIONS else "standard"
        p = PRESENTATIONS[self.presentation]
        self.lbl_khz.setText(p["freq_unit"])
        self.lbl_utc.setText(p["utc"])

    def set_programme(self, now_text, next_text):
        p = PRESENTATIONS[self.presentation]
        self.lbl_now.setText(f"{p['programme']} {now_text}")
        self.lbl_next.setText(f"{p['next']} {next_text}")
        self.lbl_now.setToolTip(now_text)
        self.lbl_next.setToolTip(next_text)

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
        if self.presentation == "radioamateur":
            parts.insert(0, band_name(st["freq_khz"]))
            if self.qth:
                parts.append("QTH " + maidenhead(*self.qth))
        self.radio_chips.setText("   ".join(p for p in parts if p))
        self.lbl_smeter.setText((st.get("s_label") or "S —") if st.get("s_raw") is not None else "S n/d")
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
        self.setMinimumSize(320, 200)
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

    def paintEvent(self, _event):
        p = QPainter(self)
        p.fillRect(self.rect(), QColor("#020617"))
        if self._img is not None:
            scale, x0, y0 = self._geometry()
            p.setRenderHint(QPainter.SmoothPixmapTransform, self.zoom < 3.0)
            p.drawImage(QRectF(x0, y0, self._img.width() * scale, self._img.height() * scale), self._img)
            if self.zoom > 1.0:
                p.setPen(QColor("#93c5fd"))
                p.setFont(QFont("Segoe UI", 8))
                p.drawText(QRect(6, 4, 220, 16), Qt.AlignLeft, f"Zoom ×{self.zoom:.1f} · double-clic : carte entière")
        p.end()


class SpectrumWidget(QWidget):
    """Spectre BF 0-3 000 Hz avec les repères du mode (WEFAX : 1500 / 1900 / blanc ; RTTY : S / M)."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.state = None
        self.setMinimumHeight(96)

    def set_state(self, state):
        self.state = state
        self.update()

    def paintEvent(self, _event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        w, h = self.width(), self.height()
        p.fillRect(self.rect(), QColor("#020617"))
        p.setPen(QColor("#18222f"))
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
            pen = QPen(QColor("#38bdf8"))
            pen.setWidthF(1.5)
            p.setPen(pen)
            for i in range(1, len(xs)):
                p.drawLine(int(xs[i - 1]), int(ys[i - 1]), int(xs[i]), int(ys[i]))
        else:
            p.setPen(QColor("#64748b"))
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


class BargraphWidget(QWidget):
    """Barres de télémétrie : RF brut, bande / réf., pic / réf., qualité WEFAX, qualité RTTY."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.rows = []
        self.setMinimumHeight(104)

    rename = {}  # 2.18.0 — libellés de la présentation « radioamateur »

    def set_rows(self, rows):
        rows = [(self.rename.get(r[0], r[0]),) + tuple(r[1:]) for r in (rows or [])]
        if rows != self.rows:
            self.rows = rows
            self.update()

    def paintEvent(self, _event):
        p = QPainter(self)
        w, h = self.width(), self.height()
        p.fillRect(self.rect(), QColor("#020617"))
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
        for i, (title, ratio, value, color, title_color) in enumerate(self.rows):
            yc = int(row_h * (i + 0.5))
            p.setFont(f_lab)
            p.setPen(QColor(title_color))
            p.drawText(QRect(2, int(yc - row_h / 2), label_w, int(row_h)), Qt.AlignVCenter | Qt.AlignLeft, title)
            p.fillRect(bar_x0, yc - bar_h // 2, bar_w, bar_h, QColor("#232f3e"))
            p.setPen(QColor("#2e3d4f"))
            p.drawRect(bar_x0, yc - bar_h // 2, bar_w, bar_h)
            if ratio:
                p.fillRect(bar_x0, yc - bar_h // 2, int(bar_w * max(0.0, min(1.0, ratio))), bar_h, QColor(color))
            p.setFont(f_val)
            p.setPen(QColor("#e6edf3"))
            p.drawText(QRect(bar_x0 + bar_w + 5, int(yc - row_h / 2), value_w, int(row_h)), Qt.AlignVCenter | Qt.AlignLeft, value)
        p.end()

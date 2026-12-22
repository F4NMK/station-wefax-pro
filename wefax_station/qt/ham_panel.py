"""Présentation « radioamateur » (2.19.0) : façade de transceiver.

Afficheur LCD ambré à segments (QRG en MHz façon poste HF : 3.855.00), annonciateurs du poste (mode, filtre, AGC,
P.AMP, ATT, CAT, RX / TX), S-mètre à barreaux gradué S1…S9 +20 +40 +60, horloge en heure Z, indicatif et
locator. Tout est dessiné au QPainter et suit la taille du bandeau : aucune police à segments à installer, rien ne
déborde sur un petit écran. Le thème « châssis » (STYLE_HAM) habille toute la fenêtre : touches caoutchouc,
voyant vert quand une touche est enclenchée, sérigraphie gris clair.

Le voyant TX reste toujours éteint : l'application ne fait que recevoir (garde-fou CI-V 1C / 17).
"""

from datetime import datetime, timezone

from pathlib import Path

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QFontMetricsF, QImage, QLinearGradient, QPainter, QPen, QPolygonF
from PySide6.QtWidgets import QGridLayout, QSizePolicy, QWidget

from wefax_station.qt.textfit import ElidedLabel

# ------------------------------------------------------------------ palette de la façade
AMBER = QColor("#ffb238")  # segments allumés
AMBER_DIM = QColor("#b9852f")  # QRG sans liaison CAT (valeur mémorisée, pas lue sur le poste)
AMBER_TEXT = QColor("#e9c27e")  # petits textes de l'afficheur
GHOST = QColor(255, 178, 56, 30)  # segments éteints visibles à travers la vitre
GLASS_TOP, GLASS_BOT = QColor("#2b1f0c"), QColor("#140e06")
BEZEL = QColor("#0b0c0e")
CHASSIS_TOP, CHASSIS_BOT = QColor("#30353a"), QColor("#1b1e21")
SILK, SILK_DIM = QColor("#c3cacf"), QColor("#7f888f")
LED_GREEN, LED_RED_OFF = QColor("#3ddc5a"), QColor("#4a1a16")
METER_HOT = QColor("#ff7a3d")  # barreaux au-dessus de S9

STYLE_HAM = """
QWidget { background: #1d2124; color: #e1e5e8; font-family: 'Segoe UI', 'Noto Sans', sans-serif; font-size: 10pt; }
QMainWindow::separator { background: #2c3136; width: 4px; height: 4px; }
QMenuBar { background: #15181a; color: #c8cfd4; border-bottom: 1px solid #2c3136; }
QMenuBar::item:selected { background: #34302a; color: #ffd28a; }
QMenu { background: #22272a; border: 1px solid #3a4146; }
QMenu::item:selected { background: #3d3322; color: #ffd28a; }
QPlainTextEdit, QTextEdit, QTextBrowser { background: #0f1112; color: #e6c48a; border: 1px solid #33393e;
    font-family: 'Consolas', 'DejaVu Sans Mono', monospace; font-size: 9pt; }
QTextBrowser { font-family: 'Segoe UI', 'Noto Sans', sans-serif; font-size: 10pt; color: #dfe4e8; }
QPushButton { color: #e3e7ea; border: 1px solid #0f1113; border-top: 2px solid #565d63; border-bottom: 2px solid #0a0b0c;
    border-radius: 6px; padding: 4px 11px;
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #42484e, stop:1 #2a2e32); }
QPushButton:hover { background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #4c535a, stop:1 #32373c); }
QPushButton:pressed { background: #25292c; border-top-color: #1a1c1e; }
QPushButton:checked { color: #9af2ad; border-top: 2px solid #3ddc5a;
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #34443a, stop:1 #222c25); }
QPushButton:disabled { color: #6b7379; }
QPushButton#chip { font-size: 8pt; font-weight: bold; padding: 3px 8px; border-radius: 5px; color: #9aa3aa; }
QPushButton#chip:checked { color: #ffd28a; border-top: 2px solid #ffb238;
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #4a3f2a, stop:1 #2d271b); }
QLabel#badge { background: #121416; border: 1px solid #3a4146; border-radius: 3px; padding: 2px 6px; font-size: 8pt;
    color: #e6c48a; }
QLabel#sidetitle { color: #ffb238; font-weight: bold; font-size: 8pt; }
QDockWidget { color: #c3cacf; font-weight: bold; }
QDockWidget::title { background: #15181a; padding: 4px; border-bottom: 1px solid #3a4146; }
QStatusBar { background: #121416; color: #c3cacf; }
QCheckBox::indicator, QRadioButton::indicator { width: 15px; height: 15px; border: 1px solid #8a949b; background: #0b0d0e; }
QCheckBox::indicator { border-radius: 3px; }
QRadioButton::indicator { border-radius: 8px; }
QCheckBox::indicator:checked { background: #1f7a3a; border-color: #35d15b; image: url(@COCHE@); }
QRadioButton::indicator:checked { background: #35d15b; }
QCheckBox::indicator:hover, QRadioButton::indicator:hover { border-color: #ffb238; }
QGroupBox#panel { border: 1px solid #3a4146; border-radius: 6px; margin-top: 14px; padding: 6px 4px 4px 4px;
    font-size: 8pt; font-weight: bold; color: #c3cacf; background: #22272a; }
QGroupBox#panel::title { subcontrol-origin: margin; left: 8px; padding: 0 4px; color: #ffb238; }
QPushButton#quick { font-size: 8pt; padding: 3px 4px; }
QComboBox#quick { font-size: 8pt; }
QComboBox, QLineEdit, QSpinBox, QDoubleSpinBox { background: #111315; border: 1px solid #3a4146; border-radius: 4px;
    padding: 2px 6px; color: #f0d29a; }
QTabBar::tab { background: #2a2f33; padding: 5px 12px; border: 1px solid #3a4146; border-bottom: none;
    border-top-left-radius: 5px; border-top-right-radius: 5px; color: #b9c1c7; }
QTabBar::tab:selected { background: #1d2124; color: #ffd28a; border-top: 2px solid #ffb238; }
QHeaderView::section { background: #2a2f33; color: #c3cacf; border: 0; border-right: 1px solid #3a4146; padding: 3px 6px; }
QTableWidget, QTableView, QListWidget, QTreeWidget { background: #141719; alternate-background-color: #1a1e21;
    gridline-color: #2c3136; selection-background-color: #4a3c1e; selection-color: #ffe2a8; }
QToolTip { background: #121416; color: #ffd28a; border: 1px solid #b9852f; padding: 4px; }
QPushButton#primary { color: #fff3d6; font-weight: bold; border-top: 2px solid #ffb238;
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #5a4524, stop:1 #3a2d18); }
QPushButton#primary:checked { color: #9af2ad; border-top: 2px solid #3ddc5a;
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #34443a, stop:1 #222c25); }
QPushButton#warn { color: #fff; font-weight: bold; background: #b45309; }
QPushButton#success { color: #fff; font-weight: bold; background: #047857; }
QLabel#hint { color: #ffd28a; background: #3d3322; border: 1px solid #b9852f; border-radius: 10px; padding: 2px 10px;
    font-size: 9pt; font-weight: bold; }
QScrollBar:vertical { background: #15181a; width: 10px; margin: 2px; }
QScrollBar::handle:vertical { background: #3a4146; border-radius: 4px; min-height: 28px; }
QScrollBar:horizontal { background: #15181a; height: 10px; margin: 2px; }
QScrollBar::handle:horizontal { background: #3a4146; border-radius: 4px; min-width: 28px; }
QScrollBar::add-line, QScrollBar::sub-line { width: 0; height: 0; }
QScrollBar::add-page, QScrollBar::sub-page { background: transparent; }
""".replace("@COCHE@", (Path(__file__).resolve().parent.parent / "assets" / "coche.svg").as_posix())

# ------------------------------------------------------------------ afficheur à 7 segments (dessiné)
SEGMENTS = {
    "0": "abcdef", "1": "bc", "2": "abdeg", "3": "abcdg", "4": "bcfg", "5": "acdfg", "6": "acdefg", "7": "abc",
    "8": "abcdefg", "9": "abcdfg", "-": "g", " ": "",
}


def qrg_text(khz):
    """Fréquence en MHz façon afficheur de poste : 3 855,00 kHz → « 3.855.00 » ; 147,3 kHz → « 0.147.30 »."""
    tens = int(round(float(khz) * 100))  # pas de 10 Hz
    mhz, rest = divmod(tens, 100000)
    return f"{mhz:>2d}.{rest // 100:03d}.{rest % 100:02d}"


def _cells(text):
    """Découpe « 22:47:50 » ou « 3.855.00 » en cases : [(chiffre, point_décimal)] et « : » (case étroite)."""
    cells = []
    for ch in text:
        if ch == "." and cells and cells[-1][0] != ":":
            cells[-1] = (cells[-1][0], True)
        else:
            cells.append((ch, False))
    return cells


def seven_width(text, h):
    """Largeur dessinée d'un texte à segments de hauteur h (pour caler la taille sur la place disponible)."""
    w = 0.0
    for ch, _dp in _cells(text):
        w += h * (0.26 if ch == ":" else 0.54) + h * (0.12 if ch == ":" else 0.25)
    return w + h * 0.12  # inclinaison


def draw_seven(p, text, x, y, h, on, ghost, slant=0.1):
    """Dessine text (chiffres, « . », « : », espace) à segments, coin haut-gauche (x, y), hauteur h. Les segments
    éteints sont dessinés en « fantôme » comme sur un vrai afficheur. Renvoie la largeur occupée."""
    t = h * 0.115
    g = t * 0.22
    w = h * 0.54
    gap = h * 0.25
    ybot = y + h
    x0 = x
    p.setPen(Qt.NoPen)

    def sk(px, py):  # chiffres penchés vers la droite, comme les afficheurs des postes
        return QPointF(px + slant * (ybot - py), py)

    def hseg(cx, cy, length):
        a = length / 2
        return QPolygonF([sk(cx - a, cy), sk(cx - a + t / 2, cy - t / 2), sk(cx + a - t / 2, cy - t / 2),
                          sk(cx + a, cy), sk(cx + a - t / 2, cy + t / 2), sk(cx - a + t / 2, cy + t / 2)])

    def vseg(cx, cy, length):
        a = length / 2
        return QPolygonF([sk(cx, cy - a), sk(cx + t / 2, cy - a + t / 2), sk(cx + t / 2, cy + a - t / 2),
                          sk(cx, cy + a), sk(cx - t / 2, cy + a - t / 2), sk(cx - t / 2, cy - a + t / 2)])

    for ch, dp in _cells(text):
        if ch == ":":
            cw = h * 0.26
            for fy in (0.32, 0.72):
                for color in (ghost, on):
                    p.setBrush(color)
                    p.drawPolygon(QPolygonF([sk(x + cw / 2 - t / 2, y + h * fy - t / 2), sk(x + cw / 2 + t / 2, y + h * fy - t / 2),
                                             sk(x + cw / 2 + t / 2, y + h * fy + t / 2), sk(x + cw / 2 - t / 2, y + h * fy + t / 2)]))
            x += cw + h * 0.12
            continue
        lh, lv = w - t - 2 * g, h / 2 - t / 2 - 2 * g
        polys = {
            "a": hseg(x + w / 2, y + t / 2, lh), "g": hseg(x + w / 2, y + h / 2, lh), "d": hseg(x + w / 2, y + h - t / 2, lh),
            "f": vseg(x + t / 2, y + (h + t) / 4, lv), "b": vseg(x + w - t / 2, y + (h + t) / 4, lv),
            "e": vseg(x + t / 2, y + (3 * h - t) / 4, lv), "c": vseg(x + w - t / 2, y + (3 * h - t) / 4, lv),
        }
        lit = SEGMENTS.get(ch, "")
        for name, poly in polys.items():
            p.setBrush(on if name in lit else ghost)
            p.drawPolygon(poly)
        dx = x + w + gap * 0.42
        p.setBrush(on if dp else ghost)
        p.drawPolygon(QPolygonF([sk(dx - t / 2, ybot - t), sk(dx + t / 2, ybot - t), sk(dx + t / 2, ybot), sk(dx - t / 2, ybot)]))
        x += w + gap
    return x - x0


def _glass(p, rect, radius=7):
    """Lunette noire et vitre de l'afficheur ; renvoie le rectangle utile (vitre)."""
    p.setPen(Qt.NoPen)
    p.setBrush(BEZEL)
    p.drawRoundedRect(rect, radius, radius)
    inner = rect.adjusted(4, 4, -4, -4)
    grad = QLinearGradient(inner.topLeft(), inner.bottomLeft())
    grad.setColorAt(0.0, GLASS_TOP)
    grad.setColorAt(1.0, GLASS_BOT)
    p.setBrush(grad)
    p.drawRoundedRect(inner, radius - 3, radius - 3)
    p.setPen(QPen(QColor(255, 220, 160, 18), 1))  # reflet discret en haut de la vitre
    p.drawLine(QPointF(inner.left() + 6, inner.top() + 1.5), QPointF(inner.right() - 6, inner.top() + 1.5))
    return inner


def _font(px, bold=False, family="Segoe UI"):
    f = QFont(family)
    f.setPixelSize(max(7, int(px)))
    f.setBold(bold)
    return f


def _elide(p, text, width):
    return QFontMetricsF(p.font()).elidedText(text, Qt.ElideRight, max(0.0, width))


class LcdPanel(QWidget):
    """Afficheur principal : annonciateurs, QRG à segments, S-mètre à barreaux, station, ligne d'état."""

    METER_SEGMENTS = 30
    INLINE_WF_MIN_W = 980  # 2.20.4 — largeur utile de l'afficheur à partir de laquelle la chute d'eau y est intégrée

    def __init__(self, parent=None):
        super().__init__(parent)
        self.state = {}
        self.waterfall = None  # WaterfallWidget dont l'afficheur reprend les lignes (grand écran)
        self.inline_wf = False
        self.on_inline_change = None
        # 2.32.0 — affichage condensé : spectre au-dessus de la chute d'eau et mesures sur la ligne du bas ;
        # puces P.AMP / FIL / ATT cliquables (réception seule)
        self.split_spectrum = False
        self.spectrum_state = None
        self.measures = []
        self.on_annunciator = None
        self._ann_rects = []
        self.setMouseTracking(True)
        self.locator = ""
        self.setMinimumSize(430, 104)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
        self._base_tip = ("Afficheur du poste : QRG lue en CI-V (ambre pâle = liaison CAT coupée), S-mètre, "
                          "annonciateurs (P.AMP, FIL et ATT cliquables). Le voyant TX reste éteint : l'application ne "
                          "fait que recevoir.")
        self.setToolTip(self._base_tip)

    def sizeHint(self):
        from PySide6.QtCore import QSize

        return QSize(760, 134)

    def set_state(self, st, locator=""):
        self.state = dict(st or {})
        self.locator = locator or ""
        self.update()

    def meter_ratio(self):
        raw = self.state.get("s_raw")
        return None if raw is None else max(0.0, min(1.0, float(raw) / 241.0))

    def annunciators(self):
        """[(texte, allumé)] de la rangée du haut, dans l'ordre du poste."""
        st = self.state
        agc = str(st.get("agc", "") or "").upper()
        pre = int(st.get("preamp") or 0)
        items = [
            (str(st.get("mode", "") or "USB"), True),
            (str(st.get("filter", "") or "FIL"), bool(st.get("filter"))),
            ("AGC-" + (agc[:1] if agc else "-"), bool(agc)),
            (f"P.AMP{pre}" if pre else "P.AMP", bool(pre)),
            ("ATT", bool(st.get("att"))),
            ("NR", bool(st.get("nr"))),
            ("CAT", bool(st.get("cat"))),
        ]
        if st.get("rf_gain") is not None:
            items.append((f"RF{round(int(st['rf_gain']) * 100 / 255)}%", True))
        return items

    ANN_KEYS = ("mode", "filter", "agc", "preamp", "att", "nr", "cat", "rf")
    ANN_CLICKABLE = ("filter", "preamp", "att")

    def _ann_at(self, pos):
        for rect, key in self._ann_rects:
            if rect.contains(QPointF(pos)) and key in self.ANN_CLICKABLE:
                return key
        return None

    def mouseMoveEvent(self, event):
        key = self._ann_at(event.position()) if self.on_annunciator else None
        self.setCursor(Qt.PointingHandCursor if key else Qt.ArrowCursor)
        tips = {"preamp": "Clic : P.AMP suivant (0 → 1 → 2)", "filter": "Clic : filtre FI suivant (FIL1 → 2 → 3)",
                "att": "Clic : atténuateur −20 dB marche / arrêt"}
        self.setToolTip(tips.get(key, self._base_tip))

    def mousePressEvent(self, event):
        key = self._ann_at(event.position())
        if key and self.on_annunciator is not None and event.button() == Qt.LeftButton:
            self.on_annunciator(key)
            event.accept()
            return
        super().mousePressEvent(event)

    def paintEvent(self, _event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        st = self.state
        g = _glass(p, QRectF(self.rect()).adjusted(1, 1, -1, -1))
        pad = max(6.0, g.height() * 0.07)
        x0, y0, w, h = g.left() + pad, g.top() + pad * 0.7, g.width() - 2 * pad, g.height() - 1.4 * pad

        # rangée du haut : service (inversé), annonciateurs, RX / TX
        # 2.32.2 — mode spectre : rangée des puces plus basse et plus fine (F4NMK, 19/12 : « P.AMP1, CAT, RF100 % trop
        # gros », la rangée débordait sur la zone du spectre et en réduisait la hauteur)
        top_h = h * (0.14 if self.split_spectrum else 0.19)
        p.setFont(_font(top_h * 0.78, True))
        fm = QFontMetricsF(p.font())
        service = str(st.get("service", "WEFAX"))
        sw = fm.horizontalAdvance(service) + top_h * 0.8
        p.setPen(Qt.NoPen)
        p.setBrush(AMBER)
        p.drawRoundedRect(QRectF(x0, y0, sw, top_h), 2, 2)
        p.setPen(GLASS_BOT)
        p.drawText(QRectF(x0, y0, sw, top_h), Qt.AlignCenter, service)
        split = bool(self.split_spectrum)
        rx_s = 0.62 if split else 1.0  # 2.32.1 — voyants RX / TX plus petits quand le spectre est dans l'afficheur
        rx_font = _font(top_h * 0.78 * rx_s, True)
        rx_fm = QFontMetricsF(rx_font)
        rx_w = rx_fm.horizontalAdvance("RX  TX") + top_h * 2.4 * rx_s
        x = x0 + sw + top_h * 0.6
        self._ann_rects = []
        for key, (text, lit) in zip(self.ANN_KEYS, self.annunciators()):
            tw = fm.horizontalAdvance(text)
            if x + tw > x0 + w - rx_w:
                break
            p.setPen(AMBER if lit else GHOST)
            p.drawText(QRectF(x, y0, tw + 2, top_h), Qt.AlignVCenter | Qt.AlignLeft, text)
            self._ann_rects.append((QRectF(x - 3, y0 - 2, tw + 8, top_h + 4), key))
            x += tw + top_h * 0.7
        # voyants RX (vert, allumé quand le décodage écoute) et TX (toujours éteint)
        led = top_h * 0.42 * rx_s
        xr = x0 + w - rx_w + top_h * 0.2
        p.setFont(rx_font)
        for label, color in (("RX", LED_GREEN if st.get("rx_on", True) else LED_RED_OFF), ("TX", LED_RED_OFF)):
            p.setPen(Qt.NoPen)
            p.setBrush(color)
            p.drawEllipse(QPointF(xr + led / 2, y0 + top_h / 2), led / 2, led / 2)
            p.setPen(AMBER_TEXT if label == "RX" else GHOST)
            p.drawText(QRectF(xr + led + 3, y0, rx_fm.horizontalAdvance(label) + 4, top_h), Qt.AlignVCenter | Qt.AlignLeft, label)
            xr += led + rx_fm.horizontalAdvance(label) + top_h * 0.9 * rx_s

        # zone centrale : QRG à gauche ; S-mètre à droite ; station au milieu (écran large) ou sous le S-mètre
        mid_y = y0 + top_h + h * 0.07
        mid_h = h * 0.55
        wide = w >= 860
        # 2.21.1 — S-mètre plus discret sur grand écran (F4NMK : « trop proéminent »), la chute d'eau prend la place
        meter_w = min(330.0, max(150.0, w * 0.22)) if wide else max(150.0, w * 0.40)
        freq_max = w * 0.40 if wide else w - meter_w - pad * 1.5
        p.setFont(_font(mid_h * 0.2, True))
        unit_w = QFontMetricsF(p.font()).horizontalAdvance("MHz") + 6
        text = qrg_text(st.get("freq_khz", 0.0) or 0.0)
        dh = min(mid_h, (freq_max - unit_w) / seven_width(text, 1.0))
        on = AMBER if st.get("cat") else AMBER_DIM
        used = draw_seven(p, text, x0, mid_y + (mid_h - dh) / 2, dh, on, GHOST)
        p.setPen(AMBER_TEXT)
        p.drawText(QRectF(x0 + used + 2, mid_y + (mid_h - dh) / 2, unit_w, dh), Qt.AlignBottom | Qt.AlignLeft, "MHz")

        mx = x0 + w - meter_w
        sid = str(st.get("station", "") or "—")
        name = str(st.get("name", "") or "")
        inline = wide and self.waterfall is not None and w >= self.INLINE_WF_MIN_W
        if inline != self.inline_wf:
            self.inline_wf = inline
            if self.on_inline_change is not None:
                self.on_inline_change(inline)
        split = split and wide and inline
        zone_left = None
        if wide:
            if split:  # 2.32.1 — S-mètre remonté, mesures en bargraphes dessous (demande de F4NMK du 19/12)
                m_top = y0 + top_h + h * 0.02
                m_h = mid_h * 0.5
                self._paint_meter(p, QRectF(mx, m_top, meter_w, m_h))
                self._paint_measures(p, QRectF(mx, m_top + m_h + h * 0.05, meter_w, y0 + h - (m_top + m_h + h * 0.05)))
            else:
                self._paint_meter(p, QRectF(mx, mid_y + mid_h * 0.2, meter_w, mid_h * 0.6))
            sx = x0 + used + unit_w + pad * 2
            sw = mx - sx - pad * 2
            if inline:  # 2.20.4 — chute d'eau entre la station et le S-mètre (place perdue sur grand écran)
                # 2.22.3 — F4NMK, 04/12 : « agrandis le waterfall, il y a de la place ». La colonne station prend la
                # largeur de son texte (indicatif et nom), plus une part fixe de l'écran ; la chute d'eau prend tout
                # le reste, et toute la hauteur entre les annonciateurs et la ligne du bas.
                p.setFont(_font(mid_h * 0.44, True))
                need = QFontMetricsF(p.font()).horizontalAdvance(sid)
                p.setFont(_font(mid_h * 0.21))
                need = max(need, QFontMetricsF(p.font()).horizontalAdvance(name)) + pad
                st_w = min(sw * 0.42, max(90.0, need))
                wf_top = y0 + top_h + h * 0.015
                wf_bot = (y0 + h) if split else (mid_y + mid_h + h * 0.035)  # 2.32.1 — jusqu'en bas
                wf_x = sx + st_w + pad
                ann_right = max((rc.right() for rc, _k in self._ann_rects), default=x0)
                if split and ann_right < wf_x - pad:  # 2.32.1 — et jusqu'en haut quand les puces s'arrêtent avant
                    wf_top = y0
                zone_left = wf_x
                zone = QRectF(wf_x, wf_top, mx - pad - wf_x, wf_bot - wf_top)
                if split:  # 2.32.0 — spectre (haut) et chute d'eau (bas) dans l'afficheur
                    sp_h = zone.height() * 0.5
                    self._paint_spectrum(p, QRectF(zone.left(), zone.top(), zone.width(), sp_h))
                    self._paint_waterfall(p, QRectF(zone.left(), zone.top() + sp_h + 2, zone.width(),
                                                    zone.height() - sp_h - 2))
                else:
                    self._paint_waterfall(p, zone)
                sw = st_w
            p.setFont(_font(mid_h * 0.44, True))
            p.setPen(AMBER)
            p.drawText(QRectF(sx, mid_y, sw, mid_h * 0.6), Qt.AlignBottom | Qt.AlignLeft, _elide(p, sid, sw))
            p.setFont(_font(mid_h * 0.21))
            p.setPen(AMBER_TEXT)
            p.drawText(QRectF(sx, mid_y + mid_h * 0.62, sw, mid_h * 0.38), Qt.AlignTop | Qt.AlignLeft, _elide(p, name, sw))
        else:
            self._paint_meter(p, QRectF(mx, mid_y, meter_w, mid_h * 0.62))
            p.setFont(_font(mid_h * 0.27, True))
            sid_w = min(meter_w * 0.45, QFontMetricsF(p.font()).horizontalAdvance(sid) + 8)
            p.setPen(AMBER)
            y_st = mid_y + mid_h * 0.64
            p.drawText(QRectF(mx, y_st, sid_w, mid_h * 0.36), Qt.AlignVCenter | Qt.AlignLeft, _elide(p, sid, sid_w))
            p.setFont(_font(mid_h * 0.19))
            p.setPen(AMBER_TEXT)
            p.drawText(QRectF(mx + sid_w, y_st, meter_w - sid_w, mid_h * 0.36), Qt.AlignVCenter | Qt.AlignLeft,
                       _elide(p, name, meter_w - sid_w))

        # ligne du bas : bande, VFO, mode du service, QTH ; qualité de copie à droite
        bot_y = mid_y + mid_h + h * 0.05
        bot_h = y0 + h - bot_y
        p.setFont(_font(bot_h * (0.56 if self.split_spectrum else 0.72)))
        dial = st.get("dial_khz")
        parts = [st.get("band", ""), (f"VFO {qrg_text(dial).strip()}" if dial else ""), st.get("service_detail", "")]
        if self.locator:
            parts.append(f"QTH {self.locator}")
        quality = str(st.get("quality", "") or "").replace("Fiabilité", "Copie")
        line_w = w
        if split and zone_left is not None:  # la copie est dans les bargraphes ; la ligne s'arrête au spectre
            quality = ""
            line_w = zone_left - x0 - pad
        qw = (QFontMetricsF(p.font()).horizontalAdvance(quality) + 6) if quality else 0
        p.setPen(AMBER_TEXT)
        p.drawText(QRectF(x0, bot_y, line_w - qw - 8, bot_h), Qt.AlignVCenter | Qt.AlignLeft,
                   _elide(p, "   ".join(s for s in parts if s), line_w - qw - 8))
        p.setPen(AMBER)
        p.drawText(QRectF(x0 + w - qw, bot_y, qw, bot_h), Qt.AlignVCenter | Qt.AlignRight, quality)
        p.end()

    def _paint_measures(self, p, r):
        """2.32.1 — bargraphes à barreaux sous le S-mètre : S/N bande, porteuse, copie (mesures du panneau)."""
        rows = [m for m in (self.measures or []) if len(m) >= 3][:4]
        if not rows or r.height() < 12:
            return
        row_h = r.height() / len(rows)
        p.setFont(_font(max(7.0, min(row_h * 0.62, 12.0)), True))
        fm = QFontMetricsF(p.font())
        lab_w = max(fm.horizontalAdvance(str(m[0])) for m in rows) + 6
        val_w = max(fm.horizontalAdvance(str(m[2])) for m in rows) + 6
        n = 20
        for i, (label, ratio, value) in enumerate(rows):
            y = r.top() + i * row_h
            p.setPen(AMBER_TEXT)
            p.drawText(QRectF(r.left(), y, lab_w, row_h), Qt.AlignVCenter | Qt.AlignLeft, str(label))
            bx, bw = r.left() + lab_w, max(10.0, r.width() - lab_w - val_w)
            lit = int(round(max(0.0, min(1.0, float(ratio or 0.0))) * n))
            step = bw / n
            p.setPen(Qt.NoPen)
            for k in range(n):
                p.setBrush(AMBER if k < lit else GHOST)
                p.drawRect(QRectF(bx + k * step + 0.5, y + row_h * 0.22, step * 0.62, row_h * 0.56))
            p.setPen(AMBER if value not in ("n/d", "—") else AMBER_DIM)
            p.drawText(QRectF(bx + bw + 2, y, val_w, row_h), Qt.AlignVCenter | Qt.AlignRight, str(value))

    def _paint_spectrum(self, p, r):
        """2.32.0 — courbe du spectre audio 0-3 kHz et repères du mode, à la place du panneau de droite."""
        import numpy as np

        p.setPen(Qt.NoPen)
        p.setBrush(QColor("#050403"))
        p.drawRoundedRect(r, 3, 3)
        inner = r.adjusted(3, 3, -3, -3)
        st = self.spectrum_state or {}
        freqs, psd = st.get("freqs"), st.get("psd_db")
        span = 3000.0
        if freqs is not None and psd is not None and len(freqs) > 8:
            f = np.asarray(freqs, float)
            d = np.asarray(psd, float)
            lo = float(np.percentile(d, 10))
            hi = max(lo + 20.0, float(np.max(d)))
            n = max(16, int(inner.width() / 2))
            xs = np.linspace(0.0, span, n)
            ys = np.interp(xs, f, d)
            poly = QPolygonF([QPointF(inner.left() + inner.width() * x / span,
                                      inner.bottom() - inner.height() * max(0.0, min(1.0, (y - lo) / (hi - lo))))
                              for x, y in zip(xs, ys)])
            p.setPen(QPen(AMBER, 1.3))
            p.drawPolyline(poly)
        else:
            p.setFont(_font(inner.height() * 0.22))
            p.setPen(AMBER_DIM)
            p.drawText(inner, Qt.AlignCenter, "spectre : en attente de l'audio du poste")
        p.setFont(_font(max(8.0, inner.height() * 0.2), True))
        for hz, label, _c in st.get("markers") or ():
            x = inner.left() + inner.width() * float(hz) / span
            p.setPen(QPen(QColor(255, 178, 56, 150), 1, Qt.DashLine))
            p.drawLine(QPointF(x, inner.top()), QPointF(x, inner.bottom()))
            if label:
                p.setPen(AMBER_TEXT)
                p.drawText(QRectF(x + 2, inner.top(), 60, inner.height() * 0.3), Qt.AlignLeft | Qt.AlignTop, label)
        badge = st.get("badge")
        if badge:
            p.setPen(AMBER_TEXT)
            p.drawText(QRectF(inner.left() + 2, inner.top(), inner.width() * 0.4, inner.height() * 0.3),
                       Qt.AlignLeft | Qt.AlignTop, str(badge))
        p.setPen(QPen(QColor(255, 178, 56, 60), 1))
        p.setBrush(Qt.NoBrush)
        p.drawRoundedRect(r, 3, 3)

    def _paint_waterfall(self, p, r):
        """Chute d'eau audio 0-3 kHz dans l'afficheur, ligne la plus récente en haut, repères du mode."""
        p.setPen(Qt.NoPen)
        p.setBrush(QColor("#050403"))
        p.drawRoundedRect(r, 3, 3)
        inner = r.adjusted(2, 2, -2, -2)
        img = self.waterfall.qimage(max_rows=int(min(self.waterfall.ROWS, max(30, inner.height() * 1.5))))
        if img is not None:
            p.drawImage(inner, img)
        else:
            p.setFont(_font(inner.height() * 0.16))
            p.setPen(AMBER_DIM)
            p.drawText(inner, Qt.AlignCenter, "chute d'eau : en attente de l'audio du poste")
        p.setFont(_font(max(8.0, inner.height() * 0.13), True))
        span = getattr(self.waterfall, "SPAN_HZ", 3000.0)
        for hz, label, _c in getattr(self.waterfall, "markers", ()) or ():
            x = inner.left() + inner.width() * hz / span
            p.setPen(QPen(QColor(255, 178, 56, 150), 1, Qt.DashLine))
            p.drawLine(QPointF(x, inner.top()), QPointF(x, inner.bottom()))
            if label:
                p.setPen(AMBER_TEXT)
                p.drawText(QRectF(x + 2, inner.top(), 60, inner.height() * 0.2), Qt.AlignLeft | Qt.AlignTop, label)
        p.setPen(QPen(QColor(255, 178, 56, 60), 1))
        p.setBrush(Qt.NoBrush)
        p.drawRoundedRect(r, 3, 3)

    def _paint_meter(self, p, r):
        """S-mètre à barreaux : S1…S9 sur la première moitié (raw 0-120 de l'IC-705), +20…+60 dB au-delà."""
        n = self.METER_SEGMENTS
        scale_h = r.height() * 0.36
        p.setFont(_font(scale_h * 0.85, True))
        fm = QFontMetricsF(p.font())
        label = str(self.state.get("s_label", "") or "") if self.state.get("s_raw") is not None else "S --"
        label = label.replace("dB", "")
        lab_w = fm.horizontalAdvance("S9+60") + 6
        bw = r.width() - lab_w
        p.setPen(AMBER_TEXT)
        p.drawText(QRectF(r.left(), r.top(), fm.horizontalAdvance("S") + 4, scale_h), Qt.AlignVCenter | Qt.AlignLeft, "S")
        for frac, txt in ((1 / 9, "1"), (3 / 9, "3"), (5 / 9, "5"), (7 / 9, "7"), (1.0, "9")):
            cx = r.left() + bw * 0.5 * frac
            p.setPen(AMBER_TEXT)
            p.drawText(QRectF(cx - 12, r.top(), 24, scale_h), Qt.AlignCenter, txt)
        for frac, txt in ((1 / 3, "+20"), (2 / 3, "+40"), (1.0, "+60")):
            cx = r.left() + bw * (0.5 + 0.5 * frac)
            p.setPen(METER_HOT)
            p.drawText(QRectF(cx - 18, r.top(), 34, scale_h), Qt.AlignCenter, txt)
        ratio = self.meter_ratio()
        lit = 0 if ratio is None else int(round(ratio * n))
        seg_y, seg_h = r.top() + scale_h + 2, r.height() - scale_h - 2
        step = bw / n
        p.setPen(Qt.NoPen)
        for i in range(n):
            hot = i >= n // 2
            color = (METER_HOT if hot else AMBER) if i < lit else GHOST
            p.setBrush(color)
            p.drawRect(QRectF(r.left() + i * step + 0.5, seg_y + (0 if hot else seg_h * 0.18), step * 0.62,
                              seg_h * (1.0 if hot else 0.82)))
        p.setPen(AMBER if ratio is not None else GHOST)
        p.drawText(QRectF(r.left() + bw + 4, seg_y - 2, lab_w, seg_h + 4), Qt.AlignVCenter | Qt.AlignRight, label)


class ClockPanel(QWidget):
    """Horloge en heure Z (afficheur à segments) et plaque de l'opérateur : indicatif, locator, « RX ONLY »."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.now = None
        self.callsign = ""
        self.locator = ""
        self.setMinimumSize(170, 104)
        self.setMaximumWidth(320)
        self.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Preferred)
        self.setToolTip("Heure UTC (Z), indicatif de l'opérateur et locator Maidenhead de la station")

    def sizeHint(self):
        from PySide6.QtCore import QSize

        return QSize(270, 170)

    def set_time(self, now):
        self.now = now
        self.update()

    def set_operator(self, callsign, locator):
        if (callsign, locator) != (self.callsign, self.locator):
            self.callsign, self.locator = callsign or "", locator or ""
            self.update()

    def paintEvent(self, _event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        r = QRectF(self.rect()).adjusted(1, 1, -1, -1)
        lcd = QRectF(r.left(), r.top(), r.width(), r.height() * 0.6)
        g = _glass(p, lcd, 6)
        text = (self.now or datetime.now(timezone.utc)).strftime("%H:%M:%S")
        pad = g.height() * 0.11  # 2.21.1 — chiffres plus grands
        zw = g.height() * 0.24
        dh = min(g.height() - 2 * pad, (g.width() - 2 * pad - zw) / seven_width(text, 1.0))
        used = draw_seven(p, text, g.left() + pad, g.top() + (g.height() - dh) / 2, dh, AMBER, GHOST)
        p.setFont(_font(dh * 0.42, True))
        p.setPen(AMBER_TEXT)
        p.drawText(QRectF(g.left() + pad + used, g.top() + (g.height() - dh) / 2, zw + 4, dh), Qt.AlignBottom | Qt.AlignLeft, "Z")
        # 2.21.1 — plaque d'indicatif gravée (un radioamateur est fier de son indicatif), sans éclipser l'afficheur
        plate = QRectF(r.left(), lcd.bottom() + 6, r.width(), r.bottom() - lcd.bottom() - 6)
        call = self.callsign or "SWL"  # sans indicatif : écouteur (short-wave listener)
        band = QRectF(plate.left(), plate.top(), plate.width(), plate.height() * 0.66)
        grad = QLinearGradient(band.topLeft(), band.bottomLeft())
        grad.setColorAt(0.0, QColor("#3a4046"))
        grad.setColorAt(1.0, QColor("#24282c"))
        p.setPen(QPen(QColor(0, 0, 0, 160), 1))
        p.setBrush(grad)
        p.drawRoundedRect(band, 5, 5)
        p.setPen(QPen(QColor(255, 255, 255, 30), 1))  # arête éclairée
        p.drawLine(QPointF(band.left() + 5, band.top() + 1), QPointF(band.right() - 5, band.top() + 1))
        p.setPen(QPen(AMBER, 2))  # filet ambré sous l'indicatif
        p.drawLine(QPointF(band.left() + 8, band.bottom() - 3), QPointF(band.left() + band.width() * 0.45, band.bottom() - 3))
        p.setFont(_font(band.height() * 0.62, True))
        cw = QFontMetricsF(p.font()).horizontalAdvance(call) + 12
        txt_r = QRectF(band.left() + 8, band.top(), cw, band.height() - 4)
        p.setPen(QColor(0, 0, 0, 170))  # gravure : ombre portée d'un pixel
        p.drawText(txt_r.translated(1, 1), Qt.AlignVCenter | Qt.AlignLeft, call)
        p.setPen(QColor("#eef2f5"))
        p.drawText(txt_r, Qt.AlignVCenter | Qt.AlignLeft, call)
        p.setFont(_font(band.height() * 0.34, True))
        p.setPen(AMBER_TEXT)
        p.drawText(QRectF(band.left() + cw, band.top(), band.width() - cw - 8, band.height() - 4),
                   Qt.AlignVCenter | Qt.AlignRight, self.locator)
        p.setFont(_font(plate.height() * 0.17, True))
        p.setPen(SILK_DIM)
        p.drawText(QRectF(plate.left() + 2, band.bottom() + 2, plate.width(), plate.bottom() - band.bottom() - 2),
                   Qt.AlignVCenter | Qt.AlignLeft, "RX ONLY · CI-V")
        p.end()


def pil_to_qimage(img):
    """Image PIL (RGBA) → QImage indépendante."""
    import numpy as np

    a = np.ascontiguousarray(np.asarray(img.convert("RGBA"), dtype=np.uint8))
    h, w = a.shape[:2]
    return QImage(a.data, w, h, 4 * w, QImage.Format_RGBA8888).copy()


class LogoPlate(QWidget):
    """2.20.0 — logo de l'opérateur (ou de son ADRASEC) encastré dans la façade, à côté de l'horloge.
    Sans fichier de logo ADRASEC, une plaque sérigraphiée « ADRASEC » le remplace (le logo officiel de
    l'association n'est pas reproduit : l'opérateur charge le sien dans Réglages › Opérateur)."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.kind = None
        self.qimg = None
        self._key = None
        self.setFixedWidth(118)
        self.setMinimumHeight(96)
        self.hide()

    def set_logo(self, kind, pil_img):
        key = (kind, id(pil_img))
        if key == self._key:
            return
        self._key = key
        self.kind = kind
        self.qimg = pil_to_qimage(pil_img) if pil_img is not None else None
        self.setVisible(kind is not None)
        tips = {"personal": "Logo de l'opérateur (Réglages › Opérateur)",
                "adrasec": "Logo ADRASEC (Réglages › Opérateur)",
                "adrasec_text": "Membre ADRASEC — chargez le logo de votre association dans Réglages › Opérateur"}
        self.setToolTip(tips.get(kind, ""))
        self.update()

    def paintEvent(self, _event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        p.setRenderHint(QPainter.SmoothPixmapTransform, True)
        side = min(self.width(), self.height()) - 2
        r = QRectF((self.width() - side) / 2, (self.height() - side) / 2, side, side)
        p.setPen(Qt.NoPen)
        p.setBrush(BEZEL)
        p.drawRoundedRect(r, 8, 8)
        inner = r.adjusted(5, 5, -5, -5)
        if self.qimg is not None and not self.qimg.isNull():
            p.setBrush(QColor("#f4f1ea") if self.qimg.hasAlphaChannel() else BEZEL)
            p.drawRoundedRect(inner, 5, 5)
            img = self.qimg.scaled(int(inner.width()) - 6, int(inner.height()) - 6, Qt.KeepAspectRatio,
                                   Qt.SmoothTransformation)
            p.drawImage(QPointF(inner.center().x() - img.width() / 2, inner.center().y() - img.height() / 2), img)
        elif self.kind == "adrasec_text":
            grad = QLinearGradient(inner.topLeft(), inner.bottomLeft())
            grad.setColorAt(0.0, QColor("#2a2f34"))
            grad.setColorAt(1.0, QColor("#1c1f22"))
            p.setBrush(grad)
            p.drawRoundedRect(inner, 5, 5)
            p.setPen(SILK)
            p.setFont(_font(inner.height() * 0.2, True))
            p.drawText(inner.adjusted(0, 0, 0, -inner.height() * 0.3), Qt.AlignCenter, "ADRASEC")
            p.setPen(AMBER_TEXT)
            p.setFont(_font(inner.height() * 0.095, True))
            p.drawText(inner.adjusted(4, inner.height() * 0.45, -4, -inner.height() * 0.08), Qt.AlignCenter | Qt.TextWordWrap,
                       "Radioamateurs\nSécurité civile")
        p.end()


class HamFacePanel(QWidget):
    """Bandeau complet de la présentation « radioamateur » : châssis, afficheur, horloge, programme en cours."""

    def __init__(self, parent=None):
        super().__init__(parent)
        # 2.21.1 — grille : le logo a exactement la hauteur de l'afficheur et se cale entre lui et l'horloge ;
        # l'horloge et la plaque d'indicatif occupent toute la hauteur à droite.
        lay = QGridLayout(self)
        lay.setContentsMargins(10, 8, 10, 6)
        lay.setHorizontalSpacing(14)
        lay.setVerticalSpacing(3)
        self.lcd = LcdPanel()
        lay.addWidget(self.lcd, 0, 0)
        self.lbl_now = ElidedLabel("")
        self.lbl_now.setStyleSheet("color:#ffd28a; font-size:9pt; font-weight:bold; background:transparent;")
        self.lbl_next = ElidedLabel("")
        self.lbl_next.setStyleSheet("color:#aab3ba; font-size:8pt; background:transparent;")
        for row, w in ((1, self.lbl_now), (2, self.lbl_next)):
            w.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
            lay.addWidget(w, row, 0, 1, 2)
        self.logo = LogoPlate()
        lay.addWidget(self.logo, 0, 1)
        self.clock = ClockPanel()
        lay.addWidget(self.clock, 0, 2, 3, 1)
        lay.setColumnStretch(0, 1)

    def resizeEvent(self, event):
        side = max(90, self.lcd.height())
        if self.logo.width() != side:
            self.logo.setFixedWidth(side)
        super().resizeEvent(event)

    def paintEvent(self, _event):
        p = QPainter(self)
        r = QRectF(self.rect())
        grad = QLinearGradient(r.topLeft(), r.bottomLeft())
        grad.setColorAt(0.0, CHASSIS_TOP)
        grad.setColorAt(1.0, CHASSIS_BOT)
        p.fillRect(r, grad)
        p.setPen(QPen(QColor(255, 255, 255, 22), 1))  # arête éclairée du panneau avant
        p.drawLine(QPointF(0, 0.5), QPointF(r.width(), 0.5))
        p.setPen(QPen(QColor(0, 0, 0, 140), 1))
        p.drawLine(QPointF(0, r.height() - 0.5), QPointF(r.width(), r.height() - 0.5))
        p.end()

    def set_programme(self, now_text, next_text):
        self.lbl_now.setText(now_text)
        self.lbl_next.setText(next_text)

    def update_state(self, st, locator="", callsign="", logo=(None, None)):
        self.lcd.set_state(st, locator)
        self.clock.set_operator(callsign, locator)
        self.logo.set_logo(*logo)

    def tick(self, now):
        self.clock.set_time(now)

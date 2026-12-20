"""Frise « Les 12 prochaines heures » : vent, mer et fiabilité au point de l'opérateur (2.22.0).

Une colonne par échéance (maintenant, +3, +6, +9, +12 h). La flèche montre où le vent POUSSE (comme sur une
carte de vent), la force Beaufort est sur fond de couleur (vert : pas de danger, jaune : prudence, orange :
danger petites unités, rouge : danger important), la barre du bas est la fiabilité : pleine et marquée
« mesurée » quand le carnet de vérification a assez de contrôles, hachurée et marquée « estimée » sinon.
"""

import math

from PySide6.QtCore import QPointF, QRectF, QSize, Qt
from PySide6.QtGui import QBrush, QColor, QFont, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QSizePolicy, QWidget

from wefax_station.qt.textfit import fit_text
from wefax_station.weather.outlook import _num, dir_words, grade

FORCE_COLORS = {1: "#22c55e", 2: "#eab308", 3: "#f97316", 4: "#ef4444"}
FORCE_WORDS = {1: "pas de danger", 2: "prudence", 3: "danger petites unités", 4: "danger important"}
THEME = {
    "standard": dict(bg="#0f172a", card="#111c2e", line="#1e293b", text="#e2e8f0", muted="#94a3b8", accent="#38bdf8"),
    "radioamateur": dict(bg="#1b1f22", card="#22272a", line="#3a4146", text="#e6e1d6", muted="#9aa3aa", accent="#ffb238"),
}


def force_level(bft):
    """Même échelle que la jauge du bulletin : ≤ 3 vert, 4-5 jaune, 6-7 orange, ≥ 8 rouge."""
    if bft is None:
        return None
    return 1 if bft <= 3 else 2 if bft <= 5 else 3 if bft <= 7 else 4


class OutlookStrip(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.ol = None
        self.mode = "standard"
        self.setMinimumHeight(250)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)

    def sizeHint(self):
        return QSize(900, 270)

    def set_outlook(self, ol, mode=None):
        self.ol = ol
        if mode:
            self.mode = mode
        self.setToolTip(self._tooltip())
        self.update()

    def _tooltip(self):
        if not self.ol or self.ol.get("no_position"):
            return ""
        n = self.ol.get("nearest")
        return ("Prévisions DWD reçues en RTTY, lues à votre position (interpolation dans le temps et entre les "
                "points voisins)" + (f" ; point le plus proche : {n['place']} à {n['dist']:.0f} km." if n else "."))

    # ------------------------------------------------------------------ dessin
    def paintEvent(self, _e):
        th = THEME.get(self.mode, THEME["standard"])
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r = QRectF(self.rect()).adjusted(1, 1, -1, -1)
        p.setPen(QPen(QColor(th["line"]), 1))
        p.setBrush(QColor(th["card"]))
        p.drawRoundedRect(r, 8, 8)
        cells = (self.ol or {}).get("cells") or []
        if not cells or not any(c["cell"] for c in cells):
            p.setPen(QColor(th["muted"]))
            f = QFont(self.font())
            f.setPointSizeF(11)
            p.setFont(f)
            if (self.ol or {}).get("no_position"):  # 2.22.1
                text = ("📍 Où êtes-vous ? La position de la station n'est pas renseignée.\n"
                        "Réglages › Plan de réception : votre locator (ou latitude / longitude) et le rayon à couvrir.")
            else:
                text = ("Pas encore de prévision par points pour votre secteur.\n"
                        "Elle apparaît dès qu'un bulletin du DWD (DDK9, DDH7) est reçu en RTTY.")
            p.drawText(r.adjusted(20, 10, -20, -10), Qt.AlignCenter | Qt.TextWordWrap, text)
            p.end()
            return
        n = len(cells)
        pad = 10.0
        w = (r.width() - pad * (n + 1)) / n
        for i, c in enumerate(cells):
            x = r.left() + pad + i * (w + pad)
            self._paint_cell(p, QRectF(x, r.top() + pad, w, r.height() - 2 * pad), c, th)
        p.end()

    def _paint_cell(self, p, r, c, th):
        cell = c["cell"]
        f = QFont(self.font())
        # en-tête : échéance et heure
        f.setPointSizeF(max(9.0, r.height() * 0.055))
        f.setBold(True)
        p.setFont(f)
        p.setPen(QColor(th["accent"] if c["h"] == 0 else th["text"]))
        fit_text(p, QRectF(r.left(), r.top(), r.width(), r.height() * 0.1), "Maintenant" if c["h"] == 0 else f"+{c['h']} h",
                 Qt.AlignHCenter | Qt.AlignVCenter)
        f.setBold(False)
        f.setPointSizeF(max(8.0, r.height() * 0.042))
        p.setFont(f)
        p.setPen(QColor(th["muted"]))
        p.drawText(QRectF(r.left(), r.top() + r.height() * 0.1, r.width(), r.height() * 0.07),
                   Qt.AlignHCenter | Qt.AlignVCenter, f"{c['time']:%H} UTC")
        top = r.top() + r.height() * 0.19
        if cell is None:
            p.setPen(QColor(th["muted"]))
            p.drawText(QRectF(r.left(), top, r.width(), r.height() * 0.5), Qt.AlignCenter | Qt.TextWordWrap,
                       "pas de prévision\npour cette heure")
            return
        # flèche du vent (où il pousse) et direction en mots
        cx, cy, rad = r.center().x(), top + r.height() * 0.13, min(r.width(), r.height()) * 0.12
        p.setPen(QPen(QColor(th["line"]), 1))
        p.setBrush(Qt.NoBrush)
        p.drawEllipse(QPointF(cx, cy), rad, rad)
        if cell["deg"] is not None:
            self._arrow(p, cx, cy, rad * 0.95, (cell["deg"] + 180.0) % 360.0, QColor(th["text"]))
        else:
            p.setPen(QColor(th["muted"]))
            p.drawText(QRectF(cx - rad, cy - rad, 2 * rad, 2 * rad), Qt.AlignCenter, "var.")
        p.setPen(QColor(th["muted"]))
        fit_text(p, QRectF(r.left(), cy + rad + 2, r.width(), r.height() * 0.07), dir_words(cell["deg"]),
                 Qt.AlignHCenter | Qt.AlignVCenter)
        # force sur fond de couleur
        lvl = force_level(cell["bft_hi"])
        fy = cy + rad + 4 + r.height() * 0.08
        box = QRectF(r.left() + r.width() * 0.12, fy, r.width() * 0.76, r.height() * 0.15)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(FORCE_COLORS[lvl]))
        p.drawRoundedRect(box, 6, 6)
        f2 = QFont(self.font())
        f2.setBold(True)
        f2.setPointSizeF(max(11.0, box.height() * 0.42))
        p.setFont(f2)
        p.setPen(QColor("#0b1120"))
        lo, hi = cell["bft_lo"], cell["bft_hi"]
        fit_text(p, box, f"force {lo}" if lo == hi else f"force {lo}-{hi}", Qt.AlignCenter)
        # détails : rafales, mer, phénomènes, au large
        f.setPointSizeF(max(8.0, r.height() * 0.042))
        p.setFont(f)
        lines = []
        if cell.get("gust") and cell["gust"] > hi:
            lines.append(f"rafales {cell['gust']}")
        if cell.get("sea") is not None:
            lines.append(f"mer {_num(round(cell['sea'] * 2) / 2)} m")
        if cell.get("wx"):
            lines.append(", ".join(cell["wx"]))
        if cell.get("peak_bft") is not None and cell["peak_bft"] > hi:
            lines.append(f"jusqu'à {cell['peak_bft']} au large")
        p.setPen(QColor(th["text"]))
        p.drawText(QRectF(r.left() + 2, box.bottom() + 4, r.width() - 4, r.bottom() - box.bottom() - r.height() * 0.17),
                   Qt.AlignHCenter | Qt.AlignTop | Qt.TextWordWrap, "\n".join(lines))
        # fiabilité
        by = r.bottom() - r.height() * 0.13
        bar = QRectF(r.left() + 4, by, r.width() - 8, r.height() * 0.045)
        p.setPen(QPen(QColor(th["line"]), 1))
        p.setBrush(QColor(th["bg"]))
        p.drawRoundedRect(bar, 3, 3)
        fill = QRectF(bar.left(), bar.top(), bar.width() * max(0.02, c["conf"] / 100.0), bar.height())
        col = QColor(th["accent"])
        if c["conf_kind"] == "mesurée":
            p.setBrush(col)
        else:
            p.setBrush(QBrush(col, Qt.BDiagPattern))
        p.setPen(Qt.NoPen)
        p.drawRoundedRect(fill, 3, 3)
        p.setPen(QColor(th["muted"]))
        m = c.get("measured")
        g = grade(c["conf"])
        if c["conf_kind"] == "mesurée":
            txt = [f"fiabilité {g} · mesurée {m['pct']:.0f} % ({m['n']})", f"fiabilité {g} · {m['pct']:.0f} % ({m['n']})",
                   f"{g} · {m['pct']:.0f} % ({m['n']})"]
        else:
            txt = [f"fiabilité {g} · estimée", f"fiabilité {g}", g]
        # 2.33.3 — « fiabilité D · mesurée 33 % (12) » coupée des deux côtés dans une colonne étroite (20/12)
        fit_text(p, QRectF(r.left(), bar.bottom() + 2, r.width(), r.bottom() - bar.bottom() - 2), txt,
                 Qt.AlignHCenter | Qt.AlignTop)

    @staticmethod
    def _arrow(p, cx, cy, rad, to_deg, color):
        """Flèche du centre vers to_deg (0 = vers le haut, sens horaire)."""
        a = math.radians(to_deg)
        dx, dy = math.sin(a), -math.cos(a)
        tail = QPointF(cx - dx * rad * 0.75, cy - dy * rad * 0.75)
        tip = QPointF(cx + dx * rad * 0.8, cy + dy * rad * 0.8)
        p.setPen(QPen(color, max(2.0, rad * 0.12), Qt.SolidLine, Qt.RoundCap))
        p.drawLine(tail, tip)
        px, py = -dy, dx
        head = QPainterPath(tip)
        hb = QPointF(tip.x() - dx * rad * 0.4, tip.y() - dy * rad * 0.4)
        head.lineTo(QPointF(hb.x() + px * rad * 0.28, hb.y() + py * rad * 0.28))
        head.lineTo(QPointF(hb.x() - px * rad * 0.28, hb.y() - py * rad * 0.28))
        head.closeSubpath()
        p.setPen(Qt.NoPen)
        p.setBrush(color)
        p.drawPath(head)

"""Texte dessiné qui tient dans sa case (2.33.3).

Le 20/12, dans « Les 12 prochaines heures », la ligne « fiabilité D · mesurée 33 % (12) » dépassait de sa colonne
centrée et était coupée des deux côtés (« abilité D · mesurée 33 % (12 »). `fit_text` réduit d'abord un peu la
police, puis passe sur deux lignes si la case est assez haute, et à défaut abrège la fin par « … ».
"""

from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QFont, QFontMetrics, QFontMetricsF
from PySide6.QtWidgets import QLabel, QStyledItemDelegate

MIN_SCALE = 0.75  # la police n'est jamais réduite de plus d'un quart
MIN_PT = 7.0


def _fits(fm, text, width):
    return max((fm.horizontalAdvance(t) for t in text.split("\n")), default=0.0) <= width


def _shrunk(base, text, width, min_scale, min_pt):
    """Police réduite (d'au plus un quart) où `text` tient, ou None."""
    pt0 = base.pointSizeF() if base.pointSizeF() > 0 else 9.0
    floor = max(min_pt, pt0 * min_scale)
    f = QFont(base)
    pt = pt0
    while pt > floor:
        pt = max(floor, pt - 0.5)
        f.setPointSizeF(pt)
        if _fits(QFontMetricsF(f), text, width):
            return f
    return None


def fit_text(p, rect, text, flags=Qt.AlignCenter, min_scale=MIN_SCALE, min_pt=MIN_PT):
    """Dessine `text` dans `rect` sans le couper. `text` peut être une liste de formulations, de la plus complète à
    la plus courte : la première qui tient (police d'origine, puis un peu réduite) est retenue ; à défaut la plus
    complète sur deux lignes si la case est assez haute, sinon la plus courte abrégée par « … ».
    Rend le mode retenu : "plein", "réduit", "deux lignes", "abrégé"."""
    texts = [str(t) for t in text] if isinstance(text, (list, tuple)) else [str(text)]
    base = QFont(p.font())
    width = max(1.0, rect.width() - 2.0)

    def draw(font, t, fl):
        p.setFont(font)
        p.drawText(rect, fl, t)
        p.setFont(base)

    for t in texts:
        if _fits(QFontMetricsF(base), t, width):
            p.drawText(rect, flags, t)
            return "plein"
        f = _shrunk(base, t, width, min_scale, min_pt)
        if f is not None:
            draw(f, t, flags)
            return "réduit"
    pt0 = base.pointSizeF() if base.pointSizeF() > 0 else 9.0
    floor = max(min_pt, pt0 * min_scale)
    f = QFont(base)
    for size in (pt0, floor):  # deux lignes si la case le permet
        f.setPointSizeF(size)
        br = QFontMetricsF(f).boundingRect(rect, int(flags) | int(Qt.TextWordWrap), texts[0])
        if br.height() <= rect.height() + 1 and br.width() <= rect.width() + 1:
            draw(f, texts[0], flags | Qt.TextWordWrap)
            return "deux lignes"
    f.setPointSizeF(floor)
    fm = QFontMetricsF(f)
    draw(f, "\n".join(fm.elidedText(t, Qt.ElideRight, width) for t in texts[-1].split("\n")), flags)
    return "abrégé"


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


class RoomyDelegate(QStyledItemDelegate):
    """2.34.0 — largeur de cellule avec une marge. Sur un écran à 125 %, l'ajustement automatique des colonnes tombait
    quelques pixels trop court : « compl… », « 1388… », « Carte … » dans l'historique, les stations et les réceptions."""

    EXTRA = 16

    def sizeHint(self, option, index):
        size = super().sizeHint(option, index)
        size.setWidth(size.width() + self.EXTRA)
        return size


def roomy(table):
    """Pose le délégué sur un tableau et rend le tableau."""
    table.setItemDelegate(RoomyDelegate(table))
    return table

"""Téléscripteur en direct de la fenêtre principale (2.20.0).

Panneau du bas, en onglet à côté du journal : les lignes RTTY / NAVTEX (69 caractères) y tiennent en entier,
alors que l'ancien panneau de droite les coupait tous les 11 caractères. En tête : voyant d'état (décodage,
porteuse FSK, squelch fermé, veille cartes), émetteur, fréquence, protocole, caractères reçus et fiabilité,
puis trois commandes (fenêtre complète, archiver, effacer). Le texte est coloré comme on le lit à l'oreille sur
une machine : ZCZC / NNNN en ambre, avis de coup de vent et de tempête en rouge, porteuse d'attente RYRY et
appel CQ en grisé.
"""

import re

from PySide6.QtGui import QColor, QFont, QSyntaxHighlighter, QTextCharFormat, QTextCursor
from PySide6.QtWidgets import QHBoxLayout, QLabel, QPlainTextEdit, QPushButton, QSizePolicy, QVBoxLayout, QWidget

from wefax_station.qt.textfit import ElidedLabel

TELE_THEMES = {
    "standard": dict(bg="#0b1220", fg="#e2e8f0", frame="#1e293b", head="#0f172a", dim="#64748b", mark="#fbbf24",
                     alert="#f87171"),
    "radioamateur": dict(bg="#06120a", fg="#8ef5a6", frame="#1f3a26", head="#0f1112", dim="#3f6b4b", mark="#ffb238",
                         alert="#ff6a4e"),
}

ALERT_WORDS = (r"GALE", r"STORM", r"STURM\w*", r"STARKWIND\w*", r"WARNING\w*", r"WARNUNG\w*", r"HURRICANE",
               r"ORKAN\w*", r"TEMPETE", r"AVIS", r"SECURITE", r"MAYDAY", r"PAN ?PAN")


class TeleHighlighter(QSyntaxHighlighter):
    """ZCZC / NNNN, mots d'alerte, porteuse RYRY et appel CQ."""

    def __init__(self, doc, theme):
        super().__init__(doc)
        self.set_theme(theme)

    def set_theme(self, theme):
        def fmt(color, bold=False):
            f = QTextCharFormat()
            f.setForeground(QColor(color))
            if bold:
                f.setFontWeight(QFont.Bold)
            return f

        self.rules = [
            (re.compile(r"\b(?:RY){3,}R?\b|\bCQ(?: CQ)+(?: DE [A-Z0-9 ]+)?"), fmt(theme["dim"])),
            (re.compile(r"\bZCZC\b[^\n]*|\bNNNN\b"), fmt(theme["mark"], True)),
            (re.compile(r"\b(?:" + "|".join(ALERT_WORDS) + r")\b"), fmt(theme["alert"], True)),
        ]
        self.rehighlight()

    def highlightBlock(self, text):
        for rx, f in self.rules:
            for m in rx.finditer(text):
                self.setFormat(m.start(), m.end() - m.start(), f)


class TeleprinterPanel(QWidget):
    STATES = {  # clé : (couleur du voyant, libellé)
        "decode": ("#22c55e", "Décodage"),
        "fsk": ("#f59e0b", "Porteuse FSK — validation"),
        "squelch": ("#64748b", "Squelch fermé — en attente d'un signal"),
        "idle": ("#334155", "Veille cartes WEFAX"),
    }

    def __init__(self, parent=None):
        super().__init__(parent)
        self.theme = TELE_THEMES["standard"]
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        self.head = QWidget()
        self.head.setObjectName("telehead")
        hl = QHBoxLayout(self.head)
        hl.setContentsMargins(8, 3, 6, 3)
        hl.setSpacing(8)
        self.led = QLabel("●")
        self.lbl_state = QLabel("Veille cartes WEFAX")
        self.lbl_state.setStyleSheet("font-weight:bold;")
        self.lbl_station = QLabel("")
        self.lbl_info = ElidedLabel("")
        self.lbl_info.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        for w in (self.led, self.lbl_state, self.lbl_station):
            hl.addWidget(w)
        hl.addWidget(self.lbl_info, 1)
        self.btn_window = QPushButton("📄 Fenêtre complète")
        self.btn_window.setToolTip("Téléscripteur complet : choix de l'émetteur, lecture en français, bulletins reçus")
        self.btn_save = QPushButton("💾 Archiver")
        self.btn_save.setToolTip("Archiver tout de suite le texte reçu (sinon : automatiquement au NNNN)")
        self.btn_clear = QPushButton("🧹 Effacer")
        self.btn_clear.setToolTip("Effacer le texte en direct (rien n'est perdu dans les archives)")
        for b in (self.btn_window, self.btn_save, self.btn_clear):
            b.setObjectName("chip")
            hl.addWidget(b)
        lay.addWidget(self.head)
        self.text = QPlainTextEdit()
        self.text.setReadOnly(True)
        self.text.setMaximumBlockCount(3000)
        self.text.setLineWrapMode(QPlainTextEdit.WidgetWidth)
        mono = QFont("Consolas")
        mono.setStyleHint(QFont.Monospace)
        mono.setPointSize(10)
        self.text.setFont(mono)
        self.text.setPlaceholderText("Le texte des bulletins RTTY / NAVTEX s'affiche ici pendant leur réception.")
        lay.addWidget(self.text, 1)
        self.highlighter = TeleHighlighter(self.text.document(), self.theme)
        self.set_theme("standard")
        self.set_status("idle", "", "")

    def set_theme(self, mode):
        self.theme = th = TELE_THEMES.get(mode, TELE_THEMES["standard"])
        self.head.setStyleSheet(f"QWidget#telehead {{ background:{th['head']}; border-bottom:1px solid {th['frame']}; }}")
        self.text.setStyleSheet(f"QPlainTextEdit {{ background:{th['bg']}; color:{th['fg']}; border:0; padding:4px; }}")
        self.highlighter.set_theme(th)

    def set_status(self, state, station, info):
        color, label = self.STATES.get(state, self.STATES["idle"])
        self.led.setStyleSheet(f"color:{color}; font-size:13pt;")
        self.lbl_state.setText(label)
        self.lbl_state.setStyleSheet(f"font-weight:bold; color:{color if state != 'idle' else self.theme['dim']};")
        self.lbl_station.setText(station)
        self.lbl_info.setText(info)
        self.lbl_info.setToolTip(info)

    def append(self, text):
        bar = self.text.verticalScrollBar()
        at_end = bar.value() >= bar.maximum() - 4
        self.text.moveCursor(QTextCursor.End)
        self.text.insertPlainText(str(text).replace("\r", ""))
        if at_end:
            self.text.ensureCursorVisible()

    def toPlainText(self):  # compatibilité : l'ancien panneau était un QPlainTextEdit
        return self.text.toPlainText()

    def clear(self):
        self.text.clear()

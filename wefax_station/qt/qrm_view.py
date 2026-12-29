"""Fenêtre « Parasite du secteur en direct » : trouver l'appareil coupable en débranchant (2.46.0).

En haut, la hauteur du parasite et sa courbe. En dessous, un appareil à la fois : « débranché », puis « rebranché », et le verdict.
Aucun calcul ici : radio/qrm_hunt.py et app/install_watch.py."""

import html
import time

from PySide6.QtCore import QPointF, QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QFont, QPainter, QPen, QPolygonF
from PySide6.QtWidgets import QCheckBox, QComboBox, QDialog, QHBoxLayout, QLabel, QTextBrowser, QVBoxLayout, QWidget

from wefax_station.qt.dialogs import button, note
from wefax_station.radio import qrm_hunt as qh

E = html.escape
DEVICES = ("Box Internet", "Chargeur du PC (sur batterie)", "Chargeur de téléphone", "Téléviseur", "Éclairage LED", "Variateur",
           "Écran", "Imprimante 3D", "Climatisation ou pompe à chaleur", "VMC", "Borne de recharge du véhicule", "Réfrigérateur")
CODES = {"coupable": "#ef4444", "suspect": "#f59e0b", "innocent": "#22c55e", "retour": "#94a3b8", "mesure": "#94a3b8",
         "court": "#94a3b8", "hasard": "#a78bfa", "rien": "#94a3b8"}


def _db(v):
    return "—" if v is None else f"{v:.1f} dB".replace(".", ",")


class Curve(QWidget):
    """Cinq dernières minutes ; les moments débranchés sont en bleu."""

    SPAN = 300.0
    TOP = 15.0

    def __init__(self, hunt):
        super().__init__()
        self.hunt, self.now = hunt, 0.0
        self.setMinimumHeight(170)

    def paintEvent(self, _event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.fillRect(self.rect(), QColor("#0b1120"))
        font = QFont(self.font())
        font.setPointSizeF(8.5)
        p.setFont(font)
        left, top, w, h = 46.0, 10.0, self.width() - 56.0, self.height() - 34.0

        def x(t):
            return left + w * (1.0 - (self.now - t) / self.SPAN)

        def y(v):
            return top + h * (1.0 - min(v, self.TOP) / self.TOP)

        for tr in self.hunt.trials:
            a, b = max(x(tr["coupe"]), left), min(x(tr["remis"]) if tr["remis"] is not None else left + w, left + w)
            if b > a:
                p.fillRect(QRectF(a, top, b - a, h), QColor(56, 189, 248, 50))
                p.setPen(QColor("#7dd3fc"))
                p.drawText(QRectF(a + 3, top + 1, max(b - a - 3, 90), 14), Qt.AlignLeft, tr["nom"])
        for v in (0, 5, 10, 15):
            p.setPen(QPen(QColor("#1e293b"), 1))
            p.drawLine(QPointF(left, y(v)), QPointF(left + w, y(v)))
            p.setPen(QColor("#94a3b8"))
            p.drawText(QRectF(0, y(v) - 8, left - 6, 16), Qt.AlignRight | Qt.AlignVCenter, f"{v} dB")
        for m in range(6):
            p.drawText(QRectF(x(self.now - 60 * m) - (72 if m == 0 else 40), top + h + 4, 80, 16),
                       Qt.AlignRight if m == 0 else Qt.AlignHCenter, "maintenant" if m == 0 else f"−{m} min")
        pts = [(t, v, ok) for t, v, ok in self.hunt.points if t >= self.now - self.SPAN]
        if pts:
            p.setPen(QPen(QColor("#fbbf24"), 2))
            p.drawPolyline(QPolygonF([QPointF(x(t), y(v)) for t, v, _ok in pts]))
            for t, v, ok in pts:
                p.setPen(Qt.NoPen)
                p.setBrush(QColor("#fbbf24" if ok else "#475569"))
                p.drawEllipse(QPointF(x(t), y(v)), 3, 3)
        p.end()


class QrmDialog(QDialog):
    HOLD_MAX_S = 1800.0

    def __init__(self, station, parent=None):
        super().__init__(parent)
        self.station, self.hunt = station, qh.QrmHunt()
        self._last_add, self._opened, self._told = -1e9, time.monotonic(), set()
        self.setWindowTitle("Parasite du secteur en direct")
        self.resize(820, 640)
        lay = QVBoxLayout(self)
        self.level = QLabel("…")
        self.level.setStyleSheet("font-size:20pt; font-weight:bold")
        lay.addWidget(self.level)
        self.detail = QLabel("")
        self.detail.setWordWrap(True)
        lay.addWidget(self.detail)
        self.curve = Curve(self.hunt)
        lay.addWidget(self.curve)
        row = QHBoxLayout()
        row.addWidget(QLabel("Appareil :"))
        self.name = QComboBox()
        self.name.setEditable(True)
        self.name.addItems(DEVICES)
        self.name.setCurrentIndex(-1)
        self.name.lineEdit().setPlaceholderText("lequel allez-vous débrancher ?")
        row.addWidget(self.name, 1)
        self.b_off = button("1. Je viens de le débrancher", self.unplug, "#0e7490")
        self.b_on = button("2. Je viens de le rebrancher", self.replug)
        row.addWidget(self.b_off)
        row.addWidget(self.b_on)
        lay.addLayout(row)
        self.step = QLabel("")
        self.step.setWordWrap(True)
        self.step.setStyleSheet("font-size:11pt")
        lay.addWidget(self.step)
        self.table = QTextBrowser()
        lay.addWidget(self.table, 1)
        self.hold = QCheckBox("Garder le poste sur cette fréquence pendant l'essai (une carte qui y commence est quand même reçue)")
        self.hold.setChecked(True)
        lay.addWidget(self.hold)
        lay.addWidget(note("Un seul appareil à la fois, 30 secondes à chaque étape. Débranchez à la prise : beaucoup d'appareils parasitent même "
                           "éteints. Ne débranchez pas un appareil médical, ni le poste, ni ce PC s'il n'a pas de batterie."))
        foot = QHBoxLayout()
        foot.addStretch(1)
        foot.addWidget(button("Aide", lambda: parent.open_help("parasite_direct") if parent is not None else None))
        self.b_close = button("Fermer", self.close)
        foot.addWidget(self.b_close)
        lay.addLayout(foot)
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.tick)
        self.timer.start(1500)
        self.tick()

    # ------------------------------------------------------------------ actions
    def unplug(self):
        self.hunt.unplug(time.monotonic(), self.name.currentText())
        self.tick()

    def replug(self):
        self.hunt.replug(time.monotonic())
        self.tick()

    def tick(self, now=None, reading=None):
        now = time.monotonic() if now is None else now
        if self.hold.isChecked() and now - self._opened > self.HOLD_MAX_S:
            self.hold.setChecked(False)
            self.station.log_event("🔌 Chasse au parasite : 30 min écoulées, le poste reprend ses changements de fréquence.")
        self.station.qrm_hold_until = now + 20.0 if self.hold.isChecked() else 0.0
        r = self.station.qrm_reading() if reading is None else reading
        self.curve.now = now
        if r["db"] is None:
            self.level.setText("Pas de mesure")
            self.level.setStyleSheet("font-size:20pt; font-weight:bold; color:#94a3b8")
            self.detail.setText(r["why"])
        else:
            word, color = qh.level_word(r["db"])
            self.level.setText(f"Parasite du secteur {word} : {_db(r['db'])}")
            self.level.setStyleSheet(f"font-size:20pt; font-weight:bold; color:{color}")
            self.detail.setText(f"{r['khz']:.1f} kHz · {_db(r['db'])} au-dessus du bruit calme · sans lui, environ {_db(r['gain_db'])} de "
                                "S/N en plus. Seul le bruit rythmé par le secteur est mesuré ici ; le bruit de fond total "
                                f"se lit au S-mètre ({getattr(self.station.radio, 's_meter_label', '') or '—'})." + (f" ⚠ {r['why']}" if r["why"] else ""))
            if now - self._last_add >= qh.WINDOW_S:
                self._last_add = now
                self.hunt.add(now, r["db"], r["usable"])
        self._show(now)
        self.curve.update()

    def _show(self, now):
        h, open_ = self.hunt, self.hunt.open_trial
        ready = h.usable_count(now)
        results = [h.result(i, now) for i in range(len(h.trials))]
        waiting_back = bool(results) and results[-1]["code"] == "retour"
        self.b_off.setEnabled(open_ is None and ready >= qh.NEED and not waiting_back)
        self.b_on.setEnabled(open_ is not None)
        if results and (open_ is not None or waiting_back or ready < qh.NEED):
            self.step.setText(f"<b>{E(results[-1]['nom'])}</b> : {E(results[-1]['texte'])}")
        elif ready < qh.NEED:
            self.step.setText(f"Mesure de départ, ne touchez à rien ({ready}/{qh.NEED}).")
        else:
            self.step.setText("Prêt : débranchez un appareil, puis cliquez sur « 1 ».")
        rows = "".join(
            f"<tr><td>{E(r['nom'])}</td><td>{_db(r['avant'])}</td><td>{_db(r['coupe'])}</td><td>{_db(r['apres'])}</td>"
            f"<td style='color:{CODES[r['code']]}'>{E(r['texte'])}</td></tr>" for r in reversed(results))
        self.table.setHtml("<table cellpadding='5' width='100%'><tr style='color:#94a3b8'><td><b>Appareil</b></td><td><b>Branché</b></td>"
                           "<td><b>Débranché</b></td><td><b>Rebranché</b></td><td><b>Verdict</b></td></tr>" + rows + "</table>"
                           if rows else "<p style='color:#94a3b8'>Les appareils essayés s'afficheront ici.</p>")
        for i, r in enumerate(results):
            if (i, r["code"]) not in self._told and r["code"] in ("coupable", "innocent", "hasard"):
                self._told.add((i, r["code"]))
                self.station.log_event(f"🔌 Chasse au parasite, {r['nom']} : branché {_db(r['avant'])}, débranché {_db(r['coupe'])}, rebranché "
                                       f"{_db(r['apres'])}. {r['texte']}")

    def pause(self):
        """2.48.0 — onglet quitté : le poste est rendu à l'automatisme, les essais déjà faits restent."""
        self.timer.stop()
        self.station.qrm_hold_until = 0.0

    def resume(self):
        self._opened = time.monotonic()
        self.timer.start(1500)
        self.tick()

    def closeEvent(self, event):
        self.pause()
        super().closeEvent(event)

"""Fenêtre « Prévision de propagation » (2.26.0) : conditions, courbes des 24 h et plan des fréquences.

Pour la famille choisie (DWD, Northwood, Athènes, RTTY DWD) : MUF (fréquence maximale utilisable) et FOT
(fréquence optimale) du trajet émetteur → opérateur, LUF « pratique » (absorption > 10 dB en dessous),
fréquences des stations en traits horizontaux, épaissis là où la station est la meilleure prévue, heures de
début des cartes du programme. Rien n'est réglé sur le poste depuis cette fenêtre.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from PySide6.QtCore import QPointF, QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QFont, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QComboBox, QDialog, QHBoxLayout, QLabel, QSizePolicy, QTextBrowser, QVBoxLayout, QWidget

from wefax_station.qt.textfit import fit_text

COLORS = ["#38bdf8", "#f472b6", "#a3e635", "#fbbf24", "#c084fc", "#2dd4bf"]


class PropagationChart(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.data = None
        self.stations = []
        self.chart_times = []
        self.now = None  # 2.33.0 — repère « maintenant » (les courbes commencent 3 h avant)
        self.tuned_id = None
        self.setMinimumHeight(300)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)

    def set_data(self, data, stations, chart_times=(), now=None, tuned_id=None):
        self.data, self.stations, self.chart_times = data, list(stations), list(chart_times)
        self.now, self.tuned_id = now, tuned_id
        self.update()

    @staticmethod
    def _at(times, values, t):
        """Valeur interpolée à l'instant t."""
        for (ta, va), (tb, vb) in zip(zip(times, values), zip(times[1:], values[1:])):
            if ta <= t <= tb:
                k = (t - ta).total_seconds() / max(1.0, (tb - ta).total_seconds())
                return va + (vb - va) * k
        return values[0] if t < times[0] else values[-1]

    def paintEvent(self, _ev):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.fillRect(self.rect(), QColor("#0b1426"))
        d = self.data
        if not d or not d.get("times"):
            p.setPen(QColor("#94a3b8"))
            p.drawText(self.rect(), Qt.AlignCenter, "Prévision indisponible : position de la station inconnue (Réglages › Plan de réception, "
                             "ou locator dans Winlink Express).")
            return
        left, right, top, bottom = 52, 112, 14, 34
        w, h = self.width() - left - right, self.height() - top - bottom
        times = d["times"]
        t0, t1 = times[0], times[-1]
        span = (t1 - t0).total_seconds() or 1.0
        fmax = max(max(d["muf"]) * 1.12, max(s["freq"] for s in self.stations) / 1000.0 * 1.15, 5.0)

        def X(t):
            return left + w * (t - t0).total_seconds() / span

        def Y(f):
            return top + h * (1.0 - f / fmax)

        small = QFont(self.font())
        small.setPointSizeF(max(7.0, small.pointSizeF() - 1.5))
        p.setFont(small)
        # grille
        p.setPen(QPen(QColor("#1e293b"), 1))
        step = 2 if fmax <= 12 else (4 if fmax <= 24 else 5)
        f = 0
        while f <= fmax:
            p.drawLine(QPointF(left, Y(f)), QPointF(left + w, Y(f)))
            p.setPen(QColor("#64748b"))
            p.drawText(QRectF(0, Y(f) - 8, left - 6, 16), Qt.AlignRight | Qt.AlignVCenter, f"{f} MHz")
            p.setPen(QPen(QColor("#1e293b"), 1))
            f += step
        tt = t0.replace(minute=0, second=0, microsecond=0) + timedelta(hours=1)
        while tt <= t1:
            if tt.hour % 3 == 0:
                p.setPen(QPen(QColor("#1e293b"), 1))
                p.drawLine(QPointF(X(tt), top), QPointF(X(tt), top + h))
                p.setPen(QColor("#64748b"))
                p.drawText(QRectF(X(tt) - 24, top + h + 4, 48, 16), Qt.AlignCenter, f"{tt:%H}h")
            tt += timedelta(hours=1)
        # zone absorbée (sous la LUF) et zone fermée (au-dessus de la MUF)
        top_path = QPainterPath(QPointF(X(times[0]), top))
        for t, m in zip(times, d["muf"]):
            top_path.lineTo(QPointF(X(t), Y(min(m, fmax))))
        top_path.lineTo(QPointF(X(times[-1]), top))
        top_path.closeSubpath()
        p.fillPath(top_path, QColor(127, 29, 29, 70))
        low = QPainterPath(QPointF(X(times[0]), top + h))
        for t, l in zip(times, d["luf"]):
            low.lineTo(QPointF(X(t), Y(min(l, fmax))))
        low.lineTo(QPointF(X(times[-1]), top + h))
        low.closeSubpath()
        p.fillPath(low, QColor(120, 53, 15, 80))
        # MUF, FOT
        for key, color, style in (("muf", "#f59e0b", Qt.SolidLine), ("fot", "#fde68a", Qt.DashLine)):
            p.setPen(QPen(QColor(color), 2, style))
            pts = [QPointF(X(t), Y(min(v, fmax))) for t, v in zip(times, d[key])]
            for a, b in zip(pts, pts[1:]):
                p.drawLine(a, b)
        # stations : trait fin partout, épais là où la station est la meilleure prévue
        best = []
        for k in range(len(times)):
            best.append(max(self.stations, key=lambda s: d["scores"][s["id"]][k])["id"])
        for i, st in enumerate(self.stations):
            col = QColor(COLORS[i % len(COLORS)])
            y = Y(st["freq"] / 1000.0)
            p.setPen(QPen(col, 1, Qt.DotLine))
            p.drawLine(QPointF(left, y), QPointF(left + w, y))
            p.setPen(QPen(col, 5, Qt.SolidLine, Qt.FlatCap))
            for k in range(len(times) - 1):
                if best[k] == st["id"]:
                    p.drawLine(QPointF(X(times[k]), y), QPointF(X(times[k + 1]), y))
            p.setPen(col)
            p.drawText(QRectF(left + w + 6, y - 8, right - 8, 16), Qt.AlignLeft | Qt.AlignVCenter,
                       f"{st['id']} {st['freq'] / 1000:.2f}")
        # cartes du programme
        p.setPen(QPen(QColor("#e2e8f0"), 1))
        for t in self.chart_times:
            if t0 <= t <= t1:
                p.drawLine(QPointF(X(t), top + h), QPointF(X(t), top + h - 7))
        # maintenant (2.33.0 — demande de F4NMK du 20/12 : voir d'un coup d'œil les conditions du moment)
        now = self.now if (self.now is not None and t0 <= self.now <= t1) else t0
        xn = X(now)
        past = QRectF(left, top, max(0.0, xn - left), h)
        p.fillRect(past, QColor(15, 23, 42, 120))  # passé grisé
        p.setPen(QPen(QColor("#22d3ee"), 2, Qt.SolidLine))
        p.drawLine(QPointF(xn, top), QPointF(xn, top + h))
        muf_n, fot_n = self._at(times, d["muf"], now), self._at(times, d["fot"], now)
        for v, col in ((muf_n, "#f59e0b"), (fot_n, "#fde68a")):
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(col))
            p.drawEllipse(QPointF(xn, Y(min(v, fmax))), 4.5, 4.5)
        p.setBrush(Qt.NoBrush)
        best_now = max(self.stations, key=lambda s: self._at(times, d["scores"][s["id"]], now))
        for st in self.stations:  # station écoutée : anneau sur sa fréquence
            if st["id"] == self.tuned_id:
                p.setPen(QPen(QColor("#22d3ee"), 2))
                p.drawEllipse(QPointF(xn, Y(st["freq"] / 1000.0)), 7, 7)
        bold = QFont(small)
        bold.setBold(True)
        p.setFont(bold)
        label = (f"maintenant {now:%H:%M} UTC · MUF {muf_n:.1f} · FOT {fot_n:.1f} MHz · conseillée {best_now['id']}"
                 + (f" · écoutée {self.tuned_id}" if self.tuned_id else ""))
        fm = p.fontMetrics()
        lw = min(w, fm.horizontalAdvance(label) + 12)  # 2.33.3 — jamais plus large que le graphique
        lx = min(max(left, xn - lw / 2), left + w - lw)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(8, 47, 73, 230))
        p.drawRoundedRect(QRectF(lx, top + 2, lw, 18), 4, 4)
        p.setBrush(Qt.NoBrush)
        p.setPen(QColor("#a5f3fc"))
        short = f"{now:%H:%M} UTC · MUF {muf_n:.1f} · FOT {fot_n:.1f} · {best_now['id']}"
        fit_text(p, QRectF(lx, top + 2, lw, 18), [label, short], Qt.AlignCenter)
        p.setFont(small)
        p.setPen(QColor("#94a3b8"))
        fit_text(p, QRectF(left, self.height() - 16, w, 14),
                 "— MUF   - - FOT   rouge : fermée   brun : absorbée   épais : conseillée   ▮ cartes   (UTC)", Qt.AlignLeft)
        p.end()


class PropagationDialog(QDialog):
    def __init__(self, station, parent=None):
        super().__init__(parent)
        self.station = station
        self.setWindowTitle("Prévision de propagation — fréquences conseillées pour les 24 h")
        self.resize(1100, 720)
        lay = QVBoxLayout(self)
        row = QHBoxLayout()
        row.addWidget(QLabel("Émetteur :"))
        self.combo = QComboBox()
        self.families = station.propagation_families()
        names = {"DWD": "DWD Pinneberg (cartes)", "GYA": "Northwood (cartes)", "ATH": "Athènes (cartes)",
                 "RTTY DWD": "DWD Pinneberg (RTTY)"}
        for k in self.families:
            self.combo.addItem(names.get(k, k), k)
        self.combo.currentIndexChanged.connect(self.refresh)
        row.addWidget(self.combo)
        row.addStretch(1)
        lay.addLayout(row)
        self.chart = PropagationChart()
        lay.addWidget(self.chart, 3)
        self.text = QTextBrowser()
        self.text.setMinimumHeight(170)
        lay.addWidget(self.text, 1)
        cur = station.hybrid_arbiter.upcoming_wefax_family() if getattr(station, "hybrid_arbiter", None) else "DWD"
        i = self.combo.findData(cur)
        if i >= 0:
            self.combo.setCurrentIndex(i)
        self.refresh()
        self._timer = QTimer(self)
        self._timer.timeout.connect(self.refresh)
        self._timer.start(60 * 1000)  # 2.33.0 — le repère avance chaque minute

    def refresh(self):
        fam = self.combo.currentData()
        stations = self.families.get(fam, [])
        adv = self.station.propagation_advisor()
        now = datetime.now(timezone.utc)
        # 2.33.0 — courbes depuis 3 h avant : le repère « maintenant » n'est plus collé au bord gauche
        data = adv.curves(stations, now - timedelta(hours=3), hours=27, step_min=15, now=now) if stations else None
        charts = []
        try:
            from wefax_station.core.schedules import upcoming_charts

            slots = (getattr(self.station, "schedule_data", None) or {}).get(fam, [])
            charts = [t for t, _c, _d in upcoming_charts(slots, now, horizon_min=24 * 60, n=80)] if slots else []
        except Exception:
            charts = []
        tuned = None
        try:
            f = float(self.station.radio.actual_freq_khz)
            tuned = next((s["id"] for s in stations if abs(s["freq"] - f) < 0.8), None)
        except Exception:
            tuned = None
        self.chart.set_data(data, stations, charts, now=now, tuned_id=tuned)
        html = ["<p>" + "<br>".join(adv.summary({fam: stations}, now)) + "</p>"]
        segs = adv.plan(stations, now, hours=24) if stations else []
        if segs:
            html.append("<table cellspacing=6><tr><th align=left>De (UTC)</th><th align=left>À</th>"
                        "<th align=left>Fréquence conseillée</th><th align=left>Prévision au début</th></tr>")
            for a, b, sid, fc in segs:
                html.append(f"<tr><td>{a:%d/%m %H:%M}</td><td>{b:%H:%M}</td><td><b>{sid}</b></td>"
                            f"<td>{fc['verdict']} · MUF {fc['muf']:.1f} MHz · absorption {fc['absorption_db']:.0f} dB</td></tr>")
            html.append("</table>")
        try:
            from wefax_station.propagation.advisor import scorecard

            root = getattr(getattr(self.station, "hybrid_arbiter", None), "workspace", None)
            sc = scorecard(root.root_dir / "configuration" / "propagation_bilan.json") if root is not None else ""
            from wefax_station.propagation.advisor import current

            cal = getattr(current(), "calibration", None)
            if cal is not None and cal.summary():
                sc = (sc + " " if sc else "") + cal.summary()
        except Exception:
            sc = ""
        if sc:
            html.append(f"<p>{sc}</p>")
        html.append("<p style='color:#94a3b8'>Prévision : modèle de la couche F2 (heure, saison, position, cycle "
                    "solaire), corrigé par les ionosondes européennes et l'indice Kp quand Internet est disponible. "
                    "Les mesures réelles (scan, veille, spectre) et l'historique de vos cartes restent prioritaires "
                    "pour le choix automatique ; la prévision départage quand elles manquent.</p>")
        self.text.setHtml("".join(html))

"""Onglet « Chez vous » du bulletin météo : questions simples et prévision locale 0-12 h (2.38.0).

À gauche, ce que l'opérateur peut dire sans matériel, les questions les plus utiles d'abord (le moteur les classe) ;
à droite, la prévision, refaite à chaque réponse. L'ordre des questions ne bouge pas pendant la saisie : il est revu à
l'ouverture et au bouton « Actualiser ». Aucun calcul ici : tout vient de app/local_ai.py et weather/local_forecast.py.
"""

import html
from datetime import timedelta

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QComboBox, QFrame, QHBoxLayout, QLabel, QLineEdit, QProgressBar, QPushButton, QScrollArea, QSizePolicy, QSplitter,
    QTextBrowser, QVBoxLayout, QWidget,
)

from wefax_station.qt.dialogs import button, note
from wefax_station.weather import local_forecast as lf

TOP = 5  # questions montrées d'emblée
ASK = "— répondre —"
LEVEL = {1: ("#22c55e", "Pas de danger particulier"), 2: ("#eab308", "Prudence"), 3: ("#f97316", "Danger possible"),
         4: ("#ef4444", "Danger")}
SKY_ICON = ("☀️", "⛅", "☁️")


class Choice(QComboBox):
    """Liste sans changement à la molette : la page défile, la réponse ne change pas par accident."""

    def __init__(self, items, parent=None):
        super().__init__(parent)
        self.addItems(list(items))
        self.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.setMinimumContentsLength(6)
        self.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
        self.currentTextChanged.connect(self.setToolTip)

    def showPopup(self):  # la liste ouverte montre les réponses en entier, même si la case est étroite
        fm = self.view().fontMetrics()
        self.view().setMinimumWidth(max(fm.horizontalAdvance(self.itemText(i)) for i in range(self.count())) + 44)
        super().showPopup()

    def wheelEvent(self, e):
        e.ignore()


class QuestionCard(QFrame):
    """Une question : titre, aide, réponse. Appelle done(clé, valeur) ou forget(clé)."""

    def __init__(self, panel, key):
        super().__init__(panel)
        self.panel, self.key = panel, key
        _k, title, hint, _g, _e, choices = lf.Q_BY_KEY[key]
        self.setObjectName("question")
        self.setStyleSheet("QFrame#question { background:#111a2e; border:1px solid #22304a; border-radius:8px; }")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(12, 8, 12, 10)
        lay.setSpacing(5)
        t = QLabel(title)
        t.setWordWrap(True)
        t.setStyleSheet("font-weight:bold; font-size:10.5pt;")
        lay.addWidget(t)
        if hint:
            lay.addWidget(note(hint))
        self.boxes, self.edits = [], []
        row = QHBoxLayout()
        if key == "vent":
            self.boxes = [Choice((ASK, lf.UNKNOWN) + lf.BFT_CHOICES), Choice(lf.DIR_CHOICES)]
            self.boxes[1].setToolTip("D'où vient le vent")
        elif key == "gradient":
            self.boxes = [Choice((ASK, lf.UNKNOWN, "Pas de dépression visible") + tuple(f"Côté {d}" for d in lf.DIR_CHOICES[1:])),
                          Choice(tuple(t_ for t_, _v in lf.ISOBARS))]
            self.boxes[1].setCurrentIndex(1)
            self.boxes[1].setToolTip("Isobares traversées sur 500 km vers la dépression")
        elif choices:
            self.boxes = [Choice((ASK, lf.UNKNOWN) + tuple(choices))]
        else:
            e = QLineEdit()
            e.setMaximumWidth(110)
            unit = {"temperature": "°C", "humidite": "%"}.get(key, "hPa")
            e.setPlaceholderText({"temperature": "ex. 12", "humidite": "ex. 70"}.get(key, "ex. 1015"))
            e.returnPressed.connect(self.send)
            self.edits.append(e)
            row.addWidget(e)
            row.addWidget(QLabel(unit))
            if key == "pression":
                self.boxes = [Choice(("niveau de la mer (carte)", "brute (téléphone)"))]
                self.boxes[0].setToolTip("Une carte, un bulletin ou un baromètre réglé donnent la pression au niveau de la mer. "
                                         "Un téléphone donne la pression brute : l'altitude permet de la convertir.")
                self.boxes[0].activated.connect(lambda _i: self._alt_visible())
            elif key == "pression_24h":
                self.boxes = [Choice(tuple(f"carte à +{h} h" for h in (18, 24, 30, 36)))]
                self.boxes[0].setCurrentIndex(1)
        for i, b in enumerate(self.boxes):
            row.addWidget(b, 3 if i == 0 else 2)
        if self.edits and not self.boxes:
            row.addStretch(1)
        if not self.edits:
            for b in self.boxes:
                b.activated.connect(lambda _i: self.send())
        else:
            ok = button("OK", self.send)
            ok.setFixedWidth(52)
            row.addWidget(ok)
        lay.addLayout(row)
        if key == "pression":
            self.alt_row = QWidget()
            self.alt_row.setStyleSheet("background:transparent;")
            r2 = QHBoxLayout(self.alt_row)
            r2.setContentsMargins(0, 0, 0, 0)
            r2.addWidget(QLabel("Votre altitude"))
            alt = QLineEdit()
            alt.setMaximumWidth(90)
            alt.setPlaceholderText("ex. 80")
            m = panel.station.local_memory().d.get("altitude_m")
            if m is not None:
                alt.setText(f"{m:.0f}")
            self.edits.append(alt)
            r2.addWidget(alt)
            r2.addWidget(QLabel("m (pour la conversion)"), 1)
            lay.addWidget(self.alt_row)
            self._alt_visible()
        if key in ("pression", "gradient", "pression_24h"):
            lay.addWidget(button("🗺️ Ouvrir la dernière carte reçue", panel.open_chart), 0, Qt.AlignLeft)
        self.state = QLabel("")
        self.state.setStyleSheet("color:#4ade80; font-size:9pt;")
        self.state.hide()
        lay.addWidget(self.state)
        self.error = QLabel("")
        self.error.setStyleSheet("color:#fca5a5; font-size:9pt;")
        self.error.setWordWrap(True)
        self.error.hide()
        lay.addWidget(self.error)

    def _alt_visible(self):
        self.alt_row.setVisible(self.boxes[0].currentIndex() == 1)

    def fail(self, text):
        self.error.setText(text)
        self.error.setVisible(bool(text))

    def _number(self, edit):
        return float(edit.text().strip().replace(",", ".").replace("−", "-"))

    def value(self):
        """Valeur de la réponse, None si « je ne sais pas » ; LookupError si rien n'est encore choisi, ValueError si fausse."""
        k = self.key
        if self.edits:
            if not self.edits[0].text().strip():
                return None
            v = self._number(self.edits[0])
            if k == "pression" and self.boxes[0].currentIndex() == 1:
                if not self.edits[1].text().strip():
                    raise ValueError("indiquez votre altitude en mètres")
                alt = self._number(self.edits[1])
                self.panel.station.local_set_altitude(alt)
                v = lf.sea_level(v, alt, (self.panel.fc or {}).get("inputs", {}).get("temperature"))
            if k == "pression_24h":
                now_p = (self.panel.fc or {}).get("inputs", {}).get("pression")
                if now_p is None:
                    raise ValueError("indiquez d'abord la pression actuelle")
                if not 940 <= v <= 1060:
                    raise ValueError("pression attendue entre 940 et 1060 hPa")
                v = (v - now_p) * 24.0 / (18, 24, 30, 36)[self.boxes[0].currentIndex()]
            return v
        i = self.boxes[0].currentIndex()
        if i == 0:
            raise LookupError
        if i == 1:
            return None
        i -= 2
        if k == "vent":
            d = self.boxes[1].currentIndex()
            return (i, None if d == 0 else 45.0 * (d - 1))
        if k == "gradient":
            return (0.0, 0.0) if i == 0 else (45.0 * (i - 1), lf.ISOBARS[self.boxes[1].currentIndex()][1])
        if k == "tendance":
            return lf.TEND_CHOICES[i][1]
        return i

    def send(self):
        try:
            v = self.value()
            self.fail("")
            if v is None:
                self.panel.forget(self.key)
            else:
                self.panel.answer(self.key, v)
        except LookupError:
            return
        except ValueError as exc:
            msg = str(exc)
            self.fail("Nombre attendu, par exemple 1015 ou 12,5." if "could not convert" in msg else msg[:1].upper() + msg[1:] + ".")

    def show_state(self, src):
        """src : (texte, âge en heures) si l'information est connue, sinon None."""
        self.state.setVisible(src is not None)
        if src is None:
            return
        text, age = src
        when = "à l'instant" if age < 0.05 else f"il y a {round(age * 60)} min" if age < 1.5 else f"il y a {age:.0f} h"
        self.state.setText(f"✓ Connu : {text}, {when}")


class LocalForecastPanel(QWidget):
    def __init__(self, station, parent=None):
        super().__init__(parent)
        self.station = station
        self.fc = None
        self.cards = {}
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 6, 0, 0)
        split = QSplitter(Qt.Horizontal)
        left = QWidget()
        ll = QVBoxLayout(left)
        ll.setContentsMargins(0, 0, 0, 0)
        t = QLabel("Ce que vous voyez dehors")
        t.setStyleSheet("font-weight:bold; font-size:12pt;")
        ll.addWidget(t)
        ll.addWidget(note("Les questions les plus utiles en ce moment sont en haut. Répondez à ce que vous pouvez : chaque "
                          "réponse affine la prévision, aucune n'est obligatoire."))
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.scroll.setFrameShape(QFrame.NoFrame)
        ll.addWidget(self.scroll, 1)
        split.addWidget(left)
        right = QWidget()
        rl = QVBoxLayout(right)
        rl.setContentsMargins(8, 0, 0, 0)
        head = QHBoxLayout()
        self.l_head = QLabel("")
        self.l_head.setWordWrap(True)
        self.l_head.setStyleSheet("font-weight:bold; font-size:12pt;")
        head.addWidget(self.l_head, 1)
        b = button("⟳ Actualiser", self.refresh)
        b.setToolTip("Refaire la prévision avec les données reçues depuis, et revoir l'ordre des questions")
        head.addWidget(b, 0, Qt.AlignTop)
        rl.addLayout(head)
        self.bar = QProgressBar()
        self.bar.setRange(0, 100)
        self.bar.setMaximumHeight(18)
        self.bar.setStyleSheet("QProgressBar { background:#070d1a; border:1px solid #33476b; border-radius:6px; "
                               "text-align:center; color:#e2e8f0; } QProgressBar::chunk { background:#0e7490; "
                               "border-radius:5px; }")
        self.bar.setToolTip("Moyenne, à 6 h, des chances que la prévision soit juste : pluie ou temps sec, vent à une "
                            "force près, température à 2 °C près. Contrôlée sur deux années non apprises.")
        rl.addWidget(self.bar)
        self.view = QTextBrowser()
        self.view.setStyleSheet("QTextBrowser { padding:8px 12px; }")
        rl.addWidget(self.view, 1)
        split.addWidget(right)
        split.setStretchFactor(0, 5)
        split.setStretchFactor(1, 7)
        left.setMinimumWidth(330)
        split.setSizes([470, 660])
        split.setChildrenCollapsible(False)
        lay.addWidget(split, 1)
        self.refresh()

    # ------------------------------------------------------------------ données
    def refresh(self):
        self._compute()
        self._build_questions()
        self._show()

    def _compute(self):
        try:
            self.fc = self.station.local_forecast()
        except Exception as exc:
            self.fc = {"available": False, "why": f"Prévision non calculée : {exc!r}"}

    def answer(self, key, value):
        self.station.local_answer(key, value)  # ValueError : affichée sous la question
        self._compute()
        self._show()

    def forget(self, key):
        self.station.local_forget(key)
        self._compute()
        self._show()

    def open_chart(self):
        f = self.station.hybrid_arbiter.latest_archived_chart(hours=24)
        if f:
            self.station.open_path(f)
        else:
            self.station.notify_info("Carte", "Aucune carte complète reçue depuis 24 h.")

    # ------------------------------------------------------------------ questions
    def _build_questions(self):
        self.cards = {}
        page = QWidget()
        pl = QVBoxLayout(page)
        pl.setContentsMargins(0, 0, 8, 0)
        pl.setSpacing(8)
        if not self.fc.get("available"):
            pl.addStretch(1)
            self.scroll.setWidget(page)
            return
        ask = list(self.fc["ask"])
        rest = [q[0] for q in lf.QUESTIONS if q[0] not in ask]
        order = ask[:TOP]
        for k in order:
            self._add_card(pl, k)
        more = ask[TOP:] + rest
        box = QWidget()
        bl = QVBoxLayout(box)
        bl.setContentsMargins(0, 0, 0, 0)
        bl.setSpacing(8)
        for k in more:
            self._add_card(bl, k)
        self.b_more = QPushButton()
        self.b_more.setCheckable(True)

        def toggle(on):
            box.setVisible(on)
            self.b_more.setText("▾ Masquer les autres questions" if on else f"▸ Autres questions, déjà connues ou moins utiles ({len(more)})")

        self.b_more.toggled.connect(toggle)
        toggle(False)
        self.b_more.setVisible(bool(more))
        pl.addWidget(self.b_more)
        pl.addWidget(box)
        pl.addStretch(1)
        self.scroll.setWidget(page)

    def _add_card(self, lay, key):
        c = QuestionCard(self, key)
        self.cards[key] = c
        lay.addWidget(c)

    # ------------------------------------------------------------------ prévision
    def _show(self):
        fc = self.fc
        if not fc.get("available"):
            self.l_head.setText("Prévision locale indisponible")
            self.bar.hide()
            self.view.setHtml(f"<p style='font-size:11pt'>{html.escape(fc.get('why', ''))}</p>")
            return
        src = fc["sources"]
        for k, c in self.cards.items():
            c.show_state(next((src[g] for g in lf.Q_BY_KEY[k][3] if g in src), None))
        self.l_head.setText(lf.headline(fc))
        self.bar.show()
        self.bar.setValue(fc["score"])
        self.bar.setFormat(f"Chances que la prévision à 6 h soit juste : {fc['score']} %")
        self.view.setHtml(forecast_html(fc, self.station.local_memory()))


def forecast_html(fc, memory=None):
    e = html.escape
    color, word = LEVEL[fc["level"]]
    H = [f"<table width='100%' cellpadding='7'><tr><td style='background:{color}; color:#0b1120; font-weight:bold'>{word}"
         + "".join(f"<br><span style='font-weight:normal'>⚠ {e(x)}</span>" for x in fc["alerts"]) + "</td></tr></table>"]
    now = fc["now"]
    cols = []
    for a, b, key, h in lf.WINDOW_WORDS:
        p, w, t, s, r = fc["p"][key], fc["wind"][h], fc["temp"][h], fc["sky"][h], fc["reliability"][h]
        blue = "#38bdf8" if p >= 0.55 else "#7dd3fc" if p >= 0.3 else "#94a3b8"
        small = "<span style='color:#94a3b8; font-size:8.5pt'>"
        cols.append(
            f"<td width='33%' valign='top' style='background:#111a2e; border:1px solid #22304a'>"
            f"<p style='color:#22d3ee; font-weight:bold; margin:0'>{now + timedelta(hours=a):%H:%M} → {now + timedelta(hours=b):%H:%M} UTC</p>"
            f"<p style='margin:8px 0 0 0'>Pluie <span style='font-size:15pt; font-weight:bold; color:{blue}'>{lf._pct(p)}</span>"
            f"<br>{lf.rain_words(p)}<br>{small}juste {100 * r['pluie']:.0f} fois sur 100</span></p>"
            f"<p style='margin:8px 0 0 0'>Vent <b>force {w['bft']}</b> {e(lf.dir_words(w['deg']) if w['deg'] is not None else '')}"
            f"<br>{small}entre {lf.bft_of(w['lo'])} et {lf.bft_of(w['hi'])} ; à une force près : {100 * r['vent']:.0f} %</span></p>"
            f"<p style='margin:8px 0 0 0'><b>{t['c']:.0f} °C</b> {SKY_ICON[s['k']]} ciel {lf.SKY_WORDS[s['k']]}"
            f"<br>{small}à 2 °C près : {100 * r['temperature']:.0f} %</span></p></td>")
    H.append("<table width='100%' cellspacing='6' cellpadding='9' style='margin-top:6px'><tr>" + "".join(cols) + "</tr></table>")
    P = fc["p"]
    H.append("<p>" + " · ".join((
        f"Rafales de 60 km/h : {lf._pct(max(P['raf60_0_6'], P['raf60_6_12']))}",
        f"Orage : {lf._pct(max(P['orage_0_6'], P['orage_6_12']))}",
        f"Brouillard : {lf._pct(max(P['brouillard_3'], P['brouillard_6'], P['brouillard_12']))}",
        f"Fortes pluies : {lf._pct(P['forte_12'])}")) + " <span style='color:#94a3b8'>(sur 12 h)</span></p>")
    why = [(g, d) for g, d in fc["reasons"] if abs(d) >= 2][:4]
    if why:
        H.append("<p><b>Ce qui pèse sur le risque de pluie de +3 à +6 h</b><br>" + "<br>".join(
            f"<span style='color:{'#7dd3fc' if d > 0 else '#fcd34d'}'>{'▲ +' if d > 0 else '▼ −'}{abs(d):.0f} points</span> : "
            f"{e(lf.GROUP_WORDS[g])}" for g, d in why) + "</p>")
    off = fc.get("official")
    if off:
        H.append(f"<p><b>Bulletin officiel le plus proche</b> ({e(off['place'])}, {off['km']:.0f} km, en mer) : vent jusqu'à force "
                 f"{off['bft']}" + (f", rafales {off['gust']}" if off.get("gust") else "")
                 + (f" ; {e(', '.join(off['wx']))}" if off["wx"] else "") + ". En mer, c'est lui qui compte.</p>")
    if memory is not None and memory.score_text():
        H.append(f"<p><b>Constaté chez vous</b> : {e(memory.score_text())}.</p>")
    else:
        H.append("<p style='color:#94a3b8'>Répondez de temps en temps, idéalement toutes les 3 heures : la station compare ses "
                 "prévisions à vos réponses et se corrige pour votre lieu.</p>")
    far = (f" Station de référence la plus proche : {e(fc['reference'][0])}, {fc['reference'][1]:.0f} km, fiabilité réduite."
           if fc["domain"] == "loin" else " " + e(lf.WORLD_NOTE) if fc["domain"] == "monde" else "")
    who = "du service météo national" if fc["domain"] == "monde" else "de Météo-France"
    H.append("<p style='color:#94a3b8; font-size:9pt'>Calculé sur ce PC, sans Internet, d'après 11 ans d'observations de "
             "Météo-France (2012-2022, Licence Ouverte). Ce n'est pas une prévision officielle : la vigilance et les bulletins "
             f"{who} priment.{far}</p>")
    return "".join(H)

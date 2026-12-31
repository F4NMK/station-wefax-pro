"""Fenêtres secondaires de la version Qt (2.17.0) : stations et choix de fréquence, texte (qualité par heure,
diagnostics), géométrie de la carte, aide, à propos, sources officielles des programmes.

Chaque fenêtre ne fait qu'afficher et transmettre les actions de l'opérateur à la logique commune
(app/station_actions.py, hybrid/…) : aucune règle de réception n'est écrite ici.
"""

import re
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
from PySide6.QtCore import Qt, QTimer, QUrl
from PySide6.QtGui import QColor, QImage, QPixmap
from PySide6.QtWidgets import (
    QAbstractItemView,
    QButtonGroup,
    QDialog,
    QDoubleSpinBox,
    QFileDialog,
    QFrame,
    QGroupBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QListWidget,
    QPlainTextEdit,
    QPushButton,
    QRadioButton,
    QScrollArea,
    QSlider,
    QSpinBox,
    QSplitter,
    QTableWidget,
    QTableWidgetItem,
    QTextBrowser,
    QVBoxLayout,
    QWidget,
)

from wefax_station.version import SOFTWARE_BRAND, SOFTWARE_VERSION

TAG_COLORS = {"good": "#86efac", "mid": "#fde68a", "bad": "#fca5a5", "none": "#94a3b8"}


def note(text, color="#94a3b8"):
    lbl = QLabel(text)
    lbl.setWordWrap(True)
    lbl.setStyleSheet(f"color:{color}; font-size:9pt;")
    return lbl


def button(text, fn, color=None):
    b = QPushButton(text)
    b.clicked.connect(lambda _=False: fn())
    if color:
        b.setStyleSheet(f"background:{color}; color:#fff; font-weight:bold;")
    return b


def array_pixmap(arr, max_w=None, max_h=None):
    a = np.ascontiguousarray(np.asarray(arr, dtype=np.uint8))
    h, w = a.shape[:2]
    if a.ndim == 2:
        img = QImage(a.data, w, h, w, QImage.Format_Grayscale8).copy()
    else:
        img = QImage(a.data, w, h, 3 * w, QImage.Format_RGB888).copy()
    pm = QPixmap.fromImage(img)
    if max_w and max_h:
        pm = pm.scaled(max_w, max_h, Qt.KeepAspectRatio, Qt.SmoothTransformation)
    return pm


# ------------------------------------------------------------------ texte
class TextDialog(QDialog):
    """Texte en lecture seule (police à chasse fixe), avec actualisation et boutons facultatifs."""

    def __init__(self, title, text_fn, parent=None, buttons=(), size=(820, 600), refresh_ms=0):
        super().__init__(parent)
        self.setWindowTitle(title)
        self.resize(*size)
        self.text_fn = text_fn
        lay = QVBoxLayout(self)
        self.txt = QPlainTextEdit()
        self.txt.setReadOnly(True)
        self.txt.setLineWrapMode(QPlainTextEdit.NoWrap)
        lay.addWidget(self.txt, 1)
        bar = QHBoxLayout()
        bar.addWidget(button("⟳ Actualiser", self.refresh))
        for label, fn in buttons:
            bar.addWidget(button(label, fn))
        bar.addStretch(1)
        bar.addWidget(button("Fermer", self.close))
        lay.addLayout(bar)
        self.refresh()
        if refresh_ms:
            self._timer = QTimer(self)
            self._timer.timeout.connect(self.refresh)
            self._timer.start(refresh_ms)

    def refresh(self):
        try:
            text = self.text_fn()
        except Exception as exc:  # affichage seulement : l'erreur est montrée telle quelle
            text = f"Indisponible : {exc!r}"
        if text != self.txt.toPlainText():
            pos = self.txt.verticalScrollBar().value()
            self.txt.setPlainText(text)
            self.txt.verticalScrollBar().setValue(pos)


# ------------------------------------------------------------------ stations
STATION_COLUMNS = (
    ("mode", "Mode"), ("id", "Indicatif"), ("freq", "kHz"), ("station", "Émetteur"), ("prog", "Programme"),
    ("forecast", "Prévision"),  # 2.26.0
    ("qual", "Qualité"), ("state", "État"), ("age", "Mesurée il y a"), ("spec", "Spectre"),
)
# 2.42.0 — colonnes qui passent sur deux lignes quand la fenêtre est étroite ; les autres gardent leur largeur
STATION_WRAP = ("station", "prog", "forecast", "state", "age", "spec")


def short_station_cell(key, text):
    """Texte raccourci d'une case, sans rien perdre d'utile (le texte complet reste dans l'infobulle)."""
    text = str(text)
    if key == "station":  # « (HF 4.5 MHz · Soir/Nuit Europe) » : la fréquence a déjà sa colonne
        return re.sub(r"\((?:HF|LF|MF) [\d.,]+ [kM]Hz · ", "(", text).replace(" (All.)", "").replace(" (Grèce)", "")
    if key == "prog":
        return text.replace("Programme ", "Prog. ")
    if key == "forecast":
        text = text.replace(" (au-dessus de la MUF)", "").replace(" (près de la MUF)", "").replace(" (jour)", "")
        return re.sub(r" · abs\. 0 dB$", "", text).replace(" MHz", "")
    if key == "state":
        return text.replace("✓ émission reconnue", "✓ reconnue")
    if key == "age":
        return text.replace("il y a ", "")
    return text


class MessageDialog(QDialog):
    """2.19.0 — message long (aide sur les indices, compte rendu…) : texte renvoyé à la ligne, à défilement,
    fenêtre ramenée à l'écran. 2.32.3 — aussi les messages courts : la boîte standard du système faisait perdre
    ≈ 1,2 s d'audio à son ouverture."""

    ICONS = {"warning": "⚠️", "info": "ℹ️", "error": "⛔"}

    def __init__(self, title, text, kind="info", parent=None):
        super().__init__(parent)
        self.setWindowTitle(title)
        short = len(str(text)) <= 500 and str(text).count("\n") <= 10
        self.resize(*((560, 260) if short else (720, 560)))  # 2.32.3 — aussi les messages courts
        lay = QVBoxLayout(self)
        head = QLabel(f"{self.ICONS.get(kind, '')}  {title}")
        head.setWordWrap(True)
        head.setStyleSheet("font-size:12pt; font-weight:bold;")
        lay.addWidget(head)
        self.body = QTextBrowser()
        self.body.setOpenExternalLinks(False)
        self.body.setPlainText(str(text))
        lay.addWidget(self.body, 1)
        bar = QHBoxLayout()
        bar.addStretch(1)
        ok = button("OK", self.accept)
        ok.setDefault(True)
        bar.addWidget(ok)
        lay.addLayout(bar)


def help_html(title, body, title_color="#ffffff", link_color="#60a5fa"):
    """Rubrique d'aide en HTML lisible : paragraphes, listes à puces, liens [[rubrique|texte]] ; tout se renvoie
    à la ligne (rien ne déborde à droite, quelle que soit la largeur de la fenêtre)."""
    out, items = [], []

    def flush():
        if items:
            out.append("<ul style='margin-top:2px; margin-bottom:6px'>" + "".join(f"<li>{i}</li>" for i in items) + "</ul>")
            items.clear()

    for line in str(body).split("\n"):
        esc = line.strip().replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
        esc = re.sub(r"\[\[([^|]+)\|([^]]+)\]\]", rf'<a href="help:\1" style="color:{link_color}">\2</a>', esc)
        if not esc:
            flush()
            continue
        if esc[:1] in "•–" or esc.startswith("- "):
            items.append(esc.lstrip("•–- ").strip())
            continue
        flush()
        out.append(f"<p style='margin-top:0; margin-bottom:7px'>{esc}</p>")
    flush()
    return f"<h2 style='color:{title_color}; margin-bottom:8px'>{title}</h2>" + "".join(out)


class StationTable(QTableWidget):
    def __init__(self, station, parent=None):
        super().__init__(0, len(STATION_COLUMNS), parent)
        self.station = station
        self.setHorizontalHeaderLabels([c[1] for c in STATION_COLUMNS])
        self.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.setWordWrap(True)
        self.verticalHeader().setVisible(False)
        self.horizontalHeader().setSectionResizeMode(QHeaderView.Fixed)  # largeurs calculées par fit_columns
        self.horizontalHeader().setMinimumSectionSize(30)
        self.cellDoubleClicked.connect(lambda r, _c: self.station.tune_station(self.item(r, 1).text()))
        self.fill()

    def fill(self):
        keep = set(self.selected_ids())
        rows = self.station.station_table()
        self.setRowCount(len(rows))
        for r, row in enumerate(rows):
            for c, (key, _t) in enumerate(STATION_COLUMNS):
                it = QTableWidgetItem(short_station_cell(key, row[key]))
                it.setToolTip(str(row[key]))
                it.setForeground(QColor(TAG_COLORS.get(row["tag"], "#e2e8f0")))
                if row["current"]:
                    it.setBackground(QColor("#155e75"))
                self.setItem(r, c, it)
            if row["id"] in keep:
                self.selectRow(r)
        self.fit_columns()

    PAD = 18  # marges de la case

    def fit_columns(self):
        """2.42.0 (F4NMK : « que tout puisse être lu sans devoir faire défiler ») — les dix colonnes tiennent dans la
        largeur visible : si elle manque, les colonnes de texte passent à la ligne, celle qui dépasse le plus d'abord."""
        if not self.rowCount():
            return
        fm, hm = self.fontMetrics(), self.horizontalHeader().fontMetrics()
        want, least = [], []
        for c, (_key, title) in enumerate(STATION_COLUMNS):
            texts = [self.item(r, c).text() for r in range(self.rowCount())]
            head = hm.horizontalAdvance(title) + self.PAD + 6
            want.append(max([head] + [fm.horizontalAdvance(t) + self.PAD for t in texts]))
            least.append(max([head] + [fm.horizontalAdvance(w) + self.PAD for t in texts for w in t.split()])
                         if _key in STATION_WRAP else want[-1])
        room = self.viewport().width()
        width = list(want)
        while sum(width) > room:
            c = max(range(len(width)), key=lambda i: width[i] - least[i])
            if width[c] <= least[c]:
                break  # fenêtre vraiment trop étroite : la barre de défilement reste
            width[c] = max(least[c], width[c] - 4)
        width[[k for k, _t in STATION_COLUMNS].index("state")] += max(0, room - sum(width))
        for c, w in enumerate(width):
            if self.columnWidth(c) != w:
                self.setColumnWidth(c, w)
        for r in range(self.rowCount()):
            lines = [fm.boundingRect(0, 0, max(20, self.columnWidth(c) - self.PAD), 2000, int(Qt.TextWordWrap),
                                     self.item(r, c).text()).height() for c in range(len(STATION_COLUMNS))]
            self.setRowHeight(r, max(lines) + 12)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.fit_columns()

    def full_height(self):
        """Hauteur qui montre toutes les lignes sans défiler."""
        return (self.horizontalHeader().height() + sum(self.rowHeight(r) for r in range(self.rowCount()))
                + 2 * self.frameWidth() + 2)

    def selected_ids(self):
        return [self.item(i.row(), 1).text() for i in self.selectionModel().selectedRows()] if self.rowCount() else []


def station_buttons(station, table, columns=5):
    from PySide6.QtWidgets import QGridLayout

    bar = QGridLayout()
    items = []

    def tune():
        ids = table.selected_ids()
        if not ids:
            station.notify_info("Accorder", "Choisissez d'abord une station dans le tableau.")
        elif station.tune_station(ids[0]):
            table.fill()

    items.append(button("📻 Accorder sur la sélection", tune, "#047857"))
    items.append(button("🤖 Rendre la main à l'automatique", lambda: (station.release_manual_hold(), table.fill()), "#7c2d12"))
    items.append(button("📏 Mesurer la sélection", lambda: station.measure_stations(table.selected_ids()), "#1d4ed8"))
    items.append(button("🔍 Scan complet WEFAX", station._trigger_carrier_scan))
    items.append(button("🔍 Scan RTTY", station.start_rtty_scan))
    for i, b in enumerate(items):
        bar.addWidget(b, i // columns, i % columns)
    return bar


class StationsDialog(QDialog):
    """« Résultats du dernier scan — choix de la fréquence » : toutes les stations, dernière mesure."""

    def __init__(self, station, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Résultats du dernier scan — choix de la fréquence")
        self.resize(1330, 520)
        lay = QVBoxLayout(self)
        lay.addWidget(note(
            "Dernière mesure de chaque fréquence (scan complet, veille automatique ou réception). Double-clic ou "
            "« Accorder » : le poste passe sur la station choisie sans nouveau scan. « Mesurer » : mesure rapide des "
            "seules lignes sélectionnées (Ctrl+clic). « Spectre » : niveau lu sur l'écran de spectre du "
            "poste (±250 kHz autour de la fréquence écoutée), sans interrompre la réception. « Prévision » : trajet "
            "ouvert, incertain ou fermé, avec la fréquence maximale (MUF, en MHz) et l'absorption s'il y en a."
        ))
        self.table = StationTable(station)
        lay.addWidget(self.table, 1)
        lay.addLayout(station_buttons(station, self.table))
        self._timer = QTimer(self)
        self._timer.timeout.connect(self.table.fill)
        self._timer.start(5000)
        self._sized = False

    def showEvent(self, event):
        """2.42.0 — à l'ouverture, fenêtre assez grande pour toutes les lignes, sans dépasser l'écran."""
        super().showEvent(event)
        if self._sized:
            return
        self._sized = True
        area = self.screen().availableGeometry()
        self.resize(min(1480, area.width() - 40), self.height())
        self.layout().activate()
        self.table.fit_columns()
        missing = self.table.full_height() - self.table.height()
        self.resize(self.width(), min(area.height() - 60, self.height() + max(0, missing)))
        frame = self.frameGeometry()
        self.move(max(area.left(), min(frame.left(), area.right() - frame.width())),
                  max(area.top(), min(frame.top(), area.bottom() - frame.height() - 30)))


# ------------------------------------------------------------------ géométrie
class GeometryDialog(QDialog):
    """Marge / inclinaison / orientation : copie corrigée, la carte d'origine n'est jamais modifiée."""

    def __init__(self, station, original, parent=None, initial_rotation=0):
        super().__init__(parent)
        self.station = station
        self.original = original
        self.setWindowTitle("Marge / inclinaison / orientation — copie non destructive")
        self.resize(940, 680)
        lay = QVBoxLayout(self)
        w = original.shape[1]
        row = QHBoxLayout()
        row.addWidget(QLabel("Marge horizontale (px)"))
        self.margin = QSpinBox()
        self.margin.setRange(-w, w)
        row.addWidget(self.margin)
        self.margin_slider = QSlider(Qt.Horizontal)
        self.margin_slider.setRange(-w, w)
        self.margin_slider.valueChanged.connect(self.margin.setValue)
        self.margin.valueChanged.connect(self.margin_slider.setValue)
        row.addWidget(self.margin_slider, 1)
        lay.addLayout(row)
        row = QHBoxLayout()
        row.addWidget(QLabel("Inclinaison (px / ligne)"))
        self.slant = QDoubleSpinBox()
        self.slant.setDecimals(4)
        self.slant.setRange(-0.15, 0.15)
        self.slant.setSingleStep(0.0005)
        row.addWidget(self.slant)
        row.addStretch(1)
        lay.addLayout(row)
        row = QHBoxLayout()
        self.rot = QButtonGroup(self)
        for label, val in (("0°", 0), ("90° droite", 1), ("180°", 2), ("90° gauche", 3)):
            rb = QRadioButton(label)
            self.rot.addButton(rb, val)
            row.addWidget(rb)
            rb.setChecked(val == initial_rotation % 4)
        row.addStretch(1)
        lay.addLayout(row)
        self.preview = QLabel()
        self.preview.setAlignment(Qt.AlignCenter)
        self.preview.setStyleSheet("background:#091322;")
        lay.addWidget(self.preview, 1)
        bar = QHBoxLayout()
        bar.addWidget(button("Estimer marge / inclinaison", self.estimate))
        bar.addWidget(button("Prévisualiser", self.show_preview))
        bar.addWidget(button("Enregistrer une copie", self.save, "#047857"))
        bar.addStretch(1)
        bar.addWidget(button("Fermer", self.close))
        lay.addLayout(bar)
        self.margin.valueChanged.connect(lambda _v: self._later())
        self.slant.valueChanged.connect(lambda _v: self._later())
        self.rot.idClicked.connect(lambda _v: self.show_preview())
        self._t = QTimer(self)
        self._t.setSingleShot(True)
        self._t.timeout.connect(self.show_preview)
        self.saved_path = None
        self.show_preview()

    def _later(self):
        self._t.start(250)

    def corrected(self):
        return self.station.corrected_geometry(self.original, self.margin.value(), self.slant.value(), self.rot.checkedId())

    def show_preview(self):
        self.preview.setPixmap(array_pixmap(self.corrected(), 880, 460))

    def estimate(self):
        est = self.station.estimate_geometry(self.original)
        if est is None:
            self.station.notify_info("Géométrie", "Estimation insuffisamment certaine : régler à la main.")
            return
        self.margin.setValue(est[0])
        self.slant.setValue(est[1])
        self.show_preview()

    def save(self, path=None):
        if path is None:
            path, _ = QFileDialog.getSaveFileName(
                self, "Enregistrer la copie corrigée",
                str(Path(self.station.archive_dir) / ("carte_corrigee_" + datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S") + ".png")),
                "PNG (*.png)",
            )
        if path and self.station.save_corrected_copy(path, self.original, self.margin.value(), self.slant.value(), self.rot.checkedId()):
            self.saved_path = path


# ------------------------------------------------------------------ aide
class HelpDialog(QDialog):
    """Aide intégrée : rubriques, recherche, liens entre rubriques (mêmes textes que la version Tkinter)."""

    def __init__(self, station, parent=None, topic="demarrage"):
        super().__init__(parent)
        from wefax_station.ui.help_content import HELP_TOPICS_25, help_plain25

        self.topics, self.plain = HELP_TOPICS_25, help_plain25
        self.station = station
        self.setWindowTitle(f"Aide — {SOFTWARE_BRAND}")
        self.resize(1000, 700)
        lay = QVBoxLayout(self)
        row = QHBoxLayout()
        row.addWidget(QLabel("Rechercher :"))
        self.search = QLineEdit()
        self.search.textChanged.connect(self.filter)
        row.addWidget(self.search, 1)
        row.addWidget(button("Tout afficher", lambda: self.search.setText("")))
        lay.addLayout(row)
        split = QSplitter(Qt.Horizontal)
        self.list = QListWidget()
        self.list.currentRowChanged.connect(self._select)
        self.body = QTextBrowser()
        self.body.setOpenLinks(False)
        self.body.anchorClicked.connect(lambda url: self.show_topic(url.toString().split(":", 1)[-1]))
        self.body.setLineWrapMode(QTextBrowser.WidgetWidth)
        self.list.setWordWrap(True)
        self.list.setSpacing(2)
        self.list.setMinimumWidth(180)
        split.addWidget(self.list)
        split.addWidget(self.body)
        split.setStretchFactor(1, 1)
        split.setSizes([260, 740])
        lay.addWidget(split, 1)
        bar = QHBoxLayout()
        bar.addWidget(button("Guide illustré", station.open_illustrated_guide))
        bar.addWidget(button("Ouvrir le journal (CSV)", lambda: station.open_path(station.csv_path)))
        bar.addWidget(button("Recharger les horaires", station._reload_schedules))
        bar.addStretch(1)
        bar.addWidget(button("Fermer", self.close))
        lay.addLayout(bar)
        self.keys = []
        self.filter()
        self.show_topic(topic)

    def filter(self):
        q = self.plain(self.search.text())
        self.keys = [k for k, (t, b) in self.topics.items() if q in self.plain(t + " " + b)]
        self.list.blockSignals(True)
        self.list.clear()
        self.list.addItems([self.topics[k][0] for k in self.keys])
        self.list.blockSignals(False)
        if not self.keys:
            self.body.setPlainText("Aucune rubrique trouvée. Essayer un autre mot ou Tout afficher.")

    def _select(self, row):
        if 0 <= row < len(self.keys):
            self.show_topic(self.keys[row])

    def show_topic(self, key):
        if key not in self.topics:
            key = "demarrage"
        title, body = self.topics[key]
        ham = getattr(self.parent(), "presentation", "standard") == "radioamateur"
        self.body.setHtml(help_html(title, body, "#ffd28a" if ham else "#ffffff", "#ffb238" if ham else "#60a5fa"))
        self.current = key
        if key in self.keys:
            self.list.blockSignals(True)
            self.list.setCurrentRow(self.keys.index(key))
            self.list.blockSignals(False)


DONATE_URL = "https://www.paypal.com/donate/?hosted_button_id=HXTDUD5VZNVVW"  # PayPal de l'auteur (F4NMK)


class AboutDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("À propos")
        lay = QVBoxLayout(self)
        logo = Path(__file__).resolve().parent.parent / "assets" / "logo_f4nmk.png"
        if logo.is_file():
            pic = QLabel()
            pic.setPixmap(QPixmap(str(logo)).scaledToWidth(220, Qt.SmoothTransformation))
            pic.setAlignment(Qt.AlignCenter)
            lay.addWidget(pic)
        for text, style in (
            (f"Station WEFAX PRO {SOFTWARE_VERSION}", "color:#f5c46b; font-size:15pt; font-weight:bold;"),
            ("Cartes météo WEFAX · bulletins RTTY DWD · NAVTEX\npilotage des postes Icom (CI-V) et Yaesu (CAT)", "color:#cbd5e1;"),
            ("Conception et développement : Marc — F4NMK\nLe Cannet · Alpes-Maritimes · Provence-Alpes-Côte d'Azur", "color:#e2e8f0;"),
            ("Logiciel portable : tout est enregistré dans le dossier de l'application.\nRepères météo indicatifs : ils "
             "ne remplacent pas les bulletins officiels (Météo-France, CROSS).\n© 2026 F4NMK, licence EUPL-1.2 : libre de copie et de modification, sans garantie.\nInterface Qt (PySide6, licence LGPL).", "color:#94a3b8; font-size:9pt;"),
            ("73 !", "color:#f5c46b; font-family:Consolas; font-size:12pt; font-weight:bold;"),
        ):
            lbl = QLabel(text)
            lbl.setAlignment(Qt.AlignCenter)
            lbl.setStyleSheet(style)
            lay.addWidget(lbl)
        # 2.37.1 — « offrir un café » : libre, ouvert dans le navigateur seulement si on clique
        gift = QLabel("Ce logiciel est gratuit.\nS'il vous est utile, vous pouvez offrir un café à son auteur.")
        gift.setAlignment(Qt.AlignCenter)
        gift.setWordWrap(True)
        gift.setStyleSheet("color:#cbd5e1;")
        lay.addWidget(gift)
        self.b_donate = button("☕  Offrir un café (PayPal)", self.donate)
        self.b_donate.setToolTip(f"Ouvre dans le navigateur (Internet nécessaire) :\n{DONATE_URL}")
        lay.addWidget(self.b_donate, 0, Qt.AlignCenter)
        close = button("Fermer", self.close)
        close.setDefault(True)  # Entrée ferme la fenêtre, elle n'ouvre pas PayPal
        self.b_donate.setAutoDefault(False)
        lay.addWidget(close)

    def donate(self):
        from PySide6.QtGui import QDesktopServices

        return QDesktopServices.openUrl(QUrl(DONATE_URL))


# ------------------------------------------------------------------ sources officielles
class SourcesDialog(QDialog):
    """« Programmes : sources officielles » : état, différences, Accepter / Refuser / Ouvrir le document."""

    def __init__(self, station, parent=None):
        super().__init__(parent)
        self.station = station
        self.setWindowTitle("Programmes : sources officielles")
        self.resize(760, 640)
        lay = QVBoxLayout(self)
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        lay.addWidget(self.scroll, 1)
        bar = QHBoxLayout()
        bar.addWidget(button("Télécharger maintenant", lambda: station.schedule_planner.trigger_web_schedule_sync(manual=True)))
        bar.addStretch(1)
        bar.addWidget(button("Fermer", self.close))
        lay.addLayout(bar)
        self.fill()

    def fill(self):
        from wefax_station.hybrid import official_sources as OS

        app = self.station
        planner = app.schedule_planner
        root_dir = planner.workspace.root_dir
        st = OS.load_state(root_dir)
        accepted = OS.load_accepted(root_dir)
        body = QWidget()
        lay = QVBoxLayout(body)
        head = (
            "Les programmes intégrés au logiciel suffisent pour recevoir sans Internet. Les documents officiels sont "
            "téléchargés en arrière-plan et comparés ; rien n'est modifié sans votre accord.\n"
            f"Dernière tentative : {st.get('last_attempt_utc', 'jamais')[:16].replace('T', ' ')} UTC — "
            + ("en ligne" if st.get("online") else "hors ligne")
            + (f" — échecs : {' ; '.join(st.get('errors') or [])}" if st.get("errors") else "")
            + ("\nProgrammes acceptés : " + ", ".join(
                f"{f} ({v.get('source')}, {str(v.get('accepted_utc', ''))[:10]})" for f, v in accepted.items()
            ) if accepted else "")
        )
        lay.addWidget(note(head, "#e2e8f0"))
        recs = list((st.get("sources") or {}).values())
        if not recs:
            lay.addWidget(note("Aucun document téléchargé pour l'instant."))
        for r in recs:
            box = QGroupBox(r.get("label") or r["id"])
            bl = QVBoxLayout(box)
            bl.addWidget(note(
                f"{r['url']}\nTéléchargé le {r['download_utc'][:16].replace('T', ' ')} UTC — "
                f"{max(1, r['size_bytes'] // 1024)} Ko — SHA-256 {r['sha256'][:16]}…"
            ))
            for a in r.get("analyses") or []:
                row = QHBoxLayout()
                dec = OS.decision_for(root_dir, r["id"], r["sha256"], a["family"])
                row.addWidget(note(OS.describe_analysis(a) + (f" — décision : {dec}" if dec else ""), "#e2e8f0"), 1)
                if a.get("plausible") and not a.get("conforme") and not dec:
                    row.addWidget(button(f"Accepter {a['family']}", lambda r=r, f=a["family"]: (planner.accept_source_family(r, f), self.fill())))
                    row.addWidget(button("Refuser", lambda r=r, f=a["family"]: (planner.refuse_source_family(r, f), self.fill())))
                bl.addLayout(row)
            bl.addWidget(button("Ouvrir le document", lambda r=r: planner.open_source_document(r)), 0, Qt.AlignRight)
            lay.addWidget(box)
        obs = getattr(getattr(app, "hybrid_arbiter", None), "observed", None)
        if obs is not None:
            lines = []
            for fam in ("DWD", "GYA"):
                recu, muet = obs.summary(fam)
                if recu or muet:
                    lines.append(f"{fam} — reçus : {', '.join(recu) or 'aucun'}")
                    if muet:
                        lines.append(f"{fam} — muets à l'écoute (jamais reçus) : {', '.join(muet)}")
            sus = obs.suspects()
            if sus:
                lines.append("À vérifier (muets au moins 3 jours, jamais reçus) : " + ", ".join(f"{f} {hm}" for f, hm, _d in sus)
                             + ". Rien n'est retiré du programme sans vous.")
            box = QGroupBox("Programme observé à votre station (START reçus / créneaux muets)")
            QVBoxLayout(box).addWidget(note("\n".join(lines) or "Pas encore de relevé.", "#e2e8f0"))
            lay.addWidget(box)
        lay.addStretch(1)
        self.scroll.setWidget(body)


def hline():
    f = QFrame()
    f.setFrameShape(QFrame.HLine)
    f.setStyleSheet("color:#334155;")
    return f


def open_url(path):
    from PySide6.QtGui import QDesktopServices

    return QDesktopServices.openUrl(QUrl.fromLocalFile(str(path)))


class ReportDoneDialog(QDialog):
    """2.31.0 — après le rapport en un clic : accès direct au bulletin, à son dossier et au message Winlink (le
    chemin complet, long et non cliquable, était le seul lien proposé)."""

    def __init__(self, station, path, parent=None):
        super().__init__(parent)
        self.station = station
        self.path = Path(str(path))
        self.setWindowTitle(station.report_label() + " généré")
        self.resize(620, 230)
        lay = QVBoxLayout(self)
        self.l_title = QLabel(f"<b>{self.path.name}</b>")
        self.l_title.setTextInteractionFlags(Qt.TextSelectableByMouse)
        lay.addWidget(self.l_title)
        lay.addWidget(note(f"Enregistré dans « mes_bulletins » du {self.path.parent.parent.name}. "
                           "Bulletin de situation avec indice de fiabilité."))
        row = QHBoxLayout()
        self.b_open = button("📄 Ouvrir le bulletin", self.open_report, "#1d4ed8")
        row.addWidget(self.b_open)
        row.addWidget(button("📂 Ouvrir le dossier", self.open_folder))
        row.addWidget(button("📋 Copier le texte", self.copy_text))
        msg = getattr(getattr(station, "hybrid_arbiter", None), "last_winlink_message", None)
        self.b_wl = button("📮 Message Winlink…", self.open_winlink)
        self.b_wl.setEnabled(bool(msg) and Path(str(msg.get("text_file", ""))).parent.parent == self.path.parent
                             if msg else False)
        row.addWidget(self.b_wl)
        lay.addLayout(row)
        lay.addStretch(1)
        bar = QHBoxLayout()
        bar.addStretch(1)
        bar.addWidget(button("Fermer", self.accept))
        lay.addLayout(bar)

    def open_report(self):
        self.station.open_path(self.path)

    def open_folder(self):
        self.station.open_path(self.path.parent)

    def copy_text(self):
        from PySide6.QtGui import QGuiApplication

        try:
            QGuiApplication.clipboard().setText(self.path.read_text(encoding="utf-8"))
            self.station.show_status("Bulletin copié dans le presse-papiers.")
        except OSError as exc:
            self.station.notify_warning("Bulletin", str(exc))

    def open_winlink(self):
        par = self.parent()
        while par is not None and not hasattr(par, "open_winlink_message"):
            par = par.parent()
        if par is not None:
            self.accept()
            par.open_winlink_message()


def show_report_done(station, path, parent=None):
    """Fenêtre d'accès rapide (hors écran : rien n'est affiché, le chemin reste au journal)."""
    if getattr(station, "headless", False):
        station.log_event(f"📋 Rapport : {path}")
        return None
    d = ReportDoneDialog(station, path, parent)
    d.show()
    station.__dict__["_report_done_dialog"] = d
    return d

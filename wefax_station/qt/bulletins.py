"""Bulletins dans la version Qt (2.17.0).

* « Téléscripteur RTTY / NAVTEX » : émetteur écouté (choix manuel 15 min), état du signal, bulletins reçus
  classés par jour (recherche, période), texte reçu et lecture en français, archivage, retour aux cartes ;
* « Météo & bulletin » : réceptions des dernières 24 h à cocher, bulletin compilé modifiable (copier,
  enregistrer), statistiques par station, rapport en un clic.

Toute la logique (tampon RTTY, archivage par bulletin, interprétation, compilation) est commune :
hybrid/arbiter.py et app/bulletin_compose.py.
"""

from datetime import datetime, timedelta, timezone

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QColor, QFont, QGuiApplication, QTextCursor
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPlainTextEdit,
    QSizePolicy,
    QSplitter,
    QTabWidget,
    QTextBrowser,
    QTableWidget,
    QTableWidgetItem,
    QAbstractItemView,
    QHeaderView,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from wefax_station.qt.textfit import roomy
from wefax_station.core.stations import RTTY_WEATHER_STATIONS
from wefax_station.qt.dialogs import button, note
from wefax_station.qt.outlook_view import OutlookStrip
from wefax_station.qt.widgets import FlowLayout
from wefax_station.weather.plain_language import clean_raw

PERIODS = (("24 heures", 24), ("3 jours", 72), ("7 jours", 168))
WMO_KIND = (
    ("WO", "Avis de vent fort"), ("WW", "Avis de tempête"), ("FQ", "Prévision marine"), ("FE", "Prévision longue"),
    ("FP", "Prévision"), ("FX", "Prévision"), ("AX", "Situation générale"), ("SM", "Observations (SYNOP)"),
    ("SI", "Observations (SYNOP)"), ("SN", "Observations (SYNOP)"), ("SX", "Observations"), ("NO", "Message de service"),
)


def doc_label(d):
    import re

    prod = (d.get("product") or "").strip()
    m = re.search(r"\b([A-Z]{4}\d{2})\s+[A-Z]{4}\b", prod.upper())
    if m:
        code = m.group(1)
        prod = f"{next((n for p, n in WMO_KIND if code.startswith(p)), 'Bulletin')} ({code})"
    elif not prod or prod.upper().startswith("FLUX"):
        prod = d.get("status") or "bulletin"
    if "NAVTEX" in str(d.get("station", "")).upper() or d.get("kind") == "NAVTEX":
        prod = "NAVTEX · " + prod
    return f"{d['start']:%H:%M}  {d['station']}  ·  {prod}"[:80]


class TeleprinterDialog(QDialog):
    def __init__(self, station, parent=None):
        super().__init__(parent)
        self.station = station
        self.arb = station.hybrid_arbiter
        self.viewing = None
        self._text_cache = {}
        self.setWindowTitle("Téléscripteur — bulletins RTTY / NAVTEX")
        self.resize(1240, 780)
        lay = QVBoxLayout(self)
        lay.setSpacing(6)
        # 2.20.0 — refonte : une bande « récepteur » sobre (voyant coloré, pas tout le fond), le choix de
        # l'émetteur et le programme sur une ligne, les commandes au-dessus du texte qu'elles concernent, les
        # mesures techniques en bas en petit.
        strip = QWidget()
        strip.setObjectName("rxstrip")
        sl0 = QHBoxLayout(strip)
        sl0.setContentsMargins(10, 6, 10, 6)
        self.l_led = QLabel("●")
        self.l_led.setStyleSheet("font-size:15pt;")
        sl0.addWidget(self.l_led)
        self.l_status = QLabel("")
        self.l_status.setWordWrap(True)
        sl0.addWidget(self.l_status, 1)
        self.strip = strip
        lay.addWidget(strip)
        row = QHBoxLayout()
        row.addWidget(QLabel("Émetteur"))
        self.c_station = QComboBox()
        self.c_station.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.c_station.setMinimumContentsLength(30)
        self.c_station.setToolTip("Choisir un émetteur : le poste s'y accorde pour 15 min d'écoute")
        self.c_station.activated.connect(self._station_chosen)
        row.addWidget(self.c_station, 1)
        b_scan = button("🔍 Meilleure fréquence", station.start_rtty_scan)
        b_scan.setToolTip("Mesurer les émetteurs du programme et s'accorder sur le meilleur")
        b_back = button("🗺️ Retour aux cartes", self.back_to_charts)
        b_back.setToolTip("Quitter le téléscripteur : le poste revient aux cartes WEFAX")
        row.addWidget(b_scan)
        row.addWidget(b_back)
        lay.addLayout(row)
        self.l_sched = note("", "#94a3b8")
        lay.addWidget(self.l_sched)
        self.l_tech = note("")
        self.l_tech.setStyleSheet("color:#94a3b8; font-family:Consolas, monospace; font-size:8pt;")
        split = QSplitter(Qt.Horizontal)
        side = QWidget()
        sl = QVBoxLayout(side)
        sl.setContentsMargins(0, 0, 0, 0)
        t_list = QLabel("Bulletins reçus")
        t_list.setStyleSheet("font-weight:bold;")
        sl.addWidget(t_list)
        fr = QHBoxLayout()
        self.c_period = QComboBox()
        self.c_period.addItems([p[0] for p in PERIODS])
        self.c_period.currentIndexChanged.connect(lambda _i: self.refresh_archive())
        fr.addWidget(self.c_period)
        self.e_search = QLineEdit()
        self.e_search.setPlaceholderText("🔎 station, produit ou mot du texte (GALE, LION…)")
        self._search_t = QTimer(self)
        self._search_t.setSingleShot(True)
        self._search_t.timeout.connect(self.refresh_archive)
        self.e_search.textChanged.connect(lambda _t: self._search_t.start(350))
        fr.addWidget(self.e_search, 1)
        sl.addLayout(fr)
        self.tree = QTreeWidget()
        self.tree.setHeaderLabels(["Heure UTC · station · contenu", "Fiab."])
        self.tree.header().setSectionResizeMode(0, QHeaderView.Stretch)
        self.tree.header().setStretchLastSection(False)
        self.tree.header().setSectionResizeMode(1, QHeaderView.ResizeToContents)
        self.tree.itemSelectionChanged.connect(self._selected)
        self.tree.itemDoubleClicked.connect(lambda *_: self.open_file())
        sl.addWidget(self.tree, 1)
        self.l_count = note("")
        sl.addWidget(self.l_count)
        split.addWidget(side)
        main = QWidget()
        ml = QVBoxLayout(main)
        ml.setContentsMargins(0, 0, 0, 0)
        hr = QHBoxLayout()
        self.l_view = QLabel("")
        self.l_view.setStyleSheet("color:#4ade80; font-weight:bold;")
        self.l_view.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        hr.addWidget(self.l_view, 1)
        self.b_live = button("● Revenir au direct", self.show_live)
        self.b_live.hide()
        hr.addWidget(self.b_live)
        ml.addLayout(hr)
        bar = FlowLayout()  # 2.19.0 — les boutons passent à la ligne sur un petit écran
        self.b_save = button("💾 Archiver", self.save_now)
        self.b_save.setToolTip("Archiver tout de suite le texte reçu (sinon : automatiquement au NNNN)")
        self.b_clear = button("🧹 Effacer", self.clear_live)
        self.b_clear.setToolTip("Effacer le texte en direct (les bulletins archivés ne sont pas touchés)")
        actions = [(self.b_save, None), (self.b_clear, None),
                   (button("🌐 Retraduire", self.translate_now), "Refaire la lecture en français"),
                   (button("📄 Fichier", self.open_file), "Ouvrir le fichier du bulletin affiché"),
                   (button("📂 Dossier", self.open_dir), "Dossier des bulletins du jour"),
                   (button("📋 " + station.report_label(), self.report), "Générer le rapport en un clic"),
                   (button("?", self.reliability_help), "Indices de qualité et choix de la fréquence")]
        for b, tip in actions:
            b.setObjectName("chip")
            if tip:
                b.setToolTip(tip)
            bar.addWidget(b)
        ml.addLayout(bar)
        texts = QSplitter(Qt.Horizontal)
        self.t_orig = QPlainTextEdit()
        self.t_orig.setReadOnly(True)
        mono = QFont("Consolas")
        mono.setStyleHint(QFont.Monospace)
        mono.setPointSize(10)
        self.t_orig.setFont(mono)
        self.t_orig.setStyleSheet("QPlainTextEdit { background:#06120a; color:#8ef5a6; }"
                                  if getattr(parent, "presentation", "") == "radioamateur" else "")
        from wefax_station.qt.tele_panel import TELE_THEMES, TeleHighlighter

        self._hl = TeleHighlighter(self.t_orig.document(), TELE_THEMES.get(getattr(parent, "presentation", ""),
                                                                           TELE_THEMES["standard"]))
        self.t_trad = QPlainTextEdit()
        self.t_trad.setReadOnly(True)
        ham = getattr(parent, "presentation", "") == "radioamateur"
        self.t_trad.setStyleSheet("QPlainTextEdit { font-family:'Segoe UI', 'Noto Sans', sans-serif; font-size:10pt; "
                                  + ("" if ham else "color:#e2e8f0; ") + "}")
        for title, w in (("Texte reçu (machine)", self.t_orig), ("Lecture en français", self.t_trad)):
            box = QWidget()
            bl = QVBoxLayout(box)
            bl.setContentsMargins(0, 0, 0, 0)
            t = QLabel(title)
            t.setStyleSheet("font-weight:bold;")
            bl.addWidget(t)
            bl.addWidget(w, 1)
            texts.addWidget(box)
        ml.addWidget(texts, 1)
        split.addWidget(main)
        side.setMinimumWidth(330)  # 2.17.1 — heure, station et contenu lisibles (colonne trop étroite chez F4NMK)
        split.setSizes([360, 880])
        lay.addWidget(split, 1)
        lay.addWidget(self.l_tech)
        self.sync_station_combo()
        self.refresh_archive()
        self.show_live()
        self.refresh_status()
        self._timer = QTimer(self)
        self._timer.timeout.connect(self.refresh_status)
        self._timer.start(2000)

    # ---------------------------------------------------------------- en haut
    def sync_station_combo(self):
        a = self.arb
        self.c_station.blockSignals(True)
        self.c_station.clear()
        self.c_station.addItems([
            f"{s['id']} ({s['freq']} kHz) · {s['station']} [{a.rtty_snr_map.get(s['id'], s['period'])}]"
            for s in RTTY_WEATHER_STATIONS
        ])
        idx = next((i for i, s in enumerate(RTTY_WEATHER_STATIONS) if s["id"] == a.active_rtty_station["id"]), 0)
        self.c_station.setCurrentIndex(idx)
        self.c_station.blockSignals(False)

    def _station_chosen(self, idx):
        from wefax_station.hybrid.scheduler import RttyItem

        if not 0 <= idx < len(RTTY_WEATHER_STATIONS):
            return
        st = RTTY_WEATHER_STATIONS[idx]
        a = self.arb
        a.active_rtty_station = st
        now = datetime.now(timezone.utc)  # 2.8.6 — choix manuel : créneau d'écoute de 15 min
        a.current_item = RttyItem(now, now + timedelta(minutes=15), "OPERATEUR", "OPERATEUR", "choix opérateur")
        a._reset_rtty_tracking()
        a.switch_to_rtty_pipeline(st, reason=f"Sélection manuelle de {st['id']} ({st['freq']} kHz)")
        self.refresh_status()

    def back_to_charts(self):
        a = self.arb
        if a.active_pipeline == "RTTY":
            a.end_rtty_and_return("Retour manuel aux cartes WEFAX")
        else:
            a.switch_to_wefax_pipeline(reason="Retour manuel aux cartes WEFAX", launch_prescan=False)
        self.refresh_status()

    def refresh_status(self, scanning_station=None):
        from wefax_station.weather.reliability import WeatherReliabilityEstimator

        a = self.arb
        try:
            _d, code, _desc, when_str, wf_fam, _ = a.get_next_wefax_countdown()
            cur_line, later = a.plan_summary(n=3)
            why = getattr(a, "last_decision", "")
            if a.current_item is not None and a.active_pipeline == "RTTY":
                self.l_sched.setText(f"En cours : {a.current_item.describe()}   ·   Ensuite : {later}")
            else:
                self.l_sched.setText(f"{cur_line}   ·   Prochains bulletins : {later}" + (f"\nAutomatisme : {why}" if why else ""))
            st = scanning_station or a.active_rtty_station
            m = a.rtty.last_metrics
            rel = WeatherReliabilityEstimator.compute_rtty_reliability(a.rtty, a.rtty_raw_buffer)
            if scanning_station is not None:
                txt, bg = f"🔍 SCAN RTTY EN COURS — mesure de {st['id']} ({st['freq']:.1f} kHz · {st['station']})…", "#1d4ed8"
            elif a.active_pipeline == "RTTY":
                if m.get("signal_compatible") and m.get("bit_clock_locked"):
                    txt = (f"🟢 SIGNAL {m.get('protocol', 'RTTY')} ACTIF SUR {st['id']} ({st['freq']:.1f} kHz) — DÉCODAGE "
                           f"({a.rtty.accepted_chars} car. | {rel['badge_text']})")
                    bg = "#15803d"
                elif m.get("signal_compatible"):
                    txt, bg = f"🟠 PORTEUSE FSK DÉTECTÉE SUR {st['id']} ({st['freq']:.1f} kHz) — validation…", "#b45309"
                else:
                    txt, bg = (f"⏳ SQUELCH FSK FERMÉ SUR {st['id']} ({st['freq']:.1f} kHz · {st['baud']:.0f} Bd / "
                               f"shift {st['shift_hz']:.0f} Hz) — en attente d'un signal RTTY valide", "#174f68")
            else:
                r = self.station.radio
                txt, bg = (f"🗺️ POSTE EN VEILLE CARTES WEFAX ({r.active_station_id} · {r.actual_freq_khz:.1f} kHz) — "
                           "bascule automatique au prochain bulletin choisi dans le plan de réception.", "#065f46")
            self.l_status.setText(txt)
            self.l_status.setStyleSheet("font-weight:bold;")
            self.l_led.setStyleSheet(f"font-size:15pt; color:{bg};")
            self.strip.setStyleSheet(f"QWidget#rxstrip {{ border:1px solid #334155; border-left:6px solid {bg}; "
                                     "border-radius:4px; }")
            self.l_tech.setText(
                f"{m.get('protocol', 'RTTY')} ({st['baud']:.0f} Bd / {st['shift_hz']:.0f} Hz · {m.get('polarity_used', 'Auto')}) | "
                f"Mark {m.get('f_mark_hz', 2125):.0f} Hz = {m.get('mark_snr_db', 0):+.1f} dB · "
                f"Space {m.get('f_space_hz', 1675):.0f} Hz = {m.get('space_snr_db', 0):+.1f} dB | {rel['badge_text']} | "
                f"Prochaine carte {wf_fam} [{code}] ({when_str})"
            )
            if self.viewing is None:
                self.l_view.setText(f"● EN DIRECT — {a.active_rtty_station['id']} · {a.active_rtty_station['freq']:.1f} kHz")
        except Exception as exc:
            self.station.report_loop_error("téléscripteur (Qt)", exc)

    # ---------------------------------------------------------------- liste des bulletins
    def refresh_archive(self):
        hours = PERIODS[self.c_period.currentIndex()][1]
        try:
            docs = [d for d in self.station.desk_documents(hours=hours) if d["kind"] != "Carte WEFAX"]
        except Exception:
            docs = []
        q = self.e_search.text().strip().upper()
        if q:
            def match(d):
                if q in f"{d['station']} {d.get('product', '')} {d.get('status', '')}".upper():
                    return True
                if len(q) < 3:
                    return False
                if d["id"] not in self._text_cache:
                    self._text_cache[d["id"]] = self.station.doc_text(d).upper()
                return q in self._text_cache[d["id"]]

            docs = [d for d in docs if match(d)]
        keep = self.viewing["id"] if self.viewing else None
        self.tree.blockSignals(True)
        self.tree.clear()
        st = self.arb.active_rtty_station
        live = QTreeWidgetItem([f"● En direct — {st['id']} {st['freq']:.1f} kHz", ""])
        live.setForeground(0, QColor("#4ade80"))
        live.setData(0, Qt.UserRole, None)
        self.tree.addTopLevelItem(live)
        today = datetime.now(timezone.utc).date()
        days = {}
        self.docs = {}
        for d in docs:
            day = d["start"].date()
            if day not in days:
                delta = (today - day).days
                name = "Aujourd'hui" if delta == 0 else ("Hier" if delta == 1 else f"{day:%d/%m}")
                it = QTreeWidgetItem([f"{name}  {day:%d/%m}", ""])
                it.setForeground(0, QColor("#fde68a"))
                self.tree.addTopLevelItem(it)
                it.setExpanded(delta <= 1 or bool(q))
                days[day] = it
            rel = d.get("rel")
            label = doc_label(d)
            item = QTreeWidgetItem([label, f"{rel:.0f} %" if rel is not None else "—"])
            up = f"{d.get('product', '')} {d.get('status', '')} {label}".upper()
            if any(w in up for w in ("GALE", "WARN", "STORM", "AVIS")):
                item.setForeground(0, QColor("#f87171"))
            elif rel is not None and rel < 40:
                item.setForeground(0, QColor("#94a3b8"))
            item.setData(0, Qt.UserRole, d["id"])
            days[day].addChild(item)
            self.docs[d["id"]] = d
            if d["id"] == keep:
                item.setSelected(True)
        self.tree.blockSignals(False)
        self.l_count.setText(f"{len(docs)} bulletin(s) sur {self.c_period.currentText()}"
                             + (f" contenant « {q.lower()} »" if q else "") + " · double-clic : ouvrir le fichier")

    def _selected(self):
        items = self.tree.selectedItems()
        if not items:
            return
        doc_id = items[0].data(0, Qt.UserRole)
        if doc_id is None:
            if items[0].text(0).startswith("●"):
                self.show_live()
            return
        self.show_document(doc_id)

    def show_document(self, doc_id):
        d = self.docs.get(doc_id)
        if d is None:
            self.c_period.setCurrentIndex(len(PERIODS) - 1)
            self.e_search.setText("")
            self.refresh_archive()
            d = self.docs.get(doc_id)
        if d is None:
            return False
        self.viewing = d
        text = self.station.doc_text(d)
        rel = d.get("rel")
        self.l_view.setText(f"📄 ARCHIVE — {d['start']:%d/%m %H:%M} UTC · {d['station']} · {d.get('product') or ''}"
                            + (f" · fiabilité {rel:.0f} %" if rel is not None else ""))
        self.l_view.setStyleSheet("color:#fde68a; font-weight:bold;")
        self.b_live.show()
        self.b_save.setEnabled(False)
        self.b_clear.setEnabled(False)
        shown = text.strip("\n")
        from wefax_station.storage.layout import second_reading_text

        orig = self._viewed_file()
        again = second_reading_text(orig) if orig is not None else None
        if again:  # 2.52.0 — à lire seulement : la synthèse et la traduction restent celles du texte décodé en direct
            shown += "\n\n" + "=" * 60 + "\n" + again[0] + "\n\n" + again[1]
        self.t_orig.setPlainText(shown)
        plain, _ = self.arb.interpret_text(clean_raw(text), f"{d['station']} {d['start']:%d/%m %H:%M} UTC", live=False)
        res = self.arb.translator.translate_preserve_critical(text)
        self._fill_translation(plain, res["translated"], keep=False)
        return True

    def show_live(self):
        self.viewing = None
        self.b_live.hide()
        self.b_save.setEnabled(True)
        self.b_clear.setEnabled(True)
        self.l_view.setStyleSheet("color:#4ade80; font-weight:bold;")
        self.t_orig.setPlainText(self.arb.rtty_raw_buffer.replace("\r", ""))
        self.t_orig.moveCursor(QTextCursor.End)
        self.translate_now()
        self.refresh_status()

    def append_live(self, chars, saved):
        """Texte reçu en direct (appelé par la vue Qt après l'arbitre)."""
        if self.viewing is None:
            bar = self.t_orig.verticalScrollBar()
            at_end = bar.value() >= bar.maximum() - 4
            self.t_orig.moveCursor(QTextCursor.End)
            self.t_orig.insertPlainText(chars.replace("\r", ""))
            if at_end:
                self.t_orig.ensureCursorVisible()
            if "\n" in chars or len(self.arb.rtty_raw_buffer) % 25 < len(chars):
                self.translate_now()
        if saved:
            self.refresh_archive()

    def translate_now(self):
        if self.viewing is not None:
            return self.show_document(self.viewing["id"])
        a = self.arb
        raw = a.rtty_raw_buffer
        res = a.translator.translate_preserve_critical(raw)
        st = a.active_rtty_station
        plain, _it = a.interpret_text(clean_raw(raw), f"{st['id']} {st['freq']:.1f} kHz", live=True)
        self._fill_translation(plain, res["translated"], keep=True)

    def _fill_translation(self, plain, translated, keep=True):
        bar = self.t_trad.verticalScrollBar()
        pos = bar.value() if keep else 0
        self.t_trad.setPlainText(
            plain + "\n\n" + "─" * 60 + "\nTRADUCTION DU BULLETIN REÇU (texte complet, dans l'ordre de réception)\n" + translated
        )
        bar.setValue(pos)

    # ---------------------------------------------------------------- actions
    def save_now(self):
        if self.viewing is not None:
            return None
        orig_p, trad_p = self.arb.save_current_rtty_bulletin(trigger_reason="Archivage manuel opérateur", manual=True)
        if orig_p:
            self.refresh_archive()
            self.station.notify_info(
                "Bulletin archivé",
                f"Bulletin original et traduction enregistrés dans :\n{orig_p.parent}\n\n• Original : {orig_p.name}\n"
                f"• Traduction : {trad_p.name}",
            )
        return orig_p

    def clear_live(self):
        if self.viewing is not None:
            return
        a = self.arb
        a.rtty_raw_buffer = ""
        a.rtty_segment = ""
        a.rtty.reset()
        self.t_orig.clear()
        self.t_trad.clear()
        self.refresh_status()

    def _viewed_file(self):
        d = self.viewing
        return next((f for f in d["files"] if f.name.endswith("_original.txt")), None) if d else None

    def open_file(self):
        f = self._viewed_file()
        if f is not None and f.exists():
            self.station.open_path(f)

    def open_dir(self):
        f = self._viewed_file()
        target = f.parent if f is not None else None
        if target is None:
            try:
                target = self.arb.workspace.reception_day_dir() / "bulletins"
            except Exception:
                return
        self.station.open_path(target)

    def report(self):
        path = self.arb.generate_adrasec_orsec_report_1click()
        from wefax_station.qt.dialogs import show_report_done

        show_report_done(self.station, path, self.parent() or self)
        return path

    def reliability_help(self):
        from wefax_station.weather.reliability import WeatherReliabilityEstimator

        self.station.notify_info("Indices de qualité et choix de la fréquence", WeatherReliabilityEstimator.HELP_TEXT_FR)


DESK_COLUMNS = ("Inclus", "Heure UTC", "Type", "Station", "kHz", "Fiabilité", "État", "Contenu")


class BulletinDeskDialog(QDialog):
    """« Bulletin météo » (2.20.4, refonte) : lecture mise en forme, texte à envoyer, réceptions, statistiques.

    F4NMK (02/12) : texte trop dense, effort pour le comprendre. L'onglet Lecture met le même texte en page
    (bandeau du niveau du jour, jauges colorées, fiches par zone) ; l'onglet Texte à envoyer garde le texte brut,
    modifiable, celui que l'on enregistre, copie, envoie par Winlink ou met dans le rapport ADRASEC.
    """

    def __init__(self, station, parent=None):
        super().__init__(parent)
        self.station = station
        self.included = set()
        self.docs = {}
        self.order = []
        self.mode = getattr(parent, "presentation", "standard")
        self.setWindowTitle("Bulletin météo — lecture, texte à envoyer, réceptions")
        self.resize(1180, 820)
        lay = QVBoxLayout(self)
        lay.setSpacing(8)
        # en-tête : titre, résumé de la compilation, niveau du jour
        head = QHBoxLayout()
        titles = QVBoxLayout()
        t = QLabel("Bulletin météo")
        t.setStyleSheet("font-size:16pt; font-weight:bold;")
        self.l_sub = QLabel("")
        self.l_sub.setStyleSheet("color:#94a3b8;")
        titles.addWidget(t)
        titles.addWidget(self.l_sub)
        head.addLayout(titles, 1)
        self.l_level = QLabel("")
        self.l_level.setStyleSheet("font-size:12pt; font-weight:bold; padding:6px 12px; border-radius:6px;")
        head.addWidget(self.l_level, 0, Qt.AlignVCenter)
        lay.addLayout(head)
        acts = FlowLayout()
        b_comp = button("⟳ Recompiler", self.compile)
        b_comp.setToolTip("Refaire le bulletin avec les réceptions cochées (onglet Réceptions)")
        b_copy = button("📋 Copier", self.copy)
        b_copy.setToolTip("Copier le texte à envoyer dans le presse-papiers")
        b_save = button("💾 Enregistrer…", self.save)
        b_save.setToolTip("Enregistrer le texte dans le dossier des bulletins du jour")
        b_rep = button("📋 " + station.report_label(), self.report)
        b_rep.setToolTip("Générer le rapport en un clic")
        b_wl = button("📡 Envoyer par Winlink…", self.send_winlink)
        b_wl.setToolTip("Copie le texte et ouvre Winlink : dans Winlink Express, nouveau message puis Ctrl+V")
        for b in (b_comp, b_copy, b_save, b_rep, b_wl):
            acts.addWidget(b)
        # 2.51.0 — l'essentiel d'abord ; le détail à la demande (gardé tant que l'application tourne)
        self.c_detail = QCheckBox("Tout le détail")
        self.c_detail.setChecked(bool(getattr(station, "_bulletin_detail", False)))
        self.c_detail.setToolTip("Décoché : l'essentiel en dix lignes. Coché : ajoute toutes les prévisions reçues, les cartes, "
                                 "les observations et la qualité de réception. Le texte copié, enregistré ou envoyé suit ce choix.")
        self.c_detail.toggled.connect(self._detail_changed)
        acts.addWidget(self.c_detail)
        lay.addLayout(acts)
        self.tabs = QTabWidget()
        # lecture : premier onglet depuis la 2.51.0
        self.view = QTextBrowser()
        self.view.setOpenExternalLinks(False)
        self.view.setStyleSheet("QTextBrowser { padding:10px 16px; }")
        self.tabs.addTab(self.view, "L'essentiel")
        # 0. 2.22.0 — les 12 prochaines heures au point de l'opérateur, message de secours, fiabilité mesurée
        page = QWidget()
        pl = QVBoxLayout(page)
        pl.setContentsMargins(0, 6, 0, 0)
        self.strip = OutlookStrip()
        pl.addWidget(self.strip, 3)
        self.l_outlook = QLabel("")
        self.l_outlook.setWordWrap(True)
        self.l_outlook.setStyleSheet("color:#94a3b8;")
        pl.addWidget(self.l_outlook)
        row = QHBoxLayout()
        msg_box = QVBoxLayout()
        t2 = QLabel("Message de secours — à lire en phonie ou à envoyer par Winlink")
        t2.setStyleSheet("font-weight:bold;")
        msg_box.addWidget(t2)
        self.msg = QPlainTextEdit()
        self.msg.setStyleSheet("font-family:Consolas, 'DejaVu Sans Mono', monospace; font-size:10pt;")
        self.msg.setMaximumHeight(150)
        msg_box.addWidget(self.msg)
        mb = FlowLayout()
        b_mc = button("📋 Copier le message", self.copy_message)
        b_mw = button("📡 Envoyer par Winlink…", self.send_message_winlink)
        b_mr = button("⟳ Recalculer", self.refresh_outlook)
        self.b_msg_copy, self.b_msg_send = b_mc, b_mw
        for b in (b_mc, b_mw, b_mr):
            mb.addWidget(b)
        msg_box.addLayout(mb)
        row.addLayout(msg_box, 3)
        led_box = QVBoxLayout()
        t3 = QLabel("Fiabilité mesurée chez vous (30 jours)")
        t3.setStyleSheet("font-weight:bold;")
        led_box.addWidget(t3)
        self.l_ledger = QLabel("")
        self.l_ledger.setWordWrap(True)
        self.l_ledger.setAlignment(Qt.AlignTop | Qt.AlignLeft)
        self.l_ledger.setToolTip("Chaque prévision est gardée puis comparée à ce qui s'est passé : votre observation "
                                 "(Réglages › Opérateur), un SYNOP / SHIP reçu à moins de 100 km, sinon un bulletin "
                                 "plus récent. Juste = force dans la plage annoncée à ±1, direction à moins de 45°.")
        led_box.addWidget(self.l_ledger, 1)
        row.addLayout(led_box, 2)
        pl.addLayout(row, 2)
        self.tabs.addTab(page, "⏱ Les 12 prochaines heures")
        # 2.38.0 — à terre, chez l'opérateur : questions simples et IA embarquée
        from wefax_station.qt.local_forecast_view import LocalForecastPanel

        self.local = LocalForecastPanel(station, self)
        self.local_tab = self.tabs.addTab(self.local, "🏠 Chez vous (IA)")
        # 2. texte à envoyer (modifiable : la lecture suit)
        self.text = QPlainTextEdit()
        self.text.setStyleSheet("font-family:Consolas, 'DejaVu Sans Mono', monospace; font-size:10pt;")
        self._render_timer = QTimer(self)
        self._render_timer.setSingleShot(True)
        self._render_timer.timeout.connect(self.render)
        self.text.textChanged.connect(lambda: self._render_timer.start(600))
        page = QWidget()
        pl = QVBoxLayout(page)
        pl.setContentsMargins(0, 0, 0, 0)
        pl.addWidget(note("Texte enregistré, copié, envoyé par Winlink ou mis dans le rapport. Vous pouvez le compléter : "
                          "la lecture suit vos modifications."))
        pl.addWidget(self.text, 1)
        self.tabs.addTab(page, "Texte à envoyer")
        # 3. réceptions
        page = QWidget()
        pl = QVBoxLayout(page)
        pl.setContentsMargins(0, 0, 0, 0)
        pl.addWidget(note("Réceptions des dernières 24 h. Cochez ce qui entre dans le bulletin, puis « Recompiler ». "
                          "Double-clic : ouvrir la carte ou le bulletin."))
        self.table = roomy(QTableWidget(0, len(DESK_COLUMNS)))
        self.table.setHorizontalHeaderLabels(DESK_COLUMNS)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.verticalHeader().setVisible(False)
        self.table.setAlternatingRowColors(True)
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeToContents)
        self.table.horizontalHeader().setSectionResizeMode(len(DESK_COLUMNS) - 1, QHeaderView.Stretch)
        self.table.itemChanged.connect(self._item_changed)
        self.table.cellDoubleClicked.connect(lambda r, _c: self.open_row(r))
        pl.addWidget(self.table, 1)
        bar = QHBoxLayout()
        bar.addWidget(button("⟳ Actualiser la liste", self.refresh))
        b_go = button("📝 Recompiler avec la sélection", lambda: (self.compile(), self.tabs.setCurrentIndex(0)))
        bar.addWidget(b_go)
        bar.addStretch(1)
        pl.addLayout(bar)
        self.tabs.addTab(page, "Réceptions (24 h)")
        # 2.34.0 — largeurs recalculées une fois l'onglet affiché : avant, la police du thème n'était pas encore
        # appliquée et « Type », « État », « kHz » étaient coupés (« Carte … », « COMP… »)
        self.tabs.currentChanged.connect(lambda _i: QTimer.singleShot(0, self.table.resizeColumnsToContents))
        # 4. statistiques
        self.stats = QPlainTextEdit()
        self.stats.setReadOnly(True)
        self.stats.setLineWrapMode(QPlainTextEdit.NoWrap)
        self.tabs.addTab(self.stats, "Statistiques")
        lay.addWidget(self.tabs, 1)
        bar = QHBoxLayout()
        bar.addStretch(1)
        bar.addWidget(button("Fermer", self.close))
        lay.addLayout(bar)
        self.refresh(first=True)
        self.compile()
        self.refresh_outlook()

    def refresh_outlook(self):
        """Frise 0 → 12 h recalculée sur tout ce qui a été reçu (sans enregistrer : la tâche périodique s'en charge)."""
        s = self.station
        arb = getattr(s, "hybrid_arbiter", None)
        if arb is None:
            return
        try:
            ol = arb.compute_outlook()
        except Exception as exc:
            self.l_outlook.setText(f"Frise non calculée : {exc!r}")
            return
        self.strip.set_outlook(ol, self.mode)
        from wefax_station.weather.outlook import emergency_message

        call = s.operator_callsign_var.get().strip().upper() if hasattr(s, "operator_callsign_var") else ""
        self.msg.setPlainText(emergency_message(ol, call, ol.get("place", "")))
        # 2.22.1 — sans position, rien à transmettre : boutons du message grisés, consigne à la place
        for b in (getattr(self, "b_msg_copy", None), getattr(self, "b_msg_send", None)):
            if b is not None:
                b.setEnabled(not ol.get("no_position"))
        if ol.get("no_position"):
            from wefax_station.weather.position import UNSET_TEXT

            self.l_outlook.setText(UNSET_TEXT)
            self.l_ledger.setText("")
            return
        n = ol.get("nearest")
        bits = []
        if n:
            age = ol.get("age_h")
            bits.append(f"Lecture des prévisions DWD reçues en RTTY à votre position ; point le plus proche : {n['place']} "
                        f"({n['dist']:.0f} km)" + (f", bulletin d'il y a {age:.0f} h" if age is not None else ""))
        if ol.get("obs"):
            o = ol["obs"]
            bits.append(f"« Maintenant » tient compte de {o['source']} ({o['time']:%H:%M} UTC)")
        else:
            bits.append("Notez votre observation (Réglages › Opérateur) : elle corrige « maintenant » et sert à mesurer la fiabilité")
        if ol.get("tendency") is not None:
            from wefax_station.weather.outlook import hpa

            bits.append(f"tendance {hpa(ol['tendency'])} hPa / 3 h ({ol['tendency_src']})")
        bits.append("valeurs en mer près de chez vous, pas un avis officiel")
        self.l_outlook.setText(" · ".join(bits) + ".")
        try:
            self.l_ledger.setText("\n".join(x.strip() for x in arb.outlook_ledger().summary_lines()))
        except Exception:
            self.l_ledger.setText("")

    def copy_message(self):
        QGuiApplication.clipboard().setText(self.msg.toPlainText())
        self.station.show_status("Message de secours copié dans le presse-papiers.")

    def send_message_winlink(self):
        self.copy_message()
        self.station.show_status("Message de secours copié : dans Winlink Express, nouveau message, puis Ctrl+V.")
        par = self.parent()
        if par is not None and hasattr(par, "open_winlink"):
            par.open_winlink()

    def refresh(self, first=False):
        s = self.station
        docs = s.desk_documents()
        self.docs = {d["id"]: d for d in docs}
        self.order = [d["id"] for d in docs]
        if first:
            self.included |= s.default_included(docs)
        self.table.blockSignals(True)
        self.table.setRowCount(len(docs))
        for r, d in enumerate(docs):
            vals = (
                "", d["start"].strftime("%d/%m %H:%M"), {"Carte WEFAX": "Carte", "Bulletin RTTY": "RTTY"}.get(d["kind"], d["kind"]),
                d["station"],
                f"{d['freq']:.1f}" if d["freq"] else "", f"{d['rel']} % {d['grade']}" if d["rel"] is not None else "—",
                str(d["status"]).capitalize(), s.doc_info(d),
            )
            for c, v in enumerate(vals):
                it = QTableWidgetItem(str(v))
                if c == 0:
                    it.setFlags(it.flags() | Qt.ItemIsUserCheckable)
                    it.setCheckState(Qt.Checked if d["id"] in self.included else Qt.Unchecked)
                if c == 5 and d["rel"] is not None:
                    it.setForeground(QColor("#22c55e" if d["rel"] >= 70 else ("#eab308" if d["rel"] >= 40 else "#ef4444")))
                self.table.setItem(r, c, it)
        self.table.blockSignals(False)
        self.table.resizeColumnsToContents()
        self.stats.setPlainText(s.desk_stats_text(docs))

    def _item_changed(self, item):
        if item.column() != 0 or not 0 <= item.row() < len(self.order):
            return
        doc_id = self.order[item.row()]
        if item.checkState() == Qt.Checked:
            self.included.add(doc_id)
        else:
            self.included.discard(doc_id)

    def _clicked(self, row, col):  # compatibilité : bascule l'inclusion d'une ligne
        if col != 0 or not 0 <= row < len(self.order):
            return
        it = self.table.item(row, 0)
        it.setCheckState(Qt.Unchecked if it.checkState() == Qt.Checked else Qt.Checked)

    def open_row(self, row):
        if not 0 <= row < len(self.order):
            return
        d = self.docs[self.order[row]]
        par = self.parent()
        if d["kind"] != "Carte WEFAX" and par is not None and hasattr(par, "open_teleprinter"):
            par.open_teleprinter(d["id"])
            return
        f = self.station.doc_file_to_open(d)
        if f is None:
            self.station.notify_info("Ouvrir", "Fichier introuvable (purgé par la rétention ?).")
        else:
            self.station.open_path(f)

    def _detail_changed(self, on):
        self.station._bulletin_detail = bool(on)
        self.compile()

    def compile(self):
        docs = [d for d in self.docs.values() if d["id"] in self.included]
        obs = dict(self.station.__dict__.get("_qt_obs") or {})
        self.text.blockSignals(True)
        self.text.setPlainText(self.station.compose_desk_bulletin(docs, obs, detail=self.c_detail.isChecked()))
        self.text.blockSignals(False)
        n_txt = sum(1 for d in docs if d["kind"] != "Carte WEFAX")
        self.l_sub.setText(f"Compilé à {datetime.now(timezone.utc):%H:%M} UTC · {n_txt} bulletin(s) texte · "
                           f"{len(docs) - n_txt} carte(s) · onglet Réceptions pour changer la sélection")
        self.render()

    def render(self):
        from wefax_station.qt.bulletin_view import LEVEL_COLORS, LEVEL_WORDS, bulletin_html, gauge_level

        text = self.text.toPlainText()
        bar = self.view.verticalScrollBar().value()
        self.view.setHtml(bulletin_html(text, self.mode))
        self.view.verticalScrollBar().setValue(bar)
        line = next((ln for ln in text.split("\n") if gauge_level(ln)), "")  # la première jauge : celle de L'ESSENTIEL
        lvl = gauge_level(line)
        if lvl:
            self.l_level.setText(f"{lvl}/4 · {LEVEL_WORDS[lvl]}")
            self.l_level.setStyleSheet(f"font-size:12pt; font-weight:bold; padding:6px 12px; border-radius:6px; "
                                       f"color:#0b1120; background:{LEVEL_COLORS[lvl]};")
        else:
            self.l_level.setText("Pas de prévision pour votre secteur")
            self.l_level.setStyleSheet("font-size:11pt; padding:6px 12px; border-radius:6px; color:#94a3b8; "
                                       "border:1px solid #334155;")

    def copy(self):
        QGuiApplication.clipboard().setText(self.text.toPlainText())
        self.station.show_status("Bulletin copié dans le presse-papiers.")

    def save(self, path=None):
        s = self.station
        if path is None:
            path, _ = QFileDialog.getSaveFileName(self, "Enregistrer le bulletin", str(s.bulletin_save_dir() / s.default_bulletin_name()), "Texte (*.txt)")
        if path:
            return s.save_bulletin_file(path, self.text.toPlainText())
        return False

    def send_winlink(self):
        """Le texte part par une liaison texte : on le copie et on ouvre la fenêtre Winlink."""
        self.copy()
        self.station.show_status("Bulletin copié : dans Winlink Express, nouveau message, puis Ctrl+V dans le corps.")
        par = self.parent()
        if par is not None and hasattr(par, "open_winlink"):
            par.open_winlink()

    def report(self):
        s = self.station
        path = s.hybrid_arbiter.generate_adrasec_orsec_report_1click()
        from wefax_station.qt.dialogs import show_report_done

        show_report_done(s, path, self.parent() or self)
        return path

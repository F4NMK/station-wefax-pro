"""Réglages de la version Qt (2.17.0) : Radio, Image, Opérateur & observations, Plan de réception.

Mêmes commandes que la version Tkinter : chaque bouton appelle la logique commune (liaison radio, réception,
socle, app/station_actions.py). Les préférences sont enregistrées après chaque changement.
"""

from datetime import datetime, timezone

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (
    QButtonGroup,
    QCheckBox,
    QComboBox,
    QDateTimeEdit,
    QDialog,
    QFileDialog,
    QFormLayout,
    QGridLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QScrollArea,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from wefax_station.qt.dialogs import StationTable, button, note, station_buttons

NOT_SET = "Non renseigné"
SKY_VALUES = [NOT_SET, "Dégagé", "Nuageux", "Couvert", "Pluie", "Averses", "Orage", "Brouillard"]


def toggle(text, checked, fn, tip=""):
    b = QPushButton(text)
    b.setCheckable(True)
    b.setChecked(bool(checked))
    b.clicked.connect(lambda _=False: fn())
    if tip:
        b.setToolTip(tip)
    return b


def segmented(options, current, fn):
    """Boutons exclusifs (P.AMP, filtre FI…) : [(valeur, libellé)]."""
    row = QHBoxLayout()
    group = QButtonGroup(row)
    group.setExclusive(True)
    for value, label in options:
        b = QPushButton(label)
        b.setCheckable(True)
        b.setChecked(value == current)
        group.addButton(b, int(value))
        row.addWidget(b)
    group.idClicked.connect(fn)
    return row, group


def scrolled(widget):
    area = QScrollArea()
    area.setWidgetResizable(True)
    area.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)  # tout tient en largeur (textes repliés)
    area.setWidget(widget)
    return area


class Fold(QWidget):
    """2.34.0 — section repliable : titre cliquable, contenu caché tant qu'on n'en a pas besoin."""

    opened = {}  # état gardé pendant la séance : {titre: ouvert}

    def __init__(self, box, title, is_open):
        super().__init__()
        self.title, self.box = title, box
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(2)
        self.head = QPushButton()
        self.head.setStyleSheet("QPushButton { text-align:left; padding:6px 8px; font-weight:bold; }")
        self.head.clicked.connect(self.toggle)
        box.setTitle("")
        lay.addWidget(self.head)
        lay.addWidget(box)
        self.set_open(self.opened.get(title, is_open))

    def set_open(self, on):
        self.is_open = bool(on)
        self.box.setVisible(self.is_open)
        self.head.setText(("▾  " if self.is_open else "▸  ") + self.title)

    def toggle(self):
        self.set_open(not self.is_open)
        self.opened[self.title] = self.is_open


class SettingsDialog(QDialog):
    TABS = ("RADIO", "IMAGE", "METEO", "PLAN")

    def __init__(self, station, parent=None, tab="RADIO"):
        super().__init__(parent)
        self.station = station
        self.setWindowTitle("Réglages — Radio / Image / Opérateur / Plan de réception")
        self.resize(900, 760)
        lay = QVBoxLayout(self)
        self.tabs = QTabWidget()
        self.tabs.addTab(scrolled(self._tab_radio()), "1 · Radio")
        self.tabs.addTab(scrolled(self._tab_image()), "2 · Image")
        self.tabs.addTab(scrolled(self._tab_operator()), "3 · Opérateur && observations")
        self.tabs.addTab(scrolled(self._tab_plan()), "4 · Plan de réception")
        self._fold_sections()
        lay.addWidget(self.tabs, 1)
        bar = QHBoxLayout()
        bar.addStretch(1)
        bar.addWidget(button("Fermer", self.close))
        lay.addLayout(bar)
        self.select(tab)
        self._timer = QTimer(self)
        self._timer.timeout.connect(self.sync)
        self._timer.start(2000)

    def _fold_sections(self):
        """2.34.0 — réglages allégés : les sections facultatives ou automatiques sont repliées, sauf si elles servent.
        Aucun réglage n'est supprimé."""
        plan = getattr(getattr(self.station, "hybrid_arbiter", None), "plan", None) or {}
        rules = (
            ("Second récepteur", self.k_rx2.isChecked()),
            ("📡 Décodage 120 lpm", False),
            ("Vigilance ou alerte", self.c_vig.currentIndex() > 0),
            ("Station météo de l'opérateur", self.k_ws.isChecked()),
            ("Secteur à couvrir", False),
            ("Veille APRS", False),
            ("Stations texte", False),
            ("Stations, fréquences et dernière mesure", False),
            ("Prochains bulletins planifiés", True),
        )
        self.folds = {}
        for box in self.tabs.findChildren(QGroupBox):
            title = box.title()
            rule = next((r for r in rules if title.startswith(r[0])), None)
            parent = box.parentWidget()
            lay = parent.layout() if parent is not None else None
            i = lay.indexOf(box) if lay is not None else -1
            if rule is None or i < 0:
                continue
            lay.takeAt(i)
            note_ = ""
            if rule[0] == "Veille APRS":
                note_ = " — active" if plan.get("aprs_veille") else " — désactivée"
            elif rule[0] == "Secteur à couvrir":
                note_ = " — défini" if plan.get("secteurs") else " — cercle autour de la position"
            elif rule[0] == "📡 Décodage 120 lpm":
                note_ = " — automatique"
            fold = Fold(box, title + note_, rule[1])
            lay.insertWidget(i, fold)
            self.folds[rule[0]] = fold

    def select(self, tab):
        self.tabs.setCurrentIndex(self.TABS.index(tab) if tab in self.TABS else 0)

    def _save(self):
        try:
            self.station.save_preferences()
        except Exception as exc:
            self.station.log_event(f"Préférences non enregistrées : {exc!r}")

    # ------------------------------------------------------------------ Radio
    def _tab_radio(self):
        s = self.station
        page = QWidget()
        lay = QVBoxLayout(page)
        box = QGroupBox("🔌 Poste HF (Icom / Yaesu) et entrée audio USB")
        g = QGridLayout(box)
        g.addWidget(button("▶ AUTO-CONNEXION (CAT + USB-D + audio)", s._run_auto_detect_cat_and_audio, "#1d4ed8"), 0, 0, 1, 3)
        self.b_cat = toggle("Liaison CAT", s.radio.port_open, s._toggle_manual_cat)
        g.addWidget(self.b_cat, 0, 3)
        from wefax_station.radio.controller import UnifiedRadioController

        cat = s.cat_settings()
        g.addWidget(QLabel("Modèle :"), 1, 0)
        self.c_proto = QComboBox()
        self.c_proto.addItems(UnifiedRadioController.PROTOCOLS)
        self.c_proto.setCurrentText(cat.get("protocol") or UnifiedRadioController.PROTOCOLS[-1])
        self.c_proto.currentTextChanged.connect(lambda v: s.show_cat_settings(protocol=v))
        g.addWidget(self.c_proto, 1, 1, 1, 3)
        g.addWidget(QLabel("Port :"), 2, 0)
        self.c_port = QComboBox()
        self.c_port.setEditable(True)
        self._fill_ports()
        self.c_port.currentTextChanged.connect(lambda v: s.show_cat_settings(port=v))
        g.addWidget(self.c_port, 2, 1)
        g.addWidget(button("🔄 Ports", lambda: (s._refresh_com_ports_list(), self._fill_ports())), 2, 2)
        self.c_baud = QComboBox()
        self.c_baud.addItems(["4800", "9600", "19200", "38400", "115200"])
        self.c_baud.setCurrentText(str(cat.get("baud", 19200)))
        self.c_baud.currentTextChanged.connect(lambda v: s.show_cat_settings(baud=v))
        g.addWidget(self.c_baud, 2, 3)
        g.addWidget(QLabel("Adresse CI-V :"), 3, 0)
        self.e_civ = QLineEdit(str(cat.get("civ", "A4")))
        self.e_civ.setMaxLength(2)
        self.e_civ.editingFinished.connect(lambda: s.show_cat_settings(civ=self.e_civ.text().strip().upper() or "A4"))
        g.addWidget(self.e_civ, 3, 1)
        g.addWidget(QLabel("Audio RX :"), 4, 0)
        self.c_audio = QComboBox()
        self._fill_audio()
        self.c_audio.activated.connect(lambda _i: self._audio_chosen())
        g.addWidget(self.c_audio, 4, 1, 1, 2)
        g.addWidget(button("🎙️ Audio du poste", lambda: (s._auto_connect_ic705_audio(), self._fill_audio())), 4, 3)
        lay.addWidget(box)

        box = QGroupBox("🛡️ Étage RF et filtre FI (USB-D)")
        v = QVBoxLayout(box)
        v.addWidget(QLabel("Préamplificateur"))
        row, self.g_preamp = segmented(((0, "P.AMP 0 (IPO)"), (1, "P.AMP 1"), (2, "P.AMP 2")), s.radio.actual_preamp, s._set_rf_preamp)
        v.addLayout(row)
        v.addWidget(QLabel("Filtre FI"))
        fil = 3 if "3" in str(s.radio.actual_filter_str) else (2 if "2" in str(s.radio.actual_filter_str) else 1)
        row, self.g_filter = segmented(((1, "FIL1 (large 3,0 k)"), (2, "FIL2 (2,4 k)"), (3, "FIL3 (étroit)")), fil, s._on_if_filter_changed)
        v.addLayout(row)
        v.addWidget(QLabel("AGC du poste pendant les cartes (les bulletins restent en FAST)"))
        row, self.g_agc = segmented(((2, "MID (conseillé : fading, orages)"), (1, "FAST (pour comparer)")),
                                    1 if str(s.chart_agc_var.get()) == "FAST" else 2,
                                    lambda i: s._set_chart_agc("FAST" if i == 1 else "MID"))
        v.addLayout(row)
        row = QHBoxLayout()
        self.b_att = toggle("ATTÉNUATEUR (−20 dB)", s.radio.actual_att, s._toggle_rf_att)
        self.b_autorf = toggle("AUTO RF (P.AMP + ATT)", s.auto_rf_loop_active, lambda: (s._toggle_auto_rf_loop(), self._save()))
        self.b_gain = toggle("GAIN RF AUTO (essais mesurés)", getattr(s, "auto_rf_gain_active", False), s._toggle_auto_rf_gain)
        for b in (self.b_att, self.b_autorf, self.b_gain):
            row.addWidget(b)
        v.addLayout(row)
        row = QHBoxLayout()  # 2.48.0
        self.b_tuner = toggle("ACCORDEUR EN BYPASS À LA CONNEXION (Icom)", getattr(s, "tuner_bypass_active", True),
                              lambda: (s._toggle_tuner_bypass(), self._save()))
        self.b_tuner.setToolTip("Accordé sur une autre bande, un accordeur affaiblit la réception. À chaque connexion, l'application lit "
                                "son état et l'arrête s'il est en marche. Remettez-le en service avant d'émettre.")
        row.addWidget(self.b_tuner)
        row.addStretch(1)
        v.addLayout(row)
        lay.addWidget(box)

        box = QGroupBox("🌐 Fréquences WEFAX, scan et comportement")
        v = QVBoxLayout(box)
        row = QHBoxLayout()
        self.b_daynight = toggle("VEILLE JOUR / NUIT UTC", s.auto_day_night_active, self._toggle_daynight)
        row.addWidget(self.b_daynight)
        row.addWidget(button("▶ SCANNER LES FRÉQUENCES WEFAX", s._trigger_carrier_scan, "#1d4ed8"))
        row.addWidget(button("📋 Résultats / choisir la fréquence…", lambda: self.parent().open_stations() if self.parent() else None))
        v.addLayout(row)
        form = QFormLayout()
        self.c_qsy = QComboBox()
        from wefax_station.app.station_actions import QSY_POLICIES, WEB_WEATHER_CHARTS

        self.c_qsy.addItems(QSY_POLICIES)
        self.c_qsy.setCurrentText(s.qsy_policy.get())
        self.c_qsy.currentTextChanged.connect(lambda v: (s.qsy_policy.set(v), self._save()))
        form.addRow("Nouveau scan quand le signal se perd :", self.c_qsy)
        self.k_sleep = QCheckBox("Empêcher la mise en veille de l'ordinateur")
        self.k_sleep.setChecked(bool(s.prevent_sleep.get()))
        self.k_sleep.toggled.connect(lambda on: (s.prevent_sleep.set(bool(on)), self._save()))
        form.addRow(self.k_sleep)
        planner = getattr(s, "schedule_planner", None)
        self.k_net = QCheckBox("Autoriser l'accès Internet (horaires officiels, cartes Web)")
        self.k_net.setChecked(not getattr(planner, "network_cut_off_manual", False))
        self.k_net.toggled.connect(self._net_toggled)
        form.addRow(self.k_net)
        row = QHBoxLayout()
        self.c_web = QComboBox()
        self.c_web.addItems(list(WEB_WEATHER_CHARTS))
        row.addWidget(self.c_web, 1)
        row.addWidget(button("🌐 Télécharger la carte Web", lambda: s.download_web_chart(self.c_web.currentText()), "#059669"))
        form.addRow("Carte Internet (consultation) :", row)
        v.addLayout(form)
        lay.addWidget(box)
        lay.addWidget(self._second_rx_box())
        lay.addStretch(1)
        return page

    # ------------------------------------------------------------------ second récepteur SDR (2.30.0)
    def _second_rx_box(self):
        from wefax_station.radio.second_rx import ROLES

        s = self.station
        rx = s.second_receiver()
        c = rx.cfg
        box = QGroupBox("Second récepteur (SDR, option) : deuxième copie des cartes ou veille APRS")
        form = QFormLayout(box)
        self.k_rx2 = QCheckBox("Utiliser un second récepteur")
        self.k_rx2.setChecked(bool(c.get("active")))
        form.addRow(self.k_rx2)
        self.c_rx2_role = QComboBox()
        for key, label in ROLES.items():
            self.c_rx2_role.addItem(label, key)
        self.c_rx2_role.setCurrentIndex(max(0, self.c_rx2_role.findData(c.get("role", "soeur"))))
        form.addRow("Rôle", self.c_rx2_role)
        self.c_rx2_audio = QComboBox()
        self.c_rx2_audio.setEditable(True)
        try:
            from wefax_station.deps import HAS_AUDIO, sd

            names = [d["name"] for d in sd.query_devices() if d.get("max_input_channels", 0) > 0] if HAS_AUDIO else []
        except Exception:
            names = []
        self.c_rx2_audio.addItems(names)
        self.c_rx2_audio.setCurrentText(str(c.get("audio") or ""))
        form.addRow("Entrée audio (câble virtuel du SDR)", self.c_rx2_audio)
        self.c_rx2_ctl = QComboBox()
        self.c_rx2_ctl.addItem("aucune (fréquence réglée à la main sur le SDR)", "aucun")
        self.c_rx2_ctl.addItem("rigctl (SDR++ « Rigctl Server », GQRX « Remote control », rigctld)", "rigctl")
        self.c_rx2_ctl.setCurrentIndex(max(0, self.c_rx2_ctl.findData(c.get("controle", "aucun"))))
        form.addRow("Commande de fréquence", self.c_rx2_ctl)
        row = QHBoxLayout()
        self.e_rx2_host = QLineEdit(str(c.get("hote", "127.0.0.1")))
        self.e_rx2_port = QLineEdit(str(c.get("port", 4532)))
        self.e_rx2_port.setMaximumWidth(70)
        self.e_rx2_manual = QLineEdit(f"{float(c.get('freq_manuelle_khz') or 0):.1f}")
        self.e_rx2_manual.setMaximumWidth(90)
        for label, w in (("Hôte", self.e_rx2_host), ("Port", self.e_rx2_port),
                         ("Porteuse réglée à la main (kHz)", self.e_rx2_manual)):
            row.addWidget(QLabel(label))
            row.addWidget(w)
        form.addRow(row)
        self.l_rx2 = note(s.second_rx_status())
        row = QHBoxLayout()
        row.addWidget(button("Tester", self._rx2_test))
        row.addWidget(button("💾 Enregistrer", self._rx2_save, "#047857"))
        row.addStretch(1)
        form.addRow(row)
        form.addRow(self.l_rx2)
        form.addRow(note(
            "1. Un SDR qui couvre la bande : HF 2 à 14 MHz pour une fréquence sœur (RTL-SDR v3 en échantillonnage "
            "direct, Airspy HF+, SDRplay…) ou 144,800 MHz pour l'APRS, avec son antenne. 2. Son logiciel (SDR++, "
            "SDR#, GQRX) : USB 2,8 kHz (FM 12 kHz pour l'APRS), sortie audio vers un câble virtuel (VB-CABLE). 3. Ici : "
            "l'entrée « CABLE Output » ; commande rigctl si le logiciel la propose (la station choisit alors la "
            "fréquence sœur), sinon la porteuse réglée à la main (ex. 7880.0). La copie du SDR est décodée à la fin "
            "de chaque carte et fusionnée avec celle du poste. Le poste principal n'est jamais touché."))
        return box

    def _rx2_values(self):
        return dict(active=self.k_rx2.isChecked(), role=self.c_rx2_role.currentData(),
                    audio=self.c_rx2_audio.currentText().strip(), controle=self.c_rx2_ctl.currentData(),
                    hote=self.e_rx2_host.text().strip() or "127.0.0.1", port=int(self.e_rx2_port.text() or 4532),
                    freq_manuelle_khz=float(self.e_rx2_manual.text().replace(",", ".") or 0))

    def _rx2_save(self):
        try:
            vals = self._rx2_values()
            self.station.second_receiver().configure(**vals)
        except ValueError as exc:
            self.station.notify_warning("Second récepteur", f"Valeur refusée : {exc}")
            return
        self.station.log_event("📻 Second récepteur : " + ("activé" if vals["active"] else "désactivé")
                               + f" (rôle {vals['role']}, entrée « {vals['audio']} »).")
        self.l_rx2.setText("Enregistré : pris en compte dans les 10 s. " + self.station.second_rx_status())

    def _rx2_test(self):
        from wefax_station.radio.second_rx import RigctlClient

        try:
            vals = self._rx2_values()
        except ValueError as exc:
            self.l_rx2.setText(f"❌ {exc}")
            return
        out = []
        if vals["controle"] == "rigctl":
            try:
                f = RigctlClient(vals["hote"], vals["port"]).get_freq()
                out.append(f"✅ rigctl répond : {f / 1000:.1f} kHz" if f else "⚠️ rigctl répond sans fréquence")
            except OSError as exc:
                out.append(f"❌ rigctl {vals['hote']}:{vals['port']} : {exc}")
        out.append(self.station.second_rx_status())
        self.l_rx2.setText(" · ".join(out))

    def _fill_ports(self):
        s = self.station
        ports = list(s.__dict__.get("_qt_com_ports") or [])
        if not ports:
            try:
                import serial.tools.list_ports

                ports = [p.device for p in serial.tools.list_ports.comports()]
            except Exception:
                ports = []
        cur = s.cat_settings().get("port") or (ports[0] if ports else "COM14")
        self.c_port.blockSignals(True)
        self.c_port.clear()
        self.c_port.addItems(ports or ["COM14", "COM5", "COM3"])
        self.c_port.setCurrentText(cur)
        self.c_port.blockSignals(False)
        s.show_cat_settings(port=cur)

    def _fill_audio(self):
        s = self.station
        try:
            names = s._enumerate_audio_input_devices()
        except Exception:
            names = ["SIMU : Décodeur Synthétique Interne"]
        self.c_audio.blockSignals(True)
        self.c_audio.clear()
        self.c_audio.addItems(names)
        cur = s.audio_device_selection()
        if cur in names:
            self.c_audio.setCurrentText(cur)
        self.c_audio.blockSignals(False)

    def _audio_chosen(self):
        s = self.station
        s.select_audio_device(self.c_audio.currentText())
        s._on_audio_device_selected()
        self._save()

    def _toggle_daynight(self):
        self.station.auto_day_night_active = not self.station.auto_day_night_active

    def _net_toggled(self, on):
        planner = getattr(self.station, "schedule_planner", None)
        if planner is not None:
            planner.set_manual_network_cutoff(not on)
            self.station._sync_ui_from_hardware()

    # ------------------------------------------------------------------ Image
    def _tab_image(self):
        s = self.station
        page = QWidget()
        lay = QVBoxLayout(page)
        box = QGroupBox("Orientation et géométrie")
        row = QHBoxLayout(box)
        par = self.parent()
        row.addWidget(button("↶ 90°", lambda: s.rotate_view(-1)))
        row.addWidget(button("↷ 90°", lambda: s.rotate_view(1)))
        row.addWidget(button("⚡ Recaler maintenant (marge et inclinaison)", lambda: par.auto_geometry() if par else None))
        row.addWidget(button("Corriger la carte affichée…", lambda: par.geometry_dialog() if par else None))
        row.addStretch(1)
        lay.addWidget(box)

        box = QGroupBox("📡 Décodage 120 lpm, début / fin de carte, sauvegarde")
        g = QGridLayout(box)
        self.b_rx = toggle("DÉCODAGE 120 lpm (ARMÉ)", s.rx_decoding_active, s._toggle_rx_decoding)
        items = [
            self.b_rx,
            toggle("AUTO START / STOP APT", s.apt_auto_start_active, lambda: (s._toggle_apt_auto(), self._save())),
            toggle("CONDITIONNEUR HF && ANTI-QSB", s.upstream_hf_cond_active, lambda: (s._toggle_upstream_hf_cond(), self._save())),
            toggle("AUTO-MARGE EN DÉBUT DE CARTE", s.auto_margin_once_active, lambda: (s._toggle_auto_margin_once(), self._save())),
            toggle("BLANKER QRN AMONT", s.qrn_blanker_var.get(), lambda: (s._toggle_qrn_blanker(), self._save())),
            toggle("AUTO-SAVE PNG EN FIN DE CARTE", s.auto_save_png_active, lambda: (s._toggle_auto_save_png(), self._save())),
        ]
        for i, b in enumerate(items):
            g.addWidget(b, i // 2, i % 2)
        g.addWidget(button("🆕 Feuille vierge", self._blank_sheet), 3, 0)
        lay.addWidget(box)

        box = QGroupBox("✨ Netteté, restauration et affichage")
        v = QVBoxLayout(box)
        row = QHBoxLayout()
        row.addWidget(QLabel("Netteté à la réception :"))
        self.g_sharp = QButtonGroup(box)
        for i, (val, label) in enumerate((("AUTO", "Auto"), ("DETAIL", "Détail"), ("ROBUSTE", "Robuste"))):
            b = QPushButton(label)
            b.setCheckable(True)
            b.setChecked(s._sharpness_mode() == val)
            b.setProperty("value", val)
            self.g_sharp.addButton(b, i)
            row.addWidget(b)
        self.g_sharp.buttonClicked.connect(lambda b: (s.sharpness_var.set(b.property("value")), s._apply_sharpness(), self._save()))
        row.addStretch(1)
        v.addLayout(row)
        row = QHBoxLayout()
        row.addWidget(QLabel("Copie compacte Winlink :"))
        self.g_wl = QButtonGroup(box)
        for i, (val, label) in enumerate((("OFF", "Non"), ("FULL", "Pleine largeur"), ("1200", "1200 px"))):
            b = QPushButton(label)
            b.setCheckable(True)
            b.setChecked(str(s.winlink_copy_var.get()).upper() == val)
            b.setProperty("value", val)
            self.g_wl.addButton(b, i)
            row.addWidget(b)
        self.g_wl.buttonClicked.connect(lambda b: (s.winlink_copy_var.set(b.property("value")), s._apply_winlink_copy(), self._save()))
        row.addStretch(1)
        v.addLayout(row)
        self.b_bp = toggle(
            "Anti-QRM automatique (filtre seulement si une station voisine déborde sur la carte)",
            getattr(s, "wefax_bandpass_active", False), lambda: (s._toggle_wefax_bandpass(), self._save()),
        )
        v.addWidget(self.b_bp)
        row = QHBoxLayout()
        for label, var in (("Lissage conservateur", "fft_notch_var"), ("Fond blanchi et contraste (renfort si bruité)", "tensor_var"),
                           ("Binarisation forte (avancé)", "adapt_bin_var")):
            row.addWidget(toggle(label, getattr(s, var).get(), lambda var=var: self._restoration(var)))
        v.addLayout(row)
        # 2.27.3 — bandes noyées dans le bruit (cartes de nuit) fondues dans un gris calme
        v.addWidget(toggle("Affichage calme des bandes noyées dans le bruit (cartes de nuit)",
                           s.calm_bands_var.get(), lambda: self._restoration("calm_bands_var")))
        row = QHBoxLayout()
        row.addWidget(QLabel("Image affichée :"))
        self.g_disp = QButtonGroup(box)
        for i, (val, label) in enumerate((("PROCESSED", "Restaurée"), ("RAW", "Brute (décodée)"))):
            b = QPushButton(label)
            b.setCheckable(True)
            b.setChecked(getattr(s, "display_mode", "PROCESSED") == val)
            b.setProperty("value", val)
            self.g_disp.addButton(b, i)
            row.addWidget(b)
        self.g_disp.buttonClicked.connect(lambda b: s.show_display_mode(b.property("value")))
        row.addStretch(1)
        v.addLayout(row)
        v.addWidget(button("⭐ Rétablir les réglages optimaux", lambda: (s._apply_optimal_defaults_preset(), self._save())))
        lay.addWidget(box)
        lay.addStretch(1)
        return page

    def _restoration(self, var):
        self.station.toggle_restoration(var)  # 2.17.2 : logique commune (app/station_actions.py)

    def _blank_sheet(self):
        s = self.station
        if s.rx_current_line > 25 and not s.ask_yes_no("Feuille vierge", "Une carte est en cours : l'abandonner ?"):
            return
        s._reset_blank_rx_sheet()
        s.refresh_image_view()

    # ------------------------------------------------------------------ Opérateur & observations
    def _tab_operator(self):
        s = self.station
        page = QWidget()
        lay = QVBoxLayout(page)
        box = QGroupBox("Opérateur et signature")
        form = QFormLayout(box)
        self.e_call = QLineEdit(s.operator_callsign_var.get())
        self.e_call.editingFinished.connect(self._callsign_changed)
        form.addRow("Indicatif opérateur", self.e_call)
        self.e_zone = QLineEdit(s.zone_var.get())
        self.e_zone.editingFinished.connect(lambda: (s.zone_var.set(self.e_zone.text().strip()), self._save()))
        form.addRow("Secteur / commune", self.e_zone)
        self.k_adrasec = QCheckBox("Membre ADRASEC (rapports au format cellule ORSEC / ADRASEC)")
        self.k_adrasec.setChecked(bool(s.adrasec_var.get()))
        self.k_adrasec.toggled.connect(lambda on: (s.adrasec_var.set(bool(on)), s.show_adrasec_mode(), self._save()))
        form.addRow(self.k_adrasec)
        row = QHBoxLayout()
        self.lbl_logo = QLabel("Logo personnel" if s.custom_logo_pil is not None else "Logo de l'application")
        row.addWidget(self.lbl_logo)
        row.addWidget(button("Charger un logo…", self._choose_logo))
        row.addWidget(button("Logo de l'application", self._remove_logo))
        row.addStretch(1)
        form.addRow("Logo du cartouche", row)
        # 2.20.0 — logo de la façade radioamateur (à côté de l'horloge)
        row2 = QHBoxLayout()
        self.c_face_logo = QComboBox()
        modes = s.FACE_LOGO_MODES
        self.c_face_logo.addItems([label for _k, label in modes])
        cur = str(getattr(s, "face_logo_mode", "auto"))
        self.c_face_logo.setCurrentIndex(next((i for i, (k, _l) in enumerate(modes) if k == cur), 0))
        self.c_face_logo.setToolTip("Automatique : logo personnel s'il est chargé, sinon ADRASEC pour un membre, "
                                    "sinon aucun logo")
        self.c_face_logo.currentIndexChanged.connect(self._face_logo_changed)
        row2.addWidget(self.c_face_logo)
        b_adr = button("Charger le logo ADRASEC…", self._choose_adrasec_logo)
        b_adr.setToolTip("Fichier du logo de votre ADRASEC (PNG ou JPG). Sans fichier, une plaque « ADRASEC » est "
                         "affichée.")
        row2.addWidget(b_adr)
        row2.addStretch(1)
        form.addRow("Logo de la façade radioamateur", row2)
        lay.addWidget(box)

        from wefax_station.weather.nowcast import (
            OPERATOR_BFT_VALUES,
            OPERATOR_SEA_VALUES,
            OPERATOR_TENDENCY_VALUES,
            OPERATOR_WIND_DIR_VALUES,
        )

        obs = s.__dict__.setdefault("_qt_obs", {"Date UTC": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")})
        box = QGroupBox("Observations locales datées (partie C du bulletin, situation et prévision 3-6 h)")
        form = QFormLayout(box)
        self.obs_fields = {}
        for key in ("Date UTC", "Pression hPa", "Température °C", "Humidité %"):
            e = QLineEdit(str(obs.get(key, "")))
            e.textChanged.connect(lambda v, k=key: obs.__setitem__(k, v.strip()))
            form.addRow(key, e)
            self.obs_fields[key] = e
        for key, values in (("Tendance 3 h", OPERATOR_TENDENCY_VALUES), ("Vent", OPERATOR_WIND_DIR_VALUES),
                            ("Force du vent", OPERATOR_BFT_VALUES), ("Mer", OPERATOR_SEA_VALUES), ("Ciel", SKY_VALUES)):
            c = QComboBox()
            c.addItems(list(values))
            c.setCurrentText(obs.get(key) or NOT_SET)
            obs.setdefault(key, c.currentText())
            c.currentTextChanged.connect(lambda v, k=key: obs.__setitem__(k, v))
            form.addRow(key + (" (direction)" if key == "Vent" else ""), c)
            self.obs_fields[key] = c
        row = QHBoxLayout()
        row.addWidget(button("Heure actuelle", lambda: self.obs_fields["Date UTC"].setText(datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC"))))
        row.addWidget(button("Ouvrir Météo && bulletin ▸", lambda: self.parent().open_bulletin_desk() if self.parent() else None, "#1d4ed8"))
        row.addStretch(1)
        form.addRow(row)
        lay.addWidget(box)
        lay.addWidget(self._vigilance_box())
        lay.addWidget(self._weather_station_box())
        lay.addStretch(1)
        return page

    # ------------------------------------------------------------------ 2.29.0 : vigilance, station météo
    VIGILANCE_COLORS = ("Non renseignée", "Verte", "Jaune", "Orange", "Rouge")

    def _vigilance_box(self):
        """2.31.0 — vigilance enregistrée avec sa fin de validité (configuration/vigilance_operateur.json) : elle n'est
        reprise dans les bulletins que tant qu'elle est valable."""
        from PySide6.QtCore import QDateTime, QTimeZone

        s = self.station
        vig = s.vigilance_record()
        box = QGroupBox("Vigilance ou alerte officielle en cours sur le secteur (recopiée par l'opérateur)")
        form = QFormLayout(box)
        self.c_vig = QComboBox()
        self.c_vig.addItems(list(self.VIGILANCE_COLORS))
        self.c_vig.setCurrentText(vig.get("couleur") or self.VIGILANCE_COLORS[0])
        form.addRow("Couleur", self.c_vig)
        self.e_vig = QLineEdit(vig.get("phenomenes", ""))
        self.e_vig.setPlaceholderText("ex. pluie-inondation, vent violent, orages, vagues-submersion")
        form.addRow("Phénomènes", self.e_vig)
        self.e_vig_src = QLineEdit(vig.get("source", ""))
        self.e_vig_src.setPlaceholderText("ex. Préfecture, bulletin du 19/12 à 8h47")
        form.addRow("Source et heure", self.e_vig_src)
        self.d_vig_end = QDateTimeEdit()
        self.d_vig_end.setCalendarPopup(True)
        self.d_vig_end.setDisplayFormat("dd/MM/yyyy HH:mm")
        fin = vig.get("fin_utc")
        q = QDateTime.fromString(fin[:16], "yyyy-MM-ddTHH:mm") if fin else QDateTime()
        if q.isValid():
            q.setTimeZone(QTimeZone.utc())
            self.d_vig_end.setDateTime(q.toLocalTime())
        else:
            self.d_vig_end.setDateTime(QDateTime.currentDateTime().addSecs(24 * 3600))
        form.addRow("Valable jusqu'au (heure du PC)", self.d_vig_end)
        row = QHBoxLayout()
        row.addWidget(button("💾 Enregistrer la vigilance", self._vig_save, "#047857"))
        row.addWidget(button("Effacer", self._vig_clear))
        row.addStretch(1)
        form.addRow(row)
        self.l_vig = note(self._vig_state())
        form.addRow(self.l_vig)
        form.addRow(note("Reprise telle quelle en tête du bulletin ADRASEC, distincte des calculs du logiciel, et seulement "
                         "jusqu'à la fin de validité indiquée : une alerte expirée n'est plus reprise (le journal le dit). "
                         "Le logiciel ne lit pas la vigilance lui-même (pas d'Internet en situation de crise)."))
        return box

    def _vig_state(self):
        s = self.station
        rec, cur = s.vigilance_record(), s.operator_vigilance()
        if cur:
            return f"✅ Reprise dans les bulletins jusqu'au {cur['fin_txt']}."
        if rec.get("couleur") and not str(rec["couleur"]).startswith("Non"):
            return "⌛ Vigilance enregistrée mais expirée : plus reprise dans les bulletins."
        return "Aucune vigilance enregistrée."

    def _vig_save(self):
        from datetime import datetime as _dt

        qdt = self.d_vig_end.dateTime().toUTC()
        fin = _dt(qdt.date().year(), qdt.date().month(), qdt.date().day(), qdt.time().hour(), qdt.time().minute(),
                  tzinfo=timezone.utc)
        try:
            self.station.set_operator_vigilance(self.c_vig.currentText(), self.e_vig.text(), self.e_vig_src.text(), fin)
        except ValueError as exc:
            self.station.notify_warning("Vigilance", f"Non enregistrée : {exc}.")
            return
        self.l_vig.setText(self._vig_state())

    def _vig_clear(self):
        self.station.clear_operator_vigilance()
        self.c_vig.setCurrentText(self.VIGILANCE_COLORS[0])
        self.e_vig.setText("")
        self.e_vig_src.setText("")
        self.l_vig.setText(self._vig_state())

    def _weather_station_box(self):
        s = self.station
        ws = s.weather_station()
        box = QGroupBox("Station météo de l'opérateur (relevés automatiques, réseau local)")
        form = QFormLayout(box)
        self.k_ws = QCheckBox("Lire la station toutes les 10 min")
        self.k_ws.setChecked(bool(ws.cfg.get("active")))
        form.addRow(self.k_ws)
        self.e_ws = QLineEdit(ws.cfg.get("source", ""))
        self.e_ws.setPlaceholderText("ex. http://192.168.1.20/realtime.txt  ou  D:\\Cumulus\\realtime.txt")
        form.addRow("Adresse ou fichier", self.e_ws)
        self.c_ws = QComboBox()
        for key, label in (("cumulus", "Cumulus / CumulusMX (realtime.txt)"),
                           ("clientraw", "Weather Display (clientraw.txt)"), ("json", "JSON (clés réglables)")):
            self.c_ws.addItem(label, key)
        idx = max(0, self.c_ws.findData(ws.cfg.get("format", "cumulus")))
        self.c_ws.setCurrentIndex(idx)
        form.addRow("Format", self.c_ws)
        self.l_ws = note(ws.summary_line() or (f"Dernier essai : {ws.last_error}" if ws.last_error else
                                               "Aucun relevé pour l'instant."))
        row = QHBoxLayout()
        row.addWidget(button("Essayer", self._ws_test))
        row.addWidget(button("💾 Enregistrer", self._ws_save, "#047857"))
        row.addStretch(1)
        form.addRow(row)
        form.addRow(self.l_ws)
        form.addRow(note("Pression, tendance sur 3 h (calculée ici), vent, température et pluie entrent dans la situation "
                         "3-6 h et dans le bulletin ADRASEC à la place de la saisie, quand ils sont plus récents. Format "
                         "JSON : clés temp_c, humidity, pressure_hpa, wind_kmh, gust_kmh, wind_dir_deg, rain_mm, "
                         "rain_rate_mmh (fichier configuration/station_meteo.json, rubrique « keys », pour d'autres noms)."))
        return box

    def _ws_test(self):
        ok, txt = self.station.weather_station_test(self.e_ws.text(), self.c_ws.currentData())
        self.l_ws.setText(("✅ " if ok else "❌ ") + txt)

    def _ws_save(self):
        ws = self.station.weather_station()
        try:
            ws.configure(self.k_ws.isChecked(), self.e_ws.text(), self.c_ws.currentData(), ws.cfg.get("keys"))
        except ValueError as exc:
            self.station.notify_warning("Station météo", str(exc))
            return
        ws._last_poll = 0.0  # lecture au prochain passage (≤ 1 min)
        self.station.log_event("🌡 Station météo : " + (f"lecture de {ws.cfg['source']} ({ws.cfg['format']})"
                                                       if ws.cfg["active"] else "lecture désactivée") + ".")
        self.l_ws.setText("Enregistré : premier relevé dans la minute.")

    def _callsign_changed(self):
        s = self.station
        new = self.e_call.text().strip().upper()
        if new and new != s.operator_callsign_var.get().strip().upper():
            s.operator_callsign_var.set(new)
            s._on_operator_name_changed25()

    def _choose_logo(self, path=None):
        from pathlib import Path

        from PIL import Image

        s = self.station
        if path is None:
            path, _ = QFileDialog.getOpenFileName(self, "Logo du cartouche", "", "Images (*.png *.jpg *.jpeg *.bmp)")
        if not path:
            return
        try:
            with Image.open(path) as im:
                s.custom_logo_pil = im.convert("RGBA").copy()
            s.custom_logo_path = Path(path).name
            self.lbl_logo.setText("Logo personnel : " + Path(path).name)
            self._save()
            s.refresh_image_view()
        except Exception as exc:
            s.notify_error("Logo", str(exc))

    def _face_logo_changed(self, idx):
        s = self.station
        s.face_logo_mode = s.FACE_LOGO_MODES[idx][0]
        self._save()
        s._refresh_vfo_now()

    def _choose_adrasec_logo(self, path=None):
        s = self.station
        if path is None:
            path, _ = QFileDialog.getOpenFileName(self, "Logo ADRASEC", "", "Images (*.png *.jpg *.jpeg *.bmp)")
        if not path:
            return
        try:
            dest = s.load_adrasec_logo(path)
            s.log_event(f"Logo ADRASEC enregistré dans le profil : {dest.name}")
            s._refresh_vfo_now()
        except Exception as exc:
            s.notify_error("Logo ADRASEC", str(exc))

    def _remove_logo(self):
        s = self.station
        s.custom_logo_pil = None
        s.custom_logo_path = ""
        self.lbl_logo.setText("Logo de l'application")
        self._save()
        s.refresh_image_view()

    # ------------------------------------------------------------------ Plan de réception
    def _tab_plan(self):
        from wefax_station.hybrid.scheduler import CATEGORIES, PROGRAM_LABEL, PROGRAM_STATIONS

        s = self.station
        plan = s.reception_plan()
        page = QWidget()
        lay = QVBoxLayout(page)
        # 2.22.1 — position de la station ou centre de la zone à couvrir : vide tant que l'opérateur ne l'a pas
        # indiquée (plus de position par défaut cachée) ; locator Maidenhead accepté
        from wefax_station.weather.position import UNSET_TEXT, maidenhead

        box = QGroupBox("Position de la station, ou centre de la zone à couvrir")
        bv = QVBoxLayout(box)
        row = QHBoxLayout()
        known = bool(plan.get("qth_set"))
        qth = plan.get("qth") or [0.0, 0.0]
        self.e_loc = QLineEdit("")
        self.e_loc.setPlaceholderText("ex. JN33AN")
        self.e_loc.setMaximumWidth(110)
        self.e_lat = QLineEdit(f"{float(qth[0]):.2f}" if known else "")
        self.e_lon = QLineEdit(f"{float(qth[1]):.2f}" if known else "")
        self.e_lat.setPlaceholderText("ex. 48,39")
        self.e_lon.setPlaceholderText("ex. -4,49")
        self.e_rad = QLineEdit(str(int(plan.get("radius_km", 500))))
        for label, e in (("Locator", self.e_loc), ("ou latitude (° N)", self.e_lat),
                         ("longitude (° E, négatif = ouest)", self.e_lon), ("Rayon à couvrir (km)", self.e_rad)):
            row.addWidget(QLabel(label))
            row.addWidget(e)
        bv.addLayout(row)
        if known:
            bv.addWidget(note(
                f"Position retenue : {float(qth[0]):.2f} / {float(qth[1]):.2f} — locator "
                f"{plan.get('locator') or maidenhead(float(qth[0]), float(qth[1]))}. Les prévisions « chez vous », la "
                "frise des 12 prochaines heures et le message de secours sont calculés pour ce point et ce rayon."))
        else:
            z = s.analysis_zone() if hasattr(s, "analysis_zone") else {}
            if z.get("from_winlink"):
                bv.addWidget(note(f"Position reprise de votre {z['source'].split(' (')[0]} : {z['lat']:.2f} / "
                                  f"{z['lon']:.2f}. Saisissez-en une autre ci-dessus pour couvrir une autre zone."))
            else:
                bv.addWidget(note("⚠ " + UNSET_TEXT, "#f59e0b"))
        row_save = QHBoxLayout()  # 2.31.0 — enregistrement à côté des champs (il n'était qu'en bas de la page)
        row_save.addWidget(button("💾 Enregistrer la position et le plan", self.save_plan, "#047857"))
        row_save.addStretch(1)
        bv.addLayout(row_save)
        bv.addWidget(note("Mettez votre propre position, ou le centre de la zone que vous devez couvrir (département, "
                          "plan d'eau, zone d'intervention). Un locator de 4 caractères (JN33) donne une précision "
                          "d'environ 100 km, de 6 caractères (JN33AN) environ 5 km."))
        lay.addWidget(box)
        lay.addWidget(self._sector_box(plan))
        lay.addWidget(self._aprs_box(plan))
        box = QGroupBox("Bulletins texte reçus automatiquement entre les cartes")
        v = QVBoxLayout(box)
        self.k_rtty = QCheckBox("Recevoir les bulletins RTTY / NAVTEX choisis ci-dessous (mode hybride)")
        self.k_rtty.setChecked(bool(plan.get("rtty_enabled", True)))
        v.addWidget(self.k_rtty)
        self.k_cats = {}
        for key, label in CATEGORIES.items():
            k = QCheckBox(label)
            k.setChecked(key in plan.get("categories", []))
            self.k_cats[key] = k
            v.addWidget(k)
        row = QVBoxLayout()
        row.addWidget(QLabel("Programmes RTTY du DWD :"))
        self.k_progs = {}
        for p in (1, 2):
            k = QCheckBox(f"{PROGRAM_LABEL[p]} — {', '.join(PROGRAM_STATIONS[p])}")
            k.setChecked(p in plan.get("programs", [1]))
            self.k_progs[p] = k
            row.addWidget(k)
        v.addLayout(row)
        v.addWidget(note(
            "Règles : les cartes WEFAX sont prioritaires. Une carte en cours n'est jamais interrompue ; un bulletin "
            "n'est pris que s'il tient avant la carte suivante (≈ 5 min, NAVTEX 10 min). Retour aux cartes dès la "
            "fin du bulletin (NNNN ou boucle « RYRY / CQ »)."
        ))
        lay.addWidget(box)
        box = QGroupBox("Stations texte (NAVTEX / RTTY) : écoute et mise en sommeil")
        v = QVBoxLayout(box)
        self.k_text = {}
        self.l_text = {}
        states = s.text_station_states()
        if not states:
            v.addWidget(note("Indisponible (ordonnanceur non démarré)."))
        for key, name, on, status in states:
            row = QHBoxLayout()
            k = QCheckBox(name)
            k.setChecked(on)
            self.k_text[key] = k
            row.addWidget(k, 1)
            row.addWidget(button("Réactiver", lambda key=key: (s.reactivate_text_station(key), self.k_text[key].setChecked(True), self._plan_refresh())))
            v.addLayout(row)
            lbl = note(status)
            self.l_text[key] = lbl
            v.addWidget(lbl)
        lay.addWidget(box)
        box = QGroupBox("Cartes de la Méditerranée (Athènes) et veille")
        v = QVBoxLayout(box)
        self.k_athens = QCheckBox("Écouter Athènes chaque jour de 08:45 à 10:45 UTC (8105 kHz le jour, 4481 kHz)")
        self.k_athens.setChecked(bool(plan.get("athens_enabled", True)))
        self.k_veille = QCheckBox("Mesurer régulièrement les autres fréquences (30 min le jour, 45 min la nuit)")
        self.k_veille.setChecked(bool(plan.get("veille_enabled", True)))
        self.k_spec = QCheckBox("Veille spectrale : lire le spectre du poste toutes les 2 min (sans coupure)")
        self.k_spec.setChecked(bool(plan.get("spectral_watch", True)))
        for k in (self.k_athens, self.k_veille, self.k_spec):
            v.addWidget(k)
        v.addWidget(button("💾 Enregistrer le plan de réception", self.save_plan, "#047857"))
        lay.addWidget(box)
        box = QGroupBox("Stations, fréquences et dernière mesure")
        v = QVBoxLayout(box)
        self.plan_table = StationTable(s)
        self.plan_table.setMinimumHeight(260)
        from PySide6.QtWidgets import QSizePolicy

        self.plan_table.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Expanding)  # défile dans sa propre zone
        v.addWidget(self.plan_table)
        v.addLayout(station_buttons(s, self.plan_table, columns=3))
        lay.addWidget(box)
        box = QGroupBox("Prochains bulletins planifiés")
        v = QVBoxLayout(box)
        self.l_next = QLabel("")
        self.l_next.setStyleSheet("font-family:Consolas, monospace; font-size:9pt;")
        self.l_next.setWordWrap(True)
        v.addWidget(self.l_next)
        lay.addWidget(box)
        self._plan_refresh()
        return page

    # ------------------------------------------------------------------ veille APRS en VHF (2.30.0)
    def _aprs_box(self, plan):
        s = self.station
        box = QGroupBox("Veille APRS en VHF pendant les silences du programme (stations météo à terre)")
        v = QVBoxLayout(box)
        self.k_aprs = QCheckBox("Écouter l'APRS quand aucune carte ni aucun bulletin n'est attendu (20 min au plus)")
        self.k_aprs.setChecked(bool(plan.get("aprs_veille", False)))
        self.k_aprs_ant = QCheckBox("Une antenne VHF est raccordée à ce poste (duplexeur HF/VHF, antenne bibande…)")
        self.k_aprs_ant.setChecked(bool(plan.get("aprs_antenne_vhf", False)))
        self.k_aprs_model = QCheckBox("Mon poste reçoit le 144 MHz (à cocher seulement si son modèle n'est pas reconnu)")
        self.k_aprs_model.setChecked(bool(plan.get("aprs_poste_confirme", False)))
        for k in (self.k_aprs, self.k_aprs_ant, self.k_aprs_model):
            v.addWidget(k)
        row = QHBoxLayout()
        row.addWidget(QLabel("Fréquence (MHz)"))
        self.e_aprs_freq = QLineEdit(f"{float(plan.get('aprs_freq_mhz', 144.8)):.3f}")
        self.e_aprs_freq.setMaximumWidth(90)
        row.addWidget(self.e_aprs_freq)
        row.addWidget(QLabel("Durée d'une séance (min)"))
        self.e_aprs_dur = QLineEdit(str(int(plan.get("aprs_duree_min", 20))))
        self.e_aprs_dur.setMaximumWidth(50)
        row.addWidget(self.e_aprs_dur)
        row.addWidget(button("💾 Enregistrer", self._aprs_save, "#047857"))
        row.addWidget(button("Essai de réception (10 min)", lambda: s.aprs_test()))
        row.addStretch(1)
        v.addLayout(row)
        self.l_aprs = note(s.aprs_capability()[1])
        v.addWidget(self.l_aprs)
        v.addWidget(note(
            "144,800 MHz en Europe (région UIT 1). Le poste passe en FM le temps de la séance puis revient sur sa "
            "fréquence HF en USB-D ; aucune émission. Une carte en cours n'est jamais interrompue : la séance ne part "
            "que si la prochaine carte et le prochain bulletin sont à plus de la durée + 15 min. Les relevés entendus "
            "entrent dans la rubrique « À terre » du bulletin ADRASEC. Poste HF seul (IC-7300…) : la veille demande "
            "un second récepteur (Réglages › Radio › Second récepteur SDR)."))
        return box

    def _aprs_save(self):
        try:
            freq = float(self.e_aprs_freq.text().replace(",", "."))
            dur = int(self.e_aprs_dur.text())
            if not (50.0 <= freq <= 450.0) or not (5 <= dur <= 60):
                raise ValueError
        except ValueError:
            self.station.notify_warning("Veille APRS", "Fréquence entre 50 et 450 MHz, durée entre 5 et 60 min.")
            return
        self.station.hybrid_arbiter.save_plan({
            "aprs_veille": self.k_aprs.isChecked(), "aprs_antenne_vhf": self.k_aprs_ant.isChecked(),
            "aprs_poste_confirme": self.k_aprs_model.isChecked(), "aprs_freq_mhz": freq, "aprs_duree_min": dur})
        self.l_aprs.setText(self.station.aprs_capability()[1])

    # ------------------------------------------------------------------ secteur délimité (2.29.0)
    def _sector_box(self, plan):
        from wefax_station.weather.sectors import departements

        box = QGroupBox("Secteur à couvrir (ADRASEC : département, zone tracée)")
        v = QVBoxLayout(box)
        spec = list(plan.get("secteurs") or [])
        codes = [x.get("code") for x in spec if x.get("type") == "departement"]
        zones = [x for x in spec if x.get("type") == "zone"]
        self._sector_zones = zones
        row = QHBoxLayout()
        row.addWidget(QLabel("Départements (numéros ou noms, séparés par des virgules)"))
        depts = departements()
        self.e_depts = QLineEdit(", ".join(f"{c} {depts[c]['nom']}" if c in depts else str(c) for c in codes))
        self.e_depts.setPlaceholderText("ex. 06, 83   ou   Alpes-Maritimes")
        row.addWidget(self.e_depts, 1)
        row.addWidget(QLabel("Marge autour (km)"))
        self.e_margin = QLineEdit(str(int(plan.get("marge_km", 50))))
        self.e_margin.setMaximumWidth(60)
        row.addWidget(self.e_margin)
        v.addLayout(row)
        row = QHBoxLayout()
        row.addWidget(QLabel("Zone tracée (sommets « lat, lon ; lat, lon ; … »)"))
        self.e_zone = QLineEdit("")
        self.e_zone.setPlaceholderText("ex. 43.50, 6.90 ; 43.95, 7.10 ; 43.75, 7.55")
        row.addWidget(self.e_zone, 1)
        row.addWidget(button("Importer un GeoJSON…", self._import_geojson))
        row.addWidget(button("Effacer les zones", self._clear_zones))
        v.addLayout(row)
        self.l_sector = note(self._sector_text(spec, plan))
        v.addWidget(self.l_sector)
        v.addWidget(note(
            "Sans département ni zone, le secteur est le cercle « Rayon à couvrir » autour de la position. Avec un "
            "secteur, les distances se comptent jusqu'à son bord et la marge remplace le rayon. Une zone se dessine "
            "par exemple sur geojson.io ou uMap (export GeoJSON), puis s'importe ici ; plusieurs secteurs sont "
            "possibles (une ligne par secteur dans le bulletin ADRASEC). Enregistrer le plan pour l'appliquer."))
        return box

    def _sector_text(self, spec, plan):
        from wefax_station.weather.sectors import build_sector

        try:
            s = build_sector(spec)
        except Exception as exc:
            return f"Secteur illisible : {exc}"
        if s is None:
            return "Secteur actuel : cercle autour de la position (aucun département ni zone)."
        return (f"Secteur actuel : {s.label(plan.get('marge_km', 50))} — centre {s[0]:.2f} / {s[1]:.2f}, étendue "
                f"≈ {s.extent_km():.0f} km du centre.")

    def _import_geojson(self):
        from wefax_station.weather.sectors import rings_from_geojson

        path, _ = QFileDialog.getOpenFileName(self, "Zone à couvrir (GeoJSON)", "", "GeoJSON (*.geojson *.json)")
        if not path:
            return
        try:
            rings = rings_from_geojson(path)
        except Exception as exc:
            self.station.notify_warning("Zone à couvrir", f"Fichier non reconnu : {exc}")
            return
        from pathlib import Path as _P

        self._sector_zones.append({"type": "zone", "nom": _P(path).stem, "anneaux": rings})
        self.l_sector.setText(f"{len(rings)} polygone(s) importé(s) de {_P(path).name} : enregistrer le plan.")

    def _clear_zones(self):
        self._sector_zones = []
        self.e_zone.setText("")
        self.l_sector.setText("Zones tracées effacées : enregistrer le plan.")

    def sector_values(self):
        """Liste « secteurs » du plan d'après les champs (ValueError si une saisie est fausse)."""
        from wefax_station.weather.sectors import find_departement, parse_vertices

        spec = []
        for chunk in self.e_depts.text().split(","):
            chunk = chunk.strip()
            if not chunk:
                continue
            code = find_departement(chunk.split(" ", 1)[0]) or find_departement(chunk)
            if code is None:
                raise ValueError(f"département inconnu : « {chunk} »")
            if {"type": "departement", "code": code} not in spec:
                spec.append({"type": "departement", "code": code})
        spec += list(self._sector_zones)
        if self.e_zone.text().strip():
            spec.append({"type": "zone", "nom": f"zone tracée {len(self._sector_zones) + 1}",
                         "anneaux": [parse_vertices(self.e_zone.text())]})
        return spec

    def plan_values(self):
        return {
            "categories": [k for k, c in self.k_cats.items() if c.isChecked()],
            "programs": [p for p, c in self.k_progs.items() if c.isChecked()],
            "rtty_enabled": self.k_rtty.isChecked(),
            "veille_enabled": self.k_veille.isChecked(),
            "athens_enabled": self.k_athens.isChecked(),
            "spectral_watch": self.k_spec.isChecked(),
            "lat": self.e_lat.text(), "lon": self.e_lon.text(), "radius_km": self.e_rad.text(),
            "locator": self.e_loc.text(),
            "secteurs_saisie": self.sector_values, "marge_km": self.e_margin.text(),
        }

    def save_plan(self):
        ok = self.station.save_reception_plan(self.plan_values(), {k: c.isChecked() for k, c in self.k_text.items()})
        if ok:
            plan = self.station.reception_plan()
            if plan.get("qth_set"):  # locator saisi : les coordonnées affichées suivent
                self.e_lat.setText(f"{float(plan['qth'][0]):.2f}")
                self.e_lon.setText(f"{float(plan['qth'][1]):.2f}")
                self.e_loc.setText("")
            self._sector_zones = [x for x in plan.get("secteurs") or [] if x.get("type") == "zone"]
            self.e_zone.setText("")
            self.l_sector.setText(self._sector_text(plan.get("secteurs") or [], plan))
            self._plan_refresh()
        return ok

    def plan_dirty(self):
        """2.31.0 — position, rayon ou secteur modifiés à l'écran mais pas enregistrés (le 19/12, une position saisie
        n'avait pas été enregistrée : le bouton était en bas de la page, sous Athènes et la veille)."""
        plan = self.station.reception_plan()
        try:
            qth = plan.get("qth") or [0.0, 0.0]
            known = bool(plan.get("qth_set"))
            lat_saved = f"{float(qth[0]):.2f}" if known else ""
            lon_saved = f"{float(qth[1]):.2f}" if known else ""
            if self.e_loc.text().strip():
                return True
            if self.e_lat.text().strip().replace(",", ".") != lat_saved or \
                    self.e_lon.text().strip().replace(",", ".") != lon_saved:
                return True
            if self.e_rad.text().strip() != str(int(plan.get("radius_km", 500))):
                return True
            if self.e_margin.text().strip() != str(int(plan.get("marge_km", 50))):
                return True
            if self.e_zone.text().strip():
                return True
            return self.sector_values() != list(plan.get("secteurs") or [])
        except (AttributeError, ValueError, TypeError):
            return False

    def closeEvent(self, event):
        if self.plan_dirty() and self.station.ask_yes_no(
                "Plan de réception", "La position ou le secteur ont été modifiés sans être enregistrés.\n\n"
                                     "Enregistrer maintenant ?"):
            if not self.save_plan():
                event.ignore()
                return
        super().closeEvent(event)

    def _plan_refresh(self):
        s = self.station
        try:
            self.l_next.setText(s.next_planned_text())
            for key, _n, _on, status in s.text_station_states():
                if key in self.l_text:
                    self.l_text[key].setText(status)
        except Exception as exc:
            s.report_loop_error("plan de réception (Qt)", exc)

    # ------------------------------------------------------------------ état affiché
    def sync(self):
        """Boutons d'après l'état réel du poste et des options (toutes les 2 s, et après chaque action)."""
        s = self.station
        r = s.radio
        try:
            self.b_cat.setChecked(bool(r.port_open and r.handshake_ok))
            self.b_cat.setText("CAT vérifié" if (r.port_open and r.handshake_ok) else "Liaison CAT")
            b = self.g_preamp.button(int(r.actual_preamp))
            if b is not None:
                b.setChecked(True)
            fil = 3 if "3" in str(r.actual_filter_str) else (2 if "2" in str(r.actual_filter_str) else 1)
            self.g_filter.button(fil).setChecked(True)
            self.b_att.setChecked(bool(r.actual_att))
            self.b_autorf.setChecked(bool(s.auto_rf_loop_active))
            self.b_gain.setChecked(bool(getattr(s, "auto_rf_gain_active", False)))
            self.b_tuner.setChecked(bool(getattr(s, "tuner_bypass_active", True)))
            self.b_daynight.setChecked(bool(s.auto_day_night_active))
            self.b_rx.setChecked(bool(s.rx_decoding_active))
            self.b_bp.setChecked(bool(getattr(s, "wefax_bandpass_active", False)))
            if self.tabs.currentIndex() == 3:
                self.plan_table.fill()
        except Exception as exc:
            s.report_loop_error("réglages (Qt)", exc)

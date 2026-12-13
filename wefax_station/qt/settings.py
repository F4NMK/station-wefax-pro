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
        lay.addWidget(self.tabs, 1)
        bar = QHBoxLayout()
        bar.addStretch(1)
        bar.addWidget(button("Fermer", self.close))
        lay.addLayout(bar)
        self.select(tab)
        self._timer = QTimer(self)
        self._timer.timeout.connect(self.sync)
        self._timer.start(2000)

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

        box = QGroupBox("🛡️ Étage RF et filtre FI (USB-D, AGC FAST)")
        v = QVBoxLayout(box)
        v.addWidget(QLabel("Préamplificateur"))
        row, self.g_preamp = segmented(((0, "P.AMP 0 (IPO)"), (1, "P.AMP 1"), (2, "P.AMP 2")), s.radio.actual_preamp, s._set_rf_preamp)
        v.addLayout(row)
        v.addWidget(QLabel("Filtre FI"))
        fil = 3 if "3" in str(s.radio.actual_filter_str) else (2 if "2" in str(s.radio.actual_filter_str) else 1)
        row, self.g_filter = segmented(((1, "FIL1 (large 3,0 k)"), (2, "FIL2 (2,4 k)"), (3, "FIL3 (étroit)")), fil, s._on_if_filter_changed)
        v.addLayout(row)
        row = QHBoxLayout()
        self.b_att = toggle("ATTÉNUATEUR (−20 dB)", s.radio.actual_att, s._toggle_rf_att)
        self.b_autorf = toggle("AUTO RF (P.AMP + ATT)", s.auto_rf_loop_active, lambda: (s._toggle_auto_rf_loop(), self._save()))
        self.b_gain = toggle("GAIN RF AUTO (essais mesurés)", getattr(s, "auto_rf_gain_active", False), s._toggle_auto_rf_gain)
        for b in (self.b_att, self.b_autorf, self.b_gain):
            row.addWidget(b)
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
        lay.addStretch(1)
        return page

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
            "Filtre anti-brouilleur 1250–2550 Hz (station voisine, parasites : VMC, moteur)",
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
        lay.addStretch(1)
        return page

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
                "frise des 12 prochaines heures et le message de secours sont calculés pour ce point et ce rayon. "
                "Une case placée sur une carte repérée (Réception › Repérer la carte) prend le relais."))
        else:
            z = s.analysis_zone() if hasattr(s, "analysis_zone") else {}
            if z.get("from_winlink"):
                bv.addWidget(note(f"Position reprise de votre {z['source'].split(' (')[0]} : {z['lat']:.2f} / "
                                  f"{z['lon']:.2f}. Saisissez-en une autre ci-dessus pour couvrir une autre zone."))
            else:
                bv.addWidget(note("⚠ " + UNSET_TEXT, "#f59e0b"))
        bv.addWidget(note("Mettez votre propre position, ou le centre de la zone que vous devez couvrir (département, "
                          "plan d'eau, zone d'intervention). Un locator de 4 caractères (JN33) donne une précision "
                          "d'environ 100 km, de 6 caractères (JN33AN) environ 5 km."))
        lay.addWidget(box)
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
        }

    def save_plan(self):
        ok = self.station.save_reception_plan(self.plan_values(), {k: c.isChecked() for k, c in self.k_text.items()})
        if ok:
            plan = self.station.reception_plan()
            if plan.get("qth_set"):  # locator saisi : les coordonnées affichées suivent
                self.e_lat.setText(f"{float(plan['qth'][0]):.2f}")
                self.e_lon.setText(f"{float(plan['qth'][1]):.2f}")
                self.e_loc.setText("")
            self._plan_refresh()
        return ok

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
            self.b_daynight.setChecked(bool(s.auto_day_night_active))
            self.b_rx.setChecked(bool(s.rx_decoding_active))
            self.b_bp.setChecked(bool(getattr(s, "wefax_bandpass_active", False)))
            if self.tabs.currentIndex() == 3:
                self.plan_table.fill()
        except Exception as exc:
            s.report_loop_error("réglages (Qt)", exc)

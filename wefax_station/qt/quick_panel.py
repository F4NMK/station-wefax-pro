"""Panneau de commandes rapides de l'écran principal (2.18.0, demande de F4NMK).

Les réglages les plus utiles, sans ouvrir de fenêtre : poste (préampli, atténuateur, filtre FI), image
(restaurée / brute, lissage, contraste, rotation, recalage) et station (mode de réception, Internet,
enregistrement automatique, mise en veille). Chaque bouton appelle la logique commune ; l'état affiché est relu
toutes les secondes (un automatisme peut changer un cran).
"""

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QButtonGroup, QComboBox, QGridLayout, QGroupBox, QPushButton, QVBoxLayout, QWidget

from wefax_station.app.station_actions import RECEPTION_MODES

TITLES = {
    "standard": ("POSTE", "IMAGE", "STATION"),
    "radioamateur": ("TRX (CI-V)", "IMAGE FAX", "SHACK"),
}


def quick(text, tip, fn=None, checkable=False):
    b = QPushButton(text)
    b.setObjectName("quick")
    b.setToolTip(tip)
    b.setCheckable(checkable)
    b.setCursor(Qt.PointingHandCursor)
    if fn is not None:
        b.clicked.connect(lambda _=False: fn())
    return b


class QuickPanel(QWidget):
    def __init__(self, station, window, parent=None):
        super().__init__(parent)
        self.station = station
        self.window = window
        s = station
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(2)

        self.g_radio = QGroupBox("POSTE")
        self.g_radio.setObjectName("panel")
        g = QGridLayout(self.g_radio)
        g.setSpacing(3)
        g.setContentsMargins(4, 2, 4, 2)  # 2.34.0 — panneau resserré : tout tient sans défiler
        self.preamp = QButtonGroup(self)
        for i, (v, label) in enumerate(((0, "P.AMP 0"), (1, "P.AMP 1"), (2, "P.AMP 2"))):
            b = quick(label, f"Préamplificateur {v} (le P.AMP automatique peut ensuite le changer)", checkable=True)
            self.preamp.addButton(b, v)
            g.addWidget(b, 0, i)
        self.preamp.idClicked.connect(lambda v: (s._set_rf_preamp(v), self.sync()))
        self.b_att = quick("ATT −20", "Atténuateur −20 dB (surcharge, signal très fort)", lambda: (s._toggle_rf_att(), self.sync()), True)
        g.addWidget(self.b_att, 0, 3)
        self.filters = QButtonGroup(self)
        for i, (v, label) in enumerate(((1, "FIL1 3k"), (2, "FIL2 2,4k"), (3, "FIL3"))):
            b = quick(label, "Filtre FI du poste (USB-D)", checkable=True)
            self.filters.addButton(b, v)
            g.addWidget(b, 1, i)
        self.filters.idClicked.connect(lambda v: (s._on_if_filter_changed(v), self.sync()))
        g.addWidget(quick("📋 Stations", "Dernière mesure de chaque fréquence ; choisir la station", window.open_stations), 1, 3)
        lay.addWidget(self.g_radio)

        self.g_image = QGroupBox("IMAGE")
        self.g_image.setObjectName("panel")
        g = QGridLayout(self.g_image)
        g.setSpacing(3)
        g.setContentsMargins(4, 2, 4, 2)  # 2.34.0 — panneau resserré : tout tient sans défiler
        self.display = QButtonGroup(self)
        for i, (v, label, tip) in enumerate((("PROCESSED", "Restaurée", "Carte restaurée (fond, traits, bruit)"),
                                             ("RAW", "Brute", "Carte telle que décodée, sans restauration"))):
            b = quick(label, tip, checkable=True)
            b.setProperty("value", v)
            self.display.addButton(b, i)
            g.addWidget(b, 0, i)
        self.display.buttonClicked.connect(lambda b: (s.show_display_mode(b.property("value")), self.sync()))
        self.b_smooth = quick("Lissage", "Lissage conservateur (réparation des lignes abîmées, stries)",
                              lambda: (s.toggle_restoration("fft_notch_var"), self.sync()), True)
        self.b_lines = quick("Contraste", "Fond papier blanchi ; traits renforcés et fond nettoyé seulement si le signal "
                             "est bruité (carte bien reçue : rendu doux, fidèle)",
                             lambda: (s.toggle_restoration("tensor_var"), self.sync()), True)
        g.addWidget(self.b_smooth, 0, 2)
        g.addWidget(self.b_lines, 0, 3)
        g.addWidget(quick("↶ 90°", "Tourner la carte d'un quart de tour à gauche", lambda: s.rotate_view(-1)), 1, 0)
        g.addWidget(quick("↷ 90°", "Tourner la carte d'un quart de tour à droite", lambda: s.rotate_view(1)), 1, 1)
        g.addWidget(quick("⚡ Recaler", "Marge et inclinaison corrigées automatiquement", window.auto_geometry), 1, 2)
        g.addWidget(quick("✎ Corriger…", "Marge, inclinaison et rotation à la main (copie)", window.geometry_dialog), 1, 3)
        lay.addWidget(self.g_image)

        self.g_station = QGroupBox("STATION")
        self.g_station.setObjectName("panel")
        g = QGridLayout(self.g_station)
        g.setSpacing(3)
        g.setContentsMargins(4, 2, 4, 2)  # 2.34.0 — panneau resserré : tout tient sans défiler
        self.c_mode = QComboBox()
        self.c_mode.setObjectName("quick")
        for value, label in RECEPTION_MODES:
            self.c_mode.addItem(label, value)
        self.c_mode.setToolTip("Mode de réception : ce que l'automatisme reçoit")
        self.c_mode.activated.connect(lambda i: (s.set_reception_mode(self.c_mode.itemData(i)), self.sync()))
        g.addWidget(self.c_mode, 0, 0, 1, 4)
        self.b_net = quick("🌐 Internet", "Accès Internet (horaires officiels, cartes Web)", self._toggle_net, True)
        self.b_rec = quick("⏺ WAV auto",
                           "Enregistre le son de chaque carte en fichier WAV (de START à la fin), environ 60 Mo par carte.\n"
                           "Inutile pour la qualité de l'image : sert à rejouer ou re-décoder une carte plus tard, ou à un diagnostic.\n"
                           "Désactivé par défaut pour ne pas remplir le disque.", self._toggle_autorec, True)
        self.b_sleep = quick("☕ Éveillé", "Empêcher la mise en veille de l'ordinateur", self._toggle_sleep, True)
        g.addWidget(self.b_net, 1, 0)
        g.addWidget(self.b_rec, 1, 1)
        g.addWidget(self.b_sleep, 1, 2)
        g.addWidget(quick("⚙ Réglages", "Tous les réglages (radio, image, opérateur, plan)", lambda: window.open_settings("RADIO")), 1, 3)
        lay.addWidget(self.g_station)
        self.sync()

    # ---------------------------------------------------------------- actions
    def _toggle_net(self):
        planner = getattr(self.station, "schedule_planner", None)
        if planner is not None:
            planner.set_manual_network_cutoff(not planner.network_cut_off_manual)
            self.station._sync_ui_from_hardware()
        self.sync()

    def _toggle_autorec(self):
        s = self.station
        s.auto_record_var.set(not s.auto_record_var.get())
        s.save_preferences()
        self.sync()

    def _toggle_sleep(self):
        s = self.station
        s.prevent_sleep.set(not s.prevent_sleep.get())
        s.save_preferences()
        self.sync()

    def set_presentation(self, mode):
        for box, title in zip((self.g_radio, self.g_image, self.g_station), TITLES.get(mode, TITLES["standard"])):
            box.setTitle(title)

    # ---------------------------------------------------------------- état affiché
    def sync(self):
        s = self.station
        r = s.radio
        b = self.preamp.button(int(r.actual_preamp or 0))
        if b is not None:
            b.setChecked(True)
        # 2.32.0 — affichage condensé : P.AMP et ATT grisés quand l'automatisme les règle ; en radioamateur, P.AMP et
        # filtre se règlent sur les puces de la façade (le groupe garde ATT et Stations)
        w = self.window
        condensed = bool(getattr(w, "condensed", False))
        auto = bool(getattr(s, "auto_rf_loop_active", False))
        ham = getattr(w, "presentation", "standard") == "radioamateur"
        for btn in list(self.preamp.buttons()) + [self.b_att]:
            btn.setEnabled(not (condensed and auto))
            btn.setToolTip(btn.toolTip().split("\n")[0] + ("\nRéglé par AUTO P.AMP/ATT (cliquer la puce pour la "
                                                             "couper)" if condensed and auto else ""))
        for btn in list(self.preamp.buttons()) + list(self.filters.buttons()):
            btn.setVisible(not (condensed and ham))
        fil = 3 if "3" in str(r.actual_filter_str) else (2 if "2" in str(r.actual_filter_str) else 1)
        self.filters.button(fil).setChecked(True)
        self.b_att.setChecked(bool(r.actual_att))
        self.display.button(1 if getattr(s, "display_mode", "PROCESSED") == "RAW" else 0).setChecked(True)
        self.b_smooth.setChecked(bool(s.fft_notch_var.get()))
        self.b_lines.setChecked(bool(s.tensor_var.get()))
        idx = self.c_mode.findData(s.reception_mode())
        if idx >= 0 and idx != self.c_mode.currentIndex() and not self.c_mode.view().isVisible():
            self.c_mode.setCurrentIndex(idx)
        planner = getattr(s, "schedule_planner", None)
        self.b_net.setChecked(not getattr(planner, "network_cut_off_manual", False))
        self.b_rec.setChecked(bool(s.auto_record_var.get()))
        self.b_sleep.setChecked(bool(s.prevent_sleep.get()))

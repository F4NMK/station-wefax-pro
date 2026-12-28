"""Fenêtre unique « Bruit et antenne » : tous les essais de bruit, un onglet par question (2.48.0, demande de F4NMK).

Mesurer et comparer deux montages (qt/install_view.py), trouver l'appareil qui parasite (qt/qrm_view.py), réducteur de bruit
du poste (app/station_actions.nr_ab_test). Rien de nouveau n'est mesuré ici : la fenêtre réunit les trois."""

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QDialog, QHBoxLayout, QLabel, QTabWidget, QVBoxLayout, QWidget

from wefax_station.qt.dialogs import button, note
from wefax_station.qt.install_view import InstallDialog
from wefax_station.qt.qrm_view import QrmDialog

MEASURE, HUNT, NR = "MESURE", "APPAREIL", "NR"


class NoiseDialog(QDialog):
    ORDER = (MEASURE, HUNT, NR)

    def __init__(self, station, parent=None):
        super().__init__(parent)
        self.station, self.win = station, parent
        self.setWindowTitle("Bruit et antenne : mesurer, comparer, trouver")
        self.resize(1100, 780)
        lay = QVBoxLayout(self)
        lay.addWidget(note("Par où commencer ? Onglet 1 : combien de bruit, et un choke ou une antenne y changent-ils quelque chose ? "
                           "Onglet 2 : si le bruit vient du secteur, quel appareil en est la cause ? Réception seule."))
        self.tabs = QTabWidget()
        lay.addWidget(self.tabs, 1)
        self.install = self._embed(InstallDialog(station, parent))
        self.tabs.addTab(self.install, "1 · Mesurer et comparer (antenne, câble, choke)")
        self.hunt = None  # créé au premier affichage : il retient le poste sur sa fréquence
        self.hunt_page = QWidget()
        self.hunt_lay = QVBoxLayout(self.hunt_page)
        self.hunt_lay.setContentsMargins(0, 0, 0, 0)
        self.tabs.addTab(self.hunt_page, "2 · Quel appareil parasite ? (en direct)")
        self.tabs.addTab(self._nr_page(), "3 · Réducteur de bruit du poste")
        self.tabs.currentChanged.connect(self._changed)
        foot = QHBoxLayout()
        foot.addStretch(1)
        foot.addWidget(button("Fermer", self.close))
        lay.addLayout(foot)

    @staticmethod
    def _embed(d):
        d.setWindowFlags(Qt.Widget)
        d.b_close.hide()
        return d

    def _nr_page(self):
        w = QWidget()
        v = QVBoxLayout(w)
        text = QLabel("Le réducteur de bruit (NR) du poste abîme-t-il la réception ? Le NR est arrêté puis mis en marche, trois fois de suite, "
                      "20 secondes à chaque fois. Il est remis à l'arrêt à la fin.\n\nLaissez-le à l'arrêt pour les cartes, même si l'essai montre "
                      "quelques dB de mieux : il écoute une porteuse, un son fixe, alors qu'une carte change de note à chaque trait.")
        text.setWordWrap(True)
        v.addWidget(text)
        row = QHBoxLayout()
        self.b_nr = button("▶ Lancer l'essai (2 min, entre deux cartes)", self.run_nr, "#0e7490")
        row.addWidget(self.b_nr)
        row.addStretch(1)
        v.addLayout(row)
        self.nr_status = QLabel("")
        self.nr_status.setWordWrap(True)
        v.addWidget(self.nr_status)
        v.addStretch(1)
        return w

    def run_nr(self):
        if getattr(self.station, "_nr_test", None) is not None:
            self.nr_status.setText("Un essai est déjà en cours.")
            return
        ok = self.station.nr_ab_test()
        self.nr_status.setText("Essai en cours : le résultat s'affichera dans 2 minutes, et au journal." if ok else "Essai non commencé.")

    def _changed(self, i):
        """L'onglet 2 ne retient le poste que pendant qu'on le regarde ; les essais déjà faits y sont gardés."""
        if self.ORDER[i] == HUNT:
            if self.hunt is None:
                self.hunt = self._embed(QrmDialog(self.station, self.win))
                self.hunt_lay.addWidget(self.hunt)
                self.hunt.show()
            else:
                self.hunt.resume()
        elif self.hunt is not None:
            self.hunt.pause()

    def select(self, which):
        self.tabs.setCurrentIndex(self.ORDER.index(which))
        return {MEASURE: self.install, HUNT: self.hunt}.get(which, self)

    def closeEvent(self, event):
        self.install.close()
        if self.hunt is not None:
            self.hunt.close()
        super().closeEvent(event)

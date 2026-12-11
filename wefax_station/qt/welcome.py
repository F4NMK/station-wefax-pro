"""Accueil du premier lancement (2.24.0) : indicatif et position de la station, en une seule fenêtre.

Une installation neuve n'a ni indicatif (les données allaient dans un dossier « F4NMK » par défaut) ni position
(les prévisions « chez vous » ne sont pas calculées). Cette fenêtre ne s'ouvre que s'il manque l'un des deux ;
« Plus tard » la referme jusqu'au prochain démarrage. Le locator déclaré dans Winlink Express est proposé
s'il existe.
"""

from PySide6.QtWidgets import (
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QLabel,
    QLineEdit,
    QVBoxLayout,
)

from wefax_station.qt.dialogs import note


class WelcomeDialog(QDialog):
    def __init__(self, station, parent=None):
        super().__init__(parent)
        self.station = station
        self.setWindowTitle("Bienvenue — Station WEFAX PRO")
        self.setMinimumWidth(520)
        lay = QVBoxLayout(self)
        missing = station.setup_missing()
        title = QLabel("Deux réglages pour que la station travaille pour vous")
        title.setStyleSheet("font-size:13pt; font-weight:bold;")
        lay.addWidget(title)
        lay.addWidget(note(
            "L'indicatif range vos cartes, bulletins et réglages dans votre propre dossier et signe vos messages. "
            "La position (votre locator, ou le centre de la zone que vous devez couvrir) sert au temps « chez "
            "vous », à la frise des 12 prochaines heures et au message de secours. Rien n'est émis."))
        form = QFormLayout()
        self.e_call = QLineEdit(station.operator_callsign_var.get().strip().upper())
        self.e_call.setPlaceholderText("ex. F1ABC")
        self.e_loc = QLineEdit("")
        self.e_loc.setPlaceholderText("ex. JN33AN (4 ou 6 caractères)")
        grid = ""
        if "position" in missing:
            try:
                grid = str(station.winlink_info().get("grid") or "").strip().upper()
            except Exception:
                grid = ""
            if grid:
                self.e_loc.setText(grid)
        form.addRow("Indicatif", self.e_call)
        form.addRow("Locator de la station", self.e_loc)
        lay.addLayout(form)
        if grid:
            lay.addWidget(note(f"Locator proposé d'après Winlink Express : {grid}. Changez-le si la zone à couvrir est "
                               "ailleurs."))
        lay.addWidget(note("Latitude / longitude, rayon de la zone à couvrir : Réglages › Plan de réception. "
                           "Indicatif : Réglages › Opérateur."))
        self.l_err = note("", "#f87171")
        lay.addWidget(self.l_err)
        bb = QDialogButtonBox()
        self.b_ok = bb.addButton("Enregistrer", QDialogButtonBox.AcceptRole)
        self.b_later = bb.addButton("Plus tard", QDialogButtonBox.RejectRole)
        bb.accepted.connect(self.save)
        bb.rejected.connect(self.reject)
        lay.addWidget(bb)

    def save(self):
        call = self.e_call.text().strip().upper()
        loc = self.e_loc.text().strip()
        if call and call != self.station.operator_callsign_var.get().strip().upper():
            self.station.operator_callsign_var.set(call)  # dossier de l'opérateur créé / repris
            self.station._on_operator_name_changed25()
        if loc:
            ok, msg = self.station.save_station_position(locator=loc)
            if not ok:
                self.l_err.setText("Locator : " + msg)
                return False
        self.accept()
        return True

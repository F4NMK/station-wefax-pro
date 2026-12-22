"""Historique des cartes du jour (Qt) : liste triée, fiche de chaque carte, consultation d'un double-clic.

2.29.0 — colonnes « Fiables » et « Lisibilité » ; boutons d'avis (lisible / moyenne / illisible) : l'avis est
écrit dans la fiche de la carte et sert à étalonner l'indice de lisibilité (core/readability.py).
"""

import json
from datetime import datetime
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QAbstractItemView,
    QDialog,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
)

from wefax_station.qt.textfit import roomy

COLUMNS = ("Heure UTC", "Station", "Lignes", "Fiables", "Lisibilité", "Avis", "Fin", "État", "Fichier")
AVIS_LABEL = {"lisible": "👍 lisible", "moyenne": "≈ moyenne", "illisible": "👎 illisible"}


def chart_json(path):
    p = Path(path)
    return p.with_name(p.stem.replace("_carte", "") + ".json")


def chart_row(path, partial):
    """Colonnes affichées pour une carte : heure, station, lignes, fin de carte, état, nom de fichier."""
    p = Path(path)
    meta = {}
    js = chart_json(p)
    if js.exists():
        try:
            meta = json.loads(js.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            meta = {}
    parts = p.stem.split("_")
    try:
        hour = datetime.strptime(parts[0] + parts[1], "%Y%m%d%H%M%S").strftime("%H:%M")
    except (ValueError, IndexError):
        hour = "?"
    station = meta.get("station") or meta.get("station_id") or (parts[3] if len(parts) > 3 else "?")
    if isinstance(station, dict):
        station = station.get("id", "?")
    lines = meta.get("lines", "")
    reason = str(meta.get("reason", ""))
    state = "partielle" if partial else "complète"

    def pct(v):
        return f"{float(v):.0f} %" if isinstance(v, (int, float)) else ""

    avis = AVIS_LABEL.get(meta.get("avis_operateur"), "")
    return (hour, str(station), str(lines), pct(meta.get("pixels_fiables_pct")), pct(meta.get("lisibilite_pct")), avis,
            reason, state, p.name)


def set_opinion(path, avis):
    """Écrit l'avis de l'opérateur dans la fiche de la carte. Renvoie True si la fiche existe."""
    from wefax_station.storage.atomic import atomic_json

    js = chart_json(path)
    try:
        meta = json.loads(js.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return False
    if avis:
        meta["avis_operateur"] = avis
    else:
        meta.pop("avis_operateur", None)
    atomic_json(js, meta)
    return True


class HistoryDialog(QDialog):
    def __init__(self, station, parent=None):
        super().__init__(parent)
        self.station = station
        self.setWindowTitle("Historique des cartes (jour UTC en cours)")
        self.resize(980, 620)
        lay = QVBoxLayout(self)
        lay.addWidget(QLabel(f"Dossier : {station.archive_dir}"))
        self.table = roomy(QTableWidget(0, len(COLUMNS)))
        self.table.setHorizontalHeaderLabels(COLUMNS)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.verticalHeader().setVisible(False)
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeToContents)
        self.table.horizontalHeader().setSectionResizeMode(len(COLUMNS) - 1, QHeaderView.Stretch)
        self.table.cellDoubleClicked.connect(lambda r, _c: self._open(r))
        lay.addWidget(self.table, 1)
        bar = QHBoxLayout()
        b_show = QPushButton("Afficher")
        b_show.clicked.connect(lambda: self._open(self.table.currentRow()))
        b_folder = QPushButton("📂 Dossier")
        b_folder.clicked.connect(lambda: parent._open_archives() if parent is not None else None)
        b_close = QPushButton("Fermer")
        b_close.clicked.connect(self.accept)
        for b in (b_show, b_folder):
            bar.addWidget(b)
        bar.addSpacing(16)
        bar.addWidget(QLabel("Votre avis :"))
        for avis, label in AVIS_LABEL.items():
            b = QPushButton(label)
            b.setToolTip("Sert à étalonner l'indice de lisibilité sur ce que vous voyez (8 avis au moins).")
            b.clicked.connect(lambda _=False, a=avis: self._opinion(a))
            bar.addWidget(b)
        bar.addStretch(1)
        bar.addWidget(b_close)
        lay.addLayout(bar)
        self._fill()

    def _fill(self):
        self.files = self.station.archive_chart_list()
        self.table.setRowCount(len(self.files))
        for r, (path, partial) in enumerate(self.files):
            for c, val in enumerate(chart_row(path, partial)):
                item = QTableWidgetItem(val)
                if partial:
                    item.setForeground(Qt.gray)
                self.table.setItem(r, c, item)
        self.table.resizeColumnsToContents()

    def _opinion(self, avis):
        row = self.table.currentRow()
        if not (0 <= row < len(self.files)):
            return
        if not set_opinion(self.files[row][0], avis):
            self.station.notify_warning("Avis", "Fiche de la carte introuvable : avis non enregistré.")
            return
        msg = self.station.refit_readability()
        self._fill()
        self.table.selectRow(row)
        if msg:
            self.station.show_status(msg)

    def _open(self, row):
        if 0 <= row < len(self.files):
            self.station.consult_archive(self.files[row][0])
            self.accept()

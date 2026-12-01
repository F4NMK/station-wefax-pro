"""Historique des cartes du jour (Qt) : liste triée, fiche de chaque carte, consultation d'un double-clic."""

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

COLUMNS = ("Heure UTC", "Station", "Lignes", "Fin", "État", "Fichier")


def chart_row(path, partial):
    """Colonnes affichées pour une carte : heure, station, lignes, fin de carte, état, nom de fichier."""
    p = Path(path)
    meta = {}
    js = p.with_name(p.stem.replace("_carte", "") + ".json")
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
    return (hour, str(station), str(lines), reason, state, p.name)


class HistoryDialog(QDialog):
    def __init__(self, station, parent=None):
        super().__init__(parent)
        self.station = station
        self.setWindowTitle("Historique des cartes (jour UTC en cours)")
        self.resize(980, 620)
        lay = QVBoxLayout(self)
        lay.addWidget(QLabel(f"Dossier : {station.archive_dir}"))
        self.table = QTableWidget(0, len(COLUMNS))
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

    def _open(self, row):
        if 0 <= row < len(self.files):
            self.station.consult_archive(self.files[row][0])
            self.accept()

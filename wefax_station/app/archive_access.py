"""Accès aux cartes archivées, sans interface (2.16.2) : liste des cartes, chargement d'une carte pour la
consultation, règle de retour automatique à la vue en direct. Repris de app/archives.py et
app/canvas_view.py (Tkinter), utilisé aussi par l'interface Qt.
"""

import json
from pathlib import Path

import numpy as np
from PIL import Image


class ArchiveAccessMixin:
    CONSULT_IDLE_RETURN_S = 90  # 2.9.2 — consultation sans action pendant une réception : retour au direct

    def archive_chart_list(self):
        """Cartes du jour (et partielles), la plus récente d'abord : [(chemin, partielle)]."""
        base = Path(self.archive_dir)
        files = [
            p
            for p in list(base.glob("*.png")) + list((base / "partielles").glob("*.png"))
            if p.name != "logo_personnalise.png" and not p.name.startswith("reception_en_cours")
        ]
        # 2.17.1 — heure de réception lue dans le nom (AAAAMMJJ_HHMMSS_…), pas la date du fichier : chez F4NMK le
        # 01/12, une carte de 05:44 s'affichait entre celles de 18:06 et 17:24 (fichier réécrit plus tard)
        files.sort(key=lambda p: (p.name[:15], p.stat().st_mtime), reverse=True)
        return [(p, p.parent.name == "partielles") for p in files]

    def load_archive(self, path):
        """Charge une carte archivée (image, image décodée brute, fiche) pour la consulter. Renvoie la fiche
        (dict, vide si absente). Lève l'erreur si l'image est illisible."""
        p = Path(path)
        stem = p.stem
        for ending in ("_carte", "_decodee", "_traitee"):
            if stem.endswith(ending):
                stem = stem[: -len(ending)]
                break
        candidate = p.with_name(stem + ".json")
        self.current_metadata_path = candidate if candidate.exists() else None
        with Image.open(p) as im:
            image = np.asarray(im.convert("RGB")).copy()
        self.completed_rgb = image
        self.completed_raw = None
        meta = {}
        if candidate.exists():
            meta = json.loads(candidate.read_text(encoding="utf-8"))
            decoded = next((p.parent / name for name in meta.get("files", []) if "_decodee" in name), None)
            if decoded is None:
                d2 = p.parent / "details" / (stem + "_decodee.png")
                decoded = d2 if d2.exists() else None
            if decoded and decoded.exists():
                with Image.open(decoded) as im:
                    self.completed_raw = np.asarray(im.convert("L")).copy()
        if self.completed_raw is None and "_decodee" in p.stem:
            with Image.open(p) as im:
                self.completed_raw = np.asarray(im.convert("L")).copy()
        self.pin_completed = True
        self.viewing_archived_file = str(p)
        return meta

    def _live_chart_in_progress(self):
        return (
            bool(getattr(self, "rx_image_armed", False))
            and int(getattr(self, "rx_current_line", 0) or 0) >= 5
            and not getattr(self, "waiting_after_stop", False)
        )

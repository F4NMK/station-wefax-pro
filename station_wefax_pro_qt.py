#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Station WEFAX Pro — interface Qt : lanceur.

Exécution :  python station_wefax_pro_qt.py   (ou python -m station_wefax_pro_qt)
Dépendances : pip install -r requirements.txt -r requirements-qt.txt

Même moteur, mêmes réglages et mêmes archives que la version Tkinter (station_wefax_pro.py).
Ne pas lancer les deux versions en même temps : elles se disputeraient le poste et l'entrée audio.

2.20.1 — diagnostic de démarrage : une erreur Python est écrite dans
<données>/configuration/demarrage/erreur_qt.txt et la fenêtre de commande reste ouverte ; un plantage de Qt
lui-même (sans message Python) laisse sa trace dans plantage_qt.txt, au même endroit.
2.21.1 — si l'interface Tkinter a été choisie par défaut (menu Affichage › Interface au démarrage), c'est elle
qui s'ouvre ; « --qt » force l'interface Qt.
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from wefax_station.launcher import run_qt, run_tk, supervise, wanted_ui  # noqa: E402

if __name__ == "__main__":
    rc = supervise(__file__)  # 2.24.0 — gardien : relance automatique après un plantage
    if rc is not None:
        sys.exit(rc)
    if wanted_ui("qt") == "tk":
        run_tk()
        sys.exit(0)
    sys.exit(run_qt())

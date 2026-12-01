#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Station WEFAX Pro — interface Qt (aperçu 2.16.0) : lanceur.

Exécution :  python station_wefax_pro_qt.py
Dépendances : pip install -r requirements.txt -r requirements-qt.txt

Même moteur, mêmes réglages et mêmes archives que la version Tkinter (station_wefax_pro.py).
Ne pas lancer les deux versions en même temps : elles se disputeraient le poste et l'entrée audio.
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

if __name__ == "__main__":
    try:
        import PySide6  # noqa: F401
    except ImportError:
        print("PySide6 n'est pas installé. Commande : python -m pip install PySide6")
        sys.exit(1)
    from wefax_station.qt.app import main

    sys.exit(main())

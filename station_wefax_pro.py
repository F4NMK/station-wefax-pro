#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Station WEFAX Pro — F4NMK / ADRASEC : lanceur historique, gardé pour les anciens raccourcis.

Exécution :  python station_wefax_pro.py   (identique à station_wefax_pro_qt.py depuis la 2.30.0)
Dépendances : pip install -r requirements.txt -r requirements-qt.txt
"""

import sys
from pathlib import Path

# Rend le paquet wefax_station importable quel que soit le dossier courant.
sys.path.insert(0, str(Path(__file__).resolve().parent))

from wefax_station.launcher import main, supervise  # noqa: E402

if __name__ == "__main__":
    rc = supervise(__file__)  # 2.24.0 — gardien : relance automatique après un plantage
    if rc is not None:
        sys.exit(rc)
    main()

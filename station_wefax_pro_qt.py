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
"""

import sys
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))


def _diagnostic_dir():
    try:
        from wefax_station.storage.portable import default_portable_root

        d = Path(default_portable_root()) / "configuration" / "demarrage"
    except Exception:
        d = Path(__file__).resolve().parent
    try:
        d.mkdir(parents=True, exist_ok=True)
    except OSError:
        d = Path(__file__).resolve().parent
    return d


def _pause():
    try:
        input("Entrée pour fermer…")
    except EOFError:
        pass


def _run():
    import faulthandler
    import traceback

    diag = _diagnostic_dir()
    stamp = datetime.now(timezone.utc).strftime("%d/%m/%Y %H:%M:%S UTC")
    crash = None
    try:
        crash = open(diag / "plantage_qt.txt", "w", encoding="utf-8")
        crash.write(f"Démarrage de l'interface Qt le {stamp} (Python {sys.version.split()[0]})\n")
        crash.flush()
        faulthandler.enable(crash, all_threads=True)
    except OSError:
        faulthandler.enable()
    try:
        import PySide6
        from PySide6.QtCore import qInstallMessageHandler
    except ImportError as exc:
        print(f"PySide6 n'est pas installé ou ne se charge pas ({exc}). Commande : python -m pip install PySide6")
        _pause()
        return 1
    if crash is not None:
        crash.write(f"PySide6 {PySide6.__version__}\n")
        crash.flush()

        def qt_messages(_mode, _ctx, msg):  # avertissements et erreurs de Qt, gardés pour le diagnostic
            try:
                crash.write(f"Qt : {msg}\n")
                crash.flush()
            except Exception:
                pass

        qInstallMessageHandler(qt_messages)
    try:
        from wefax_station.qt.app import main

        rc = main()
    except Exception:
        tb = traceback.format_exc()
        try:
            (diag / "erreur_qt.txt").write_text(f"{stamp}\n{tb}", encoding="utf-8")
        except OSError:
            pass
        print(tb)
        print(f"\nErreur au démarrage de l'interface Qt — copie dans {diag / 'erreur_qt.txt'}")
        _pause()
        return 1
    if crash is not None:
        crash.write(f"Fin normale (code {rc})\n")
        crash.flush()
    return rc


if __name__ == "__main__":
    sys.exit(_run())

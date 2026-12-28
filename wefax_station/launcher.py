"""Démarrage de l'application : interface Tkinter (historique) ou Qt (PySide6), au choix de l'opérateur.

2.21.1 — le choix de l'interface ouverte par défaut (menu Affichage › Interface au démarrage, dans les deux
interfaces) est rangé dans <données>/configuration/interface_demarrage.json. launch.bat et launchQt.bat ouvrent
alors la même interface. Pour forcer l'autre une fois : python station_wefax_pro.py --tk  ou  --qt.
Si PySide6 manque, l'interface Tkinter s'ouvre (l'application reste utilisable).
"""

import json
import sys
from datetime import datetime, timezone
from pathlib import Path

UI_CHOICES = ("qt", "tk")


def ui_choice_path():
    from wefax_station.storage.portable import default_portable_root

    return default_portable_root() / "configuration" / "interface_demarrage.json"


def read_ui_choice():
    """« qt », « tk » ou None (aucun choix enregistré : chaque lanceur ouvre sa propre interface)."""
    try:
        ui = json.loads(ui_choice_path().read_text(encoding="utf-8")).get("ui")
    except Exception:
        return None
    return ui if ui in UI_CHOICES else None


def write_ui_choice(ui):
    if ui not in UI_CHOICES:
        raise ValueError(ui)
    p = ui_choice_path()
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps({"ui": ui}, ensure_ascii=False), encoding="utf-8")
    return p


def qt_available():
    try:
        import PySide6
    except Exception:
        return False
    return bool(PySide6.__name__)


def wanted_ui(default=None, argv=None):
    """Interface à ouvrir. 2.30.0 — audit du 19/12 : l'interface Qt est la seule proposée et maintenue ; elle
    s'ouvre toujours (PySide6 absent : message d'installation clair, plus de bascule silencieuse vers Tkinter).
    « --tk » ouvre encore l'interface Tkinter historique, non maintenue (secours et banc d'essai de l'autotest) ;
    l'ancien choix enregistré « tk » est ignoré."""
    argv = sys.argv if argv is None else argv
    return "tk" if "--tk" in argv else "qt"


def main():
    """Lanceur historique (station_wefax_pro.py) : ouvre l'interface Qt, comme station_wefax_pro_qt.py."""
    if wanted_ui() == "tk":
        return run_tk()
    return run_qt()


def _crash_trace(name):
    """2.23.2 — trace faulthandler d'un plantage natif (accès mémoire, Qt, pilote) : celle de la session
    précédente est gardée sous un nom daté si elle ne s'est pas terminée normalement (avant, elle était écrasée au
    démarrage suivant et la cause du plantage était perdue)."""
    import faulthandler

    diag = _diagnostic_dir()
    try:
        from wefax_station.app.post_mortem import keep_crash_trace

        keep_crash_trace(diag, name)
    except Exception:
        pass
    try:
        f = open(diag / name, "w", encoding="utf-8")
        f.write(f"Démarrage le {datetime.now(timezone.utc):%d/%m/%Y %H:%M:%S UTC} (Python {sys.version.split()[0]})\n")
        f.flush()
        faulthandler.enable(f, all_threads=True)
        return diag, f
    except OSError:
        if sys.stderr is not None:
            faulthandler.enable()
        return diag, None


def run_tk():
    import tkinter as tk

    from wefax_station.app.main_window import StationWefaxApp

    _diag, crash = _crash_trace("plantage_tk.txt")
    root = tk.Tk()
    app = StationWefaxApp(root)
    root.mainloop()
    if crash is not None:
        crash.write("Fin normale\n")
        crash.flush()
    return app


# ------------------------------------------------------------------ interface Qt, avec diagnostic de démarrage
# ------------------------------------------------------------------ 2.24.0 : relance automatique après un plantage
RESTART_DELAY_S = 15
RESTART_MAX = 3  # par heure : au-delà, un défaut permanent ferait boucler la relance
RESTART_WINDOW_S = 3600
CHILD_FLAG = "--enfant"
UPDATE_EXIT_CODE = 75  # 2.28.0 — même valeur que core/self_update.UPDATE_EXIT_CODE


def restart_wanted(rc):
    """Relancer après ce code de sortie ? 0 = fermeture normale, 1 = arrêt forcé (Gestionnaire des tâches),
    2 = erreur au démarrage (message déjà affiché) : non. Plantage natif (0xC0000005… sous Windows, signal
    sous Linux), abandon (3) : oui."""
    return rc is not None and (rc < 0 or rc >= 3)


def auto_restart_enabled():
    """Relance automatique active, sauf « --sans-relance », WEFAX_SANS_RELANCE=1 ou
    <données>/configuration/relance_automatique.json {"active": false}."""
    import os

    if "--sans-relance" in sys.argv or os.environ.get("WEFAX_SANS_RELANCE") == "1":
        return False
    try:
        from wefax_station.storage.portable import default_portable_root

        p = default_portable_root() / "configuration" / "relance_automatique.json"
        return bool(json.loads(p.read_text(encoding="utf-8")).get("active", True))
    except Exception:
        return True


CLOSING_FILE = "fermeture_demandee.json"
CLOSING_LIMIT_S = 30.0  # la fermeture normale prend moins de 2 s ; la garde interne (qt/view.py) agit à 20 s


def note_closing(code, reason):
    """2.42.0 — le sous-programme annonce sa fermeture au gardien (code voulu, numéro de processus)."""
    import os

    try:
        (_diagnostic_dir() / CLOSING_FILE).write_text(
            json.dumps({"pid": os.getpid(), "code": int(code), "motif": str(reason)}), encoding="utf-8")
    except (OSError, ValueError):
        pass


AWAKE_AFTER_S = 300.0  # le PC reste éveillé 5 min après une relance ; la station prend ensuite le relais


def hold_awake(on):
    """2.44.1 — empêche la mise en veille du PC pendant une relance (aucun réglage de Windows n'est changé). Nuit du 27
    au 28/12 : la station lève sa protection en se fermant ; entre deux versions, plus rien ne gardait le PC éveillé."""
    if sys.platform != "win32":
        return False
    try:
        import ctypes

        return bool(ctypes.windll.kernel32.SetThreadExecutionState(0x80000000 | (0x00000001 if on else 0)))
    except Exception:
        return False


def fresh_launcher():
    """2.44.1 — gardien relu dans la version installée. Avant, une correction du gardien n'agissait qu'après une
    fermeture et une relance à la main : le programme gardien, lui, ne redémarrait jamais. None si la relecture échoue."""
    import importlib

    try:
        return importlib.reload(sys.modules[__name__])
    except Exception as exc:
        print(f"Gardien : nouvelle version non relue ({exc}) ; la précédente continue.")
        return None


def run_child(cmd, env, limit_s=None, poll_s=0.5, awake_s=0.0):
    """Lance la station et rend son code de sortie. 2.42.0 — si elle a annoncé sa fermeture et tourne encore après
    30 s, elle est arrêtée d'ici, avec le code qu'elle voulait rendre. Le 27/12 à 17:43 UTC, la garde interne de la
    2.41.1 n'a rien pu faire pendant 4 min : le blocage gardait le verrou de Python, seul un autre programme peut agir."""
    import subprocess
    import time

    limit_s = CLOSING_LIMIT_S if limit_s is None else float(limit_s)
    flag = _diagnostic_dir() / CLOSING_FILE
    try:
        flag.unlink(missing_ok=True)
    except OSError:
        pass
    if awake_s > 0:
        hold_awake(True)
    child = subprocess.Popen(cmd, env=env)
    asked = None
    release = time.monotonic() + awake_s if awake_s > 0 else None
    while True:
        try:
            return child.wait(timeout=poll_s)
        except subprocess.TimeoutExpired:
            pass
        except KeyboardInterrupt:
            child.wait()
            raise
        if asked is None:
            if release is not None and time.monotonic() >= release:
                hold_awake(False)
                release = None
            try:
                asked = (time.monotonic(), json.loads(flag.read_text(encoding="utf-8")))
            except (OSError, ValueError):
                continue
            hold_awake(True)  # 2.44.1 — la station se ferme : le PC ne doit pas s'endormir avant la relance
            release = None
        elif time.monotonic() - asked[0] >= limit_s:
            code = int(asked[1].get("code", 0))
            print(f"Fermeture bloquée depuis {limit_s:.0f} s : la station est arrêtée par le gardien (code {code}).")
            _restart_log(0, f"fermeture bloquee ({asked[1].get('motif', '?')})")
            child.kill()
            child.wait()
            return code


def supervise(script=None, after_update=False):
    """Gardien : lance la station comme sous-programme et la relance après un plantage (2.24.0).

    F4NMK, 10-11/12/2026 : deux arrêts brutaux, la station restée arrêtée 7 h puis 13 h. Renvoie le code de
    sortie final, ou None si la station doit tourner dans ce processus (sous-programme, relance désactivée)."""
    import os
    import time

    if "--calcul-carte" in sys.argv:  # 2.44.0 — calcul d'une carte pour la station déjà ouverte (core/chart_job.py)
        from wefax_station.core.chart_job import execute

        return execute(sys.argv[sys.argv.index("--calcul-carte") + 1])
    if CHILD_FLAG in sys.argv or not auto_restart_enabled():
        return None
    if getattr(sys, "frozen", False):
        cmd = [sys.executable] + sys.argv[1:] + [CHILD_FLAG]
    else:
        cmd = [sys.executable, str(Path(script or sys.argv[0]).resolve())] + sys.argv[1:] + [CHILD_FLAG]
    starts = []
    awake_s = AWAKE_AFTER_S if after_update else 0.0
    env = dict(os.environ)
    while True:
        try:
            rc = run_child(cmd, env, awake_s=awake_s)
        except KeyboardInterrupt:
            return 0
        except OSError as exc:
            print(f"Gardien : lancement impossible ({exc}) ; démarrage direct.")
            return None
        if rc == UPDATE_EXIT_CODE:  # 2.28.0 — mise à jour appliquée : relance immédiate, hors du compte des plantages
            _restart_log(0, "mise a jour")
            print("Mise à jour appliquée : relance dans la nouvelle version.")
            env.pop("WEFAX_RELANCE_INFO", None)
            os.environ.pop("WEFAX_RELANCE_INFO", None)
            newer = fresh_launcher()
            if newer is not None and "after_update" in newer.supervise.__code__.co_varnames:
                return newer.supervise(script, after_update=True)
            awake_s = AWAKE_AFTER_S
            continue
        if not restart_wanted(rc):
            hold_awake(False)
            return rc
        hold_awake(True)
        awake_s = AWAKE_AFTER_S
        now = time.time()
        starts = [t for t in starts if now - t < RESTART_WINDOW_S] + [now]
        code = f"0x{rc & 0xFFFFFFFF:08X}" if rc >= 0 else f"signal {-rc}"
        _restart_log(len(starts), code)
        if len(starts) > RESTART_MAX:
            msg = (f"Station WEFAX PRO s'est arrêtée brutalement {len(starts)} fois en moins d'une heure (dernier "
                   f"code {code}) : relance automatique suspendue. Relancez-la vous-même ; la cause est écrite au "
                   "journal au démarrage (lignes 🩺).")
            print(msg)
            hold_awake(False)
            _pause(msg)
            return rc
        print(f"Station arrêtée brutalement (code {code}) : relance automatique dans {RESTART_DELAY_S} s "
              f"({len(starts)}/{RESTART_MAX} cette heure). Ctrl+C pour annuler.")
        env["WEFAX_RELANCE_INFO"] = f"{len(starts)};{code};{datetime.now(timezone.utc):%Y-%m-%dT%H:%M:%SZ}"
        try:
            time.sleep(RESTART_DELAY_S)
        except KeyboardInterrupt:
            return rc


def _restart_log(n, code):
    try:
        d = _diagnostic_dir()
        with open(d / "relances.csv", "a", encoding="utf-8") as f:
            f.write(f"{datetime.now(timezone.utc):%Y-%m-%dT%H:%M:%SZ};relance {n};code {code}\n")
    except OSError:
        pass


def _diagnostic_dir():
    try:
        from wefax_station.storage.portable import default_portable_root

        d = Path(default_portable_root()) / "configuration" / "demarrage"
    except Exception:
        d = Path.cwd()
    try:
        d.mkdir(parents=True, exist_ok=True)
    except OSError:
        d = Path.cwd()
    return d


def _pause(message=""):
    """Laisse lire l'erreur : console -> « Entrée pour fermer » ; .exe sans console -> fenêtre Windows (2.22.5)."""
    if sys.stdin is None or getattr(sys, "frozen", False) and sys.stdout is None:
        if sys.platform == "win32":
            try:
                import ctypes

                ctypes.windll.user32.MessageBoxW(None, (message or "Erreur au démarrage.")[-1800:],
                                                 "Station WEFAX PRO", 0x10)
            except Exception:
                pass
        return
    try:
        input("Entrée pour fermer…")
    except (EOFError, RuntimeError):
        pass


def run_qt():
    import traceback

    stamp = datetime.now(timezone.utc).strftime("%d/%m/%Y %H:%M:%S UTC")
    diag, crash = _crash_trace("plantage_qt.txt")  # 2.23.2 — la trace d'un plantage précédent est gardée
    try:
        import PySide6
        from PySide6.QtCore import qInstallMessageHandler
    except ImportError as exc:
        msg = f"PySide6 n'est pas installé ou ne se charge pas ({exc}). Commande : python -m pip install PySide6"
        print(msg)
        _pause(msg)
        return 2  # erreur de démarrage : le gardien ne relance pas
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
        _pause(f"{tb}\nErreur au démarrage de l'interface Qt — copie dans {diag / 'erreur_qt.txt'}")
        return 2  # erreur de démarrage : le gardien ne relance pas
    if crash is not None:
        crash.write(f"Fin normale (code {rc})\n")
        crash.flush()
    return rc

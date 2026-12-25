"""Mise à jour du logiciel depuis GitHub, différée à la fin de la carte en cours (2.28.0).

Audit du 19/12/2026 : la mise à jour (« git pull » puis relance à la main) coupait parfois une carte en cours.
Menu Aide › « Mettre à jour le logiciel » :

* vérifie sur GitHub s'il existe une version plus récente (« git fetch », rien n'est modifié) ;
* si l'opérateur accepte, attend qu'aucune carte ne soit en cours de tracé, qu'aucun bulletin texte ne soit
  en cours d'impression et qu'aucune session Winlink ne soit ouverte, puis fait « git pull --ff-only » ;
* la station se ferme proprement et le gardien (launcher.supervise) la relance aussitôt dans la nouvelle
  version ; sans gardien (relance désactivée), l'opérateur est invité à la relancer.

Seulement pour une installation faite par « git clone » (dossier .git présent, Git installé : PATH, Git for
Windows ou GitHub Desktop ; sinon la marche à suivre est donnée). Version
compilée (.exe) : le menu dit où télécharger la nouvelle archive. Aucune modification locale n'est écrasée :
si un fichier du programme a été modifié à la main, « git pull --ff-only » refuse et le journal le dit.
Aucune commande n'est envoyée au poste.
"""

import shutil
import subprocess
import sys
from pathlib import Path

UPDATE_EXIT_CODE = 75  # code de sortie « relancer tout de suite après une mise à jour » (gardien)
GIT_TIMEOUT_S = 90
REMOTE = "origin"
BRANCH = "main"


def program_root() -> Path:
    return Path(__file__).resolve().parents[2]


def _creation_flags():
    return getattr(subprocess, "CREATE_NO_WINDOW", 0) if sys.platform == "win32" else 0


GIT_DOWNLOAD_URL = "https://git-scm.com/download/win"
GIT_HOWTO = (
    "Git n'est pas trouvé sur ce PC. Pour l'installer (une seule fois, gratuit) :\n"
    "• soit dans une invite de commandes Windows : winget install --id Git.Git -e --source winget\n"
    f"• soit en téléchargeant « Git for Windows » sur {GIT_DOWNLOAD_URL} (installation avec les choix proposés).\n"
    "Puis fermer et relancer Station WEFAX PRO. GitHub Desktop, s'il est installé, est aussi reconnu."
)


def find_git():
    """Chemin de git.exe : PATH, puis emplacements habituels de Git for Windows et de GitHub Desktop (2.30.2 :
    F4NMK met à jour sans Git dans le PATH ; le menu disait seulement « Git n'est pas installé »)."""
    exe = shutil.which("git")
    if exe:
        return exe
    if sys.platform != "win32":
        return None
    import os

    cands = []
    for base in (os.environ.get("ProgramFiles"), os.environ.get("ProgramFiles(x86)"), os.environ.get("ProgramW6432")):
        if base:
            cands.append(Path(base) / "Git" / "cmd" / "git.exe")
    local = os.environ.get("LOCALAPPDATA")
    if local:
        cands.append(Path(local) / "Programs" / "Git" / "cmd" / "git.exe")
        desk = Path(local) / "GitHubDesktop"
        if desk.is_dir():
            for app in sorted(desk.glob("app-*"), reverse=True):
                cands.append(app / "resources" / "app" / "git" / "cmd" / "git.exe")
    return next((str(c) for c in cands if c.is_file()), None)


def _git(root, *args, timeout=GIT_TIMEOUT_S):
    exe = find_git()
    if exe is None:
        raise FileNotFoundError("git introuvable")
    p = subprocess.run([exe, "-C", str(root), *args], capture_output=True, text=True, timeout=timeout,
                       creationflags=_creation_flags(), encoding="utf-8", errors="replace")
    return p.returncode, (p.stdout or "").strip(), (p.stderr or "").strip()


def availability(root=None):
    """(possible, raison) : la mise à jour intégrée est-elle utilisable ici ?"""
    root = Path(root or program_root())
    if getattr(sys, "frozen", False):
        return False, ("version compilée (.exe) : téléchargez la nouvelle archive "
                       "station_wefax_pro_X.Y.Z_windows.zip et remplacez le dossier du programme")
    if not (root / ".git").exists():
        return False, "le dossier du programme n'est pas un clone Git (installation par archive)"
    if find_git() is None:
        return False, GIT_HOWTO
    return True, ""


def check(root=None):
    """Interroge GitHub. Renvoie {"ok", "behind", "subjects", "local_changes", "error"} ; ne modifie rien."""
    root = Path(root or program_root())
    out = {"ok": False, "behind": 0, "subjects": [], "local_changes": [], "error": ""}
    possible, why = availability(root)
    if not possible:
        out["error"] = why
        return out
    try:
        rc, _o, err = _git(root, "fetch", "-q", REMOTE, BRANCH)
        if rc:
            out["error"] = f"GitHub injoignable ({err or rc})"
            return out
        rc, o, err = _git(root, "rev-list", "--count", f"HEAD..{REMOTE}/{BRANCH}")
        if rc:
            out["error"] = err or "comparaison impossible"
            return out
        out["behind"] = int(o or 0)
        if out["behind"]:
            _rc, o, _e = _git(root, "log", "--format=%s", f"HEAD..{REMOTE}/{BRANCH}")
            out["subjects"] = [s for s in o.splitlines() if s.strip()][:10]
        _rc, o, _e = _git(root, "status", "--porcelain", "-uno")
        out["local_changes"] = [s[3:] for s in o.splitlines() if s.strip()]
        out["ok"] = True
    except (OSError, subprocess.SubprocessError, ValueError) as exc:
        out["error"] = repr(exc)
    return out


def apply(root=None):
    """« git pull --ff-only ». Renvoie (réussi, message)."""
    root = Path(root or program_root())
    possible, why = availability(root)
    if not possible:
        return False, why
    try:
        rc, o, err = _git(root, "pull", "--ff-only", "-q", REMOTE, BRANCH, timeout=180)
    except (OSError, subprocess.SubprocessError) as exc:
        return False, repr(exc)
    if rc:
        return False, (err or o or f"code {rc}")
    return True, "mise à jour appliquée"


def can_update_now(station, chart_margin_min=None) -> tuple:
    """(oui, raison d'attendre) : rien qui serait coupé par une fermeture ?
    chart_margin_min (2.39.1) : minutes à garder avant la prochaine carte ; 0 = ne pas regarder le programme."""
    margin = UPDATE_CHART_MARGIN_MIN if chart_margin_min is None else chart_margin_min
    s = station
    line = int(getattr(s, "rx_current_line", 0) or 0)
    drawing = line >= 3 and not getattr(s, "waiting_after_stop", False) and (
        getattr(s, "rx_image_armed", False) or line >= 10)
    if drawing and getattr(s, "rx_decoding_active", True):
        return False, f"carte en cours (ligne {line})"
    arb = getattr(s, "hybrid_arbiter", None)
    if arb is not None:
        import time

        if time.monotonic() - float(getattr(arb, "rtty_last_text_mono", 0.0) or 0.0) < 30.0:
            return False, "bulletin texte en cours"
    if getattr(s, "winlink_session_active", False):
        return False, "session Winlink ouverte"
    if getattr(s, "aprs_session_active", False):
        return False, "veille APRS en cours"
    if getattr(s, "carrier_scan_active", False) or getattr(s, "connection_busy", False):
        return False, "scan ou connexion en cours"
    # 2.32.3 — seconde passe et fusion d'une carte qui vient d'être archivée : le 19/12 à 21:35:20, la mise à jour
    # a redémarré la station 2 s après l'enregistrement de la carte DDH3, sans sa seconde passe
    import threading

    if any(t.name in ("seconde_passe", "fusion_rediffusions") and t.is_alive() for t in threading.enumerate()):
        return False, "seconde passe de la dernière carte en cours"
    # 2.32.3 — pas de redémarrage juste avant une carte : il faut ≈ 75 s pour relancer, relier le poste et trouver
    # la fréquence ; le 19/12, la carte DDH3 de 21:36 a été manquée après le redémarrage de 21:35:20
    # 2.33.4 — ni juste après l'heure d'une carte : le START et le phasage arrivent dans la première minute, avant
    # toute ligne tracée. Le 20/12, mises à jour appliquées à 10:29:01 et 11:35:01, une seconde après l'heure des
    # cartes de 10:29 et 11:35 : START manqué, les deux cartes rangées dans « partielles »
    nxt = minutes_to_next_chart(s) if margin > 0 else None
    if nxt is not None and nxt < margin:
        if nxt < 0:
            return False, f"carte commencée il y a {-nxt:.0f} min (début de carte attendu)"
        return False, f"carte prévue dans {nxt:.0f} min"
    rec = getattr(s, "audio_recorder", None)
    if rec is not None and getattr(rec, "active", False):
        return False, "enregistrement audio en cours"
    return True, ""


UPDATE_CHART_MARGIN_MIN = 4
UPDATE_AFTER_CHART_MIN = 3  # 2.33.4 — minutes après l'heure d'une carte pendant lesquelles on n'installe rien


def minutes_to_next_chart(station):
    """Minutes avant la prochaine carte du programme suivi (familles écoutée et de référence), ou None.
    Négatif si l'heure d'une carte est passée depuis moins de UPDATE_AFTER_CHART_MIN minutes (2.33.4)."""
    from datetime import datetime, timezone

    arb = getattr(station, "hybrid_arbiter", None)
    if arb is None:
        return None
    try:
        from wefax_station.core.schedules import upcoming_charts

        from datetime import timedelta

        now = datetime.now(timezone.utc)
        since = now - timedelta(minutes=UPDATE_AFTER_CHART_MIN)
        best = None
        for fam in {arb.preferred_family(), arb.upcoming_wefax_family()}:
            if not fam:
                continue
            ev = upcoming_charts(arb.effective_slots(fam), since, horizon_min=60 + UPDATE_AFTER_CHART_MIN, n=1)
            if ev:
                m = (ev[0][0] - now).total_seconds() / 60.0
                best = m if best is None else min(best, m)
        return best
    except Exception:
        return None


def supervised() -> bool:
    """Vrai si la station tourne sous le gardien (relance automatique)."""
    from wefax_station.launcher import CHILD_FLAG

    return CHILD_FLAG in sys.argv

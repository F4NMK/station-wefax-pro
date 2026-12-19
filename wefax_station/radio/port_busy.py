"""Port série tenu par un autre programme : reconnaître le cas, nommer les suspects, revenir seul à la normale.

2.22.4 — F4NMK, 04/12/2026 : après l'installation d'un logiciel FT8 (Decodium, dérivé de WSJT-X), Windows
refusait l'ouverture de COM14 (port CI-V de l'IC-705) et de COM15 : « PermissionError(13, 'Accès refusé') ».
L'application prenait ce refus pour un poste éteint (« Allumez la radio ») et relançait toutes les 15 s une
recherche complète de 13 s. Désormais :

* un refus d'ouverture est reconnu comme « port occupé » : les autres vitesses ne sont pas essayées ;
* l'opérateur est prévenu une fois, avec les programmes radio ouverts qui peuvent tenir le port ;
* tant que le port reste occupé, seul un essai d'ouverture d'une milliseconde est refait (pas de recherche
  complète) ; dès qu'il est libéré, la connexion et le scan reprennent d'eux-mêmes, sans rien régler.

L'application ne ferme jamais un autre programme et ne touche pas à ses réglages : c'est à l'opérateur de le
faire. Aucune commande n'est envoyée au poste par l'essai d'ouverture (RTS et DTR bas, aucune écriture).
"""

import subprocess
import sys

# fragment du nom du processus (minuscules) -> nom affiché ; logiciels qui ouvrent couramment le port CAT / PTT
KNOWN_SERIAL_PROGRAMS = (
    ("decodium", "Decodium"),
    ("wsjtx", "WSJT-X"),
    ("jtdx", "JTDX"),
    ("mshv", "MSHV"),
    ("js8call", "JS8Call"),
    ("jt9", "WSJT-X (décodeur jt9)"),
    ("rigctld", "Hamlib rigctld"),
    ("flrig", "flrig"),
    ("fldigi", "fldigi"),
    ("omnirig", "OmniRig"),
    ("hamradiodeluxe", "Ham Radio Deluxe"),
    ("hrdlogbook", "Ham Radio Deluxe"),
    ("wfview", "wfview"),
    ("cs-705", "Icom CS-705"),
    ("cs705", "Icom CS-705"),
    ("n1mm", "N1MM Logger+"),
    ("log4om", "Log4OM"),
    ("rms express", "Winlink Express"),
    ("vara", "VARA"),
    ("chirp", "CHIRP"),
    ("meshtastic", "Meshtastic"),
    ("meshsense", "MeshSense"),
    ("ferrite", "Ferrite Console"),
    ("arduino", "Arduino IDE (moniteur série)"),
    ("putty", "PuTTY"),
    ("teraterm", "Tera Term"),
    ("ttermpro", "Tera Term"),
    ("termite", "Termite"),
    ("realterm", "RealTerm"),
    ("gpsd", "gpsd"),
)


def is_busy_error(exc) -> bool:
    """Vrai si l'ouverture a échoué parce qu'un autre programme tient le port (et non parce qu'il n'existe pas)."""
    if isinstance(exc, PermissionError) or getattr(exc, "errno", None) in (13, 16):
        return True
    text = repr(exc).lower()
    return any(w in text for w in ("permissionerror", "accès refusé", "acces refuse", "access is denied",
                                   "access denied", "resource busy", "device or resource busy"))


def suspect_programs(names=None) -> list:
    """Programmes radio / série ouverts qui peuvent tenir un port COM (noms affichés, sans doublon).

    names : liste de noms de processus (tests) ; sinon lue par « tasklist » sous Windows. Liste vide si
    impossible à savoir.
    """
    if names is None:
        names = _process_names()
    found = []
    for n in names:
        low = str(n).lower()
        for key, label in KNOWN_SERIAL_PROGRAMS:
            if key in low and label not in found:
                found.append(label)
    return found


def _process_names() -> list:
    if sys.platform != "win32":
        return []
    try:
        out = subprocess.run(
            ["tasklist", "/FO", "CSV", "/NH"],
            capture_output=True,
            text=True,
            timeout=4,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        ).stdout
    except (OSError, subprocess.SubprocessError):
        return []
    names = []
    for line in out.splitlines():
        if line.startswith('"'):
            names.append(line.split('","', 1)[0].strip('"'))
    return names


def format_duration(seconds) -> str:
    """« 2 h 05 min », « 12 min », « moins d'une minute »."""
    s = max(0, int(seconds or 0))
    h, m = divmod(s // 60, 60)
    if h:
        return f"{h} h {m:02d} min"
    return f"{m} min" if m else "moins d'une minute"


def busy_alert_text(ports, elapsed_s=0.0, suspects=()) -> str:
    """2.28.0 — texte du bandeau rouge et du rappel horaire (journal) tant que le port reste occupé."""
    which = ", ".join(ports)
    who = f" ({', '.join(suspects)} ?)" if suspects else ""
    since = f" depuis {format_duration(elapsed_s)}" if elapsed_s >= 60 else ""
    return (f"⛔ AUCUNE RÉCEPTION{since} : le port {which} du poste est tenu par un autre programme{who}. "
            "Fermez-le ; la station reprend seule dès qu'il est libéré (nouvel essai toutes les 15 s).")


def busy_message(ports, last_good=None, suspects=()) -> str:
    """Texte pour l'opérateur (journal et barre d'état)."""
    ports = list(ports)
    which = ", ".join(ports)
    radio = ""
    if last_good and last_good in ports:
        radio = f" — {last_good} est le port qui commandait votre poste"
    who = (f" Programme(s) radio ouvert(s) qui peuvent le tenir : {', '.join(suspects)}." if suspects
           else " Un logiciel radio (FT8, CAT, PTT, terminal série) l'a probablement ouvert.")
    return (f"🔒 Port {which} occupé par un autre programme (Windows : accès refusé){radio}.{who} "
            "Fermez ce programme, ou retirez-lui le contrôle CAT / PTT de ce poste. La station reprend seule "
            "la liaison et le scan dès que le port est libéré : rien à régler.")

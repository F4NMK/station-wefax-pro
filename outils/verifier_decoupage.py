"""Vérifie que la logique ne dépend pas de l'interface (2.15.14, étape 6 de MODULES.md).

Règles, pour les paquets sans interface (core, dsp, radio, rtty, weather, storage, winlink, sim), l'arbitre et
le planificateur (hybrid/), et les mixins de logique de l'application (radio_link, scanner, reception,
spectral_watch) :
  1. aucun import de tkinter, de wefax_station.ui ou de wefax_station.app ;
  2. aucun widget (lbl_, btn_, cmb_…), ni root, canvas, file ui_events, fenêtre bulletins_ui ;
  3. ni .after(), ni messagebox / filedialog ;
  4. aucune méthode interne de l'interface (self._xxx() définie seulement dans un mixin d'affichage,
     self.app._xxx) : seulement les services publics (INTERFACE.md, section 2).

Utilisation : python outils/verifier_decoupage.py  (code de sortie 1 s'il reste un écart)
"""

import ast
import glob
import os
import re
import sys

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ROOT = os.path.join(HERE, "wefax_station")
UI_PREFIXES = ("lbl_", "btn_", "cmb_", "ent_", "grp_", "tree_", "txt_", "sld_", "chk_", "spn_")
UI_ATTRS = {"root", "canvas", "stage_badge_widgets", "bulletins_ui", "ui_events", "tree_freqs"}
APP_LOGIC = [
    "app/station_core.py", "app/radio_link.py", "app/scanner.py", "app/reception.py", "app/spectral_watch.py",
    "app/operator_profile.py", "app/chart_stamp.py", "app/audio_recording.py",
    "app/archive_access.py", "app/station_actions.py", "app/bulletin_compose.py", "app/winlink_link.py", "app/post_mortem.py",
]
HYB_LOGIC = [
    "hybrid/arbiter.py", "hybrid/scheduler.py", "hybrid/planner.py", "hybrid/observed_programme.py",
    "hybrid/official_sources.py", "hybrid/text_station_health.py",
]
PKGS = ["core", "dsp", "radio", "rtty", "weather", "storage", "winlink", "sim"]
# modules d'interface sans Tkinter (dessin PIL) partagés par toutes les interfaces
SHARED_MODULES = {"wefax_station.ui.logo", "wefax_station.ui.theme"}


def _rel_mod(module):
    return module.replace("wefax_station.", "", 1).replace(".", "/") + ".py"


def logic_files():
    out = []
    for p in PKGS:
        out += sorted(glob.glob(os.path.join(ROOT, p, "*.py")))
    out += [os.path.join(ROOT, f) for f in APP_LOGIC + HYB_LOGIC]
    return out


def _rel(path):
    return os.path.relpath(path, ROOT).replace(os.sep, "/")


def check():
    """Liste des écarts [(fichier, ligne, motif)] ; vide si la logique est indépendante de l'interface."""
    defs = {}
    for f in glob.glob(os.path.join(ROOT, "app", "*.py")):
        for m in re.finditer(r"^    def (\w+)\(", open(f, encoding="utf-8").read(), re.M):
            defs.setdefault(m.group(1), set()).add(_rel(f))
    logic_defs = {k for k, v in defs.items() if v & set(APP_LOGIC)}
    viol = []
    for f in logic_files():
        rel = _rel(f)
        tree = ast.parse(open(f, encoding="utf-8").read())
        app_like = rel in APP_LOGIC or rel in HYB_LOGIC
        for node in ast.walk(tree):
            if isinstance(node, (ast.Import, ast.ImportFrom)):
                mods = [a.name for a in node.names] if isinstance(node, ast.Import) else [node.module or ""]
                if any(m.split(".")[0] == "tkinter" or (m.startswith(("wefax_station.ui", "wefax_station.app"))
                       and m not in SHARED_MODULES and _rel_mod(m) not in APP_LOGIC) for m in mods):
                    viol.append((rel, node.lineno, "import " + ",".join(mods)))
            if isinstance(node, ast.Attribute):
                base = node.value
                owner = None
                if isinstance(base, ast.Name) and base.id == "self":
                    owner = "self"
                elif (isinstance(base, ast.Attribute) and base.attr == "app" and isinstance(base.value, ast.Name)
                      and base.value.id == "self"):
                    owner = "self.app"
                core_queue = rel == "app/station_core.py" and node.attr == "ui_events"  # file du socle commun
                if owner and not core_queue and (app_like or node.attr != "root") and (
                    node.attr in UI_ATTRS or node.attr.startswith(UI_PREFIXES)
                ):
                    viol.append((rel, node.lineno, f"{owner}.{node.attr}"))
                if node.attr in ("after", "after_cancel", "messagebox", "filedialog"):
                    viol.append((rel, node.lineno, "." + node.attr))
                if owner == "self.app" and node.attr.startswith("_") and not node.attr.startswith("__"):
                    viol.append((rel, node.lineno, f"self.app.{node.attr}"))
            if (rel in APP_LOGIC and isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
                    and isinstance(node.func.value, ast.Name) and node.func.value.id == "self"):
                n = node.func.attr
                if n.startswith("_") and not n.startswith("__") and n in defs and n not in logic_defs:
                    viol.append((rel, node.lineno, f"self.{n}() : méthode interne de l'interface"))
    return viol


def options_read_by_logic():
    """Réglages lus ou écrits par la logique avec .get() / .set() (variables d'options)."""
    names = set()
    for f in [os.path.join(ROOT, x) for x in APP_LOGIC + HYB_LOGIC]:
        src = open(f, encoding="utf-8").read()
        names |= set(re.findall(r"self\.(?:app\.)?(\w+_var|apply_usb_offset)\.(?:get|set)\(", src))
        names |= set(re.findall(r"getattr\(self(?:\.app)?, \"(\w+_var)\"", src))
    return names


def host_services():
    """Services publics de l'interface appelés par la logique (self.x() / self.app.x() définis seulement dans
    un mixin d'affichage ou de cycle de vie) : c'est le contrat qu'une interface Qt doit fournir."""
    defs = {}
    for f in glob.glob(os.path.join(ROOT, "app", "*.py")):
        for m in re.finditer(r"^    def (\w+)\(", open(f, encoding="utf-8").read(), re.M):
            defs.setdefault(m.group(1), set()).add(_rel(f))
    logic_defs = {k for k, v in defs.items() if v & set(APP_LOGIC)}
    used = set()
    for f in [os.path.join(ROOT, x) for x in APP_LOGIC + HYB_LOGIC]:
        src = open(f, encoding="utf-8").read()
        used |= set(re.findall(r"self\.(?:app\.)?([a-z]\w*)\(", src))
    return sorted(n for n in used if n in defs and n not in logic_defs)


if __name__ == "__main__":
    v = check()
    for rel, line, what in v:
        print(f"{rel}:{line}  {what}")
    print(f"{len(logic_files())} fichiers de logique ; {len(v)} écart(s)")
    sys.exit(1 if v else 0)

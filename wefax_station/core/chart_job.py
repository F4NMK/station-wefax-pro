"""Seconde passe d'une carte dans un programme séparé, à priorité basse (2.44.0).

La recherche d'échos et de QRM occupe un processeur pendant une minute ou deux. Faite dans un fil de la station, elle se
partageait le verrou de Python avec la réception et l'interface : au contrôle automatique, l'essai de l'interface passait de
40 à plus de 100 s. Ici, la station écrit les données de la carte dans un dossier temporaire, lance
« station_wefax_pro.py --calcul-carte <dossier> » et relit le résultat. Rien d'autre n'est ouvert : ni radio, ni audio, ni fenêtre.
"""

import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import numpy as np

JOB_FLAG = "--calcul-carte"
LIMIT_S = 900.0


def command(folder):
    from wefax_station.version import LAUNCHER_SCRIPT

    if getattr(sys, "frozen", False):
        return [sys.executable, JOB_FLAG, str(folder)]
    return [sys.executable, str(LAUNCHER_SCRIPT), JOB_FLAG, str(folder)]


def execute(folder):
    """Côté programme séparé : lit la carte, calcule, écrit le résultat. Renvoie le code de sortie."""
    from wefax_station.dsp.second_pass import build_second_pass

    folder = Path(folder)
    try:
        os.nice(10)
    except (AttributeError, OSError):
        pass  # Windows : priorité donnée au lancement
    params = json.loads((folder / "carte.json").read_text(encoding="utf-8"))
    with np.load(folder / "carte.npz", allow_pickle=False) as d:
        raw, sound, sizes = d["raw"], d["sound"], d["sizes"]
    ends = np.cumsum(sizes)
    audio = [sound[e - n : e] for n, e in zip(sizes, ends)]
    params["restore"] = tuple(params["restore"])
    res = build_second_pass(raw=raw, audio=audio, **params)
    if res is None:
        return 4
    np.savez(folder / "partiel.npz", decodee=res["decodee"], confiance=res["confiance"], corps=res["corps"])
    (folder / "bilan.json").write_text(json.dumps(res["bilan"], default=float), encoding="utf-8")
    (folder / "partiel.npz").replace(folder / "resultat.npz")
    return 0


def run(params, limit_s=LIMIT_S, poll_s=0.25):
    """Côté station : même résultat que build_second_pass(**params), calculé ailleurs. None si l'arrêt est demandé."""
    params = dict(params)
    cancel = params.pop("cancel", None) or (lambda: False)
    raw, audio = np.asarray(params.pop("raw")), [np.asarray(a) for a in params.pop("audio")]
    folder = Path(tempfile.mkdtemp(prefix="wefax_carte_"))
    try:
        np.savez(folder / "carte.npz", raw=raw, sound=np.concatenate(audio), sizes=np.array([len(a) for a in audio], np.int64))
        (folder / "carte.json").write_text(json.dumps(params), encoding="utf-8")
        flags = getattr(subprocess, "CREATE_NO_WINDOW", 0) | getattr(subprocess, "BELOW_NORMAL_PRIORITY_CLASS", 0)
        env = dict(os.environ, OMP_NUM_THREADS="1", OPENBLAS_NUM_THREADS="1", MKL_NUM_THREADS="1")
        with open(folder / "sortie.txt", "wb") as out:
            child = subprocess.Popen(command(folder), env=env, stdin=subprocess.DEVNULL, stdout=out, stderr=out, creationflags=flags)
            t0 = time.monotonic()
            while child.poll() is None:
                if cancel() or time.monotonic() - t0 > limit_s:
                    child.kill()
                    child.wait()
                    if cancel():
                        return None
                    raise TimeoutError(f"calcul arrêté après {limit_s:.0f} s")
                time.sleep(poll_s)
        if child.returncode != 0:
            tail = (folder / "sortie.txt").read_text(encoding="utf-8", errors="replace").strip()[-300:]
            raise RuntimeError(f"calcul séparé, code {child.returncode} : {tail}")
        with np.load(folder / "resultat.npz", allow_pickle=False) as d:
            res = {k: d[k] for k in ("decodee", "confiance", "corps")}
        res["bilan"] = json.loads((folder / "bilan.json").read_text(encoding="utf-8"))
        return res
    finally:
        shutil.rmtree(folder, ignore_errors=True)

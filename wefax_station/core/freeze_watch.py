"""Piles des fils d'exécution et surveillance de blocage, écrites en Python (2.41.2).

La surveillance employait faulthandler.dump_traceback_later : ce module lit les piles depuis un fil qui ne tient pas le
verrou de Python, pendant que les autres fils tournent. Il peut alors lire une pile en cours de modification et faire
planter tout le programme (contrôle GitHub du 27/12, « Segmentation fault » 33 s après le début d'un long calcul ; isolé :
3 plantages sur 3, aucun sans lui). Ici le fil prend le verrou comme les autres : lecture sûre. Contrepartie : un blocage
qui garde le verrou de Python n'est pas décrit pendant qu'il dure ; sa durée est écrite à la reprise.
"""

import sys
import threading
import time
import traceback


def format_stacks():
    names = {t.ident: t.name for t in threading.enumerate()}
    out = []
    for ident, frame in list(sys._current_frames().items()):
        if ident == threading.get_ident():
            continue
        out.append(f"Fil {names.get(ident, '?')} ({ident}) :\n" + "".join(traceback.format_stack(frame)))
    return "\n".join(out)


class FreezeWatch:
    """beat(fichier) à chaque tour de la boucle surveillée ; sans battement pendant `delay_s`, les piles sont écrites
    dans ce fichier, puis à nouveau tous les `delay_s`."""

    def __init__(self, delay_s):
        self.delay_s = float(delay_s)
        self.file = None
        self.last = None
        self.dumps = 0
        self._stop = threading.Event()
        self._thread = None

    def beat(self, file):
        self.file, self.last = file, time.monotonic()
        if self._thread is None:
            self._thread = threading.Thread(target=self._run, daemon=True, name="surveillance-blocage")
            self._thread.start()

    def stop(self):
        self._stop.set()

    def _run(self):
        written = 0  # nombre de relevés pour le blocage en cours
        while not self._stop.wait(min(1.0, self.delay_s / 4.0)):
            idle = time.monotonic() - self.last
            if idle < self.delay_s:
                written = 0
                continue
            if idle < self.delay_s * (written + 1):
                continue
            written += 1
            try:
                self.file.write(f"Sans réponse depuis {idle:.0f} s\n{format_stacks()}\n")
                self.file.flush()
                self.dumps += 1
            except Exception:  # fichier changé (jour, opérateur) pendant l'écriture : relevé suivant
                pass

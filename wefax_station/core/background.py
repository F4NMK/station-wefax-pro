"""Calculs longs hors du fil de l'interface (2.15.12), sans dépendance à l'interface.

`LatestJob` : un seul calcul à la fois dans un fil de travail ; le résultat est appliqué par `poll()`,
appelé depuis le fil de l'interface (minuterie Tkinter ou QTimer). Si un calcul est encore en cours, la
demande suivante est simplement sautée : pour un aperçu, seul le plus récent compte.

Les fonctions confiées ici ne doivent manipuler que des copies de tableaux (aucun widget).
"""

from concurrent.futures import ThreadPoolExecutor


class LatestJob:
    def __init__(self, name="calcul"):
        self._pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix=name)
        self._fut = None
        self._apply = None
        self.skipped = 0
        self.done_count = 0

    def busy(self):
        return self._fut is not None and not self._fut.done()

    def submit(self, work, apply):
        """Lance work() en arrière-plan ; apply(résultat) sera appelé par poll(). Faux si un calcul tourne déjà."""
        self.poll()
        if self.busy():
            self.skipped += 1
            return False
        self._fut = self._pool.submit(work)
        self._apply = apply
        return True

    def poll(self):
        """À appeler depuis le fil de l'interface. Applique le résultat terminé, s'il y en a un.
        Une exception du calcul est relancée ici (le fil de l'interface la journalise)."""
        fut, apply = self._fut, self._apply
        if fut is None or not fut.done():
            return False
        self._fut = self._apply = None
        result = fut.result()
        self.done_count += 1
        if apply is not None:
            apply(result)
        return True

    def wait(self, timeout=None):
        """Attend la fin du calcul en cours puis l'applique (tests, fermeture)."""
        fut = self._fut
        if fut is not None:
            fut.result(timeout=timeout)
        return self.poll()

    def shutdown(self):
        self._pool.shutdown(wait=False, cancel_futures=True)

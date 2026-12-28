"""Chasse au parasite du secteur : débrancher un appareil, voir l'effet aussitôt (2.46.0).

Le parasite de F4NMK arrive en bouffées, 100 par seconde (dsp/mains_noise.py). Sa hauteur au-dessus du bruit calme se lit sur
4,5 s de son : 0,6 dB pour un bruit sans rythme, 3 à 13 dB chez lui le 27/12/2026. Mais elle varie aussi toute seule, du simple
au triple en quelques minutes : une seule lecture ne prouve rien. Un appareil n'est donc désigné qu'après trois temps, branché,
débranché, rebranché : le parasite doit tomber, puis revenir.

Aucune interface ici ; aucune commande au poste.
"""

from __future__ import annotations

import numpy as np

WINDOW_S = 4.5  # durée d'une lecture
SETTLE_S = 6.0  # après un branchement : la lecture en cours mélange les deux états
NEED = 6  # lectures par temps (≈ 27 s)
SPAN_S = 75.0  # seules les lectures proches du branchement comptent
ABSENT_DB, WEAK_DB, STRONG_DB = 1.5, 3.0, 6.0
MIN_DROP_DB = 2.0


def level_word(db):
    """(mot, couleur) pour une hauteur de bouffées en dB."""
    if db is None:
        return "pas de mesure", "#94a3b8"
    if db < ABSENT_DB:
        return "absent", "#22c55e"
    if db < WEAK_DB:
        return "faible", "#a3e635"
    if db < STRONG_DB:
        return "net", "#f59e0b"
    return "fort", "#ef4444"


def read_level(ring, fs):
    """Lecture sur le dernier son reçu : {'db', 'gain_db', 'secteur_hz'}, ou None (son absent ou trop court)."""
    from scipy.signal import resample_poly

    from wefax_station.dsp.mains_noise import measure

    y = np.asarray(ring, dtype=np.float32)
    if len(y) < 4.2 * fs or not np.any(y[: int(0.5 * fs)]) or not np.any(y[-int(0.5 * fs):]):
        return None
    k = int(fs // 11025)
    if k > 1:
        y, fs = resample_poly(y, 1, k), fs / k
    m = measure(y, fs)
    if m is None:
        return None
    return {"db": max(0.0, m["bouffee_db"]), "gain_db": max(0.0, m["gain_possible_db"]), "secteur_hz": m["secteur_hz"]}


class QrmHunt:
    def __init__(self):
        self.points = []  # (instant, dB, lecture utilisable pour un essai)
        self.trials = []  # {"nom", "coupe": instant, "remis": instant ou None, "fini": verdict final ou None}

    def add(self, t, db, usable=True):
        self.points.append((float(t), float(db), bool(usable)))
        if len(self.points) > 4000:
            del self.points[:1000]

    @property
    def open_trial(self):
        return self.trials[-1] if self.trials and self.trials[-1]["remis"] is None else None

    def unplug(self, t, name):
        """L'appareil vient d'être débranché."""
        if self.open_trial is None:
            self.trials.append({"nom": (name or "").strip() or f"Appareil {len(self.trials) + 1}", "coupe": float(t), "remis": None})
        return self.trials[-1]

    def replug(self, t):
        if self.open_trial is not None:
            self.trials[-1]["remis"] = float(t)

    def usable_count(self, now, since=None):
        """Lectures utilisables depuis `since` (ou depuis le dernier branchement) : l'essai peut-il commencer ?"""
        last = max([x for tr in self.trials for x in (tr["coupe"], tr["remis"]) if x is not None], default=-1e18)
        start = max(last + SETTLE_S, now - SPAN_S) if since is None else since
        return sum(1 for t, _v, ok in self.points if ok and t >= start)

    def _between(self, a, b):
        return [v for t, v, ok in self.points if ok and a <= t <= b]

    def result(self, i, now=None):
        """État d'un essai : médianes des trois temps, nombre de lectures, verdict (code, phrase)."""
        tr = self.trials[i]
        now = self.points[-1][0] if now is None and self.points else (now or 0.0)
        prev = max([x for t in self.trials[:i] for x in (t["coupe"], t["remis"]) if x is not None], default=-1e18)
        following = self.trials[i + 1]["coupe"] if i + 1 < len(self.trials) else now
        off_end = tr["remis"] if tr["remis"] is not None else now
        before = self._between(max(prev + SETTLE_S, tr["coupe"] - SPAN_S), tr["coupe"])
        off = self._between(max(tr["coupe"] + SETTLE_S, off_end - SPAN_S), off_end)
        after = [] if tr["remis"] is None else self._between(tr["remis"] + SETTLE_S, min(tr["remis"] + SETTLE_S + SPAN_S, following))
        med = [float(np.median(x)) if x else None for x in (before, off, after)]
        out = {"nom": tr["nom"], "avant": med[0], "coupe": med[1], "apres": med[2], "n": (len(before), len(off), len(after))}
        out["code"], out["texte"] = self._verdict(tr, before, off, after, med)
        if out["code"] == "retour" and now > tr["remis"] + SETTLE_S + SPAN_S:
            # 2.48.0 — onglet quitté ou son perdu pendant la vérification : sans cela, l'essai suivant restait bloqué
            out["code"], out["texte"] = "court", "Vérification interrompue : recommencez cet essai."
        return out

    @staticmethod
    def _limit(*groups):
        """Baisse exigée : 2 dB, davantage si le parasite varie déjà tout seul."""
        dev = np.concatenate([np.asarray(g) - np.median(g) for g in groups if len(g)])
        return max(MIN_DROP_DB, 2.0 * 1.4826 * float(np.median(np.abs(dev))))

    def _verdict(self, tr, before, off, after, med):
        if len(before) < NEED:
            return "court", "Pas assez de lectures avant de débrancher : recommencez cet essai."
        if med[0] < ABSENT_DB:
            return "rien", "Le parasite était déjà absent avant de débrancher : rien à conclure."
        if len(off) < NEED:
            if tr["remis"] is not None:
                return "court", "Rebranché trop vite : laissez l'appareil débranché environ 30 secondes."
            return "mesure", f"Mesure en cours, laissez débranché ({len(off)}/{NEED})."
        drop = med[0] - med[1]
        lim = self._limit(before, off)
        # la baisse doit aussi séparer les deux séries, pas seulement leurs milieux
        clear = np.percentile(off, 75) < np.percentile(before, 25)
        if drop < lim or not clear:
            return "innocent", "Sans effet net : ce n'est pas lui, ou pas lui seul. Vous pouvez rebrancher."
        if tr["remis"] is None:
            return "suspect", f"Le parasite a baissé de {drop:.0f} dB. Rebranchez pour vérifier qu'il revient."
        if len(after) < NEED:
            return "retour", f"Vérification, laissez branché ({len(after)}/{NEED})."
        if med[2] - med[1] >= 0.6 * drop and np.percentile(off, 75) < np.percentile(after, 25):
            return "coupable", f"C'est lui : {drop:.0f} dB de moins débranché, et le parasite revient avec lui."
        return "hasard", "Le parasite n'est pas revenu en rebranchant : coïncidence probable. Refaites l'essai."

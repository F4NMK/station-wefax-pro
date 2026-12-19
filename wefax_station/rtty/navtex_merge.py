"""Combinaison des rediffusions d'un message NAVTEX (2.25.0).

Une station NAVTEX rediffuse ses messages en cours de validité (même identifiant B1 B2 B3B4) à chacune de
ses vacations, toutes les 4 h. Un récepteur NAVTEX ordinaire n'imprime pas un message déjà reçu avec moins de
4 % d'erreurs, mais n'exploite pas deux copies abîmées. Ici, chaque copie reçue est gardée (96 h) et, dès
qu'une deuxième copie arrive, les copies sont alignées caractère par caractère et combinées par vote :

* la copie la moins abîmée sert de référence ; les autres lui sont alignées (difflib : un caractère perdu ou
  en trop dans une copie ne décale pas tout le reste) ;
* pour chaque position, chaque copie vote pour son caractère, avec un poids qui baisse avec son taux
  d'erreur ; « * » (caractère illisible, voir rtty/sitorb.py) ne vote pas ;
* une position où aucune copie n'a de caractère lisible reste « * » : rien n'est inventé.

Le message combiné est écrit à part ; les copies d'origine ne sont jamais modifiées.
"""

from __future__ import annotations

from wefax_station.core.errors import note_swallowed
import difflib
import json
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path

UNKNOWN = "*"


def merge_copies(copies):
    """copies : [(texte, taux d'erreur 0..1)]. Renvoie (texte combiné, illisibles dans la meilleure copie,
    illisibles après combinaison)."""
    copies = [(str(t), float(e)) for t, e in copies if t]
    if not copies:
        return "", 0, 0
    copies.sort(key=lambda c: (c[1], c[0].count(UNKNOWN)))
    ref, ref_err = copies[0]
    votes = [defaultdict(float) for _ in ref]
    # pour l'alignement, « * » ne doit ressembler à rien : ni à un caractère, ni au « * » d'une autre copie
    ref_a = ref.replace(UNKNOWN, "\ue000")
    for n_copy, (text, err) in enumerate(copies):
        w = max(0.05, 1.0 - 4.0 * err)
        if n_copy == 0:
            for i, ch in enumerate(ref):
                if ch != UNKNOWN:
                    votes[i][ch] += w
            continue
        sm = difflib.SequenceMatcher(None, ref_a, text.replace(UNKNOWN, "\ue001"), autojunk=False)
        for tag, i1, i2, j1, j2 in sm.get_opcodes():
            if tag == "equal" or (tag == "replace" and i2 - i1 == j2 - j1):
                for k in range(i2 - i1):
                    ch = text[j1 + k]
                    if ch != UNKNOWN:
                        votes[i1 + k][ch] += w
    out = []
    for i, ch in enumerate(ref):
        v = votes[i]
        out.append(max(v.items(), key=lambda kv: kv[1])[0] if v else UNKNOWN)
    merged = "".join(out)
    return merged, ref.count(UNKNOWN), merged.count(UNKNOWN)


class NavtexCopyStore:
    """Copies des messages NAVTEX reçus, gardées sur disque (JSON) pendant `max_age_h` heures."""

    def __init__(self, path, max_age_h=96.0):
        self.path = Path(path)
        self.max_age_h = float(max_age_h)
        self.data = {}
        try:
            self.data = json.loads(self.path.read_text(encoding="utf-8"))
        except Exception:
            self.data = {}

    @staticmethod
    def key(msg):
        return f"{msg.get('b1', '?')}{msg.get('b2', '?')}{msg.get('serial', '??')}"

    def _purge(self, now):
        limit = now - timedelta(hours=self.max_age_h)
        for k in list(self.data):
            keep = []
            for c in self.data[k]:
                try:
                    t = datetime.fromisoformat(c["utc"])
                except Exception:
                    continue
                if t >= limit:
                    keep.append(c)
            if keep:
                self.data[k] = keep[-6:]
            else:
                del self.data[k]

    def add(self, msg, now=None):
        """Ajoute une copie. Renvoie None (première copie, ou numéro 00 jamais combiné) ou le bilan de la
        combinaison : {cle, copies, texte, illisibles_avant, illisibles_apres}."""
        now = now or datetime.now(timezone.utc)
        self._purge(now)
        k = self.key(msg)
        text = str(msg.get("text", ""))
        if not text:
            return None
        copies = self.data.setdefault(k, [])
        copies.append({"utc": now.isoformat(), "text": text, "error_rate": float(msg.get("error_rate", 1.0))})
        self._save()
        # numéro 00 : messages urgents, non numérotés, deux « 00 » peuvent être deux messages différents
        if msg.get("serial") == "00" or len(copies) < 2:
            return None
        merged, before, after = merge_copies([(c["text"], c["error_rate"]) for c in copies])
        return {"cle": k, "copies": len(copies), "texte": merged, "illisibles_avant": before,
                "illisibles_apres": after}

    def _save(self):
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.path.with_suffix(".tmp")
            tmp.write_text(json.dumps(self.data, ensure_ascii=False, indent=0), encoding="utf-8")
            tmp.replace(self.path)
        except Exception as _exc:
            note_swallowed("rtty.navtex_merge:118", _exc)

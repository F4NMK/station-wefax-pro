"""Seconde lecture d'un bulletin RTTY : décisions souples + modèle de langue météo (2.52.0).

Le décodeur garde, pour chaque caractère, les vraisemblances de ses 5 bits (ITA2SequenceDecoder.trames). Une fois le bulletin fini,
toutes les suites de caractères possibles sont comparées en tenant compte :

* de la rangée lettres / chiffres : la rangée fait partie de la recherche ; un code d'inversion perdu dans un parasite ne change plus
  « 12Z » en « QWZ » ;
* de ce qu'on lit d'habitude dans un bulletin météo (suites de 6 signes, apprises sur des bulletins reçus).

Ce qui garantit qu'aucune valeur n'est inventée :
* le modèle ne connaît pas la valeur des chiffres : tous les chiffres y sont le même signe « 0 ». Un chiffre vient donc toujours du signal ;
* un chiffre, un point cardinal ou une négation que le signal ne départage pas est écrit « ¤ » (illisible) ;
* une lettre d'un mot ordinaire retrouvée grâce au contexte est écrite en minuscule.
La lecture d'origine n'est jamais modifiée.
"""
import re

import numpy as np
from wefax_station.rtty.codes import ITA2_FIGS, ITA2_LTRS

ILLISIBLE = "¤"
ORDRE = 6
CHIFFRES = "0123456789"
MELANGE = 0.03  # part laissée à un signe quelconque : un texte d'un autre genre reste lisible
P_INVERSION_PERDUE = 0.004
FAISCEAU = 48
SUR_LETTRE = 0.60  # probabilité, d'après le signal seul, à partir de laquelle une lettre est « entendue »
SUR_CHIFFRE = 0.80  # idem pour un chiffre, parmi les dix
DOUTE_CHIFFRE = 0.30  # part de vraisemblance d'un chiffre à partir de laquelle un blanc, un point ou un tiret est douteux
POIDS_LANGUE = 0.8  # le contexte pèse un peu moins que le signal
_CRITIQUES = re.compile(r"(?<![A-Za-z¤])(?:[NESWO]{1,3}(?:-[NESWO]{1,3})?|NO|NOT|NIL|KEINE?|NICHT|VAR|(?:NORTH|SOUTH|NORD|SUED|SUD)?(?:EAST|WEST|OST|EST)|NORTH|SOUTH|NORD|SUED|SUD)(?:ERLY|LICH|WARD)?(?![A-Za-z¤])", re.I)


def _classe(texte):
    t = re.sub(r"[ \t]*[\r\n]+", "\n", texte.upper())
    return re.sub(r"\d", "0", t)


class ModeleTexte:
    """Suites de signes les plus courantes (interpolation de Witten-Bell). Signes : lettres, « 0 », ponctuation ITA2, espace, saut."""

    def __init__(self, corpus, ordre=ORDRE):
        self.signes = sorted({_classe(c) for t in (ITA2_LTRS, ITA2_FIGS) for c in t.values() if len(c) == 1 and c != "\a"})
        self.rang = {c: i for i, c in enumerate(self.signes)}
        self.ordre = ordre
        self.comptes = {}
        t = "".join(c for c in _classe(corpus) if c in self.rang)
        for n in range(ordre):
            for i in range(n, len(t)):
                d = self.comptes.setdefault(t[i - n:i], {})
                k = self.rang[t[i]]
                d[k] = d.get(k, 0) + 1
        self.cache = {}
        # « 0 » représente dix chiffres : sans contexte connu, il pèse dix fois un autre signe (sinon « FORCE 6 » devenait « FORCE # »)
        u = np.ones(len(self.signes))
        u[self.rang["0"]] = 10.0
        self.uniforme = u / u.sum()

    def proba(self, ctx):
        """Vecteur des probabilités du signe suivant."""
        ctx = ctx[-(self.ordre - 1):] if self.ordre > 1 else ""
        p = self.cache.get(ctx)
        if p is not None:
            return p
        base = self.proba(ctx[1:]) if ctx else self.uniforme
        d = self.comptes.get(ctx)
        if d:
            v = np.zeros(len(self.signes))
            v[list(d)] = list(d.values())
            p = (v + len(d) * base) / (v.sum() + len(d))
        else:
            p = base
        if len(self.cache) > 60000:
            self.cache.clear()
        self.cache[ctx] = p
        return p


class Rereader:
    def __init__(self, corpus):
        self.lm = ModeleTexte(corpus)
        r = self.lm.rang
        self.tables = (ITA2_LTRS, ITA2_FIGS)
        self.codes = np.array([[1.0 if c >> i & 1 else -1.0 for i in range(5)] for c in range(32)])
        self.classe = np.full((2, 32), -1)
        for k, t in enumerate(self.tables):
            for c, s in t.items():
                if len(s) == 1 and s != "\a":
                    self.classe[k, c] = r[_classe(s)]
        commun = {" ", "\n", "\r"}
        self.communs = np.array([self.tables[0].get(c, "") in commun for c in range(32)])
        self.exclusif = [np.array(sorted({self.classe[k, c] for c in range(32) if self.classe[k, c] >= 0 and not self.communs[c]})) for k in (0, 1)]
        self.log_lp = {}
        self.mots = {w for w in re.findall(r"[A-Z]{2,}", corpus.upper())}

    def _a_priori(self, etat, bascule, ctx):
        """ln P(code) pour les 32 codes : signes lus dans la rangée courante, ou code d'inversion si la suite est dans l'autre rangée."""
        key = (etat, bascule, ctx)
        v = self.log_lp.get(key)
        if v is not None:
            return v
        p = (1.0 - MELANGE) * self.lm.proba(ctx) + MELANGE * self.lm.uniforme
        out = np.full(32, 1e-6)
        ici, autre = p[self.exclusif[etat]].sum(), p[self.exclusif[1 - etat]].sum()
        cl = self.classe[etat]
        ok = cl >= 0
        out[ok] = p[cl[ok]]
        dig = np.array([self.tables[etat].get(c, "") in CHIFFRES and self.tables[etat].get(c, "") != "" for c in range(32)])
        out[dig] *= 0.1
        saut = self.communs & np.array([self.tables[0].get(c, "") in ("\r", "\n") for c in range(32)])
        if ctx.endswith("\n"):
            out[saut] = 0.33  # CR CR LF : la suite d'un saut est souvent un saut
            out[~saut] *= 0.4
        else:
            out[saut] *= 0.5
        if bascule:  # on vient d'inverser : la suite est un signe de cette rangée
            com = self.communs
            out[~com] /= max(ici, 1e-3)
            out[com] *= 0.05
            out[0x1B] = out[0x1F] = 1e-4
        else:
            out[0x1B if etat == 0 else 0x1F] = max(autre, 1e-4)
            out[0x1F if etat == 0 else 0x1B] = 0.01
        v = self.log_lp[key] = POIDS_LANGUE * np.log(np.maximum(out, 1e-9))
        if len(self.log_lp) > 40000:
            self.log_lp.clear()
        return v

    def lire(self, bits, ruptures=None, detail=False):
        """bits : (n, 5) logarithmes du rapport de vraisemblance (+ = mark). ruptures : rang des trames qui suivent un trou.
        Renvoie le texte relu (minuscules : lettres restituées ; ¤ : illisible)."""
        bits = np.asarray(bits, dtype=float)
        n = len(bits)
        if n == 0:
            return ""
        em = 0.5 * bits @ self.codes.T  # n × 32
        em -= np.logaddexp.reduce(em, axis=1, keepdims=True)
        rupt = np.zeros(n, bool)
        if ruptures is not None:
            rupt[list(ruptures)] = True
        hyp = {(0, False, "\n"): 0.0, (1, False, "\n"): -1.0}
        arbre = []  # par trame : liste (rang du père, état, code)
        noms = list(hyp)
        val = np.array([hyp[k] for k in noms])
        lperd = np.log(P_INVERSION_PERDUE)
        for j in range(n):
            cout = np.log(0.2) if rupt[j] else lperd
            tot = np.stack([val[h] + self._a_priori(e, b, c) for h, (e, b, c) in enumerate(noms)]
                           + [val[h] + cout + self._a_priori(1 - e, False, c) for h, (e, b, c) in enumerate(noms)]) + em[j]
            flat = tot.ravel()
            k = min(len(flat) - 1, FAISCEAU * 2)
            top = np.argpartition(-flat, k)[:k]
            top = top[np.argsort(-flat[top])]
            neuf, pere, seuil = {}, [], flat[top[0]] - 25.0
            for q in top:
                if flat[q] < seuil or len(neuf) >= FAISCEAU:
                    break
                h, code = divmod(int(q), 32)
                e, b, c = noms[h % len(noms)]
                if h >= len(noms):
                    e = 1 - e
                if code in (0x1B, 0x1F):
                    ne = 1 if code == 0x1B else 0
                    cle = (ne, ne != e, c)
                else:
                    s = self.tables[e].get(code, "")
                    if len(s) == 1 and s != "\a":
                        s = _classe(s)
                        nc = c if s == "\n" and c.endswith("\n") else (c.rstrip(" ") + "\n" if s == "\n" else c + s)[-(self.lm.ordre - 1):]
                    else:
                        nc = c
                    cle = (e, False, nc)
                if cle not in neuf:
                    neuf[cle] = flat[q]
                    pere.append((h % len(noms), e, code))
            arbre.append(pere)
            noms = list(neuf)
            val = np.array(list(neuf.values()))
            val -= val[0]
        h, suite = 0, []
        for j in range(n - 1, -1, -1):
            p, e, code = arbre[j][h]
            suite.append((j, e, code))
            h = p
        return self._ecrire(suite[::-1], em, detail)

    def _mot(self, m):
        w = m.group(0)
        bas = sum(c.islower() for c in w)
        if not bas or (bas <= len(w) / 2 and w.upper() in self.mots) or (len(w) == 1 and w in "mzc"):
            return w
        return "".join(ILLISIBLE if c.islower() else c for c in w)

    def _ecrire(self, suite, em, detail):
        out = []
        chiffres = [c for c, x in self.tables[1].items() if len(x) == 1 and x in CHIFFRES]
        for j, e, code in suite:
            s = self.tables[e].get(code, "")
            if len(s) != 1 or s == "\a":
                continue
            pr = np.exp(em[j])
            if s in CHIFFRES:
                p = pr[code] / max(pr[chiffres].sum(), 1e-12)
                # le code entendu doit aussi être plausible en lui-même
                out.append(s if p >= SUR_CHIFFRE and pr[code] >= 0.3 else ILLISIBLE)
            elif e == 1:
                # blanc ou autre signe là où un chiffre était presque aussi plausible : une rafale ne disparaît pas en silence
                doute = pr[chiffres].sum()
                out.append(ILLISIBLE if doute > DOUTE_CHIFFRE * (doute + pr[code]) else s)
            elif s.isalpha():
                out.append(s if pr[code] >= SUR_LETTRE else s.lower())
            else:
                out.append(s)
        t = "".join(out)
        # lettres restituées : gardées seulement si le mot entier est connu et entendu pour moitié au moins
        t = re.sub(r"[A-Za-z]+", self._mot, t)
        # point cardinal ou négation restitués : non, illisible
        return _CRITIQUES.sub(lambda m: "".join(ILLISIBLE if c.islower() else c for c in m.group(0)), t)


def reread_frames(relecteur, trames, pas=None):
    """Texte relu à partir de ITA2SequenceDecoder.trames."""
    if not trames:
        return ""
    at = np.array([a for a, _ in trames], dtype=float)
    bits = np.stack([b for _, b in trames])
    ruptures = [i for i in range(1, len(at)) if at[i] - at[i - 1] > (pas or 120) + 8]
    return relecteur.lire(bits, ruptures)


def cut_end(texte):
    """Texte relu jusqu'au dernier NNNN, comme l'original."""
    m = list(re.finditer(r"NNNN", texte, re.I))
    return texte[: m[-1].end()] if m else texte

"""Compléter un tableau de prévisions avec une autre réception de la MÊME édition (même calcul du modèle), sans rien inventer (2.52.0).

Le DWD rediffuse ses tableaux (11:15 et 15:57, 10:15 et 14:13…), souvent sans que l'en-tête OMM soit reçu : le dossier actuel, qui ne
rapproche que les en-têtes identiques, ne s'en aperçoit pas. Ici l'édition est reconnue à son CONTENU : au moins 5 échéances communes
(même point, même date, même heure) dont 80 % aux valeurs identiques. Mesuré sur 30 réceptions du 23 au 30/12 : même édition 94 à
100 % d'échéances identiques ; éditions différentes 0 à 42 %.

* une échéance lue dans la réception de base n'est jamais remplacée ;
* une échéance ajoutée porte la station et l'heure de la réception d'où elle vient ;
* deux lectures différentes de la même échéance sont signalées, sans choisir.
"""
MIN_COMMUNES = 5
MIN_IDENTIQUES = 0.80
MAX_ECART_H = 20.0


def _key(point, pas):
    return point["point"], pas["date"], pas["hour"]


def _valeurs(pas):
    return tuple(str(v) for k, v in sorted(pas.items()) if k not in ("date", "hour", "day", "source_fusion", "autre_lecture"))


def _table(points):
    return {_key(p, s): s for p in points for s in p["steps"]}


def same_edition(a, b):
    """(vrai / faux, communes, identiques) pour deux listes de points (weather.rtty_parse.parse_point_forecasts)."""
    ta, tb = _table(a), _table(b)
    com = ta.keys() & tb.keys()
    ident = sum(_valeurs(ta[k]) == _valeurs(tb[k]) for k in com)
    return len(com) >= MIN_COMMUNES and ident >= MIN_IDENTIQUES * len(com), len(com), ident


def complete(base, autres):
    """base : {'points', 'time', 'station'} ; autres : liste de même forme. Renvoie (points complétés, compte rendu).

    Les échéances ajoutées portent 'source_fusion' = « DDK9 27/12 11:24 »."""
    points = [{**p, "steps": [dict(s) for s in p["steps"]]} for p in base["points"]]
    par_nom = {p["point"]: p for p in points}
    lues = _table(points)
    bilan = {"ajoutees": 0, "contradictions": [], "sources": []}
    for r in sorted(autres, key=lambda x: abs((x["time"] - base["time"]).total_seconds())):
        if abs((r["time"] - base["time"]).total_seconds()) > MAX_ECART_H * 3600:
            continue
        ok, com, ident = same_edition(base["points"], r["points"])
        if not ok:
            continue
        nom = f"{r['station']} {r['time']:%d/%m %H:%M}"
        n0 = bilan["ajoutees"]
        heures, heures_r = ({s["hour"] for p in q for s in p["steps"]} for q in (base["points"], r["points"]))
        meme_produit = heures == heures_r  # sinon (6 h / 12 h) : autre tableau du même calcul, il ne complète que les points de la base
        for p in r["points"]:
            for s in p["steps"]:
                k = _key(p, s)
                if k in lues:
                    if "source_fusion" not in lues[k] and _valeurs(lues[k]) != _valeurs(s):
                        lues[k]["autre_lecture"] = nom
                        bilan["contradictions"].append((k, nom))
                    continue
                if s["hour"] not in heures or (p["point"] not in par_nom and not meme_produit):
                    continue
                if p["point"] not in par_nom:
                    par_nom[p["point"]] = {**p, "steps": []}
                    points.append(par_nom[p["point"]])
                neuf = {**s, "source_fusion": nom}
                par_nom[p["point"]]["steps"].append(neuf)
                lues[k] = neuf
                bilan["ajoutees"] += 1
        if bilan["ajoutees"] > n0:
            bilan["sources"].append((nom, bilan["ajoutees"] - n0, com, ident))
    for p in points:  # ordre du bulletin : dates croissantes, fin de mois comprise
        haut = max((s["date"] for s in p["steps"]), default=1)
        p["steps"].sort(key=lambda s: (s["date"] + (31 if haut - s["date"] > 20 else 0), s["hour"]))
    return points, bilan

"""Prévision chez l'opérateur, à terre, de 0 à 12 h : données reçues, questions simples, mémoire du lieu (2.38.0).

Autour du moteur (weather/local_model.py), sans interface :

* `gather` réunit ce que la station sait déjà, du plus sûr au moins sûr : réponses de l'opérateur, station météo,
  observations SYNOP proches, GRIB reçu par Winlink. Chaque valeur garde sa source et son heure ;
* `QUESTIONS` : ce que l'on peut demander à n'importe qui, sans matériel (regarder le ciel, sentir le vent, lire
  une carte reçue) ; le moteur classe les questions selon ce qu'elles apporteraient MAINTENANT ;
* `LocalMemory` : garde les réponses et les prévisions, compare ensuite les unes aux autres, et corrige peu à peu
  le modèle pour le lieu (vent, température, brouillard). Corrections bornées et prudentes. La pluie est seulement
  notée : rejoué sur deux ans, corriger d'après « il pleut un peu » dégradait la prévision (une bruine compte) ;
* `forecast_lines` : le texte du bulletin.

Règles : les bulletins officiels reçus priment et sont rappelés à côté ; une valeur absente reste absente ; la
fiabilité affichée est la chance que la prévision soit juste, contrôlée sur des années non apprises.
"""

import json
import math
from datetime import datetime, timedelta
from pathlib import Path

from wefax_station.core.errors import note_swallowed
from wefax_station.weather.local_model import HOURS, LocalModel, bft_of
from wefax_station.weather.outlook import dir_deg, dir_words
from wefax_station.weather.plain_language import distance_km

ANSWER_FRESH_H = 1.5  # ciel, pluie, vent… : au-delà, la réponse ne décrit plus « maintenant »
CHART_FRESH_H = 9.0  # lecture d'une carte (dépression, isobares)
SYNOP_KM, SYNOP_H = 50.0, 2.0
GRADIENT_KM = 600.0

# 2.47.0 — hors de France : part de la fiabilité annoncée réellement constatée (vent, température), sur des lieux jamais
# appris ; la réussite constatée sur place prend ensuite le relais (LocalMemory.blend)
WORLD_TRUST = (0.8, 0.75)
WORLD_NOTE = ("Hors de France : climat du lieu inconnu au départ. Répondez chaque jour aux questions ; la station compare "
              "ses prévisions à vos réponses et se corrige pour votre secteur.")

UNKNOWN = "Je ne sais pas"
BFT_CHOICES = (
    "0 — calme, la fumée monte droit", "1 — la fumée dérive à peine", "2 — on sent le vent sur le visage",
    "3 — feuilles et drapeaux bougent sans cesse", "4 — papiers et poussière s'envolent",
    "5 — les petits arbres se balancent", "6 — grandes branches agitées, parapluie difficile",
    "7 — arbres entiers agités, marche pénible", "8 — petites branches cassées, on avance à peine",
    "9 — tuiles arrachées", "10 et plus — arbres déracinés, gros dégâts",
)
DIR_CHOICES = ("Variable ou inconnu", "Nord", "Nord-Est", "Est", "Sud-Est", "Sud", "Sud-Ouest", "Ouest", "Nord-Ouest")
TEND_CHOICES = (
    ("Elle chute très vite (plus de 6 hPa en 3 h)", -7.0), ("Elle baisse vite (4 à 6 hPa)", -4.5),
    ("Elle baisse (2 à 3 hPa)", -2.5), ("Elle baisse un peu (1 hPa)", -0.8), ("Elle ne bouge pas", 0.0),
    ("Elle monte un peu (1 hPa)", 0.8), ("Elle monte (2 à 3 hPa)", 2.5), ("Elle monte vite (4 hPa et plus)", 4.5),
)
ISOBARS = (("Aucune", 0.0), ("1 ligne", 5.0), ("2 lignes", 10.0), ("3 lignes", 15.0), ("4 lignes ou plus", 21.0))

# clé, question, aide, groupes du modèle renseignés, facilité (1 : un coup d'œil, moins : il faut un chiffre)
QUESTIONS = (
    ("pluie", "Pleut-il, ou a-t-il plu depuis 3 heures ?", "Regardez aussi le sol : des flaques comptent.",
     ("pluie", "pluie_passee"), 1.0,
     ("Non, tout est sec", "Il a plu un peu, c'est fini", "Il a beaucoup plu, c'est fini", "Il pleut un peu",
      "Il pleut fort")),
    ("ciel", "Quelle part du ciel est couverte ?", "Regardez tout le ciel, pas seulement au-dessus de vous.",
     ("ciel",), 1.0,
     ("Aucun nuage", "Quelques nuages", "Environ la moitié", "Presque tout", "Tout le ciel")),
    ("vent", "Quel vent fait-il ?", "Dehors, à découvert. La direction est celle D'OÙ vient le vent.", ("vent",), 1.0, None),
    ("visibilite", "Jusqu'où voyez-vous ?", "Choisissez un repère dont vous connaissez la distance.", ("visibilite",), 0.95,
     ("Moins de 1 km (brouillard)", "1 à 4 km (brume)", "4 à 10 km", "10 à 20 km", "Plus de 20 km")),
    ("nuages", "Quels nuages dominent ?", "Les plus bas d'abord.", ("nuages", "voile"), 0.9,
     ("Aucun nuage bas", "Petits nuages blancs ou moutonnement", "Gros nuages en chou-fleur ou en enclume",
      "Couche basse grise, lambeaux", "Voile haut et fin, soleil pâle ou halo")),
    ("orage", "Avez-vous vu un éclair ou entendu le tonnerre depuis 3 heures ?", "", ("orage",), 0.9, ("Non", "Oui")),
    ("temperature", "Quelle température fait-il dehors ?", "En °C, à l'ombre. Celle affichée par une voiture convient.",
     ("temperature",), 0.85, None),
    ("tendance", "Que fait la pression depuis 3 heures ?",
     "Baromètre, ou application baromètre d'un téléphone. Calculée seule si vous notez la pression deux fois à 3 h "
     "d'intervalle.", ("tendance",), 0.8, tuple(t for t, _v in TEND_CHOICES)),
    ("pression", "Quelle est la pression ?",
     "Baromètre, téléphone, ou isobare la plus proche de chez vous sur la dernière carte d'analyse.", ("pression",), 0.8,
     None),
    ("gradient", "Sur la dernière carte d'analyse, où est la dépression ?",
     "Côté vers lequel la pression baisse (centre marqué T sur les cartes allemandes, L ou D ailleurs), et nombre "
     "d'isobares traversées sur 500 km dans cette direction (elles vont de 5 en 5 hPa ; 500 km ≈ Paris – "
     "Bordeaux).", ("gradient",), 0.7, None),
    ("pression_24h", "Sur une carte de prévision, quelle isobare passe chez vous ?",
     "Prenez une échéance entre 18 et 36 h. Il faut aussi connaître la pression actuelle.", ("pression_24h",), 0.65, None),
    ("humidite", "Quelle est l'humidité de l'air ?", "En %, d'après un hygromètre. Rosée ou buée dehors : 95.",
     ("humidite",), 0.6, None),
)
Q_BY_KEY = {q[0]: q for q in QUESTIONS}
GROUP_WORDS = {
    "pression": "la pression", "tendance": "l'évolution de la pression", "vent": "le vent", "ciel": "le ciel",
    "nuages": "le type de nuages", "voile": "le voile de nuages hauts", "temperature": "la température",
    "humidite": "l'humidité", "visibilite": "la visibilité", "pluie": "la pluie en cours",
    "pluie_passee": "la pluie récente", "orage": "l'orage récent", "gradient": "la dépression voisine (carte)",
    "pression_24h": "la pression prévue demain (carte)",
}
OFFICIAL_WX = ("orages", "grains", "averses", "brouillard", "neige", "rafales")  # phénomènes officiels rappelés
SKY_WORDS = ("dégagé", "variable", "couvert")
WINDOW_WORDS = ((0, 3, "pluie_0_3", 3), (3, 6, "pluie_3_6", 6), (6, 12, "pluie_6_12", 12))


def sea_level(raw_hpa, alt_m, temp_c=15.0):
    """Pression ramenée au niveau de la mer (formule usuelle, atmosphère à 6,5 °C / km)."""
    t = (15.0 if temp_c is None else temp_c) + 273.15
    return raw_hpa * (1 - 0.0065 * alt_m / (t + 0.0065 * alt_m)) ** -5.257


def answer_to_inputs(key, value):
    """Réponse d'un formulaire -> groupes du modèle. ValueError si la valeur n'est pas plausible."""
    if key == "pluie":
        now, past = ((0, 0.0), (0, 0.5), (0, 1.0), (1, 0.5), (1, 1.0))[int(value)]
        return {"pluie": now, "pluie_passee": past}
    if key in ("ciel", "visibilite"):
        return {key: max(0, min(4, int(value)))}
    if key == "vent":
        b, d = value
        ms = (0.1, 0.9, 2.4, 4.4, 6.7, 9.3, 12.3, 15.5, 18.9, 22.6, 26.5)[max(0, min(10, int(b)))]
        return {"vent": (ms, None if d is None else float(d) % 360.0)}
    if key == "nuages":
        return {"nuages": 0, "voile": 1} if int(value) == 4 else {"nuages": int(value)}
    if key == "orage":
        return {"orage": int(bool(value))}
    limits = {"temperature": (-35, 50), "tendance": (-20, 20), "pression": (940, 1060), "humidite": (1, 100),
              "pression_24h": (-60, 60)}
    if key in limits:
        v, (lo, hi) = float(value), limits[key]
        if not (math.isfinite(v) and lo <= v <= hi):
            raise ValueError(f"valeur hors limites ({lo} à {hi})")
        return {key: v}
    if key == "gradient":
        deg, hpa = value  # côté de la dépression : la pression MONTE dans la direction opposée
        r = math.radians(float(deg))
        return {"gradient": (-float(hpa) * math.sin(r), -float(hpa) * math.cos(r))}
    raise ValueError(f"question inconnue : {key}")


def pressure_gradient(observations, qth, now):
    """Gradient (est, nord) en hPa pour 500 km d'après les pressions SYNOP / SHIP reçues, ou None.

    Plan ajusté par moindres carrés ; il faut au moins cinq relevés de moins de 3 h, bien répartis et cohérents."""
    import numpy as np

    pts = []
    for o in observations or ():
        if o.get("pressure_hpa") is None or o.get("lat") is None or o.get("time") is None:
            continue
        if not -1 <= (now - o["time"]).total_seconds() / 3600.0 <= 3:
            continue
        x = (o["lon"] - qth[1]) * 111.2 * math.cos(math.radians(qth[0]))
        y = (o["lat"] - qth[0]) * 111.2
        if math.hypot(x, y) <= GRADIENT_KM:
            pts.append((x / 500.0, y / 500.0, o["pressure_hpa"]))
    if len(pts) < 5:
        return None
    a = np.array(pts, float)
    if min(a[:, 0].std(), a[:, 1].std()) < 0.25:
        return None
    X = np.c_[np.ones(len(a)), a[:, :2]]
    b, *_ = np.linalg.lstsq(X, a[:, 2], rcond=None)
    if np.sqrt(np.mean((X @ b - a[:, 2]) ** 2)) > 2.5 or math.hypot(b[1], b[2]) > 40:
        return None
    return float(b[1]), float(b[2])


# ---------------------------------------------------------------------------------------- données disponibles
def gather(now, qth, answers=None, station=None, station_tendency=None, observations=(), grib_rows=None):
    """Réunit les entrées du modèle. Renvoie (inputs, sources) ; sources = {groupe: (texte, âge en h)}.

    answers : {clé: {"t": datetime, "in": {...}}} (LocalMemory.current) ; station : (heure, relevé) de
    weather/station_meteo.py ; observations : SYNOP / SHIP décodés ; grib_rows : weather/grib.summarize."""
    out, src = {}, {}

    def put(values, text, age):
        for k, v in values.items():
            if v is not None and k not in out:
                out[k] = v
                src[k] = (text, max(0.0, age))

    st = {}
    if station is not None:
        ts, r = station
        age_s = (now - ts).total_seconds() / 3600.0
        if -0.1 <= age_s <= 0.75:
            st["age"] = age_s
            v = st["values"] = {}
            if "wind_kmh" in r:
                v["vent"] = (r["wind_kmh"] / 3.6, r.get("wind_dir_deg"))
            for a, b in (("pressure_hpa", "pression"), ("temp_c", "temperature"), ("humidity", "humidite")):
                if r.get(a) is not None:
                    v[b] = r[a]
            if v.get("pression") is not None and not 940 <= v["pression"] <= 1060:
                del v["pression"]
            if station_tendency is not None:
                v["tendance"] = station_tendency
            if r.get("rain_rate_mmh") is not None:
                v["pluie"] = int(r["rain_rate_mmh"] > 0)
    # une mesure récente vaut mieux qu'une réponse plus ancienne : la plus fraîche des deux d'abord
    rows = []
    for key, a in (answers or {}).items():
        age = (now - a["t"]).total_seconds() / 3600.0
        limit = CHART_FRESH_H if key in ("gradient", "pression_24h") else ANSWER_FRESH_H
        if -0.1 <= age <= limit:
            rows.append((age, "votre réponse", a["in"]))
    if st:
        rows.append((st["age"], "station météo", st["values"]))
    for age, text, values in sorted(rows, key=lambda x: x[0]):
        put(values, text, age)
    near = []
    for o in observations or ():
        if o.get("lat") is None or o.get("time") is None:
            continue
        age = (now - o["time"]).total_seconds() / 3600.0
        km = distance_km(qth, (o["lat"], o["lon"]))
        if km <= SYNOP_KM and -1 <= age <= SYNOP_H:
            near.append((age, km, o))
    for age, km, o in sorted(near, key=lambda x: (round(x[0]), x[1])):
        v = {"pression": o.get("pressure_hpa"), "tendance": o.get("tendency_hpa"), "temperature": o.get("temp_c")}
        if o.get("wind_kn") is not None:
            v["vent"] = (o["wind_kn"] / 1.94384, None if o.get("wind_dir") == "calme" else dir_deg(o.get("wind_dir")))
        if o.get("cloud_oktas") is not None:
            v["ciel"] = (0, 1, 1, 2, 2, 2, 3, 3, 4)[int(o["cloud_oktas"])]
        if o.get("vis_km") is not None:
            v["visibilite"] = sum(o["vis_km"] >= x for x in (1, 4, 10, 20))
        if o.get("ww") is not None:
            v["pluie"] = int(50 <= o["ww"] <= 99 and o["ww"] != 76)
            v["orage"] = int(o["ww"] in (17, 29) or 95 <= o["ww"] <= 99)
        put(v, f"observation de {o.get('name', '?')} ({km:.0f} km)", age)
    g = pressure_gradient(observations, qth, now)
    if g is not None:
        put({"gradient": g}, "pressions SYNOP / SHIP reçues", 1.0)
    rows = [r for r in (grib_rows or ()) if r.get("valid") is not None and r.get("pressure_hpa") is not None]
    if rows:
        cur = min(rows, key=lambda r: abs((r["valid"] - now).total_seconds()))
        if abs((cur["valid"] - now).total_seconds()) <= 3 * 3600:
            put({"pression": cur["pressure_hpa"], "gradient": cur.get("grad")}, "GRIB reçu par Winlink", 0.0)
            later = [r for r in rows if 18 <= (r["valid"] - cur["valid"]).total_seconds() / 3600.0 <= 36]
            if later:
                r = min(later, key=lambda x: abs((x["valid"] - cur["valid"]).total_seconds() / 3600.0 - 24))
                h = (r["valid"] - cur["valid"]).total_seconds() / 3600.0
                put({"pression_24h": (r["pressure_hpa"] - cur["pressure_hpa"]) * 24.0 / h}, "GRIB reçu par Winlink", 0.0)
    return out, src


# ---------------------------------------------------------------------------------------- mémoire du lieu
class LocalMemory:
    """Réponses, prévisions émises et corrections apprises, dans un petit fichier du profil de l'opérateur."""

    KEEP_DAYS = 60
    SLOT_H = 3
    PRIOR = 10.0  # « contrôles fictifs » : une correction ne prend du poids qu'après une dizaine de vrais contrôles
    MAX_LOGIT, MAX_WIND, MAX_TEMP = 1.5, 1.2, 3.0
    # 2.47.0 — hors de France le climat du lieu n'est pas connu d'avance : la mémoire l'apprend, avec des bornes plus larges
    # et sans jamais se figer (l'écart change avec la saison)
    WIDE_WIND, WIDE_TEMP, WIDE_N = 2.0, 8.0, 40.0
    BY_PLACE = ("logit", "wind", "temp", "score", "altitude_m")
    MAX_PLACES = 8

    def __init__(self, path=None):
        self.path = Path(path) if path else None
        self.wide = False
        self.d = {"version": 1, "answers": [], "forecasts": [], "logit": {}, "wind": [0.0, 0.0], "temp": [0.0, 0.0],
                  "score": {}, "place": None, "altitude_m": None, "elsewhere": []}
        if self.path and self.path.is_file():
            try:
                got = json.loads(self.path.read_text(encoding="utf-8"))
                if isinstance(got, dict) and got.get("version") == 1:
                    for k, default in self.d.items():
                        if k in got and (default is None or isinstance(got[k], type(default))):
                            self.d[k] = got[k]
                    self._drop_damaged()
            except (OSError, ValueError) as exc:
                note_swallowed("weather.local_forecast:lecture", exc)

    def _drop_damaged(self):
        """Lignes illisibles (fichier retouché ou abîmé) écartées une à une : elles ne doivent pas bloquer la prévision."""
        def good(row, keys):
            try:
                return self._t(row["t"]).tzinfo is not None and all(isinstance(row[k], kind) for k, kind in keys)
            except (KeyError, TypeError, ValueError):
                return False

        self.d["answers"] = [a for a in self.d["answers"] if good(a, (("k", str), ("in", dict)))]
        self.d["forecasts"] = [f for f in self.d["forecasts"]
                               if good(f, (("slot", str), ("n", int), ("p", dict), ("w", dict), ("c", dict), ("done", list)))]
        for k in ("wind", "temp"):
            if len(self.d[k]) != 2 or not all(isinstance(x, (int, float)) for x in self.d[k]):
                self.d[k] = [0.0, 0.0]

    def save(self):
        if self.path is None:
            return
        from wefax_station.storage.atomic import atomic_json

        atomic_json(self.path, self.d)

    @staticmethod
    def _t(s):
        return datetime.fromisoformat(s)

    def set_place(self, lat, lon):
        """Changement de lieu (plus de 30 km) : les corrections apprises ailleurs ne valent plus rien ici. 2.47.0 — elles
        sont mises de côté et retrouvées au retour : un opérateur peut suivre plusieurs secteurs."""
        old = self.d.get("place")
        if old and distance_km(tuple(old), (lat, lon)) > 30:
            aside = [r for r in self.d.get("elsewhere") or [] if isinstance(r, dict) and isinstance(r.get("place"), list)]
            keep = {k: self.d[k] for k in self.BY_PLACE}
            aside = [r for r in aside if distance_km(tuple(r["place"]), tuple(old)) > 30] + [{"place": old, **keep}]
            back = next((r for r in aside if distance_km(tuple(r["place"]), (lat, lon)) <= 30), None)
            fresh = {"logit": {}, "wind": [0.0, 0.0], "temp": [0.0, 0.0], "score": {}, "altitude_m": None}
            self.d.update({k: (back or {}).get(k, v) for k, v in fresh.items()}, forecasts=[], answers=[],
                          elsewhere=[r for r in aside if r is not back][-self.MAX_PLACES:])
        self.d["place"] = [round(lat, 3), round(lon, 3)]
        self.wide = LocalModel.for_place(lat, lon).domain(lat, lon)[0] == "monde"

    # ---- réponses
    def add_answer(self, key, value, now, inputs=None):
        """Enregistre une réponse. `inputs` : groupes déjà convertis, sinon answer_to_inputs(key, value)."""
        got = inputs if inputs is not None else answer_to_inputs(key, value)
        stamp = now.isoformat(timespec="seconds")
        self.d["answers"] = [a for a in self.d["answers"]
                             if now - self._t(a["t"]) <= timedelta(days=2)
                             and not (a["k"] == key and now - self._t(a["t"]) < timedelta(minutes=20))]
        self.d["answers"].append({"t": stamp, "k": key, "in": {k: list(v) if isinstance(v, tuple) else v for k, v in got.items()}})
        if key == "pression":
            self._tendency_from_pressures(now)

    def drop_answer(self, key, now):
        """« Je ne sais pas » : retire la réponse encore valable."""
        limit = CHART_FRESH_H if key in ("gradient", "pression_24h") else ANSWER_FRESH_H
        self.d["answers"] = [a for a in self.d["answers"]
                             if not (a["k"] == key and (now - self._t(a["t"])).total_seconds() <= limit * 3600)]

    def _tendency_from_pressures(self, now):
        rows = [(self._t(a["t"]), a["in"]["pression"]) for a in self.d["answers"] if a["k"] == "pression"]
        old = [(t, p) for t, p in rows if 2.0 <= (now - t).total_seconds() / 3600.0 <= 4.5]
        if old and not any(a["k"] == "tendance" and now - self._t(a["t"]) < timedelta(hours=1) for a in self.d["answers"]):
            t, p = min(old, key=lambda x: abs((now - x[0]).total_seconds() - 3 * 3600))
            dp = (rows[-1][1] - p) * 3.0 / ((now - t).total_seconds() / 3600.0)
            if abs(dp) <= 20:
                self.d["answers"].append({"t": now.isoformat(timespec="seconds"), "k": "tendance", "in": {"tendance": dp},
                                          "auto": True})

    def current(self, now):
        """Dernière réponse à chaque question : {clé: {"t", "in"}} (gather écarte les trop anciennes)."""
        out = {}
        for a in self.d["answers"]:
            t = self._t(a["t"])
            if t <= now + timedelta(minutes=5):
                out[a["k"]] = {"t": t, "in": {k: tuple(v) if isinstance(v, list) else v for k, v in a["in"].items()}}
        return out

    # ---- corrections apprises
    def corrections(self):
        return {"logit": {k: v[0] for k, v in self.d["logit"].items()}, "wind": self.d["wind"][0], "temp": self.d["temp"][0]}

    def _learn_logit(self, target, p, hit):
        b, n = self.d["logit"].get(target, [0.0, 0.0])
        n += p * (1 - p)
        b += ((1.0 if hit else 0.0) - p) / (n + self.PRIOR * 0.18)
        self.d["logit"][target] = [round(max(-self.MAX_LOGIT, min(self.MAX_LOGIT, b)), 4), round(n, 3)]

    def _learn_shift(self, name, err, limit):
        b, n = self.d[name]
        n += 1
        if self.wide:
            n = min(n, self.WIDE_N)
            limit = self.WIDE_WIND if name == "wind" else self.WIDE_TEMP
        b += err / (n + self.PRIOR)
        self.d[name] = [round(max(-limit, min(limit, b)), 4), n]

    def _score(self, name, ok):
        n, k = self.d["score"].get(name, [0, 0])
        self.d["score"][name] = [n + 1, k + (1 if ok else 0)]

    def record(self, now, fc):
        """Garde la prévision du créneau de 3 h (la première qui repose sur de vraies informations locales)."""
        if len(fc["known"]) < 3:
            return False
        slot = now.replace(hour=now.hour - now.hour % self.SLOT_H, minute=0, second=0, microsecond=0).isoformat()
        rows = self.d["forecasts"]
        if any(f["slot"] == slot and len(fc["known"]) <= f["n"] for f in rows):
            return False
        rows[:] = [f for f in rows if f["slot"] != slot and now - self._t(f["t"]) <= timedelta(days=self.KEEP_DAYS)]
        rows.append({"slot": slot, "t": now.isoformat(timespec="seconds"), "n": len(fc["known"]),
                     "p": {k: round(v, 4) for k, v in fc["p"].items()},
                     "w": {str(h): round(fc["wind"][h]["ms"], 2) for h in HOURS},
                     "c": {str(h): round(fc["temp"][h]["c"], 1) for h in HOURS}, "done": []})
        return True

    def verify(self, now, inputs, sources):
        """Compare les prévisions passées à ce que l'on sait MAINTENANT de source locale. Renvoie le nombre de contrôles."""
        fresh = {g: inputs[g] for g in inputs if sources.get(g, ("", 9))[1] <= 0.75
                 and not sources[g][0].startswith(("GRIB", "pressions"))}
        done = 0
        for f in self.d["forecasts"]:
            lead = (now - self._t(f["t"])).total_seconds() / 3600.0
            for h in (3, 6):
                if abs(lead - h) > 0.75:
                    continue
                if "pluie_passee" in fresh and f"r{h}" not in f["done"]:
                    t = "pluie_0_3" if h == 3 else "pluie_3_6"
                    wet = fresh["pluie_passee"] > 0 or bool(fresh.get("pluie"))
                    self._score("pluie", (f["p"][t] >= 0.5) == wet)
                    f["done"].append(f"r{h}")
                    done += 1
                if "visibilite" in fresh and f"b{h}" not in f["done"]:
                    t = f"brouillard_{h}"
                    self._learn_logit(t, f["p"][t], fresh["visibilite"] == 0)
                    f["done"].append(f"b{h}")
                if "vent" in fresh and f"w{h}" not in f["done"]:
                    ms = float(fresh["vent"][0])
                    self._learn_shift("wind", math.sqrt(ms) - math.sqrt(f["w"][str(h)]), self.MAX_WIND)
                    self._score("vent", abs(bft_of(ms) - bft_of(f["w"][str(h)])) <= 1)
                    f["done"].append(f"w{h}")
                    done += 1
                if "temperature" in fresh and f"t{h}" not in f["done"]:
                    err = float(fresh["temperature"]) - f["c"][str(h)]
                    if abs(err) <= 12:  # au-delà : thermomètre au soleil ou faute de frappe
                        self._learn_shift("temp", err, self.MAX_TEMP)
                        self._score("temperature", abs(err) <= 2)
                        done += 1
                    f["done"].append(f"t{h}")
        return done

    def blend(self, name, announced):
        """Fiabilité annoncée, corrigée par la réussite constatée sur place (jamais plus de la moitié du poids)."""
        n, ok = self.d["score"].get(name, [0, 0])
        if n < 10:
            return announced
        w = min(0.5, n / (n + 60.0))
        return (1 - w) * announced + w * ok / n

    def score_text(self):
        bits = []
        for k, w in (("pluie", "pluie ou temps sec"), ("vent", "vent à une force près"), ("temperature", "température à 2 °C près")):
            n, ok = self.d["score"].get(k, [0, 0])
            if n:
                bits.append(f"{w} : {ok} juste{'s' if ok > 1 else ''} sur {n}")
        return " · ".join(bits)


# ---------------------------------------------------------------------------------------- prévision
def official_near(outlook, max_km=150.0):
    """Ce que le bulletin officiel (points DWD) dit près d'ici, d'après la frise weather/outlook.py, ou None."""
    near = (outlook or {}).get("nearest")
    if not near or near.get("dist", 1e9) > max_km:
        return None
    cells = [c for c in outlook.get("cells", ()) if c.get("cell")]
    if not cells:
        return None
    wx = {}
    for c in cells:
        for w in c["cell"].get("wx") or ():
            if w in OFFICIAL_WX:
                wx.setdefault(w, c["h"])
    return {"place": near.get("place", "?"), "km": near["dist"], "bft": max(c["cell"]["bft_hi"] for c in cells),
            "gust": max((c["cell"].get("gust") or 0) for c in cells) or None, "wx": wx}


def build_forecast(now, qth, inputs, sources, memory=None, outlook=None, altitude=None, model=None, ask=True):
    """Prévision locale complète, prête à afficher (dict). {"available": False, "why": …} hors du domaine appris."""
    lat, lon = qth
    model = model or LocalModel.for_place(lat, lon)
    dom, ref, km = model.domain(lat, lon)
    if dom == "hors":
        return {"available": False, "now": now,
                "why": "Au-delà de 60° de latitude, le modèle n'a rien appris : pas de prévision locale ici."}
    fc = model.predict(inputs, now, lat, lon, altitude, memory.corrections() if memory else None)
    fc.update(available=True, now=now, domain=dom, reference=(ref, km), inputs=dict(inputs), sources=dict(sources))
    # lieu non représenté dans l'apprentissage : 3 points de moins sur le vent, plus loin 10 % de moins (constaté à l'essai)
    k = 0.9 if dom == "loin" else 1.0
    off = 0.03 if km > 40 else 0.0
    kw, kt = WORLD_TRUST if dom == "monde" else (1.0, 1.0)
    rel = {}
    for a, b, key, h in WINDOW_WORDS:
        p = fc["p"][key]
        rel[h] = {"pluie": k * max(p, 1 - p), "vent": k * kw * max(0.0, fc["wind"][h]["p_ok"] - off),
                  "temperature": k * kt * fc["temp"][h]["p_ok"]}
    if memory is not None:
        rel = {h: {name: memory.blend(name, v) for name, v in row.items()} for h, row in rel.items()}
    fc["reliability"] = rel
    fc["score"] = round(100 * sum(rel[6].values()) / 3)
    fc["official"] = official_near(outlook)
    fc["level"], fc["alerts"] = _alerts(fc)
    fc["reasons"] = model.reasons(inputs, now, lat, lon, alt=altitude)
    fc["ask"] = []
    if ask:
        use = model.ask_order(inputs, now, lat, lon, {q[0]: q[3] for q in QUESTIONS}, altitude)
        if "pression" not in inputs:
            use.pop("pression_24h", None)
        fc["ask"] = [k_ for k_, _v in sorted(use.items(), key=lambda x: -x[1] * Q_BY_KEY[x[0]][4])]
    return fc


def _alerts(fc):
    """Niveau (1 à 4) et phrases d'alerte : seulement ce que les chiffres justifient."""
    p, out, lvl = fc["p"], [], 1
    storm = max(p["orage_0_6"], p["orage_6_12"])
    gust = max(p["raf60_0_6"], p["raf60_6_12"])
    fog = max(p["brouillard_3"], p["brouillard_6"], p["brouillard_12"])
    strongest = max(fc["wind"][h]["hi"] for h in HOURS)
    if storm >= 0.15:
        out.append(f"Risque d'orage : {_pct(storm)}")
        lvl = max(lvl, 3 if storm >= 0.35 else 2)
    if gust >= 0.2:
        out.append(f"Rafales de 60 km/h ou plus : {_pct(gust)}")
        lvl = max(lvl, 3 if gust >= 0.5 else 2)
    if p["forte_12"] >= 0.15:
        out.append(f"Fortes pluies (10 mm ou plus en 12 h) : {_pct(p['forte_12'])}")
        lvl = max(lvl, 3 if p["forte_12"] >= 0.4 else 2)
    if fog >= 0.2:
        h = max((3, 6, 12), key=lambda q: p[f"brouillard_{q}"])
        out.append(f"Brouillard possible vers {fc['now'] + timedelta(hours=h):%H} h UTC : {_pct(fog)}")
        lvl = max(lvl, 2)
    cold = min(fc["temp"][h]["c"] for h in HOURS)
    if cold <= 1.0:
        out.append("Gel ou verglas possible" + (" (sol humide)" if (fc["inputs"].get("pluie_passee") or 0) > 0 else ""))
        lvl = max(lvl, 2)
    if bft_of(strongest) >= 8:
        lvl = max(lvl, 3)
    off = fc.get("official")
    if off:
        far = f"{off['place']}, {off['km']:.0f} km"
        if off["bft"] >= 7 and lvl < 3:
            out.append(f"Le bulletin officiel annonce force {off['bft']} en mer ({far}) : rafales possibles à terre, plus que "
                       "ne le dit ce calcul")
            lvl = 3
        for w, h in off["wx"].items():
            out.append(f"Le bulletin officiel annonce : {w} ({far}, vers +{h} h)")
            lvl = max(lvl, 2)
    return lvl, out


def _pct(p):
    v = 100 * p
    return "moins de 1 %" if v < 1 else f"{v:.0f} %" if v < 10 else f"{5 * round(v / 5):.0f} %" if v < 97 else "plus de 95 %"


def rain_words(p):
    return ("temps sec" if p < 0.1 else "pluie peu probable" if p < 0.3 else "pluie possible" if p < 0.55
            else "pluie probable" if p < 0.8 else "pluie très probable")


def wind_words(w):
    lo, hi = bft_of(w["lo"]), bft_of(w["hi"])
    d = dir_words(w["deg"]) if w["deg"] is not None else ""
    f = f"force {w['bft']}" + (f" ({lo} à {hi})" if hi > lo else "")
    return f"{d} {f}".strip()


def headline(fc):
    """Une phrase, pour la barre d'état et le haut du bulletin."""
    p = [fc["p"][k] for _a, _b, k, _h in WINDOW_WORDS]
    now = fc["now"]
    i = max(range(3), key=lambda j: p[j])
    if p[i] < 0.3:
        s = "Temps sec probable sur 12 h"
    else:
        a, b, _k, _h = WINDOW_WORDS[i]
        s = f"{rain_words(p[i]).capitalize()} ({_pct(p[i])}) entre {now + timedelta(hours=a):%H} h et {now + timedelta(hours=b):%H} h UTC"
    return f"{s} ; vent {wind_words(fc['wind'][6])} ; {fc['temp'][6]['c']:.0f} °C dans 6 h"


def forecast_lines(fc, memory=None, width=78):
    """Bloc de texte du bulletin."""
    L = ["CHEZ VOUS, À TERRE — PRÉVISION CALCULÉE PAR LA STATION (0 À 12 H)", "-" * width]
    if not fc.get("available"):
        return L + ["  " + fc.get("why", "non calculée")]
    now = fc["now"]
    L.append(f"  {headline(fc)}.")
    for x in fc["alerts"]:
        L.append(f"  ⚠ {x}")
    L.append("")
    for a, b, key, h in WINDOW_WORDS:
        p, w, t, s = fc["p"][key], fc["wind"][h], fc["temp"][h], fc["sky"][h]
        r = fc["reliability"][h]
        L.append(f"  {now + timedelta(hours=a):%H:%M} → {now + timedelta(hours=b):%H:%M} UTC : {rain_words(p)} ({_pct(p)}) ; "
                 f"vent {wind_words(w)} ; {t['c']:.0f} °C (± {t['sd']:.0f}) ; ciel {SKY_WORDS[s['k']]}")
        L.append(f"      chances que ce soit juste : pluie {100 * r['pluie']:.0f} %, vent à une force près {100 * r['vent']:.0f} %, "
                 f"température à 2 °C près {100 * r['temperature']:.0f} %")
    src = {}
    for g in fc["known"]:
        src.setdefault(fc["sources"].get(g, ("?", 0))[0], []).append(GROUP_WORDS[g])
    if src:
        L += ["", "  D'après : " + " ; ".join(f"{k} ({', '.join(v)})" for k, v in src.items()) + "."]
    else:
        L += ["", "  Aucune information locale : ces chiffres ne sont que le climat du lieu à cette saison. Répondez aux "
                  "questions (Bulletin météo › Chez vous)."]
    why = [(g, d) for g, d in fc["reasons"] if abs(d) >= 3][:2]
    if why:
        L.append("  Pluie de +3 à +6 h : " + " ; ".join(
            f"{GROUP_WORDS[g]} {'augmente' if d > 0 else 'réduit'} le risque de {abs(d):.0f} points" for g, d in why) + ".")
    if memory is not None and memory.score_text():
        L.append("  Constaté chez vous : " + memory.score_text() + ".")
    if fc["domain"] == "loin":
        L.append(f"  Station de référence la plus proche : {fc['reference'][0]}, à {fc['reference'][1]:.0f} km (fiabilité réduite).")
    elif fc["domain"] == "monde":
        L.append("  " + WORLD_NOTE)
    L.append("  Calcul statistique (observations Météo-France 2012-2022), PAS une prévision officielle : les bulletins et la "
             + ("vigilance de Météo-France priment." if fc["domain"] != "monde" else
                "vigilance du service météo national priment."))
    return L

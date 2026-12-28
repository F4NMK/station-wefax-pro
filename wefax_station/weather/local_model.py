"""Moteur IA de prévision locale, embarqué et hors ligne (2.38.0).

Petit réseau de neurones (deux couches de 96 cellules, 20 000 coefficients, fichier assets/ia_meteo.npz) appris sur
les observations SYNOP de Météo-France de 2012 à 2022 : 39 stations de métropole, 1,2 million de relevés à 3 h
(données Météo-France, Licence Ouverte Etalab). Il ne télécharge rien et répond en moins de 1 ms, avec numpy seul.

Ce qu'il reçoit : ce qu'un opérateur peut dire du temps qu'il fait, chaque information étant FACULTATIVE (le réseau
a appris à travailler avec n'importe quel sous-ensemble, et avec des réponses approximatives), la saison, l'heure et
le climat des quatre stations les plus proches. Ce qu'il rend : des PROBABILITÉS (pluie, rafales, brouillard, orage)
et des valeurs avec leur incertitude (vent, température, ciel) à 3, 6 et 12 h.

Vérifié sur 2023-2024, années jamais vues à l'apprentissage, et dans 7 villes jamais vues (modèle d'essai) : les
probabilités annoncées sont celles constatées à 1 ou 3 points près (outils/ia_meteo/LISEZ-MOI.md).

2.47.0 — hors de France, un second réseau de même forme (WorldModel, assets/ia_meteo_monde.npz) prend le relais : il a
appris aussi l'outre-mer, dont l'océan Indien et les tropiques, et sait travailler SANS connaître le climat du lieu.
En France, rien ne change : le premier réseau reste le meilleur.

Le module ne connaît ni l'interface ni les fichiers de l'application : voir weather/local_forecast.py.
"""

import math
from pathlib import Path

import numpy as np

ASSET = Path(__file__).resolve().parents[1] / "assets" / "ia_meteo.npz"
WORLD_ASSET = ASSET.with_name("ia_meteo_monde.npz")
WORLD_MAX_LAT = 60.0  # au-delà, rien d'appris
HOURS = (3, 6, 12)
FAR_KM = 120.0  # au-delà : climat peu représentatif, dit à l'écran
MAX_KM = 300.0  # au-delà : hors du domaine appris, pas de prévision
STORM_TRUST = 0.6  # orages : peu d'exemples, réponse ramenée vers le climat (réglé sur 2022)
_BFT_MS = (0.3, 1.6, 3.4, 5.5, 8.0, 10.8, 13.9, 17.2, 20.8, 24.5, 28.5, 32.7)
_BFT_MID = (0.1, 0.9, 2.4, 4.4, 6.7, 9.3, 12.3, 15.5, 18.9, 22.6, 26.5, 30.6, 34.0)
# poids des incertitudes dans le choix des questions : la pluie et les phénomènes dangereux d'abord
_ASK_W = np.array([2, 2, 1.5, 0.7, 0.3, 0.3, 1, 1, 0.8, 0.8, 0.4])


def bft_of(ms):
    return int(np.searchsorted(_BFT_MS, max(0.0, float(ms)), side="right"))


def _sig(x):
    return 1.0 / (1.0 + np.exp(-np.clip(x, -40, 40)))


def _logit(p):
    p = np.clip(p, 1e-4, 1 - 1e-4)
    return np.log(p / (1 - p))


def _phi(z):
    return 0.5 * (1.0 + math.erf(z / math.sqrt(2.0)))


class LocalModel:
    """Réseau, climat des stations et situations types. Une seule instance, sans état modifiable."""

    _shared = None

    @classmethod
    def shared(cls):
        if cls._shared is None:
            cls._shared = cls()
        return cls._shared

    def __init__(self, path=ASSET):
        with np.load(path, allow_pickle=False) as z:
            d = {k: z[k] for k in z.files}
        self.names = [str(x) for x in d["names"]]
        self.groups = [str(x) for x in d["groupes"]]
        self.targets = [str(x) for x in d["cibles"]]
        self.grp = d["grp"].astype(int)
        self.st_name = [str(x) for x in d["st_nom"]]
        self.st_lat, self.st_lon, self.st_alt = (d[k].astype(float) for k in ("st_lat", "st_lon", "st_alt"))
        self.clim = d["clim"].astype(np.float32)  # [grandeur, station, mois, tranche de 3 h]
        self.clim_i = {str(k): i for i, k in enumerate(d["clim_noms"])}
        self.layers = [(d[f"w{i}"].astype(np.float32), d[f"b{i}"].astype(np.float32)) for i in range(3)]
        self.bank = np.zeros((len(d["banque"]), len(self.names)), np.float32)
        self.bank[:, d["banque_col"].astype(int)] = d["banque"]
        self.bank_pres = d["banque_pres"].astype(np.float32)
        self.scale = d["ecart"].astype(np.float32)
        self.gi = {g: i for i, g in enumerate(self.groups)}
        self.cols = [np.where(self.grp == i)[0] for i in range(len(self.groups))]
        self._always = (self.grp < 0).astype(np.float32)
        self._map = np.zeros((len(self.groups), len(self.names)), np.float32)
        for q, g in enumerate(self.grp):
            if g >= 0:
                self._map[g, q] = 1.0
        self._prior = [self.names.index("c_" + t) for t in self.targets]
        self._time = [self.names.index(n) for n in ("sin1", "cos1", "cz0", "cz6")]

    @classmethod
    def for_place(cls, lat, lon):
        """Réseau à employer pour un lieu : celui de la France jusqu'à 300 km de ses stations, sinon celui du monde."""
        home = LocalModel.shared()
        return home if home.domain(lat, lon)[0] != "hors" else WorldModel.shared()

    # ------------------------------------------------------------------ lieu et climat
    def neighbours(self, lat, lon, alt=None, k=4):
        """Stations de référence : [(indice, distance km, poids)]."""
        d = np.hypot((self.st_lon - lon) * 111.2 * math.cos(math.radians(lat)), (self.st_lat - lat) * 111.2)
        eff = d + (0.15 * np.abs(self.st_alt - alt) if alt is not None else 0.0)
        o = np.argsort(eff)[:k]
        w = 1.0 / (eff[o] + 30.0) ** 2
        w = w / w.sum()
        return [(int(i), float(d[i]), float(x)) for i, x in zip(o, w)]

    def domain(self, lat, lon):
        """(« ok » | « loin » | « hors », nom de la station la plus proche, distance km)."""
        d = np.hypot((self.st_lon - lon) * 111.2 * math.cos(math.radians(lat)), (self.st_lat - lat) * 111.2)
        i = int(np.argmin(d))
        km = float(d[i])
        return ("ok" if km <= FAR_KM else "loin" if km <= MAX_KM else "hors"), self.st_name[i], km

    def climate(self, lat, lon, when, alt=None):
        """Climat du lieu : fonction (grandeur, décalage en heures) -> valeur, interpolée entre les tranches de 3 h."""
        near = self.neighbours(lat, lon, alt)
        tab = sum(w * self.clim[:, i, when.month - 1] for i, _d, w in near)  # [grandeur, 8]
        h = when.hour + when.minute / 60.0

        def value(name, shift=0):
            x = ((h + shift) / 3.0) % 8.0
            a = int(x) % 8
            f = x - int(x)
            row = tab[self.clim_i[name]]
            return float(row[a] * (1 - f) + row[(a + 1) % 8] * f)

        return value

    def _season_shift(self, lat):
        return 0.0

    # ------------------------------------------------------------------ entrées
    def features(self, inputs, when, lat, lon, alt=None):
        """(ligne d'entrées, présence des groupes, climat). `when` : datetime UTC ; `inputs` : voir le détail ci-dessous.

        pression (hPa au niveau de la mer), tendance (hPa / 3 h), vent (m/s, degrés d'où il vient ou None),
        ciel (0 dégagé … 4 couvert), nuages (0 aucun bas, 1 petits cumulus, 2 bourgeonnants, 3 couche basse grise),
        voile (0/1), temperature (°C), humidite (%), visibilite (0 < 1 km … 4 > 20 km), pluie (0/1),
        pluie_passee (0, 0.5, 1), orage (0/1), gradient (est, nord : hPa pour 500 km), pression_24h (hPa / 24 h)."""
        c = self.climate(lat, lon, when, alt)
        x = np.zeros(len(self.names), np.float32)
        m = np.zeros(len(self.groups), np.float32)

        def put(name, v):
            x[self.names.index(name)] = v

        def have(g):
            v = inputs.get(g)
            if v is None:
                return None
            m[self.gi[g]] = 1.0
            return v

        hour = when.hour + when.minute / 60.0
        doy = when.timetuple().tm_yday - 1 + hour / 24.0 + self._season_shift(lat)
        lat = abs(lat)
        a = 2 * math.pi * doy / 365.25
        for n, v in (("sin1", math.sin(a)), ("cos1", math.cos(a)), ("sin2", math.sin(2 * a)), ("cos2", math.cos(2 * a))):
            put(n, v)
        la = math.radians(lat)
        for q in (0,) + HOURS:
            de = math.radians(23.44) * math.sin(2 * math.pi * (doy + q / 24.0 - 80) / 365.25)
            ha = math.radians(15.0 * (hour + q + lon / 15.0 - 12.0))
            put(f"cz{q}", math.sin(la) * math.sin(de) + math.cos(la) * math.cos(de) * math.cos(ha))
            put(f"cT{q}", (c("T", q) - 12.0) / 8.0)
        for t in self.targets:
            p = min(0.98, max(2e-3, c(t)))
            put("c_" + t, math.log(p / (1 - p)) / 2.0)
        put("cff", c("ff") / 5.0)
        put("cff6", c("ff", 6) / 5.0)
        put("cn", c("n", 6))
        v = have("pression")
        if v is not None:
            put("p", (v - 1013.0) / 10.0)
        v = have("tendance")
        if v is not None:
            put("dp3", v / 2.0)
            put("dp3a", abs(v) / 2.0)
        v = have("vent")
        if v is not None:
            ms, deg = v
            b = bft_of(ms)
            w = _BFT_MID[b]
            put("wf", w / 6.0)
            if b > 0 and deg is not None:
                r = math.radians(round(float(deg) / 45.0) * 45.0)
                put("wu", -w * math.sin(r) / 6.0)
                put("wv", -w * math.cos(r) / 6.0)
                put("w1u", -math.sin(r))
                put("w1v", -math.cos(r))
        v = have("ciel")
        if v is not None:
            put("n", (0.0, 0.2, 0.5, 0.8, 1.0)[int(v)])
            put("n0", float(int(v) == 0))
            put("n1", float(int(v) == 4))
        v = have("nuages")
        if v is not None:
            put(f"cl{int(v)}", 1.0)
        v = have("voile")
        if v is not None:
            put("chv" if v else "ch0", 1.0)
        v = have("temperature")
        if v is not None:
            put("ta", (v - c("T")) / 5.0)
            put("tabs", (v - 12.0) / 8.0)
        v = have("humidite")
        if v is not None:
            put("rh", (v - 75.0) / 20.0)
            put("rh95", float(v >= 95))
        v = have("visibilite")
        if v is not None:
            put("v", int(v) / 4.0)
            put("v0", float(int(v) == 0))
            put("v1", float(int(v) == 1))
        v = have("pluie")
        if v is not None:
            put("r", float(bool(v)))
        v = have("pluie_passee")
        if v is not None:
            put("r3", float(v))
        v = have("orage")
        if v is not None:
            put("o", float(bool(v)))
        v = have("gradient")
        if v is not None:
            put("gx", v[0] / 6.0)
            put("gy", v[1] / 6.0)
            put("gm", math.hypot(*v) / 6.0)
        v = have("pression_24h")
        if v is not None:
            put("dp24", v / 8.0)
        return x, m, c

    # ------------------------------------------------------------------ calcul
    def _net(self, X, M):
        z = np.concatenate([X * (self._always + M @ self._map), M], 1).astype(np.float32)
        for w, b in self.layers[:-1]:
            z = z @ w + b
            z = z * _sig(z)
        w, b = self.layers[-1]
        return z @ w + b

    def _heads(self, X, M):
        o = self._net(X, M)
        nb = len(self.targets)
        prior = 2.0 * X[:, self._prior]
        lg = o[:, :nb] + prior
        for j, t in enumerate(self.targets):
            if t.startswith("orage"):
                lg[:, j] = prior[:, j] + STORM_TRUST * (lg[:, j] - prior[:, j])
        mid = o[:, nb + 6:nb + 9] + 0.8
        lo = mid - np.logaddexp(0, o[:, nb + 9:nb + 12])
        hi = mid + np.logaddexp(0, o[:, nb + 12:nb + 15])
        return {
            "logit": lg,
            "t_anom": o[:, nb:nb + 3] * 5.0,
            "t_sd": np.exp(np.clip(o[:, nb + 3:nb + 6], -3, 2) - 0.5) * 5.0,
            "w_mid": np.maximum(mid, 0) * 2.0,  # racine du vent moyen (m/s)
            "w_lo": np.maximum(lo, 0) * 2.0,
            "w_hi": np.maximum(hi, 0) * 2.0,
            "uv": o[:, nb + 15:nb + 21] * 6.0,
            "sky": o[:, nb + 21:nb + 30].reshape(-1, 3, 3),
        }

    def predict(self, inputs, when, lat, lon, alt=None, local=None):
        """Prévision complète. `local` : corrections apprises sur place (weather/local_forecast.py) :
        {"logit": {cible: décalage}, "wind": décalage sur la racine du vent, "temp": décalage °C}."""
        x, m, c = self.features(inputs, when, lat, lon, alt)
        h = self._heads(x[None], m[None])
        local = local or {}
        shift = local.get("logit") or {}
        out = {"p": {}, "known": [g for g in self.groups if m[self.gi[g]]]}
        for j, t in enumerate(self.targets):
            out["p"][t] = float(_sig(h["logit"][0, j] + float(shift.get(t, 0.0))))
        dw, dt = float(local.get("wind", 0.0)), float(local.get("temp", 0.0))
        out["wind"], out["temp"], out["sky"] = {}, {}, {}
        for j, q in enumerate(HOURS):
            lo, mid, hi = (max(0.0, float(h[k][0, j]) + dw) for k in ("w_lo", "w_mid", "w_hi"))
            u, v = float(h["uv"][0, j]), float(h["uv"][0, j + 3]) * (-1.0 if self._season_shift(lat) else 1.0)
            steady = math.hypot(u, v) >= 0.35 * mid * mid and mid * mid >= 1.6
            out["wind"][q] = {"ms": mid * mid, "lo": lo * lo, "hi": hi * hi, "bft": bft_of(mid * mid),
                              "deg": (math.degrees(math.atan2(-u, -v)) % 360.0) if steady else None,
                              "p_ok": self._p_force(lo, mid, hi)}
            sd = float(h["t_sd"][0, j])
            out["temp"][q] = {"c": c("T", q) + float(h["t_anom"][0, j]) + dt, "sd": sd, "p_ok": 2 * _phi(2.0 / sd) - 1}
            s = np.exp(h["sky"][0, j] - h["sky"][0, j].max())
            s = s / s.sum()
            out["sky"][q] = {"k": int(np.argmax(s)), "p": [float(z) for z in s]}
        # +9 h n'est pas appris : rien n'est affiché pour cette échéance
        return out

    @staticmethod
    def _p_force(lo, mid, hi):
        """Probabilité que la force Beaufort soit juste à ±1 (quantiles 10 / 50 / 90 % de la racine du vent)."""
        s0, s1 = (mid - lo) / 1.2816 + 1e-3, (hi - mid) / 1.2816 + 1e-3
        b = bft_of(mid * mid)

        def cdf(z):
            return _phi((z - mid) / (s0 if z < mid else s1))

        low = 0.0 if b <= 1 else cdf(math.sqrt(_BFT_MS[b - 2]))
        high = 1.0 if b >= 11 else cdf(math.sqrt(_BFT_MS[b + 1]))
        return high - low

    # ------------------------------------------------------------------ que demander à l'opérateur ?
    def _doubt(self, h):
        p = np.clip(_sig(h["logit"]), 1e-4, 1 - 1e-4)
        e = -(p * np.log(p) + (1 - p) * np.log(1 - p))
        return (e * _ASK_W).sum(1) + 0.1 * np.log(h["t_sd"]).sum(1) + 0.15 * np.log(
            np.maximum((h["w_hi"] - h["w_lo"]) / 2.0, 0.05)).sum(1)

    def ask_order(self, inputs, when, lat, lon, questions, alt=None, k=30):
        """Utilité de chaque question restante : baisse moyenne du doute si l'opérateur y répondait.

        questions : {clé: (groupes…)}. Les réponses plausibles sont prises dans les situations réelles qui
        ressemblent le plus à ce que l'on sait déjà. Renvoie {clé: utilité ≥ 0}."""
        x, m, _c = self.features(inputs, when, lat, lon, alt)
        cand = {q: [self.gi[g] for g in gs if not m[self.gi[g]]] for q, gs in questions.items()}
        cand = {q: g for q, g in cand.items() if g}
        if not cand:
            return {}
        d = (((self.bank[:, self._time] - x[self._time]) / self.scale[self._time]) ** 2).sum(1) * 0.7
        known = [i for i in range(len(self.grp)) if self.grp[i] >= 0 and m[self.grp[i]]]
        if known:
            z = ((self.bank[:, known] - x[known]) / self.scale[known]) ** 2
            d = d + (z * self.bank_pres[:, self.grp[known]]).sum(1) * (6.0 / max(6, len(known)))
        near = np.argpartition(d, k)[:k]
        X = np.repeat(x[None], k * len(cand), 0)
        M = np.repeat(m[None], k * len(cand), 0)
        for c, gs in enumerate(cand.values()):
            rows = np.arange(c * k, (c + 1) * k)
            for g in gs:
                X[np.ix_(rows, self.cols[g])] = self.bank[np.ix_(near, self.cols[g])]
                M[rows, g] = self.bank_pres[near, g]
        now = float(self._doubt(self._heads(x[None], m[None]))[0])
        after = self._doubt(self._heads(X, M)).reshape(len(cand), k).mean(1)
        return {q: max(0.0, now - float(a)) for q, a in zip(cand, after)}

    def reasons(self, inputs, when, lat, lon, target="pluie_3_6", alt=None):
        """Poids de chaque information connue sur une probabilité : [(groupe, écart en points)], le plus fort d'abord."""
        x, m, _c = self.features(inputs, when, lat, lon, alt)
        known = np.where(m > 0)[0]
        if not len(known):
            return []
        M = np.repeat(m[None], len(known) + 1, 0)
        for r, g in enumerate(known):
            M[r + 1, g] = 0.0
        j = self.targets.index(target)
        p = _sig(self._heads(np.repeat(x[None], len(M), 0), M)["logit"][:, j])
        out = [(self.groups[g], 100.0 * float(p[0] - p[r + 1])) for r, g in enumerate(known)]
        return sorted(out, key=lambda v: -abs(v[1]))


class WorldModel(LocalModel):
    """Réseau pour les lieux hors de France (2.47.0) : climat du lieu inconnu, remplacé par un climat moyen selon la
    latitude, la saison et l'heure solaire. Le réseau sait que ce climat est approximatif (entrée « clim_inconnu ») et
    s'appuie sur les observations ; la mémoire du lieu (LocalMemory) apprend ensuite le reste.

    Hémisphère sud : saison décalée de six mois, nord et sud échangés pour le vent et la pression. Autour d'une dépression
    l'air tourne dans l'autre sens : vue dans un miroir, la situation est celle que le réseau connaît."""

    _shared = None

    def __init__(self, path=WORLD_ASSET):
        super().__init__(path)
        with np.load(path, allow_pickle=False) as z:
            self.basis = z["base"].astype(np.float64)  # [grandeur, coefficients]
            self.is_p = z["base_proba"].astype(bool)

    @classmethod
    def shared(cls):
        if cls.__dict__.get("_shared") is None:
            cls._shared = cls()
        return cls._shared

    def _season_shift(self, lat):
        return 182.62 if lat < 0 else 0.0

    def domain(self, lat, lon):
        return ("monde" if abs(lat) <= WORLD_MAX_LAT else "hors"), "", 0.0

    @staticmethod
    def _phi(la, mo, hs):
        """Base du climat moyen (même ordre qu'à l'apprentissage, outils/ia_meteo/donnees_monde.py)."""
        z, a, b = la / 45.0, 2 * math.pi * (mo + 0.5) / 12, 2 * math.pi * hs / 24
        f = [1.0, z, z * z]
        for k in (math.sin(a), math.cos(a)):
            f += [k, k * z, k * z * z]
        for k in (math.sin(b), math.cos(b), math.sin(2 * b), math.cos(2 * b)):
            f += [k, k * z]
        return np.array(f + [math.cos(b) * math.cos(a) * z, math.cos(b) * math.sin(a) * z])

    def climate(self, lat, lon, when, alt=None):
        la = abs(lat)
        doy = (when.timetuple().tm_yday - 1 + self._season_shift(lat)) % 365.25
        mo = min(int(doy / 30.4375), 11) if lat < 0 else when.month - 1
        h = when.hour + when.minute / 60.0

        def value(name, shift=0):
            i = self.clim_i[name]
            y = float(self.basis[i] @ self._phi(la, mo, (h + shift + lon / 15.0) % 24.0))
            if name == "T" and alt is not None:
                y -= 0.0065 * max(0.0, float(alt) - 50.0)  # l'air se refroidit en montant ; stations apprises près de la mer
            return float(_sig(y)) if self.is_p[i] else max(y, 0.1) if name == "ff" else min(1.0, max(0.0, y)) if name == "n" else y

        return value

    def features(self, inputs, when, lat, lon, alt=None):
        if lat < 0:
            inputs = dict(inputs)
            if inputs.get("vent") is not None and inputs["vent"][1] is not None:
                inputs["vent"] = (inputs["vent"][0], (180.0 - float(inputs["vent"][1])) % 360.0)
            if inputs.get("gradient") is not None:
                inputs["gradient"] = (inputs["gradient"][0], -inputs["gradient"][1])
        x, m, c = super().features(inputs, when, lat, lon, alt)
        x[self.names.index("clim_inconnu")] = 1.0
        return x, m, c

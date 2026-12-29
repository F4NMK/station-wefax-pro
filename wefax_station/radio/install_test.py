"""Essai de l'installation (2.39.0) : antenne, câble, choke, contrepoids… mesurés à réglages toujours identiques.

Demande de F4NMK le 25/12/2026, en posant ses chokes : des captures d'écran ne se comparent pas (préampli, NR, porteuse
ou carte en cours, fading). Ici, chaque mesure fait la même chose : P.AMP 1, atténuateur et NR coupés, gain RF au maximum,
filtre 3 kHz ; niveau du S-mètre sur des fréquences libres (le BRUIT, de 3,8 à 24,6 MHz), puis sur cinq émetteurs du DWD
(le SIGNAL). Les émissions WEFAX et RTTY sont à amplitude constante : le S-mètre y est le même avec ou sans carte, ce que
le S/N audio ne permet pas. Deux tours : l'écart entre eux dit de combien une mesure varie toute seule.

L'échelle d'un S-mètre n'est pas étalonnée : les dB sont indicatifs, seul l'écart entre deux mesures du même poste compte.
Aucune émission. Ce module n'a pas d'interface ; l'analyse (compare, single_report…) ne touche pas au poste.
"""

import math
import time
from datetime import datetime, timedelta, timezone
from statistics import median

import numpy as np

from wefax_station.core.errors import note_swallowed
from wefax_station.dsp.scan_diagnostics import assess_scan_audio
from wefax_station.radio.rig_check import RigCheck
from wefax_station.version import SOFTWARE_VERSION

# zone : fréquences à l'écart des émissions connues ; la médiane des trois écarte une station inattendue
NOISE_ZONES = (
    ("3,8 MHz", (3843.0, 3861.0, 3868.0)),
    ("5,3 MHz", (5290.0, 5320.0, 5425.0)),
    ("7,9 MHz", (7812.0, 7846.0, 7894.0)),
    ("10,1 MHz", (10060.0, 10075.0, 10088.0)),
    ("13,9 MHz", (13893.0, 13908.0, 13921.0)),
    ("18 MHz", (18020.0, 18035.0, 18050.0)),
    ("24,6 MHz", (24550.0, 24610.0, 24700.0)),
)
STATIONS = (("DDH3", 3855.0, "3,8 MHz"), ("DDH7", 7646.0, "7,9 MHz"), ("DDK3", 7880.0, "7,9 MHz"),
            ("DDK9", 10100.8, "10,1 MHz"), ("DDK6", 13882.5, "13,9 MHz"))
# 2.39.2 — bords des bandes montantes / descendantes du VDSL2 (plan 998ADE17, celui autorisé en France par l'Arcep) : le
# bruit d'une ligne VDSL y change d'un coup. (limite en kHz, côté fort, fréquences à gauche, à droite) ; de chaque côté on
# garde la plus calme : deux de ces limites tombent dans des bandes de radiodiffusion. 3,75 MHz écarté (bande des 80 m).
# Trouvé le 25/12 chez F4NMK : S9+9 à 5,3 MHz, S9 à 7,9, S5 à 10,1, S9+3 à 13,9 et S1 à 18 MHz.
VDSL_EDGES = (
    (5200.0, "droite", (5120.0, 5145.0, 5165.0), (5235.0, 5255.0, 5275.0)),
    (8500.0, "gauche", (8425.0, 8445.0, 8465.0), (8535.0, 8555.0, 8575.0)),
    (12000.0, "droite", (11922.0, 11942.0, 11962.0, 11982.0), (12018.0, 12105.0, 12125.0, 12145.0)),
    (17664.0, "gauche", (17607.0, 17622.0, 17632.0, 17642.0), (17687.0, 17702.0, 17912.0, 17932.0)),
)
STEP_DB = 8.0  # marche nette ; le bruit naturel ne change pas en 100 à 300 kHz
ROUNDS = 2
FLOOR_RAW = 7  # en dessous (S0), le S-mètre ne descend plus : le vrai niveau peut être plus bas
HEARD_DB = 6.0  # une station « sort du bruit » à partir d'un point S
MIN_DB = 3.0  # plus petit écart retenu, même quand les deux tours sont identiques


def raw_to_dbm(raw, s9=120):
    """Échelle nominale (6 dB par point S), sans l'arrondi au point S de l'affichage."""
    raw = float(raw)
    return -127.0 + 54.0 * raw / s9 if raw <= s9 else -73.0 + 60.0 * (raw - s9) / max(1, 241 - s9)


def s_text(dbm):
    if dbm is None:
        return "—"
    return f"S{max(0, round((dbm + 127.0) / 6.0))}" if dbm < -72.5 else f"S9+{dbm + 73.0:.0f}"


# --------------------------------------------------------------------------------------------- mesure
class InstallTest(RigCheck):
    WHAT, DURATION = "Mesure de l'installation", "≈ 1 min 30"
    CHART_MARGIN_MIN = 3  # 2.39.1 — 4 min auparavant : aucun créneau pendant les séries de cartes toutes les 12 min

    def __init__(self, station, label, pause=time.sleep, on_done=None):
        super().__init__(station, pause)
        self.label, self.on_done, self.result, self.progress = label, on_done, None, 0.0
        self.cancelled = False

    def run(self):
        r = self.r
        start = (float(r.actual_freq_khz), int(r.actual_preamp), bool(r.actual_att), int(getattr(r, "actual_rf_gain", 255) or 255))
        saved_cb, r.log_cb = r.log_cb, None  # une cinquantaine de changements de fréquence : pas dans le journal
        readings = []
        try:
            r.agc_forced = "FAST"  # 2.40.0 — S-mètre lu juste après chaque QSY : une AGC lente traînerait
            r.set_attenuator(False)
            r.set_preamp(1)
            r.set_rf_gain(255)
            jobs = [("bruit", z, "", k) for z, ks in NOISE_ZONES for k in ks] + [("station", z, i, k) for i, k, z in STATIONS]
            jobs.sort(key=lambda j: j[3])
            edges = [("marche", f"{e / 1000:.1f} MHz", side, k) for e, _s, lo, hi in VDSL_EDGES
                     for side, ks in (("gauche", lo), ("droite", hi)) for k in ks]
            total, done = ROUNDS * len(jobs) + len(edges), 0
            for n in range(ROUNDS):
                todo = jobs if n % 2 == 0 else jobs[::-1] + edges  # les marches : un seul passage, à la fin
                for kind, zone, sid, khz in todo:
                    if self.cancelled:
                        break
                    arb = getattr(self.st, "hybrid_arbiter", None)
                    if arb is not None:  # le chien de garde des scans (70 s) ne doit pas couper la mesure
                        arb.scan_started_mono = time.monotonic()
                    readings.append(self._spot(n + 1, kind, zone, sid, khz))
                    done += 1
                    self.progress = done / total
                    self.message = f"Mesure en cours : {100 * self.progress:.0f} % ({khz:.0f} kHz)"
            conditions = {"preampli": int(r.actual_preamp), "attenuateur": bool(r.actual_att), "nr": False,
                          "gain_rf": int(getattr(r, "actual_rf_gain", 255) or 0), "mode": str(r.actual_mode_str),
                          "filtre": str(r.actual_filter_str), "agc": "FAST"}
        finally:
            r.agc_forced = None
            try:
                r.set_wefax_frequency(start[0], True)
                r.set_rf_gain(start[3])
                r.set_attenuator(start[2])
                if not start[2]:
                    r.set_preamp(start[1])
            except Exception as exc:
                note_swallowed("radio.install_test:restore", exc)
            r.log_cb = saved_cb
        if self.cancelled:
            self.message = "Mesure arrêtée : rien n'est gardé."
            return
        if sum(1 for x in readings if x["raw"]) < 0.8 * len(readings):
            self.message = "Mesure non gardée : le S-mètre du poste ne répond pas assez. Vérifiez la liaison CAT."
            return
        self.result = {"t": datetime.now(timezone.utc).isoformat(timespec="seconds"), "label": self.label,
                       "poste": str(r.rig_name), "version": SOFTWARE_VERSION, "s9": 130 if "YAESU" in r.protocol else 120,
                       "conditions": conditions, "releves": readings}
        self.message = f"Mesure « {self.label} » terminée."
        if self.on_done is not None:
            self.on_done(self.result)

    def _s_raw(self):
        r = self.r
        if "ICOM" in r.protocol:  # une seule question : dix fois plus rapide que la lecture complète du poste
            rep = r._civ_transaction([0x15, 0x02])
            if rep and len(rep) >= 4 and rep[0] == 0x15 and rep[1] == 0x02:
                txt = f"{rep[2]:02x}{rep[3]:02x}"
                return int(txt) if txt.isdigit() else None
            return None
        return int(r.s_meter_raw) if r.poll_hardware_state() and r.s_meter_valid else None

    def _spot(self, turn, kind, zone, sid, khz):
        ok = bool(self.r.set_wefax_frequency(khz, True))
        self.pause(0.35)
        n, gap = (12, 0.16) if kind == "station" else (6, 0.05)  # station : ≈ 2 s, le fading compte
        raw = []
        for _ in range(n):
            v = self._s_raw() if ok else None
            if v is not None:
                raw.append(v)
            self.pause(gap)
        row = {"tour": turn, "type": kind, "zone": zone, "id": sid, "khz": khz, "raw": raw}
        if getattr(self.st, "audio_live_connected", False) and kind == "station":
            a = assess_scan_audio(np.asarray(self.st.audio_ring).copy(), self.st.audio_fs)
            for key, name in (("proxy_db", "sn_audio_db"), ("peak_contrast_db", "pic_db"), ("peak_hz", "pic_hz"),
                              ("rms_dbfs", "audio_dbfs")):
                if a.get(key) is not None:
                    row[name] = round(float(a[key]), 1)
        return row


# --------------------------------------------------------------------------------------------- analyse
def _spots(measures):
    """{(type, zone, id, khz): [niveau en dBm de chaque tour de chaque mesure]} et indication « sous l'échelle »."""
    out, low = {}, {}
    for m in measures:
        for x in m["releves"]:
            if x["raw"]:
                k = (x["type"], x["zone"], x["id"], float(x["khz"]))
                v = median(x["raw"])
                out.setdefault(k, []).append(raw_to_dbm(v, m.get("s9", 120)))
                low.setdefault(k, []).append(v < FLOOR_RAW)
    return out, {k: sum(v) * 2 > len(v) for k, v in low.items()}


def summary(measures):
    """Niveaux d'une installation (une ou plusieurs mesures) : bruit par zone, signal et marge par station."""
    sp, low = _spots(measures)
    zones, stations, spread = {}, {}, []
    for zone, ks in NOISE_ZONES:
        keys = [("bruit", zone, "", k) for k in ks if ("bruit", zone, "", k) in sp]
        if keys:
            zones[zone] = {"dbm": median(median(sp[k]) for k in keys), "bas": sum(low[k] for k in keys) * 2 > len(keys)}
            spread += [max(sp[k]) - min(sp[k]) for k in keys if len(sp[k]) > 1]
    for sid, khz, zone in STATIONS:
        k = ("station", zone, sid, khz)
        if k in sp:
            v = median(sp[k])
            margin = v - zones[zone]["dbm"] if zone in zones else None
            stations[sid] = {"khz": khz, "dbm": v, "marge": margin, "entendue": margin is not None and margin >= HEARD_DB,
                             "varie": max(sp[k]) - min(sp[k])}
    return {"zones": zones, "stations": stations, "dispersion": median(spread) if spread else 0.0,
            "mort": bool(zones) and all(z["bas"] for z in zones.values()) and not any(s["entendue"] for s in stations.values()),
            "n": len(measures), "t": [m["t"] for m in measures]}


def vdsl_check(measures):
    """Marches de bruit aux limites du VDSL2. Renvoie None si la mesure ne les contient pas (avant 2.39.2).

    {"marches": [{khz, gauche, droite, ecart (> 0 dans le sens du VDSL), nette}], "niveau", "titre", "texte"}"""
    lev = {}
    for m in measures:
        for x in m["releves"]:
            if x["type"] == "marche" and x["raw"]:
                lev.setdefault((x["zone"], x["id"], x["khz"]), []).append(raw_to_dbm(median(x["raw"]), m.get("s9", 120)))
    if not lev:
        return None
    steps = []
    for edge, strong, lo, hi in VDSL_EDGES:
        z = f"{edge / 1000:.1f} MHz"
        a, b = ([median(lev[z, side, k]) for k in ks if (z, side, k) in lev] for side, ks in (("gauche", lo), ("droite", hi)))
        if a and b:
            d = (min(a) - min(b)) * (1 if strong == "gauche" else -1)
            steps.append({"khz": edge, "gauche": min(a), "droite": min(b), "ecart": d, "nette": d >= STEP_DB, "fort": strong})
    n, wrong = sum(s["nette"] for s in steps), sum(s["ecart"] <= -STEP_DB for s in steps)
    if n >= 3 and not wrong:
        level, title = "moins", "Bruit de type VDSL très probable"
        text = (f"Le bruit change d'un coup à {n} des {len(steps)} limites de bande du VDSL2 (Internet par fil téléphonique), dans le "
                "bon sens. La source peut être votre ligne ou celle d'un voisin. Pour le savoir : débranchez votre box du "
                "téléphone et remesurez.")
    elif n >= 2 and not wrong:
        level, title = "neutre", "Bruit de type VDSL possible"
        text = f"{n} marches sur {len(steps)} dans le sens attendu. À remesurer à une autre heure, ou à regarder sur le spectre du poste."
    else:
        level, title = "mieux", "Pas de signature VDSL"
        text = "Le bruit ne change pas d'un coup aux limites de bande du VDSL2. Un bruit fort viendrait alors d'autre chose."
    return {"marches": steps, "niveau": level, "titre": title, "texte": text}


def compare(ref, new):
    """Écart « new » moins « ref » (listes de mesures) et verdict en clair."""
    a, b = summary(ref), summary(new)
    sa, la = _spots(ref)
    sb, lb = _spots(new)
    zones = {}
    for zone, ks in NOISE_ZONES:
        d = [median(sb[k]) - median(sa[k]) for k in (("bruit", zone, "", f) for f in ks)
             if k in sa and k in sb and not (la[k] and lb[k])]
        zones[zone] = median(d) if d else None  # None : sous l'échelle du S-mètre des deux côtés
    stations = {}
    for sid, _k, _z in STATIONS:
        x, y = a["stations"].get(sid), b["stations"].get(sid)
        if x and y and (x["entendue"] or y["entendue"]):
            stations[sid] = {"signal": y["dbm"] - x["dbm"],
                             "marge": None if x["marge"] is None or y["marge"] is None else y["marge"] - x["marge"]}
    dz = [v for v in zones.values() if v is not None]
    dn = median(dz) if dz else None
    ds = median(s["signal"] for s in stations.values()) if stations else None
    gm = [s["marge"] for s in stations.values() if s["marge"] is not None]
    dm = median(gm) if gm else None
    limit = max(MIN_DB, 1.5 * max(a["dispersion"], b["dispersion"]))
    ta, tb = (median(datetime.fromisoformat(t).timestamp() for t in x["t"]) for x in (a, b))
    gap_min = abs(tb - ta) / 60.0
    level, title, text = _verdict(a, b, dn, ds, dm, limit)
    notes = []
    # 2.39.2 — la médiane cache des bandes qui vont en sens contraire (25/12 : −5 dB à 3,8 MHz, +15 à 10,1 : « inchangé »)
    if level != "coupure" and not (a["mort"] or b["mort"]) and dz and min(dz) <= -limit and max(dz) >= limit:
        down, up = (f((v, z) for z, v in zones.items() if v is not None) for f in (min, max))
        level, title = "neutre", "Pas de conclusion : le bruit ne change pas dans le même sens partout"
        text = (f"Il baisse à {down[1]} ({down[0]:+.0f} dB) et monte à {up[1]} ({up[0]:+.0f} dB). Un choke, un câble ou un contrepoids "
                "agit plutôt dans le même sens sur des bandes voisines : c'est sans doute l'effet de l'heure ou d'un parasite.")
    elif gap_min > 60 and level in ("mieux", "moins") and not (a["mort"] or b["mort"]):
        level, title = "neutre", f"À confirmer, mesures trop éloignées. {title}"
    if gap_min > 60 and level != "coupure":
        notes.append(f"Les deux installations ont été mesurées à {_hours(gap_min)} d'écart : la propagation et le bruit naturel "
                     "changent dans l'intervalle, surtout au lever et au coucher du soleil.")
    if min(a["n"], b["n"]) < 2 and level != "coupure":
        notes.append("Une seule mesure d'un des deux côtés. Pour être sûr : remesurer, remettre l'ancien montage, remesurer "
                     "(A, B, A, B), à quelques minutes d'intervalle.")
    if len(dz) < len(zones):
        notes.append("Certaines zones sont sous l'échelle du S-mètre (S0) des deux côtés : leur bruit ne se compare pas.")
    return {"a": a, "b": b, "zones": zones, "stations": stations, "bruit": dn, "signal": ds, "marge": dm, "seuil": limit,
            "ecart_min": gap_min, "niveau": level, "titre": title, "texte": text, "notes": notes}


def _hours(minutes):
    return f"{minutes:.0f} min" if minutes < 90 else f"{minutes / 60:.0f} h"


def _verdict(a, b, dn, ds, dm, lim):
    if b["mort"] and not a["mort"]:
        return ("coupure", "Plus rien n'arrive au poste",
                "S-mètre à zéro partout, bruit compris. Même un mauvais choke laisse passer du bruit : il s'agit plutôt d'une "
                "coupure ou d'un court-circuit dans ce qui vient d'être changé (soudure, fiche, coax). À vérifier à "
                "l'ohmmètre avant tout le reste, et ne pas émettre.")
    if a["mort"] and not b["mort"]:
        return "mieux", "Le signal est revenu", "La référence ne recevait rien ; cette installation reçoit."
    if a["mort"] and b["mort"]:
        return "coupure", "Rien n'arrive, ni avant ni après", "La panne est ailleurs que dans ce qui vient d'être changé."
    if dn is None:
        return "neutre", "Comparaison impossible", "Le bruit est sous l'échelle du S-mètre dans toutes les zones."
    if dm is None:
        if abs(dn) < lim:
            return "neutre", "Pas de différence mesurable", "Le bruit n'a pas changé et aucune station n'est assez forte pour juger."
        return ("neutre", f"Bruit {'en baisse' if dn < 0 else 'en hausse'} de {abs(dn):.0f} dB, sans station pour juger",
                "Aucune station n'est assez forte : impossible de dire si le signal utile a suivi. À refaire à une meilleure heure.")
    if dn <= -lim and dm >= MIN_DB:
        return ("mieux", f"Gain réel : le bruit baisse de {-dn:.0f} dB, les stations sortent mieux",
                f"Les stations dépassent le bruit de {dm:.0f} dB de plus qu'avant. C'est l'effet attendu d'un choke, d'un meilleur "
                "contrepoids ou d'une antenne éloignée des parasites.")
    if dn <= -lim and dm <= -MIN_DB:
        return ("moins", "Perte de signal", f"Les stations perdent {-ds:.0f} dB, plus que le bruit ({-dn:.0f} dB). Contact douteux, "
                "coax abîmé, ou antenne moins bien couplée : à vérifier.")
    if dn <= -lim:
        return ("neutre" if dn > -10 else "moins", f"Tout baisse d'autant : bruit {dn:+.0f} dB, stations {ds:+.0f} dB",
                "Ce n'est pas un gain : le niveau général a baissé, la réception reste la même. "
                + ("Une baisse de plus de 10 dB fait penser à un contact douteux ou à une perte dans le câble."
                   if dn <= -10 else "Une petite perte comme celle-ci ne gêne pas la réception."))
    if dn >= lim and dm <= -MIN_DB:
        return ("moins", f"Plus de bruit : {dn:+.0f} dB", f"Les stations dépassent le bruit de {-dm:.0f} dB de moins. Parasite "
                "nouveau (alimentation, chargeur, éclairage) ou câble qui ramasse du bruit.")
    if dn >= lim:
        return ("neutre" if dm < MIN_DB else "mieux", f"Tout monte : bruit {dn:+.0f} dB, stations {ds:+.0f} dB",
                "L'antenne capte plus. " + ("Les stations y gagnent." if dm >= MIN_DB else "La réception reste la même."))
    if dm >= MIN_DB or dm <= -MIN_DB:
        return ("neutre", f"Bruit inchangé, stations {ds:+.0f} dB",
                "Le bruit n'a pas bougé : l'écart vient sans doute de la propagation (fading). À confirmer en remettant "
                "l'ancien montage pour une mesure de plus.")
    return ("neutre", "Pas de différence mesurable", f"Bruit {dn:+.0f} dB, stations {ds:+.0f} dB : c'est moins que ce qu'une "
            f"mesure varie toute seule (± {lim:.0f} dB).")


def single_verdict(s):
    """(niveau, titre, texte) d'une installation seule."""
    if s["mort"]:
        return _verdict({"mort": False}, s, None, None, None, 0)
    heard = [k for k, v in s["stations"].items() if v["entendue"]]
    known = [z["dbm"] for z in s["zones"].values()]
    dbm = median(known) if known else -127.0
    word = "faible" if dbm < -106 else "moyen" if dbm < -88 else "fort"
    if not heard:
        return ("moins", f"Bruit {word}, aucune station au-dessus du bruit",
                "L'antenne est bien reliée (elle capte du bruit), mais aucun des cinq émetteurs du DWD n'en sort. Heure "
                "défavorable, bruit local trop fort, ou antenne qui rend peu.")
    return ("mieux" if len(heard) >= 3 else "neutre", f"Bruit {word}, {len(heard)} émetteur{'s' if len(heard) > 1 else ''} sur {len(s['stations'])} au-dessus du bruit",
            f"Reçues : {', '.join(heard)}. Pour savoir si un changement apporte quelque chose, il faut une mesure avant et une après.")


# --------------------------------------------------------------------------------------------- périodes et cartes
def label_at(periods, when):
    """Installation en place à `when` ; periods = [{"t": iso, "label": texte}] triées."""
    cur = ""
    for p in periods:
        if datetime.fromisoformat(p["t"]) <= when:
            cur = p["label"]
    return cur


def charts_by_label(metas, periods):
    """{fréquence: {installation: {n, sn, pixels, debut, fin}}} ; une carte à cheval sur un changement est écartée."""
    raw = {}
    for m in metas:
        try:
            end = datetime.fromisoformat(m["utc_reception_fin"])
            lines = int(m.get("lines") or 0)
            khz = round(float(m["carrier_khz"]), 1)
        except (KeyError, TypeError, ValueError):
            continue
        lab = label_at(periods, end)
        if lines < 200 or not lab or lab != label_at(periods, end - timedelta(minutes=lines / 120.0)):
            continue
        g = raw.setdefault(khz, {}).setdefault(lab, {"sn": [], "pixels": [], "t": []})
        g["t"].append(end)
        for key, name in (("snr_proxy_db", "sn"), ("pixels_fiables_pct", "pixels")):
            v = m.get(key)
            if isinstance(v, (int, float)) and math.isfinite(v):
                g[name].append(float(v))
    return {k: {lab: {"n": len(g["t"]), "sn": median(g["sn"]) if g["sn"] else None,
                      "pixels": median(g["pixels"]) if g["pixels"] else None, "debut": min(g["t"]), "fin": max(g["t"])}
                for lab, g in v.items()} for k, v in raw.items()}


def log_by_label(rows):
    """Suivi continu : médianes par fréquence, étape (porteuse / image) et préampli, pour chaque installation."""
    raw = {}
    for r in rows:
        try:
            if r["nr"] == "1" or r["att"] == "1" or not r["installation"] or not r["s_raw"] \
                    or int(r["gain_rf"]) < 200:  # gain RF réduit : le S-mètre monte tout seul
                continue
            key = (float(r["khz"]), r["etape"], int(r["preampli"]))
            g = raw.setdefault(key, {}).setdefault(r["installation"], {"s": [], "sn": []})
            g["s"].append(raw_to_dbm(float(r["s_raw"])))
            if r["sn_bande_db"] and r["etape"] != "silence":  # 2.49.1 — station muette : pas de S/N, seulement un bruit de fond
                g["sn"].append(float(r["sn_bande_db"]))
        except (KeyError, TypeError, ValueError):
            continue
    return {k: {lab: {"n": len(g["s"]), "s": median(g["s"]), "sn": median(g["sn"]) if g["sn"] else None}
                for lab, g in v.items() if len(g["s"]) >= 6} for k, v in raw.items()}


# --------------------------------------------------------------------------------------------- coupures
class CutWatch:
    """2.39.3 — antenne coupée par moments (soudure, fiche, coax) : le S-mètre tombe à zéro absolu, bruit compris.

    Un fading laisse le bruit de bande ; une coupure l'emporte. Jugé seulement si la même fréquence, au même préampli, donnait
    au moins S4 dans le quart d'heure : sur une bande calme, S0 est normal. Mis au point sur les journaux du 25/12 de F4NMK :
    câbles manipulés pendant la carte de 14:25, trois coupures prises pour du fading par la relève automatique."""

    ZERO, ALIVE, FLOOR, MEMORY_S = 3, 30, 50, 900.0

    def __init__(self, confirm=2, history=8):
        self.confirm, self.need = confirm, history
        self.hist, self.first, self.n, self.back, self.cut = {}, None, 0, 0, None

    def feed(self, t, khz, preamp, raw):
        """(« début » | « fin », instant du début, durée en s) ou None ; t en secondes."""
        key = (round(float(khz)), int(preamp))
        if self.cut is not None:
            self.back = self.back + 1 if raw >= self.ALIVE else 0
            if self.back >= self.confirm:
                start, self.cut, self.first, self.n, self.back = self.cut, None, None, 0, 0
                return "fin", start, t - start
            return None
        if raw > self.ZERO:
            h = self.hist.setdefault(key, [])
            h.append((t, raw))
            del h[:-150]
            self.first, self.n = None, 0
            return None
        if self.first is None:
            h = [v for at, v in self.hist.get(key, ()) if t - at <= self.MEMORY_S]
            if len(h) < self.need or sorted(h)[len(h) // 10] < self.FLOOR:
                return None
            self.first = t
        self.n += 1
        if self.n >= self.confirm:
            self.cut = self.first
            return "début", self.first, t - self.first
        return None


def cuts_in_log(rows):
    """Coupures retrouvées dans le suivi continu (une ligne toutes les 20 s : durées à 20 s près)."""
    w, out, last = CutWatch(confirm=1, history=5), [], None
    for r in rows:
        try:
            t = datetime.fromisoformat(r["utc"]).timestamp()
            if r["att"] == "1" or int(r["gain_rf"]) < 200:
                continue
            ev = w.feed(t, float(r["khz"]), int(r["preampli"]), int(r["s_raw"]))
        except (KeyError, TypeError, ValueError):
            continue
        if last is not None and t - last > 120 and w.cut is not None:  # station arrêtée pendant la coupure
            w.cut = w.first = None
            w.n = 0
        last = t
        if ev and ev[0] == "fin":
            out.append({"debut": datetime.fromtimestamp(ev[1], timezone.utc), "duree_s": max(20.0, ev[2])})
    return out


# --------------------------------------------------------------------------------------------- texte
def measure_text(m):
    """Toutes les valeurs d'une mesure, à lire ou à envoyer."""
    s = summary([m])
    c = m.get("conditions", {})
    L = [f"{m['t'][:16].replace('T', ' ')} UTC — {m['label']}",
         f"{m.get('poste', '')} · P.AMP {c.get('preampli')} · ATT {'marche' if c.get('attenuateur') else 'arrêt'} · gain RF "
         f"{c.get('gain_rf')} · {c.get('mode')} {c.get('filtre')} · version {m.get('version')}", "",
         f"{'type':<8} {'zone':<9} {'station':<8} {'kHz':>8}  {'tour 1':>7} {'tour 2':>7}  valeurs brutes du S-mètre"]
    by = {}
    for x in m["releves"]:
        by.setdefault((x["type"], x["zone"], x["id"], x["khz"]), {})[x["tour"]] = x
    for (kind, zone, sid, khz), t in sorted(by.items(), key=lambda kv: (kv[0][0], kv[0][3])):
        v = [s_text(raw_to_dbm(median(t[n]["raw"]), m.get("s9", 120))) if n in t and t[n]["raw"] else "—" for n in (1, 2)]
        extra = "  ".join(f"S/N audio {t[n]['sn_audio_db']:+.0f}, pic {t[n].get('pic_db', 0):+.0f} dB à {t[n].get('pic_hz', 0):.0f} Hz"
                          for n in (1, 2) if n in t and "sn_audio_db" in t[n])
        L.append(f"{kind:<8} {zone:<9} {sid or '—':<8} {khz:>8.1f}  {v[0]:>7} {v[1]:>7}  "
                 + " | ".join(" ".join(map(str, t[n]["raw"])) for n in (1, 2) if n in t) + (f"  [{extra}]" if extra else ""))
    L += ["", f"Écart habituel entre les deux tours : {s['dispersion']:.1f} dB"]
    v = vdsl_check([m])
    if v:
        L += [f"{v['titre']} : " + " ; ".join(f"{x['khz'] / 1000:.3f} MHz {x['ecart']:+.0f} dB" for x in v["marches"])]
    return "\n".join(L)

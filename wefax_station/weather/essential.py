"""L'essentiel du bulletin, lu d'un coup d'œil (2.51.0).

F4NMK, 29/12/2026 : « bulletins météo générés : trop bavard, l'information essentielle n'est pas facile à lire ». Un rapport
du 19/12 faisait 73 lignes, avec trois échelles de risque et deux indices de fiabilité qui répétaient la même chose.

Ce module ne calcule aucune prévision nouvelle : il choisit dans ce que la station sait déjà (bulletins reçus et interprétés,
situation à 3-6 h, frise 0-12 h, prévision locale à terre) et répond, dans cet ordre, en dix lignes au plus :
    un seul niveau, pour les 24 heures à venir ; à terre ; en mer ; le moment le plus fort ; les jours suivants ;
    les avis ; une seule confiance, avec sa raison.
Une réponse absente n'est pas remplacée : la ligne manque, ou dit qu'aucune prévision n'est reçue. Le reste du bulletin
suit sous « DÉTAIL ». Heures : heure de Paris, comme dans le reste du bulletin en clair.
"""

from __future__ import annotations

import re
from datetime import timedelta

from wefax_station.weather.adrasec import reference_items
from wefax_station.weather.marine_wording import readable, shorten
from wefax_station.weather.plain_language import _ORDER, BEAUFORT, JOURS, LEVELS, dir_words, level_of, to_paris, worst_level

TITLE = "L'ESSENTIEL"
DETAIL = "DÉTAIL"
HOURS = 24
SEA_ADVICE = {2: "petites embarcations : se renseigner avant de sortir",
              3: "sorties déconseillées aux petites unités, vérifier les amarrages",
              4: "rester au port ou à terre, suivre les consignes des autorités"}
CONF = {"A": "élevée", "B": "bonne", "C": "moyenne", "D": "faible"}


def _alert(text):
    """Avis en une phrase ; trop abîmé par la réception, il est annoncé sans en montrer les débris."""
    t = re.sub(r" ?\([^()]*\)", "", readable(text))  # « (grand frais, autour de 30 nœuds) » : dans le texte complet
    return shorten(t, 250) if t.count("[…]") < 2 else "avis reçu mais abîmé : le lire dans l'onglet Réceptions"


def _num(x):
    return f"{x:.1f}".rstrip("0").rstrip(".").replace(".", ",")


def _span(lo, hi):
    return f"{lo}" if lo == hi else f"{lo} à {hi}"


def _when(dt, now):
    """« aujourd'hui 21 h », « demain 9 h », « jeudi 15 h »."""
    a, b = to_paris(dt), to_paris(now)
    days = (a.date() - b.date()).days
    return ("aujourd'hui" if days == 0 else "demain" if days == 1 else JOURS[a.weekday()]) + f" {a.hour} h"


def _steps(items, t0, t1):
    return [(dt, s, it) for it in items for dt, s in it.get("steps", ()) if t0 <= dt < t1]


def _step_level(s):
    return level_of(s["bft_max"], s["sea_m"], s.get("gust_max"))


def _step_words(s, kmh=False):
    d = dir_words(s["dir"]) if s.get("dir") else ""
    w = f"{d} force {_span(s.get('bft_min', s['bft_max']), s['bft_max'])}".strip()
    if s.get("gust_max"):
        w += f", rafales {s['gust_max']}"
    if kmh:  # pour qui ne lit pas les Beaufort
        b = BEAUFORT[min(12, s.get("gust_max") or s["bft_max"])]
        w += f" ({b[2]} km/h et plus)" if b[0] == 12 else f" ({b[2]} à {b[3]} km/h)"
    return w + f", mer {_num(s['sea_m'])} m"


def _sea_line(outlook, ref, now):
    """12 h en mer près de la côte : la frise calculée à la position, sinon les prévisions reçues autour."""
    cells = [c["cell"] for c in (outlook or {}).get("cells", ()) if c.get("cell")]
    if cells:
        from wefax_station.weather.outlook import angle_diff, dir_words as deg_words

        lo, hi = min(c["bft_lo"] for c in cells), max(c["bft_hi"] for c in cells)
        degs = [c["deg"] for c in cells if c.get("deg") is not None]
        d = deg_words(degs[0]) if degs else ""
        if degs and abs(angle_diff(degs[0], degs[-1])) >= 45:
            d += f" puis {deg_words(degs[-1])}"
        w = f"{d} force {_span(lo, hi)}".strip()
        gust = max((c.get("gust") or 0 for c in cells), default=0)
        if gust > hi:
            w += f", rafales {gust}"
        seas = [c["sea"] for c in cells if c.get("sea") is not None]
        if seas:
            w += f", mer {_num(round(max(seas) * 2) / 2)} m"
        wx = list(dict.fromkeys(x for c in cells for x in c.get("wx") or ()))
        return w + (", " + ", ".join(wx[:2]) if wx else "")
    st = _steps(ref, now - timedelta(hours=3), now + timedelta(hours=12))
    if not st:
        return ""
    return _step_words(max(st, key=lambda x: (_ORDER.index(_step_level(x[1])), x[1]["bft_max"], x[1]["sea_m"]))[1])


def _land_line(fc):
    if not fc or not fc.get("available"):
        return ""
    from wefax_station.weather import local_forecast as lf

    now = fc["now"]
    wins = [(a, b, fc["p"][key]) for a, b, key, _h in lf.WINDOW_WORDS]
    a, b, p = max(wins, key=lambda x: x[2])
    if p < 0.3:
        rain = f"temps sec probable (pluie {lf._pct(p)})"
    else:
        t0, t1 = to_paris(now + timedelta(hours=a)), to_paris(now + timedelta(hours=b))
        rain = f"{lf.rain_words(p)} ({lf._pct(p)}) entre {t0.hour} h et {t1.hour} h"
    winds = [fc["wind"][h] for h in lf.HOURS]
    w = max(winds, key=lambda x: x["bft"])
    d = lf.dir_words(w["deg"]) if w.get("deg") is not None else ""
    temps = [fc["temp"][h]["c"] for h in lf.HOURS]
    lo, hi = round(min(temps)), round(max(temps))
    return f"{rain} ; vent {d} force {w['bft']}".replace("  ", " ") + f" ; {_span(lo, hi)} °C" + (
        "" if fc.get("known") else " (climat de la saison : aucune mesure sur place)")


def _day_levels(items, now):
    today = to_paris(now).date()
    days = {}
    for dt, s, _it in _steps(items, now, now + timedelta(days=6)):
        d = to_paris(dt).date()
        if d > today:
            days[d] = worst_level([days.get(d, "VERT"), _step_level(s)])
    return sorted(days.items())


def build(now, it=None, nowcast=None, outlook=None, fc=None, vigilance=None, zone=""):
    """L'essentiel, sous forme de champs prêts à écrire. Toute entrée peut manquer (None)."""
    e = {"zone": zone, "level": None, "why": "", "land": "", "sea": "", "peak": "", "days": [], "offshore": "",
         "alerts": [], "conf": "", "vigilance": "", "advice": ""}
    if vigilance and vigilance.get("couleur"):
        e["vigilance"] = str(vigilance["couleur"]).upper() + (f" {vigilance['phenomenes']}" if vigilance.get("phenomenes") else "") + (
            f", jusqu'au {vigilance['fin_txt']}" if vigilance.get("fin_txt") else "")
    ref, off = reference_items(it)
    t1 = now + timedelta(hours=HOURS)
    near24 = _steps(ref, now - timedelta(hours=3), t1)
    # un seul niveau : le plus sévère de ce que la station sait des 24 h à venir, et ce qui le cause
    marks = [(_ORDER.index(_step_level(s)) + 1, "mer") for _dt, s, _i in near24]
    marks += [(_ORDER.index(x["level"]) + 1, "mer") for x in ref if "area" in x]
    if (nowcast or {}).get("level"):
        marks.append((_ORDER.index(nowcast["level"]) + 1, "mer"))
    e["land"] = _land_line(fc)
    if e["land"] and fc.get("known"):  # sans aucune mesure, ce n'est que le climat du lieu : pas de niveau
        marks.append((int(fc.get("level") or 1), "terre"))
    e["sea"] = _sea_line(outlook, ref, now)
    if marks:
        e["level"] = max(m[0] for m in marks)
        by_sea = any(m == (e["level"], "mer") for m in marks)
        e["advice"] = SEA_ADVICE.get(e["level"], "") if by_sea else ""
        e["why"] = "" if e["level"] == 1 else ("en mer" if by_sea else "à terre")
        if e["level"] > 1 and by_sea and any(m == (e["level"], "terre") for m in marks):
            e["why"] = "en mer et à terre"
        if not any(m[1] == "mer" for m in marks):
            e["why"] = "à terre, mer inconnue"
    ahead = _steps(ref, now, now + timedelta(days=6))
    if ahead:
        dt, s, i = max(ahead, key=lambda x: (_ORDER.index(_step_level(x[1])), max(x[1]["bft_max"], (x[1].get("gust_max") or 0) - 1),
                                             x[1]["sea_m"], -x[0].timestamp()))
        if _step_level(s) != "VERT":
            e["peak"] = f"{_when(dt, now)}, {_step_words(s, kmh=True)} ({i['where']})"
    e["days"] = _day_levels(ref, now)[:4]
    lv_off = [(_step_level(s), dt, i) for dt, s, i in _steps(off, now, now + timedelta(hours=48))]
    if lv_off:
        w = worst_level([x[0] for x in lv_off])
        here = worst_level([_step_level(s) for _dt, s, _i in _steps(ref, now, now + timedelta(hours=48))] or ["VERT"])
        if _ORDER.index(w) > max(1, _ORDER.index(here)):
            hit = [x for x in lv_off if x[0] == w]
            places = list(dict.fromkeys(x[2]["where"] for x in hit))
            e["offshore"] = f"{LEVELS[w][0]} {', '.join(places[:2])}, {_when(min(x[1] for x in hit), now)}"
    alerts = [str(g) for g in (nowcast or {}).get("gales", ())]
    alerts += [x for x in fc["alerts"] if not x.startswith("Le bulletin officiel annonce force")] if e["land"] and fc.get("known") else []
    e["alerts"] = list(dict.fromkeys(_alert(a) for a in alerts))[:3]
    # une seule confiance : celle de la prévision en mer si elle existe, sinon celle de la prévision à terre
    rel = (nowcast or {}).get("reliability") or {}
    if rel.get("sources"):
        age = (outlook or {}).get("age_h")
        bits = [f"prévision reçue il y a {max(1, round(age))} h"] if age is not None else []
        if len(rel["sources"]) == 1:
            bits.append("une seule source")
        e["conf"] = CONF.get(rel.get("grade"), "faible") + (f" ({', '.join(bits)})" if bits else "")
    elif e["land"]:
        s = float(fc.get("score") or 0)
        e["conf"] = ("bonne" if s >= 75 else "moyenne" if s >= 55 else "faible") + " (calcul local seul, aucun bulletin en mer)"
    return e


def lines(e):
    """Texte (dix lignes environ), lisible aussi à voix haute ou par une liaison lente."""
    L = [TITLE + (f" — {e['zone']}" if e.get("zone") else "") + " (heure de Paris)"]
    if e.get("vigilance"):
        L.append(f"Vigilance officielle : {e['vigilance']}")
    if e["level"] is None:
        L.append("Aucune prévision reçue pour votre secteur : cela ne veut pas dire que le temps sera calme.")
        L += ["⚠ " + a[:1].upper() + a[1:] for a in e["alerts"]]
        return L + ([f"À terre, 12 h : {e['land']}"] if e["land"] else [])
    icon, title, _adv = LEVELS[_ORDER[e["level"] - 1]]
    L.append(f"{icon} {title.upper()}" + (f" {e['why']}" if e["why"] else "")
             + (" — 12 heures à venir" if e["why"].startswith("à terre, mer") else " — 24 heures à venir"))
    if e["advice"]:
        L.append(f"Conseil : {e['advice']}")
    L += ["⚠ " + a[:1].upper() + a[1:] for a in e["alerts"]]
    if e["land"]:
        L.append(f"À terre, 12 h : {e['land']}")
    L.append(f"En mer, 12 h : {e['sea'] or 'aucune prévision reçue'}")
    if e["peak"]:
        L.append(f"Le plus fort : {e['peak']}")
    if e["offshore"]:
        L.append(f"Au large : {e['offshore']}")
    if e["days"]:
        L.append("Jours suivants : " + " · ".join(f"{JOURS[d.weekday()][:3]}. {d.day} {LEVELS[v][0].split()[0]}" for d, v in e["days"]))
    if e["conf"]:
        L.append(f"Confiance : {e['conf']}")
    return L


def collect(arb, app, dossier=None, it=None, now=None):
    """Rassemble les calculs de la station et écrit l'essentiel. Une source en panne est ignorée : le bulletin sort."""
    def tried(f):
        try:
            return f()
        except Exception:
            return None

    if arb is not None and hasattr(arb, "position_known") and tried(arb.position_known) is False:
        from wefax_station.weather.position import UNSET_TEXT

        return [TITLE, UNSET_TEXT]
    nc = tried(lambda: arb.compute_nowcast(dossier)) if arb is not None else None
    ol = tried(lambda: arb.compute_outlook(dossier=dossier)) if arb is not None else None
    fc = tried(lambda: app.local_forecast(dossier=dossier, ask=False)) if hasattr(app, "local_forecast") else None
    vig = tried(app.operator_vigilance) if hasattr(app, "operator_vigilance") else None
    zone = tried(arb.zone_label) if arb is not None else ""
    now = now or (nc or {}).get("now") or (fc or {}).get("now")
    if now is None:
        from datetime import datetime, timezone

        now = datetime.now(timezone.utc)
    return lines(build(now, it, nc, ol, fc, vig, zone or ""))

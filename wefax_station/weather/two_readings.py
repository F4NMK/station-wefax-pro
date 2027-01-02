"""Bulletin RTTY lu deux fois : décodage direct et seconde lecture, réunis (2.55.0).

La seconde lecture (rtty/second_reading.py) corrige beaucoup de signes, mais elle n'était montrée qu'à part : la traduction et la
synthèse partaient du décodage direct. Comparées sur 75 bulletins reçus par F4NMK du 23/12/2026 au 02/01/2027, les deux lectures
donnent la même échéance 631 fois sur 632 ; 51 ne sont lisibles que dans la seconde, 17 que dans la directe.

Règle : une échéance lue par l'une des deux est gardée ; si elles se contredisent, aucune des deux ne l'est.
"""

# SPDX-FileCopyrightText: 2026 F4NMK
# SPDX-License-Identifier: EUPL-1.2

from __future__ import annotations

import re

from wefax_station.weather.rtty_repair import LOST, POINT, STEP, UNREADABLE, repair_bulletin

TWO = "deux lectures différentes : "
MIN_STEPS = 5  # en dessous, ce n'est pas un tableau de prévisions : le texte est laissé tel quel


def _slot(step):
    return int(step["date"]), int(step["hour"])


def _values(step):
    return tuple(step.get(k) for k in ("dir", "bft_min", "bft_max", "gust_min", "gust_max", "sea_m"))


def merge_points(direct, second):
    """Points de prévision des deux lectures réunis (format de rtty_parse.parse_point_forecasts)."""
    out = [dict(p, steps=list(p["steps"])) for p in direct]
    by_name = {p["point"]: p for p in out}
    for q in second:
        p = by_name.get(q["point"])
        if p is None:
            out.append(dict(q, steps=list(q["steps"])))
            continue
        mine = {_slot(s): s for s in p["steps"]}
        for s in q["steps"]:
            k = _slot(s)
            if k not in mine:
                mine[k] = s
            elif _values(mine[k]) != _values(s):
                mine[k] = None
        # ordre des échéances : celui de la diffusion, y compris au passage d'un mois à l'autre
        days = sorted({k[0] for k in mine})
        late = {d for d in days if days[-1] - days[0] > 20 and d < 15}
        p["steps"] = [s for k, s in sorted(mine.items(), key=lambda t: (t[0][0] in late, t[0])) if s is not None]
        if p.get("water_c") is None:
            p["water_c"] = q.get("water_c")
    return [p for p in out if p["steps"]]


def _blocks(text):
    """[(en-tête de point ou None, [lignes])] d'un texte réparé."""
    out = [(None, [])]
    for ln in text.split("\n"):
        if POINT.match(ln) or ln.startswith(UNREADABLE):
            out.append((ln, []))
        elif ln.startswith(("ZCZC", "NNNN")):
            out.append((None, [ln]))
        else:
            out[-1][1].append(ln)
    return out


def _step_slot(ln):
    m = STEP.match(ln)
    return (int(m.group(2)), int(m.group(3))) if m else None


def _core(ln):
    return re.sub(r"\s+", " ", ln.split("Z:", 1)[-1].replace("//", "")).strip()


def text_to_translate(direct, second=None):
    """Texte à traduire : tableau réparé, échéances des deux lectures, lignes perdues gardées à leur place (repère LOST)."""
    fixed, rep = repair_bulletin(direct, keep_lost=True)
    if rep["step_lines"] < MIN_STEPS:
        return (second or direct).upper() if second else direct
    if not second:
        return fixed
    again, rep2 = repair_bulletin(second.upper(), keep_lost=True)
    if rep2["step_lines"] < MIN_STEPS:
        return fixed
    known = {}
    for head, lines in _blocks(fixed):
        if head and not head.startswith(UNREADABLE):
            known[head.split("(")[0].strip()] = {_step_slot(x): x for x in lines if _step_slot(x)}
    out = []
    for head, lines in _blocks(again):
        if head:
            out.append(head)
        other = dict(known.pop(head.split("(")[0].strip(), {})) if head and not head.startswith(UNREADABLE) else {}
        block = []
        for ln in lines:
            k = _step_slot(ln)
            twin = other.pop(k, None) if k else None
            if twin is not None and _core(twin) != _core(ln):
                ln = LOST + TWO + _core(twin) + " / " + _core(ln)
            block.append(ln)
        for k in sorted(other):  # lisible seulement en direct : mise à sa place, celle d'une ligne perdue si possible
            at = next((i for i, x in enumerate(block) if _step_slot(x) and _step_slot(x) > k), len(block))
            lost = at - 1 if at and block[at - 1].startswith(LOST) and TWO not in block[at - 1] else None
            if lost is not None:
                block[lost] = other[k]
            else:
                block.insert(at, other[k])
        out += block
    for head, lines in _blocks(fixed):  # point que seule la lecture directe connaît
        if head and head.split("(")[0].strip() in known:
            out += [head] + lines
    return "\n".join(out)

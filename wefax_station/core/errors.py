"""Erreurs avalées : comptées et tracées au lieu d'être perdues (2.30.0).

Audit du 19/12/2026 : 338 « except Exception », dont plus de 200 suivis de « pass ». Ces blocs protègent la
réception (une erreur d'affichage ne doit jamais arrêter une carte), mais rien ne disait qu'une erreur s'était
produite, ni où. Désormais chaque site appelle note_swallowed(site, exc) :

* le compte par site est gardé en mémoire (fenêtre Diagnostics, résumé écrit au journal à la fermeture) ;
* la première occurrence de chaque site, puis une sur 100, est écrite dans le journal technique tournant
  (journaux/station_wefax_pro_rotating.log) avec le type et le message de l'exception.

Aucun comportement ne change : l'exception reste sans effet sur la réception.
"""

import logging
import threading

_COUNTS = {}
_LAST = {}
_LOCK = threading.Lock()
LOG_EVERY = 100


def note_swallowed(site, exc):
    with _LOCK:
        n = _COUNTS.get(site, 0) + 1
        _COUNTS[site] = n
        _LAST[site] = f"{type(exc).__name__}: {exc}"[:200]
    if n == 1 or n % LOG_EVERY == 0:
        try:
            logging.getLogger("StationWEFAXProRotating").warning("Erreur sans effet sur la réception (%s, %d fois) : %s",
                                                               site, n, _LAST[site])
        except Exception:  # le journal lui-même ne doit jamais lever
            return


def counts():
    with _LOCK:
        return dict(_COUNTS)


def summary(top=8):
    """Texte court : total et sites les plus fréquents (fenêtre Diagnostics, journal à la fermeture)."""
    c = counts()
    if not c:
        return "Erreurs avalées : aucune depuis le démarrage."
    total = sum(c.values())
    worst = sorted(c.items(), key=lambda kv: -kv[1])[:top]
    return (f"Erreurs avalées sans effet sur la réception : {total} en {len(c)} endroit(s) — "
            + " ; ".join(f"{site} ×{n} ({_LAST.get(site, '')[:60]})" for site, n in worst))


def reset():
    with _LOCK:
        _COUNTS.clear()
        _LAST.clear()

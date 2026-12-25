"""Prévision locale par l'IA embarquée : lien entre l'application et weather/local_forecast.py (2.38.0).

Commun à toute interface : réunit les données reçues (SYNOP / SHIP des bulletins RTTY, GRIB Winlink, station météo,
frise officielle), garde les réponses de l'opérateur, calcule, contrôle les prévisions passées. Rien n'est émis et
rien n'est téléchargé. Un verrou protège la mémoire : le calcul périodique tourne hors du fil de l'interface."""

import threading
from datetime import datetime, timezone
from pathlib import Path

from wefax_station.core.errors import note_swallowed
from wefax_station.weather import local_forecast as lf

# réponse -> champ du formulaire « Observations locales » (une seule saisie pour tout le logiciel)
_DIR = {0: "Nord", 45: "Nord-Est", 90: "Est", 135: "Sud-Est", 180: "Sud", 225: "Sud-Ouest", 270: "Ouest", 315: "Nord-Ouest"}


class LocalAiMixin:
    def _local_ai_lock(self):
        return self.__dict__.setdefault("_local_ai_mutex", threading.RLock())

    def local_memory(self, tag=None):
        """Mémoire du lieu, une par opérateur (profil/ia_meteo.json). `tag` évite de lire l'indicatif hors interface."""
        with self._local_ai_lock():
            ws = getattr(self, "portable_ws", None)
            if tag is None:
                try:
                    tag = ws.operator_tag() if ws is not None else ""
                except Exception as exc:
                    note_swallowed("app.local_ai:operateur", exc)
                    tag = self.__dict__.get("_local_ai_tag", "")
            mem = self.__dict__.get("_local_ai_memory")
            if mem is None or tag != self.__dict__.get("_local_ai_tag"):
                path = Path(ws.profile_dir(tag)) / "ia_meteo.json" if ws is not None and tag else None
                mem = self.__dict__["_local_ai_memory"] = lf.LocalMemory(path)
                self.__dict__["_local_ai_tag"] = tag
            return mem

    def local_forecast(self, now=None, dossier=None, zone=None, outlook=None, learn=False, ask=True, tag=None):
        """Prévision locale maintenant. learn=True (tâche périodique) : contrôle les prévisions passées, garde celle-ci."""
        now = now or datetime.now(timezone.utc)
        arb = getattr(self, "hybrid_arbiter", None)
        if arb is None:
            return {"available": False, "now": now, "why": "station en cours de démarrage"}
        zone = zone if zone is not None else arb._qth_zone()
        if not arb.position_known(zone):
            from wefax_station.weather.position import UNSET_TEXT

            return {"available": False, "now": now, "why": UNSET_TEXT, "no_position": True}
        qth = (float(zone[0][0]), float(zone[0][1]))
        dossier = dossier if dossier is not None else arb.build_dossier()
        rows = None
        try:
            rows = self.winlink_grib_rows(qth, 150, now=now)[0]
        except Exception as exc:
            note_swallowed("app.local_ai:grib", exc)
        station = tend = None
        try:
            ws = self.weather_station()
            last = ws.latest(now.timestamp())
            if last is not None:
                station = (datetime.fromtimestamp(last[0], timezone.utc), last[1])
                tend = ws.tendency_3h(now.timestamp())
        except Exception as exc:
            note_swallowed("app.local_ai:station", exc)
        with self._local_ai_lock():
            mem = self.local_memory(tag)
            mem.set_place(*qth)
            inputs, sources = lf.gather(now, qth, mem.current(now), station, tend, dossier.get("observations", ()), rows)
            checked = mem.verify(now, inputs, sources) if learn else 0
            fc = lf.build_forecast(now, qth, inputs, sources, mem, outlook or getattr(arb, "last_outlook", None),
                                   mem.d.get("altitude_m"), ask=ask)
            if learn and fc["available"] and (mem.record(now, fc) or checked):
                mem.save()
        self.last_local_forecast = fc
        return fc

    # ------------------------------------------------------------------ réponses de l'opérateur
    def local_answer(self, key, value, now=None):
        """Enregistre une réponse (ValueError si elle n'est pas plausible) et la reporte dans « Observations locales »."""
        now = now or datetime.now(timezone.utc)
        with self._local_ai_lock():
            mem = self.local_memory()
            mem.add_answer(key, value, now)
            mem.save()
        form = {}
        if key == "pression":
            form["Pression hPa"] = f"{float(value):.0f}"
        elif key == "temperature":
            form["Température °C"] = f"{float(value):.0f}"
        elif key == "humidite":
            form["Humidité %"] = f"{float(value):.0f}"
        elif key == "vent":
            b, d = value
            form["Force du vent"] = f"Force {int(b)}"
            form["Vent"] = "Calme" if int(b) == 0 else _DIR.get(int(d) % 360, "Variable") if d is not None else "Variable"
        elif key == "tendance":
            from wefax_station.weather.nowcast import OPERATOR_TENDENCY, OPERATOR_TENDENCY_VALUES

            form["Tendance 3 h"] = min(OPERATOR_TENDENCY_VALUES[1:], key=lambda t: abs(OPERATOR_TENDENCY[t.lower()] - float(value)))
        note = getattr(self, "note_operator_observation", None)  # formulaire gardé par l'interface Qt (qt/view.py)
        if form and note is not None:
            form["Date UTC"] = now.strftime("%Y-%m-%d %H:%M UTC")
            note(form)

    def local_forget(self, key, now=None):
        with self._local_ai_lock():
            mem = self.local_memory()
            mem.drop_answer(key, now or datetime.now(timezone.utc))
            mem.save()

    def local_set_altitude(self, metres):
        with self._local_ai_lock():
            mem = self.local_memory()
            mem.d["altitude_m"] = None if metres is None else max(-10.0, min(4000.0, float(metres)))
            mem.save()

    def local_forecast_block(self, dossier=None):
        """Lignes du bulletin ; jamais d'exception : un bulletin doit toujours sortir."""
        try:
            fc = self.local_forecast(dossier=dossier, ask=False)
            if fc.get("no_position"):
                return []
            return lf.forecast_lines(fc, self.local_memory())
        except Exception as exc:
            return [f"(prévision locale non calculée : {exc!r})"]

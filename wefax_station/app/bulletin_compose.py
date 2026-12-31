"""Bulletin météo de l'opérateur, sans interface (2.17.0) : commun aux versions Tkinter et Qt.

* réceptions archivées des dernières heures (cartes WEFAX, bulletins RTTY / NAVTEX) lues dans l'index ;
* texte d'un bulletin reçu ;
* bulletin compilé (ce qu'il faut retenir, situation 3-6 h, cartes, bulletins texte, observations de
  l'opérateur, qualité de réception) ; statistiques par station ;
* enregistrement du bulletin dans « mes_bulletins » du jour.

Les faits (ce qui a été reçu) et les hypothèses (calculs, projections) restent séparés.
"""

import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

from wefax_station.core.bulletin_text import build_bulletin
from wefax_station.weather.essential import DETAIL, collect as essential_lines
from wefax_station.weather.plain_language import clean_raw
from wefax_station.weather.rtty_parse import gale_warnings_near, parse_point_forecasts

# champs du formulaire « Observations locales » repris dans la partie C du bulletin
OBSERVATION_FIELDS = (
    "Date UTC", "Pression hPa", "Tendance 3 h", "Température °C", "Humidité %", "Vent", "Force du vent", "Mer", "Ciel",
)


def parse_dt(s):
    try:
        dt = datetime.fromisoformat(str(s).replace("Z", "+00:00"))
        return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
    except ValueError:
        return None


class BulletinComposeMixin:
    # ------------------------------------------------------------- vigilance recopiée par l'opérateur (2.31.0)
    VIGILANCE_DEFAULT_H = 24

    def _vigilance_path(self):
        return Path(getattr(self, "base_root_dir", ".") or ".") / "configuration" / "vigilance_operateur.json"

    def vigilance_record(self):
        """Vigilance enregistrée (même expirée), ou {}."""
        v = self.__dict__.get("_vigilance")
        if v is None:
            try:
                v = json.loads(self._vigilance_path().read_text(encoding="utf-8"))
            except (OSError, ValueError):
                v = {}
            self.__dict__["_vigilance"] = v
        return dict(v)

    def set_operator_vigilance(self, couleur, phenomenes="", source="", fin_utc=None, now=None):
        """Enregistre la vigilance (fin de validité obligatoire, 24 h par défaut). Renvoie l'enregistrement."""
        from wefax_station.storage.atomic import atomic_json

        now = now or datetime.now(timezone.utc)
        if not couleur or str(couleur).startswith("Non"):
            return self.clear_operator_vigilance()
        fin = fin_utc or (now + timedelta(hours=self.VIGILANCE_DEFAULT_H))
        if fin.tzinfo is None:
            fin = fin.replace(tzinfo=timezone.utc)
        if fin <= now:
            raise ValueError("la fin de validité est déjà passée")
        rec = {"couleur": str(couleur), "phenomenes": str(phenomenes or "").strip(), "source": str(source or "").strip(),
               "saisie_utc": now.isoformat(timespec="minutes"), "fin_utc": fin.isoformat(timespec="minutes")}
        atomic_json(self._vigilance_path(), rec)
        self.__dict__["_vigilance"] = rec
        self.__dict__.pop("_vigilance_expiry_logged", None)
        self.log_event(f"⚠️ Vigilance recopiée : {rec['couleur'].upper()} {rec['phenomenes']} — reprise dans les "
                       f"bulletins jusqu'au {self._paris_txt(fin)} (heure de Paris).")
        return rec

    def clear_operator_vigilance(self):
        try:
            self._vigilance_path().unlink()
        except OSError:
            pass
        had = bool(self.__dict__.get("_vigilance"))
        self.__dict__["_vigilance"] = {}
        if had:
            self.log_event("⚠️ Vigilance recopiée effacée : plus reprise dans les bulletins.")
        return {}

    @staticmethod
    def _paris_txt(dt):
        from wefax_station.weather.plain_language import to_paris

        return f"{to_paris(dt):%d/%m à %Hh%M}"

    def operator_vigilance(self, now=None):
        """Vigilance en cours de validité, ou {} (expirée : plus reprise dans les bulletins, journal une fois)."""
        v = self.vigilance_record()
        if not v.get("couleur") or str(v.get("couleur")).startswith("Non"):
            return {}
        now = now or datetime.now(timezone.utc)
        fin = parse_dt(v.get("fin_utc")) if v.get("fin_utc") else None
        if fin is None:  # saisie sans fin (avant la 2.31.0) : 24 h après la saisie
            t0 = parse_dt(v.get("saisie_utc") or "") or now
            fin = t0 + timedelta(hours=self.VIGILANCE_DEFAULT_H)
        if now >= fin:
            if not self.__dict__.get("_vigilance_expiry_logged"):
                self.__dict__["_vigilance_expiry_logged"] = True
                self.log_event(f"⌛ Vigilance recopiée {v['couleur'].upper()} {v.get('phenomenes', '')} expirée le "
                               f"{self._paris_txt(fin)} (heure de Paris) : plus reprise dans les bulletins.")
            return {}
        out = dict(v)
        out["fin_txt"] = self._paris_txt(fin) + " (heure de Paris)"
        return out

    # ------------------------------------------------------------- station météo de l'opérateur (2.29.0)
    WEATHER_STATION_TICK_MS = 60000

    def weather_station(self):
        ws = self.__dict__.get("_weather_station")
        if ws is None:
            from wefax_station.weather.station_meteo import WeatherStation

            base = Path(getattr(self, "base_root_dir", ".") or ".") / "configuration"
            ws = self.__dict__["_weather_station"] = WeatherStation(base / "station_meteo.json")
        return ws

    def _weather_station_loop(self):
        if getattr(self, "closing", False):
            return
        try:
            ws = self.weather_station()
            if ws.due() and not getattr(self, "_weather_station_busy", False):
                import threading

                self._weather_station_busy = True

                def work():
                    r = ws.poll()
                    self.run_on_ui_thread(lambda: self._weather_station_done(r))

                threading.Thread(target=work, daemon=True, name="station-meteo").start()
        except Exception as exc:
            self.log_event(f"Station météo : {exc!r}")
        self.call_later(self.WEATHER_STATION_TICK_MS, self._weather_station_loop)

    def _weather_station_done(self, reading):
        self._weather_station_busy = False
        ws = self.weather_station()
        state = "ok" if reading is not None else ws.last_error
        if state != getattr(self, "_weather_station_state", None):
            self._weather_station_state = state
            if reading is not None:
                self.log_event("🌡 " + ws.summary_line())
            else:
                self.log_event(f"🌡 Station météo illisible ({ws.last_error}) : nouvel essai dans 10 min.")

    def weather_station_test(self, source, fmt, keys=None):
        """Essai immédiat de la source (Réglages) : (réussi, texte)."""
        from wefax_station.weather.station_meteo import WeatherStation

        probe = WeatherStation(None)
        probe.cfg.update(active=True, source=source, format=fmt, keys=keys or {})
        r = probe.poll()
        return (r is not None, probe.summary_line() if r is not None else probe.last_error)

    # ------------------------------------------------------------- réceptions archivées
    def desk_documents(self, hours=24):
        ws = getattr(self, "portable_ws", None)
        if ws is None:
            return []
        idx = ws.operator_dir() / "index_receptions.json"
        try:
            docs = json.loads(idx.read_text(encoding="utf-8")).get("documents", [])
        except (OSError, ValueError):
            docs = []
        now = datetime.now(timezone.utc)
        out = []
        for d in docs:
            start = parse_dt(d.get("start_utc"))
            if start is None or now - start > timedelta(hours=hours):
                continue
            rec = {}
            try:
                rec = json.loads((ws.root_dir / d.get("record_rel_path", "")).read_text(encoding="utf-8"))
            except (OSError, ValueError):
                pass
            files = [ws.root_dir / s["rel_path"] for s in rec.get("sources", []) if s.get("rel_path")]
            files += [ws.root_dir / s["rel_path"] for s in rec.get("derived", []) if s.get("rel_path")]
            q = rec.get("quality", {})
            kind = (
                "Carte WEFAX" if d.get("category") == "cartes"
                else ("NAVTEX" if "NAVTEX" in d.get("station", "") else "Bulletin RTTY")
            )
            out.append(
                {
                    "id": d.get("document_id"), "kind": kind, "start": start, "station": d.get("station", "?"),
                    "freq": d.get("freq_khz"), "status": d.get("status", ""), "rel": q.get("reliability_pct"),
                    "grade": q.get("reliability_grade", ""), "product": q.get("product", ""), "files": files,
                }
            )
        out.sort(key=lambda x: x["start"], reverse=True)
        return out

    @staticmethod
    def doc_text(doc):
        orig = next((f for f in doc["files"] if f.name.endswith("_original.txt")), None)
        if orig is None or not orig.is_file():
            return ""
        text = orig.read_text(encoding="utf-8", errors="ignore")
        return text.split("=" * 78)[-1] if "=" * 78 in text else text

    def doc_info(self, d):
        """Résumé d'une réception pour la liste : produit, ou points de prévision lus dans un bulletin texte."""
        info = d["product"] or ""
        if d["kind"] == "Carte WEFAX" and not info:
            info = self.chart_title_at(d["station"], d["start"])  # 2.34.0 — colonne « Contenu » vide pour les cartes
        if d["kind"] != "Carte WEFAX":
            pts = parse_point_forecasts(self.doc_text(d))
            if pts:
                info = f"{len(pts)} point(s) de prévision : " + ", ".join(p["point"] for p in pts[:4])
        return info

    def chart_title_at(self, station, start):
        """Titre de la carte du programme qui commence à cette heure (± 4 min), ou ""."""
        from wefax_station.core.schedules import programme_of_chart
        from wefax_station.core.stations import WEFAX_STATIONS

        fam = next((s["family"] for s in WEFAX_STATIONS if s["id"] == station), None)
        prog = programme_of_chart(fam, start) if fam else None
        return str(prog[1]) if prog else ""

    @staticmethod
    def default_included(docs):
        """Choix par défaut : les bulletins texte et la dernière carte de chaque station."""
        out, seen = set(), set()
        for d in docs:
            if d["kind"] != "Carte WEFAX":
                out.add(d["id"])
            elif d["station"] not in seen:
                seen.add(d["station"])
                out.add(d["id"])
        return out

    def doc_file_to_open(self, d):
        prefer = ("_carte.png", "_traduction_fr.txt", "_original.txt", "_traitee.png")
        return next((f for p in prefer for f in d["files"] if f.name.endswith(p) and f.is_file()), None)

    # ------------------------------------------------------------- bulletin compilé
    @staticmethod
    def _short_tail(charts, texts, observations):
        """2.51.0 — fin du bulletin court : ce que l'opérateur a observé, ce qui a été reçu, la réserve."""
        obs = [f"{k} {v}" for k, v in (observations or {}).items()
               if k in OBSERVATION_FIELDS and k != "Date UTC" and str(v).strip() and not str(v).lower().startswith("non renseign")]
        L = [""] + (["Observé sur place : " + ", ".join(obs)] if obs else [])
        got = []
        if texts:
            got.append(f"{len(texts)} bulletin(s) texte, le dernier à {max(d['start'] for d in texts):%H:%M} UTC")
        if charts:
            got.append(f"{len(charts)} carte(s), la dernière à {max(d['start'] for d in charts):%H:%M} UTC")
        return L + ["Reçu par radio : " + (" ; ".join(got) if got else "rien de sélectionné"),
                    "Calculé par la station d'après ces réceptions. Pas un avis officiel (Météo-France, CROSS)."]

    def compose_desk_bulletin(self, docs, observations=None, now=None, detail=True):
        """Texte du bulletin à partir des réceptions choisies et des observations de l'opérateur.

        2.51.0 — L'ESSENTIEL d'abord (weather/essential.py). detail=False s'arrête là : c'est ce que montre et envoie la
        fenêtre Bulletin météo tant que « Tout le détail » n'est pas coché."""
        now = now or datetime.now(timezone.utc)
        charts = [d for d in docs if d["kind"] == "Carte WEFAX"]
        texts = [d for d in docs if d["kind"] != "Carte WEFAX"]
        zone = self.zone_var.get() if hasattr(self, "zone_var") else ""
        op = self.operator_callsign_var.get().strip().upper() if hasattr(self, "operator_callsign_var") else ""
        az = self.analysis_zone()
        L = [
            f"BULLETIN MÉTÉO MARINE — {now:%d/%m/%Y %H:%M} UTC" + (f" — {op}" if op else ""),
            f"Zone d'analyse : {az['label']} — {az['source']}",
            "=" * 72,
            "",
        ]
        D = ["", "=" * 72, DETAIL, "", "BULLETINS REÇUS, EN CLAIR", ""]
        arb = getattr(self, "hybrid_arbiter", None)
        combined = "\n".join(clean_raw(self.doc_text(d)) for d in texts)
        dos, it = None, None
        if arb is not None and combined.strip():
            # 2.8.6 — même méthode que le rapport 1 clic : bulletins triés par heure, messages sans prévision
            # écartés, prévision la plus récente pour chaque zone, zones illisibles signalées.
            from wefax_station.weather import dossier as weather_dossier

            dos = weather_dossier.assemble(
                [
                    {
                        "station": d["station"], "freq": d["freq"] or 0.0, "time": d["start"],
                        "product": d.get("product") or d.get("status", ""), "body": self.doc_text(d),
                    }
                    for d in texts
                ]
            )
            plain, it = arb.interpret_text("", dossier=dos)
            D += plain.replace(" EN BREF — ", " SUR TOUTE LA PÉRIODE REÇUE — ").split("\n")
        else:
            D.append("Aucun bulletin texte sélectionné : seules les cartes et vos observations sont disponibles.")
        L += essential_lines(arb, self, dos, it, None)
        if not detail:
            return "\n".join(L + self._short_tail(charts, texts, observations))
        L += D
        if arb is not None and hasattr(arb, "_nowcast_block"):  # 2.10.0 — situation et prévision 3 à 6 h
            L += [""] + arb._nowcast_block(dos)
        if arb is not None and hasattr(arb, "compute_outlook"):  # 2.22.0 — frise 0 → 12 h au point de l'opérateur
            try:
                from wefax_station.weather.outlook import outlook_lines

                L += [""] + outlook_lines(arb.compute_outlook(dossier=dos))
            except Exception as exc:
                L += ["", f"(frise 0-12 h non calculée : {exc!r})"]
        if arb is not None and hasattr(self, "local_forecast_block"):  # 2.38.0 — à terre, par l'IA embarquée
            block = self.local_forecast_block(dos)
            L += ([""] + block) if block else []
        L += ["", "=" * 72, "A. CARTES WEFAX REÇUES"]
        if charts:
            for d in sorted(charts, key=lambda x: x["start"]):
                L.append(
                    f"  • {d['start']:%d/%m %H:%M} UTC — {d['station']} ({(d['freq'] or 0):.1f} kHz) — "
                    f"fiabilité {d['rel'] if d['rel'] is not None else '?'} % — {d['status'].lower()}"
                )
            L.append("    (heure de réception ; l'échéance figure dans le cartouche de chaque carte)")
        else:
            L.append("  Aucune carte sélectionnée.")
        L += ["", "B. BULLETINS TEXTE REÇUS (RTTY DWD / NAVTEX)"]
        if not texts:
            L.append("  Aucun bulletin texte sélectionné.")
        for d in sorted(texts, key=lambda x: x["start"]):
            L.append(
                f"  ▸ {d['start']:%d/%m %H:%M} UTC — {d['station']} ({(d['freq'] or 0):.1f} kHz) — réception "
                f"{'fiable' if (d['rel'] or 0) >= 70 else 'à vérifier'} ({d['rel'] if d['rel'] is not None else '?'} %)"
            )
            # 2.22.1 — position non renseignée : tous les avis sont repris (aucun tri par distance possible)
            near_w, far_n = gale_warnings_near(self.doc_text(d), az.get("sector") or (az["lat"], az["lon"]),
                                               az["radius"] if az.get("set", True) else 40000, translate=True,
                                               now=d["start"])
            for w in near_w:
                L.append(f"    ⚠ {w}")
            if far_n:
                L.append(f"    ({far_n} avis pour des zones hors de votre rayon, non repris)")
        L += ["", "C. OBSERVATIONS, ÉVOLUTION ET COMPLÉMENTS DE L'OPÉRATEUR", ""]
        cards = []
        for p in Path(self.archive_dir).glob("*.json"):
            try:
                c = json.loads(p.read_text(encoding="utf-8"))
                if c.get("annotations"):
                    c["file"] = p.name
                    cards.append(c)
            except (OSError, ValueError):
                pass
        obs = {k: v for k, v in (observations or {}).items() if k in OBSERVATION_FIELDS}
        doc = build_bulletin(cards, zone, obs, now=now).split("\n")
        start = next((i for i, x in enumerate(doc) if x.startswith("1. ")), 0)  # parties 1 à 4, sans l'en-tête
        L += ["  " + x if x else "" for x in doc[start:]]
        L += ["", "D. QUALITÉ DE RÉCEPTION"]
        if arb is not None:
            best = sorted((e for e in arb.prop.entries.values() if e.active), key=lambda e: -e.quality)[:5]
            for e in best:
                L.append(
                    f"  • {e.station} {e.freq_khz:.1f} kHz ({e.mode}) : {e.quality} % — {e.detail} "
                    f"(il y a {int(e.age_s() // 60)} min)"
                )
            if not best:
                L.append("  Aucune mesure récente.")
        if texts:
            L += ["", f"Textes originaux ({len(texts)}) et traductions : dossier « bulletins » du jour."]
        L += [
            "",
            "Faits reçus et hypothèses de l'opérateur sont distingués. Ce bulletin ne remplace pas",
            "les avis officiels (Météo-France, CROSS, NAVTEX).",
        ]
        return "\n".join(L)

    def desk_stats_text(self, docs):
        per = {}
        for d in docs:
            s = per.setdefault(d["station"], {"cartes": 0, "textes": 0, "rel": [], "hours": []})
            s["cartes" if d["kind"] == "Carte WEFAX" else "textes"] += 1
            if d["rel"] is not None:
                s["rel"].append(d["rel"])
            s["hours"].append(d["start"].hour)
        arb = getattr(self, "hybrid_arbiter", None)
        L = [
            "RÉCEPTIONS DES DERNIÈRES 24 H PAR STATION",
            "",
            f"{'Station':<10}{'Cartes':>8}{'Textes':>8}{'Fiab. moy.':>12}  Heures UTC de réception      Dernière mesure",
            "-" * 96,
        ]
        for sid in sorted(per):
            s = per[sid]
            mean = f"{sum(s['rel']) / len(s['rel']):.0f} %" if s["rel"] else "—"
            hours = ",".join(f"{h:02d}" for h in sorted(set(s["hours"])))
            e = arb.prop.get(sid) if arb is not None else None
            last = f"{e.quality} % il y a {int(e.age_s() // 60)} min ({e.source})" if e else "—"
            L.append(f"{sid:<10}{s['cartes']:>8}{s['textes']:>8}{mean:>12}  {hours:<28} {last}")
        if not per:
            L.append("Aucune réception archivée sur 24 h.")
        if arb is not None:
            L += ["", "TABLE DE PROPAGATION (toutes stations mesurées)", ""]
            for e in sorted(arb.prop.entries.values(), key=lambda e: (e.mode, -e.quality)):
                L.append(
                    f"  {e.mode:<7}{e.station:<11}{e.freq_khz:>9.1f} kHz  {e.quality:>3} %  "
                    f"{'émission ✓' if e.active else '          '}  il y a {int(e.age_s() // 60):>4} min  {e.detail}"
                )
        return "\n".join(L)

    # ------------------------------------------------------------- enregistrement
    def bulletin_save_dir(self):
        ws = getattr(self, "portable_ws", None)
        d = ws.reception_day_dir() / "mes_bulletins" if ws is not None else Path(self.archive_dir)
        d.mkdir(parents=True, exist_ok=True)
        return d

    def default_bulletin_name(self):
        op = self.operator_callsign_var.get().strip().upper() if hasattr(self, "operator_callsign_var") else ""
        return f"BULLETIN_METEO{('_' + op) if op else ''}_{datetime.now(timezone.utc):%Y%m%d_%H%M}Z.txt"

    def save_bulletin_file(self, path, text):
        try:
            Path(path).write_text(text.rstrip("\n") + "\n", encoding="utf-8")
            self.log_event(f"📝 Bulletin enregistré : {Path(path).name}")
            return True
        except OSError as exc:
            self.notify_error("Bulletin", str(exc))
            return False

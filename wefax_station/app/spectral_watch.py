"""Veille spectrale (2.8.9) : niveau des autres stations de la bande, lu sur le spectre du poste.

Toutes les 2 min, pendant la réception (carte, bulletin ou attente), un balayage du spectre ±250 kHz est
lu par CI-V dans un fil séparé ; la réception audio n'est jamais interrompue. Les stations connues
visibles dans la fenêtre sont mesurées (écart au bruit) et le résultat :
* s'affiche dans la fenêtre « Fréquences » (colonne « Spectre ») ;
* sert à l'automatisme : un bulletin RTTY dont la station est vue forte sur le spectre il y a moins de
  5 min est pris directement, sans scan préalable ;
* est écrit au journal quand la situation change (station apparue, disparue, renforcée).

2.28.0 — la dernière heure de mesures est enregistrée (configuration/veille_spectrale.json) et relue au
démarrage : « station entendue dans l'heure » survit à un redémarrage ou à une mise à jour.
"""

from wefax_station.core.errors import note_swallowed
import threading
import time

from wefax_station.core.stations import RTTY_WEATHER_STATIONS, WEFAX_STATIONS
from wefax_station.radio import scope

SPECTRAL_PERIOD_MS = 120000
SPECTRAL_FIRST_MS = 60000
SPECTRAL_SPAN_HZ = 250000
SPECTRAL_MAX_FAILS = 3


class SpectralWatchMixin:
    def spectral_enabled(self):
        arb = getattr(self, "hybrid_arbiter", None)
        return bool(arb.plan.get("spectral_watch", True)) if arb is not None else True

    def _spectral_stations(self):
        return [s for s in WEFAX_STATIONS] + [s for s in RTTY_WEATHER_STATIONS if float(s["freq"]) > 1000]

    def _spectral_store_path(self):
        from pathlib import Path

        ws = getattr(self, "portable_ws", None)
        if ws is None:
            return None
        return Path(ws.root_dir) / "configuration" / "veille_spectrale.json"

    def _spectral_load(self, now=None):
        """Relit les mesures de moins d'une heure (2.28.0)."""
        import json

        path = self._spectral_store_path()
        if path is None or not path.is_file():
            return 0
        now = time.time() if now is None else now
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            self.log_event(f"Veille spectrale : mesures enregistrées illisibles ({exc!r}), ignorées.")
            return 0
        hist = self.__dict__.setdefault("spectral_hist", {})
        seen = self.__dict__.setdefault("spectral_seen", {})
        n = 0
        for sid, pts in (data.get("hist") or {}).items():
            keep = [(float(ts), float(c)) for ts, c in pts if 0 <= now - float(ts) <= 3600]
            if keep:
                hist[sid] = sorted(set(hist.get(sid, []) + keep))[-60:]
                n += len(keep)
        for sid, r in (data.get("seen") or {}).items():
            try:
                if 0 <= now - float(r["ts"]) <= 3600 and sid not in seen:
                    seen[sid] = r
            except (KeyError, TypeError, ValueError):
                continue
        return n

    def _spectral_save(self, now=None):
        from wefax_station.storage.atomic import atomic_json

        path = self._spectral_store_path()
        if path is None:
            return
        now = time.time() if now is None else now
        hist = {sid: [[ts, c] for ts, c in pts if now - ts <= 3600]
                for sid, pts in (getattr(self, "spectral_hist", {}) or {}).items()}
        def plain(v):
            return v if isinstance(v, (str, bool)) or v is None else float(v)

        seen = {sid: {k: plain(v) for k, v in r.items()} for sid, r in (getattr(self, "spectral_seen", {}) or {}).items()
                if now - float(r.get("ts", 0)) <= 3600}
        try:
            atomic_json(path, {"schema": 1, "saved": now, "hist": {k: v for k, v in hist.items() if v}, "seen": seen})
        except Exception as exc:
            if not getattr(self, "_spectral_save_warned", False):
                self._spectral_save_warned = True
                self.log_event(f"Veille spectrale : enregistrement impossible ({exc!r}).")

    def _spectral_watch_start(self):
        self.spectral_seen = getattr(self, "spectral_seen", {})
        self._spectral_fails = 0
        try:
            n = self._spectral_load()
        except Exception as exc:
            n = 0
            self.log_event(f"Veille spectrale : relecture impossible ({exc!r}).")
        if n:
            self.log_event(f"🔭 Veille spectrale : {n} mesure(s) de la dernière heure relue(s) après le redémarrage.")
        self.call_later(SPECTRAL_FIRST_MS, self._spectral_tick)

    def _spectral_can_run(self):
        r = self.radio
        return bool(
            self.spectral_enabled()
            and r.port_open
            and r.handshake_ok
            and "ICOM" in str(r.protocol)
            and not getattr(self, "connection_busy", False)
            and not getattr(self, "carrier_scan_active", False)
            and not getattr(self, "winlink_session_active", False)
            and not getattr(self, "aprs_session_active", False)
            and not getattr(self, "replay_active", False)
            and not getattr(getattr(self, "hybrid_arbiter", None), "veille_active", False)
            and not getattr(self, "_spectral_running", False)
            and getattr(self, "_spectral_fails", 0) < SPECTRAL_MAX_FAILS
        )

    def _spectral_tick(self):
        if getattr(self, "closing", False):
            return
        try:
            if self._spectral_can_run():
                self._spectral_running = True
                threading.Thread(target=self._spectral_worker, daemon=True).start()
        finally:
            self.call_later(SPECTRAL_PERIOD_MS, self._spectral_tick)

    def _spectral_worker(self):
        try:
            sweep = self.radio.read_scope_sweep(span_hz=SPECTRAL_SPAN_HZ)
        except Exception as exc:  # jamais d'exception dans le fil
            sweep = None
            self.run_on_ui_thread(lambda e=exc: self.log_event(f"Veille spectrale : {e!r}"))
        self.run_on_ui_thread(lambda s=sweep: self._spectral_done(s))

    def _spectral_done(self, sweep, now=None):
        self._spectral_running = False
        if sweep is None:
            self._spectral_fails = getattr(self, "_spectral_fails", 0) + 1
            if self._spectral_fails == SPECTRAL_MAX_FAILS:
                stats = getattr(self.radio, "last_scope_stats", None) or {}
                if stats.get("bytes", 0) > 0:
                    # 2.9.0 — des octets arrivent : ce n'est PAS le poste qui refuse (diagnostic faux en 2.8.9)
                    why = (
                        f"{stats['bytes']} octets reçus mais aucun balayage complet reconnu "
                        "(format inattendu : envoyer la ligne « 🔭 Spectre » du journal pour analyse)"
                    )
                else:
                    why = (
                        "aucune donnée de spectre reçue (le poste n'a pas d'écran de spectre en CI-V, ou sa sortie est coupée ; IC-705 / IC-7300 : "
                        "SET › Connectors › CI-V, « CI-V USB Port » et sortie des données de l'écran)"
                    )
                self.log_event(f"🔭 Veille spectrale arrêtée après {SPECTRAL_MAX_FAILS} essais : {why}. La réception n'est pas affectée.")
            return
        self._spectral_fails = 0
        if sweep.get("blank"):
            if not getattr(self, "_spectral_blank_logged", False):
                self._spectral_blank_logged = True
                self.log_event(
                    f"🔭 Veille spectrale : balayage reçu (±{sweep['span_hz'] / 1000:.0f} kHz autour de "
                    f"{sweep['center_hz'] / 1000:.1f} kHz) mais entièrement à zéro — niveau de référence de "
                    "l'écran du poste trop bas ? Aucune mesure tirée de ce balayage."
                )
            return
        now = time.time() if now is None else now
        res = scope.analyze_sweep(sweep["points"], sweep["center_hz"], sweep["span_hz"], self._spectral_stations())
        seen = getattr(self, "spectral_seen", {})
        hist = self.__dict__.setdefault("spectral_hist", {})
        changes = []
        for sid, r in res.items():
            old = seen.get(sid)
            r = dict(r, ts=now, center_khz=sweep["center_hz"] / 1000.0)
            seen[sid] = r
            h = [x for x in hist.get(sid, []) if now - x[0] <= 3600] + [(now, float(r.get("contrast", 0.0)))]
            hist[sid] = h[-60:]
            if old is None or old["label"] != r["label"]:
                changes.append(sid)
        self.spectral_seen = seen
        self.last_spectral = {"ts": now, "center_khz": sweep["center_hz"] / 1000.0, "span_khz": sweep["span_hz"] / 1000.0, "ids": list(res)}
        if changes or now - getattr(self, "_spectral_logged", 0) > 900:
            self._spectral_logged = now
            parts = [f"{sid} {res[sid]['freq']:.1f} {res[sid]['label']} ({res[sid]['contrast']:+.0f})" for sid in sorted(res, key=lambda k: res[k]["freq"])]
            self.log_event(
                f"🔭 Veille spectrale ±{sweep['span_hz'] / 1000:.0f} kHz autour de {sweep['center_hz'] / 1000:.1f} kHz : "
                + (" · ".join(parts) if parts else "aucune station connue dans la fenêtre")
            )
        self._spectral_save(now)
        try:
            self.refresh_propagation_views()
        except Exception as _exc:
            note_swallowed("app.spectral_watch:194", _exc)

    # ------------------------------------------------------------------ pour l'automatisme et l'affichage
    def spectral_info(self, sid, max_age_s=600, now=None):
        r = getattr(self, "spectral_seen", {}).get(sid)
        now = time.time() if now is None else now
        if r is None or now - r["ts"] > max_age_s:
            return None
        return r

    def spectral_peak(self, sid, max_age_s=900, now=None):
        """2.27.11 — plus fort contraste vu sur le spectre pour `sid` dans les `max_age_s` dernières secondes (None
        si la station n'a pas été dans la fenêtre du spectre). Le fading fait varier une même porteuse de +8 à +38
        d'un balayage à l'autre : le pic dit si la station porte, la dernière mesure non."""
        now = time.time() if now is None else now
        vals = [c for ts, c in (getattr(self, "spectral_hist", {}) or {}).get(sid, []) if now - ts <= max_age_s]
        return max(vals) if vals else None

    def spectral_best(self, ids, max_age_s=300, min_contrast=10, now=None):
        """Station la plus forte vue récemment sur le spectre parmi `ids`, ou None."""
        best = None
        for sid in ids:
            r = self.spectral_info(sid, max_age_s, now)
            if r is not None and r["contrast"] >= min_contrast and (best is None or r["contrast"] > best[1]["contrast"]):
                best = (sid, r)
        return best

    def spectral_cell(self, sid, now=None):
        r = self.spectral_info(sid, max_age_s=1800, now=now)
        if r is None:
            return "—"
        mins = int(((time.time() if now is None else now) - r["ts"]) // 60)
        return f"{r['label']} ({r['contrast']:+.0f}) · {mins} min"

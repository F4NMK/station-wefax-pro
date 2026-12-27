"""Cartouche des cartes, zone d'analyse et profil ADRASEC, sans interface (2.16.0).

Repris de app/archives.py, app/georef_tool.py et app/menus.py : la logique (archivage des cartes, bulletins)
en a besoin quelle que soit l'interface. Le repérage interactif de la carte reste dans app/georef_tool.py.
"""

from wefax_station.core.errors import note_swallowed
import json
import os
from datetime import datetime
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont

from wefax_station.core.stations import is_rtty_frequency
from wefax_station.ui.logo import default_app_logo
from wefax_station.version import SOFTWARE_BRAND
from wefax_station.weather.georef import GeorefStore, km_label

_FONT_CACHE = {}


def _footer_font(size):
    """2.10.0 — police du cartouche chargée une fois par taille (avant : relue sur disque à chaque
    rafraîchissement de l'image, plusieurs fois par seconde pendant une réception)."""
    font = _FONT_CACHE.get(size)
    if font is None:
        try:
            font = ImageFont.truetype(str(Path(os.environ.get("WINDIR", "C:/Windows")) / "Fonts" / "arial.ttf"), size)
        except OSError:
            font = ImageFont.load_default()
        _FONT_CACHE[size] = font
    return font


class ChartStampMixin:
    # ------------------------------------------------------------------ cartouche des cartes archivées
    def _footer_logo(self):
        key = id(self.custom_logo_pil) if self.custom_logo_pil is not None else "défaut"
        cached = getattr(self, "_footer_logo_cache", None)
        if cached is not None and cached[0] == key:
            return cached[1]
        src = self.custom_logo_pil if self.custom_logo_pil is not None else default_app_logo()
        logo = src.copy().convert("RGBA")
        logo.thumbnail((58, 58))
        self._footer_logo_cache = (key, logo)
        return logo

    def signed_chart(self, array, stamp, reason, meta=None):
        """Service : image de la carte avec son cartouche (station, heure, opérateur). `meta` : fiche de la carte."""
        return self._signed(array, stamp, reason, meta)

    def _signed(self, array, stamp, reason, meta=None):
        arb = getattr(self, "hybrid_arbiter", None)
        saved_id = self.radio.active_station_id
        saved_freq = self.radio.actual_freq_khz
        try:
            if meta and meta.get("station") and meta.get("carrier_khz"):
                # 2.41.0 — seconde passe et fusion finissent après la carte : le poste est déjà ailleurs. Le 27/12, la
                # carte de 11:01 reçue sur DDK6 portait « DDH3 · 3855.0 kHz » (veille de propagation en cours)
                self.radio.active_station_id = meta["station"]
                self.radio.actual_freq_khz = float(meta["carrier_khz"])
            elif arb is not None and is_rtty_frequency(saved_freq):
                self.radio.active_station_id = arb.wefax_return_station
                self.radio.actual_freq_khz = arb.wefax_return_freq_khz
            return self._render_signed_chart(array, stamp, reason)
        finally:
            self.radio.active_station_id = saved_id
            self.radio.actual_freq_khz = saved_freq

    def _render_signed_chart(self, array, stamp, reason):
        image = Image.fromarray(np.asarray(array, dtype=np.uint8)).convert("RGB")
        result = Image.new("RGB", (image.width, image.height + 92), (12, 23, 43))
        result.paste(image, (0, 0))
        d = ImageDraw.Draw(result)
        fontsize = max(11, min(18, int(image.width / 110)))
        font = _footer_font(fontsize)
        logo = self._footer_logo()
        result.paste(logo, (12, image.height + 16), logo)
        x = 80
        station = self.radio.active_station_id
        frequency = self.radio.actual_freq_khz
        if reason == "Correction manuelle" and getattr(self, "current_metadata_path", None):
            try:
                source = json.loads(Path(self.current_metadata_path).read_text(encoding="utf-8"))
                station = source.get("station", station)
                frequency = float(source.get("carrier_khz", frequency))
                if source.get("utc_reception_fin"):
                    stamp = datetime.fromisoformat(source["utc_reception_fin"].replace("Z", "+00:00"))
            except (OSError, ValueError, TypeError):
                pass
        texts = [
            SOFTWARE_BRAND
            + (
                " · Opérateur : " + self.operator_callsign_var.get().strip()
                if self.operator_callsign_var.get().strip()
                else ""
            ),
            f"{station} · {frequency:.1f} kHz · Réception : {stamp.strftime('%Y-%m-%d %H:%M UTC')}",
            "Validité météo : cartouche de la carte · " + reason,
        ]
        for i, text in enumerate(texts):
            d.text((x, image.height + 9 + i * 26), text, font=font, fill=(176, 194, 212))
        return np.asarray(result).copy()

    # ------------------------------------------------------------------ zone d'analyse
    def _georef_store(self):
        st = getattr(self, "_georef_store_obj", None)
        if st is None:
            ws = getattr(self, "portable_ws", None)
            base = (
                ws.root_dir / "configuration"
                if ws is not None
                else __import__("pathlib").Path(self.archive_dir)
            )
            st = GeorefStore(base / "reperage_cartes.json")
            self._georef_store_obj = st
        return st

    def _chart_family(self):
        return str(getattr(self.radio, "active_station_family", "DWD") or "DWD")

    def analysis_zone(self):
        """Zone utilisée par toutes les analyses : dict(lat, lon, radius, label, source)."""
        geo = self._georef_store().active(self._chart_family())
        if getattr(self, "weather_roi_box", None) is None:
            try:
                self.refresh_roi()
            except Exception as _exc:
                note_swallowed("app.chart_stamp:124", _exc)
        box = getattr(self, "weather_roi_box", None)
        arb = getattr(self, "hybrid_arbiter", None)
        plan = arb.plan if arb is not None else {}
        # 2.22.1 — plus de position par défaut cachée. Trois cas :
        #  1. case placée par l'opérateur sur une carte repérée : c'est la zone à couvrir ;
        #  2. position (ou centre de zone) saisie dans le plan de réception ; si la carte est repérée et que
        #     la case n'a jamais été placée, elle est centrée d'elle-même sur ce point ;
        #  3. à défaut, le locator que l'opérateur a déclaré dans Winlink Express (affiché comme tel) ;
        #  4. rien : « position non renseignée », aucune prévision « chez vous » n'est calculée (set=False).
        placed = bool(getattr(self, "roi_placed", True))
        known = bool(plan.get("qth_set"))
        zone = (self.zone_var.get() if hasattr(self, "zone_var") else "").strip()
        # 2.29.0 — secteur délimité dans le plan (ADRASEC) : il prime sur la case placée sur une carte
        sector = self.adrasec_sector()
        if sector is not None:  # 2.29.0 — secteur ADRASEC délimité (départements, zone tracée)
            margin = float(plan.get("marge_km", 50))
            on_chart = geo is not None and self._center_roi_on(geo, sector[0], sector[1],
                                                                sector.extent_km() + margin)
            return {
                "lat": sector[0],
                "lon": sector[1],
                "radius": margin,
                "label": f"secteur {sector.label(margin)}",
                "source": "secteur délimité (Réglages › Plan de réception)"
                          + (" (case centrée d'elle-même sur la carte repérée)" if on_chart else ""),
                "set": True,
                "sector": sector,
            }
        if geo is not None and box is not None and placed:
            lat, lon, r = geo.zone_from_box(box)
            r = max(30.0, r)
            return {
                "lat": lat,
                "lon": lon,
                "radius": r,
                "label": f"zone de votre case ({km_label(lat, lon, r)})",
                "source": f"case repérée sur « {geo.name} »",
                "set": True,
            }
        grid = None if known else self._winlink_grid()
        if known or grid:
            from wefax_station.weather.position import locator_to_latlon

            lat, lon = (float(v) for v in plan.get("qth")) if known else locator_to_latlon(grid)
            r = float(plan.get("radius_km", 500))
            on_chart = geo is not None and self._center_roi_on(geo, lat, lon, r)
            src = ("position déclarée" if known
                   else f"locator {grid} déclaré dans Winlink Express (à changer si besoin : Réglages › Plan de réception)")
            return {
                "lat": lat,
                "lon": lon,
                "radius": r,
                "label": f"{zone or 'votre position'} ({km_label(lat, lon, r)})",
                "source": src + (" (case centrée d'elle-même sur la carte repérée)" if on_chart
                                 else " (Réglages › Plan de réception)" if known else ""),
                "set": True,
                "from_winlink": not known,
            }
        from wefax_station.weather.position import UNSET_TEXT

        lat, lon = (float(v) for v in plan.get("qth", (0.0, 0.0)))
        return {
            "lat": lat,
            "lon": lon,
            "radius": float(plan.get("radius_km", 500)),
            "label": "position non renseignée",
            "source": UNSET_TEXT,
            "set": False,
        }

    def adrasec_sector(self):
        """2.29.0 — secteur délimité dans le plan de réception (weather/sectors.Sector), ou None (cercle)."""
        arb = getattr(self, "hybrid_arbiter", None)
        spec = (arb.plan if arb is not None else {}).get("secteurs") or []
        import json

        key = json.dumps(spec, sort_keys=True, ensure_ascii=False)
        cached = self.__dict__.get("_sector_cache")
        if cached is not None and cached[0] == key:
            return cached[1]
        try:
            from wefax_station.weather.sectors import build_sector

            sector = build_sector(spec)
        except Exception as exc:
            self.log_event(f"Secteur délimité illisible ({exc!r}) : cercle autour de la position utilisé.")
            sector = None
        self.__dict__["_sector_cache"] = (key, sector)
        return sector

    WINLINK_GRID_TTL_S = 600

    def _winlink_grid(self):
        """Locator déclaré dans Winlink Express (relu au plus toutes les 10 min), ou None."""
        import time as _time

        from wefax_station.weather.position import is_locator

        t, g = getattr(self, "_wl_grid_cache", (-1e9, None))
        if _time.monotonic() - t < self.WINLINK_GRID_TTL_S:
            return g
        g = None
        try:
            if hasattr(self, "winlink_info"):
                g = str(self.winlink_info().get("grid") or "").strip().upper() or None
        except Exception:
            g = None
        g = g if g and is_locator(g) else None
        self._wl_grid_cache = (_time.monotonic(), g)
        return g

    def _center_roi_on(self, geo, lat, lon, radius_km):
        """Case jamais placée par l'opérateur : centrée sur sa position déclarée (carte repérée). Vrai si le point
        est sur la carte."""
        try:
            ih, iw = self.raw_wefax_img.shape[:2]
            px, py = geo.to_px(lat, lon)
            if not (0 <= px < iw and 0 <= py < ih):
                return False
            _x2, py2 = geo.to_px(lat + radius_km / 111.2, lon)
            self.qth_rel_pos = [max(0.02, min(0.98, px / iw)), max(0.02, min(0.98, py / ih))]
            self.roi_rel_radius = max(0.01, min(0.3, abs(py - py2) / iw))
            self._recompute_roi_from_qth()
            return True
        except Exception:
            return False

    # ------------------------------------------------------------------ profil ADRASEC
    def is_adrasec(self) -> bool:
        var = getattr(self, "adrasec_var", None)
        try:
            return bool(var.get()) if var is not None else False
        except Exception:
            return False

    def report_label(self) -> str:
        """Nom du rapport en un clic selon le profil de l'opérateur."""
        return "Rapport ADRASEC" if self.is_adrasec() else "Rapport météo"

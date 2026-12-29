"""Arrêts brutaux du programme : traces conservées, santé du processus, cause lue dans le journal de Windows.

2.23.2 — F4NMK, 11/12/2026 : « ça fait deux jours que l'application plante toute seule ». Deux sessions se sont
arrêtées net, sans erreur Python ni gel de l'interface (le 10/12 à 13:06 UTC en 2.22.5, après 6 h 38 ; le 11/12
à 04:52 UTC en 2.23.1, après 8 h). La trace écrite par faulthandler (plantage_qt.txt) avait été effacée au
démarrage suivant et rien ne disait si Windows avait redémarré, si un composant avait planté ou si la mémoire
s'épuisait. Désormais :

* une ligne « santé » (mémoire, objets graphiques Windows, poignées, fils) accompagne chaque « vivant » ;
* un marqueur de session dit, au démarrage, si la session précédente s'est fermée normalement ;
* sinon, le journal de Windows est lu (lecture seule, wevtutil) entre le début de cette session et maintenant :
  plantage d'un composant (et lequel), programme fermé parce qu'il ne répondait plus, redémarrage de Windows
  (par qui : mise à jour…), arrêt inattendu (courant, batterie), mise en veille ;
* la trace faulthandler de la session plantée est gardée (plantage_qt_AAAAMMJJ_HHMMSS.txt).

Aucune action n'est prise : on constate et on écrit, rien n'est modifié dans Windows.
"""

from wefax_station.core.errors import note_swallowed
import ctypes
import json
import os
import subprocess
import sys
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone
from pathlib import Path

# seuils d'alerte : Windows refuse de créer de nouveaux objets GDI / USER au-delà de 10 000 par processus
GUI_OBJECTS_WARN = 7000
RSS_WARN_MB = 2500.0


# ------------------------------------------------------------------ santé du processus
def process_health():
    """{rss_mb, peak_mb, private_mb, gdi, user, handles, threads} ; clés absentes si inconnues."""
    import threading

    h = {"threads": threading.active_count()}
    if sys.platform == "win32":
        try:
            from ctypes import wintypes

            class PMC(ctypes.Structure):
                _fields_ = [("cb", wintypes.DWORD), ("PageFaultCount", wintypes.DWORD),
                            ("PeakWorkingSetSize", ctypes.c_size_t), ("WorkingSetSize", ctypes.c_size_t),
                            ("QuotaPeakPagedPoolUsage", ctypes.c_size_t), ("QuotaPagedPoolUsage", ctypes.c_size_t),
                            ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
                            ("QuotaNonPagedPoolUsage", ctypes.c_size_t), ("PagefileUsage", ctypes.c_size_t),
                            ("PeakPagefileUsage", ctypes.c_size_t), ("PrivateUsage", ctypes.c_size_t)]

            k32 = ctypes.windll.kernel32
            k32.GetCurrentProcess.restype = wintypes.HANDLE
            # 2.30.1 — types déclarés : sans eux, la poignée 64 bits du processus débordait (OverflowError, vu au
            # journal le 19/12 grâce au comptage des erreurs avalées) et la mémoire / les ressources Windows n'ont
            # jamais été relevées dans le fichier « vivant »
            psapi = ctypes.windll.psapi
            psapi.GetProcessMemoryInfo.argtypes = [wintypes.HANDLE, ctypes.c_void_p, wintypes.DWORD]
            psapi.GetProcessMemoryInfo.restype = wintypes.BOOL
            u32 = ctypes.windll.user32
            u32.GetGuiResources.argtypes = [wintypes.HANDLE, wintypes.DWORD]
            u32.GetGuiResources.restype = wintypes.DWORD
            k32.GetProcessHandleCount.argtypes = [wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD)]
            k32.GetProcessHandleCount.restype = wintypes.BOOL
            proc = k32.GetCurrentProcess()
            pmc = PMC()
            pmc.cb = ctypes.sizeof(PMC)
            if psapi.GetProcessMemoryInfo(proc, ctypes.byref(pmc), pmc.cb):
                h["rss_mb"] = pmc.WorkingSetSize / 1048576
                h["peak_mb"] = pmc.PeakWorkingSetSize / 1048576
                h["private_mb"] = pmc.PrivateUsage / 1048576
            h["gdi"] = int(u32.GetGuiResources(proc, 0))
            h["user"] = int(u32.GetGuiResources(proc, 1))
            n = wintypes.DWORD()
            if k32.GetProcessHandleCount(proc, ctypes.byref(n)):
                h["handles"] = int(n.value)
        except Exception as _exc:
            note_swallowed("app.post_mortem:66", _exc)
    else:
        try:
            for line in Path("/proc/self/status").read_text().splitlines():
                if line.startswith("VmRSS:"):
                    h["rss_mb"] = int(line.split()[1]) / 1024
                elif line.startswith("VmHWM:"):
                    h["peak_mb"] = int(line.split()[1]) / 1024
            h["handles"] = len(os.listdir("/proc/self/fd"))
        except Exception as _exc:
            note_swallowed("app.post_mortem:76", _exc)
    return h


def health_text(h):
    parts = []
    if "rss_mb" in h:
        parts.append(f"mémoire {h['rss_mb']:.0f} Mo (pic {h.get('peak_mb', h['rss_mb']):.0f}"
                     + (f", privée {h['private_mb']:.0f}" if "private_mb" in h else "") + ")")
    if "gdi" in h:
        parts.append(f"GDI {h['gdi']} · USER {h['user']}")
    if "handles" in h:
        parts.append(f"poignées {h['handles']}")
    parts.append(f"fils {h['threads']}")
    return " · ".join(parts)


def health_warnings(h):
    """Messages pour l'opérateur quand une ressource approche d'une limite."""
    out = []
    for key, name in (("gdi", "GDI"), ("user", "USER")):
        if h.get(key, 0) >= GUI_OBJECTS_WARN:
            out.append(f"objets {name} : {h[key]} (Windows refuse au-delà de 10 000 : arrêt probable)")
    if h.get("private_mb", h.get("rss_mb", 0)) >= RSS_WARN_MB:
        out.append(f"mémoire : {h.get('private_mb', h.get('rss_mb')):.0f} Mo")
    return out


# ------------------------------------------------------------------ marqueur de session
class SessionMarker:
    """configuration/demarrage/session.json : début, dernier signe de vie, fermeture propre ou non."""

    def __init__(self, folder, version=""):
        self.path = Path(folder) / "session.json"
        self.version = version
        self.previous = None
        try:
            self.previous = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            self.previous = None
        self.state = {"debut": _iso(_now()), "pid": os.getpid(), "version": version, "vivant": _iso(_now()),
                      "fermee": False}
        self._write()

    def alive(self, health=None):
        self.state["vivant"] = _iso(_now())
        if health:
            self.state["sante"] = {k: (round(v, 1) if isinstance(v, float) else v) for k, v in health.items()}
        self._write()

    def closed(self, reason="operateur"):
        self.state["fermee"] = True
        self.state["fin"] = reason
        self.state["vivant"] = _iso(_now())
        self._write()

    def previous_crashed(self):
        p = self.previous
        return bool(p) and not p.get("fermee", True)

    def _write(self):
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.path.with_suffix(".tmp")
            tmp.write_text(json.dumps(self.state, ensure_ascii=False, indent=1), encoding="utf-8")
            os.replace(tmp, self.path)
        except OSError:
            pass


def _now():
    return datetime.now(timezone.utc)


def _iso(dt):
    return dt.strftime("%Y-%m-%dT%H:%M:%SZ")


def _parse_iso(s):
    try:
        return datetime.strptime(str(s)[:19], "%Y-%m-%dT%H:%M:%S").replace(tzinfo=timezone.utc)
    except ValueError:
        return None


# ------------------------------------------------------------------ journal de Windows (lecture seule)
_SYSTEM_EVENTS = {
    ("Microsoft-Windows-Kernel-Power", "41"): "arrêt inattendu de Windows (coupure de courant, batterie vide, "
                                               "bouton marche maintenu ou plantage du système)",
    ("EventLog", "6008"): "l'arrêt précédent de Windows était inattendu",
    ("User32", "1074"): "arrêt ou redémarrage de Windows demandé",
    ("EventLog", "6006"): "Windows s'est arrêté",
    ("EventLog", "6005"): "Windows a démarré",
    ("Microsoft-Windows-Kernel-Power", "42"): "mise en veille de l'ordinateur",
    ("Microsoft-Windows-Power-Troubleshooter", "1"): "sortie de veille de l'ordinateur",
}
_APP_PROVIDERS = {"Application Error": "plantage", "Application Hang": "ne répondait plus",
                  "Windows Error Reporting": "rapport d'erreur"}
_OUR_EXE = ("python", "stationwefaxpro")


def _wevtutil(log, xpath, count=80):
    if sys.platform != "win32":
        return []
    try:
        raw = subprocess.run(
            ["wevtutil", "qe", log, f"/q:{xpath}", "/f:xml", f"/c:{count}", "/rd:true", "/uni:true"],
            capture_output=True, timeout=15, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        ).stdout
    except (OSError, subprocess.SubprocessError):
        return []
    return parse_events_xml(decode_console(raw))


def decode_console(raw):
    """Sortie d'un outil Windows en texte. 2.24.1 — « Red�marrer » (11/12) : la sortie était lue en UTF-8 alors
    qu'elle était dans la page de code de la console. On demande l'Unicode (/uni:true, UTF-16) et, à défaut, on
    essaie UTF-8 puis la page de code OEM puis ANSI."""
    if not raw:
        return ""
    if raw[:2] in (b"\xff\xfe", b"\xfe\xff") or (len(raw) > 3 and raw[1:2] == b"\x00" and raw.count(b"\x00") > len(raw) // 4):
        try:
            return raw.decode("utf-16")
        except UnicodeDecodeError:
            pass
    try:
        return raw.decode("utf-8")
    except UnicodeDecodeError:
        pass
    for cp in _console_codepages():
        try:
            return raw.decode(cp)
        except (UnicodeDecodeError, LookupError):
            continue
    return raw.decode("latin-1")


def _console_codepages():
    cps = []
    if sys.platform == "win32":
        try:
            cps.append(f"cp{ctypes.windll.kernel32.GetOEMCP()}")
            cps.append(f"cp{ctypes.windll.kernel32.GetACP()}")
        except Exception as _exc:
            note_swallowed("app.post_mortem:220", _exc)
    return cps + ["cp850", "cp1252"]


def parse_events_xml(text):
    """Texte XML de wevtutil (événements à la suite) -> [{time, provider, id, data:[…]}]."""
    events = []
    if not text or "<Event" not in text:
        return events
    try:
        root = ET.fromstring("<r>" + text + "</r>")
    except ET.ParseError:
        return events
    for ev in root:
        sysn = next((c for c in ev if c.tag.endswith("System")), None)
        if sysn is None:
            continue
        prov = next((c for c in sysn if c.tag.endswith("Provider")), None)
        eid = next((c for c in sysn if c.tag.endswith("EventID")), None)
        tc = next((c for c in sysn if c.tag.endswith("TimeCreated")), None)
        data = []
        for c in ev.iter():
            if c.tag.rsplit("}", 1)[-1] == "Data":
                data.append((c.text or "").strip())  # les champs vides comptent : l'ordre des données en dépend
        t = _parse_iso((tc.get("SystemTime") if tc is not None else "") or "")
        events.append({"time": t, "provider": prov.get("Name", "") if prov is not None else "",
                       "id": (eid.text or "").strip() if eid is not None else "", "data": data})
    return events


def windows_events_since(since):
    """Événements utiles depuis `since` (datetime UTC), du plus ancien au plus récent."""
    stamp = _iso(since).replace("Z", ".000Z")
    when = f"TimeCreated[@SystemTime>='{stamp}']"
    sys_q = (f"*[System[(EventID=41 or EventID=6008 or EventID=1074 or EventID=6006 or EventID=6005 or EventID=42 "
             f"or EventID=1) and {when}]]")
    app_q = f"*[System[(EventID=1000 or EventID=1001 or EventID=1002) and {when}]]"
    found = []
    for ev in _wevtutil("System", sys_q):
        if (ev["provider"], ev["id"]) in _SYSTEM_EVENTS:
            found.append(ev)
    for ev in _wevtutil("Application", app_q):
        if ev["provider"] in _APP_PROVIDERS and any(k in " ".join(ev["data"]).lower() for k in _OUR_EXE):
            found.append(ev)
    return sorted([e for e in found if e["time"] is not None], key=lambda e: e["time"])


_SLEEP_IN = {("Microsoft-Windows-Kernel-Power", "42"), ("Microsoft-Windows-Kernel-Power", "506")}
_SLEEP_OUT = {("Microsoft-Windows-Kernel-Power", "507"), ("Microsoft-Windows-Kernel-Power", "107"),
              ("Microsoft-Windows-Power-Troubleshooter", "1")}


def sleep_periods(events, min_s=600.0):
    """[(début, fin ou None)] : veilles du PC d'au moins `min_s`, d'après les événements de Windows (veille classique 42,
    veille moderne 506 / 507)."""
    out, start = [], None
    for e in sorted((e for e in events if e["time"] is not None), key=lambda e: e["time"]):
        key = (e["provider"], e["id"])
        if key in _SLEEP_IN:
            start = start or e["time"]
        elif key in _SLEEP_OUT and start is not None:
            if (e["time"] - start).total_seconds() >= min_s:
                out.append((start, e["time"]))
            start = None
    return out + ([(start, None)] if start is not None else [])


def report_sleep(log, hours=24):
    """2.44.1 — les veilles du PC des dernières 24 h, au journal. 2.45.0 — une seule ligne, sans dire que la réception était
    impossible : le 28/12, « en veille » de 09:40 à 12:01, écran éteint, la station a reçu quatre cartes."""
    stamp = _iso(_now() - timedelta(hours=hours)).replace("Z", ".000Z")
    ids = " or ".join(f"EventID={i}" for i in ("1", "42", "107", "506", "507"))
    evs = _wevtutil("System", f"*[System[({ids}) and TimeCreated[@SystemTime>='{stamp}']]]", count=300)
    per = sleep_periods(evs)[-6:]
    if per:
        log("💤 PC en veille ou écran éteint, dernières 24 h (UTC) : "
            + " · ".join(f"{a:%d/%m %H:%M} → " + (f"{b:%H:%M}" if b else "…") for a, b in per)
            + ". Une station déjà ouverte continue de recevoir ; relancée à ce moment-là, elle peut rester sans son.")


def session_locked():
    """Session Windows verrouillée ? True / False, None si on ne sait pas (lecture seule)."""
    if sys.platform != "win32":
        return None
    try:
        u32 = ctypes.windll.user32
        u32.OpenInputDesktop.restype = ctypes.c_void_p
        u32.CloseDesktop.argtypes = [ctypes.c_void_p]
        h = u32.OpenInputDesktop(0, False, 0x0001)  # refusé à un programme ordinaire quand l'écran est verrouillé
        if not h:
            return True
        u32.CloseDesktop(h)
        return False
    except Exception as _exc:
        note_swallowed("app.post_mortem:session", _exc)
        return None


def operator_present(idle_max_s=600.0):
    """2.45.0 — quelqu'un devant le PC (session ouverte, clavier ou souris depuis moins de 10 min) ? None si on ne sait pas."""
    locked = session_locked()
    if locked is None:
        return None
    if locked:
        return False
    try:
        class _Last(ctypes.Structure):
            _fields_ = [("cbSize", ctypes.c_uint), ("dwTime", ctypes.c_uint)]

        info = _Last()
        info.cbSize = ctypes.sizeof(info)
        if not ctypes.windll.user32.GetLastInputInfo(ctypes.byref(info)):
            return None
        now = ctypes.windll.kernel32.GetTickCount() & 0xFFFFFFFF
        return ((now - info.dwTime) & 0xFFFFFFFF) / 1000.0 <= idle_max_s
    except Exception as _exc:
        note_swallowed("app.post_mortem:presence", _exc)
        return None


def idle_s():
    """Secondes depuis la dernière action au clavier ou à la souris ; None si on ne sait pas."""
    if sys.platform != "win32":
        return None
    try:
        class _Last(ctypes.Structure):
            _fields_ = [("cbSize", ctypes.c_uint), ("dwTime", ctypes.c_uint)]

        info = _Last()
        info.cbSize = ctypes.sizeof(info)
        if not ctypes.windll.user32.GetLastInputInfo(ctypes.byref(info)):
            return None
        return (((ctypes.windll.kernel32.GetTickCount() & 0xFFFFFFFF) - info.dwTime) & 0xFFFFFFFF) / 1000.0
    except Exception as _exc:
        note_swallowed("app.post_mortem:inactivite", _exc)
        return None


def screen_off_delay_s():
    """2.51.0 — délai avant l'extinction de l'écran sur secteur (réglage de Windows, seulement lu). 0 = jamais, None = inconnu."""
    if sys.platform != "win32":
        return None
    try:
        class _Guid(ctypes.Structure):
            _fields_ = [("a", ctypes.c_uint32), ("b", ctypes.c_uint16), ("c", ctypes.c_uint16), ("d", ctypes.c_ubyte * 8)]

        def guid(text):
            import uuid

            return _Guid.from_buffer_copy(uuid.UUID(text).bytes_le)

        dll, scheme = ctypes.windll.powrprof, ctypes.POINTER(_Guid)()
        if dll.PowerGetActiveScheme(None, ctypes.byref(scheme)):
            return None
        value = ctypes.c_uint32(0)
        sub, item = guid("7516b95f-f776-4464-8c53-06167f40cc99"), guid("3c0bc021-c8a8-4e07-a973-6b14cbcb2b7e")
        err = dll.PowerReadACValueIndex(None, scheme, ctypes.byref(sub), ctypes.byref(item), ctypes.byref(value))
        ctypes.windll.kernel32.LocalFree(scheme)
        return None if err else float(value.value)
    except Exception as _exc:
        note_swallowed("app.post_mortem:delai_ecran", _exc)
        return None


def hold_screen(held, receiving, idle, delay):
    """2.51.0 — faut-il garder l'écran allumé ? Oui si une carte ou un bulletin est en cours et que l'écran n'est pas déjà
    éteint ; une fois tenu, il l'est jusqu'à la fin de cette réception.

    Le 29/12/2026, six fois, le programme s'est figé 3 s (autant de son perdu) à la minute où Windows éteignait l'écran (veille
    moderne). L'écran déjà éteint n'est jamais rallumé : la nuit, il le reste."""
    if not receiving:
        return False
    if held:
        return True
    return idle is not None and idle < ((delay if delay else 300.0) - 20.0 if delay != 0 else 1e9)


def wake_display():
    """Rallume l'écran un instant, comme un mouvement de souris (rien de permanent)."""
    if sys.platform != "win32":
        return False
    try:
        return bool(ctypes.windll.kernel32.SetThreadExecutionState(0x00000001 | 0x00000002))
    except Exception as _exc:
        note_swallowed("app.post_mortem:ecran", _exc)
        return False


def describe_event(ev):
    """Une ligne en français pour l'opérateur."""
    t = ev["time"].strftime("%d/%m %H:%M:%S UTC")
    key = (ev["provider"], ev["id"])
    d = ev["data"]
    if ev["provider"] == "Application Error" and len(d) >= 7:
        return (f"{t} — plantage de {d[0]} : composant fautif {d[3]} {d[4]}, code {d[6]}"
                + (f" (décalage {d[7]})" if len(d) > 7 else ""))
    if ev["provider"] == "Application Hang" and d:
        return f"{t} — {d[0]} ne répondait plus : Windows l'a fermé"
    if ev["provider"] == "Windows Error Reporting":
        return f"{t} — rapport d'erreur Windows pour {next((x for x in d if any(k in x.lower() for k in _OUR_EXE)), 'le programme')}"
    if key == ("User32", "1074") and d:
        from pathlib import PureWindowsPath

        who = PureWindowsPath(d[0].split(" (")[0]).name if d[0] else "?"
        if who.lower() in ("trustedinstaller.exe", "mousocoreworker.exe", "usoclient.exe", "wuauclt.exe",
                           "musnotification.exe"):
            who += " (Windows Update)"
        reason = d[2] if len(d) > 2 else ""
        kind = d[4] if len(d) > 4 else ""
        return f"{t} — Windows : « {kind or 'arrêt / redémarrage'} » demandé par {who}" + (f" — {reason}" if reason else "")
    return f"{t} — {_SYSTEM_EVENTS.get(key, ev['provider'] + ' ' + ev['id'])}"


def verdict(events, last_alive=None):
    """Cause la plus probable de l'arrêt (texte court) d'après les événements, ou ""."""
    def near(e):
        return last_alive is None or abs((e["time"] - last_alive).total_seconds()) <= 3600

    crash = [e for e in events if e["provider"] in ("Application Error", "Application Hang") and near(e)]
    if crash:
        return "le programme a planté : " + describe_event(crash[0]).split(" — ", 1)[1]
    power = [e for e in events if (e["provider"], e["id"]) in (("Microsoft-Windows-Kernel-Power", "41"),
                                                               ("EventLog", "6008")) and near(e)]
    if power:
        return "Windows s'est arrêté brutalement (coupure de courant, batterie, plantage du système)"
    restart = [e for e in events if (e["provider"], e["id"]) == ("User32", "1074") and near(e)]
    if restart:
        return "Windows a été arrêté ou redémarré : " + describe_event(restart[0]).split(" — ", 1)[1]
    sleep = [e for e in events if (e["provider"], e["id"]) == ("Microsoft-Windows-Kernel-Power", "42") and near(e)]
    if sleep:
        return "l'ordinateur s'est mis en veille"
    return ""


# ------------------------------------------------------------------ trace faulthandler
def keep_crash_trace(folder, name="plantage_qt.txt", keep=5):
    """Avant de réécrire la trace de démarrage : si la session précédente n'a pas fini normalement, la garder sous
    un nom daté (les 5 dernières). Renvoie le chemin gardé, ou None."""
    folder = Path(folder)
    src = folder / name
    try:
        text = src.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return None
    if "Fin normale" in text or not text.strip():
        return None
    stamp = datetime.fromtimestamp(src.stat().st_mtime, timezone.utc).strftime("%Y%m%d_%H%M%S")
    dst = folder / f"{src.stem}_{stamp}{src.suffix}"
    try:
        os.replace(src, dst)
    except OSError:
        return None
    old = sorted(folder.glob(f"{src.stem}_*{src.suffix}"))
    for f in old[:-keep]:
        try:
            f.unlink()
        except OSError:
            pass
    return dst


def crash_trace_summary(path):
    """Première ligne utile d'une trace faulthandler (« Windows fatal exception : access violation »…) et le
    haut de la pile du fil fautif, ou ""."""
    try:
        lines = Path(path).read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return ""
    head = next((ln for ln in lines if "fatal" in ln.lower() or "exception" in ln.lower()), "")
    if not head:
        return ""
    frames = [ln.strip() for ln in lines if ln.strip().startswith("File ")][:3]
    return head.strip() + (" ; " + " ← ".join(frames) if frames else "")


def report_previous_session(marker, crash_dir, log, lookback_days=7):
    """Au démarrage (fil de travail) : fin de la session précédente, puis veilles du PC (2.44.1)."""
    _report_previous_end(marker, crash_dir, log, lookback_days)
    report_sleep(log)


def _report_previous_end(marker, crash_dir, log, lookback_days=7):
    """Dit au journal comment la session précédente s'est terminée."""
    prev = marker.previous
    kept = sorted(Path(crash_dir).glob("plantage_qt_*.txt"))
    if prev is None:
        # première fois avec ce marqueur : bilan des arrêts relevés par Windows ces derniers jours
        since = _now() - timedelta(days=lookback_days)
        evs = [e for e in windows_events_since(since)
               if e["provider"] in _APP_PROVIDERS or (e["provider"], e["id"]) in (
                   ("Microsoft-Windows-Kernel-Power", "41"), ("EventLog", "6008"), ("User32", "1074"))]
        if evs:
            log(f"🩺 Journal de Windows, {lookback_days} derniers jours : {len(evs)} arrêt(s) relevé(s)")
            for e in evs[-10:]:
                log("🩺   " + describe_event(e))
        return
    if not marker.previous_crashed():
        if prev.get("fin") == "windows":  # 2.24.1
            end = _parse_iso(prev.get("vivant"))
            evs = windows_events_since((end or _now()) - timedelta(minutes=10))
            why = next((describe_event(e).split(" — ", 1)[1] for e in evs if (e["provider"], e["id"]) == ("User32", "1074")), "")
            log("🪟 La session précédente a été fermée proprement par Windows"
                + (f" le {end:%d/%m à %H:%M UTC}" if end else "") + (f" ({why})" if why else "") + ".")
        return
    start = _parse_iso(prev.get("debut")) or (_now() - timedelta(days=1))
    alive = _parse_iso(prev.get("vivant"))
    dur = ""
    if alive is not None:
        m = int((alive - start).total_seconds() // 60)
        dur = f", dernier signe de vie le {alive:%d/%m à %H:%M UTC} après {m // 60} h {m % 60:02d}"
    sante = prev.get("sante") or {}
    log(f"🩺 La session précédente ({prev.get('version', '?')}, démarrée le {start:%d/%m à %H:%M UTC}{dur}) ne "
        f"s'est pas fermée normalement." + (f" Ressources à ce moment : {health_text(sante)}." if sante else ""))
    if kept:
        s = crash_trace_summary(kept[-1])
        if s:
            log(f"🩺 Trace du plantage ({kept[-1].name}) : {s}")
    evs = windows_events_since(start)
    v = verdict(evs, alive)
    if v:
        log(f"🩺 Cause probable d'après le journal de Windows : {v}.")
    elif sys.platform == "win32":
        log("🩺 Aucune cause dans le journal de Windows : programme arrêté sans rapport (fermé de force ?).")
    for e in evs[-8:]:
        log("🩺   " + describe_event(e))


# ------------------------------------------------------------------ 2.24.1 : Windows Update
# F4NMK, 10 et 11/12/2026 : les deux « plantages » étaient des redémarrages de Windows Update (13:07 et 04:53 UTC,
# MoUsoCoreWorker.exe, « Service pack (planifié) »), une minute après le dernier signe de vie de la station.
def windows_reboot_pending():
    """Vrai si Windows a installé une mise à jour et attend de redémarrer (registre, lecture seule)."""
    if sys.platform != "win32":
        return False
    try:
        import winreg

        for path in (r"SOFTWARE\Microsoft\Windows\CurrentVersion\WindowsUpdate\Auto Update\RebootRequired",
                     r"SOFTWARE\Microsoft\Windows\CurrentVersion\Component Based Servicing\RebootPending"):
            try:
                winreg.CloseKey(winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, path))
                return True
            except OSError:
                continue
    except Exception as _exc:
        note_swallowed("app.post_mortem:418", _exc)
    return False


def windows_active_hours():
    """(début, fin) des heures d'activité de Windows Update, en heures locales, ou None (lecture seule)."""
    if sys.platform != "win32":
        return None
    try:
        import winreg

        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Microsoft\WindowsUpdate\UX\Settings") as k:
            a = int(winreg.QueryValueEx(k, "ActiveHoursStart")[0])
            b = int(winreg.QueryValueEx(k, "ActiveHoursEnd")[0])
            return a, b
    except Exception:
        return None


def reboot_pending_message(hours=None):
    h = hours if hours is not None else windows_active_hours()
    when = (f"hors de vos heures d'activité ({h[0]} h – {h[1]} h, heure locale)" if h
            else "hors de vos heures d'activité")
    return ("🪟 Windows a installé une mise à jour et va redémarrer l'ordinateur " + when + " : la station sera "
            "interrompue. Pour choisir le moment : redémarrez vous-même entre deux cartes, ou réglez Paramètres › "
            "Windows Update › Options avancées › Heures d'activité. Après le redémarrage, la station est relancée "
            "par Windows si « Redémarrer mes applications » est activé (Paramètres › Comptes › Options de "
            "connexion).")


def register_windows_restart(argv=None):
    """Demande à Windows de relancer la station après un redémarrage pour mise à jour (Restart Manager), pas
    après un plantage (le gardien du lanceur s'en charge). Effet seulement si l'option Windows « Enregistrer
    automatiquement mes applications redémarrables et les redémarrer lorsque je me reconnecte » est active.
    Renvoie la ligne de commande inscrite, ou "" (rien n'est modifié dans les réglages de Windows)."""
    if sys.platform != "win32":
        return ""
    args = [a for a in (sys.argv[1:] if argv is None else argv) if a != "--enfant"]
    if not getattr(sys, "frozen", False):
        args = [str(Path(sys.argv[0]).resolve())] + args
    cmd = " ".join(f'"{a}"' if " " in a or not a else a for a in args)
    try:
        RESTART_NO_CRASH, RESTART_NO_HANG = 1, 2
        hr = ctypes.windll.kernel32.RegisterApplicationRestart(ctypes.c_wchar_p(cmd), RESTART_NO_CRASH | RESTART_NO_HANG)
        return cmd if hr == 0 else ""
    except Exception:
        return ""

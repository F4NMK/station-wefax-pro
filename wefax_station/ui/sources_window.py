"""Fenêtre « Programmes : sources officielles » (Tkinter).

2.15.14 — sortie de hybrid/planner.py : le planificateur télécharge et compare les documents officiels sans
interface ; il demande l'affichage par app.show_sources_window() / app.refresh_sources_window().
"""

from wefax_station.core.errors import note_swallowed
import tkinter as tk

from wefax_station.hybrid import official_sources as OS
from wefax_station.ui.placement import show_over_root


def open_sources_window(app, refresh=True):
    """Fenêtre « Programmes : sources officielles » : état, différences, Accepter / Refuser / Ouvrir."""
    win = getattr(app, "_sources_window", None)
    try:
        if win is None or not win.winfo_exists():
            raise tk.TclError
    except tk.TclError:
        win = tk.Toplevel(app.root)
        win.title("Programmes : sources officielles")
        win.protocol("WM_DELETE_WINDOW", lambda: close_sources_window(app))
        app._sources_window = win
    fill_sources_window(app)
    show_over_root(win, app.root)
    if refresh:
        app.schedule_planner.trigger_web_schedule_sync(manual=True)
    return win

def close_sources_window(app):
    win = getattr(app, "_sources_window", None)
    app._sources_window = None
    try:
        win.destroy()
    except Exception as _exc:
        note_swallowed("ui.sources_window:35", _exc)

def fill_sources_window(app):
    win = getattr(app, "_sources_window", None)
    if win is None:
        return
    for w in win.winfo_children():
        w.destroy()
    root_dir = app.schedule_planner.workspace.root_dir
    st = OS.load_state(root_dir)
    accepted = OS.load_accepted(root_dir)
    head = (
        "Les programmes intégrés au logiciel suffisent pour recevoir sans Internet. Les documents officiels "
        "sont téléchargés en arrière-plan et comparés ; rien n'est modifié sans votre accord.\n"
        f"Dernière tentative : {st.get('last_attempt_utc', 'jamais')[:16].replace('T', ' ')} UTC — "
        + ("en ligne" if st.get("online") else "hors ligne")
        + (f" — échecs : {' ; '.join(st.get('errors') or [])}" if st.get("errors") else "")
        + ("\nProgrammes acceptés : " + ", ".join(
            f"{f} ({v.get('source')}, {str(v.get('accepted_utc', ''))[:10]})" for f, v in accepted.items()
        ) if accepted else "")
    )
    tk.Label(win, text=head, justify="left", wraplength=640, anchor="w").pack(fill="x", padx=10, pady=(10, 6))
    recs = list((st.get("sources") or {}).values())
    if not recs:
        tk.Label(win, text="Aucun document téléchargé pour l'instant.", anchor="w").pack(fill="x", padx=10)
    for r in recs:
        fr = tk.LabelFrame(win, text=f"{r.get('label') or r['id']}")
        fr.pack(fill="x", padx=10, pady=4)
        tk.Label(
            fr,
            text=f"{r['url']}\nTéléchargé le {r['download_utc'][:16].replace('T', ' ')} UTC — "
            f"{max(1, r['size_bytes'] // 1024)} Ko — SHA-256 {r['sha256'][:16]}…",
            justify="left", anchor="w", wraplength=620,
        ).pack(fill="x", padx=6)
        for a in r.get("analyses") or []:
            row = tk.Frame(fr)
            row.pack(fill="x", padx=6, pady=2)
            dec = OS.decision_for(root_dir, r["id"], r["sha256"], a["family"])
            txt = OS.describe_analysis(a) + (f" — décision : {dec}" if dec else "")
            tk.Label(row, text=txt, justify="left", anchor="w", wraplength=440).pack(side="left", fill="x", expand=True)
            if a.get("plausible") and not a.get("conforme") and not dec:
                tk.Button(row, text="Refuser", command=lambda r=r, f=a["family"]: (
                    app.schedule_planner.refuse_source_family(r, f), fill_sources_window(app))).pack(side="right", padx=2)
                tk.Button(row, text=f"Accepter {a['family']}", command=lambda r=r, f=a["family"]: (
                    app.schedule_planner.accept_source_family(r, f), fill_sources_window(app))).pack(side="right", padx=2)
        tk.Button(fr, text="Ouvrir le document", command=lambda r=r: app.schedule_planner.open_source_document(r)).pack(
            anchor="e", padx=6, pady=(0, 4)
        )
    # 2.9.3 — programme observé : créneaux réellement reçus ou restés muets à l'écoute
    obs = getattr(getattr(app, "hybrid_arbiter", None), "observed", None)
    if obs is not None:
        fr = tk.LabelFrame(win, text="Programme observé à votre station (START reçus / créneaux muets)")
        fr.pack(fill="x", padx=10, pady=4)
        lines = []
        for fam in ("DWD", "GYA"):
            recu, muet = obs.summary(fam)
            if recu or muet:
                lines.append(f"{fam} — reçus : {', '.join(recu) or 'aucun'}")
                if muet:
                    lines.append(f"{fam} — muets à l'écoute (jamais reçus) : {', '.join(muet)}")
        sus = obs.suspects()
        if sus:
            lines.append(
                "À vérifier (muets au moins 3 jours, jamais reçus) : "
                + ", ".join(f"{f} {hm}" for f, hm, _d in sus)
                + ". Rien n'est retiré du programme sans vous."
            )
        tk.Label(fr, text="\n".join(lines) or "Pas encore de relevé.", justify="left", anchor="w",
                 wraplength=620).pack(fill="x", padx=6, pady=2)
    bar = tk.Frame(win)
    bar.pack(fill="x", padx=10, pady=8)
    tk.Button(bar, text="Télécharger maintenant", command=lambda: app.schedule_planner.trigger_web_schedule_sync(manual=True)).pack(side="left")
    tk.Button(bar, text="Fermer", command=lambda: close_sources_window(app)).pack(side="right")

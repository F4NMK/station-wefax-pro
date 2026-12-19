"""Placement des fenêtres annexes et des bulles d'aide (2.9.0).

Sous Windows avec plusieurs écrans, les coordonnées peuvent être négatives (écran placé à gauche ou
au-dessus de l'écran principal), et `winfo_screenwidth()` ne donne que la taille de l'écran PRINCIPAL.
Jusqu'en 2.8.9, les positions étaient ramenées dans [0, taille de l'écran principal] : la fenêtre
« À propos » ou une bulle d'aide partait alors sur un autre écran, voire hors de tout écran (constaté le
18/11 sur le poste de F4NMK : application sur l'écran PL2480H, bulle d'aide affichée sur l'écran du
portable, « À propos » invisible).

Règle : on place par rapport à la fenêtre principale, qui est forcément sur un écran visible, et on
reste à l'intérieur de son rectangle. Aucune borne à 0.
"""

from wefax_station.core.errors import note_swallowed


def clamp_into(x, y, w, h, area):
    """Ramène le rectangle (x, y, w, h) à l'intérieur de area = (ax, ay, aw, ah) ; coordonnées négatives
    acceptées. Si la fenêtre est plus grande que la zone, on aligne sur le coin haut-gauche de la zone."""
    ax, ay, aw, ah = area
    x = min(x, ax + aw - w)
    y = min(y, ay + ah - h)
    return max(x, ax), max(y, ay)


def root_area(root):
    """Rectangle (x, y, largeur, hauteur) de la fenêtre principale, en coordonnées écran."""
    root.update_idletasks()
    return root.winfo_rootx(), root.winfo_rooty(), max(1, root.winfo_width()), max(1, root.winfo_height())


def centered_over(root, w, h, vertical=1 / 3):
    """Position (x, y) d'une fenêtre w × h centrée horizontalement sur root, au tiers supérieur."""
    ax, ay, aw, ah = root_area(root)
    x = ax + (aw - w) // 2
    y = ay + int(max(0, ah - h) * vertical)
    return clamp_into(x, y, w, h, (ax, ay, aw, ah))


def work_area(root):
    """2.14.4 — zone utile (barre des tâches exclue) de l'écran qui porte la fenêtre principale.

    Sous Windows : API MonitorFromWindow / GetMonitorInfo (même espace de coordonnées que Tk, écrans à
    coordonnées négatives compris). Ailleurs, ou en cas d'échec : rectangle de la fenêtre principale
    (règle 2.9.0)."""
    try:
        import ctypes
        import sys
        from ctypes import wintypes

        if sys.platform != "win32":
            raise OSError

        class _RECT(ctypes.Structure):
            _fields_ = [("left", ctypes.c_long), ("top", ctypes.c_long), ("right", ctypes.c_long), ("bottom", ctypes.c_long)]

        class _MONITORINFO(ctypes.Structure):
            _fields_ = [("cbSize", wintypes.DWORD), ("rcMonitor", _RECT), ("rcWork", _RECT), ("dwFlags", wintypes.DWORD)]

        user32 = ctypes.windll.user32
        user32.MonitorFromWindow.restype = wintypes.HANDLE
        user32.MonitorFromWindow.argtypes = [wintypes.HWND, wintypes.DWORD]
        user32.GetMonitorInfoW.argtypes = [wintypes.HANDLE, ctypes.POINTER(_MONITORINFO)]
        root.update_idletasks()
        hwnd = int(root.wm_frame(), 16)
        hmon = user32.MonitorFromWindow(hwnd, 2)  # MONITOR_DEFAULTTONEAREST
        mi = _MONITORINFO()
        mi.cbSize = ctypes.sizeof(_MONITORINFO)
        if not hmon or not user32.GetMonitorInfoW(hmon, ctypes.byref(mi)):
            raise OSError
        r = mi.rcWork
        if r.right - r.left < 200 or r.bottom - r.top < 200:
            raise OSError
        return r.left, r.top, r.right - r.left, r.bottom - r.top
    except Exception:
        return root_area(root)


_TITLE_BAR_PX = 32  # barre de titre Windows : la géométrie Tk ne la compte pas dans la hauteur


def _wanted_size(win):
    """Taille voulue : celle fixée par geometry(« LxH ») si elle existe, sinon la taille demandée par le
    contenu. 2.14.4 — jusqu'ici seule winfo_reqwidth() était lue, alors qu'elle vaut quelques pixels pour
    une fenêtre pas encore remplie : la fenêtre (1000 px) était centrée comme si elle était minuscule et
    débordait à droite de l'écran (téléscripteur, capture F4NMK du 28/11)."""
    win.update_idletasks()
    w, h = win.winfo_reqwidth(), win.winfo_reqheight()
    try:
        size = win.geometry().split("+")[0]
        gw, gh = (int(v) for v in size.split("x"))
        if gw > 1 and gh > 1:
            w, h = max(w, gw), max(h, gh)
    except Exception as _exc:
        note_swallowed("ui.placement:92", _exc)
    try:
        if win.winfo_ismapped():
            w, h = max(w, win.winfo_width()), max(h, win.winfo_height())
    except Exception as _exc:
        note_swallowed("ui.placement:97", _exc)
    return w, h


def _has_fixed_size(win):
    """Vrai si la taille de la fenêtre a été fixée (par le programme ou par l'opérateur) : elle diffère alors
    de la taille demandée par son contenu."""
    try:
        win.update_idletasks()
        gw, gh = (int(v) for v in win.geometry().split("+")[0].split("x"))
        return (gw, gh) != (win.winfo_reqwidth(), win.winfo_reqheight())
    except Exception:
        return False


def fit_on_screen(win, root, vertical=1 / 3):
    """Place `win` centrée sur la fenêtre principale, entièrement dans la zone utile de son écran ; si
    elle est plus grande que l'écran, elle est réduite à sa taille. Renvoie (x, y, w, h)."""
    ax, ay, aw, ah = work_area(root)
    w, h = _wanted_size(win)
    resized = False
    if w > aw:
        w, resized = aw, True
    if h > ah - _TITLE_BAR_PX:
        h, resized = max(200, ah - _TITLE_BAR_PX), True
    rx, ry, rw, rh = root_area(root)
    x = rx + (rw - w) // 2
    y = ry + int(max(0, rh - h) * vertical)
    x, y = clamp_into(x, y, w, h + _TITLE_BAR_PX, (ax, ay, aw, ah))
    # 2.15.1 — la taille n'est imposée que si la fenêtre doit être réduite (plus grande que l'écran) ou si
    # elle avait déjà une taille fixée. Imposer la taille d'une fenêtre encore vide la figeait à cette
    # taille : historique des cartes réduit à une colonne étroite (capture F4NMK du 29/11).
    if resized or _has_fixed_size(win):
        win.geometry(f"{w}x{h}+{x}+{y}")
    else:
        win.geometry(f"+{x}+{y}")
    try:
        win._placement_size = (w, h)
    except Exception as _exc:
        note_swallowed("ui.placement:136", _exc)
    try:
        win.minsize(min(win.minsize()[0], w), min(win.minsize()[1], h))
    except Exception as _exc:
        note_swallowed("ui.placement:140", _exc)
    return x, y, w, h, resized


def _recentre_once(win, root, vertical):
    """2.15.1 — Une fois le contenu déployé, la fenêtre a sa vraie taille : on la recentre (une seule fois,
    à l'ouverture) si elle a nettement grandi depuis son placement."""
    try:
        if not win.winfo_exists() or not win.winfo_ismapped():
            return
        pw, ph = getattr(win, "_placement_size", (0, 0))
        w, h = win.winfo_width(), win.winfo_height()
        if w > pw + 40 or h > ph + 40:
            fit_on_screen(win, root, vertical)
        else:
            _recheck(win, root, vertical)
    except Exception as _exc:
        note_swallowed("ui.placement:157", _exc)


def _recheck(win, root, vertical):
    """Contrôle juste après l'ouverture, une fois le contenu déployé : si la fenêtre a grandi et déborde
    de l'écran, on la replace (et la réduit au besoin). Une seule fois à l'ouverture : ensuite,
    l'opérateur peut déplacer la fenêtre où il veut, y compris sur un autre écran."""
    try:
        if not win.winfo_exists() or not win.winfo_ismapped():
            return
        ax, ay, aw, ah = work_area(root)
        x, y = win.winfo_rootx(), win.winfo_rooty()
        w, h = win.winfo_width(), win.winfo_height()
        if x < ax or y < ay or x + w > ax + aw or y + h > ay + ah:
            fit_on_screen(win, root, vertical)
    except Exception as _exc:
        note_swallowed("ui.placement:173", _exc)


def ensure_visible(win, root, vertical=1 / 3):
    """Réouverture d'une fenêtre existante : ne la déplace que si elle déborde de l'écran de l'application
    (sinon elle reste là où l'opérateur l'a laissée)."""
    _recheck(win, root, vertical)
    try:
        win.after(200, lambda: _recheck(win, root, vertical))
    except Exception as _exc:
        note_swallowed("ui.placement:183", _exc)


def show_over_root(win, root, vertical=1 / 3):
    """Place `win` sur l'écran de la fenêtre principale, entièrement visible, l'affiche et la passe au
    premier plan."""
    x, y, _w, _h, _r = fit_on_screen(win, root, vertical)
    try:
        win.deiconify()
        win.lift()
        win.focus_force()
    except Exception as _exc:
        note_swallowed("ui.placement:195", _exc)
    try:
        win.after(200, lambda: _recentre_once(win, root, vertical))
        win.after(900, lambda: _recheck(win, root, vertical))
    except Exception as _exc:
        note_swallowed("ui.placement:200", _exc)
    return x, y


def place_tip(tip, widget, x, y):
    """Bulle d'aide (fenêtre sans bordure) ramenée dans la zone utile de l'écran de l'application."""
    tip.update_idletasks()
    w, h = tip.winfo_reqwidth(), tip.winfo_reqheight()
    area = work_area(widget.winfo_toplevel())
    # 2.14.4 — près du bord droit ou bas : la bulle passe à gauche / au-dessus plutôt que d'être coupée
    ax, ay, aw, ah = area
    if y + h > ay + ah:
        y = widget.winfo_rooty() - h - 4
    x, y = clamp_into(x, y, w, h, area)
    tip.geometry(f"+{x}+{y}")
    return x, y

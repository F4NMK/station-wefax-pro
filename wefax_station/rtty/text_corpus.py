"""Texte qui apprend au modèle de relecture à quoi ressemble un bulletin météo : prose relevée dans les bulletins du DWD reçus du 23 au
30/12/2026 (lignes sans erreur), tournures des tables de traduction, tableaux et groupes chiffrés FICTIFS (mise en page seulement)."""
import re

PROSE = """\
GERMAN BIGHT, WESTERN AND SOUTHERN BALTIC.
GERMAN BIGHT:
W TO SW 7 LATER.
WESTERN BALTIC:
NO WARNING.
SOUTHERN BALTIC:
COASTAL AREA WARNINGS:
STARKWIND-, STURM- UND ORKANWARNUNGEN FUER DEUTSCHE KUESTEN.
OSTFRIESISCHE KUESTE:
ELBMUENDUNG:
SEEGEBIET HELGOLAND:
ELBE VON HAMBURG BIS CUXHAVEN:
AMTLICHE AUFHEBUNG / MELDUNG DES SEEWETTERDIENSTES HAMBURG
FUER DIE DEUTSCHE OSTSEEKUESTE BESTEHT KEINE STARKWIND-, STURM- ODER
ORKANWARNUNG.
SEEWETTERDIENST HAMBURG
IRMINGER SEA MOVES TOWARDS EAST GREENLAND WHILE WEAKENING.
AN ASSOCIATED TROUGH, WEST OF THE BAY OF BISCAY, MOVES
ACROSS SCOTLAND TO THE NORWEGIAN SEA.
WODL45 EDZW 231500
GENERAL SYNOPTIC SITUATION:
WITH GUSTS OF UP TO 11 BFT, ARE EXPECTED LOCALLY IN THE
OVER THE IONIAN AND LIBYAN SEAS, AS WELL AS THE AEGEAN
DWD FORECAST OF WE/23/12.2026 00 UTC:
FEMM74 EDZW 230600
VALID UNTIL SUNDAY:
OVERNIGHT. ON SUNDAY, THE MISTRAL WILL RETURN WITH WINDS
TO NORTHWESTERLY WINDS, REACHING 7 BFT AT TIMES,
DECREASING TOWARDS SUNDAY. IN THE NORTHERN AEGEAN,
INITIALLY NORTHEASTERLY WINDS OF UP TO 7 BFT IN PLACES,
LATER VEERING NORTH AND SPREADING ACROSS CRETE, WITH WAVES
UP TO 4 M AT TIMES AROUND CRETE. TOWARDS SUNDAY, PARTLY
NEAR-GALE-FORCE WINDS IN THE EASTERN MEDITERRANEAN,
INITIALLY FROM SOUTHWEST AND LATER FROM WEST TO NORTHWEST.
TODAY AND OVER THE NEXT FEW DAYS, THERE WILL BE SOME
SEVERE THUNDERSTORMS IN THE CENTRAL AND EASTERN
DWD FORECAST OF SA/26/12.2026 00 UTC:
FEMM74 EDZW 260600
ISSUED AT 26.12.2026 13:40 UTC
211240 UTC DEZ 26
NAUTISCHE WARNNACHRICHT NR. 666
DREI KARDINALTONNEN WURDEN AUSGEBRACHT:
'NC4 N1' AUF 54-06,06N 006-45,87E,
DWD FORECAST ON SU/27/12.2026 00 UTC:
FEMM74 EDZW 270600
MEDIUM RANGE - WEATHER AND SEA BULLETIN FOR THE MEDITERRANEAN SEA
CURRENTLY NOT AVAILABLE
DWD FORECAST OF SU/27/12.2026 00 UTC:
FQMM79 EDZW 251800
ISSUED BY MARINE WEATHER SERVICE HAMBURG
OESTLICH FEHMARN BIS RUEGEN:
OESTLICH RUEGEN:
NAVIGATIONAL WARNING NO. 663
WODL45 EDZW 290600
W 7, CEASING SOON.
FUER DIE DEUTSCHE NORDSEEKUESTE
HERAUSGEGEBEN AM DIENSTAG, DEN 29.12.2026 UM 03:30 UHR GZ
NORDFRIESISCHE KUESTE:
AMTLICHE STARKWIND-WARNUNG DES SEEWETTERDIENSTES HAMBURG
FUER DIE DEUTSCHE OSTSEEKUESTE
FLENSBURG BIS FEHMARN:
CONTACT:
D 20359 HAMBURG
MEDIUM RANGE - WEATHER AND SEA BULLETIN FOR THE EASTERN ATLANTIC
291515 UTC DEZ 26
NAUTISCHE WARNNACHRICHT NR. 680
101030 UTC DEZ 26
NAUTISCHE WARNNACHRICHT NR. 657
NAVIGATIONAL WARNING NO. 657
NAUTISCHE WARNNACHRICHT NR. 643
DEUTSCHE BUCHT.
NAVIGATIONAL WARNING NO. 643
GERMAN BIGHT.
--- MEANS NOT AVAILABLE.
FEAE75 EDZW 300600
SEA. PLEASE PAY ATTENTION TO LOCAL WARNINGS.
FEMM74 EDZW 240600
STRONG WIND, GALE AND STORM WARNINGS FOR SEA AREAS:
FUER DIE DEUTSCHE NORDSEEKUESTE BESTEHT KEINE STARKWIND-, STURM- ODER
WEATHER AND SEA BULLETIN NORTH ATLANTIC
A HIGH 1041 OVER NORTHERN GERMANY MOVES TO THE CZECH
REPUBLIC. A BROAD RIDGE EXTENDING TO THE BALKANS REMAINS
LARGELY UNCHANGED. A HIGH 1030 AT 44 NORTH 38 WEST MOVES
TOWARDS THE SEA AREA NORTHWEST OF IRELAND WHILE
INTENSIFYING. A LOW 987 OVER THE NORTHERN PART OF THE
WODL45 EDZW 270900
SW TO W 7 LATER.
HERAUSGEGEBEN AM SONNTAG, DEN 27.12.2026 UM 07:20 UHR GZ
FINNISH ICE REPORT 27.12.2026
THE ICE IN THE BAY OF BOTHNIA IS
HERAUSGEGEBEN AM SONNTAG, DEN 27.12.2026 UM 10:25 UHR GZ
WEATHER AND SEA BULLETIN FOR THE MEDITERRANEAN SEA
ISSUED BY MARINE WEATHER SERVICE HAMBURG 27.12.2026, 15 UTC:
FQMM79 EDZW 270600
WODL45 EDZW 280900
HERAUSGEGEBEN AM MONTAG, DEN 28.12.2026 UM 09:30 UHR GZ
WODL45 EDZW 290900
HERAUSGEGEBEN AM MONTAG, DEN 28.12.2026 UM 21:05 UHR GZ
ZCZC 001
NNNN
NIL
RYRYRYRYRYRYRYRYRYRYRYRY
CQ CQ CQ DE DDK2 DDH7 DDK9
FREQUENCIES  4583 KHZ   7646 KHZ   10100.8 KHZ
NO WARNINGS IN FORCE
KEINE WARNUNGEN IN KRAFT
WEATHER AND SEA BULLETIN FOR THE WESTERN EUROPEAN SEA AREAS
WEATHER AND SEA BULLETIN FOR THE EASTERN MEDITERRANEAN SEA
"""


def synthetique(seed=5, lignes=900):
    '''Tableaux fictifs : tous les jours, directions, forces à parts égales. Le modèle apprend la mise en page, pas une situation météo.'''
    import random
    from wefax_station.weather.rtty_repair import KNOWN_POINTS, OTHER_POINTS
    r = random.Random(seed); out = []
    pts = [(n, a, b) for n, (a, b) in KNOWN_POINTS.items()] + list(OTHER_POINTS)
    langs = ((['MO','TU','WE','TH','FR','SA','SU'], ['N','NE','E','SE','S','SW','W','NW'], 'SST'), (['MO','DI','MI','DO','FR','SA','SO'], ['N','NO','O','SO','S','SW','W','NW'], 'WT'))
    two = lambda a: str(a) if r.random() < .4 else f'{a}-{a+1}'
    while len(out) < lignes:
        nm, a, b = r.choice(pts); J, D, w = langs[r.random() < .3]; fin = r.choice(['//', '       //'])
        out += ['', f"{nm} ({abs(a):.1f}{'N' if a>=0 else 'S'} {abs(b):5.1f}{'E' if b>=0 else 'W'}) {w}: {r.randint(0,29):2d} C"]
        d, dt, h, st = r.randint(0,6), r.randint(1,22), r.choice((0,6,12,18)), r.choice((6,12))
        for _ in range(r.randint(7,10)):
            i = r.randint(0,7); di = D[i] if r.random() < .4 else D[i]+'-'+D[(i+1)%8]
            bf = r.randint(0,9); g = two(bf+2) if bf >= 5 or r.random() < .15 else ''
            sea = r.randint(0,18)/2; s = f'{sea:.1f}' if sea % 1 else f'{int(sea)} '
            wx = r.choice(['']*7+['SH','TS','FG','RAIN']); z = f' {wx:<6} //' if len(fin) > 2 else ' //'
            out.append(f"{J[d]} {dt:2d}. {h:02d}Z: {di:<5}{two(bf) if bf else '0-2':>5}{g:>6}{s:>5} M{z}")
            h += st
            if h >= 24: h -= 24; d = (d+1) % 7; dt += 1
    return out


def groupes(seed=9, n=60):
    """Messages chiffrés (SYNOP, SHIP) fictifs : la mise en page seulement."""
    import random
    r = random.Random(seed); out = []
    for _ in range(n):
        out.append(r.choice(["AAXX ", "BBXX", ""]) + " ".join(f"{r.randint(0,99999):05d}" for _ in range(r.randint(5, 11))) + r.choice(["", "="]))
    return out


def phrases():
    """Tournures météo EN et DE des tables de traduction du programme."""
    from wefax_station.weather import marine_translate as EN, marine_translate_de as DE
    s = set()
    for mod in (EN, DE):
        for nom, v in vars(mod).items():
            if nom.startswith('__') or not isinstance(v, (dict, tuple, list, set, frozenset)): continue
            for it in (v.keys() if isinstance(v, dict) else v):
                if isinstance(it, str) and re.fullmatch(r"[A-Z][A-Z ,.'/-]{2,60}", it.upper()): s.add(it.upper())
    return sorted(s)


def full_corpus():
    """Prose, tournures, groupes chiffrés, tableaux : environ 100 000 signes, modèle prêt en 1 à 2 s."""
    return "\n".join([PROSE] + phrases() + groupes() + synthetique())

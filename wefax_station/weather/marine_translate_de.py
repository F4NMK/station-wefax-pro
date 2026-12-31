"""Traduction hors ligne des bulletins météo marine du DWD en ALLEMAND vers le français (2.14.6).

Le DWD diffuse en allemand : le programme 2 (DDH47, DDH9, DDH8 : Seewetterbericht Nord- und Ostsee,
Nordatlantik, Mittelmeer) et, sur le programme 1 (DDH7, DDK9), les avis côtiers officiels (« Amtliche
Starkwind-Warnung … für die deutsche Nordseeküste »). Le vocabulaire est restreint et très codifié : la
traduction se fait par expressions et par motifs (direction + force, rafales, état de la mer, visibilité).

Mêmes règles de sûreté que pour l'anglais (marine_translate.py) :
* les nombres, heures, positions et groupes chiffrés ne sont jamais modifiés ;
* un mot inconnu RESTE EN MAJUSCULES dans sa langue d'origine : rien n'est deviné ;
* les tableaux de prévisions ponctuelles sont réécrits par marine_translate (jours allemands compris).

Vocabulaire nautique français : « virant » = le vent tourne dans le sens des aiguilles d'une montre
(rechtdrehend), « reculant » = en sens inverse (rückdrehend).
"""

import re

# ------------------------------------------------------------------------------ directions
DIR = {
    "NORDNORDOST": "nord-nord-est",
    "OSTNORDOST": "est-nord-est",
    "OSTSUEDOST": "est-sud-est",
    "SUEDSUEDOST": "sud-sud-est",
    "SUEDSUEDWEST": "sud-sud-ouest",
    "WESTSUEDWEST": "ouest-sud-ouest",
    "WESTNORDWEST": "ouest-nord-ouest",
    "NORDNORDWEST": "nord-nord-ouest",
    "NORDOST": "nord-est",
    "SUEDOST": "sud-est",
    "SUEDWEST": "sud-ouest",
    "NORDWEST": "nord-ouest",
    "NORD": "nord",
    "OST": "est",
    "SUED": "sud",
    "WEST": "ouest",
}
_WARDS = {  # « OSTWAERTS » = vers l'est
    "NORDOST": "le nord-est",
    "SUEDOST": "le sud-est",
    "SUEDWEST": "le sud-ouest",
    "NORDWEST": "le nord-ouest",
    "NORD": "le nord",
    "OST": "l'est",
    "SUED": "le sud",
    "WEST": "l'ouest",
}
_PART = {  # « IM NORDTEIL », « NOERDLICHE NORDSEE »
    "NORD": "nord",
    "SUED": "sud",
    "OST": "est",
    "WEST": "ouest",
    "NORDOST": "nord-est",
    "NORDWEST": "nord-ouest",
    "SUEDOST": "sud-est",
    "SUEDWEST": "sud-ouest",
}

# ------------------------------------------------------------------------------ zones et lieux
# zones des bulletins (titres de rubrique) : traduites telles quelles
ZONES = {
    # côtes allemandes (avis côtiers)
    "NORDFRIESISCHE KUESTE": "côte de Frise du Nord",
    "OSTFRIESISCHE KUESTE": "côte de Frise orientale",
    "ELBMUENDUNG": "estuaire de l'Elbe",
    "WESERMUENDUNG": "estuaire de la Weser",
    "JADE UND WESER": "Jade et Weser",
    "SEEGEBIET HELGOLAND": "zone de Heligoland",
    "ELBE VON HAMBURG BIS CUXHAVEN": "Elbe, de Hambourg à Cuxhaven",
    "ELBE VON HAMBURG BIS CUHAVEN": "Elbe, de Hambourg à Cuxhaven",
    "FLENSBURG BIS FEHMARN": "de Flensburg à Fehmarn",
    "OESTLICH FEHMARN BIS RUEGEN": "de l'est de Fehmarn à Rügen",
    "OESTLICH RUEGEN": "à l'est de Rügen",
    "KIELER BUCHT": "baie de Kiel",
    "MECKLENBURGER BUCHT": "baie de Mecklembourg",
    "POMMERSCHE BUCHT": "baie de Poméranie",
    "DEUTSCHE NORDSEEKUESTE": "côte allemande de la mer du Nord",
    "DEUTSCHE OSTSEEKUESTE": "côte allemande de la Baltique",
    "DEUTSCHE KUESTEN": "côtes allemandes",
    "NORDSEEKUESTE": "côte de la mer du Nord",
    "OSTSEEKUESTE": "côte de la Baltique",
    # mer du Nord et Baltique (Seewetterbericht)
    "DEUTSCHE BUCHT": "baie Allemande",
    "SUEDWESTLICHE NORDSEE": "sud-ouest de la mer du Nord",
    "NORDWESTLICHE NORDSEE": "nord-ouest de la mer du Nord",
    "SUEDOESTLICHE NORDSEE": "sud-est de la mer du Nord",
    "NORDOESTLICHE NORDSEE": "nord-est de la mer du Nord",
    "NOERDLICHE NORDSEE": "nord de la mer du Nord",
    "SUEDLICHE NORDSEE": "sud de la mer du Nord",
    "OESTLICHE NORDSEE": "est de la mer du Nord",
    "WESTLICHE NORDSEE": "ouest de la mer du Nord",
    "ZENTRALE NORDSEE": "centre de la mer du Nord",
    "BELTE UND SUND": "Belts et Sund",
    "WESTLICHE OSTSEE": "Baltique occidentale",
    "SUEDLICHE OSTSEE": "sud de la Baltique",
    "SUEDOESTLICHE OSTSEE": "sud-est de la Baltique",
    "OESTLICHE OSTSEE": "est de la Baltique",
    "ZENTRALE OSTSEE": "centre de la Baltique",
    "NOERDLICHE OSTSEE": "nord de la Baltique",
    "RIGAISCHER MEERBUSEN": "golfe de Riga",
    "RIGAER BUCHT": "golfe de Riga",
    "FINNISCHER MEERBUSEN": "golfe de Finlande",
    "BOTTENSEE": "mer de Botnie",
    "BOTTENWIEK": "baie de Botnie",
    "ALANDSEE": "mer d'Åland",
    "SKAGERRAK": "Skagerrak",
    "KATTEGAT": "Kattegat",
    # Atlantique et Manche
    "ENGLISCHER KANAL OSTTEIL": "Manche orientale",
    "ENGLISCHER KANAL WESTTEIL": "Manche occidentale",
    "ENGLISCHER KANAL": "Manche",
    "IRISCHE SEE": "mer d'Irlande",
    "BISKAYA": "golfe de Gascogne",
    "NOERDLICHER NORDATLANTIK": "nord de l'Atlantique Nord",
    "SUEDLICHER NORDATLANTIK": "sud de l'Atlantique Nord",
    "NORDATLANTIK": "Atlantique Nord",
    "NORDMEER": "mer de Norvège",
    "EUROPAEISCHES NORDMEER": "mer de Norvège",
    # Méditerranée
    "WESTLICHES MITTELMEER": "Méditerranée occidentale",
    "OESTLICHES MITTELMEER": "Méditerranée orientale",
    "ZENTRALES MITTELMEER": "Méditerranée centrale",
    "MITTELMEER": "Méditerranée",
    "LIGURISCHES MEER": "mer Ligure",
    "TYRRHENISCHES MEER": "mer Tyrrhénienne",
    "IONISCHES MEER": "mer Ionienne",
    "SCHWARZES MEER": "mer Noire",
    "ADRIA": "Adriatique",
    "AEGAEIS": "mer Égée",
    "BALEAREN": "Baléares",
    "LOEWENGOLF": "golfe du Lion",
    "GOLF VON LION": "golfe du Lion",
    "STRASSE VON GIBRALTAR": "détroit de Gibraltar",
    "STRASSE VON SIZILIEN": "canal de Sicile",
    "STRASSE VON BONIFACIO": "bouches de Bonifacio",
    "ALBORANSEE": "mer d'Alboran",
    "NORDSEE": "mer du Nord",
    "OSTSEE": "Baltique",
}
PLACES = {
    "NORDNORWEGEN": "le nord de la Norvège",
    "SUEDNORWEGEN": "le sud de la Norvège",
    "MITTELNORWEGEN": "le centre de la Norvège",
    "NORWEGEN": "la Norvège",
    "SUEDSCHWEDEN": "le sud de la Suède",
    "NORDSCHWEDEN": "le nord de la Suède",
    "SCHWEDEN": "la Suède",
    "SKANDINAVIEN": "la Scandinavie",
    "FINNLAND": "la Finlande",
    "DAENEMARK": "le Danemark",
    "POLEN": "la Pologne",
    "BALTIKUM": "les pays baltes",
    "RUSSLAND": "la Russie",
    "WEISSRUSSLAND": "la Biélorussie",
    "UKRAINE": "l'Ukraine",
    "ISLAND": "l'Islande",
    "GROENLAND": "le Groenland",
    "IRLAND": "l'Irlande",
    "SCHOTTLAND": "l'Écosse",
    "ENGLAND": "l'Angleterre",
    "GROSSBRITANNIEN": "la Grande-Bretagne",
    "BRITISCHE INSELN": "les îles Britanniques",
    "BRITISCHEN INSELN": "les îles Britanniques",
    "FAEROER": "les Féroé",
    "SHETLANDINSELN": "les Shetland",
    "SHETLANDS": "les Shetland",
    "NIEDERLANDE": "les Pays-Bas",
    "BELGIEN": "la Belgique",
    "BENELUX": "le Benelux",
    "NORDDEUTSCHLAND": "le nord de l'Allemagne",
    "SUEDDEUTSCHLAND": "le sud de l'Allemagne",
    "DEUTSCHLAND": "l'Allemagne",
    "FRANKREICH": "la France",
    "SPANIEN": "l'Espagne",
    "IBERISCHE HALBINSEL": "la péninsule Ibérique",
    "PORTUGAL": "le Portugal",
    "ITALIEN": "l'Italie",
    "NORDITALIEN": "le nord de l'Italie",
    "SUEDITALIEN": "le sud de l'Italie",
    "GRIECHENLAND": "la Grèce",
    "TUERKEI": "la Turquie",
    "BALKAN": "les Balkans",
    "ALPEN": "les Alpes",
    "PYRENAEEN": "les Pyrénées",
    "KORSIKA": "la Corse",
    "SARDINIEN": "la Sardaigne",
    "SIZILIEN": "la Sicile",
    "KRETA": "la Crète",
    "ZYPERN": "Chypre",
    "MALTA": "Malte",
    "AZOREN": "les Açores",
    "KANAREN": "les Canaries",
    "KANARISCHE INSELN": "les Canaries",
    "MADEIRA": "Madère",
    "NORDAFRIKA": "l'Afrique du Nord",
    "MAROKKO": "le Maroc",
    "ALGERIEN": "l'Algérie",
    "TUNESIEN": "la Tunisie",
    "LIBYEN": "la Libye",
    "AEGYPTEN": "l'Égypte",
    "MITTELEUROPA": "l'Europe centrale",
    "WESTEUROPA": "l'Europe de l'Ouest",
    "OSTEUROPA": "l'Europe de l'Est",
    "NORDEUROPA": "l'Europe du Nord",
    "SUEDEUROPA": "l'Europe du Sud",
    "SUEDOSTEUROPA": "l'Europe du Sud-Est",
    "HAMBURG": "Hambourg",
    "HELGOLAND": "Heligoland",
    "CUXHAVEN": "Cuxhaven",
    "RUEGEN": "Rügen",
    "FEHMARN": "Fehmarn",
}

# ------------------------------------------------------------------------------ expressions
PHRASES = {
    # en-têtes et avis
    "SEEWETTERBERICHT FUER DEN NOERDLICHEN NORDATLANTIK": "bulletin météo marine pour le nord de l'Atlantique Nord",
    "SEEWETTERBERICHT FUER DEN SUEDLICHEN NORDATLANTIK": "bulletin météo marine pour le sud de l'Atlantique Nord",
    "SEEWETTERBERICHT FUER DAS WESTLICHE MITTELMEER": "bulletin météo marine pour la Méditerranée occidentale",
    "SEEWETTERBERICHT FUER DAS OESTLICHE MITTELMEER": "bulletin météo marine pour la Méditerranée orientale",
    "SEEWETTERBERICHT FUER DAS MITTELMEER": "bulletin météo marine pour la Méditerranée",
    "SEEWETTERBERICHT FUER NORD- UND OSTSEE": "bulletin météo marine pour la mer du Nord et la Baltique",
    "SEEWETTERBERICHT": "bulletin météo marine",
    "MITTELFRISTIGER SEEWETTERBERICHT": "bulletin météo marine à moyenne échéance",
    "HERAUSGEGEBEN VOM SEEWETTERDIENST HAMBURG": "émis par le service météorologique maritime de Hambourg",
    "DES SEEWETTERDIENSTES HAMBURG": "du service météorologique maritime de Hambourg",
    "SEEWETTERDIENST HAMBURG": "service météorologique maritime de Hambourg",
    "DEUTSCHER WETTERDIENST": "service météorologique allemand (DWD)",
    "HERAUSGEGEBEN AM": "émis le",
    "HERAUSGEGEBEN UM": "émis à",
    "HERAUSGEGEBEN": "émis",
    "AUSGEGEBEN AM": "émis le",
    "AUSGEGEBEN UM": "émis à",
    "WINDSTAERKE BEAUFORT, WELLENHOEHE METER": "force du vent en Beaufort, hauteur des vagues en mètres",
    "WINDSTAERKE": "force du vent",
    "WELLENHOEHE": "hauteur des vagues",
    "STARKWIND-, STURM- UND ORKANWARNUNGEN": "avis de grand frais, de tempête et d'ouragan",
    "STARKWIND- UND STURMWARNUNGEN": "avis de grand frais et de tempête",
    "STARKWIND STURMWARNUNGEN": "avis de grand frais et de tempête",
    "AMTLICHE AUFHEBUNG / MELDUNG": "LEVÉE OFFICIELLE D'AVIS",
    "AMTLICHE AUFHEBUNG": "LEVÉE OFFICIELLE D'AVIS",
    "BESTEHT KEINE STARKWIND-, STURM- ODER ORKANWARNUNG": ": aucun avis de grand frais, de tempête ou d'ouragan",
    "AMTLICHE STARKWIND-WARNUNG": "AVIS OFFICIEL DE GRAND FRAIS",
    "AMTLICHE STARKWINDWARNUNG": "AVIS OFFICIEL DE GRAND FRAIS",
    "AMTLICHE STURMWARNUNG": "AVIS OFFICIEL DE TEMPÊTE",
    "AMTLICHE SCHWERE STURMWARNUNG": "AVIS OFFICIEL DE FORTE TEMPÊTE",
    "AMTLICHE ORKANWARNUNG": "AVIS OFFICIEL D'OURAGAN",
    "AMTLICHE BOEEN-WARNUNG": "AVIS OFFICIEL DE RAFALES",
    "AMTLICHE BOEENWARNUNG": "AVIS OFFICIEL DE RAFALES",
    "AMTLICHE WARNUNG": "AVIS OFFICIEL",
    "SCHWERE STURMWARNUNG": "AVIS DE FORTE TEMPÊTE",
    "STARKWINDWARNUNG": "AVIS DE GRAND FRAIS",
    "STARKWIND-WARNUNG": "AVIS DE GRAND FRAIS",
    "STURMWARNUNG": "AVIS DE TEMPÊTE",
    "ORKANWARNUNG": "AVIS D'OURAGAN",
    "BOEEN-WARNUNG": "AVIS DE RAFALES",
    "BOEENWARNUNG": "AVIS DE RAFALES",
    "STARKWINDWARNUNGEN": "avis de grand frais",
    "STURMWARNUNGEN": "avis de tempête",
    "ORKANWARNUNGEN": "avis d'ouragan",
    "KEINE WARNUNGEN IN KRAFT": "aucun avis en vigueur",
    "KEINE WARNUNG": "aucun avis en vigueur",
    "KEINE WARNUNGEN": "aucun avis en vigueur",
    "WARNUNG AUFGEHOBEN": "avis levé",
    "WARNUNGEN AUFGEHOBEN": "avis levés",
    "WARNUNGEN GUELTIG AB": "avis en vigueur à partir de",
    "GUELTIG BIS": "valable jusqu'à",
    "GUELTIG AB": "valable à partir de",
    "NAUTISCHE WARNNACHRICHT NR.": "avertissement de navigation n°",
    "NAUTISCHE WARNNACHRICHT": "avertissement de navigation",
    "WARNNACHRICHT": "avertissement",
    "WARNUNGEN": "avis",
    "WARNUNG": "avis",
    "AUFGEHOBEN": "levé",
    "ANMERKUNG": "remarque",
    "SEEGEBIETE": "zones maritimes",
    "SEEGEBIET": "zone maritime",
    "GEBIETE": "zones",
    "GEBIET": "zone",
    # rubriques
    "WETTERLAGE": "situation météorologique",
    "VORHERSAGEN": "prévisions",
    "VORHERSAGE": "prévision",
    "AUSSICHTEN": "tendance ultérieure",
    "BEOBACHTUNGEN": "observations",
    "STATIONSMELDUNGEN": "observations des stations",
    "MOMENTAN NICHT VERFUEGBAR": "momentanément indisponible",
    "NICHT VERFUEGBAR": "indisponible",
    # synoptique
    "STURMTIEF": "dépression tempétueuse",
    "ORKANTIEF": "dépression avec vents de force ouragan",
    "RANDTIEF": "dépression secondaire",
    "TEILTIEF": "dépression secondaire",
    "TIEFDRUCKGEBIET": "dépression",
    "TIEFDRUCKRINNE": "talweg",
    "TIEFAUSLAEUFER": "talweg",
    "HOCHDRUCKGEBIET": "anticyclone",
    "HOCHDRUCKBRUECKE": "dorsale",
    "HOCHKEIL": "dorsale",
    "ZWISCHENHOCH": "dorsale passagère",
    "TROG": "talweg",
    "KALTFRONT": "front froid",
    "WARMFRONT": "front chaud",
    "OKKLUSION": "occlusion",
    "FRONTENSYSTEM": "système frontal",
    "AUSLAEUFER": "prolongement",
    "WENIG AENDERND": "peu changeant",
    "WENIG VERLAGERND": "peu mobile",
    "KAUM VERLAGERND": "presque stationnaire",
    "ORTSFEST": "stationnaire",
    "SICH ABSCHWAECHEND": "s'affaiblissant",
    "ABSCHWAECHEND": "s'affaiblissant",
    "SICH AUFFUELLEND": "se comblant",
    "AUFFUELLEND": "se comblant",
    "SICH VERTIEFEND": "se creusant",
    "VERTIEFEND": "se creusant",
    "SICH VERSTAERKEND": "se renforçant",
    "VERSTAERKEND": "se renforçant",
    "SICH AUFLOESEND": "se dissipant",
    "AUFLOESEND": "se dissipant",
    "SICH AUSWEITEND": "s'étendant",
    "UNTER ABSCHWAECHUNG": "en s'affaiblissant",
    "UNTER VERTIEFUNG": "en se creusant",
    "ZIEHT": "se déplace",
    "ZIEHEND": "se déplaçant",
    "VERLAGERT SICH": "se décale",
    "VERLAGERND": "se décalant",
    "WANDERT": "se déplace",
    "SCHWAECHT SICH AB": "s'affaiblit",
    "FUELLT SICH AUF": "se comble",
    "VERTIEFT SICH": "se creuse",
    "BLEIBT": "reste",
    "ERREICHT": "atteint",
    "UEBERQUERT": "traverse",
    "GREIFT AUF": "gagne",
    "LIEGT": "se trouve",
    "BESTIMMT": "détermine",
    "WETTER": "temps",
    # vent
    "DABEI": "avec",
    "SCHWERE STURMBOEEN": "rafales de forte tempête (force 10)",
    "ORKANARTIGE BOEEN": "rafales de force 11",
    "ORKANBOEEN": "rafales d'ouragan (force 12)",
    "STURMBOEEN": "rafales de tempête (force 9)",
    "SCHAUERBOEEN": "rafales sous averses",
    "GEWITTERBOEEN": "rafales d'orage",
    "BOEEN": "rafales",
    "BOEN": "rafales",
    "UMLAUFEND": "variable",
    "SCHWACHWINDIG": "vent faible",
    "STARKWIND": "grand frais",
    "SCHWERER STURM": "forte tempête",
    "ORKANARTIGER STURM": "violente tempête",
    "ORKAN": "ouragan",
    "STURM": "tempête",
    "ZUNEHMEND": "se renforçant",
    "ABNEHMEND": "faiblissant",
    "AUFFRISCHEND": "fraîchissant",
    "ABFLAUEND": "mollissant",
    "NACHLASSEND": "mollissant",
    "RECHTDREHEND": "virant",
    "RUECKDREHEND": "reculant",
    "DREHEND": "tournant",
    "WIND": "vent",
    "WINDE": "vents",
    # mer, visibilité, temps
    "SEEGANG": "mer",
    "DUENUNG": "houle",
    "WELLEN": "vagues",
    "SICHT GUT": "visibilité bonne",
    "SICHT MITTEL": "visibilité moyenne",
    "SICHT MAESSIG": "visibilité médiocre",
    "SICHT SCHLECHT": "visibilité mauvaise",
    "SICHT SEHR SCHLECHT": "visibilité très mauvaise",
    "SICHT": "visibilité",
    "GEFRIERENDER REGEN": "pluie verglaçante",
    "GEFRIERENDER SPRUEHREGEN": "bruine verglaçante",
    "SCHNEEREGEN": "pluie et neige mêlées",
    "REGENSCHAUER": "averses de pluie",
    "SCHNEESCHAUER": "averses de neige",
    "GRAUPELSCHAUER": "averses de grésil",
    "SCHAUER": "averses",
    "GEWITTER": "orages",
    "NIESELREGEN": "bruine",
    "SPRUEHREGEN": "bruine",
    "REGEN": "pluie",
    "SCHNEEFALL": "chutes de neige",
    "SCHNEE": "neige",
    "GRAUPEL": "grésil",
    "HAGEL": "grêle",
    "NEBELBAENKE": "bancs de brouillard",
    "NEBELFELDER": "bancs de brouillard",
    "NEBEL": "brouillard",
    "DUNST": "brume",
    "VEREISUNG": "givrage",
    "EISGANG": "glaces dérivantes",
    "EIS": "glace",
    # quand, où, comment
    "BIS MORGEN FRUEH": "jusqu'à demain matin",
    "BIS MORGEN ABEND": "jusqu'à demain soir",
    "BIS MORGEN MITTAG": "jusqu'à demain midi",
    "BIS HEUTE ABEND": "jusqu'à ce soir",
    "BIS HEUTE NACHT": "jusqu'à cette nuit",
    "MORGEN FRUEH": "demain matin",
    "MORGEN ABEND": "demain soir",
    "MORGEN MITTAG": "demain midi",
    "MORGEN": "demain",
    "UEBERMORGEN": "après-demain",
    "HEUTE ABEND": "ce soir",
    "HEUTE NACHT": "cette nuit",
    "HEUTE": "aujourd'hui",
    "IN DER NACHT": "dans la nuit",
    "NACHTS": "la nuit",
    "TAGSUEBER": "en journée",
    "ABENDS": "le soir",
    "VORMITTAGS": "en matinée",
    "NACHMITTAGS": "l'après-midi",
    "MITTAGS": "vers midi",
    "FRUEH": "tôt",
    "STUNDEN": "heures",
    "ANFANGS": "d'abord",
    "ZUNAECHST": "d'abord",
    "SPAETER": "plus tard",
    "DANACH": "ensuite",
    "DANN": "puis",
    "ZEITWEISE": "par moments",
    "VORUEBERGEHEND": "temporairement",
    "OERTLICH": "localement",
    "STRICHWEISE": "par endroits",
    "GEBIETSWEISE": "par endroits",
    "VEREINZELT": "isolé(e)s",
    "EINZELNE": "quelques",
    "HAEUFIG": "fréquent(e)s",
    "ALLMAEHLICH": "progressivement",
    "LANGSAM": "lentement",
    "RASCH": "rapidement",
    "SCHNELL": "rapidement",
    "STARK": "fort",
    "STARKE": "forts",
    "SCHWACH": "faible",
    "SCHWACHE": "faibles",
    "MAESSIG": "modéré",
    "MAESSIGE": "modérés",
    "FRISCH": "frais",
    "KUESTENNAH": "près des côtes",
    "VOR DER KUESTE": "au large de la côte",
    "KUESTEN": "côtes",
    "KUESTE": "côte",
    "IM NORDEN": "au nord",
    "IM SUEDEN": "au sud",
    "IM OSTEN": "à l'est",
    "IM WESTEN": "à l'ouest",
    "NORDTEIL": "partie nord",
    "SUEDTEIL": "partie sud",
    "OSTTEIL": "partie est",
    "WESTTEIL": "partie ouest",
    "ALLGEMEIN": "en général",
    "UEBERWIEGEND": "surtout",
    "MEIST": "le plus souvent",
    "SONST": "ailleurs",
    "AUCH": "aussi",
    "NOCH": "encore",
    "ETWAS": "un peu",
    "UNVERAENDERT": "inchangé",
    "KEINE": "aucun",
    "UEBER": "sur",
    "UNTER": "sous",
    "ZWISCHEN": "entre",
    "VOR": "au large de",
    "BEI": "près de",
    "MIT": "avec",
    "OHNE": "sans",
    "NACH": "vers",
    "AUS": "de",
    "VON": "de",
    "VOM": "du",
    "BIS": "jusqu'à",
    "UND": "et",
    "ODER": "ou",
    "SOWIE": "ainsi que",
    "FUER": "pour",
    "AB": "à partir de",
    "UM": "vers",
    "AM": "le",
    "IM": "dans le",
    "IN": "en",
    "ZUM": "vers le",
    "ZUR": "vers la",
    "NR.": "n°",
    "UHR GZ": "h (heure légale allemande)",
    "UHR": "h",
    "BEAUFORT": "Beaufort",
    "METER": "m",
}
_DAYS = {
    "MONTAG": "lundi",
    "DIENSTAG": "mardi",
    "MITTWOCH": "mercredi",
    "DONNERSTAG": "jeudi",
    "FREITAG": "vendredi",
    "SAMSTAG": "samedi",
    "SONNABEND": "samedi",
    "SONNTAG": "dimanche",
}
_ARTICLES = ("DER", "DIE", "DAS", "DEN", "DEM", "DES", "EIN", "EINE", "EINEN", "EINEM", "EINER", "EINES")

# mots qui signent un texte allemand (détection de la langue d'un paragraphe)
MARKERS_DE = {
    "UND", "BIS", "DABEI", "BOEEN", "SEEGANG", "SICHT", "UHR", "FUER", "VON", "DER", "DIE", "DAS", "DEN", "DES",
    "AUS", "MORGEN", "NORDOST", "SUEDOST", "SUEDWEST", "NORDWEST", "SUED", "OST", "TIEF", "HOCH", "WETTERLAGE",
    "VORHERSAGE", "VORHERSAGEN", "AUSSICHTEN", "ZUNEHMEND", "ABNEHMEND", "SCHAUER", "SCHAUERBOEEN", "GEWITTER",
    "STURM", "WARNUNG", "WARNUNGEN", "KUESTE", "AMTLICHE", "HERAUSGEGEBEN", "SEEWETTERBERICHT", "KEINE",
    "UMLAUFEND", "SPAETER", "ANFANGS", "ZEITWEISE", "RECHTDREHEND", "RUECKDREHEND", "METER", "STARKWIND",
    "SEEGEBIET", "GEBIET", "BUCHT", "NORDSEE", "OSTSEE", "MITTELMEER", "IM", "AM", "UEBER", "NACH", "MIT",
}
MARKERS_EN = {
    "AND", "THE", "OF", "TO", "WITH", "FROM", "WILL", "IS", "ARE", "WINDS", "WIND", "SEA", "GUSTS", "FORECAST",
    "WARNING", "WARNINGS", "NO", "IN", "ON", "FOR", "OVER", "LOW", "HIGH", "EXPECTED", "AREA", "AREAS",
    "MOVING", "VALID", "UNTIL", "ISSUED", "BY", "GALE", "STRONG", "SOUTHERN", "NORTHERN", "WESTERN", "EASTERN",
}


def language(text):
    """'de', 'en' ou None (trop court ou indécis)."""
    words = re.findall(r"[A-ZÄÖÜ]+", normalize(text))
    de = sum(w in MARKERS_DE for w in words)
    en = sum(w in MARKERS_EN for w in words)
    if de >= 1 and de > en:
        return "de"
    if en >= 1 and en > de:
        return "en"
    return None


def normalize(text):
    t = (text or "").upper()
    for a, b in (("Ä", "AE"), ("Ö", "OE"), ("Ü", "UE"), ("ß", "SS")):
        t = t.replace(a, b)
    return t


def _alt(keys):
    return "|".join(re.escape(k) for k in sorted(keys, key=len, reverse=True))


_RE_DIR = _alt(DIR)
_RE_WARDS = _alt(_WARDS)
_RE_ZONE = _alt(ZONES)
_RE_PLACE = _alt(PLACES)
_RE_DAY = _alt(_DAYS)
_RANGE = r"(\d{1,2})(?:\s*(?:BIS|-)\s*(\d{1,2}))?"
_BFT = r"(?:BE?AU?FORT|BFT)"  # « BAUFORT », « BEAFORT » : lettre perdue en RTTY, le mot reste reconnaissable
_PROTECT = "\x00"  # les traductions déjà faites ne sont plus retouchées


def _p(s):
    """Protège un morceau déjà traduit (minuscules et chiffres ne sont jamais repris, mais les noms
    propres en majuscule initiale, si) : il est rendu tel quel à la fin."""
    return _PROTECT + s + _PROTECT


def _sub(pattern, repl, text):
    return re.sub(pattern, repl, text)


def _phrase_sub(text, table):
    for src in sorted(table, key=len, reverse=True):
        text = re.sub(rf"(?<![\w\x00-]){re.escape(src)}(?![\w-])", lambda m, d=table[src]: _p(d), text)
    return text


def _art(name):
    """Article devant un nom de zone traduit : « golfe de Gascogne » -> « le golfe de Gascogne »."""
    first = name.split(" ")[0]
    if first in ("côtes", "Baléares", "bouches", "Belts"):
        return "les " + name
    if first[:1].lower() in "aeiouéèêh" and first not in ("estuaire",):
        return "l'" + name
    if first in ("estuaire",):
        return "l'" + name
    if first in ("golfe", "détroit", "canal", "sud", "nord", "est", "ouest", "centre", "Skagerrak", "Kattegat") or first.startswith(("sud-", "nord-")):
        return "le " + name
    if first in ("zone", "côte", "mer", "baie", "Manche", "Méditerranée", "Baltique"):
        return "la " + name
    return name


def _dirs(a, b=None):
    out = DIR[a]
    if b:
        out += " à " + DIR[b]
    return out


def translate_prose_de(sentence):
    """Traduit un paragraphe allemand (majuscules RTTY). Les mots inconnus restent en majuscules."""
    t = " " + re.sub(r"\s+", " ", normalize(sentence).replace("?BR?", " ")).strip() + " "
    # 1. en-têtes et avis complets, zones (avant les mots isolés qu'ils contiennent)
    t = _phrase_sub(t, {k: v for k, v in PHRASES.items() if len(k.split()) >= 3 or "WARNUNG" in k or k.startswith("SEEWETTER")})
    # 2. pression : « TIEF 995 NORDNORWEGEN » = dépression 995 sur le nord de la Norvège
    t = _sub(r"(?<![\w-])(STURMTIEF|ORKANTIEF|RANDTIEF|TEILTIEF|TIEF|HOCH) (\d{3,4})\b", lambda m: _p(
        {"TIEF": "dépression", "HOCH": "anticyclone", "RANDTIEF": "dépression secondaire", "TEILTIEF": "dépression secondaire",
         "STURMTIEF": "dépression tempétueuse", "ORKANTIEF": "dépression avec vents de force ouragan"}[m.group(1)] + " " + m.group(2) + " hPa"), t)
    t = _sub(rf"(hPa\x00) (?:UEBER |BEI )?(?:DER |DEM |DEN )?({_RE_PLACE})(?![\w-])", lambda m: m.group(1) + _p(" sur " + PLACES[m.group(2)]), t)
    t = _sub(rf"(hPa\x00) (?:UEBER |BEI )?(?:DER |DEM |DEN )?({_RE_ZONE})(?![\w-])", lambda m: m.group(1) + _p(" sur " + _art(ZONES[m.group(2)])), t)
    _PREP = {"FUER": "pour ", "IN": "dans ", "IM": "dans ", "AN": "sur ", "AUF": "sur ", "UEBER": "sur ", "VOR": "au large de "}
    t = _sub(rf"(?<![\w-])(?:(FUER|IN|IM|AN|AUF|UEBER|VOR) )?(?:DER |DIE |DAS |DEN |DEM )?({_RE_ZONE})(?![\w-])", lambda m: _p(
        _PREP[m.group(1)] + _art(ZONES[m.group(2)]) if m.group(1) else ZONES[m.group(2)]), t)
    # « OSTWAERTS ZIEHEND », « RASCH NACH OSTEN ZIEHEND » -> se déplaçant (rapidement) vers l'est
    _ADV = {"RASCH": "rapidement", "SCHNELL": "rapidement", "LANGSAM": "lentement", "ZOEGERND": "lentement", "WEITER": "encore"}
    t = _sub(rf"(?<![\w-])(?:(RASCH|SCHNELL|LANGSAM|ZOEGERND|WEITER) )?(?:({_RE_WARDS})WAERTS|NACH ({_RE_WARDS})EN) (ZIEHEND|ZIEHT|WANDERND|WANDERT|VERLAGERND)(?![\w-])",
             lambda m: _p(("se déplaçant" if m.group(4).endswith("END") else "se déplace") + (" " + _ADV[m.group(1)] if m.group(1) else "")
                          + " vers " + _WARDS[m.group(2) or m.group(3)]), t)
    t = _sub(r"(?<![\w-])(TIEF|HOCH)(?![\w-])", lambda m: _p("dépression" if m.group(1) == "TIEF" else "anticyclone"), t)
    # déplacements : « OSTWAERTS », « NACH NORDOSTEN »
    t = _sub(rf"(?<![\w-])({_RE_WARDS})WAERTS(?![\w-])", lambda m: _p("vers " + _WARDS[m.group(1)]), t)
    t = _sub(rf"(?<![\w-])NACH ({_RE_WARDS})EN(?![\w-])", lambda m: _p("vers " + _WARDS[m.group(1)]), t)
    # 3. vent : « WEST BIS NORDWEST 5 BIS 6 », « UMLAUFEND 3 », « SUEDOST 6, DABEI BOEEN VON 8 BEAUFORT »
    t = _sub(r"(?<![\w-])(?:DABEI )?(?:IN |MIT )?BOEEN (?:VON |BIS )?" + _RANGE + r"(?: " + _BFT + r")?(?: AUS ({})(?![\w-]))?".format(_RE_DIR),
             lambda m: _p("avec des rafales de force " + m.group(1) + (f" à {m.group(2)}" if m.group(2) else "")
                         + (" de secteur " + DIR[m.group(3)] if m.group(3) else "")), t)
    t = _sub(rf"(?<![\w-])({_RE_DIR})(?: BIS ({_RE_DIR}))? {_RANGE}(?: {_BFT})?(?![\w-])",
             lambda m: _p(_dirs(m.group(1), m.group(2)) + " " + m.group(3) + (f" à {m.group(4)}" if m.group(4) else "")), t)
    t = _sub(rf"(?<![\w-])UMLAUFEND {_RANGE}(?![\w-])", lambda m: _p("variable " + m.group(1) + (f" à {m.group(2)}" if m.group(2) else "")), t)
    t = _sub(rf"(?<![\w-])({_RE_DIR})DREHEND(?![\w-])", lambda m: _p("tournant " + ("à l'" if DIR[m.group(1)][0] in "eo" else "au ") + DIR[m.group(1)]), t)  # 2.53.1
    t = _sub(rf"(?<![\w-])(RECHTDREHEND|RUECKDREHEND|DREHEND) (?:AUF |NACH )?({_RE_DIR})(?![\w-])",
             lambda m: _p({"RECHTDREHEND": "virant", "RUECKDREHEND": "reculant", "DREHEND": "tournant"}[m.group(1)] + " " + DIR[m.group(2)]), t)
    t = _sub(rf"(?<![\w-])(ZUNEHMEND|ABNEHMEND|AUFFRISCHEND|ABFLAUEND|NACHLASSEND) {_RANGE}(?![\w-])",
             lambda m: _p({"ZUNEHMEND": "se renforçant", "ABNEHMEND": "faiblissant", "AUFFRISCHEND": "fraîchissant",
                           "ABFLAUEND": "mollissant", "NACHLASSEND": "mollissant"}[m.group(1)] + " " + m.group(2)
                          + (f" à {m.group(3)}" if m.group(3) else "")), t)
    t = _sub(rf"(?<![\w-])AUS ({_RE_DIR})(?![\w-])", lambda m: _p("de secteur " + DIR[m.group(1)]), t)
    t = _sub(r"(\d{1,2})(?: BIS (\d{1,2}))? (?:" + _BFT + r")\b", lambda m: _p("force " + m.group(1) + (f" à {m.group(2)}" if m.group(2) else "")), t)
    t = _sub(rf"(?<![\w-])({_RE_DIR})(?![\w-])", lambda m: _p(DIR[m.group(1)]), t)
    # 4. mer : « SEEGANG 2 BIS 3 METER », « DUENUNG 3 METER »
    t = _sub(r"(?<![\w-])(SEEGANG|DUENUNG|WELLENHOEHE|WELLEN) (?:UM |BIS )?(\d{1,2}(?:[,.]\d)?)(?: BIS (\d{1,2}(?:[,.]\d)?))? ?(?:METER|M)\b",
             lambda m: _p({"SEEGANG": "mer", "DUENUNG": "houle", "WELLENHOEHE": "vagues", "WELLEN": "vagues"}[m.group(1)] + " "
                          + m.group(2).replace(".", ",") + (f" à {m.group(3).replace('.', ',')}" if m.group(3) else "") + " m"), t)
    t = _sub(r"(\d)(?: ?)(?:METER|M)\b", r"\1 m", t)
    t = _sub(r"(\d+) SM\b", lambda m: m.group(1) + _p(" mille" if m.group(1) in ("0", "1") else " milles"), t)
    # 5. heures et jours
    t = _sub(r"(?<![\w-])UM (\d{1,2})[:.](\d{2}) UHR( GZ)?", lambda m: _p(f"à {m.group(1)}:{m.group(2)} h" + (" (heure légale allemande)" if m.group(3) else "")), t)
    t = _sub(r"(?<![\w-])UM (\d{1,2}) UHR( GZ)?\b", lambda m: _p("à ") + m.group(1) + _p(" h" + (" (heure légale allemande)" if m.group(2) else "")), t)
    t = _sub(r"(\d{1,2}) UHR GZ\b", lambda m: m.group(1) + _p(" h (heure légale allemande)"), t)
    t = _sub(r"(\d{1,2}) UHR\b", lambda m: m.group(1) + _p(" h"), t)
    t = _sub(r"(?<![\w-])UM (\d)", lambda m: _p("environ ") + m.group(1), t)
    _ABBR = {"MO": "lundi", "DI": "mardi", "MI": "mercredi", "DO": "jeudi", "FR": "vendredi", "SA": "samedi", "SO": "dimanche"}
    t = _sub(r"(?<![\w-])(?:VON |VOM )?(MO|DI|MI|DO|FR|SA|SO),? (\d{1,2}\.\d{1,2}\.(?:\d{2,4})?)",
             lambda m: _p(("du " if m.group(0).startswith("VO") else "") + _ABBR[m.group(1)] + " ") + m.group(2), t)
    t = _sub(r"\bMEZ\b", _p("heure d'Europe centrale"), t)
    t = _sub(r"\bMESZ\b", _p("heure d'été d'Europe centrale"), t)
    _MOMENT = {"FRUEH": " matin", "MORGEN": " matin", "VORMITTAG": " en matinée", "MITTAG": " midi", "NACHMITTAG": " après-midi",
               "ABEND": " soir", "NACHT": " soir et nuit"}
    t = _sub(rf"(?<![\w-])(?:(AM|BIS) )?({_RE_DAY})(?: ({'|'.join(_MOMENT)}))?(?![\w-])",
             lambda m: _p({"AM": "le ", "BIS": "jusqu'à "}.get(m.group(1), "") + _DAYS[m.group(2)] + _MOMENT.get(m.group(3) or "", "")), t)
    # 6. lieux, expressions, petits mots
    t = _sub(rf"(?<![\w-])(?:UEBER |BEI )(?:DER |DEM |DEN )?({_RE_PLACE})(?![\w-])", lambda m: _p("sur " + PLACES[m.group(1)]), t)
    t = _sub(rf"(?<![\w-])({_RE_PLACE})(?![\w-])", lambda m: _p(PLACES[m.group(1)]), t)
    t = _phrase_sub(t, PHRASES)
    t = re.sub(r"(?<![\w-])(?:" + "|".join(_ARTICLES) + r")(?![\w-])", "", t)
    t = t.replace(_PROTECT, "")
    # finitions
    t = re.sub(r"\bde (?=[aeiouéèêh])", "d'", t)
    t = re.sub(r"\bde le\b", "du", t)
    t = re.sub(r"\bde les\b", "des", t)
    t = re.sub(r"\bà le\b", "au", t)
    t = re.sub(r"\bà les\b", "aux", t)
    t = re.sub(r"\bjusqu'à le\b", "jusqu'au", t)
    t = re.sub(r"\bjusqu'à les\b", "jusqu'aux", t)
    t = re.sub(r"\bsur le l'", "sur l'", t)
    t = re.sub(r"\s+([,.;:])", r"\1", t)
    t = re.sub(r"\s{2,}", " ", t).strip()
    t = re.sub(r"(^|[.!?]\s+)([a-zàâçéèêëîïôûùüÿœ])", lambda m: m.group(1) + m.group(2).upper(), t)
    return t

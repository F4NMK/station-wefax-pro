"""Écrit wefax_station/assets/ia_meteo_monde.npz : réseau « tous secteurs », climat moyen et banque de situations."""
import os
import pickle
import sys

import numpy as np

import donnees_monde as D
from donnees_monde import BIN, GROUPS, TRAVAIL, build, index

SORTIE = sys.argv[1]
M = pickle.load(open(f"{TRAVAIL}/modele_monde_final.pkl", "rb"))
rng = np.random.default_rng(11)
D.NLOC = 0
R = D.generic_table(M["C"], M["monde"], rng)
gm, names = M["grp"], M["names"]
it, is_ = index(M["tr_y"], M["trs"])
j = rng.choice(len(it), 500000, replace=False)
XB, PB, _, _ = build(it[j], is_[j], R, rng)
XB[:, names.index("clim_inconnu")] = 1.0
q = PB.sum(1) >= len(GROUPS) - 3
XB, PB = XB[q], PB[q]
o = rng.choice(len(XB), 1200, replace=False)
keep = [i for i, n_ in enumerate(names) if gm[i] >= 0 or n_ in ("sin1", "cos1", "cz0", "cz6")]
f16 = lambda a: np.asarray(a, np.float16)
keys = BIN + ["T", "ff", "n"]
st = np.array(M["trs"])
d = dict(version=np.array(3), names=np.array(names), groupes=np.array(GROUPS), grp=gm.astype(np.int8), cibles=np.array(BIN),
         st_nom=np.array([str(D.nom[i]).title() for i in st]), st_lat=D.lat0[st].astype(np.float32), st_lon=D.lon[st].astype(np.float32),
         st_alt=D.alt[st].astype(np.float32), clim=np.zeros((len(keys), 1, 12, 8), np.float16), clim_noms=np.array(keys),
         base=np.stack([M["monde"][k] for k in keys]).astype(np.float32), base_proba=np.array([k in BIN for k in keys]),
         banque=f16(XB[o][:, keep]), banque_col=np.array(keep, np.int16), banque_pres=PB[o].astype(np.int8), ecart=f16(XB[o].std(0) + 1e-3))
for i, (w, b) in enumerate(M["ps"]):
    d[f"w{i}"], d[f"b{i}"] = f16(w), f16(b)
np.savez_compressed(SORTIE, **d)
print(os.path.getsize(SORTIE) // 1024, "Ko")

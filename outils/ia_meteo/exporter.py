"""4. Écrit wefax_station/assets/ia_meteo.npz : poids, stations, climat et banque de situations (choix des questions)."""
import os
import pickle
from pathlib import Path

import numpy as np

from donnees import BIN, GROUPS, TRAVAIL, alt, build, index, lat, lon, near_table, nom

SORTIE = str(Path(__file__).resolve().parents[2] / "wefax_station" / "assets" / "ia_meteo.npz")
M=pickle.load(open(f"{TRAVAIL}/modele_final.pkl","rb")); rng=np.random.default_rng(11)
R=near_table(M["C"],40,(),rng,drop=.1); gm=M["grp"]; names=M["names"]
it,is_=index(M["tr_y"],M["trs"]); j=rng.choice(len(it),500000,replace=False)
XB,PB,_,_=build(it[j],is_[j],R,rng); q=PB.sum(1)>=len(GROUPS)-3; XB,PB=XB[q],PB[q]; o=rng.choice(len(XB),1200,replace=False)
keep=[i for i,n_ in enumerate(names) if gm[i]>=0 or n_ in("sin1","cos1","cz0","cz6")]
f16=lambda a:np.asarray(a,np.float16)
keys=BIN+["T","ff","n"]
d=dict(version=np.array(2),names=np.array(names),groupes=np.array(GROUPS),grp=gm.astype(np.int8),cibles=np.array(BIN),
 st_nom=np.array([str(x).title() for x in nom]),st_lat=lat.astype(np.float32),st_lon=lon.astype(np.float32),st_alt=alt.astype(np.float32),
 clim=f16(np.stack([M["C"][k] for k in keys])),clim_noms=np.array(keys),
 banque=f16(XB[o][:,keep]),banque_col=np.array(keep,np.int16),banque_pres=PB[o].astype(np.int8),ecart=f16(XB[o].std(0)+1e-3))
for i,(w,b) in enumerate(M["ps"]): d[f"w{i}"]=w.astype(np.float32) if i==9 else f16(w); d[f"b{i}"]=f16(b)
np.savez_compressed(SORTIE,**d)
print(os.path.getsize(SORTIE)//1024,"Ko")

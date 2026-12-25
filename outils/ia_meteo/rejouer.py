"""5. Rejoue deux années jamais apprises à travers le vrai code de l'application (questions, réponses, mémoire du lieu) :
python rejouer.py 07690,07110 5   (numéros de stations, nombre de réponses toutes les 3 h)."""
import datetime as dt
import sys
import time
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from donnees import G, GX, GY, P, TT, FF, Y, cl, dd, ff, hour, ids, lat, lon, n, nom, rr1, rr3, stormy, te, u, vv, ww, year
from wefax_station.weather import local_forecast as LF
from wefax_station.weather.local_model import LocalModel, bft_of

nq=int(sys.argv[2]) if len(sys.argv)>2 else 5
rng=np.random.default_rng(4)
def answer(k,a,s):
    """Réponse d'un opérateur (approximative), ou None s'il ne peut pas."""
    f=lambda A:float(A[a,s])
    if k=="pluie":
        if not np.isfinite(rr3[a,s]): return None
        now=f(rr1)>=.2 or 50<=f(ww)<=99; r=f(rr3); return (4 if r>=3 else 3) if now else (2 if r>=3 else 1 if r>=.2 else 0)
    if k=="ciel": return None if not np.isfinite(n[a,s]) else int(np.clip(np.digitize(f(n),[.05,.35,.65,.95])+rng.choice([-1]+[0]*7+[1]),0,4))
    if k=="vent": return None if not np.isfinite(ff[a,s]) else (int(np.clip(bft_of(f(ff))+rng.choice([-1,0,0,0,1]),0,10)),f(dd) if f(dd)>0 else None)
    if k=="visibilite": return None if not np.isfinite(vv[a,s]) else int(np.digitize(f(vv),[1000,4000,10000,20000]))
    if k=="nuages":
        c=f(cl); return next((q for q,g in enumerate([(30,),(31,34,35,38),(32,33,39),(36,37)]) if c in g),None)
    if k=="orage": return None if not np.isfinite(stormy[a,s]) else int(f(stormy))
    if k=="temperature": return None if not np.isfinite(te[a,s]) else f(te)+rng.normal(0,.8)
    if k=="tendance": return None if not np.isfinite(G["tend"][a,s]) else min((v for _t,v in LF.TEND_CHOICES),key=lambda v:abs(v-f(G["tend"])/100))
    if k=="pression": return None if not np.isfinite(P[a,s]) else f(P)+rng.normal(0,1)
    if k=="gradient":
        if not np.isfinite(GX[a,s]): return None
        g=np.hypot(f(GX),f(GY)); deg=round((np.degrees(np.arctan2(-f(GX),-f(GY)))%360)/45)*45%360
        return (deg,min((v for _t,v in LF.ISOBARS),key=lambda v:abs(v-g)))
    if k=="humidite": return None if not np.isfinite(u[a,s]) else f(u)
    return None
t0_=time.time(); nf=0
for sid in (sys.argv[1] if len(sys.argv)>1 else "07690,07110,07190").split(","):
    s=ids.index(sid); mem=LF.LocalMemory(); mem.set_place(lat[s],lon[s]); D=[]; asked={}
    for a in np.where((year>=2023))[0][:-5]:
        if hour[a] in(0,3): continue
        now=dt.datetime(2012,1,1,tzinfo=dt.timezone.utc)+dt.timedelta(hours=3*int(a))
        skip=set()
        for _q in range(nq):
            inp,src=LF.gather(now,(lat[s],lon[s]),mem.current(now)); fc=LF.build_forecast(now,(lat[s],lon[s]),inp,src,mem)
            k=next((k for k in fc["ask"] if k not in skip and answer(k,a,s) is not None),None)
            if k is None: break
            skip.add(k); asked[k]=asked.get(k,0)+1; mem.add_answer(k,answer(k,a,s),now)
        inp,src=LF.gather(now,(lat[s],lon[s]),mem.current(now)); mem.verify(now,inp,src); fc=LF.build_forecast(now,(lat[s],lon[s]),inp,src,mem,ask=False); mem.record(now,fc); nf+=1
        raw=LF.build_forecast(now,(lat[s],lon[s]),inp,src,None,ask=False)
        c=mem  # climat seul
        cl0=LocalModel.shared().climate(lat[s],lon[s],now)
        row=[]
        for key in("pluie_0_3","pluie_3_6","pluie_6_12","raf60_0_6","brouillard_3"):
            y=Y[key][a,s]; row+=[(fc["p"][key]-y)**2,(raw["p"][key]-y)**2,(cl0(key)-y)**2]
        for q,(x,h) in enumerate(((TT,6),(FF,6))):
            y=x[h][a,s]
            row+=[abs(fc["temp"][6]["c"]-y),abs(raw["temp"][6]["c"]-y)] if q==0 else [abs(bft_of(fc["wind"][6]["ms"])-bft_of(y))<=1 if np.isfinite(y) else np.nan,abs(bft_of(raw["wind"][6]["ms"])-bft_of(y))<=1 if np.isfinite(y) else np.nan]
        r=fc["reliability"][6]; y=Y["pluie_3_6"][a,s]; row+=[r["pluie"],(fc["p"]["pluie_3_6"]>=.5)==(y==1),r["vent"],r["temperature"],abs(fc["temp"][6]["c"]-TT[6][a,s])<=2]
        D.append(row)
    D=np.array(D,float); m=np.nanmean(D,0); g=lambda i:f"{100*(1-m[i]/m[i+2]):.0f}/{100*(1-m[i+1]/m[i+2]):.0f}"
    print(nom[s][:12].ljust(13),len(D),"gain sur le climat % (avec/sans mémoire) pluie",g(0),g(3),g(6),"rafales",g(9),"brouillard",g(12)," T+6 err",f"{m[15]:.2f}/{m[16]:.2f}"," vent±1",f"{100*m[17]:.0f}/{100*m[18]:.0f}%"," annoncé→constaté pluie",f"{100*m[19]:.0f}→{100*m[20]:.0f}","vent",f"{100*m[21]:.0f}→{100*m[17]:.0f}","T",f"{100*m[22]:.0f}→{100*m[23]:.0f}",flush=True)
    print("   ",dict(sorted(asked.items(),key=lambda x:-x[1])),"|",mem.score_text(),"| corrections",{k:(v if not isinstance(v,dict) else {a:round(b,2) for a,b in v.items()}) for k,v in mem.corrections().items()})
print("temps par passage",round((time.time()-t0_)/nf*1000,1),"ms")

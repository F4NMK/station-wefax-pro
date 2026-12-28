"""Contrôle hors du domaine : modèle livré (métropole) et modèle « tous secteurs », sur des lieux jamais appris."""
import os,pickle,numpy as np
from donnees_monde import (BFT, BIN, FF, GROUPS, S, TT, build, climatology, ff, hour, ids, index, lat, lat0, lon, mon2,
                           targets, te)
import donnees_monde as D
from math import erf
T_=os.environ["IA_METEO_DIR"]; NB=len(BIN); NG=len(GROUPS)
sig=lambda x:1/(1+np.exp(-x))
def fwd(M,X,m,names):
    gm=np.array(M["grp"]); col=[names.index(n) for n in M["names"]]; X=X[:,col]
    mp=np.zeros((X.shape[1],NG),np.float32)
    for q,g in enumerate(gm):
        if g>=0: mp[q,g]=1
    x=np.concatenate([X*((gm<0)+m@mp.T),m],1).astype(np.float32); ps=M["ps"]
    for w,b in ps[:-1]: z=x@w+b; x=z*sig(z)
    w,b=ps[-1]; o=x@w+b; pi=[M["names"].index("c_"+b_) for b_ in BIN]; a=NB; sp=lambda z:np.logaddexp(0,z)
    q50=o[:,a+6:a+9]+.8; d=o[:,a+9:a+12]; e=o[:,a+12:a+15]
    return dict(p=sig(o[:,:NB]+2*X[:,pi]),T=o[:,a:a+3]*5,Ts=np.exp(np.clip(o[:,a+3:a+6],-3,2)-.5)*5,f=[(2*np.maximum(q,0))**2 for q in(q50-sp(d),q50,q50+sp(e))])
Phi=lambda z:.5*(1+np.vectorize(erf)(z/np.sqrt(2)))
MODE=os.environ.get("MODE","essai"); Mw=pickle.load(open(T_+f"/modele_monde_{MODE}.pkl","rb")); Mf=pickle.load(open(T_+"/modele_final.pkl","rb"))
C=climatology(list(range(2012,2022))); g0=D.generic_table(C,Mw["monde"])
for k in C: bad=~np.isfinite(C[k]).all((1,2)); C[k][bad]=g0[k][bad]
sel=["pression","tendance","vent","temperature","humidite","pluie","pluie_passee"]
def carte(sts):
    """climat de la station de métropole la plus proche : ce que donnerait le modèle livré si on levait sa limite"""
    met=[i for i in range(S) if 41<=lat0[i]<=51.6 and -6<=lon[i]<=10]; R={k:v.copy() for k,v in C.items()}
    for i in sts:
        d=np.hypot((lon-lon[i])*np.cos(np.radians(lat[i])),lat0-lat0[i]); o=min(met,key=lambda j:d[j])
        for k in C: R[k][i]=C[k][o]
    return R
def res(M,sts,R,inconnu,label,cor=None):
    D.NLOC=0; it,is_=index([2022,2023,2024],sts); X,pr,_,names=build(it,is_,R,np.random.default_rng(1)); X[:,names.index("clim_inconnu")]=inconnu
    m=pr*np.array([g in sel for g in GROUPS],np.float32); ok=(pr[:,GROUPS.index("pression")]>0)&(pr[:,GROUPS.index("temperature")]>0)&(pr[:,GROUPS.index("vent")]>0)
    h=fwd(M,X[ok],m[ok],names); it,is_=it[ok],is_[ok]; B,_,F,_,_=targets(it,is_,R)
    B=B; mo,hh=mon2[it,is_],hour[it]//3; out=[label.ljust(34)]
    for j,b in ((1,"pluie_3_6"),):
        q=np.isfinite(B[:,j]); p=h["p"][q,j]; y=B[q,j]; pc=C[b][is_[q],mo[q],hh[q]]
        out.append("pluie 3-6 h : gain sur climat %+5.1f %%, annoncé %4.1f %% constaté %4.1f %%, juste %4.1f %%"%(100*(1-((p-y)**2).mean()/((pc-y)**2).mean()),100*p.mean(),100*y.mean(),100*((p>.5)==y).mean()))
    # température
    a=1; Tp=h["T"][:,a]+R["T"][is_,mo,(hh+2)%8]; y=TT[6][it,is_]; q=np.isfinite(y); now=te[it,is_]
    e=np.abs(Tp-y)[q]; pw=2*Phi(2/h["Ts"][q,a])-1
    bi=[]
    for st in np.unique(is_):
        w=np.where(q&(is_==st))[0]; r=np.random.default_rng(0)
        for _ in range(40):
            j0=r.integers(0,len(w)-460); tr=w[j0:j0+80:2]; tt=w[j0+80:j0+460]; bias=np.clip((y-Tp)[tr].sum()/(len(tr)+10),-8,8); bi+=list(np.abs((Tp+bias-y)[tt]))
    out.append("T après 40 contrôles sur place %4.2f °C (±2 °C : %2.0f %%)"%(np.mean(bi),100*(np.array(bi)<=2).mean()))
    out.append("T à 6 h : écart %4.2f °C (inchangée %4.2f ; climat du lieu %4.2f), ±2 °C annoncé %2.0f constaté %2.0f"%(e.mean(),np.abs(now-y)[q].mean(),np.abs(C["T"][is_,mo,(hh+2)%8]-y)[q].mean(),100*pw.mean(),100*(e<=2).mean()))
    y=FF[6][it,is_]; q=np.isfinite(y); b_=lambda x:np.digitize(np.nan_to_num(x),BFT); bw=[]
    for st in np.unique(is_):
        w=np.where(q&(is_==st))[0]; r=np.random.default_rng(0); rf=np.sqrt(h["f"][1][:,a]); ry=np.sqrt(np.nan_to_num(y))
        for _ in range(40):
            j0=r.integers(0,len(w)-460); tr=w[j0:j0+80:2]; tt=w[j0+80:j0+460]; bias=np.clip((ry-rf)[tr].sum()/(len(tr)+10),-2,2); bw+=list(np.abs(b_(np.maximum(rf[tt]+bias,0)**2)-b_(y[tt]))<=1)
    out.append("vent après 40 contrôles %2.0f %%"%(100*np.mean(bw)))
    out.append("vent ±1 force %2.0f %% (inchangé %2.0f %%)"%(100*(abs(b_(h["f"][1][:,a])-b_(y))<=1)[q].mean(),100*(abs(b_(ff[it,is_])-b_(y))<=1)[q].mean()))
    print(" | ".join(out),"n",len(it))
ix=lambda *a:[ids.index(x) for x in a]
G_={"7 villes de métropole":ix("07690","07110","07190","07630","07015","07481","07747"),"St-Pierre-et-Miquelon":ix("71805"),"Océan Indien sud (Amsterdam, Crozet, Kerguelen)":ix("61996","61997","61998"),"Tropiques (Réunion, Mayotte, Guadeloupe, Guyane)":ix("61980","67005","78897","81405")}
gen=D.generic_table(C,Mw["monde"])
if MODE=="sud": G_={"Méditerranée française écartée (Nice, Marignane, Toulon, Montpellier, Perpignan, Ajaccio, Bastia)":ix("07690","07650","07661","07643","07747","07761","07790")}
for k,s in G_.items():
    print("==",k)
    res(Mf,s,carte(s),0,"livré, climat français le plus proche")
    res(Mf,s,C,0,"livré, climat du lieu")
    res(Mw,s,gen,1,"tous secteurs, climat inconnu")
    res(Mw,s,C,0,"tous secteurs, climat du lieu")

"""3. Scores sur des années (et des villes) jamais apprises : fiabilité annoncée / constatée, gain sur le climat."""
import pickle
from math import erf

import numpy as np

from donnees import BFT, BIN, GROUPS, S, TRAVAIL, alt, build, index, near_table, prior_tables, targets

NB=len(BIN);NG=len(GROUPS)
def sig(x): return 1/(1+np.exp(-x))
def fwd(M,X,m):
    gm=M["grp"]; mp=np.zeros((X.shape[1],NG),np.float32)
    for q,g in enumerate(gm):
        if g>=0: mp[q,g]=1
    x=np.concatenate([X*((gm<0)+m@mp.T),m],1).astype(np.float32); ps=M["ps"]
    for w,b in ps[:-1]: z=x@w+b; x=z*sig(z)
    w,b=ps[-1]; return x@w+b
def heads(M,o,X):
    pi=[M["names"].index("c_"+b) for b in BIN]; a=NB
    sp=lambda z:np.logaddexp(0,z)
    q50=o[:,a+6:a+9]+.8; d=o[:,a+9:a+12]; e=o[:,a+12:a+15]
    return dict(p=sig(o[:,:NB]+2*X[:,pi]),T=o[:,a:a+3]*5,Ts=np.exp(np.clip(o[:,a+3:a+6],-3,2)-.5)*5,
      f=[(2*np.maximum(q,0))**2 for q in(q50-sp(d),q50,q50+sp(e))],uv=o[:,a+15:a+21]*6,sk=o[:,a+21:a+30].reshape(-1,3,3))
def sel(*g): 
    v=np.zeros(NG,np.float32); v[[GROUPS.index(x) for x in g]]=1; return v
SC={"rien (climat)":sel(),"ciel+pluie+vent":sel("ciel","pluie","pluie_passee","vent"),
"+visi, temp., orage":sel("ciel","pluie","pluie_passee","vent","visibilite","temperature","orage"),
"+pression, tendance":sel("ciel","pluie","pluie_passee","vent","visibilite","temperature","orage","pression","tendance"),
"+carte d'analyse":sel("ciel","pluie","pluie_passee","vent","visibilite","temperature","orage","pression","tendance","gradient"),
"+carte de prévision":sel("ciel","pluie","pluie_passee","vent","visibilite","temperature","orage","pression","tendance","gradient","pression_24h"),
"tout":np.ones(NG,np.float32)}
Mt=pickle.load(open(f"{TRAVAIL}/modele_essai.pkl","rb")); Mf=pickle.load(open(f"{TRAVAIL}/modele_final.pkl","rb"))
low=[i for i in range(S) if alt[i]<=500]
bft=lambda x:np.digitize(np.nan_to_num(x),BFT)
def Phi(z): return .5*(1+np.vectorize(erf)(z/np.sqrt(2)))
def hits(M,sts,years,label,excl):
    rng=np.random.default_rng(1); R=prior_tables(M["C"],exclude=excl); it,is_=index(years,sts); X,pr,_,_=build(it,is_,R,rng); B,Tn,F,U,K=targets(it,is_,R)
    pc=sig(2*X[:,[M["names"].index("c_"+b) for b in BIN]])
    print("==",label,len(X))
    for k in("rien (climat)","ciel+pluie+vent","+pression, tendance","tout"):
        h=heads(M,fwd(M,X,pr*SC[k]),X); p=h["p"]; r=[]
        # pluie : oui/non le plus probable
        for j in range(3): q=np.isfinite(B[:,j]); r.append((100*np.maximum(p[q,j],1-p[q,j]).mean(),100*((p[q,j]>.5)==B[q,j]).mean()))
        # vent à ±1 force : probabilité d'après les quantiles (racine du vent, demi-gaussiennes)
        for a in(0,1,2):
            m=np.sqrt(h["f"][1][:,a]); lo=(m-np.sqrt(h["f"][0][:,a]))/1.2816+1e-3; up=(np.sqrt(h["f"][2][:,a])-m)/1.2816+1e-3
            b=bft(h["f"][1][:,a]); L=np.sqrt(np.r_[0,0,BFT][np.maximum(b,0)]); L=np.where(b<=1,-9,np.sqrt(np.r_[0,BFT][np.maximum(b-1,0)])); H=np.sqrt(np.r_[BFT,99,99][b+1])
            cdf=lambda z:np.where(z<m,Phi((z-m)/lo),Phi((z-m)/up)); pw=cdf(H)-cdf(L); q=np.isfinite(F[:,a]); r.append((100*pw[q].mean(),100*(abs(b-bft(F[:,a]))<=1)[q].mean()))
        for a in(0,1,2):
            s=h["Ts"][:,a]; pw=2*Phi(2/s)-1; q=np.isfinite(Tn[:,a]); r.append((100*pw[q].mean(),100*(abs(h["T"][:,a]-5*Tn[:,a])<=2)[q].mean()))
        print(k.ljust(20)," annoncé/constaté  pluie", " ".join(f"{a:.0f}/{b:.0f}" for a,b in r[:3])," vent±1"," ".join(f"{a:.0f}/{b:.0f}" for a,b in r[3:6])," T±2"," ".join(f"{a:.0f}/{b:.0f}" for a,b in r[6:]))
    for al in(0,.3,.5,.7,1):
        L=np.log(p/(1-p)); Lc=np.log(pc/(1-pc)); ps=sig(Lc+al*(L-Lc)); print("orage α",al,[round(float(100*(1-np.nanmean((ps[:,j]-B[:,j])**2)/np.nanmean((pc[:,j]-B[:,j])**2))),1) for j in(4,5)])
hits(Mt,Mt["hold"],[2022],"modèle d'essai, 7 villes jamais vues, 2022 (réglage)",Mt["excl"])
hits(Mt,Mt["hold"],[2023,2024],"modèle d'essai, 7 villes jamais vues, 2023-24",Mt["excl"])
hits(Mf,low,[2023,2024],"modèle livré, 39 villes, années jamais vues 2023-24",())
show=["pluie_3_6","forte_12","orage_0_6","raf60_0_6","brouillard_3"]
if True:
    M=Mt; names=M["names"]
    for ds in (0,17,40,None):
        R=prior_tables(M["C"],exclude=M["excl"]) if ds is None else near_table(M["C"],ds,M["excl"])
        it,is_=index([2022,2023,2024],M["hold"]); rng=np.random.default_rng(1); X,pr,_,_=build(it,is_,R,rng); B,Tn,F,U,K=targets(it,is_,R)
        out=[]
        for k in ("rien (climat)","tout"):
            h=heads(M,fwd(M,X,pr*SC[k]),X); r=[]
            for b in show:
                j=BIN.index(b); q=np.isfinite(B[:,j]); pc=sig(2*X[:,names.index("c_"+b)]); br=lambda p:np.mean((p[q]-B[q,j])**2)
                # biais par ville : facteur annoncé / constaté, moyenne des écarts en log2
                ra=[abs(np.log2((h["p"][q&(is_==s),j].mean()+3e-3)/(B[q&(is_==s),j].mean()+3e-3))) for s in M["hold"]]
                r.append(f"{100*(1-br(h['p'][:,j])/br(pc)):5.1f} x{2**np.mean(ra):.2f} max x{2**max(ra):.1f}")
            e=abs(h["T"][:,1]-5*Tn[:,1]); out.append(f"   {k:14s} "+" | ".join(r)+f" | T6 {np.nanmean(e):.2f}")
        print("opérateur à",ds,"km d'une station (None : station absente du climat)"); print("\n".join(out))

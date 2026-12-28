"""Jeu d'apprentissage : entrées telles qu'un opérateur peut les donner, cibles à 3, 6 et 12 h."""
import os
import warnings

import numpy as np

TRAVAIL = os.environ.get("IA_METEO_DIR", os.path.join(os.path.expanduser("~"), "ia_meteo_travail"))
G=np.load(f"{TRAVAIL}/grid.npz",allow_pickle=False)
lat0,lon,alt=G["lat"],G["lon"],G["alt"]; ids=list(G["ids"]); nom=list(G["nom"]); lat=np.abs(lat0); SUD=lat0<0
P,GX,GY=G["P"],G["GX"],G["GY"]*np.where(SUD,-1,1).astype(np.float32)
T,S=P.shape
times=np.array([np.datetime64("2012-01-01T00")+np.timedelta64(3*i,"h") for i in range(T)])
year=times.astype("datetime64[Y]").astype(int)+1970
month=times.astype("datetime64[M]").astype(int)%12
hour=(np.arange(T)*3)%24
doy=(times-times.astype("datetime64[Y]")).astype("timedelta64[h]").astype(float)/24
doy2=((doy[:,None]+np.where(SUD,182.62,0)[None])%365.25).astype(np.float32); mon2=np.where(SUD[None],np.minimum((doy2/30.4375).astype(int),11),month[:,None]).astype(np.int8)
def fut(a,k):
    o=np.full(a.shape,np.nan,np.float32)
    if k>=0: o[:T-k or None]=a[k:]
    else: o[-k:]=a[:k]
    return o
G={k:G[k] for k in G.files}
ff,dd,te,td,u,vv,ww,w1,n,cl,ch=(G[c].copy() for c in("ff","dd","t","td","u","vv","ww","w1","n","cl","ch"))
dd=np.where(SUD[None]&(dd>0),(180.0-dd)%360,dd); dd=np.where(SUD[None]&(dd==0)&(ff>0),360,dd).astype(np.float32)
gu=np.fmax(G["rafper"],G["raf10"]); gu[gu>70]=np.nan; ff[ff>45]=np.nan
te=te-273.15; td=td-273.15
rr3=np.maximum(G["rr3"],0); rr3[rr3>150]=np.nan
rr1=np.maximum(G["rr1"],0)
n=np.where(n==101,100,n)/100.0
wet=np.where(np.isfinite(rr3),(rr3>=0.2).astype(np.float32),np.nan)
stormy=np.where(np.isfinite(w1)|np.isfinite(n),0.0,np.nan)   # orage : seulement là où un observateur ou un capteur code le temps
stormy=np.where((w1==9)|((ww>=95)&(ww<=99))|(ww==17)|(ww==29)|((ww>=190)&(ww<=196)),1.0,np.where(np.isfinite(w1),0.0,np.nan)).astype(np.float32)
fogl=np.where(np.isfinite(vv),(vv<1000).astype(np.float32),np.nan)
def mx(*a):
    x=np.stack(a); return np.where(np.isfinite(x).all(0),x.max(0),np.nan).astype(np.float32)
Y={
 "pluie_0_3":fut(wet,1),"pluie_3_6":fut(wet,2),"pluie_6_12":mx(fut(wet,3),fut(wet,4)),
 "forte_12":(lambda s:np.where(np.isfinite(s),(s>=10).astype(np.float32),np.nan))(fut(rr3,1)+fut(rr3,2)+fut(rr3,3)+fut(rr3,4)),
 "orage_0_6":mx(fut(stormy,1),fut(stormy,2)),"orage_6_12":mx(fut(stormy,3),fut(stormy,4)),
 "raf60_0_6":mx(*(np.where(np.isfinite(fut(gu,k)),(fut(gu,k)>=16.7),np.nan) for k in(1,2))),
 "raf60_6_12":mx(*(np.where(np.isfinite(fut(gu,k)),(fut(gu,k)>=16.7),np.nan) for k in(3,4))),
 "brouillard_3":fut(fogl,1),"brouillard_6":fut(fogl,2),"brouillard_12":fut(fogl,4),
}
BIN=list(Y)
TT={h:fut(te,h//3) for h in(3,6,12)}; FF={h:fut(ff,h//3) for h in(3,6,12)}
rad=np.radians(dd); uu=-ff*np.sin(rad); vvw=-ff*np.cos(rad)
UU={h:fut(uu,h//3) for h in(3,6,12)}; VV={h:fut(vvw,h//3) for h in(3,6,12)}
SK={h:np.where(np.isfinite(fut(n,h//3)),np.digitize(fut(n,h//3),[0.3,0.85]),-1).astype(np.int8) for h in(3,6,12)}  # 0 dégagé, 1 variable, 2 couvert
def cossza(tshift_h):
    h=hour[:,None]+tshift_h+lon[None]/15; dn=doy2+tshift_h/24
    de=np.radians(23.44)*np.sin(2*np.pi*(dn-80)/365.25)
    la=np.radians(lat)[None]
    return (np.sin(la)*np.sin(de)+np.cos(la)*np.cos(de)*np.cos(np.radians(15*(h-12)))).astype(np.float32)
CZ={h:cossza(h) for h in(0,3,6,12)}
# ---- climatologie : par station, mois et heure, sur les années d'apprentissage seulement
def climatology(train_years):
    tr=np.isin(year,train_years)
    C={}
    def table(a):
        t=np.full((S,12,8),np.nan)
        for m in range(12):
            for h in range(8):
                for sud in (False,True):
                    w=np.where(SUD==sud)[0]
                    if len(w): q=tr&(mon2[:,w[0]]==m)&(hour==3*h); t[w,m,h]=np.nanmean(a[q][:,w],0)
        return t
    def smooth(t):  # lissage saisonnier et diurne léger
        t=np.where(np.isfinite(t),t,np.nanmean(t,axis=(1,2),keepdims=True))
        return .5*t+.125*(np.roll(t,1,1)+np.roll(t,-1,1)+np.roll(t,1,2)+np.roll(t,-1,2))
    warnings.simplefilter("ignore")
    for b in BIN: C[b]=smooth(table(Y[b]))
    C["T"]=smooth(table(te)); C["ff"]=smooth(table(ff)); C["n"]=smooth(table(n))
    C["Tsd"]=smooth(np.sqrt(np.maximum(table(te**2)-table(te)**2,1)))
    return C
def neighbours(i,exclude,k=4):
    d=np.hypot((lon-lon[i])*111.2*np.cos(np.radians(lat[i])),(lat-lat[i])*111.2)+0.15*np.abs(alt-alt[i])
    o=[j for j in np.argsort(d) if j not in exclude and j!=i][:k]
    w=1/(d[o]+30)**2; return np.array(o),w/w.sum()
def prior_tables(C,exclude=()):
    """Climatologie au point = moyenne pondérée des 4 stations voisines (jamais la station elle-même)."""
    R={k:np.zeros_like(v) for k,v in C.items()}
    for i in range(S):
        o,w=neighbours(i,exclude)
        for k,v in C.items(): R[k][i]=np.tensordot(w,v[o],1)
    return R
BFT=np.array([0.3,1.6,3.4,5.5,8.0,10.8,13.9,17.2,20.8,24.5,28.5,32.7]); MID=np.array([0.1,.9,2.4,4.4,6.7,9.3,12.3,15.5,18.9,22.6,26.5,30.6,34.0],np.float32)
GROUPS=["pression","tendance","vent","ciel","nuages","voile","temperature","humidite","visibilite","pluie","pluie_passee","orage","gradient","pression_24h"]
def build(i_t,i_s,R,rng,noise=True,i_r=None):
    i_r=i_s if i_r is None else i_r
    """Matrice des entrées (avant masquage) + présence de chaque groupe."""
    N=len(i_t); m,h=mon2[i_t,i_s],hour[i_t]//3
    f=[];names=[]
    def add(nm,x): f.append(np.asarray(x,np.float32));names.append(nm)
    a=2*np.pi*doy2[i_t,i_s]/365.25
    add("sin1",np.sin(a));add("cos1",np.cos(a));add("sin2",np.sin(2*a));add("cos2",np.cos(2*a))
    for q in(0,3,6,12): add(f"cz{q}",CZ[q][i_t,i_s])
    lg=lambda p:np.log(np.clip(p,2e-3,.98)/(1-np.clip(p,2e-3,.98)))
    for b in BIN: add("c_"+b,lg(R[b][i_r,m,h])/2)
    def cl_at(k,q): 
        hh=h+q//3; return R[k][i_r,m,hh%8]
    for q in(0,3,6,12):
        add(f"cT{q}",(cl_at("T",q)-12)/8)
    add("cff",cl_at("ff",0)/5);add("cff6",cl_at("ff",6)/5);add("cn",cl_at("n",6))
    nz=(lambda s:rng.normal(0,s,N).astype(np.float32)) if noise else (lambda s:np.zeros(N,np.float32))
    add("clim_inconnu",i_r>=S*NLOC if NLOC else np.zeros(N)); nb=len(f); grp=[-1]*nb; pres=np.zeros((N,len(GROUPS)),np.float32)
    def group(g,cols,ok):
        gi=GROUPS.index(g); pres[:,gi]=ok
        for nm,x in cols: add(nm,np.where(ok,np.nan_to_num(x),0)); grp.append(gi)
    p=P[i_t,i_s]; group("pression",[("p",(p+nz(1.2)-1013)/10)],np.isfinite(p))
    te3=G["tend"][i_t,i_s]/100; tn=te3+nz(.4); group("tendance",[("dp3",tn/2),("dp3a",np.abs(tn)/2)],np.isfinite(te3)&(np.abs(te3)<18))
    w,di=ff[i_t,i_s],dd[i_t,i_s]
    b=np.digitize(np.nan_to_num(w),BFT)
    if noise: b=np.clip(b+rng.choice([-1,0,0,0,1],N),0,12)
    d8=np.round((np.nan_to_num(di)+nz(15))/45)*45; wm=MID[b]; calm=(b==0)|(di==0)
    group("vent",[("wf",wm/6),("wu",np.where(calm,0,-wm*np.sin(np.radians(d8)))/6),("wv",np.where(calm,0,-wm*np.cos(np.radians(d8)))/6),("w1u",np.where(calm,0,-np.sin(np.radians(d8)))),("w1v",np.where(calm,0,-np.cos(np.radians(d8))))],np.isfinite(w)&np.isfinite(di))
    nn=n[i_t,i_s]; lev=np.array([0,.2,.5,.8,1.],np.float32); kn=np.digitize(np.nan_to_num(nn),[.05,.35,.65,.95])
    if noise: kn=np.clip(kn+rng.choice([-1]+[0]*7+[1],N),0,4)
    group("ciel",[("n",lev[kn]),("n0",kn==0),("n1",kn==4)],np.isfinite(nn))
    c=cl[i_t,i_s]
    kinds=[(30,),(31,34,35,38),(32,33,39),(36,37)]   # aucun ; cumulus/stratocumulus ; bourgeonnants ou enclume ; couche basse grise, lambeaux
    cok=np.isfinite(c)&(c!=62)
    group("nuages",[(f"cl{q}",np.isin(c,k)) for q,k in enumerate(kinds)],cok)
    hh=ch[i_t,i_s]; group("voile",[("ch0",hh==10),("chv",np.isin(hh,[14,15,16,17]))],np.isfinite(hh)&(hh!=60))
    tt=te[i_t,i_s]; tn2=tt+nz(1.0); group("temperature",[("ta",(tn2-cl_at("T",0))/5),("tabs",(tn2-12)/8)],np.isfinite(tt))
    rh=u[i_t,i_s]; rn=np.clip(rh+nz(6),5,100); group("humidite",[("rh",(rn-75)/20),("rh95",rn>=95)],np.isfinite(rh))
    v=vv[i_t,i_s]; kv=np.digitize(np.nan_to_num(v),[1000,4000,10000,20000])
    if noise: kv=np.where(kv>0,np.clip(kv+rng.choice([-1,0,0,0,0,1],N),1,4),kv)
    group("visibilite",[("v",kv/4),("v0",kv==0),("v1",kv==1)],np.isfinite(v))
    rn1=rr1[i_t,i_s]; wn=ww[i_t,i_s]; now=(rn1>=.2)|((wn>=50)&(wn<=99)&(wn!=76)); group("pluie",[("r",now)],np.isfinite(rn1)|np.isfinite(wn))
    r3=rr3[i_t,i_s]; group("pluie_passee",[("r3",np.digitize(np.nan_to_num(r3),[.2,3])/2)],np.isfinite(r3))
    so=stormy[i_t,i_s]; group("orage",[("o",np.nan_to_num(so))],np.isfinite(so))
    gx,gy=GX[i_t,i_s],GY[i_t,i_s]
    gm=np.hypot(gx,gy); ga=np.arctan2(gy,gx)+nz(.45); gm=np.maximum(gm*(1+nz(.25))+nz(1.0),0)
    group("gradient",[("gx",gm*np.cos(ga)/6),("gy",gm*np.sin(ga)/6),("gm",gm/6)],np.isfinite(gx))
    L=rng.integers(6,13,N); j=np.minimum(i_t+L,T-1); pf=P[j,i_s]
    group("pression_24h",[("dp24",(pf-p+nz(2.2))/(L/8)/8)],np.isfinite(pf)&np.isfinite(p)&(i_t+L<T))
    X=np.stack(f,1); return X,pres,np.array(grp),names
def targets(i_t,i_s,R,i_r=None):
    i_r=i_s if i_r is None else i_r
    m,h=mon2[i_t,i_s],hour[i_t]//3
    B=np.stack([Y[b][i_t,i_s] for b in BIN],1)
    Tn=np.stack([TT[q][i_t,i_s]-R["T"][i_r,m,(h+q//3)%8] for q in(3,6,12)],1)/5
    F=np.stack([FF[q][i_t,i_s] for q in(3,6,12)],1)
    U=np.stack([UU[q][i_t,i_s] for q in(3,6,12)]+[VV[q][i_t,i_s] for q in(3,6,12)],1)/6
    K=np.stack([SK[q][i_t,i_s] for q in(3,6,12)],1)
    return B,Tn,F,U,K
def index(years,stations,step=1):
    q=np.isin(year,years); q[-5:]=False
    it,is_=np.meshgrid(np.where(q)[0][::step],np.array(stations),indexing="ij"); return it.ravel(),is_.ravel()

def near_table(C,dself,exclude=(),rng=None,drop=0.,noself=0.,trained=None):
    """Climat vu par un opérateur situé à `dself` km de la station (nombre ou tirage) ; variantes aléatoires si rng."""
    R={k:np.zeros_like(v) for k,v in C.items()}
    for i in range(S):
        d=np.hypot((lon-lon[i])*111.2*np.cos(np.radians(lat[i])),(lat-lat[i])*111.2)+0.15*np.abs(alt-alt[i])
        ds=dself if rng is None else rng.uniform(0,dself); d=d.copy(); 
        if rng is not None: d=np.maximum(d+rng.uniform(-ds,ds,S),1)
        d[i]=ds
        bad=np.array([j in exclude and j!=i for j in range(S)])
        if rng is not None: bad|=(rng.random(S)<drop)&(np.arange(S)!=i); bad[i]=rng.random()<noself
        d[bad]=1e9; o=np.argsort(d)[:4]; w=1/(d[o]+30)**2; w/=w.sum()
        for k,v in C.items(): R[k][i]=np.tensordot(w,v[o],1)
    return R
def stack_tables(L): return {k:np.concatenate([r[k] for r in L]) for k in L[0]}

NLOC=0
ISOLE=np.array([sorted(np.hypot((lon-lon[i])*111.2*np.cos(np.radians(lat[i])),(lat0-lat0[i])*111.2))[2]>300 for i in range(S)])
def _phi(la,mo,hs):
    """Base du climat moyen : latitude, saison (mois ramené au nord), heure solaire."""
    L=la/45.0; a=2*np.pi*(mo+.5)/12; b=2*np.pi*hs/24; o=np.ones(np.broadcast(la,mo,hs).shape)
    F=[o,L*o,L*L*o]
    for z in (np.sin(a),np.cos(a)): F+=[z*o,z*L*o,z*L*L*o]
    for z in (np.sin(b),np.cos(b),np.sin(2*b),np.cos(2*b)): F+=[z*o,z*L*o]
    F+=[np.cos(b)*np.cos(a)*o*L,np.cos(b)*np.sin(a)*o*L]
    return np.stack([np.broadcast_to(f,o.shape) for f in F],-1)
def _tab(la,lo): 
    mo,h=np.meshgrid(np.arange(12),np.arange(8),indexing="ij"); return _phi(la,mo,(3*h+lo/15.0)%24)
def lgt(p): p=np.clip(p,2e-3,.98); return np.log(p/(1-p))
def world_climate(C,train):
    """Climat moyen selon la latitude, la saison et l'heure solaire, ajusté sur les stations d'apprentissage."""
    B={}
    for k,v in C.items():
        # la métropole compte comme quelques lieux, pas comme 39
        X=[];Yv=[];W=[]
        for i in train:
            y=lgt(v[i]) if k in BIN else v[i]
            if not np.isfinite(y).all(): continue
            X.append(_tab(lat[i],lon[i]).reshape(96,-1)); Yv.append(y.ravel()); W.append(np.full(96,1/np.sum([abs(lat[j]-lat[i])<4 for j in train])))
        X=np.concatenate(X);Yv=np.concatenate(Yv);W=np.concatenate(W)[:,None]
        A=(X*W).T@X+1e-2*np.eye(X.shape[1]); B[k]=np.linalg.solve(A,(X*W).T@Yv)
    return B
def generic_table(C,B,rng=None):
    R={}
    for k,v in C.items():
        t=np.stack([(_tab(lat[i],lon[i])@B[k]) for i in range(S)])
        if rng is not None: t=t+rng.normal(0,{"T":2.5,"ff":.8,"n":.05,"Tsd":.3}.get(k,.35),(S,1,1))
        R[k]=1/(1+np.exp(-t)) if k in BIN else np.maximum(t,.1) if k in("ff","Tsd") else np.clip(t,0,1) if k=="n" else t
    return R
def world_tables(C,B,dself,exclude,rng,NV,NG_):
    global NLOC
    L=[]
    for _ in range(NV):
        r=near_table(C,dself,exclude,rng,drop=.25,noself=.3)
        own=near_table(C,1,(),None); 
        for k in r: r[k][ISOLE]=own[k][ISOLE]
        L.append(r)
    for _ in range(NG_): L.append(generic_table(C,B,rng))
    NLOC=NV; return stack_tables(L)

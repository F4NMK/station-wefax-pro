"""2. Apprentissage (JAX, processeur seul) : python apprendre.py essai | final — environ 2 minutes."""
import pickle
import sys
import time

import jax
import jax.numpy as jnp
import numpy as np
import optax

import donnees_monde as D
from donnees_monde import BIN, GROUPS, S, TRAVAIL, alt, build, climatology, ids, index, targets

MODE=sys.argv[1] if len(sys.argv)>1 else "essai"  # essai : 7 villes et 2022-24 écartées ; final : 39 villes, 2012-2022
HID,EP=96,30
hold=[ids.index(x) for x in("07690","07110","07190","07630","07015","07481","07747")]  # Nice Brest Strasbourg Toulouse Lille Lyon Perpignan
OUTRE_TEST=("71805","61996","61997","61998","61980","78897","81405","67005")
if MODE=="essai": hold+=[ids.index(x) for x in OUTRE_TEST]
low=[i for i in range(S) if alt[i]<=500 and ids[i]!="89642"]
if MODE=="sud": hold=[ids.index(x) for x in ("07690","07650","07661","07643","07747","07761","07790")]
if MODE in("essai","sud"): tr_y=range(2012,2022); trs=[i for i in low if i not in hold]; excl=hold
else: tr_y=range(2012,2023); trs=low; excl=()
rng=np.random.default_rng(0)
C=climatology(list(tr_y)); NV,NGEN=12,8; WB_=D.world_climate(C,trs)
_g=D.generic_table(C,WB_)
for k in C:
    bad=~np.isfinite(C[k]).all((1,2)); C[k][bad]=_g[k][bad]
def tables(): return D.world_tables(C,WB_,60,excl,rng,NV,NGEN)
R=tables()
it,is_=index(list(tr_y),trs); ir=is_+S*rng.integers(0,NV+NGEN,len(it)); Bt,Tt,Ft,Ut,Kt=targets(it,is_,R,ir)
X,pres,grp,names=build(it,is_,R,rng,i_r=ir); print(X.shape,time.perf_counter(),'nan',np.isnan(X).sum(0).nonzero()[0],np.isfinite(R['T']).all())
NG=len(GROUPS); NB=len(BIN)
gm=np.array(grp); mapm=np.zeros((X.shape[1],NG),np.float32)
for q,g in enumerate(gm):
    if g>=0: mapm[q,g]=1
always=(gm<0).astype(np.float32)
nin=X.shape[1]+NG; NOUT=NB+3*2+3*3+6+9
def init(key,sizes):
    ps=[]
    for a,b in zip(sizes[:-1],sizes[1:]):
        key,k=jax.random.split(key); ps.append((jax.random.normal(k,(a,b))*np.sqrt(1/a),jnp.zeros(b)))
    ps[-1]=(ps[-1][0]*.1,ps[-1][1]); return ps
def net(ps,x):
    for w,b in ps[:-1]: x=jax.nn.silu(x@w+b)
    w,b=ps[-1]; return x@w+b
def assemble(X,m): return jnp.concatenate([X*(always+m@mapm.T),m],1)
prior_idx=np.array([names.index("c_"+b) for b in BIN]); cffi=names.index("cff")
def heads(o,X):
    lb=o[:,:NB]+2*X[:,prior_idx]            # part de la climatologie du lieu
    a=NB; Tm=o[:,a:a+3]; Ts=jnp.clip(o[:,a+3:a+6],-3,2)-.5; a+=6
    q50=o[:,a:a+3]+X[:,cffi:cffi+1]*0+0.8; dl=jax.nn.softplus(o[:,a+3:a+6]); du=jax.nn.softplus(o[:,a+6:a+9]); a+=9
    UV=o[:,a:a+6]; a+=6
    return lb,Tm,Ts,(q50-dl,q50,q50+du),UV,o[:,a:a+9].reshape(-1,3,3)
def losses(o,X,B,Tn,F,U,K):
    lb,Tm,Ts,Q,UV,SKL=heads(o,X)
    ok=jnp.isfinite(B); b=jnp.nan_to_num(B); bce=jnp.where(ok,optax.sigmoid_binary_cross_entropy(lb,b),0).sum(0)/jnp.maximum(ok.sum(0),1)
    ok=jnp.isfinite(Tn); t=jnp.nan_to_num(Tn); nll=jnp.where(ok,.5*((t-Tm)*jnp.exp(-Ts))**2+Ts,0).sum(0)/jnp.maximum(ok.sum(0),1)
    ok=jnp.isfinite(F); s=jnp.sqrt(jnp.nan_to_num(F))/2; pin=0
    for tau,q in zip((.1,.5,.9),Q): e=s-q; pin+=jnp.where(ok,jnp.maximum(tau*e,(tau-1)*e),0).sum(0)/jnp.maximum(ok.sum(0),1)
    ok=jnp.isfinite(U); uvl=jnp.where(ok,(jnp.nan_to_num(U)-UV)**2,0).sum(0)/jnp.maximum(ok.sum(0),1)
    ok=K>=0; ce=jnp.where(ok,optax.softmax_cross_entropy_with_integer_labels(SKL,jnp.maximum(K,0)),0).sum(0)/jnp.maximum(ok.sum(0),1)
    return bce,nll,pin,uvl,ce
WB=jnp.array([1,1,1,1.5,2,2,1.5,1.5,2,2,2.])
def loss(ps,X,m,B,Tn,F,U,K):
    bce,nll,pin,uvl,ce=losses(net(ps,assemble(X,m)),X,B,Tn,F,U,K)
    return (WB*bce).sum()+.3*nll.sum()+2*pin.sum()+.3*uvl.sum()+.35*ce.sum()
BS=4096; nst=len(X)//BS*EP
opt=optax.chain(optax.clip_by_global_norm(1.),optax.adamw(optax.warmup_cosine_decay_schedule(0,4e-3,300,nst,2e-5),weight_decay=1e-3))
ps=init(jax.random.PRNGKey(0),[nin,HID,HID,NOUT]); os_=opt.init(ps); print("paramètres",sum(a.size+b.size for a,b in ps))
@jax.jit
def step(ps,os_,*a):
    l,g=jax.value_and_grad(loss)(ps,*a); up,os_=opt.update(g,os_,ps); return optax.apply_updates(ps,up),os_,l
def rmask(pres,rng):
    N=len(pres); q=rng.random((N,1)); q=np.where(rng.random((N,1))<.2,1.0,q)
    return (pres*(rng.random(pres.shape)<q)).astype(np.float32)
t1=time.time()
for ep in range(EP):
    if ep and ep%3==0:
        R=tables(); ir=is_+S*rng.integers(0,NV+NGEN,len(it)); Tt=targets(it,is_,R,ir)[1]
        X,pres,_,_=build(it,is_,R,rng,i_r=ir)
    o=rng.permutation(len(X)); tot=0
    for q in range(len(X)//BS):
        j=o[q*BS:(q+1)*BS]; ps,os_,l=step(ps,os_,X[j],rmask(pres[j],rng),Bt[j],Tt[j],Ft[j],Ut[j],Kt[j]); tot+=l
    print(ep,round(float(tot)/(len(X)//BS),4),round(time.time()-t1),"s",flush=True)
ps=[(np.asarray(a),np.asarray(b)) for a,b in ps]
pickle.dump(dict(ps=ps,names=names,grp=gm,C=C,excl=list(excl),HID=HID,tr_y=list(tr_y),trs=trs,hold=hold,always=always,monde=WB_),open(f"{TRAVAIL}/modele_monde_{MODE}.pkl","wb"))

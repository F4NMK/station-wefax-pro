"""1. Télécharge les observations SYNOP de Météo-France (2012-2024) et les range en tableaux heure x station.

Licence Ouverte Etalab, source Météo-France ; copie CSV du dépôt public EDF-Lab/force. Environ 1 Go, 5 minutes."""
import datetime as dt
import os
import urllib.request

import numpy as np
import polars as pl

TRAVAIL = os.environ.get("IA_METEO_DIR", os.path.join(os.path.expanduser("~"), "ia_meteo_travail"))
URL = "https://raw.githubusercontent.com/EDF-Lab/force/HEAD/src/force/raw_meteo/synop_{}.csv"
os.makedirs(TRAVAIL, exist_ok=True)


def csv(y):
    p = f"{TRAVAIL}/synop_{y}.csv"
    if not os.path.exists(p):
        urllib.request.urlretrieve(URL.format(y), p + ".part")
        os.replace(p + ".part", p)
    return p


cols=["numer_sta","date","pmer","tend","dd","ff","t","td","u","vv","ww","w1","w2","n","nbas","hbas","cl","cm","ch","raf10","rafper","per","rr1","rr3","rr6","nom","latitude","longitude","altitude","code_reg"]
out=[]
for y in range(2012,2025):
    d=pl.read_csv(csv(y),separator=";",columns=cols,infer_schema_length=0,truncate_ragged_lines=True,ignore_errors=True)
    d=d.with_columns([pl.col(c).cast(pl.Float32,strict=False) for c in cols if c not in("numer_sta","date","nom","code_reg","latitude","longitude")]+[pl.col("latitude").cast(pl.Float64,strict=False),pl.col("longitude").cast(pl.Float64,strict=False)])
    d=d.with_columns(pl.col("date").str.to_datetime(format="%+",strict=False,time_unit="us").dt.convert_time_zone("UTC"))
    out.append(d)
d=pl.concat(out).filter(pl.col("latitude").is_not_null()).unique(["numer_sta","date"]).sort(["numer_sta","date"])
d.write_parquet(f"{TRAVAIL}/syn.parquet")
st=d.group_by("numer_sta").agg(pl.col("nom").first(),pl.col("latitude").median(),pl.col("longitude").median(),pl.col("altitude").median()).sort("numer_sta")
ids=st["numer_sta"].to_list(); S=len(ids)
t0=dt.datetime(2012,1,1,tzinfo=dt.timezone.utc)
d=d.with_columns(((pl.col("date")-t0).dt.total_seconds()/10800).round().cast(pl.Int32).alias("k"),pl.col("numer_sta").replace_strict(ids,list(range(S)),return_dtype=pl.Int32).alias("s"))
T=int(d["k"].max())+1
k,s=d["k"].to_numpy(),d["s"].to_numpy()
A={}
for c in("pmer","tend","dd","ff","t","td","u","vv","ww","w1","n","cl","ch","rafper","raf10","rr1","rr3"):
    a=np.full((T,S),np.nan,np.float32); a[k,s]=d[c].cast(pl.Float32).to_numpy(); A[c]=a
lat,lon,alt=(st[c].to_numpy().astype(float) for c in("latitude","longitude","altitude"))
P=A["pmer"]/100; P[(P<950)|(P>1060)]=np.nan
print("T",T,"S",S)
# gradient de pression autour de chaque station (plan ajusté sur les voisines à moins de 600 km, sans elle-même)
def km(i):
    return np.c_[(lon-lon[i])*111.2*np.cos(np.radians(lat[i])),(lat-lat[i])*111.2]
GX=np.full((T,S),np.nan,np.float32);GY=GX.copy();P0=GX.copy()
for i in range(S):
    xy=km(i); r=np.hypot(*xy.T); j=np.where((r<600)&(r>1))[0]
    w=np.exp(-(r[j]/350)**2); X=np.c_[np.ones(len(j)),xy[j]/500]
    p=P[:,j]; m=np.isfinite(p); W=m*w; q=np.where(m,p,0)-1013
    XtX=np.einsum('tj,ja,jb->tab',W,X,X); Xty=np.einsum('tj,ja,tj->ta',W,X,np.where(m,q,0))
    ok=m.sum(1)>=8; b=np.full((T,3),np.nan); b[ok]=np.linalg.solve(XtX[ok]+1e-6*np.eye(3),Xty[ok][...,None])[...,0]
    P0[:,i]=b[:,0]+1013; GX[:,i]=b[:,1]; GY[:,i]=b[:,2]
print(st.to_pandas().to_string() if 0 else "\n".join(f"{i} {r}" for i,r in enumerate(st.rows())));print("écart pression analysée / mesurée",np.nanstd(P0-P,axis=0).round(2)[:12], "grad sd",np.nanstd(GX),np.nanstd(GY))
np.savez_compressed(f"{TRAVAIL}/grid.npz",ids=ids,nom=st["nom"].to_list(),lat=lat,lon=lon,alt=alt,P=P,GX=GX,GY=GY,P0=P0,**{c:A[c] for c in A if c!="pmer"})

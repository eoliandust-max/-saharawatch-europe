import datetime as dt
import time, json
from pathlib import Path
import requests
import numpy as np
import xarray as xr
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

out=Path("daily-evidence")
out.mkdir(exist_ok=True)
now=dt.datetime.now(dt.timezone.utc)
base="https://nomads.ncep.noaa.gov/cgi-bin/filter_gfs_0p25.pl"
def download(run,lead):
    params={"dir":f"/gfs.{run:%Y%m%d}/{run:%H}/atmos","file":f"gfs.t{run:%H}z.pgrb2.0p25.f{lead:03d}","subregion":"","leftlon":-35,"rightlon":50,"toplat":75,"bottomlat":15}
    for v in ("PRMSL","TMP","UGRD","VGRD","HGT","RH","VVEL","HCDC","TCDC","DSWRF"): params["var_"+v]="on"
    for l in ("mean_sea_level","2_m_above_ground","850_mb","700_mb","500_mb","300_mb","250_mb","200_mb","surface","high_cloud_layer","entire_atmosphere"): params["lev_"+l]="on"
    r=requests.get(base,params=params,timeout=90)
    r.raise_for_status()
    if not r.content.startswith(b"GRIB"): raise ValueError("Not GRIB")
    path=out/f"gfs-{lead:03d}.grib2"
    path.write_bytes(r.content)
    return path,r.url
def field(path,kind,level,short):
    filt={"typeOfLevel":kind,"shortName":short}
    if level is not None: filt["level"]=level
    with xr.open_dataset(path,engine="cfgrib",backend_kwargs={"filter_by_keys":filt,"indexpath":""}) as ds:
        a=next(iter(ds.data_vars.values())).load()
    return a.assign_coords(longitude=((a.longitude+180)%360)-180).sortby("longitude")
report={"retrieved_utc":now.isoformat(),"source":"NOAA GFS 0.25 degree","forecasts":[],"errors":[]}
run=now.replace(hour=now.hour//6*6,minute=0,second=0,microsecond=0)-dt.timedelta(hours=6)
for attempt in range(4):
    try:
        path,url=download(run,0)
        break
    except Exception as e:
        report["errors"].append(str(e));run-=dt.timedelta(hours=6);time.sleep(10)
else:
    (out/"gfs-summary.json").write_text(json.dumps(report));print("GFS_SUMMARY "+json.dumps(report));raise SystemExit(0)
report["run_utc"]=run.isoformat()
for lead in (0,24,48,72):
    item={"lead_hours":lead,"valid_utc":(run+dt.timedelta(hours=lead)).isoformat(),"fields":{}}
    try:
        if lead: time.sleep(10);path,url=download(run,lead)
        item["url"]=url
        specs=[("MSLP","meanSea",None,"prmsl",.01,0,"hPa"),("T850","isobaricInhPa",850,"t",1,-273.15,"C"),("Z500","isobaricInhPa",500,"gh",1,0,"m"),("RH700","isobaricInhPa",700,"r",1,0,"%"),("omega700","isobaricInhPa",700,"w",1,0,"Pa/s"),("RH250","isobaricInhPa",250,"r",1,0,"%"),("RH200","isobaricInhPa",200,"r",1,0,"%"),("T2m","heightAboveGround",2,"2t",1,-273.15,"C"),("high_cloud","highCloudLayer",None,"hcc",1,0,"%"),("solar","surface",None,"dswrf",1,0,"W/m2")]
        arrays={}
        for name,kind,level,short,scale,offset,unit in specs:
            try: arrays[name]=(field(path,kind,level,short)*scale+offset,unit)
            except Exception as e: item["fields"][name]={"error":str(e)}
        for lev in (850,300):
            try:
                u=field(path,"isobaricInhPa",lev,"u");v=field(path,"isobaricInhPa",lev,"v")
                arrays[f"wind{lev}"]=(np.hypot(u,v),"m/s")
                arrays[f"u{lev}"]=(u,"m/s");arrays[f"v{lev}"]=(v,"m/s")
            except Exception as e: item["fields"][f"wind{lev}"]={"error":str(e)}
        for name,(a,unit) in arrays.items():
            try:
                a=a.squeeze()
                if a.ndim!=2: raise ValueError("Unexpected dimensions")
                vals=np.asarray(a.values); valid=np.isfinite(vals)
                if not valid.any(): raise ValueError("No valid data")
                extrema={}
                for label,idx in [("min",np.nanargmin(vals)),("max",np.nanargmax(vals))]:
                    i,j=np.unravel_index(idx,vals.shape);extrema[label]={"value":round(float(vals[i,j]),2),"lat":float(a.latitude[i]),"lon":float(a.longitude[j])}
                points={}
                for lat in (30,40,47,55,65):
                    for lon in (-20,0,10,20,30,40):
                        points[f"{lat},{lon}"]=round(float(a.sel(latitude=lat,longitude=lon,method="nearest")),2)
                item["fields"][name]={"unit":unit,"extrema":extrema,"grid_samples":points,"Budapest":round(float(a.sel(latitude=47.5,longitude=19.04,method="nearest")),2)}
                fig,ax=plt.subplots(figsize=(10,7));im=ax.contourf(a.longitude,a.latitude,vals,levels=20);fig.colorbar(im,ax=ax,label=unit);ax.set(title=f"GFS {run:%Y-%m-%d %HZ} +{lead}h {name}",xlabel="Longitude",ylabel="Latitude");ax.grid();fig.savefig(out/f"{name}-{lead:03d}.png",dpi=110);plt.close(fig)
            except Exception as e: item["fields"][name]={"error":str(e)}
    except Exception as e: item["error"]=str(e)
    report["forecasts"].append(item)
(out/"gfs-summary.json").write_text(json.dumps(report,indent=2))
print("GFS_SUMMARY "+json.dumps(report))

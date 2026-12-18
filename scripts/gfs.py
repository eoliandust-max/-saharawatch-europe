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
    for v in ("PRMSL","TMP","UGRD","VGRD","HGT","RH","VVEL","HCDC","TCDC","DSWRF","SPFH","PRES","APCP"): params["var_"+v]="on"
    for l in ("mean_sea_level","2_m_above_ground","850_mb","700_mb","500_mb","300_mb","250_mb","200_mb","surface","high_cloud_layer","entire_atmosphere","entire_atmosphere_(considered_as_a_single_layer)"): params["lev_"+l]="on"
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
        specs=[("MSLP","meanSea",None,"prmsl",.01,0,"hPa"),("T850","isobaricInhPa",850,"t",1,-273.15,"C"),("Z500","isobaricInhPa",500,"gh",1,0,"m"),("RH700","isobaricInhPa",700,"r",1,0,"%"),("omega700","isobaricInhPa",700,"w",1,0,"Pa/s"),("RH250","isobaricInhPa",250,"r",1,0,"%"),("RH200","isobaricInhPa",200,"r",1,0,"%"),("T2m","heightAboveGround",2,"2t",1,-273.15,"C"),("high_cloud","highCloudLayer",None,"hcc",1,0,"%"),("solar","surface",None,"dswrf",1,0,"W/m2"),("T250","isobaricInhPa",250,"t",1,-273.15,"C"),("T200","isobaricInhPa",200,"t",1,-273.15,"C"),("Z300","isobaricInhPa",300,"gh",1,0,"m"),("surface_pressure","surface",None,"sp",0.01,0,"hPa")]
        arrays={}
        for name,kind,level,short,scale,offset,unit in specs:
            try: arrays[name]=(field(path,kind,level,short)*scale+offset,unit)
            except Exception as e: item["fields"][name]={"error":repr(e)}
        for lev in (850,700,300):
            try:
                u=field(path,"isobaricInhPa",lev,"u");v=field(path,"isobaricInhPa",lev,"v")
                arrays[f"wind{lev}"]=(np.hypot(u,v),"m/s")
                arrays[f"u{lev}"]=(u,"m/s");arrays[f"v{lev}"]=(v,"m/s")
            except Exception as e: item["fields"][f"wind{lev}"]={"error":str(e)}
        # Derive horizontal temperature advection; negative = cooling.
        try:
            t=arrays["T850"][0]; u=arrays["u850"][0]; v=arrays["v850"][0]
            rad=np.pi/180; R=6371000.
            dtdy,dtdx=np.gradient(t.values,t.latitude.values*rad,t.longitude.values*rad)
            zonal=dtdx/(R*np.cos(t.latitude.values[:,None]*rad)); merid=dtdy/R
            adv=t.copy(data=-86400*(u.values*zonal+v.values*merid))
            if "surface_pressure" in arrays: adv=adv.where(arrays["surface_pressure"][0]>=850)
            arrays["T850_advection"]=(adv,"K/day")
            arrays["T850_gradient"]=(t.copy(data=np.hypot(zonal,merid)*100000),"K/100km")
        except Exception as e: item["fields"]["T850_advection"]={"error":repr(e)}
        # Eulerian indicator only, not a trajectory-based WCB identification.
        try:
            rh=arrays["RH700"][0]; w=arrays["omega700"][0]; v=arrays["v700"][0]
            arrays["moist_ascent_proxy"]=(((rh>=80)&(w<=-.1)&(v>=5)).astype(float)*100,"% indicator (0 or 100)")
        except Exception as e: item["fields"]["moist_ascent_proxy"]={"error":repr(e)}
        # RHi from specific humidity and ice saturation vapor pressure (Murphy & Koop 2005).
        for lev in (250,200):
            try:
                q=field(path,"isobaricInhPa",lev,"q")
                tk=arrays[f"T{lev}"][0]+273.15
                e=q*(lev*100)/(.622+.378*q)
                esi=np.exp(9.550426-5723.265/tk+3.53068*np.log(tk)-.00728332*tk)
                arrays[f"RHi{lev}"]=(100*(e/esi).where(tk<273.15),"% w.r.t. ice (derived)")
            except Exception as e: item["fields"][f"RHi{lev}"]={"error":repr(e)}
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
                def point(lat,lon):
                    x=float(a.sel(latitude=lat,longitude=lon,method="nearest"))
                    return round(x,2) if np.isfinite(x) else None
                regions={}
                for region,(x0,y0,x1,y1) in {"Hungary_box":(16,45.7,23,48.7),"Carpathian_Basin":(15,44,26,50),"Western_Mediterranean":(-6,35,10,44),"Central_Mediterranean":(10,30,20,45),"Eastern_Mediterranean":(20,30,36,42),"North_Africa":(-15,20,35,35)}.items():
                    z=a.where((a.longitude>=x0)&(a.longitude<=x1)&(a.latitude>=y0)&(a.latitude<=y1),drop=True).values
                    if np.isfinite(z).any(): regions[region]={"min":round(float(np.nanmin(z)),2),"max":round(float(np.nanmax(z)),2),"median":round(float(np.nanmedian(z)),2)}
                    if name=="moist_ascent_proxy" and np.isfinite(z).any(): regions[region]["grid_fraction_percent"]=round(float(np.nanmean(z)),1)
                item["fields"][name]={"unit":unit,"extrema":extrema,"grid_samples":points,"Budapest":point(47.5,19.04),"Kaposvar":point(46.36,17.79),"regions":regions}
                if name.startswith(("u","v")) and name[1:].isdigit(): continue
                fig,ax=plt.subplots(figsize=(10,7));im=ax.contourf(a.longitude,a.latitude,vals,levels=20);fig.colorbar(im,ax=ax,label=unit);ax.set(title=f"GFS {run:%Y-%m-%d %HZ} +{lead}h {name}",xlabel="Longitude",ylabel="Latitude");ax.grid();fig.savefig(out/f"{name}-{lead:03d}.png",dpi=110);plt.close(fig)
            except Exception as e: item["fields"][name]={"error":str(e)}
    except Exception as e: item["error"]=str(e)
    report["forecasts"].append(item)
(out/"gfs-summary.json").write_text(json.dumps(report,indent=2))
print("GFS_SUMMARY "+json.dumps(report))

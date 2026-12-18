"""Read the public rendered MONARCH point-profile plot; publish concentration classes, not raw fields."""
import base64
import datetime as dt
import json
import math
import re
import time
from pathlib import Path
from urllib.parse import urlencode
from playwright.sync_api import sync_playwright
import numpy as np

OUT=Path("daily-evidence");OUT.mkdir(exist_ok=True)
BASE="https://dust.aemet.es/daily_dashboard/"
UTC=dt.timezone.utc
POINTS={"Budapest":(47.50,19.04),"Kaposvar":(46.36,17.79)}
BOUNDS=[0,5,20,50,200,500,2000,5000,20000]
report={"retrieved_utc":dt.datetime.now(UTC).isoformat(),"provider":"WMO Barcelona Dust Regional Center and SDS-WAS NAMEE partners","model":"MONARCH","unit":"ug/m3","method":"Public dashboard point profile chart (visually rendered Plotly contour); only concentration classes exported.","points":{},"errors":[]}
def save():
    (OUT/"bsc-profiles.json").write_text(json.dumps(report,indent=2,ensure_ascii=False))
def cls(value):
    try:
        v=float(value)
        if not math.isfinite(v) or v<0:return None
    except Exception:return None
    for a,b in zip(BOUNDS,BOUNDS[1:]):
        if a<=v<b:return {"lower":a,"upper":b}
    return {"lower":BOUNDS[-1],"upper":None}
def arr(v):
    if isinstance(v,dict) and "bdata" in v:
        a=np.frombuffer(base64.b64decode(v["bdata"]),dtype=np.dtype(v["dtype"]))
        if v.get("shape"):
            sh=v["shape"];sh=[int(x) for x in sh.split(",")] if isinstance(sh,str) else sh
            a=a.reshape(sh)
        return a
    return np.asarray(v)
def parse_time(v):
    s=str(v).replace("Z","+00:00").strip()
    x=dt.datetime.fromisoformat(s)
    return (x.replace(tzinfo=UTC) if x.tzinfo is None else x.astimezone(UTC)).isoformat()

def tile_point(page,lat,lon):
    imgs=page.locator("img.leaflet-tile").evaluate_all("(els)=>els.map(i=>({url:i.currentSrc||i.src,r:i.getBoundingClientRect().toJSON()}))")
    for x in imgs:
        m=re.search(r"/(\d+)/(\d+)/(\d+)(?:@\dx)?\.(?:png|jpg|jpeg|webp)(?:\?|$)",x["url"])
        if not m:continue
        z,tx,ty=map(int,m.groups());n=2**z
        px=(lon+180)/360*n
        py=(1-math.asinh(math.tan(math.radians(lat)))/math.pi)/2*n
        if not(tx<=px<tx+1 and ty<=py<ty+1):continue
        r=x["r"];sx=r["x"]+(px-tx)*r["width"];sy=r["y"]+(py-ty)*r["height"]
        if 0<sx<1600 and 0<sy<1200:return sx,sy
    raise ValueError("No visible standard Web Mercator map tile covers target point; "+str([x["url"] for x in imgs[:5]]))
def collect_point(page,name,lat,lon):
    result={"requested_lat":lat,"requested_lon":lon}
    try:
        page.goto(BASE+"?"+urlencode({"tab":"forecast","var":"concentration","model":"monarch","step":"00"}),wait_until="domcontentloaded",timeout=45000)
        page.locator("#monarch-levels-slider-container").wait_for(timeout=20000)
        page.locator(".rc-slider-mark-text").get_by_text("24",exact=True).click(timeout=15000)
        page.get_by_text(re.compile(r"Valid:.*H\+24")).first.wait_for(timeout=15000)
        page.locator("img.leaflet-tile").first.wait_for(timeout=15000)
        page.wait_for_timeout(1200)
        x,y=tile_point(page,lat,lon)
        page.mouse.click(x,y)
        button=page.get_by_role("button",name="EXPLORE VERTICAL PROFILES")
        button.wait_for(timeout=20000)
        popup=page.locator(".leaflet-popup-content").inner_text(timeout=6000)
        result["popup"]=popup[:600]
        m=re.search(r"Lat\s*([\d.]+)\s*[º°]\s*N,\s*Lon\s*([\d.]+)\s*[º°]\s*E",popup)
        if not m:raise ValueError("No verifiable displayed coordinates: "+popup)
        actual_lat,actual_lon=map(float,m.groups());result.update(actual_lat=actual_lat,actual_lon=actual_lon)
        if abs(actual_lat-lat)>.2 or abs(actual_lon-lon)>.2:raise ValueError("Clicked profile exceeds 0.2 degree spatial tolerance")
        button.click(timeout=10000)
        page.get_by_text(re.compile(r"Dust Conc\..*vertical profile @ lat")).first.wait_for(timeout=35000)
        page.wait_for_timeout(1000)
        plots=page.locator(".js-plotly-plot").evaluate_all("""els=>els.map(el=>({
            title:el.layout?.title?.text||el._fullLayout?.title?.text,
            ytitle:el._fullLayout?.yaxis?.title?.text,
            traces:(el.data||[]).map(t=>({type:t.type,x:t.x,y:t.y,z:t.z,contours:t.contours,name:t.name,hovertemplate:t.hovertemplate,zmin:t.zmin,zmax:t.zmax,colorscale:t.colorscale,colorbar:t.colorbar,showscale:t.showscale})),
            annotations:el.layout?.annotations
        }))""")
        plot=next((p for p in plots if "vertical profile" in str(p.get("title","")).lower()),None)
        if not plot:raise ValueError("Rendered point-profile Plotly chart not found")
        result["title"]=plot["title"];result["height_axis_title"]=plot.get("ytitle")
        trace=next((t for t in plot["traces"] if t.get("x") is not None and t.get("y") is not None and t.get("z") is not None),None)
        if not trace:raise ValueError("Profile chart has no x/y/z contour trace; trace types="+str([t.get("type") for t in plot["traces"]]))
        xx=arr(trace["x"]);yy=arr(trace["y"]);zz=arr(trace["z"])
        if xx.ndim!=1 or yy.ndim!=1 or zz.ndim!=2:raise ValueError(f"Unexpected chart shapes: {xx.shape} {yy.shape} {zz.shape}")
        if zz.shape!=(len(yy),len(xx)):raise ValueError(f"Chart shape does not match axes: {zz.shape}")
        dates=[parse_time(v) for v in xx.tolist()]
        heights=[float(v) for v in yy.tolist()]
        if any(not math.isfinite(h) for h in heights):raise ValueError("Invalid height axis")
        # Cross-check chart units against the same point's displayed surface-concentration popup.
        check=re.search(r"([0-9]+(?:\.[0-9]+)?)\s*µg/m³.*?DATE\s+(\d{1,2}\s+[A-Za-z]{3}\s+\d{4}\s+\d{2})UTC",popup,re.S)
        if not check or 0 not in heights:raise ValueError("Surface popup units/time or chart zero-height row not verified")
        popup_value=float(check.group(1))
        popup_time=dt.datetime.strptime(check.group(2),"%d %b %Y %H").replace(tzinfo=UTC).isoformat()
        if popup_time not in dates:raise ValueError("Surface popup time missing in profile")
        surface_value=float(zz[heights.index(0),dates.index(popup_time)])
        result["trace_metadata"]=[{k:t.get(k) for k in ("type","name","contours","hovertemplate","zmin","zmax","showscale")} for t in plot["traces"]]
        result["surface_crosscheck"]={"valid_utc":popup_time,"popup_concentration_ug_m3":popup_value,"profile_concentration_ug_m3":surface_value,"agreement":bool(math.isfinite(surface_value) and abs(surface_value-popup_value)<=max(.015,.03*popup_value))}
        print("PROFILE_CHECK",name,json.dumps({"crosscheck":result["surface_crosscheck"],"traces":result["trace_metadata"]}),flush=True)
        if not result["surface_crosscheck"]["agreement"]:raise ValueError("Profile chart concentration does not agree with the displayed surface popup")
        result["height_m"]=heights
        result["valid_utc"]=dates
        result["height_time_classes"]=[[cls(v) for v in row] for row in zz]
        if not any(v is not None for row in result["height_time_classes"] for v in row):raise ValueError("All chart values missing")
        result["dashboard_url"]=page.url
        result["data_verified"]=True
        result["time_note"]="Chart x-axis timestamps interpreted in UTC in accordance with the dashboard's explicit UTC popup and forecast step labels."
    except Exception as exc:
        result["data_verified"]=False;result["error"]=str(exc)
        try:result["visible_excerpt"]=page.locator("body").inner_text(timeout=3000)[-1300:]
        except Exception:pass
    return result

try:
    with sync_playwright() as p:
        browser=p.chromium.launch(headless=True);page=browser.new_page(viewport={"width":1600,"height":1200})
        for name,(lat,lon) in POINTS.items():
            r=collect_point(page,name,lat,lon)
            report["points"][name]=r;save()
            print("PROFILE",name,r.get("data_verified"),r.get("actual_lat"),r.get("actual_lon"),len(r.get("height_m",[])),len(r.get("valid_utc",[])),r.get("error",""),flush=True)
        browser.close()
except Exception as exc:
    report["errors"].append(str(exc))
finally:
    save()

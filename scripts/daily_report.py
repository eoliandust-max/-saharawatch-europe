import datetime as dt
import json
from pathlib import Path
import requests
from shapely.geometry import shape, box, Point
from shapely import make_valid

out=Path("daily-evidence")
out.mkdir(exist_ok=True)
now=dt.datetime.now(dt.timezone.utc)
report={"retrieved_utc":now.isoformat(),"dust":[],"weather":[]}
s=requests.Session()
for offset in (0,1):
    day=(now-dt.timedelta(days=offset)).strftime("%Y%m%d")
    url=f"https://dust.aemet.es/daily_dashboard/assets/geojsons/median/geojson/{day}/00_{day}_OD550_DUST.geojson"
    try:
        r=s.get(url,timeout=60);r.raise_for_status()
        data=r.json()
        features=data["features"]
        if not features: raise ValueError("Empty feature collection")
        (out/f"dod-{day}.geojson").write_text(json.dumps(data))
        entry={"url":url,"file_date":day,"feature_count":len(features),"sample_properties":[f.get("properties") for f in features[:20]],"valid_time":"unverified"}
        regions={"Hungary vicinity":(16,45.7,23,48.7),"Carpathian Basin":(15,44,26,50),"Western Mediterranean":(-6,35,10,44),"Central Mediterranean":(10,30,20,45),"Eastern Mediterranean":(20,30,36,42),"North Africa":(-15,20,35,35),"Central Europe":(8,47,25,55),"Western Europe":(-10,43,8,55)}
        entry["regions"]={}
        parsed=[(make_valid(shape(f["geometry"])),f["properties"].get("value")) for f in features if f.get("geometry") and not f.get("properties",{}).get("nan_data")]
        for name,bounds in regions.items():
            region=box(*bounds)
            hits=[]
            for geom,value in parsed:
                if geom.intersects(region) and geom.intersection(region).area>0:
                    hits.append(value)
            entry["regions"][name]={"bounds":bounds,"intersecting_class_values":sorted(set(v for v in hits if isinstance(v,(int,float))))}
        entry["point_classes"]={}
        for name,xy in {"Budapest":(19.04,47.5),"Kaposvar":(17.79,46.36)}.items():
            entry["point_classes"][name]=[f["properties"].get("value") for f in features if f.get("geometry") and not f.get("properties",{}).get("nan_data") and make_valid(shape(f["geometry"])).covers(Point(*xy))]
        report["dust"].append(entry)
        # Browser-based label pairing confirms three-hour file step convention; fallback retains payloads but not independently verified dates.
        for prefix in ("04","08","16","24"):
            probe_url=url.replace(f"/00_{day}",f"/{prefix}_{day}")
            try:
                pr=s.get(probe_url,timeout=25);pr.raise_for_status();pdata=pr.json()
                if not pdata.get("features"): raise ValueError("Empty feature collection")
                geoms=[(make_valid(shape(f["geometry"])),f["properties"].get("value")) for f in pdata["features"] if f.get("geometry") and not f.get("properties",{}).get("nan_data")]
                ranges={name:sorted(set(v for g,v in geoms if isinstance(v,(int,float)) and g.intersects(box(*bounds)) and g.intersection(box(*bounds)).area>0)) for name,bounds in regions.items()}
                report["dust"].append({"url":probe_url,"file_date":day,"filename_prefix":prefix,"valid_time":"unverified","feature_count":len(pdata["features"]),"regions":{k:{"bounds":regions[k],"intersecting_class_values":v} for k,v in ranges.items()}})
            except Exception as e: report["dust"].append({"url":probe_url,"filename_prefix":prefix,"error":str(e)})
        break
    except Exception as e:
        report["dust"].append({"url":url,"error":str(e)})
from playwright.sync_api import sync_playwright
with sync_playwright() as p:
    browser=p.chromium.launch()
    page=browser.new_page(viewport={"width":1600,"height":1200})
    for name,url in [("HungaroMet","https://mobil.met.hu/"),("ECMWF","https://charts.ecmwf.int/"),("DWD","https://www.dwd.de/EN/weather/weather_climate_local/europe_forecast/europe_forecast_node.html"),("CAMS","https://atmosphere.copernicus.eu/charts/packages/cams/")]:
        try:
            response=page.goto(url,wait_until="domcontentloaded",timeout=45000)
            page.wait_for_timeout(5000)
            body=page.locator("body").inner_text(timeout=10000)
            page.screenshot(path=str(out/f"{name}.png"),full_page=True)
            report["weather"].append({"source":name,"url":page.url,"status":response.status,"visible_text":body[:16000],"chart_verified":False})
        except Exception as e: report["weather"].append({"source":name,"error":str(e)})
    browser.close()
(out/"summary.json").write_text(json.dumps(report,indent=2,ensure_ascii=False))
print(json.dumps(report,ensure_ascii=False))

import datetime as dt
import json
from pathlib import Path
import requests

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
        report["dust"].append(entry)
        break
    except Exception as e:
        report["dust"].append({"url":url,"error":str(e)})
from playwright.sync_api import sync_playwright
with sync_playwright() as p:
    browser=p.chromium.launch()
    page=browser.new_page(viewport={"width":1600,"height":1200})
    for name,url in [("HungaroMet","https://www.met.hu/idojaras/elorejelzes/"),("ECMWF","https://charts.ecmwf.int/"),("DWD","https://www.dwd.de/EN/weather/weather_climate_local/europe_forecast/europe_forecast_node.html"),("CAMS","https://atmosphere.copernicus.eu/charts/packages/cams/")]:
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

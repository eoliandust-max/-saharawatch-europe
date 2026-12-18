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
# Public model point forecasts, not observed synoptic charts.
for name,lat,lon in [("Hungary",47.1,19.5),("Western Mediterranean",38,2),("Central Mediterranean",36,15),("Eastern Mediterranean",34,28),("North Africa",28,10),("Atlantic",45,-20),("Central Europe",50,15)]:
    try:
        params={"latitude":lat,"longitude":lon,"hourly":"pressure_msl,cloud_cover,temperature_2m,temperature_850hPa,geopotential_height_500hPa,wind_speed_300hPa,wind_direction_300hPa,wind_speed_850hPa,wind_direction_850hPa","forecast_days":4,"models":"ecmwf_ifs025","timezone":"GMT"}
        r=s.get("https://api.open-meteo.com/v1/forecast",params=params,timeout=45);r.raise_for_status()
        d=r.json(); h=d["hourly"]
        rows=[{k:v[i] for k,v in h.items()} for i in range(0,len(h["time"]),6)]
        report["weather"].append({"region":name,"source":r.url,"units":d.get("hourly_units"),"samples":rows})
    except Exception as e: report["weather"].append({"region":name,"error":str(e)})
(out/"summary.json").write_text(json.dumps(report,indent=2,ensure_ascii=False))
print(json.dumps(report,ensure_ascii=False))

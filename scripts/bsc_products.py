"""Read the public BDRC dashboard: pair actual GeoJSON responses with displayed time and level.
No registered THREDDS access, guessed profile data, or model-file downloads.
"""
import datetime as dt
import json
import re
import time
from pathlib import Path
from urllib.parse import urlencode, urlparse
from playwright.sync_api import sync_playwright
from shapely.geometry import shape, box, Point
from shapely import make_valid

OUT=Path("daily-evidence")
OUT.mkdir(exist_ok=True)
BASE="https://dust.aemet.es/daily_dashboard/"
GUIDE="https://dust.aemet.es/products/user-guide"
UTC=dt.timezone.utc
REGIONS={"Hungary vicinity":(16,45.7,23,48.7),"Carpathian Basin":(15,44,26,50),"Western Mediterranean":(-6,35,10,44),"Central Mediterranean":(10,30,20,45),"Eastern Mediterranean":(20,30,36,42),"North Africa":(-15,20,35,35),"Central Europe":(8,47,25,55),"Western Europe":(-10,43,8,55)}
POINTS={"Budapest":(19.04,47.5),"Kaposvar":(17.79,46.36)}
# Class ranges from the BDRC user guide and SDS-WAS published palette.
DOD_BOUNDS=[0,.1,.2,.4,.8,1.2,1.6,3.2,6.4]
CONC_BOUNDS=[0,5,20,50,200,500,2000,5000,20000]
LEADS=[0,12,24,48,72]
LEVELS=[0,1000,3000,4000,6000,8000,10000,12000]
DEADLINE=time.monotonic()+360
report={"retrieved_utc":dt.datetime.now(UTC).isoformat(),"provider":"WMO Barcelona Dust Regional Center and SDS-WAS NAMEE partners","documentation":GUIDE,"median_dod":[],"monarch_concentration":[],"monarch_load":[],"errors":[],"method":"Public dashboard rendered labels paired with captured dashboard GeoJSON responses; no numerical model files or credentials.","height_reference":"Dashboard labels in meters; MSL/AGL not explicitly established in the inspected guide. Surface is distinct from elevated levels.","time_note":"Displayed H+xx is the dashboard forecast step. Nominal base is derived from the displayed valid time minus lead, not individual contributing model initialization. MULTI-MODEL is updated multiple times a day. MONARCH H+00 AOD/surface concentration may use the previous-day analysis per BDRC guide."}

def class_range(v,bounds):
    if not isinstance(v,(int,float)) or v<0: return None
    # Values are class representatives, not the underlying grid concentrations.
    for a,b in zip(bounds,bounds[1:]):
        if a <= v < b:
            return {"lower":a,"upper":b}
    return {"lower":bounds[-1],"upper":None}

def summarize_features(data,bounds):
    fs=data.get("features")
    if data.get("type")!="FeatureCollection" or not isinstance(fs,list) or not fs:
        raise ValueError("Missing or empty GeoJSON FeatureCollection")
    parsed=[]
    for f in fs:
        p=f.get("properties") or {}
        v=p.get("value")
        if p.get("nan_data") or not isinstance(v,(int,float)) or not f.get("geometry"): continue
        geom=make_valid(shape(f["geometry"]))
        if not geom.is_empty: parsed.append((geom,v))
    if not parsed: raise ValueError("No classified non-missing geometries")
    result={"feature_count":len(fs),"nonmissing_feature_count":len(parsed),
            "class_values":sorted({v for _,v in parsed}),"regions":{},"point_classes":{},"point_class_ranges":{}}
    def ranges(vals): return [class_range(v,bounds) for v in vals] if bounds else None
    for name,b in REGIONS.items():
        region=box(*b)
        vals=sorted({v for g,v in parsed if g.intersects(region) and g.intersection(region).area>0})
        result["regions"][name]={"bounds":b,"intersecting_class_values":vals,"intersecting_class_ranges":ranges(vals),"coverage":"intersections_exist" if vals else "no_nonmissing_class_intersection"}
    for name,xy in POINTS.items():
        point=Point(*xy)
        vals=sorted({v for g,v in parsed if g.covers(point)})
        result["point_classes"][name]=vals
        result["point_class_ranges"][name]=ranges(vals)
    return result

VALID_RE=re.compile(r"Valid:\s*\d{2}h\s+\d{1,2}\s+[A-Za-z]{3}\s+\d{4}\s+\(H\+\d+\)")
def body_text(page):
    return page.locator("body").inner_text(timeout=4000)
def wait_label(page,lead,level=None,var=None,timeout=14):
    until=min(DEADLINE,time.monotonic()+timeout)
    latest=""
    while time.monotonic()<until:
        try:
            latest=body_text(page)
            labels=VALID_RE.findall(latest)
            expected=rf"\(H\+{lead:02d}\)$"
            for label in labels:
                if not re.search(expected,label): continue
                target="Surface" if level==0 else f"{level} meters"
                if var=="concentration" and not re.search(r"Dust Conc\.[^\n]* at "+re.escape(target)+r"(?:\n|$)",latest): continue
                if var=="aod" and "Dust Optical Depth (550nm)" not in latest: continue
                return label
        except Exception:
            pass
        page.wait_for_timeout(300)
    raise RuntimeError(f"No matching displayed time/height label H+{lead:02d}, level={level}; visible excerpt={latest[-2000:]!r}")
def parse_time(label,expected_lead):
    m=re.fullmatch(r"Valid:\s*(\d{2})h\s+(\d{1,2}\s+[A-Za-z]{3}\s+\d{4})\s+\(H\+(\d+)\)",label.strip())
    if not m: raise ValueError("Unexpected validity label: "+label)
    hour,date,lead=m.groups()
    if int(lead)!=expected_lead: raise ValueError("Dashboard lead mismatch")
    valid=dt.datetime.strptime(date+" "+hour,"%d %b %Y %H").replace(tzinfo=UTC)
    return {"valid_utc":valid.isoformat(),"lead_hours":int(lead),"nominal_base_utc":(valid-dt.timedelta(hours=int(lead))).isoformat(),"valid_time":"verified_dashboard_label","displayed_validity":label}

def url_for(model,var,lead,date=None):
    args={"tab":"forecast","var":var,"model":model,"step":f"{lead:02d}"}
    if date: args["date"]=date
    return BASE+"?"+urlencode(args)

def is_model_geojson(response,model):
    path=urlparse(response.url).path.lower()
    return f"/geojsons/{model}/" in path and path.endswith(".geojson")

def collect(page,events,start,model,var,lead,level=None):
    units={"aod":"dimensionless","concentration":"ug/m3","load":"g/m2"}
    e={"model":model,"variable":var,"lead_hours":lead,"unit":units[var],"height_m":level,"dashboard_url":page.url}
    try:
        label=wait_label(page,lead,level,var)
        e["displayed_variable"]=("Dust Conc. (µg/m³) at "+("Surface" if level==0 else f"{level} meters")) if var=="concentration" else "Dust Optical Depth (550nm)" if var=="aod" else var
        e.update(parse_time(label,lead))
        e["file_date"]=dt.datetime.fromisoformat(e["nominal_base_utc"]).strftime("%Y%m%d")
        # A Dash callback may display its label before the public layer request completes.
        for _ in range(12):
            if any(is_model_geojson(r,model) for r in events[start:]): break
            page.wait_for_timeout(500)
        page.wait_for_timeout(600)
        # Recheck labels after the network settles.
        e.update(parse_time(wait_label(page,lead,level,var,timeout=5),lead))
        candidates={r.url:r for r in events[start:] if is_model_geojson(r,model)}
        e["layer_requests"]=[{"url":u,"status":r.status} for u,r in candidates.items()]
        if len(candidates)!=1:
            raise ValueError(f"Expected exactly one newly requested {model} GeoJSON layer; received {len(candidates)}")
        r=next(iter(candidates.values()));e["url"]=r.url;e["http_status"]=r.status
        if r.status!=200: raise ValueError(f"Dashboard layer HTTP {r.status}")
        data=r.json()
        e.update(summarize_features(data,DOD_BOUNDS if var=="aod" else CONC_BOUNDS if var=="concentration" else None))
        e["data_verified"]=True
        # The report retains derived summaries, not republished upstream data files.
    except Exception as exc:
        e["data_verified"]=False;e["error"]=str(exc)
    return e

def checkpoint():
    (OUT/"bsc-products.json").write_text(json.dumps(report,indent=2,ensure_ascii=False))

def navigate(page,events,model,var,lead,date=None):
    if time.monotonic()>DEADLINE: raise TimeoutError("BDRC collection time budget exhausted")
    # The site may ignore a step query on direct load. Use the actual time slider.
    start=len(events)
    page.goto(url_for(model,var,0,date),wait_until="domcontentloaded",timeout=35000)
    wait_label(page,0,0 if var=="concentration" else None,var,timeout=16)
    if lead:
        page.wait_for_timeout(600)
        start=len(events)
        page.locator(".rc-slider-mark-text").get_by_text(str(lead),exact=True).click(timeout=10000)
        wait_label(page,lead,0 if var=="concentration" else None,var,timeout=14)
    return start

def run():
    with sync_playwright() as p:
        browser=p.chromium.launch(headless=True)
        page=browser.new_page(viewport={"width":1600,"height":1200})
        events=[]
        page.on("response",lambda r: events.append(r) if ".geojson" in urlparse(r.url).path.lower() else None)
        date=None
        for lead in LEADS:
            if time.monotonic()>DEADLINE: break
            try:
                # Click the visible time marks after default map, keeping actual selected date.
                start=navigate(page,events,"median","aod",lead,date)
                e=collect(page,events,start,"median","aod",lead)
                report["median_dod"].append(e)
                checkpoint()
                if date is None and e.get("nominal_base_utc"): date=e["file_date"]
                print("BDRC median",lead,e.get("displayed_validity"),e.get("url"),e.get("data_verified"),e.get("error",""),flush=True)
            except Exception as exc:
                report["median_dod"].append({"lead_hours":lead,"data_verified":False,"error":str(exc)})
        report["selected_date"]=date
        # Independent MONARCH vertical levels, not the multi-model surface product.
        for lead in LEADS:
            if time.monotonic()>DEADLINE: break
            try:
                start=navigate(page,events,"monarch","concentration",lead,date)
                e=collect(page,events,start,"monarch","concentration",lead,0)
                report["monarch_concentration"].append(e)
                checkpoint()
                print("BDRC MONARCH",lead,0,e.get("url"),e.get("data_verified"),e.get("error",""),flush=True)
                # The guide states H+00 availability is surface-only; use H+12 onwards for heights.
                if lead==0: continue
                if not e.get("valid_utc"): continue
                for level in LEVELS[1:]:
                    if time.monotonic()>DEADLINE: break
                    try:
                        start=len(events)
                        page.locator("#monarch-levels-slider-container").get_by_text(str(level),exact=True).click(timeout=15000)
                        e=collect(page,events,start,"monarch","concentration",lead,level)
                    except Exception as exc:
                        e={"model":"monarch","variable":"concentration","lead_hours":lead,"height_m":level,"unit":"ug/m3","data_verified":False,"error":str(exc)}
                    report["monarch_concentration"].append(e)
                    checkpoint()
                    print("BDRC MONARCH",lead,level,e.get("url"),e.get("data_verified"),e.get("error",""),flush=True)
            except Exception as exc:
                report["monarch_concentration"].append({"lead_hours":lead,"data_verified":False,"error":str(exc)})
        if time.monotonic()>DEADLINE: report["errors"].append("BDRC collection reached time budget; remaining products are missing, not zero")
        browser.close()

try:
    run()
except Exception as exc:
    report["errors"].append(str(exc))
finally:
    checkpoint()
    print("BSC_RESULT "+json.dumps({"selected_date":report.get("selected_date"),"median":[[e.get("lead_hours"),e.get("valid_utc"),e.get("data_verified")] for e in report["median_dod"]],"vertical":[[e.get("lead_hours"),e.get("height_m"),e.get("data_verified")] for e in report["monarch_concentration"]], "errors":report["errors"]}),flush=True)

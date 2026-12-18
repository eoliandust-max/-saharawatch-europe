"""Publish compact, machine-readable evidence; retain missing fields explicitly."""
import datetime as dt
import json
import math
import os
from pathlib import Path

out=Path("daily-evidence")
def read(name):
    try:
        return json.loads((out/name).read_text())
    except Exception as exc:
        return {"error":repr(exc)}
def clean(obj):
    if isinstance(obj, dict): return {k:clean(v) for k,v in obj.items()}
    if isinstance(obj, list): return [clean(v) for v in obj]
    if isinstance(obj, float) and not math.isfinite(obj): return None
    return obj

d=read("summary.json")
g=read("gfs-summary.json")
bsc=read("bsc-products.json")
verified_dod=[e for e in bsc.get("median_dod",[]) if e.get("data_verified") and e.get("valid_time")=="verified_dashboard_label"]
# Preserve fallback for dates when the dashboard could not provide time-verified data.
daily_dod=verified_dod or d.get("dust",[])
for f in g.get("forecasts",[]):
    for field in f.get("fields",{}).values():
        if f.get("lead_hours")!=0: field.pop("grid_samples",None)
        if "error" in field and not field["error"]: field["error"]="Field unavailable"
checks=[]
for w in d.get("weather",[]):
    item={k:w[k] for k in ("source","url","status","chart_verified","error") if k in w}
    if w.get("source")=="HungaroMet" and w.get("status")==200:
        item["visible_text_unverified_time"]=w.get("visible_text","")[:3500]
    checks.append(item)
summary={
    "schema_version":2,
    "workflow_run_id":os.environ.get("GITHUB_RUN_ID"),
    "published_utc":dt.datetime.now(dt.timezone.utc).isoformat(),
    "dust":daily_dod,"dust_collection_error":d.get("error"),"bsc_products":bsc,
    "source_checks":checks,"gfs":g,
    "dod_legend":{"source":"https://dust.aemet.es/resources/model-intercomparison-and-evaluation-of-dust-forecasts/@@images/file#page=16",
    "class_ranges":{"0.05":"0–0.1","0.15":"0.1–0.2","0.3":"0.2–0.4","0.6":"0.4–0.8","1":"0.8–1.2","1.4":"1.2–1.6","2.4":"1.6–3.2","4.8":"3.2–6.4","8.2":">6.4"},
    "note":"Published SDS-WAS palette; GeoJSON class representative values, not point values or area means. Exact validity time requires separate verification."}
}
Path("latest").mkdir(exist_ok=True)
Path("latest/summary.json").write_text(json.dumps(clean(summary),ensure_ascii=False,indent=2,allow_nan=False))
print("Published summary:",len(summary["dust"]),"dust requests,",len(g.get("forecasts",[])),"GFS forecasts")

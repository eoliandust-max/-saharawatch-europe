import io, json, pathlib, datetime
import requests
from PIL import Image

out = pathlib.Path("output")
out.mkdir(exist_ok=True)
results = []
for hour in (12, 24, 48, 72):
    url = f"https://forecast.uoa.gr/maps/0day/DUST/GRID1/zoomdload/{hour:03d}.zoomdload.png"
    record = {"lead_hours_assumed": hour, "url": url}
    try:
        r = requests.get(url, timeout=60, headers={"User-Agent": "SaharaWatch-Europe/0.1"})
        r.raise_for_status()
        with Image.open(io.BytesIO(r.content)) as im:
            im.verify()
        with Image.open(io.BytesIO(r.content)) as im:
            if im.format != "PNG":
                raise ValueError("Expected PNG")
            record["dimensions"] = im.size
        (out / f"skiron_{hour:03d}.png").write_bytes(r.content)
        record["status"] = "downloaded; forecast timestamp not yet verified"
        record["last_modified"] = r.headers.get("Last-Modified")
    except Exception as exc:
        record["status"] = "failed"
        record["error"] = str(exc)
    results.append(record)
    print(record, flush=True)
(out / "manifest.json").write_text(json.dumps({"retrieved_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(), "maps": results}, indent=2))
if not any(r["status"].startswith("downloaded") for r in results):
    raise SystemExit("No valid maps downloaded")

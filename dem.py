"""Merges terrarium tiles around a place into one PNG for the shader, plus its metadata.
Usage: python3 -I dem.py OUTDIR NAME LAT LON RADIUS_M ZOOM"""
import json, math, os, sys, urllib.request
import numpy as np
from PIL import Image
out, name, lat, lon, radius, z = sys.argv[1], sys.argv[2], float(sys.argv[3]), float(sys.argv[4]), float(sys.argv[5]), int(sys.argv[6])
cache = os.path.join(out, "tiles"); os.makedirs(cache, exist_ok=True)
def merc(la, lo):
    n = 2 ** z; s = math.sin(math.radians(la))
    return (lo + 180) / 360 * n * 256, (0.5 - math.log((1 + s) / (1 - s)) / (4 * math.pi)) * n * 256
dlat = math.degrees(radius / 6371000); dlon = dlat / math.cos(math.radians(lat))
x0, y0 = merc(lat + dlat, lon - dlon); x1, y1 = merc(lat - dlat, lon + dlon)
tx0, ty0, tx1, ty1 = int(x0 // 256), int(y0 // 256), int(x1 // 256), int(y1 // 256)
rows = []
for ty in range(ty0, ty1 + 1):
    row = []
    for tx in range(tx0, tx1 + 1):
        p = os.path.join(cache, f"{z}_{tx}_{ty}.png")
        if not os.path.exists(p):
            with urllib.request.urlopen(f"https://s3.amazonaws.com/elevation-tiles-prod/terrarium/{z}/{tx}/{ty}.png", timeout=30) as r:
                open(p, "wb").write(r.read())
        row.append(np.asarray(Image.open(p).convert("RGB")))
    rows.append(np.hstack(row))
img = np.vstack(rows)
Image.fromarray(img).save(os.path.join(out, f"{name}.png"))
m_per_px = 40075016.686 * math.cos(math.radians(lat)) / (256 * 2 ** z)
json.dump({"z": z, "ox": tx0 * 256, "oy": ty0 * 256, "w": img.shape[1], "h": img.shape[0], "m": m_per_px}, open(os.path.join(out, f"{name}.json"), "w"))
print(name, img.shape, round(m_per_px, 2), "m/px")

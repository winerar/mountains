"""Compares summit heights in two elevation sources (Terrain Tiles terrarium, Copernicus GLO-30) with the real ones.
Usage: python3 -I probe.py [DATA_DIR]"""
import math, os, sys, json, subprocess
import numpy as np, rasterio
from rasterio.windows import from_bounds
from PIL import Image
DATA = sys.argv[1] if len(sys.argv) > 1 else 'data'
os.makedirs(os.path.join(DATA, 'probe'), exist_ok=True)
P = [l.split('|') for l in """Matterhorn|45.9763|7.6586|4478
Eiger|46.5776|8.0053|3967
Jungfrau|46.5368|7.9626|4158
Mont Blanc|45.8326|6.8652|4806
Grossglockner|47.0745|12.6941|3798
Tre Cime|46.6187|12.3047|2999
Rainier|46.8529|-121.7604|4392
Grand Teton|43.7411|-110.8024|4199
Half Dome|37.7459|-119.5332|2694
Denali|63.0692|-151.0070|6190
Aoraki Cook|-43.5950|170.1418|3724
Elbrus|43.3499|42.4453|5642
Ushba|43.1253|42.6497|4710
Everest|27.9881|86.9250|8849
Ama Dablam|27.8617|86.8614|6812
Fuji|35.3606|138.7274|3776
Fitz Roy|-49.2714|-73.0430|3405
Cerro Torre|-49.2925|-73.0981|3128
Kilimanjaro|-3.0674|37.3556|5895
Aconcagua|-32.6532|-70.0109|6961
K2|35.8825|76.5133|8611
Assiniboine|50.8697|-115.6508|3618
Robson|53.1105|-119.1563|3954
Machapuchare|28.4947|83.9492|6993""".splitlines()]
def cop(lat, lon, r=0.012):
    la, lo = math.floor(lat), math.floor(lon)
    n = f"Copernicus_DSM_COG_10_{'N' if la>=0 else 'S'}{abs(la):02d}_00_{'E' if lo>=0 else 'W'}{abs(lo):03d}_00_DEM"
    url = f"/vsicurl/https://copernicus-dem-30m.s3.amazonaws.com/{n}/{n}.tif"
    with rasterio.open(url) as d:
        w = from_bounds(lon-r/math.cos(math.radians(lat)), lat-r, lon+r/math.cos(math.radians(lat)), lat+r, d.transform)
        return float(d.read(1, window=w).max())
def terr(name, lat, lon):
    subprocess.run(['python3','-I',os.path.join(os.path.dirname(os.path.abspath(__file__)),'dem.py'),os.path.join(DATA,'probe'),name.replace(' ','_'),str(lat),str(lon),'1300','14'],capture_output=True)
    a=np.asarray(Image.open(os.path.join(DATA,'probe',name.replace(' ','_')+'.png')).convert('RGB')).astype(float)
    return float((a[...,0]*256+a[...,1]+a[...,2]/256-32768).max())
for n, la, lo, real in P:
    la, lo, real = float(la), float(lo), float(real)
    try: c = cop(la, lo)
    except Exception as e: c = float('nan')
    try: t = terr(n, la, lo)
    except Exception as e: t = float('nan')
    print(f"{n:14} real {real:5.0f}  terrarium {t:6.0f} ({t-real:+5.0f})  copernicus {c:6.0f} ({c-real:+5.0f})", flush=True)

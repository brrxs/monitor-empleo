# Genera recursos/empleo/chile.js (contorno simplificado de las 16 regiones) desde los límites del mapa del Censo
import json, math, sys
from pathlib import Path
from shapely.geometry import shape, Polygon, MultiPolygon, LineString
from shapely.ops import transform

SITIO = Path(__file__).resolve().parents[1] / 'página web' / 'sitio' / 'recursos'
t = (SITIO / 'censo-rm' / 'datos' / 'regiones.js').read_text(encoding='utf-8').strip()
R = json.loads(t[t.index('=') + 1:].rstrip(';').strip())

def partes(g):
    return [p for p in (g.geoms if isinstance(g, MultiPolygon) else [g]) if p.bounds[0] > -78]

geo = {k: MultiPolygon(partes(shape(g).buffer(0))) for k, g in R.items()}
x0 = min(g.bounds[0] for g in geo.values()); x1 = max(g.bounds[2] for g in geo.values())
y0 = min(g.bounds[1] for g in geo.values()); y1 = max(g.bounds[3] for g in geo.values())
K = math.cos(math.radians((y0 + y1) / 2)); S = 1000 / (y1 - y0)
W = round((x1 - x0) * K * S, 1)
proj = lambda x, y, z=None: ((x - x0) * K * S, (y1 - y) * S)

def ruta(p):
    anillos = [p.exterior] + list(p.interiors)
    return ''.join('M' + 'L'.join(f'{x:.1f} {y:.1f}' for x, y in list(a.coords)[:-1]) + 'Z' for a in anillos)

out = {}
for k, g in geo.items():
    g = transform(proj, g).simplify(1.1, preserve_topology=True)
    ps = sorted(partes(g) if isinstance(g, MultiPolygon) else [g], key=lambda p: -p.area)
    ps = [ps[0]] + [p for p in ps[1:] if p.area >= 4]
    y = ps[0].centroid.y
    e = ps[0].intersection(LineString([(-1, y), (W + 1, y)])).bounds[2]
    out[k.zfill(2)] = {'d': ''.join(ruta(p) for p in ps), 'y': round(y, 1), 'e': round(e, 1)}

js = 'window.CHILE=' + json.dumps({'w': W, 'h': 1000, 'r': out}, separators=(',', ':')) + ';\n'
(SITIO / 'empleo' / 'chile.js').write_text(js, encoding='utf-8')
print(W, len(js), {k: (v['y'], v['e'], v['d'].count('L')) for k, v in out.items()})

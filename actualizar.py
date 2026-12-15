# Monitor del empleo: baja ENE y ESI (INE, vía SIMEL), seguro de cesantía (Superintendencia de Pensiones)
# y avisos laborales (Banco Central, solo si hay BCCH_USER y BCCH_PASS). Escribe datos/empleo.json.
import json, os, re, io, sys, time, shutil, datetime as dt, urllib.request, urllib.parse
from zoneinfo import ZoneInfo
import openpyxl, xlrd

DIR = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(DIR, 'datos', 'empleo.json')
SITIO = os.path.join(DIR, '..', 'página web', 'sitio', 'recursos', 'empleo', 'datos')
SDMX = 'https://sdmx.ine.gob.cl/rest/data/CL01,{},1.0/all'
ENE = {'td': 'DF_TDES_SEXO', 'ocu': 'DF_OCU_SEXO', 'des': 'DF_DES_SEXO', 'toi': 'DF_TOI_SEXO'}
DEC = {'td': 2, 'toi': 2, 'ocu': 0, 'des': 0}
SP = 'https://www.spensiones.cl'
SP_SOL = SP + '/apps/centroEstadisticas/paginaCuadrosCCEE.php?menu=sest&menuN1=segces&menuN2=benef'
SP_COT = SP + '/inf_estadistica/series_sc/total_cotizantes_por_mes.xls'
BCCH = 'https://si3.bcentral.cl/SieteRestWS/SieteRestWS.ashx'
IALI = 'F049.AVS.IND.BCC1.01.M'
CL = ZoneInfo('America/Santiago')

def get(url, accept=None, intentos=4):
    h = {'User-Agent': 'Mozilla/5.0 (monitor-empleo)'}
    if accept: h['Accept'] = accept
    for i in range(intentos):
        try: return urllib.request.urlopen(urllib.request.Request(url, headers=h), timeout=120).read()
        except Exception:
            if i == intentos - 1: raise
            time.sleep(4 * (i + 1))

def sdmx(df):
    # SDMX-JSON 2.0: series por área y sexo, observaciones [valor, OBS_STATUS, ...]
    d = json.loads(get(SDMX.format(df), 'application/vnd.sdmx.data+json;version=2.0'))['data']
    st, ds = d['structures'][0], d['dataSets'][0]
    dims = [[v['id'] for v in x['values']] for x in st['dimensions']['series']]
    ids = [x['id'] for x in st['dimensions']['series']]
    tiempo = [v['id'].split('/')[0][:7] if '/' in v['id'] else v['id'] for v in st['dimensions']['observation'][0]['values']]
    estado = next(([v['id'] for v in a['values']] for a in st['attributes']['observation'] if a['id'] == 'OBS_STATUS'), [])
    out = {}
    for k, s in ds['series'].items():
        idx = list(map(int, k.split(':')))
        area, sexo = dims[ids.index('AREA_REF')][idx[ids.index('AREA_REF')]], dims[ids.index('SEXO')][idx[ids.index('SEXO')]]
        obs = {}
        for t, o in s['observations'].items():
            if o[0] is None: continue
            e = estado[o[1]] if len(o) > 1 and o[1] is not None and o[1] < len(estado) else ''
            obs[tiempo[int(t)]] = (o[0], e)
        out[(area, sexo)] = obs
    return out

def alinear(raw, per, dec):
    vals, flags = {}, {}
    for (a, s), obs in raw.items():
        v = [None if p not in obs else (round(obs[p][0], dec) if dec else int(round(obs[p][0]))) for p in per]
        vals.setdefault(a, {})[s] = v
        f = ''.join((obs[p][1] if p in obs and obs[p][1] in ('X', 'Y') else '.') for p in per)
        if f.strip('.'): flags.setdefault(a, {})[s] = f
    return vals, flags

def ene():
    raw = {k: sdmx(df) for k, df in ENE.items()}
    per = sorted({p for obs in raw['td'].values() for p in obs})
    out = {'per': per, 'flags': {}}
    for k, r in raw.items():
        out[k], f = alinear(r, per, DEC[k])
        if f: out['flags'][k] = f
    return out

def esi():
    raw = sdmx('DF_YRMEDIANOOCU_SEXO')
    anos = sorted({p for obs in raw.values() for p in obs})
    ym, f = alinear(raw, anos, 0)
    return {'anos': [int(a) for a in anos], 'ym': ym, 'flags': f}

def xlsx_serie(b):
    # primera hoja: fila con 'Mes' y columna 'Total'; datos con fecha en la primera columna
    ws = openpyxl.load_workbook(io.BytesIO(b), read_only=True, data_only=True).worksheets[0]
    filas = list(ws.iter_rows(values_only=True))
    col = next(j for r in filas[:8] for j, c in enumerate(r) if isinstance(c, str) and c.strip().lower() == 'total')
    return {r[0].strftime('%Y-%m'): int(round(r[col])) for r in filas if isinstance(r[0], dt.datetime) and isinstance(r[col], (int, float))}

def solicitudes():
    h = get(SP_SOL).decode('latin-1')
    rutas = sorted(set(re.findall(r"(/inf_estadistica/series_sc/+solicitudes\d*\.xlsx?)", h, flags=re.I)))
    mejor = {}
    for r in rutas:
        try: s = xlsx_serie(get(SP + r))
        except Exception: continue
        if s and (not mejor or max(s) > max(mejor)): mejor = s
    if not mejor: raise RuntimeError('sin planilla de solicitudes')
    m = sorted(mejor)
    return {'meses': m, 'n': [mejor[x] for x in m]}

def cotizantes():
    b = xlrd.open_workbook(file_contents=get(SP_COT))
    s = b.sheets()[0]
    d = {}
    for i in range(s.nrows):
        a, v = s.cell_value(i, 0), s.cell_value(i, 1)
        if isinstance(a, float) and isinstance(v, float) and a > 30000: d[xlrd.xldate_as_datetime(a, b.datemode).strftime('%Y-%m')] = int(v)
    m = sorted(d)
    return {'meses': m, 'n': [d[x] for x in m]}

def iali():
    u, p = os.environ.get('BCCH_USER'), os.environ.get('BCCH_PASS')
    if not (u and p): return None
    q = urllib.parse.urlencode({'user': u, 'pass': p, 'firstdate': '2010-01-01', 'lastdate': dt.date.today().isoformat(), 'timeseries': IALI, 'function': 'GetSeries'})
    r = json.loads(get(f'{BCCH}?{q}'))
    if r.get('Codigo') != 0: raise RuntimeError(r.get('Descripcion'))
    d = {}
    for o in r['Series']['Obs']:
        if o.get('statusCode') == 'OK' and o.get('value') not in (None, '', 'NaN'):
            dd, mm, aa = o['indexDateString'].split('-'); d[f'{aa}-{mm}'] = round(float(o['value']), 2)
    m = sorted(d)
    return {'meses': m, 'v': [d[x] for x in m]}

def main():
    viejo = json.load(open(OUT, encoding='utf-8')) if os.path.exists(OUT) else {}
    nuevo, errores = {}, []
    for k, f in (('ene', ene), ('esi', esi), ('sol', solicitudes), ('cot', cotizantes), ('iali', iali)):
        try:
            x = f()
            if x is None and k in viejo: x = viejo[k]
            if x is not None: nuevo[k] = x
        except Exception as e:
            errores.append(f'{k}: {e}')
            if k in viejo: nuevo[k] = viejo[k]
    if 'ene' not in nuevo: sys.exit('Sin ENE: ' + '; '.join(errores))
    datos = {k: v for k, v in viejo.items() if k not in ('act', 'errores')}
    if datos == nuevo and not errores:
        print('Sin cambios'); return
    nuevo['act'] = dt.datetime.now(CL).strftime('%Y-%m-%dT%H:%M')
    if errores: nuevo['errores'] = errores
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    with open(OUT, 'w', encoding='utf-8') as f: json.dump(nuevo, f, ensure_ascii=False, separators=(',', ':'))
    if os.path.isdir(os.path.dirname(SITIO)):
        os.makedirs(SITIO, exist_ok=True); shutil.copy(OUT, SITIO)
    print('ENE', nuevo['ene']['per'][-1], '| ESI', nuevo.get('esi', {}).get('anos', ['-'])[-1], '| solicitudes', nuevo.get('sol', {}).get('meses', ['-'])[-1],
          '| cotizantes', nuevo.get('cot', {}).get('meses', ['-'])[-1], '| avisos', (nuevo.get('iali') or {}).get('meses', ['-'])[-1], '|', os.path.getsize(OUT) // 1024, 'KB')
    for e in errores: print('ERROR', e)

if __name__ == '__main__':
    main()

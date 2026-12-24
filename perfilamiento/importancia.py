# Perfilamiento: evalúa con un mismo procedimiento todas las variables comunales y ordena las que más se asocian con la desocupación del censo 2024.
# Hace una vuelta por comuna y otra por distrito censal, y deja lista comunas.html. Antes rehace la base y los tipos de comuna si hace falta.
# Escribe en perfilamiento/local: importancia.csv, importancia.md, importancia.json (lo usa resultados.py) y comunas.html.
import os
os.environ.setdefault('OMP_NUM_THREADS', '1')  # las matrices son pequeñas: con más hilos tarda más
import csv, json, sqlite3, time, warnings
from contextlib import closing
from functools import lru_cache
from pathlib import Path

import numpy as np
from scipy.stats import t as student
from sklearn.linear_model import ElasticNetCV, LassoCV
from sklearn.model_selection import GroupKFold

import construir, tipologia
from construir import BD, LOCAL
from tipologia import RAMAS, VARIABLES, f, leer_comunas, md, preparar, raiz, signo

CSV, MD, JSON = (os.path.join(LOCAL, 'importancia.' + e) for e in ('csv', 'md', 'json'))
MIN_FUERZA = 200  # corte propio: ocupados y desocupados que debe tener un distrito
FALSOS = .05  # proporción de hallazgos falsos que se acepta al probar muchas variables (Benjamini y Hochberg)
CAPAS = ('Condiciones de fondo', 'Hogares y escuelas', 'Trabajo', 'Posibles consecuencias')
FONDO = ('escolaridad', 'edad_18_24', 'edad_60_mas', 'inmigrantes', 'pueblos', 'rural', 'poblacion')
HOGARES = ('jefa_mujer', 'con_menores', 'hacinadas', 'arriendo')
OCUPACIONES = ('Fuerzas armadas', 'Directivos y gerentes', 'Profesionales', 'Técnicos', 'Personal administrativo', 'Servicios y vendedores', 'Agricultores calificados', 'Oficiales, operarios y artesanos', 'Operadores de máquinas y conductores', 'Ocupaciones elementales')
SII_RUBROS = 'ABCDEFGHIJKLMNOPQRS'
pct = lambda a, b: lambda c: 100 * c[a] / c[b] if c[b] else np.nan
arriendan = lambda c: c['arriendo_con_contrato'] + c['arriendo_sin_contrato']
# Nombre, capa, valor y transformación. Las 22 condiciones de tipologia.py entran igual que allí
TODAS = {**{k: (n, CAPAS[0] if k in FONDO else CAPAS[1] if k in HOGARES else CAPAS[2], v, t) for k, (n, _, v, t) in VARIABLES.items()},
    'arriendo_sin_contrato': ('Arriendos sin contrato, %', CAPAS[1], lambda c: 100 * c['arriendo_sin_contrato'] / arriendan(c) if arriendan(c) else np.nan, None),
    'personas_hogar': ('Personas por hogar', CAPAS[1], lambda c: c['poblacion'] / c['hogares'], None),
    'asistencia': ('Asistencia escolar, %', CAPAS[1], lambda c: c['asistencia_escolar_2024'], None),
    'retiro': ('Retiro escolar, %', CAPAS[1], lambda c: c['retiro_escolar_2024'], None),
    **{'rama_' + r: (n + ', %', CAPAS[2], lambda c, r=r: 100 * c['rama_' + r] / sum(c['rama_' + q] for q in RAMAS), raiz) for r, n in RAMAS.items() if 'rama_' + r not in VARIABLES and r != 'u'},
    **{f'ciuo_{k}': (n + ', %', CAPAS[2], lambda c, k=k: 100 * c[f'ciuo_{k}'] / sum(c[f'ciuo_{q}'] for q in range(10)), None) for k, n in enumerate(OCUPACIONES)},
    'no_remunerados': ('Trabajadores no remunerados, %', CAPAS[2], pct('no_remunerados', 'ocupados'), None),
    'sii_empresas': ('Empresas por cada 100 habitantes (SII)', CAPAS[2], pct('empresas', 'poblacion'), np.log),
    'sii_tamano': ('Asalariados por empresa (SII)', CAPAS[2], lambda c: c['trabajadores'] / c['empresas'], np.log),
    'pobreza_ingresos': ('Pobreza por ingresos, %', CAPAS[3], lambda c: c['pobreza_ingresos_2022'], None),
    'pobreza_multidimensional': ('Pobreza multidimensional, %', CAPAS[3], lambda c: c['pobreza_multidimensional_2022'], None),
    'discapacidad': ('Personas con discapacidad, %', CAPAS[3], pct('discapacidad', 'poblacion'), None),
    'ingresos_propios': ('Ingresos municipales propios, %', CAPAS[3], lambda c: None if (v := c['prop_ingresos_propios_2024']) is None else 100 * v, None),
    'participacion': ('Participación laboral, %', CAPAS[3], lambda c: 100 * (c['ocupados'] + c['desocupados']) / (c['ocupados'] + c['desocupados'] + c['fuera_fuerza']), None),
    'sii_asalariados': ('Asalariados formales por cada 100 ocupados (SII)', CAPAS[3], pct('trabajadores', 'ocupados'), np.log),
    'sii_renta': ('Renta mensual por asalariado, UF (SII)', CAPAS[3], lambda c: c['renta_neta_uf'] / c['trabajadores_por_meses'] / 12, np.log),
    **{'sii_' + r: (f'Asalariados en {RAMAS[r.lower()].lower()}, % (SII)', CAPAS[3], pct('rubro_' + r, 'trabajadores'), raiz) for r in SII_RUBROS}}
CLAVES = list(TODAS); POS = {k: j for j, k in enumerate(CLAVES)}
ESTRUCTURA = [j for j, k in enumerate(CLAVES) if TODAS[k][1] != CAPAS[3]]; CONSECUENCIAS = [j for j in range(len(CLAVES)) if j not in ESTRUCTURA]
SOLO_COMUNA = {k for k in CLAVES if k.startswith(('sii_', 'pobreza')) or k in ('asistencia', 'retiro', 'ingresos_propios')}  # la población del distrito se reemplaza por la de su comuna
EXCLUIDAS = {'prop_15_29_2024': 'casi igual a la proporción de 18 a 24 años', 'prop_65_mas_2024': 'casi igual a la proporción de 60 años o más', 'poblacion_2024': 'igual a la población del censo', 'log_poblacion_2024': 'igual a la población del censo',
             'personas_por_hogar_2024': 'se calcula con el censo, para tener la misma medida en los distritos', 'latitud': 'es una ubicación, y la región ya se considera', 'longitud': 'es una ubicación, y la región ya se considera',
             'celdas_ocultas': 'mide la calidad del dato', 'ocultas_inmigrantes': 'mide la calidad del dato', 'ocultas_pueblos_originarios': 'mide la calidad del dato', 'dependientes': 'es el complemento de los trabajadores independientes', 'rama_u': 'casi no tiene trabajadores', 'rubro_T': 'casi ninguna comuna tiene datos',
             'rubro_U': 'casi ninguna comuna tiene datos', 'rubro_sin_informacion': 'no identifica un rubro'}
IDENTIFICADORES = {'codigo_comuna', 'nombre_comuna', 'codigo_region', 'nombre_region'}
NIVELES = ('comuna', 'distrito')
COMPARACIONES = (('comuna', None, 'Entre comunas'), ('comuna', 'region', 'Comunas de una misma región'), ('distrito', None, 'Entre distritos'), ('distrito', 'comuna', 'Distritos de una misma comuna'))
PRINCIPAL = {'comuna': 0, 'distrito': 2}
ETIQUETAS = {'consistente': ('Consistente', 'mismo signo y diferencia clara en todas las comparaciones disponibles, sin bajar a menos de la mitad dentro de las comunas'),
             'probable': ('Probable', 'mismo signo en todas y diferencia clara en al menos la mitad'),
             'solo_comunas': ('Solo entre comunas', 'clara entre comunas, pero dentro de ellas desaparece o baja a menos de la mitad'),
             'depende': ('Depende de la comparación', 'cambia de signo según con qué se compara o qué se descuenta'),
             'sin_evidencia': ('Sin evidencia clara', 'ninguna de las anteriores')}
CONJUNTOS = {'Solo escolaridad': [POS['escolaridad']], 'Condiciones de fondo': [POS[k] for k in FONDO], 'Fondo, hogares y escuelas': [j for j in ESTRUCTURA if TODAS[CLAVES[j]][1] != CAPAS[2]],
             'Fondo y trabajo': [j for j in ESTRUCTURA if TODAS[CLAVES[j]][1] != CAPAS[1]], 'Todas': ESTRUCTURA}

class Registro(dict):
    # Anota qué columnas se usan, para comprobar que ninguna quede sin evaluar ni explicar
    usadas = set()
    def __getitem__(self, k): self.usadas.add(k); return super().__getitem__(k)

def leer(db):
    # Las dos vueltas comparten columnas y escala: un cambio de 1 es siempre una desviación estándar entre comunas
    db.row_factory = sqlite3.Row; d = leer_comunas(db); ok, _, region, y, w, _ = preparar(d, 'desocupacion'); filas = {c['codigo_comuna']: dict(c) for c in d['com']}
    rubros = sorted({r[0] for r in db.execute('SELECT DISTINCT rubro FROM sii_comunal')})
    for c in filas.values(): c.update({k: 0 for k in ('empresas', 'trabajadores', 'trabajadores_por_meses', 'renta_neta_uf', *('rubro_' + r for r in rubros))})
    for x in db.execute('SELECT * FROM sii_comunal'):
        c = filas[x['codigo_comuna']]; c['empresas'] += x['empresas']; c['trabajadores'] += x['trabajadores'] or 0; c['rubro_' + x['rubro']] += x['trabajadores'] or 0
        if x['renta_neta_uf'] is not None: c['renta_neta_uf'] += x['renta_neta_uf']; c['trabajadores_por_meses'] += x['trabajadores_por_meses']
    def matriz(fs, saltar=()):
        X = np.array([[np.nan if k in saltar or (v := TODAS[k][2](c)) is None else v for k in CLAVES] for c in fs], float)
        X[:, POS['arriendo_sin_contrato']] = np.where(np.isnan(a := X[:, POS['arriendo_sin_contrato']]), np.nanmedian(a), a)  # sin hogares que arrienden
        with np.errstate(all='ignore'): X = np.column_stack([t(x) if t else x for x, (*_, t) in zip(X.T, TODAS.values())])
        return np.where(np.isfinite(X), X, np.nan)
    com = [Registro(filas[c['codigo_comuna']]) for c, o in zip(d['com'], ok) if o]; X = matriz(com)
    if faltan := set(com[0]) - Registro.usadas - set(EXCLUIDAS) - IDENTIFICADORES: raise SystemExit(f'Columnas sin evaluar ni explicar: {sorted(faltan)}')
    if np.isnan(X[:, ESTRUCTURA]).any(): raise SystemExit('Hay comunas sin datos en: ' + ', '.join(CLAVES[j] for j in ESTRUCTURA if np.isnan(X[:, j]).any()))
    media, de = np.nanmean(X, 0), np.nanstd(X, 0); codigos = [c['codigo_comuna'] for c in com]; grande = dict(zip(codigos, X[:, POS['poblacion']]))
    dis = [c for c in map(dict, db.execute("SELECT * FROM censo_distrital WHERE id_distrito <> '' ORDER BY codigo_comuna, id_distrito")) if c['codigo_comuna'] in grande and c['ocupados'] + c['desocupados'] >= MIN_FUERZA and c['desocupados'] and c['ocupados'] and c['hogares'] and c['viviendas_ocupadas'] and c['escolaridad_18_mas'] is not None]
    Z = matriz(dis, SOLO_COMUNA); Z[:, POS['poblacion']] = [grande[c['codigo_comuna']] for c in dis]
    ft = np.array([c['ocupados'] + c['desocupados'] for c in dis], float); p = np.array([c['desocupados'] for c in dis]) / ft
    tasa = sum(c['desocupados'] for c in com) / sum(c['ocupados'] + c['desocupados'] for c in com)
    return {'filas': {'comuna': com, 'distrito': dis},  # valores originales, para perfiles.py
            'puntos': 100 * tasa * (1 - tasa),  # pasa de la escala del modelo a puntos de desocupación en torno a la tasa nacional
            'comuna': {'X': ((X - media) / de).clip(-4, 4), 'y': y, 'w': w, 'region': region, 'comuna': np.array(codigos), 'tamano': d['poblacion'][ok], 'corte': 5000, 'fuerza': d['ft'][ok]},
            'distrito': {'X': ((Z - media) / de).clip(-6, 6), 'y': np.log(p / (1 - p)), 'w': np.sqrt(ft / ft.mean()).clip(max=3), 'region': np.array([filas[c['codigo_comuna']]['codigo_region'] for c in dis]), 'comuna': np.array([c['codigo_comuna'] for c in dis]), 'tamano': ft, 'corte': 500, 'fuerza': ft}}

def centrar(Z, w, g=None):
    # Resta el promedio ponderado (de cada grupo, si se indica) y aplica los pesos
    i = np.zeros(len(w), int) if g is None else np.unique(g, return_inverse=True)[1]; W = np.bincount(i, w)
    return (Z - np.column_stack([np.bincount(i, w * z) / W for z in Z.T])[i]) * np.sqrt(w)[:, None], w / W[i]

def regresion(n, j, controles, g=None, filas=None, w=None):
    # Asociación de la variable j con la desocupación, descontados los controles. Devuelve coeficiente, error estándar, valor p y casos
    cols = [j, *(c for c in controles if c != j)]; w = n['w'] if w is None else w
    ok = np.isfinite(n['X'][:, cols]).all(1) & (True if filas is None else filas)
    if g is not None: _, i, c = np.unique(np.where(ok, g, ''), return_inverse=True, return_counts=True); ok &= c[i] > 1  # un grupo de un solo caso no compara nada
    if not ok.any(): return None
    Z, base = centrar(np.column_stack([n['X'][ok][:, cols], n['y'][ok]]), w[ok], None if g is None else g[ok]); A, y = Z[:, :-1], Z[:, -1]
    varia = (A ** 2).sum(0) > 1e-8 * ok.sum()
    if not varia[0]: return None
    A = A[:, varia]; K = np.linalg.pinv(A.T @ A); b = K @ A.T @ y; AK = A @ K; h = (AK * A).sum(1); e = y - A @ b
    _, i = np.unique(n['comuna'][ok], return_inverse=True); G = i.max() + 1
    if G == len(y): ee, gl = np.sqrt(((AK[:, 0] * e / (1 - h - base).clip(.05)) ** 2).sum()), G - A.shape[1] - (1 if g is None else len(np.unique(g[ok])))  # HC3
    else: ee, gl = np.sqrt((np.bincount(i, AK[:, 0] * e / np.sqrt((1 - h).clip(.05))) ** 2).sum() * G / (G - 1)), G - 1  # los distritos de una comuna no son independientes
    return float(b[0]), float(ee), float(2 * student.sf(abs(b[0] / ee), gl)), int(ok.sum())

def claras(p):
    # Benjamini y Hochberg, por separado para la estructura y las posibles consecuencias
    s = np.zeros(len(CLAVES), bool)
    for grupo in (ESTRUCTURA, CONSECUENCIAS):
        q = np.array([j for j in grupo if p[j] is not None]); v = np.array([p[j] for j in q]); o = v.argsort(); k = np.flatnonzero(v[o] <= FALSOS * np.arange(1, len(v) + 1) / len(v))
        if len(k): s[q[o[:k[-1] + 1]]] = True
    return s

D = {}
def iniciar(d): D.update(d); warnings.filterwarnings('ignore')
FONDO_J = [POS[k] for k in FONDO]
def estructura(nivel): return [j for j in ESTRUCTURA if np.isfinite(D[nivel]['X'][:, j]).all()]
def partes(g, k): return list(GroupKFold(k).split(g, groups=g))

def comparacion(c):
    nivel, g, _ = COMPARACIONES[c]; n = D[nivel]
    return [regresion(n, j, FONDO_J, None if g is None else n[g]) for j in range(len(CLAVES))]

@lru_cache
def base_lasso(nivel):
    n, js = D[nivel], estructura(nivel); Z, _ = centrar(np.column_stack([n['X'][:, js], n['y']]), n['w']); return js, Z[:, :-1], Z[:, -1], partes(n['comuna'], 5)

@lru_cache
def predictoras(nivel):
    js, A, y, cv = base_lasso(nivel); return {js[q] for q in np.flatnonzero(LassoCV(cv=cv, alphas=25, max_iter=3000).fit(A, y).coef_)}

def doble(nivel, j):
    # Doble selección: lasso elige como controles lo que predice la desocupación y lo que predice la variable
    js, A, _, cv = base_lasso(nivel)
    if j not in js: return None
    q = js.index(j); otras = [o for o in range(len(js)) if o != q]; s = LassoCV(cv=cv[:3], alphas=15, max_iter=1000, tol=1e-3).fit(A[:, otras], A[:, q]).coef_
    return regresion(D[nivel], j, sorted((predictoras(nivel) | {js[o] for o, b in zip(otras, s) if b}) - {j}))

def robusto(nivel):
    # Lasso que da menos peso a los casos atípicos (Huber). Devuelve el lugar de cada variable según su coeficiente
    n, js = D[nivel], base_lasso(nivel)[0]; u = np.ones(len(n['y']))
    for _ in range(5):
        Z, _ = centrar(np.column_stack([n['X'][:, js], n['y']]), n['w'] * u); b = LassoCV(cv=partes(n['comuna'], 5), alphas=40, max_iter=5000).fit(Z[:, :-1], Z[:, -1]).coef_
        e = n['y'] - n['X'][:, js] @ b; e = (e - np.average(e, weights=n['w'] * u)) * np.sqrt(n['w']); s = 1.4826 * np.median(abs(e)); u = np.minimum(1, 1.345 * s / np.maximum(abs(e), 1e-9))
    return {js[q]: r + 1 for r, q in enumerate(np.argsort(-abs(b))) if b[q]}

def acierto(nivel, conjunto, fuera):
    # Parte de las diferencias que se acierta en comunas o regiones que no se usaron
    n = D[nivel]; js = [j for j in CONJUNTOS[conjunto] if j in estructura(nivel)]; X, y, w = n['X'][:, js], n['y'], n['w']; pred = np.zeros(len(y))
    for a, b in partes(n[fuera], 10 if fuera == 'comuna' else 8):
        Z, _ = centrar(np.column_stack([X[a], y[a]]), w[a]); m = ElasticNetCV(l1_ratio=.5, cv=partes(n['comuna'][a], 5), alphas=30, max_iter=5000).fit(Z[:, :-1], Z[:, -1]).coef_
        pred[b] = np.average(y[a], weights=w[a]) + (X[b] - np.average(X[a], axis=0, weights=w[a])) @ m
    return float(100 * (1 - w @ (y - pred) ** 2 / (w @ (y - np.average(y, weights=w)) ** 2)))

def pruebas(nivel): return ['pesos', 'tamano', 'fondo', *np.unique(D[nivel]['region']).tolist()]
def prueba(nivel, cual):
    # La comparación principal con un cambio: mismo peso, corte de tamaño más alto, sin inmigrantes ni pueblos originarios, o sin una región
    n = D[nivel]; filas = n['tamano'] >= n['corte'] if cual == 'tamano' else n['region'] != cual if cual.isdigit() else None
    return [regresion(n, j, [POS[k] for k in FONDO if cual != 'fondo' or k not in ('inmigrantes', 'pueblos')], filas=filas, w=np.ones(len(n['y'])) if cual == 'pesos' else None) for j in range(len(CLAVES))]

def etiquetar(comp, dob):
    # comp y dob: listas de (coeficiente, es clara) o None, por comparación y por vuelta
    hay = [c for c in comp if c]; signos = {np.sign(b) for b, clara in (*hay, *(c for c in dob if c)) if clara}
    igual, n = len({np.sign(b) for b, _ in hay}) == 1, sum(clara for _, clara in hay)
    if len(signos) > 1: return 'depende'
    if comp[0][1] and comp[3] and (not comp[3][1] or abs(comp[3][0]) < abs(comp[0][0]) / 2): return 'solo_comunas'
    if igual and n == len(hay): return 'consistente'
    return 'probable' if igual and n and n >= len(hay) / 2 else 'sin_evidencia'

def etiquetas(comps, dobles):
    # comps: resultado de las cuatro comparaciones; dobles: el de la doble selección en cada vuelta
    p = lambda r: [None if x is None else x[2] for x in r]; sc, sd = [claras(p(r)) for r in comps], [claras(p(r)) for r in dobles]
    par = lambda r, s, j: None if r[j] is None else (r[j][0], bool(s[j]))
    return [etiquetar([par(r, s, j) for r, s in zip(comps, sc)], [par(r, s, j) for r, s in zip(dobles, sd)]) for j in range(len(CLAVES))], sc, sd

class Barra:
    def __init__(self, total): self.total, self.hechas, self.inicio, self.largo = total, 0, time.time(), 0
    def pintar(self, paso):
        q = self.hechas / self.total; s = int(time.time() - self.inicio); t = f"\r[{'#' * int(30 * q):<30}] {100 * q:3.0f}%  {self.hechas}/{self.total}  {s // 60}:{s % 60:02d}  {paso}"
        print(t.ljust(self.largo), end='', flush=True); self.largo = len(t)

def calcular(d):
    # Todo lo que se estima, primero por comuna y después por distrito, con el avance en pantalla
    iniciar(d); r = {}
    tareas = {n: [*((comparacion, (c,)) for c, x in enumerate(COMPARACIONES) if x[0] == n), *((doble, (n, j)) for j in estructura(n)), (robusto, (n,)), *((acierto, (n, k, q)) for k in CONJUNTOS for q in ('comuna', 'region')), *((prueba, (n, q)) for q in pruebas(n))] for n in NIVELES}
    barra = Barra(sum(map(len, tareas.values())))
    for v, (n, ts) in enumerate(tareas.items(), 1):
        for fn, a in ts: barra.pintar(f'Vuelta {v} de 2: {n}s'); r[fn.__name__, *a] = fn(*a); barra.hechas += 1
    barra.pintar('Listo'); print(); return r

def reunir(d, r):
    # Una fila por variable, en puntos de desocupación por cada desviación estándar entre comunas
    P = d['puntos']; comps = [r['comparacion', c] for c in range(4)]; dobles = [[r.get(('doble', n, j)) for j in range(len(CLAVES))] for n in NIVELES]; et, sc, sd = etiquetas(comps, dobles)
    cifra = lambda x, s: None if x is None else [P * x[0], 1.96 * P * x[1], bool(s)]
    def firmeza(n, j):
        b = comps[PRINCIPAL[n]][j]; v = [r['prueba', n, q][j] for q in pruebas(n)]
        return None if b is None else [sum(x[0] * b[0] > 0 and x[2] < .05 for x in v), len(v)]
    # La población se mide por comuna, así que no entra en el orden de los distritos
    return {'variables': [{'id': k, 'n': TODAS[k][0], 'capa': CAPAS.index(TODAS[k][1]), 'etiqueta': et[j], 'comp': [cifra(c[j], s[j]) for c, s in zip(comps, sc)], 'doble': [cifra(c[j], s[j]) for c, s in zip(dobles, sd)],
                           'lugar': [r['robusto', n].get(j) for n in NIVELES], 'firme': [firmeza(n, j) for n in NIVELES], 'distrital': k not in SOLO_COMUNA and k != 'poblacion'} for j, k in enumerate(CLAVES)],
            'acierto': [[k, *(r['acierto', n, k, q] for n in NIVELES for q in ('comuna', 'region'))] for k in CONJUNTOS], 'comparaciones': [c[2] for c in COMPARACIONES], 'capas': CAPAS, 'etiquetas': ETIQUETAS,
            'unidades': [len(d[n]['y']) for n in NIVELES], 'grupos': len(np.unique(d['distrito']['comuna'])), 'minimo': MIN_FUERZA, 'excluidas': [[k.replace('_', ' ').replace('rubro', 'rubro SII').replace('rama u', 'organismos extraterritoriales (censo)'), v] for k, v in EXCLUIDAS.items()]}

def orden(s, nivel, capas=(0, 1, 2)):
    # Primero por etiqueta y dentro de ella por tamaño de la asociación en esa vuelta
    c, ets = PRINCIPAL[nivel], list(ETIQUETAS); return sorted((v for v in s['variables'] if v['capa'] in capas and (nivel == 'comuna' or v['distrital'])), key=lambda v: (ets.index(v['etiqueta']), -abs(v['comp'][c][0])))

def escribir(s):
    n = lambda x: '' if x is None else f'{signo(x[0], 2)} ± {f(x[1], 2)}' + ('*' if x[2] else ''); nombre = lambda v: v['n'] + ('' if v['distrital'] else ' †')
    with open(CSV, 'w', encoding='utf-8', newline='') as a:
        w = csv.writer(a); campos = ('comuna', 'comuna_misma_region', 'distrito', 'distrito_misma_comuna', 'comuna_ajuste_completo', 'distrito_ajuste_completo')
        w.writerow(('variable', 'nombre', 'capa', 'etiqueta', *(f'{c}_{q}' for c in campos for q in ('puntos', 'margen', 'clara')), 'comuna_lugar_lasso', 'distrito_lugar_lasso', 'comuna_pruebas', 'distrito_pruebas'))
        for v in s['variables']: w.writerow((v['id'], v['n'], CAPAS[v['capa']], v['etiqueta'], *(q for x in (*v['comp'], *v['doble']) for q in (('', '', '') if x is None else (round(x[0], 4), round(x[1], 4), int(x[2])))), *(q or '' for q in v['lugar']), *('' if q is None else f'{q[0]} de {q[1]}' for q in v['firme'])))
    def tabla(nivel, capas):
        i = NIVELES.index(nivel)
        return md(['Variable', 'Resultado', *s['comparaciones'], 'Ajuste completo', 'Lugar, lasso', 'Pruebas'], [[nombre(v), ETIQUETAS[v['etiqueta']][0], *map(n, v['comp']), n(v['doble'][i]), v['lugar'][i] or '', '{} de {}'.format(*v['firme'][i])] for v in orden(s, nivel, capas)])
    t = [f'''# Qué variables se asocian más con la desocupación

Este informe evalúa con un mismo procedimiento {len(CLAVES)} variables comunales y ordena las que más se asocian con la desocupación del censo 2024. Hay una vuelta con {s['unidades'][0]} comunas y otra con {f(s['unidades'][1], 0)} distritos censales de {MIN_FUERZA} o más personas en la fuerza de trabajo. Son asociaciones entre lugares, no efectos, y no indican qué personas tienen mayor riesgo.

## Cómo leer las tablas

Cada cifra indica cuántos puntos cambia la desocupación con una desviación estándar más de la variable, medida entre comunas. Siempre se descuentan siete condiciones de fondo: escolaridad, personas de 18 a 24 años, personas de 60 años o más, inmigrantes, pueblos originarios, ruralidad y población. Lo que sigue a ± es el margen de error de 95%. El asterisco marca las diferencias claras, después de corregir por el número de variables probadas.

Comparar distritos de una misma comuna elimina todo lo que la comuna comparte. El signo † indica que la variable solo existe por comuna y no se puede comprobar dentro de ellas.

''', md(['Resultado', 'Qué significa'], [[a, b[0].upper() + b[1:]] for a, b in ETIQUETAS.values()]),
         '\nEl ajuste completo descuenta las demás variables que elige lasso, incluidos los oficios y las ramas. El lugar es el orden según un lasso que da menos peso a los casos atípicos. Las pruebas cuentan en cuántos cambios del modelo se mantienen el signo y un valor p menor que 0,05: mismo peso para todos, solo unidades más grandes, sin inmigrantes ni pueblos originarios entre las condiciones de fondo, y sin cada una de las regiones.\n']
    for nivel in NIVELES: t += [f'\n## Vuelta por {nivel}\n\n', tabla(nivel, (0, 1, 2)), '\n### Posibles consecuencias del desempleo\n\nSe prueban una a una y nunca se descuentan de las demás.\n\n', tabla(nivel, (3,))]
    t += ['\n## Cuánto se acierta\n\nParte de las diferencias de desocupación que acierta un modelo (red elástica) en comunas o regiones que no usó para estimarse, en %.\n\n', md(['Variables', 'Comunas, otras comunas', 'Comunas, otras regiones', 'Distritos, otras comunas', 'Distritos, otras regiones'], [[k, *(f(x, 0) for x in v)] for k, *v in s['acierto']]),
          f'''
## Límites

- Comparar distritos de una misma comuna elimina lo que la comuna comparte, pero no el hecho de que cada persona vive donde puede pagar.
- Las cuatro comparaciones usan el mismo censo. Que coincidan no equivale a una confirmación independiente.
- Las condiciones de fondo se eligieron con criterio propio y después de examinar los datos.
- Las ramas y los oficios describen a quienes tienen trabajo. Si un sector despide, su peso baja cuando sube la desocupación.
- El INE oculta la cifra de inmigrantes y de pueblos originarios en cerca de una de cada cuatro manzanas, lo que afecta más a los distritos.
- Los rubros del SII se registran en la casa matriz de la empresa, no donde se trabaja.

## Variables que no se evaluaron

''', md(['Variable', 'Razón'], [[k, v[0].upper() + v[1:]] for k, v in s['excluidas']])]
    with open(MD, 'w', encoding='utf-8', newline='\n') as a: a.write(''.join(t))
    with open(JSON, 'w', encoding='utf-8', newline='\n') as a: json.dump(json.loads(json.dumps(s, allow_nan=False), parse_float=lambda v: round(float(v), 7)), a, ensure_ascii=False, separators=(',', ':'))

def abrir(): return closing(sqlite3.connect(Path(BD).as_uri() + '?mode=ro', uri=True))
def falta_base():
    if not os.path.exists(BD): return True
    with abrir() as db: return not db.execute("SELECT 1 FROM sqlite_master WHERE name = 'censo_distrital'").fetchone()

def main():
    if falta_base(): print('Paso 1 de 4: base de datos. Tarda cerca de un minuto si los archivos ya están descargados.', flush=True); construir.main()
    else: print('Paso 1 de 4: base de datos. Ya está al día.')
    if any(not os.path.exists(a) or os.path.getmtime(a) < os.path.getmtime(BD) for a in (tipologia.CSV, tipologia.JSON)): print('Paso 2 de 4: tipos de comuna. Tarda menos de un minuto.', flush=True); tipologia.main()
    else: print('Paso 2 de 4: tipos de comuna. Ya están al día.')
    print('Paso 3 de 4: importancia de las variables', flush=True)
    with abrir() as db: d = leer(db)
    s = reunir(d, calcular(d))
    print('Paso 4 de 4: informe y página', flush=True); escribir(s)
    from resultados import comunas  # aquí, porque resultados.py lee el archivo que se acaba de escribir
    comunas(); print('Listo. Escritos', CSV, MD, 'y', JSON)

if __name__ == '__main__':
    main()

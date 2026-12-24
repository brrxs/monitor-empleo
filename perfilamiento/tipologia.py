# Perfilamiento: explica las diferencias de empleo entre comunas y las agrupa en tipos.
# Para cada comuna estima lo esperable según sus condiciones, la brecha con lo observado y las comunas más parecidas.
# Escribe en perfilamiento/local: tipologia.csv (la usa modelos.py), tipologia.md y tipologia.json (todo lo que muestra comunas.html).
import os
os.environ.setdefault('OMP_NUM_THREADS', '1')  # un hilo por proceso: el trabajo se reparte entre procesos
import csv, json, sqlite3
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
from scipy.optimize import brentq
from scipy.stats import spearmanr
from sklearn.metrics import adjusted_rand_score
from sklearn.mixture import GaussianMixture

from construir import BD, LOCAL

CSV, MD, JSON = (os.path.join(LOCAL, 'tipologia.' + e) for e in ('csv', 'md', 'json'))
DESDE = '2025-01'
RAMAS = dict(zip('abcdefghijklmnopqrstu', ('Agricultura y pesca', 'Minería', 'Industria', 'Electricidad y gas', 'Agua y desechos', 'Construcción', 'Comercio', 'Transporte', 'Alojamiento y comidas',
             'Información y comunicaciones', 'Finanzas', 'Inmobiliarias', 'Servicios profesionales', 'Servicios administrativos', 'Administración pública', 'Enseñanza', 'Salud', 'Arte y recreación',
             'Otros servicios', 'Hogares como empleadores', 'Organismos extraterritoriales')))
raiz, log = np.sqrt, np.log
# Condiciones de cada comuna: nombre, grupo, valor y transformación con que entra al modelo. Los porcentajes van de 0 a 100
VARIABLES = {
    'escolaridad': ('Escolaridad, años', 'Educación y población', lambda c: c['escolaridad_18_mas'], None),
    'edad_18_24': ('Personas de 18 a 24 años, %', 'Educación y población', lambda c: 100 * c['edad_18_24'] / c['poblacion'], None),
    'edad_60_mas': ('Personas de 60 años o más, %', 'Educación y población', lambda c: 100 * c['edad_60_mas'] / c['poblacion'], None),
    'inmigrantes': ('Inmigrantes, %', 'Educación y población', lambda c: 100 * c['inmigrantes'] / c['poblacion'], lambda v: log(v + .2)),
    'pueblos': ('Pueblos originarios, %', 'Educación y población', lambda c: 100 * c['pueblos_originarios'] / c['poblacion'], lambda v: log(v + .5)),
    'jefa_mujer': ('Hogares con jefa mujer, %', 'Hogares y vivienda', lambda c: 100 * c['hogares_jefa_mujer'] / c['hogares'], None),
    'con_menores': ('Hogares con menores de edad, %', 'Hogares y vivienda', lambda c: 100 * c['hogares_con_menores'] / c['hogares'], None),
    'hacinadas': ('Viviendas hacinadas, %', 'Hogares y vivienda', lambda c: 100 * c['viviendas_hacinadas'] / c['viviendas_ocupadas'], None),
    'arriendo': ('Hogares que arriendan, %', 'Hogares y vivienda', lambda c: 100 * (c['arriendo_con_contrato'] + c['arriendo_sin_contrato']) / c['hogares'], None),
    'independientes': ('Trabajadores independientes, %', 'Trabajo de los residentes', lambda c: 100 * c['independientes'] / c['ocupados'], None),
    **{'rama_' + r: (RAMAS[r] + ', %', 'Trabajo de los residentes', lambda c, r=r: 100 * c['rama_' + r] / sum(c['rama_' + q] for q in RAMAS), raiz) for r in 'abcfghiopq'},
    'rural': ('Población rural, %', 'Territorio', lambda c: 100 * (1 - c['poblacion_urbana'] / c['poblacion']), None),
    'poblacion': ('Población', 'Territorio', lambda c: c['poblacion'], log)}
ANTERIORES = {'pobreza_ingresos_2022': 'Pobreza por ingresos, %', 'pobreza_multidimensional_2022': 'Pobreza multidimensional, %', 'log_poblacion_2024': 'Población', 'prop_65_mas_2024': 'Personas de 65 años o más, %', 'prop_ingresos_propios_2024': 'Ingresos municipales propios, %'}
# Resultado: nombre, fuente y condiciones que no se usan para explicarlo. Ser independiente es casi parte de la definición de informalidad
RESULTADOS = {'desocupacion': ('Desocupación', 'Censo 2024', ()), 'elementales': ('Ocupaciones elementales', 'Censo 2024', ()), 'informalidad': ('Informalidad', f'ENE desde {DESDE}', ('independientes',))}
MIN_POBLACION, MIN_CONGLOMERADOS = 2000, 5  # cortes propios: con menos no se estima lo esperable
DESTACADA = 1.96  # una brecha se destaca si supera este múltiplo de la diferencia habitual entre comunas de su tamaño
REJA = [(a, b) for a in np.logspace(-1, 3, 13) for b in np.logspace(-1, 4, 11)]  # penalización de las condiciones y de las regiones
SORTEOS, PARECIDAS, DIMENSIONES = 2000, 8, 5

def logit(p): return np.log(p / (1 - p))
def tasa(e): return 100 / (1 + np.exp(-e))

def ajustar(M, D, y, w, reja=REJA):
    # Regresión penalizada con dos penalizaciones, elegidas por el error al dejar fuera cada comuna, que tiene fórmula cerrada
    A, w = np.column_stack([np.ones(len(y)), M, D]), w / w.mean()
    G, g, p = A.T @ (A * w[:, None]), A.T @ (w * y), M.shape[1]; mejor = None
    for a, b in reja if D.shape[1] else [(a, 1) for a in dict.fromkeys(a for a, _ in reja)]:
        K = np.linalg.inv(G + np.diag(np.r_[0, np.full(p, a), np.full(D.shape[1], b)])); beta = K @ g; AK = A @ K
        e = (y - A @ beta) / (1 - w * (AK * A).sum(1)); costo = w @ e ** 2
        if mejor is None or costo < mejor[0]: mejor = costo, (a, b), beta, AK, e
    _, lam, beta, AK, e = mejor
    sin = beta - AK * (w * e)[:, None]  # coeficientes al dejar fuera cada comuna
    base = A[:, :p + 1]
    return {'lam': lam, 'beta': beta, 'con_region': (A * sin).sum(1), 'sin_region': (base * sin[:, :p + 1]).sum(1), 'A': A, 'p': p}

def escala(e, w0, v):
    # Varianza entre comunas que no se debe al muestreo, de modo que los errores estandarizados tengan varianza 1
    q = lambda s: (e ** 2 / (s / w0 + v)).mean() - 1
    return brentq(q, 1e-8, 100) if q(1e-8) > 0 else 1e-8

def estandarizar(T): return ((T - T.mean(0)) / T.std(0)).clip(-4, 4)

def brechas(M, region, y, w0, v, semilla=1):
    # Lo observado se compara con lo esperable en una comuna de condiciones similares del país (sin región) y de su región (con región).
    # Si hay error de muestreo (v), la brecha se acerca a cero según la confiabilidad del dato
    # Cuánto menos varían las comunas grandes se estima con los datos: w0 se eleva al exponente más verosímil
    D = (region[:, None] == np.unique(region)).astype(float); e = y - ajustar(M, D, y, w0)['con_region']
    def desajuste(q): V = escala(e, q, v) / q + v; return (np.log(V) + e ** 2 / V).sum()
    w0 = min((w0 ** g for g in np.arange(0, 2.51, .25)), key=desajuste); s = np.var(y)
    for _ in range(12 if v.any() else 1):
        w = 1 / (s / w0 + v); m = ajustar(M, D, y, w); s = escala(y - m['con_region'], w0, v)
    if not v.any(): w = w0
    A, p, n = m['A'], m['p'], len(y); P = np.diag(np.r_[0, np.full(p, m['lam'][0]), np.full(D.shape[1], m['lam'][1])])
    conf = (s / w0) / (s / w0 + v); eta, eta0 = m['con_region'], m['sin_region']; est = eta + conf * (y - eta)
    # Márgenes: coeficientes sorteados con la covarianza del modelo, que incluye la incertidumbre de la penalización, al dejar fuera cada comuna.
    # Un remuestreo de comunas daba márgenes demasiado angostos en datos simulados
    azar, W, c = np.random.default_rng(semilla), w / w.mean(), 1 / (1 / (s / w0 + v)).mean(); K = np.linalg.inv(A.T @ (A * W[:, None]) + P)
    AK = A @ K; h = (AK * A).sum(1); extra = np.sqrt(c * W / (1 - W * h)) * azar.normal(size=(SORTEOS, n)); b = azar.multivariate_normal(np.zeros(len(P)), c * K, SORTEOS)
    e0 = eta0 + b[:, :p + 1] @ A[:, :p + 1].T + extra * (AK[:, :p + 1] * A[:, :p + 1]).sum(1); e = eta + b @ A.T + extra * h
    t = e + conf * (y - e) + azar.normal(size=(SORTEOS, n)) * np.sqrt(conf * v); sorteo = np.array([tasa(t) - tasa(e0), tasa(e) - tasa(e0), tasa(t) - tasa(e), tasa(e0), tasa(e)])
    margen = 1.96 * sorteo.std(1)
    nacional, regional, local = tasa(est) - tasa(eta0), tasa(eta) - tasa(eta0), tasa(est) - tasa(eta)
    raro = lambda e, s: abs(e) / np.sqrt(s / w0 + v) > DESTACADA
    return {'estimada': tasa(est), 'esperada': tasa(eta0), 'esperada_region': tasa(eta), 'nacional': nacional, 'regional': regional, 'local': local, 'margen': margen, 'confiabilidad': conf,
            'destaca': raro(y - eta0, escala(y - eta0, w0, v)) & (abs(nacional) > margen[0]), 'destaca_local': raro(y - eta, s) & (abs(local) > margen[2]), 'peso': w, 'w0': w0, 'lam': m['lam'], 'residuo': y - eta, 'residuo_sin_region': y - eta0, 's': s}

def explicado_fuera(args):
    # Parte de las diferencias entre comunas que el modelo acierta en comunas que no usó: diez partes, tres veces
    M, region, y, w = args; D = (region[:, None] == np.unique(region)).astype(float) if region is not None else np.zeros((len(y), 0)); azar, r = np.random.default_rng(1), []
    for _ in range(3):
        parte, pred = azar.permutation(len(y)) % 10, np.zeros(len(y))
        for k in range(10):
            a, b = parte != k, parte == k; pred[b] = np.column_stack([np.ones(b.sum()), M[b], D[b]]) @ ajustar(M[a], D[a], y[a], w[a], REJA[::2])['beta']
        r.append(1 - w @ (y - pred) ** 2 / (w @ (y - np.average(y, weights=w)) ** 2))
    return float(np.mean(r))

def moran(e, lat, lon):
    # Parecido entre cada comuna y sus cinco vecinas más cercanas: 0 es azar. El valor p compara con 999 repartos al azar
    ok = np.isfinite(lat) & np.isfinite(lon); e, a, o = e[ok] - e[ok].mean(), np.radians(lat[ok]), np.radians(lon[ok])
    d = np.hypot((o[:, None] - o) * np.cos((a[:, None] + a) / 2), a[:, None] - a); np.fill_diagonal(d, 9); v = d.argsort(1)[:, :5]
    i = lambda x: x @ x[v].mean(1) / (x @ x); azar = np.random.default_rng(1)
    return float(i(e)), float((1 + sum(i(azar.permutation(e)) >= i(e) for _ in range(999))) / 1000)

def leer_comunas(db):
    # Condiciones, resultados y pesos de cada comuna
    com = [dict(r) for r in db.execute('SELECT * FROM comunas JOIN censo_comunal USING (codigo_comuna) ORDER BY codigo_comuna')]; n = len(com); num = lambda k: np.array([np.nan if c[k] is None else c[k] for c in com], float)
    x = np.full((n, len(VARIABLES)), np.nan)
    for i, c in enumerate(com):
        if c['hogares'] and c['ocupados'] and c['viviendas_ocupadas']: x[i] = [v[2](c) for v in VARIABLES.values()]
    with np.errstate(invalid='ignore'): t = np.column_stack([f(x[:, j]) if f else x[:, j] for j, (*_, f) in enumerate(VARIABLES.values())])
    des, ocu, ciuo = num('desocupados'), num('ocupados'), sum(num(f'ciuo_{k}') for k in range(10))
    # Informalidad por comuna con su error estándar. El diseño de la ENE aumenta la varianza de una muestra simple en un factor común a todas las comunas
    pos, q = {c['codigo_comuna']: i for i, c in enumerate(com)}, defaultdict(list)
    for c, nn, o, f in db.execute('SELECT codigo_comuna, SUM(n_ocupados), SUM(ocupados), SUM(informales) FROM ene_conglomerado WHERE trimestre >= ? GROUP BY codigo_comuna, conglomerado', (DESDE,)): q[pos[c]].append((nn, o, f))
    inf, var, casos, grupos = np.full(n, np.nan), np.full(n, np.nan), np.zeros(n), np.zeros(n, int)
    for i, f in q.items():
        f = np.array(f); casos[i], grupos[i] = f[:, 0].sum(), len(f); r = f[:, 2].sum() / f[:, 1].sum()
        if len(f) >= MIN_CONGLOMERADOS and 0 < r < 1: inf[i] = r; var[i] = len(f) / (len(f) - 1) * ((f[:, 2] - r * f[:, 1]) ** 2).sum() / f[:, 1].sum() ** 2
    ok = np.isfinite(inf); simple = inf * (1 - inf) / np.where(casos, casos, 1); diseno = var[ok].sum() / simple[ok].sum()
    with np.errstate(divide='ignore', invalid='ignore'): y = {'desocupacion': des / (des + ocu), 'elementales': num('ciuo_9') / ciuo, 'informalidad': inf}
    return {'com': com, 'x': x, 't': t, 'y': y, 'v': {'desocupacion': np.zeros(n), 'elementales': np.zeros(n), 'informalidad': diseno / (casos * inf * (1 - inf) + 1e-9)}, 'ft': des + ocu, 'poblacion': num('poblacion'), 'casos': casos, 'grupos': grupos, 'diseno': diseno,
            'anteriores': np.column_stack([num(k) for k in ANTERIORES]), 'region': np.array([c['codigo_region'] for c in com]), 'lat': num('latitud'), 'lon': num('longitud')}

FORMAS = {'full': 'libre', 'tied': 'común', 'diag': 'diagonal', 'spherical': 'esférica'}

def dimensiones(M):
    # Componentes principales de las condiciones; el signo se fija para que la primera crezca con la ruralidad
    val, vec = np.linalg.eigh(np.cov(M.T)); vec = vec[:, ::-1][:, :DIMENSIONES]
    vec *= np.sign(vec[abs(vec).argmax(0), range(DIMENSIONES)])
    if vec[list(VARIABLES).index('rural'), 0] < 0: vec[:, 0] *= -1
    return M @ vec, vec, val[::-1][:DIMENSIONES] / val.sum()

def mezcla(z, k, forma, inicios, semilla=1):
    return GaussianMixture(k, covariance_type=forma, n_init=inicios, random_state=semilla, reg_covar=1e-2).fit(z)

def evaluar(args):
    # Estabilidad: índice de Rand ajustado (1 = mismos grupos) al remuestrear comunas y al quitar las extremas
    z, k, forma = args
    m = mezcla(z, k, forma, 30); g, azar, normal = m.predict(z), np.random.default_rng(1), (abs(z / z.std(0)) < 3).all(1)
    rand = [adjusted_rand_score(g, mezcla(z[azar.integers(0, len(z), len(z))], k, forma, 5, b).predict(z)) for b in range(50)]
    orden = np.argsort(m.means_[:, 0])  # tipos de más urbanos a más rurales
    return {'k': k, 'forma': forma, 'prob': m.predict_proba(z)[:, orden], 'bic': m.bic(z), 'menor': int(np.bincount(g, minlength=k).min()), 'estable': float(np.median(rand)),
            'sin_extremas': adjusted_rand_score(g[normal], mezcla(z[normal], k, forma, 30).predict(z[normal]))}

# Seis tipos con covarianza diagonal. Los nombres resumen lo que más los distingue y van de los tipos más urbanos a los más rurales.
# Cada comuna de ANCLAS debe caer en su tipo: si los datos cambian y no lo hace, los nombres dejaron de valer y el proceso se detiene
ELEGIDA = (6, 'diag')
TIPOS = {'urbanas_comercio_transporte': 'Urbanas de comercio y transporte', 'urbanas_alta_escolaridad': 'Urbanas de alta escolaridad', 'mineria_inmigracion': 'Con minería o alta inmigración',
         'intermedias': 'Intermedias', 'agricolas': 'Agrícolas', 'pequenas_publico_independiente': 'Pequeñas, de empleo público e independiente'}
ANCLAS = ('San Bernardo', 'La Florida', 'Antofagasta', 'Los Ángeles', 'San Clemente', 'Coyhaique')
DESCRIPTORES = ('Pobreza por ingresos, %', 'Pobreza multidimensional, %', 'Ingresos municipales propios, %', 'Personas con discapacidad, %')
CLASE_DUDOSA = .8
MIN_COMUNAS = 10  # corte propio: con menos comunas en un tipo no se informan sus cifras de la ENE

def preparar(d, k, minimo=MIN_POBLACION, pesos=True, sin=(), con=()):
    # Comunas y datos con que se estima un resultado. sin y con quitan o agregan condiciones, para probar cuánto cambia la brecha
    y = d['y'][k]; col = [j for j, v in enumerate(VARIABLES) if v not in (*RESULTADOS[k][2], *sin)]; T = d['t'][:, col]
    if con: T = np.column_stack([T, d['anteriores'][:, [list(ANTERIORES).index(c) for c in con]]])
    with np.errstate(invalid='ignore'): ok = (d['poblacion'] >= minimo) & np.isfinite(T).all(1) & (y > 0) & (y < 1)
    w0 = np.sqrt(d['ft'][ok] / d['ft'][ok].mean()).clip(max=3) if pesos else np.ones(ok.sum())
    return ok, estandarizar(T[ok]), d['region'][ok], logit(y[ok]), w0, d['v'][k][ok]

def correr(args):
    d, k, opciones = args; ok, *datos = preparar(d, k, **opciones)
    return ok, brechas(*datos)

PRUEBAS = [('Desde 1.000 habitantes', {'minimo': 1000}), ('Desde 5.000 habitantes', {'minimo': 5000}), ('Todas las comunas pesan lo mismo', {'pesos': False}),
           ('Sin inmigrantes ni pueblos originarios', {'sin': ('inmigrantes', 'pueblos')}), ('Con pobreza por ingresos y multidimensional', {'con': ('pobreza_ingresos_2022', 'pobreza_multidimensional_2022')})]

def f(x, d=1): return f'{round(float(x), d) + 0.0:,.{d}f}'.translate(str.maketrans(',.', '.,'))
def signo(x, d=1): return ('+' if round(x, d) > 0 else '') + f(x, d)

def md(cabeza, filas):
    return '\n'.join('| ' + ' | '.join(map(str, r)) + ' |' for r in (cabeza, ['---'] * len(cabeza), *filas)) + '\n'

def razon(num, den):
    # Razón de totales y su error estándar, con la comuna como conglomerado
    r = num.sum() / den.sum()
    return 100 * r, 100 * np.sqrt(len(num) / (len(num) - 1) * ((num - r * den) ** 2).sum()) / den.sum()

def explicado(y, peso, M):
    # Parte de las diferencias de y entre comunas que recogen las columnas de M, ponderada
    q = np.sqrt(peso); b = np.linalg.lstsq(M * q[:, None], y * q, rcond=None)[0]
    return 1 - (peso * (y - M @ b) ** 2).sum() / (peso * (y - np.average(y, weights=peso)) ** 2).sum()

def main():
    db = sqlite3.connect(Path(BD).as_uri() + '?mode=ro', uri=True); db.row_factory = sqlite3.Row
    d = leer_comunas(db); com, n = d['com'], len(d['com']); nombre = [c['nombre_comuna'] for c in com]
    ok = (d['poblacion'] >= MIN_POBLACION) & np.isfinite(d['t']).all(1); idx = np.where(ok)[0]
    M = estandarizar(d['t'][ok]); Z, ejes, varianza = dimensiones(M)
    grupos = list(dict.fromkeys(v[1] for v in VARIABLES.values()))
    with ProcessPoolExecutor(8) as p:
        tipos = p.map(evaluar, [(Z, k, c) for k in range(7, 0, -1) for c in FORMAS])
        base = dict(zip(RESULTADOS, p.map(correr, [(d, k, {}) for k in RESULTADOS])))
        prueba = {(k, t): p.submit(correr, (d, k, o)) for k in RESULTADOS for t, o in PRUEBAS}
        cuanto = {}
        for k in RESULTADOS:
            o, X, reg, y, _, _ = preparar(d, k); w = base[k][1]['peso']; col = [v for v in VARIABLES if v not in RESULTADOS[k][2]]
            viejas = np.isfinite(d['anteriores'][o]).all(1); A = estandarizar(d['anteriores'][o][viejas])
            de = lambda g: np.array([VARIABLES[v][1] == g for v in col])
            for t, x in {'anteriores': (A, None, y[viejas], w[viejas]), 'anteriores_region': (A, reg[viejas], y[viejas], w[viejas]), 'region': (X[:, :0], reg, y, w), 'modelo': (X, None, y, w), 'modelo_region': (X, reg, y, w),
                         **{('solo', g): (X[:, de(g)], None, y, w) for g in grupos}, **{('sin', g): (X[:, ~de(g)], reg, y, w) for g in grupos}}.items(): cuanto[k, t] = p.submit(explicado_fuera, x)
        sol = sorted(tipos, key=lambda s: s['bic']); prueba = {q: r.result() for q, r in prueba.items()}; cuanto = {q: 100 * r.result() for q, r in cuanto.items()}

    # Resultado de cada comuna, o por qué no tiene
    B, motivo = {}, {}
    for k, (o, b) in base.items():
        for j, i in enumerate(np.where(o)[0]): B[k, i] = {q: v.T[j] for q, v in b.items() if q not in ('lam', 's')}
        for i in np.where(~o)[0]:
            motivo[k, i] = ('menos de 2.000 habitantes' if d['poblacion'][i] < MIN_POBLACION else 'faltan datos del censo' if k != 'informalidad' or not ok[i] else 'sin entrevistas de la ENE desde 2025' if not d['casos'][i]
                            else f'menos de {MIN_CONGLOMERADOS} conglomerados en la ENE' if d['grupos'][i] < MIN_CONGLOMERADOS else 'muestra insuficiente en la ENE')
    destacan = {k: sorted((i for q, i in B if q == k and B[k, i]['destaca']), key=lambda i: -B[k, i]['nacional']) for k in RESULTADOS}
    espacio = {k: [moran(b[q], d['lat'][o], d['lon'][o]) for q in ('residuo_sin_region', 'residuo')] for k, (o, b) in base.items()}
    sensible = {}
    for (k, t), (o, b) in prueba.items():
        o0, b0 = base[k]; c = o & o0; a, z = c[o0], c[o]
        sensible[k, t] = [int(o.sum()), *(float(spearmanr(b0[q][a], b[q][z])[0]) for q in ('nacional', 'local')), int((b0['destaca'][a] & b['destaca'][z]).sum()), int(b0['destaca'][a].sum()), int((~b0['destaca'][a] & b['destaca'][z]).sum())]
    disc = np.array([100 * c['discapacidad'] / c['poblacion'] for c in com]); desc = np.column_stack([d['anteriores'][:, 0], d['anteriores'][:, 1], 100 * d['anteriores'][:, 4], disc])
    relacion = {k: [float(spearmanr(b['nacional'], desc[o, j], nan_policy='omit')[0]) for j in range(len(DESCRIPTORES))] for k, (o, b) in base.items()}
    cerca = np.hypot.reduce(Z[:, None] - Z, axis=2); np.fill_diagonal(cerca, np.inf); parecidas = cerca.argsort(1)[:, :PARECIDAS]

    # Tipos
    elegida = next(s for s in sol if (s['k'], s['forma']) == ELEGIDA); prob = elegida['prob']; orden = (-prob).argsort(1); claves, T = list(TIPOS), range(len(TIPOS)); g = orden[:, 0]
    for t, a in enumerate(ANCLAS):
        if g[np.where(idx == nombre.index(a))[0][0]] != t: raise SystemExit(f'{a} ya no está en el tipo {claves[t]}: revisar los nombres en TIPOS')
    with open(CSV, 'w', encoding='utf-8', newline='') as a:
        w = csv.writer(a); w.writerow(('codigo_comuna', 'nombre_comuna', 'tipo', 'probabilidad', 'segundo_tipo'))
        w.writerows((com[i]['codigo_comuna'], nombre[i], claves[g[j]], round(prob[j, g[j]], 4), claves[orden[j, 1]] if prob[j, g[j]] < CLASE_DUDOSA else '') for j, i in enumerate(idx))
    pos = {com[i]['codigo_comuna']: j for j, i in enumerate(idx)}
    def leer(consulta, *a):
        q = defaultdict(lambda: np.zeros(len(idx)))
        for r in db.execute(consulta, a):
            if r['codigo_comuna'] in pos:
                for k in r.keys()[1:]: q[k][pos[r['codigo_comuna']]] = r[k] or 0
        return q
    suma = lambda *cs: ', '.join(f'SUM({c}) {c}' for c in cs)
    ene = leer(f"SELECT codigo_comuna, {suma('edad_trabajar', 'ocupados', 'desocupados', 'potencial', 'n_desocupados', 'n_potencial')} FROM ene_comunal WHERE trimestre >= ? GROUP BY 1", DESDE)
    con = leer(f"SELECT codigo_comuna, {suma('ocupados', 'informales')} FROM ene_conglomerado WHERE trimestre >= ? GROUP BY 1", DESDE)
    sii = leer('SELECT codigo_comuna, SUM(trabajadores) trabajadores, SUM(CASE WHEN renta_neta_uf IS NOT NULL THEN trabajadores_por_meses END) meses, SUM(renta_neta_uf) renta FROM sii_comunal GROUP BY 1')
    cen = leer('SELECT * FROM (SELECT codigo_comuna, ' + ', '.join(['ocupados', 'desocupados', 'fuera_fuerza', *(f'ciuo_{q}' for q in range(10)), *('rama_' + r for r in RAMAS)]) + ' FROM censo_comunal)')
    ft, cft = ene['ocupados'] + ene['desocupados'], cen['ocupados'] + cen['desocupados']; ramas = {r: cen['rama_' + r] for r in RAMAS}; total = sum(ramas.values())
    tasas = [('Desocupación, censo 2024', cen['desocupados'], cft), ('Ocupaciones elementales, % de ocupados, censo 2024', cen['ciuo_9'], sum(cen[f'ciuo_{q}'] for q in range(10))), ('Informalidad, % de ocupados, ENE', con['informales'], con['ocupados']),
             ('Participación laboral, censo 2024', cft, cft + cen['fuera_fuerza']), ('Desocupación, ENE', ene['desocupados'], ft), ('Fuerza de trabajo potencial, % de 15 años o más, ENE', ene['potencial'], ene['edad_trabajar'])]
    def explica(X):
        r = []
        for k in RESULTADOS:
            q = base[k][0][ok]; r.append(explicado(d['y'][k][ok][q], d['ft'][ok][q], X[q]))
        return r
    def describir(s):
        g, k = s['prob'].argmax(1), s['k']; G = [g == t for t in range(k)]
        def valor(n, a, b, h):
            if not h.any() or 'ENE' in n and h.sum() < MIN_COMUNAS: return None
            r, e = razon(a[h], b[h]) if h.sum() > 1 else (100 * a[h].sum() / b[h].sum(), None)
            return [r, None if e is None else 1.96 * e]
        def llenar(v): q = dict(zip(idx.tolist(), v)); return [q.get(i) for i in range(len(com))]
        media = lambda X, h: [None if not h.any() else float(np.nanmean(v[h])) for v in X.T]
        x = d['x'][ok].copy(); x[:, list(VARIABLES).index('poblacion')] = np.log(d['poblacion'][ok])
        return {**{q: s[q] for q in ('k', 'forma', 'bic', 'menor', 'estable', 'sin_extremas')}, 'dudosas': int((s['prob'].max(1) < CLASE_DUDOSA).sum()), 'explica': explica(np.eye(k)[g][:, [h.any() for h in G]]),
                'tipo': llenar(g.tolist()), 'prob': llenar(s['prob'].max(1).round(3).tolist()), 'media': np.array([media(x, h) for h in G], object).T.tolist(), 'desc': np.array([media(desc[ok], h) for h in G], object).T.tolist(),
                'tasas': [[valor(n, a, b, h) for h in G] for n, a, b in tasas], 'entrevistas': [[int(ene[q][h].sum()) if h.sum() >= MIN_COMUNAS else None for h in G] for q in ('n_desocupados', 'n_potencial')],
                'formales': [100 * sii['trabajadores'][h].sum() / cen['ocupados'][h].sum() if h.any() else None for h in G], 'renta': [sii['renta'][h].sum() / sii['meses'][h].sum() / 12 if sii['meses'][h].sum() else None for h in G],
                'ramas': [[100 * v[h].sum() / total[h].sum() if h.any() else None for h in G] for v in ramas.values()]}
    soluciones = [describir(s) for s in sorted(sol, key=lambda s: (s['k'], s['bic']))]; E = next(s for s in soluciones if (s['k'], s['forma']) == ELEGIDA)
    recta = explica(np.column_stack([np.ones(len(Z)), Z]))

    # Informe
    nt = list(TIPOS.values()); R = RESULTADOS; pct = lambda x: f(x, 0) + '%'
    cab = ['', *(r[0] for r in R.values())]; por = lambda t: [pct(cuanto[k, t]) for k in R]
    fila = lambda k, i: [nombre[i], f(100 * d['y'][k][i]), f(B[k, i]['esperada']), f"{signo(B[k, i]['nacional'])} ± {f(B[k, i]['margen'][0])}", signo(B[k, i]['regional']), signo(B[k, i]['local'])]
    texto = [f'''# Diferencias de empleo entre comunas

Este informe compara el empleo de cada comuna con lo esperable según las condiciones de sus residentes. Todas sus cifras están también en `comunas.html`. Son asociaciones, no efectos: una brecha indica que hay más o menos que en comunas de condiciones similares, no una buena o mala gestión.

## Cuánto se explica

Parte de las diferencias entre comunas que el modelo acierta en comunas que no usó para estimarse.

''', md(cab, [['Comunas', *(int(base[k][0].sum()) for k in R)], ['Cinco variables de la versión anterior', *por('anteriores')], ['Cinco variables anteriores y región', *por('anteriores_region')], ['Solo región', *por('region')], ['Modelo nuevo', *por('modelo')], ['**Modelo nuevo y región**', *por('modelo_region')]]),
        '\nLa primera cifra de cada grupo es lo que explica por sí solo, sin región. La segunda es lo que se pierde al quitarlo del modelo completo, en puntos.\n\n',
        md(cab, [[g, *(f"{pct(cuanto[k, ('solo', g)])}, {f(cuanto[k, 'modelo_region'] - cuanto[k, ('sin', g)])}" for k in R)] for g in grupos]),
        '\n## Brechas destacadas\n\nLa brecha es lo observado menos lo esperable, en puntos. La parte regional es la que comparte la región y la local, el resto. Se destacan las que superan su margen de error y son inusuales para el tamaño de la comuna. Por azar se espera cerca de una de cada veinte.\n']
    for k, (nom, fuente, _) in R.items():
        texto += [f'\n### {nom}, {fuente}\n\n', md(['Comuna', 'Observado, %', 'Esperable, %', 'Brecha', 'Parte regional', 'Parte local'], [fila(k, i) for i in destacan[k]])]
    texto += ['\nEn la informalidad la brecha usa una cifra corregida por el tamaño de la muestra, por lo que es menor que la resta entre lo observado y lo esperable.\n\n## Solidez\n\nLa correlación compara el orden de las comunas según su brecha con el del modelo elegido. Las destacadas son las que se mantienen, y después las nuevas.\n\n',
              md(['Resultado', 'Cambio', 'Comunas', 'Correlación, brecha total', 'Correlación, parte local', 'Destacadas que se mantienen', 'Destacadas nuevas'], [[R[k][0], t, s[0], f(s[1], 2), f(s[2], 2), f'{s[3]} de {s[4]}', s[5]] for (k, t), s in sensible.items()]),
              '\nParecido entre comunas vecinas en lo que el modelo no explica (índice de Moran, 0 es azar, con su valor p).\n\n', md(cab, [['Sin región', *(f'{f(espacio[k][0][0], 2)} (p = {f(espacio[k][0][1], 3)})' for k in R)], ['Con región', *(f'{f(espacio[k][1][0], 2)} (p = {f(espacio[k][1][1], 3)})' for k in R)]]),
              '\nCorrelación de la brecha con variables que no se usaron.\n\n', md(cab, [[v, *(f(relacion[k][j], 2) for k in R)] for j, v in enumerate(DESCRIPTORES)]),
              f'\n## Tipos de comuna\n\nLos tipos son una etiqueta para leer el mapa. {E["dudosas"]} de {len(idx)} comunas quedan entre dos tipos, con una probabilidad menor que 0,80.\n\n',
              md(['', *nt], [['Comunas', *np.bincount(g).tolist()], *([v[0], *(f(np.exp(x), 0) if c == 'poblacion' else f(x) for x in E['media'][j])] for j, (c, v) in enumerate(VARIABLES.items())), *([v, *(f(x) for x in E['desc'][j])] for j, v in enumerate(DESCRIPTORES)),
                              ['Las más pobladas', *(', '.join(nombre[i] for i in sorted(idx[g == t], key=lambda i: -d['poblacion'][i])[:4]) for t in T)]]),
              '\nPromedios simples entre comunas (en la población, media geométrica).\n\n### Empleo por tipo\n\n', md(['', *nt], [*([tasas[j][0], *(f'{f(a)} ± {f(e)}' for a, e in q)] for j, q in enumerate(E['tasas'])), ['Asalariados formales por cada 100 ocupados residentes, SII y censo', *(f(x, 0) for x in E['formales'])], ['Renta neta mensual por asalariado, UF, SII', *(f(x) for x in E['renta'])]]),
              '\n### Cómo se eligió\n\nLos tipos se forman con cinco dimensiones que resumen ' + pct(100 * varianza.sum()) + ' de la variación de las 22 condiciones. Se compararon 28 soluciones. La de cuatro tipos con covarianza libre ajusta mejor según el BIC, pero es menos estable al remuestrear. Se prefirieron seis, porque además se leen mejor.\n\n',
              md(['Tipos', 'Covarianza', 'BIC', 'Tipo más pequeño', 'Estabilidad al remuestrear', 'Estabilidad sin extremas', 'Comunas dudosas'], [[('**' + str(s['k']) + '**' if s is elegida else s['k']), FORMAS[s['forma']], f(s['bic'], 0), s['menor'], f(s['estable'], 2), f(s['sin_extremas'], 2), int((s['prob'].max(1) < CLASE_DUDOSA).sum())] for s in sol[:12]])]
    with open(MD, 'w', encoding='utf-8', newline='\n') as a: a.write(''.join(texto))

    nulo = lambda v: None if v is None or not np.isfinite(v) else float(v)
    inv = {i: j for j, i in enumerate(idx)}
    def comuna(i):
        c, j = com[i], inv.get(i); o = []
        for k in R:
            b = B.get((k, i)); o.append(motivo[k, i] if b is None else [100 * d['y'][k][i], *(b[q] for q in ('estimada', 'esperada', 'esperada_region', 'nacional', 'regional', 'local')), *b['margen'][:3], int(b['destaca']), int(b['destaca_local'])])
        return {'c': c['codigo_comuna'], 'n': nombre[i], 'r': c['nombre_region'], 'x': [nulo(v) for v in d['x'][i]], 'd': [nulo(v) for v in desc[i]], 'o': o,
                **({} if j is None else {'s': idx[parecidas[j]].tolist(), 't': [int(orden[j, 0]), int(orden[j, 1])], 'p': [prob[j, orden[j, 0]], prob[j, orden[j, 1]]]})}
    sale = {'variables': [[v[0], v[1]] for v in VARIABLES.values()], 'poblacion': list(VARIABLES).index('poblacion'), 'descriptores': DESCRIPTORES, 'grupos': grupos, 'minimo': MIN_POBLACION, 'conglomerados': MIN_CONGLOMERADOS, 'minComunas': MIN_COMUNAS,
            'resultados': [{'n': nom, 'fuente': fuente, 'comunas': int(base[k][0].sum()), 'destacan': destacan[k], 'conf': float(base[k][1]['confiabilidad'].mean()), 'cuanto': {t: cuanto[k, t] for t in ('anteriores', 'anteriores_region', 'region', 'modelo', 'modelo_region')},
                            'solo': [cuanto[k, ('solo', g)] for g in grupos], 'pierde': [cuanto[k, 'modelo_region'] - cuanto[k, ('sin', g)] for g in grupos], 'moran': espacio[k], 'pruebas': [[t, *sensible[k, t]] for t, _ in PRUEBAS], 'relacion': relacion[k]} for k, (nom, fuente, _) in R.items()],
            'comunas': [comuna(i) for i in range(n)], 'elegida': ELEGIDA, 'nombres_tipos': nt, 'formas': FORMAS, 'tasas': [t[0] for t in tasas], 'ramas': list(RAMAS.values()), 'ramasTotal': [100 * v.sum() / total.sum() for v in ramas.values()], 'recta': recta, 'varianza': varianza,
            'ejes': [[[VARIABLES[list(VARIABLES)[i]][0], ejes[i, j]] for i in (-abs(ejes[:, j])).argsort()[:6]] for j in range(DIMENSIONES)], 'soluciones': soluciones}
    with open(JSON, 'w', encoding='utf-8', newline='\n') as a: json.dump(json.loads(json.dumps(sale, default=lambda v: v.tolist(), allow_nan=False), parse_float=lambda v: round(float(v), 7)), a, ensure_ascii=False, separators=(',', ':'), allow_nan=False)
    print('Escritos', CSV, MD, 'y', JSON)

if __name__ == '__main__':
    main()

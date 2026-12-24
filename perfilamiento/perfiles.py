# Perfilamiento: agrupa distritos censales y comunas en perfiles. Resume las variables con componentes principales, compara
# varias técnicas de agrupación con los mismos criterios y recomienda una solución con una regla fijada de antemano.
# Lee la base e importancia.json. Escribe en perfilamiento/local: perfiles.csv y perfiles.html.
import os
os.environ.setdefault('OMP_NUM_THREADS', '1')  # un hilo por proceso: el trabajo se reparte entre procesos
import csv, json, math, warnings
from concurrent.futures import ProcessPoolExecutor

import numpy as np
from scipy.cluster.hierarchy import fcluster, linkage
from scipy.optimize import linear_sum_assignment
from scipy.stats import norm, rankdata
from sklearn.cluster import HDBSCAN, KMeans
from sklearn.linear_model import ElasticNetCV
from sklearn.metrics import adjusted_rand_score, silhouette_score
from sklearn.mixture import GaussianMixture
from sklearn.tree import DecisionTreeRegressor

from construir import LOCAL
from importancia import CAPAS, CLAVES, ESTRUCTURA, FONDO, JSON as IMPORTANCIA, MIN_FUERZA, NIVELES, POS, SOLO_COMUNA, TODAS, abrir, centrar, leer, partes
from resultados import mapa, pagina
from tipologia import CSV as TIPOS_CSV, JSON as TIPOS_JSON

SALIDA = os.path.join(LOCAL, 'perfiles.csv')
GRUPOS, COMPONENTES, REMUESTREOS, SIMULADOS, PROCESOS, INICIOS = range(3, 8), (2, 3, 5), 50, 20, 12, 5
AGRUPAR = {'kmeans': 'K-medias', 'ward': 'Ward', 'mezcla': 'Mezcla gaussiana'}
SIN_ACP = {'ponderado': 'K-medias ponderado por la desocupación', 'arbol': 'Árbol de regresión'}  # estas dos sí usan la desocupación
METODOS = [*((a, q) for q in COMPONENTES for a in AGRUPAR), *((a, 0) for a in SIN_ACP)]
# Regla fijada antes de estimar. Los cortes son propios
MIN_ESTABLE, MAX_MAYOR, MIN_MENOR, EMPATE, FIRME = .75, 40, 5, 2, .8
DEMOGRAFIA = {*(k for k in FONDO if k not in ('rural', 'poblacion')), *(k for k in CLAVES if TODAS[k][1] == CAPAS[1])}
CONJUNTOS = {'todas': 'Todas', 'todas_sin': 'Todas, sin demografía', 'consistentes': 'Consistentes', 'consistentes_sin': 'Consistentes, sin demografía'}
CIFRAS = '0123456789abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ'  # la página guarda con un signo cuántas repeticiones conserva cada lugar su perfil
CONTEXTO = ('pobreza_ingresos', 'pobreza_multidimensional', 'discapacidad')  # no forman los perfiles, solo los describen

def variables(nivel, conjunto, X, consistentes):
    # Columnas de cada conjunto con datos en todos los lugares
    return [j for j in ESTRUCTURA if np.isfinite(X[:, j]).all() and (conjunto.startswith('todas') or CLAVES[j] in consistentes) and not (conjunto.endswith('_sin') and CLAVES[j] in DEMOGRAFIA)]

def componentes(X):
    # Vectores propios de la matriz de correlaciones. El signo se fija para que el primero crezca con lo urbano
    m, s = X.mean(0), X.std(0); s = np.where(s > 0, s, 1); val, vec = np.linalg.eigh(np.cov(((X - m) / s).T)); return m, s, val[::-1], vec[:, ::-1]

def espacio(X, y, w, com, metodo, q):
    # Función que lleva los lugares al espacio donde se agrupan. Todo se estima solo con los datos que recibe
    m, s, _, vec = componentes(X)
    if metodo == 'arbol': return lambda A: A
    if metodo == 'ponderado':
        Z, _ = centrar(np.column_stack([(X - m) / s, y]), w); peso = abs(ElasticNetCV(l1_ratio=.5, cv=partes(com, 5), alphas=20).fit(Z[:, :-1], Z[:, -1]).coef_)
        return lambda A: (A - m) / s * peso
    return lambda A: (A - m) / s @ vec[:, :q]

def agrupar(T, y, w, metodo, inicios=INICIOS):
    # Una función por número de grupos, que asigna uno a cada lugar, también a los que no se usaron. Ward asigna según el centro más cercano
    if metodo == 'ward':
        a = linkage(T, 'ward'); cortes = [fcluster(a, k, 'maxclust') - 1 for k in GRUPOS]
        return [lambda A, c=np.stack([T[g == i].mean(0) for i in range(k)]): ((A[:, None] - c) ** 2).sum(2).argmin(1) for k, g in zip(GRUPOS, cortes)]
    return [separar(T, y, w, metodo, k, inicios) for k in GRUPOS]

def separar(T, y, w, metodo, k, inicios=INICIOS):
    if metodo == 'arbol': m = DecisionTreeRegressor(max_leaf_nodes=k, min_samples_leaf=math.ceil(MIN_MENOR / 100 * len(T)), random_state=1).fit(T, y, w); hojas = np.unique(m.apply(T)); return lambda A: np.searchsorted(hojas, m.apply(A))
    if metodo == 'mezcla': return GaussianMixture(k, covariance_type='full', n_init=2, random_state=1, reg_covar=1e-2).fit(T).predict
    return KMeans(k, n_init=inicios, random_state=1).fit(T).predict

def acierto(y, w, pred): return float(100 * (1 - w @ (y - pred) ** 2 / (w @ (y - np.average(y, weights=w)) ** 2)))

def predecir(y, w, ga, gb):
    # Media de la desocupación de cada grupo en los datos de estimación, asignada a los lugares que quedaron fuera
    todo = np.average(y, weights=w); return np.array([np.average(y[ga == g], weights=w[ga == g]) if (ga == g).any() else todo for g in range(max(ga.max(), gb.max()) + 1)])[gb]

def remuestras(com, n=REMUESTREOS):
    # Comunas completas, con reemplazo
    u, i = np.unique(com, return_inverse=True); filas = [np.flatnonzero(i == c) for c in range(len(u))]; azar = np.random.default_rng(1)
    return [np.concatenate([filas[c] for c in azar.integers(0, len(u), len(u))]) for _ in range(n)]

def simular(X, azar):
    # Datos sin grupos: conservan la distribución de cada variable y sus correlaciones de rango (cópula gaussiana)
    n, p = X.shape; Z = norm.ppf((np.column_stack([rankdata(x) for x in X.T]) - .5) / n)
    S = azar.multivariate_normal(np.zeros(p), np.corrcoef(Z.T), n, method='eigh'); return np.column_stack([np.sort(x)[s.argsort().argsort()] for x, s in zip(X.T, S.T)])

def paralelo(X, n=100):
    # Análisis paralelo: percentil 95 de los valores propios cuando cada variable se desordena por separado
    azar = np.random.default_rng(1); return np.percentile([componentes(np.column_stack([azar.permutation(x) for x in X.T]))[2] for _ in range(n)], 95, axis=0)

def congruencia(X, com):
    # Parecido de cada componente con el original al remuestrear comunas (1 es idéntico): percentil 5 y mediana
    v = componentes(X)[3][:, :5]; return np.percentile([abs((componentes(X[i])[3][:, :5] * v).sum(0)) for i in remuestras(com)], [5, 50], axis=0)

def emparejar(g, b, k):
    # A qué grupo de g equivale cada grupo de b, según los lugares que comparten
    c = np.zeros((k, k)); np.add.at(c, (b, g), 1); f, o = linear_sum_assignment(-c); pasa = np.empty(k, int); pasa[f] = o; return pasa

def con_rasgo(y, w, ga, gb, ta, tb, k):
    # Como predecir, pero suma a los perfiles el tercer componente como un rasgo más
    r, todo = np.sqrt(w), np.average(y, weights=w); return todo + np.column_stack([np.eye(k)[gb], tb]) @ np.linalg.lstsq(np.column_stack([np.eye(k)[ga], ta]) * r[:, None], (y - todo) * r, rcond=None)[0]

def frontera_fija(X, y, w, com, s):
    # Porcentaje de lugares en la frontera si los componentes no se vuelven a estimar en cada remuestra
    T, igual, j = espacio(X, y, w, com, s['metodo'], s['q'])(X), 0, GRUPOS.index(s['k'])
    for i in remuestras(com): b = agrupar(T[i], y[i], w[i], s['metodo'])[j](T); igual = igual + (emparejar(s['g'], b, s['k'])[b] == s['g'])
    return float(100 * (igual / REMUESTREOS < FIRME).mean())

def sin_resumir(n, js, des, s):
    # La misma solución sin resumir las variables: con todos los componentes, las distancias son las de las variables originales. Es una prueba de la recomendada, no una alternativa más.
    # Usa más inicios: con tantas variables, 5 no bastan para que k-medias llegue siempre a su mejor solución, y eso aparentaría inestabilidad. Con 100 da lo mismo
    X = n['X'][:, js]; Z, k, J = (X - X.mean(0)) / X.std(0), s['k'], range(s['k']); b = evaluar((X, n['y'], n['w'], n['comuna'], s['metodo'], len(js), 10 * INICIOS))[GRUPOS.index(k)]
    g = emparejar(s['g'], b['g'], k)[b['g']]; cambia, orilla, ft = g != s['g'], s['firme'] < FIRME, n['fuerza']; des = np.array(des); cruce = np.zeros((k, k), int); np.add.at(cruce, (s['g'], g), 1)
    ver = lambda x, h: {**{q: x[q] for q in ('explica', 'estable', 'bajo', 'dudosos')}, 'recoge': float(100 * (1 - sum(((Z[h == i] - Z[h == i].mean(0)) ** 2).sum() for i in J) / (Z ** 2).sum())), 'tasas': [float(100 * des[h == i].sum() / ft[h == i].sum()) for i in J], 'orilla': [float(100 * (x['firme'][h == i] < FIRME).mean()) for i in J]}
    return {'n': len(js), 'cambian': int(cambia.sum()), 'ft': float(100 * ft[cambia].sum() / ft.sum()), 'yaOrilla': float(100 * orilla[cambia].mean()), 'nucleo': float(100 * cambia[~orilla].mean()), 'cruce': cruce.tolist(), 'con': ver(s, s['g']), 'sin': ver(b, g)}

def evaluar(args):
    # Todas las soluciones de un método para un conjunto de variables: una por número de grupos
    X, y, w, com, metodo, q, *inicios = args; warnings.filterwarnings('ignore')
    def ajustar(i):
        e = espacio(X[i], y[i], w[i], com[i], metodo, q); T = e(X[i]); return T, e(X), agrupar(T, y[i], w[i], metodo, *inicios)
    T, _, base = ajustar(np.arange(len(y))); g = [a(T) for a in base]; pred = np.zeros((len(GRUPOS), len(y))); pred3 = pred.copy()
    for a, b in partes(com, 10):
        Ta, todo, fs = ajustar(a)
        t3 = espacio(X[a], y[a], w[a], com[a], metodo, 3)(X)[:, 2] if q == 2 else None
        for j, h in enumerate(fs):
            ga, gb = h(Ta), h(todo[b]); pred[j, b] = predecir(y[a], w[a], ga, gb)
            if q == 2: pred3[j, b] = con_rasgo(y[a], w[a], ga, gb, t3[a], t3[b], GRUPOS[j])
    rand, votos, filas = [[] for _ in GRUPOS], np.zeros((len(GRUPOS), len(y), max(GRUPOS)), np.uint8), np.arange(len(y))
    for i in remuestras(com):
        _, todo, fs = ajustar(i)
        for j, (k, h) in enumerate(zip(GRUPOS, fs)):
            b = h(todo); rand[j].append(adjusted_rand_score(g[j], b)); votos[j, filas, emparejar(g[j], b, k)[b]] += 1
    igual = np.array([v[filas, h] for v, h in zip(votos, g)]); nulo = [[] for _ in GRUPOS]
    if metodo != 'arbol':
        azar, sil = np.random.default_rng(1), [float(silhouette_score(T, v)) if len(set(v)) > 1 else 0. for v in g]
        for _ in range(SIMULADOS):
            S = simular(X, azar); e = espacio(S if q else X, y, w, com, metodo, q)(S)  # el ponderado conserva los pesos reales
            for j, h in enumerate(agrupar(e, y, w, metodo)): v = h(e); nulo[j].append(silhouette_score(e, v) if len(set(v)) > 1 else 0.)
    return [{'metodo': metodo, 'q': q, 'k': k, 'g': g[j], 'votos': votos[j][:, :k], 'firme': igual[j] / REMUESTREOS, 'moda': float(100 * (votos[j].max(1) / REMUESTREOS < FIRME).mean()), **({'rasgo': acierto(y, w, pred3[j])} if q == 2 else {}), 'explica': acierto(y, w, pred[j]), 'estable': float(np.median(rand[j])), 'bajo': float(np.percentile(rand[j], 25)), 'dudosos': float(100 * (igual[j] / REMUESTREOS < FIRME).mean()),
             'mayor': float(100 * np.bincount(g[j], minlength=k).max() / len(y)), 'menor': float(100 * np.bincount(g[j], minlength=k).min() / len(y)),
             **({} if metodo == 'arbol' else {'sil': sil[j], 'nulo': float(np.mean(nulo[j])), 'supera': bool(sil[j] > max(nulo[j]))})} for j, k in enumerate(GRUPOS)]

def cumple(s): return s['estable'] >= MIN_ESTABLE and s['mayor'] <= MAX_MAYOR and s['menor'] >= MIN_MENOR

def recomendar(sol):
    # Entre las que cumplen, la que más acierta. Si la diferencia es menor que EMPATE, primero las que no usan la desocupación y luego las de menos perfiles
    ok = [s for s in sol if cumple(s)]
    if not ok: return None
    tope = max(s['explica'] for s in ok); return min((s for s in ok if tope - s['explica'] < EMPATE), key=lambda s: (s['metodo'] in SIN_ACP, s['k'], -s['explica']))

def numerar(s, urbano):
    # Los perfiles se numeran del más rural al más urbano, según el primer componente
    o = np.argsort([urbano[s['g'] == i].mean() if (s['g'] == i).any() else np.inf for i in range(s['k'])]); s['g'] = np.argsort(o)[s['g']]; s['votos'] = s['votos'][:, o]
    otro = s['votos'].copy(); otro[np.arange(len(otro)), s['g']] = 0; s['segundo'], s['veces'] = otro.argmax(1), otro.max(1)  # el perfil con que más se confunde cada lugar

def original(filas, nivel, comunas):
    # Valores sin transformar. Lo que solo existe por comuna se toma de ella
    def valor(c, k):
        c = comunas[c['codigo_comuna']] if nivel == 'distrito' and (k in SOLO_COMUNA or k == 'poblacion') else c; v = TODAS[k][2](c); return None if v is None or not np.isfinite(v) else float(f'{v:.4g}')
    return [[valor(c, k) for c in filas] for k in (*(CLAVES[j] for j in ESTRUCTURA), *CONTEXTO)]

def encuesta(db):
    # Desocupados y fuerza de trabajo de cada comuna en la ENE, por año. Usa en todos los años los trimestres que tiene el último
    ult = db.execute('SELECT MAX(trimestre) FROM ene_comunal').fetchone()[0]; r = {}
    for a, c, x, n in db.execute("SELECT substr(trimestre, 1, 4), codigo_comuna, SUM(desocupados), SUM(ocupados + desocupados) FROM ene_comunal WHERE substr(trimestre, 6) IN (SELECT substr(trimestre, 6) FROM ene_comunal WHERE substr(trimestre, 1, 4) = ?) GROUP BY 1, 2 ORDER BY 1, 2", (ult[:4],)): r.setdefault(a, {})[c] = x, n
    return r

def tasas(P, x, n):
    # Desocupación de cada perfil si la de cada comuna es el promedio de sus perfiles según su peso. Margen de 95% con la comuna como unidad (HC3)
    ok = n > 0; A, w = P[ok], n[ok]; y = 100 * x[ok] / w; M = np.linalg.pinv(A.T @ (A * w[:, None])); K = A @ M; b = K.T @ (w * y); e = w * (y - A @ b) / (1 - w * (K * A).sum(1)).clip(.05)
    return [[round(float(v), 1) if s else None for v, s in zip(q, A.sum(0) > 0)] for q in (b, 1.96 * np.sqrt(((K * e[:, None]) ** 2).sum(0)))]

def en_el_tiempo(s, n, des, ene):
    # La misma cuenta con el censo y con cada año de la encuesta. La ENE no identifica distritos: se usa qué parte de cada comuna vive en cada perfil
    cs, i = np.unique(n['comuna'], return_inverse=True); P = np.zeros((len(cs), s['k'])); np.add.at(P, (i, s['g']), n['fuerza']); ft = P.sum(1); P /= ft[:, None]
    return [tasas(P, np.bincount(i, des), ft), *(tasas(P, *np.array([a.get(c, (0, 0)) for c in cs], float).T) for a in ene.values())]

def referencia(n):
    # Los seis tipos actuales de comuna, medidos con el mismo criterio
    with open(TIPOS_CSV, encoding='utf-8') as a: tipo = {r['codigo_comuna']: r['tipo'] for r in csv.DictReader(a)}
    with open(TIPOS_JSON, encoding='utf-8') as a: t = json.load(a)
    g = np.unique([tipo[c] for c in n['comuna']], return_inverse=True)[1]; pred = np.zeros(len(g))
    for a, b in partes(n['comuna'], 10): pred[b] = predecir(n['y'][a], n['w'][a], g[a], g[b])
    c = np.bincount(g); s = next(s for s in t['soluciones'] if [s['k'], s['forma']] == t['elegida'])
    return {'k': len(c), 'explica': acierto(n['y'], n['w'], pred), 'estable': s['estable'], 'mayor': 100 * c.max() / len(g), 'menor': 100 * c.min() / len(g)}

def estimar(d, consistentes, pool):
    sale, tareas = {}, []
    for u in NIVELES:
        for c in CONJUNTOS:
            n = d[u]; js = variables(u, c, n['X'], consistentes); X = n['X'][:, js]; m, s, val, vec = componentes(X); eje = np.array([-1. if CLAVES[j] == 'rural' else 0. for j in js]); vec = vec * np.where(vec[abs(vec).argmax(0), range(len(js))] < 0, -1, 1)
            if vec[:, 0] @ eje < 0: vec[:, 0] *= -1
            T = (X - m) / s @ vec
            sale[u, c] = {'js': js, 'T': T, 'varianza': val / val.sum(), 'azar': pool.submit(paralelo, X), 'firmeza': pool.submit(congruencia, X, n['comuna']), 'propios': val, 'cargas': vec * np.sqrt(val), 'densidad': [HDBSCAN(min_cluster_size=max(10, len(X) // 50)).fit(T[:, :q]).labels_ for q in COMPONENTES], 'sol': []}
            tareas += [((u, c), (X, n['y'], n['w'], n['comuna'], a, q)) for a, q in METODOS]
    tareas = [(q, pool.submit(evaluar, t)) for q, t in sorted(tareas, key=lambda t: (-len(t[1][0]), t[1][4] != 'mezcla'))]  # primero las más lentas
    for i, (q, t) in enumerate(tareas, 1):
        for s in t.result(): numerar(s, sale[q[0], 'todas']['T'][:, 0]); sale[q]['sol'].append({'nivel': q[0], 'conjunto': q[1], **s})
        print(f'\r{i} de {len(tareas)} combinaciones de datos y método', end='', flush=True)
    print(); return {q: {**v, 'azar': v['azar'].result(), 'firmeza': v['firmeza'].result()} for q, v in sale.items()}

def calcular():
    # Estima todo, escribe el archivo de la solución recomendada y devuelve los datos de la página
    with open(IMPORTANCIA, encoding='utf-8') as a: consistentes = {v['id'] for v in json.load(a)['variables'] if v['etiqueta'] == 'consistente'}
    with abrir() as db: d = leer(db); ene = encuesta(db)
    with ProcessPoolExecutor(PROCESOS) as pool: r = estimar(d, consistentes, pool)
    sol = [s for v in r.values() for s in v['sol']]; mejor = {u: recomendar([s for s in sol if s['nivel'] == u]) for u in NIVELES}; elegida = recomendar(sol)
    comunas = {c['codigo_comuna']: dict(c) for c in d['filas']['comuna']}
    base = elegida or max(sol, key=lambda s: s['estable']); filas = d['filas'][base['nivel']]; v = r[base['nivel'], base['conjunto']]; n = d[base['nivel']]
    fija = frontera_fija(n['X'][:, v['js']], n['y'], n['w'], n['comuna'], base) if base['q'] else None; sin = sin_resumir(n, v['js'], [c['desocupados'] for c in filas], base) if base['q'] else None; tres = {(s['nivel'], s['conjunto'], s['metodo'], s['k']): s['g'] for s in sol if s['q'] == 3}
    for s in sol:
        s['t'] = en_el_tiempo(s, d[s['nivel']], [c['desocupados'] for c in d['filas'][s['nivel']]], ene)
        if s['q'] == 2: s['par'] = emparejar(tres[s['nivel'], s['conjunto'], s['metodo'], s['k']], s['g'], s['k']).tolist()  # a qué perfil equivale cada uno al usar tres componentes
    with open(SALIDA, 'w', encoding='utf-8', newline='') as a:
        w = csv.writer(a); w.writerow(('codigo_comuna', 'nombre_comuna', 'id_distrito', 'fuerza_de_trabajo', 'desocupados', 'perfil', 'veces_que_lo_conserva', 'situacion', 'segundo_perfil', 'veces_en_el_segundo', 'componente_3'))
        w.writerows((c['codigo_comuna'], comunas[c['codigo_comuna']]['nombre_comuna'], c.get('id_distrito', ''), c['ocupados'] + c['desocupados'], c['desocupados'], g + 1, round(f, 2), *(('nucleo', '', '') if f >= FIRME else ('frontera', o + 1, round(q / REMUESTREOS, 2))), round(t, 2)) for c, g, f, o, q, t in zip(filas, base['g'], base['firme'], base['segundo'], base['veces'], v['T'][:, 2]))
    clave = lambda s: None if s is None else [s['nivel'], s['conjunto'], s['metodo'], s['q'], s['k']]; red = lambda v, n=3: np.round(v, n).tolist()
    print('Escrito', SALIDA); print('Recomendada:', clave(elegida), {q: elegida[q] for q in ('explica', 'estable', 'dudosos', 'mayor', 'menor', 'sil', 'nulo', 'supera') if q in elegida} if elegida else 'ninguna cumple la regla')
    return {'comunas': [[c, v['nombre_comuna'], v['nombre_region']] for c, v in comunas.items()], 'vars': [[TODAS[k][0], k in DEMOGRAFIA, k == 'poblacion'] for k in (*(CLAVES[j] for j in ESTRUCTURA), *CONTEXTO)], 'nEstructura': len(ESTRUCTURA),
             'conjuntos': CONJUNTOS, 'agrupar': AGRUPAR, 'sinAcp': SIN_ACP, 'q': COMPONENTES, 'k': list(GRUPOS), 'regla': {'estable': MIN_ESTABLE, 'mayor': MAX_MAYOR, 'menor': MIN_MENOR, 'empate': EMPATE, 'firme': FIRME}, 'fija': fija, 'sin': sin, 'anios': list(ene), 'remuestreos': REMUESTREOS, 'simulados': SIMULADOS, 'minimo': MIN_FUERZA,
             'recomendada': clave(elegida), 'mejor': {u: clave(s) for u, s in mejor.items()}, 'cumplen': sum(map(cumple, sol)), 'referencia': referencia(d['comuna']),
             'unidades': {u: {'comuna': [list(comunas).index(c['codigo_comuna']) for c in d['filas'][u]], 'id': [c.get('id_distrito', '') for c in d['filas'][u]], 'ft': [c['ocupados'] + c['desocupados'] for c in d['filas'][u]], 'des': [c['desocupados'] for c in d['filas'][u]],
                              'v': original(d['filas'][u], u, comunas), 'z': [red(x, 2) if np.isfinite(x := d[u]['X'][:, j]).all() else None for j in ESTRUCTURA]} for u in NIVELES},
             'acp': {f'{u}|{c}': {'js': [ESTRUCTURA.index(j) for j in v['js']], 'xy': red(v['T'][:, :3].T, 2), 'firmeza': red(v['firmeza'], 2), 'varianza': red(v['varianza'][:8]), 'propios': red(v['propios'][:8], 2), 'azar': red(v['azar'][:8], 2), 'sobre': int((v['propios'] > v['azar']).cumprod().sum()), 'cargas': red(v['cargas'][:, :5], 2),
                                  'densidad': [[int(h.max() + 1), float(100 * (h < 0).mean())] for h in v['densidad']]} for (u, c), v in r.items()},
             # Cada solución guarda un signo por lugar con su perfil (g) y otro con las veces que lo conserva (f). Los de frontera suman dos (s): el otro perfil y cuántas veces quedan en él
             'sol': {'|'.join(map(str, clave(s))): {**{q: s[q] if isinstance(s[q], bool) else round(s[q], 4) for q in ('explica', 'rasgo', 'estable', 'dudosos', 'moda', 'mayor', 'menor', 'sil', 'nulo', 'supera') if q in s}, **({'par': s['par']} if 'par' in s else {}), 't': s['t'], 'cumple': bool(cumple(s)), 'g': ''.join(map(str, s['g'])), 'f': ''.join(CIFRAS[round(f * REMUESTREOS)] for f in s['firme']), 's': ''.join(f'{o}{CIFRAS[q]}' for f, o, q in zip(s['firme'], s['segundo'], s['veces']) if f < FIRME)} for s in sol}}

CUERPO = r'''<style>
:root{--g1:#3233e6;--g2:#da7565;--g3:#5fd32b;--g4:#c156fd;--g5:#60beff;--g6:#506309;--g7:#920468}
@media (prefers-color-scheme:dark){:root{--g1:#225eb1;--g2:#f86920;--g3:#29b589;--g4:#af89cc;--g5:#a32866;--g6:#726601;--g7:#a20ffe}}
.perfiles{display:grid;grid-template-columns:repeat(auto-fill,minmax(min(100%,300px),1fr));gap:22px 26px;margin:12px 0}.perfiles>div{border-top:4px solid var(--c);padding-top:8px}.perfiles h4{font-size:16px;margin:0}.perfiles ul{margin:6px 0;padding-left:18px;font-size:14px}
.barra .et{white-space:nowrap}.barra label.sel{font-size:13px;color:var(--tinta2)}.barra button{font:inherit;font-size:14px;padding:5px 11px;border:1px solid var(--eje);border-radius:6px;background:var(--sup);color:var(--tinta);cursor:pointer}
.barra fieldset i.m{display:inline-block;width:10px;height:10px;border-radius:50%;margin-right:6px}
#gLugares svg,#gTodas svg{cursor:pointer;min-width:560px}.clave i.hueco{background:none;border:2px solid var(--tinta2)}.num{font-weight:700}
#tTabla thead th,#tCargas thead th,#tComuna thead th,#tFrontera thead th,#tProbado thead th,#tTres thead th,#tSin thead th{white-space:normal;max-width:110px;vertical-align:bottom;line-height:1.25}
.respuestas{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,300px),1fr));gap:10px 30px;margin:0 0 8px}.respuestas h3{margin:8px 0 4px}.respuestas p{margin:0;font-size:15px}
.estado{font-size:14px;margin:0;flex-basis:100%}
</style>
<header><div>
<h1>Perfiles de territorios</h1>
<p>Agrupa los distritos censales y las comunas según las condiciones de sus residentes, y compara varias formas de hacerlo. Usa el censo 2024 y comprueba la desocupación con la Encuesta Nacional de Empleo (ENE). Los márgenes de error son de 95%.</p>
</div></header>
<main>
<section><h2>Resultado principal</h2>
<p id="pPrincipal"></p>
<dl class="cifras" id="cifras"></dl>
<div class="respuestas"><div><h3>¿Qué hacer con los casos de frontera?</h3><p id="rFrontera"></p></div>
<div><h3>¿Qué cambia con un tercer componente?</h3><p id="rTres"></p></div>
<div><h3>¿Cuánto tiempo cubre el análisis?</h3><p id="rTiempo"></p></div></div>
<h3>Cómo leer estas cifras</h3>
<ul class="lee"><li>Los perfiles describen <b>lugares, no personas</b>. Son asociaciones, no efectos.</li>
<li><b>Explica</b>: parte de las diferencias de desocupación que los perfiles aciertan en comunas que no se usaron para formarlos.</li>
<li><b>Estabilidad</b>: parecido entre los perfiles al volver a formarlos con otras muestras de comunas. 1 es idéntico y 0, azar.</li>
<li><b>Núcleo y frontera</b>: un lugar es del núcleo si conserva su perfil en 80% o más de esas repeticiones. Si no, está en la frontera entre dos perfiles.</li>
<li id="lContinuo"></li></ul></section>
</main>
<div class="barra"><div>
<fieldset id="rUnidad" aria-label="Unidad"></fieldset>
<label class="sel">Variables <select id="sConjunto"></select></label>
<label class="sel">Método <select id="sMetodo"></select></label>
<fieldset id="rComp" aria-label="Componentes principales"></fieldset>
<fieldset id="rK" aria-label="Número de perfiles"></fieldset>
<fieldset id="rFoco" aria-label="Perfil que se destaca"></fieldset>
<button id="volver" type="button">Volver a la recomendada</button>
<p class="estado" id="estado" aria-live="polite"></p>
</div></div>
<main>
<section><h2>Los lugares en los dos primeros componentes</h2>
<p id="pLugares"></p>
<div class="clave" id="cLugares"></div>
<div class="rueda" id="gLugares" style="max-width:860px" tabindex="0" role="region" aria-label="Gráfico de lugares"></div></section>
<section><h2>Qué distingue a cada perfil</h2>
<p>Los perfiles están numerados del más rural al más urbano y aún no tienen nombre. Cada ficha muestra los rasgos que más se alejan del promedio, sin repetir los que dicen casi lo mismo.</p>
<div class="perfiles" id="fichas"></div>
<h3>Desocupación de cada perfil</h3><p class="nota" id="nTasas"></p><div class="rueda fija" id="gTasas" tabindex="0" role="region" aria-label="Desocupación por perfil"></div>
<h3>Perfil completo</h3><p class="nota">Promedio simple entre lugares y, en la población, media geométrica. El color compara con el promedio de todos, en desviaciones estándar. El signo ‡ indica que la variable no se usó para formar estos perfiles.</p>
<div class="controles"><fieldset id="rVars" aria-label="Variables de la tabla"></fieldset></div>
<div class="rueda alta" id="tPerfil" tabindex="0" role="region" aria-label="Perfil completo"></div></section>
<section><h2>Los casos de frontera</h2><p id="pFrontera"></p>
<div class="rueda" id="tFrontera" tabindex="0" role="region" aria-label="Lugares de frontera por par de perfiles"></div><p class="nota" id="nFrontera" style="margin-top:8px"></p>
<h3>Qué se probó para reducirlos</h3><p class="nota">Estas cifras son de la solución recomendada y de sus variantes, aunque arriba se elija otra.</p><div class="rueda" id="tProbado" tabindex="0" role="region" aria-label="Opciones para reducir la frontera"></div></section>
<section><h2>Qué cambia con un tercer componente</h2><p id="pTres"></p><p id="pTresFirme"></p>
<h3>Usarlo para formar los perfiles o como un rasgo aparte</h3><div class="rueda" id="tTres" tabindex="0" role="region" aria-label="Comparación con dos y tres componentes"></div><p class="nota" id="nRasgo" style="margin-top:8px"></p>
<h3>Qué lugares cambian de perfil</h3><p class="nota" id="pCambio"></p><div class="rueda" id="tCambio" tabindex="0" role="region" aria-label="Perfiles con dos y con tres componentes"></div>
<h3>Desocupación en cada extremo del tercer componente</h3><p class="nota" id="nTres"></p><div class="rueda fija" id="gTres" tabindex="0" role="region" aria-label="Desocupación según el tercer componente"></div></section>
<section id="sSin"><h2>Qué cambia si no se resumen las variables</h2><p id="pSin"></p><p id="pSinFirme"></p>
<div class="rueda" id="tSin" tabindex="0" role="region" aria-label="Comparación con y sin resumir las variables"></div>
<h3>Qué lugares cambian de perfil al usar todas las variables</h3><div class="rueda" id="tSinCambio" tabindex="0" role="region" aria-label="Perfiles con componentes y con todas las variables"></div>
<p class="nota" style="margin-top:8px">El fondo gris marca los perfiles equivalentes. Estas cifras son de la solución recomendada, aunque arriba se elija otra. Es una prueba de esa solución y no entra en la comparación de alternativas. Con todas las variables, k-medias parte de 50 puntos distintos en vez de 5, porque con menos no siempre llega a su mejor solución.</p></section>
<section><h2>Cuánto tiempo cubre el análisis</h2>
<p>Los perfiles usan una sola medición, el censo 2024. No juntan años, pero tampoco muestran si el patrón se mantiene. Por eso la desocupación de cada perfil se comparó con la ENE, año por año.</p>
<div class="rueda"><table><thead><tr><th class="izq">Fuente</th><th class="izq">Período</th><th class="izq">Para qué se usa aquí</th></tr></thead><tbody>
<tr><th scope="row">Censo</th><td class="izq">2024, una medición</td><td class="izq largo">Todas las variables de los distritos y la desocupación</td></tr>
<tr><th scope="row">Mineduc</th><td class="izq">2024</td><td class="izq largo">Asistencia y retiro escolar, solo en alternativas por comuna</td></tr>
<tr><th scope="row">SII</th><td class="izq">2025</td><td class="izq largo">Empresas por habitante y su tamaño, solo en alternativas por comuna</td></tr>
<tr><th scope="row">Pobreza comunal</th><td class="izq">2022</td><td class="izq largo">Describe los perfiles, no los forma</td></tr>
<tr><th scope="row">ENE</th><td class="izq" id="cAnios"></td><td class="izq largo">Comprueba si la desocupación de cada perfil se mantiene</td></tr></tbody></table></div>
<p class="nota" style="margin-top:8px">El modelo de personas desocupadas, que está en otra página, sí junta siete trimestres, de enero de 2025 a septiembre de 2026. Al estimar cada año por separado, entre 88% y 99% de los casos queda en la misma clase.</p>
<h3>Desocupación de cada perfil según la encuesta</h3><p id="pAnios"></p><div class="medidas" id="gAnios"></div>
<div class="rueda" id="tAnios" tabindex="0" role="region" aria-label="Desocupación por perfil y año"></div>
<p class="nota" style="margin-top:8px" id="nAnios"></p></section>
<section><h2>Dónde está cada perfil</h2><p id="pMapa"></p><div class="clave" id="cMapa"></div>
<div class="territorio"><div class="pais" id="mPais"></div><div class="junto"><div class="santiago"><h3>Santiago</h3><div id="mSantiago"></div></div>
<h3>Ver una comuna</h3><div class="controles"><label>Comuna <input type="search" id="elige" list="lComunas" autocomplete="off"></label><datalist id="lComunas"></datalist></div>
<p class="nota">También se puede elegir en el mapa.</p><div id="ficha" aria-live="polite"></div></div></div>
<p class="nota">El proyecto no tiene los límites de los distritos, por lo que el mapa es por comuna. Isla de Pascua y Juan Fernández están acercadas y ampliadas. Los límites son referenciales y no tienen validez legal.</p></section>
<section><h2>Qué resume cada componente</h2><p id="pAcp"></p>
<div class="medidas" id="gAcp"></div>
<h3>Peso de cada variable</h3><p class="nota">Correlación de cada variable con cada componente, de -1 a 1. Están ordenadas por su peso en los dos primeros.</p><div class="rueda alta" id="tCargas" tabindex="0" role="region" aria-label="Peso de cada variable"></div></section>
<section><h2>Comparación de todas las alternativas</h2><p id="pRegla"></p>
<div class="clave" id="cTodas"></div><div class="rueda" id="gTodas" style="max-width:860px" tabindex="0" role="region" aria-label="Gráfico de alternativas"></div>
<div class="rueda alta" id="tTabla" tabindex="0" role="region" aria-label="Todas las alternativas" style="margin-top:14px"></div>
<p class="nota" style="margin-top:8px">La silueta mide cuán separados están los perfiles, de -1 a 1. Entre paréntesis está la de datos simulados con las mismas distribuciones y correlaciones, pero sin grupos. El asterisco indica que supera a todas las simulaciones. No sirve para comparar métodos que agrupan en espacios distintos.</p></section>
<section><h2>Límites</h2><ul class="lee">
<li>Los perfiles son cortes útiles de un continuo. Dos lugares vecinos en el gráfico pueden quedar en perfiles distintos y parecerse mucho. Reconocer la frontera lo hace visible, pero no lo elimina. El corte de 80% es propio.</li>
<li>La comprobación con la ENE supone que cada perfil tiene la misma desocupación en todas las comunas y que sus distritos se repartían en todos los años como en 2024. No permite saber si un distrito cambió de perfil. Para eso habría que sumar el censo 2017 y revisar si sus variables son comparables.</li>
<li>Las variables consistentes se eligieron con este mismo censo por su relación con la desocupación. Los resultados que las usan son algo optimistas.</li>
<li>El k-medias ponderado y el árbol usan la desocupación para formar los grupos. En ellos, la diferencia de desocupación entre perfiles no es un hallazgo y solo cuenta lo que explican en otras comunas.</li>
<li>Se compararon muchas alternativas con los mismos datos, por lo que las cifras de la mejor también son algo optimistas. Diferencias de uno o dos puntos no permiten preferir una.</li>
<li id="lMinimo"></li>
<li>La pobreza y la discapacidad no se usan para formar perfiles. La pobreza solo existe por comuna.</li>
<li>El INE oculta la cifra de inmigrantes y de pueblos originarios en cerca de una de cada cuatro manzanas.</li></ul></section>
</main>'''

GUION = r'''
const M=D.mapa, C=D.comunas, iC=Object.fromEntries(C.map((c,i)=>[c[0],i])), NU={distrito:['distrito','distritos'],comuna:['comuna','comunas']}, col=g=>`var(--g${g+1})`, pc=(x,d=0)=>f(x,d)+'%', RECO=D.recomendada||Object.entries(D.sol).sort((a,b)=>b[1].estable-a[1].estable)[0][0].split('|');
let [u,s,m,q,k]=RECO.map((x,i)=>i>2?+x:x), foco=0, sel=C.findIndex(c=>c[1]=='Curanilahue'), qUlt=q||2, demo=0; // demo: la tabla del perfil completo muestra solo las variables sociodemográficas
const id=(a=[u,s,m,q,k])=>a.join('|'), S=()=>D.sol[id()], P=()=>D.acp[u+'|'+s], N=()=>D.unidades[u], region=c=>c[2].replace(/^Región (del |de )?/,''), metodo=(a,b)=>D.agrupar[a]?`${D.agrupar[a]}, ${b} componentes`:D.sinAcp[a], esReco=()=>id()==RECO.join('|');
const nv=v=>D.vars[v][0].replace(/, (%|años)/,''), val=(v,x)=>x==null?'–':D.vars[v][2]?f(x):f(x,Math.abs(x)<10||D.vars[v][0].includes('años')?1:0)+(D.vars[v][0].includes('%')?'%':D.vars[v][0].includes('años')?' años':''), media=a=>suma(a)/a.length;
const CIF='0123456789abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ', veces=x=>CIF.indexOf(x)/D.remuestreos, y1=(a,s=', ')=>a.length<2?a.join(''):a.slice(0,-1).join(s)+' y '+a.at(-1);
let R; // resumen de la solución elegida
const memo={};
function base(v){ // media y desviación de cada variable, por unidad
  return memo[u+v]??=(()=>{const z=N().z[v]??N().v[v], a=z.filter(x=>x!=null), m0=media(a);return {z,m:m0,de:Math.sqrt(media(a.map(x=>(x-m0)**2)))||1}})()}
const prom=(v,I)=>{const a=I.map(i=>N().v[v][i]).filter(x=>x!=null);return !a.length?null:D.vars[v][2]?Math.exp(media(a.map(Math.log))):media(a)};
function corr(a,b){const x=base(a),y=base(b);let t=0,n=0;x.z.forEach((h,i)=>{if(h!=null&&y.z[i]!=null){t+=(h-x.m)*(y.z[i]-y.m);n++}});return t/n/x.de/y.de}
function tasa(I){ // desocupación de un conjunto de lugares, con la comuna como unidad
  const n=N(), ft=suma(I.map(i=>n.ft[i])), des=suma(I.map(i=>n.des[i])), t=des/ft, c={};
  I.forEach(i=>{const x=c[n.comuna[i]]??=[0,0];x[0]+=n.des[i];x[1]+=n.ft[i]}); const L=Object.values(c), e=L.length>1?196*Math.sqrt(L.length/(L.length-1)*suma(L.map(x=>(x[0]-t*x[1])**2)))/ft:null;
  return {I,ft,des,t:100*t,e,c}}
const conMargen=x=>!x.I.length?'–':pc(x.t,1)+(x.e==null?'':` <span class="nota">± ${f(x.e,1)}</span>`);
function resumir(){
  const g=[...S().g].map(Number), n=N(), todos=g.map((_,i)=>i);
  const G=[...Array(k).keys()].map(j=>{const I=todos.filter(i=>g[i]==j);
    const dif=D.vars.map((_,v)=>{const b=base(v), a=I.map(i=>b.z[i]).filter(x=>x!=null);return a.length?(media(a)-b.m)/b.de:null});
    return {...tasa(I),dif,prom:D.vars.map((_,v)=>prom(v,I))}});
  const firme=[...S().f].map(veces), otro={}; let q=0; firme.forEach((x,i)=>{if(x<D.regla.firme){otro[i]=[+S().s[q],veces(S().s[q+1])];q+=2}}); // otro: los lugares de frontera, con su segundo perfil
  R={g,firme,otro,G,total:D.vars.map((_,v)=>prom(v,todos)),ft:suma(n.ft),des:suma(n.des)};
}
const rasgos=j=>{const o=[...Array(D.nEstructura).keys()].filter(v=>R.G[j].dif[v]!=null).sort((a,b)=>Math.abs(R.G[j].dif[b])-Math.abs(R.G[j].dif[a])), r=[];for(const v of o){if(r.length==5)break;if(r.every(w=>Math.abs(corr(v,w))<.65))r.push(v)}return r};
const situacion=i=>R.otro[i]?`En la frontera: perfil ${R.g[i]+1} en ${pc(100*R.firme[i])} de las repeticiones y ${R.otro[i][0]+1} en ${pc(100*R.otro[i][1])}`:`Núcleo del perfil ${R.g[i]+1}`;
function principal(){
  const x=D.sol[RECO.join('|')], [a,b,c,d,e]=RECO, ref=D.referencia, mc=D.mejor.comuna;
  $('pPrincipal').textContent=(D.recomendada?`De las ${f(Object.keys(D.sol).length)} alternativas, ${f(D.cumplen)} cumplen los requisitos de estabilidad y tamaño. La recomendada forma ${e} perfiles de ${NU[a][1]} con ${metodo(c,d)[0].toLowerCase()+metodo(c,d).slice(1)}, y usa este conjunto de variables: ${D.conjuntos[b].toLowerCase()}. ${D.sinAcp[c]?'Usa la desocupación para formar los grupos.':'No usa la desocupación para formar los grupos.'}`:'Ninguna alternativa cumple los requisitos de estabilidad y tamaño. Se muestra la más estable.')
    +` Por comuna, los ${ref.k} tipos actuales explican ${pc(ref.explica)}, con una estabilidad de ${f(ref.estable,2)}. ${mc?`La mejor alternativa por comuna que cumple los requisitos explica ${pc(D.sol[mc.join('|')].explica)}.`:'Ninguna alternativa por comuna cumple los requisitos.'}`;
  $('cifras').innerHTML=[['Diferencias de desocupación que explica',pc(x.explica)],['Estabilidad',f(x.estable,2)],['Lugares en la frontera',pc(x.dudosos)],['Perfil más grande',pc(x.mayor)]].map(([t,v])=>`<div><dt>${t}</dt><dd>${v}</dd></div>`).join('');
  const F=Object.keys(R.otro).map(Number), y=D.sol[[a,b,c,3,e].join('|')], T=x.t, o=[...T[0][0].keys()].sort((i,j)=>T[0][0][j]-T[0][0][i]), sube=o[0], baja=o.at(-1), gana=T.slice(1).filter(t=>t[0][sube]>t[0][baja]).length;
  $('rFrontera').textContent=`Conviene informarlos como tales. Son ${pc(x.dudosos)} de los lugares y ${pc(100*tasa(F).ft/R.ft)} de la fuerza de trabajo, y casi siempre alternan entre los mismos dos perfiles. Ninguna de las opciones probadas los elimina, porque resultan de cortar un continuo.`;
  if(y&&x.par){const g3=[...y.g], ig=100*media(R.g.map((v,i)=>+(x.par[v]==g3[i])));$('rTres').textContent=`Poco en los perfiles: ${pc(ig)} de los lugares queda en el mismo. Agrega un rasgo que sirve por separado. Sumado a los perfiles, lo que explican pasa de ${pc(x.explica)} a ${pc(x.rasgo)}. ${b=='todas_sin'&&D.sol[[a,'todas',c,d,e].join('|')].rasgo-D.sol[[a,'todas',c,d,e].join('|')].explica<1?'Esa ganancia no aparece cuando se incluye la demografía. ':''}Si se usa para formarlos, queda en ${pc(y.explica)} y la frontera pasa a ${pc(y.dudosos)}.`}
  $('rTiempo').textContent=`Una sola medición, el censo 2024, así que no se juntan años. La encuesta confirma solo una parte del orden: el perfil ${sube+1} tiene más desocupación que el ${baja+1} en ${gana} de ${D.anios.length} años, pero otros cambian de lugar.`;
  $('cAnios').textContent=`${D.anios[0]} a ${D.anios.at(-1)}, enero a septiembre`;
  const V=(t,z)=>z==null?'':`<tr><th scope="row">${t}</th><td>${pc(z.dudosos??z)}</td><td>${z.explica==null?'–':pc(z.explica)}</td></tr>`, otra=(q2,k2)=>D.sol[[a,b,c,q2,k2].join('|')];
  $('tProbado').innerHTML='<table><thead><tr><th scope="col" class="izq">Opción</th><th scope="col">Lugares en la frontera</th><th scope="col">Desocupación que explica</th></tr></thead><tbody>'+V('Solución recomendada',x)+V('Asignar a cada lugar el perfil que más se repite',x.moda)+V('No volver a estimar los componentes en cada repetición',D.fija)+V(`Formar ${e-1} perfiles`,otra(d,e-1))+D.q.filter(z=>d&&z!=d).map(z=>V(`Usar ${z} componentes`,otra(z,e))).join('')+'</tbody></table>';
  const w=D.sin; $('sSin').hidden=!w; if(w){const J=[...Array(e).keys()], A=w.con, B=w.sin, t=x.g.length, nom=`Con ${d} componentes`, tod=`Con las ${w.n} variables`, peor=B.orilla.indexOf(Math.max(...B.orilla)), mov=Math.max(...J.map(j=>Math.abs(A.tasas[j]-B.tasas[j])));
    $('pSin').textContent=`Los perfiles recomendados se forman con ${d} componentes, que conservan ${pc(100*suma(D.acp[a+'|'+b].varianza.slice(0,d)))} de la variación. Para saber cuánto depende el resultado de ese resumen, los lugares se agruparon otra vez con las ${w.n} variables. Cambian de perfil ${f(w.cambian)} de ${f(t)} (${pc(100*w.cambian/t,1)}), con ${pc(w.ft,1)} de la fuerza de trabajo. De ellos, ${pc(w.yaOrilla)} ya estaba en la frontera. Entre los lugares del núcleo cambia ${pc(w.nucleo,1)}. La desocupación de cada perfil varía ${f(mov,1)} puntos o menos.`;
    $('pSinFirme').textContent=`${B.dudosos>A.dudosos?'Sin el resumen, los perfiles se repiten menos':'Sin el resumen, los perfiles se repiten igual o más'}. Los lugares en la frontera pasan de ${pc(A.dudosos)} a ${pc(B.dudosos)}, y en el perfil ${peor+1} llegan a ${pc(B.orilla[peor])}. ${Math.max(A.recoge,B.recoge)<50?'Con o sin resumen, más de la mitad de la variación entre lugares queda dentro de los perfiles, de modo que ninguno describe por completo a un lugar.':''}`;
    $('tSin').innerHTML='<table><thead><tr>'+['Cómo se agrupa','Explica','Estabilidad','Estabilidad en la peor cuarta parte de las repeticiones','En la frontera','Variación de las variables que recogen los perfiles'].map((z,j)=>`<th scope="col"${j?'':' class="izq"'}>${z}</th>`).join('')+'</tr></thead><tbody>'+[[nom,A],[tod,B]].map(([z,v])=>`<tr><th scope="row">${z}</th><td>${pc(v.explica)}</td><td>${f(v.estable,2)}</td><td>${f(v.bajo,2)} o menos</td><td>${pc(v.dudosos)}</td><td>${pc(v.recoge)}</td></tr>`).join('')+'</tbody></table>';
    $('tSinCambio').innerHTML=`<table><thead><tr><th scope="col" class="izq">${nom}</th>${J.map(j=>`<th scope="col">Con todas: ${j+1}</th>`).join('')}<th scope="col">Total</th></tr></thead><tbody>${J.map(i=>`<tr><th scope="row">Perfil ${i+1}</th>${J.map(j=>`<td${i==j?' style="background:var(--sombra);font-weight:600"':''}>${f(w.cruce[i][j])}</td>`).join('')}<td>${f(suma(w.cruce[i]))}</td></tr>`).join('')}<tr><th scope="row">Total</th>${J.map(j=>`<td>${f(suma(w.cruce.map(r=>r[j])))}</td>`).join('')}<td>${f(t)}</td></tr></tbody></table>`}
  const h=Object.entries(D.acp).flatMap(([z,p])=>p.densidad.map(w=>w[1]));
  $('lContinuo').innerHTML=`<b>Los territorios forman un continuo</b>, no grupos separados. Un método que solo reconoce concentraciones claras (HDBSCAN) deja sin grupo entre ${pc(Math.min(...h))} y ${pc(Math.max(...h))} de los lugares, según los datos que se usen.`;
  $('lMinimo').textContent=`Quedan fuera los distritos con menos de ${D.minimo} personas en la fuerza de trabajo y las comunas con menos de 2.000 habitantes.`;
}
function estado(){const x=S();$('estado').innerHTML=`<b>${esReco()?'Solución recomendada':'Otra alternativa'}.</b> Explica ${pc(x.explica)}, estabilidad ${f(x.estable,2)}, ${pc(x.dudosos)} de lugares en la frontera, perfil más grande ${pc(x.mayor)}. ${x.cumple?'Cumple':'No cumple'} los requisitos.`; $('volver').hidden=esReco()}
const extremos=c=>{const p=P(), o=p.js.map((v,i)=>[v,p.cargas[i][c]]).sort((a,b)=>b[1]-a[1]), t=l=>l.filter((x,i,a)=>a.slice(0,i).every(y=>Math.abs(corr(x[0],y[0]))<.85)).slice(0,2).map(x=>nv(x[0]).toLowerCase()).join(', '); return [t(o.slice(-6).reverse().filter(x=>x[1]<-.3)),t(o.slice(0,6).filter(x=>x[1]>.3))]};
function nube(){
  const p=P(), [X0,Y0]=p.xy, W=860,H=540,L=46,Rr=14,B=478,A=14, eje=v=>{const m=marcas(Math.min(...v),Math.max(...v),6);return [m,x=>(x-m[0])/(m.at(-1)-m[0])]}, [mx,ex]=eje(X0), [my,ey]=eje(Y0), X=v=>L+ex(v)*(W-L-Rr), Y=v=>B-ey(v)*(B-A), xy=X0.map((v,i)=>[X(v),Y(Y0[i])]), n=N(), r=u=='distrito'?3:4.5;
  const orden=xy.map((_,i)=>i).sort((a,b)=>foco?(R.g[a]==foco-1)-(R.g[b]==foco-1):(a*7919)%xy.length-(b*7919)%xy.length), punto=i=>{const c=foco&&R.g[i]!=foco-1?'var(--eje)':col(R.g[i]), d=R.otro[i];return `<circle cx="${xy[i][0].toFixed(1)}" cy="${xy[i][1].toFixed(1)}" r="${r}" ${d?`fill="var(--sup)" stroke="${c}" stroke-width="1.4"`:`fill="${c}" stroke="var(--sup)" stroke-width=".6"`}/>`};
  const med=a=>a.sort((x,y)=>x-y)[Math.floor(a.length/2)], centro=R.G.map(g=>[med(g.I.map(i=>xy[i][0])),med(g.I.map(i=>xy[i][1]))]), [xa,xb]=extremos(0), [ya,yb]=extremos(1);
  $('pLugares').textContent=`Cada punto es ${u=='distrito'?'un distrito':'una comuna'}. Los dos componentes resumen ${pc(100*(p.varianza[0]+p.varianza[1]))} de la variación de ${p.js.length} variables. ${m in D.sinAcp?'Este método no usa los componentes para agrupar, así que los perfiles se pueden mezclar en el gráfico.':q>2?`Este método agrupa con ${q} componentes y aquí se ven dos, así que los perfiles se pueden mezclar.`:'Los perfiles se forman con estos mismos dos componentes.'}`;
  $('cLugares').innerHTML=R.G.map((_,j)=>`<span><i class="p" style="background:${col(j)}"></i>Perfil ${j+1}</span>`).join('')+'<span><i class="p hueco"></i>En la frontera entre dos perfiles</span>';
  $('gLugares').innerHTML=`<svg viewBox="0 0 ${W} ${H}" role="img" aria-label="Lugares en los dos primeros componentes, por perfil">${mx.map(v=>`<line x1="${X(v)}" x2="${X(v)}" y1="${A}" y2="${B}" stroke="var(--linea)"/><text x="${X(v)}" y="${B+16}" text-anchor="middle">${f(v,v%1?1:0)}</text>`).join('')}${my.map(v=>`<line x1="${L}" x2="${W-Rr}" y1="${Y(v)}" y2="${Y(v)}" stroke="var(--linea)"/><text x="${L-6}" y="${Y(v)+4}" text-anchor="end">${f(v,v%1?1:0)}</text>`).join('')}${orden.map(punto).join('')}${centro.map(([x,y],j)=>foco&&j!=foco-1?'':`<circle cx="${x}" cy="${y}" r="13" fill="var(--sup)" stroke="${col(j)}" stroke-width="3"/><text x="${x}" y="${y+5}" text-anchor="middle" style="fill:var(--tinta);font-size:14px;font-weight:700">${j+1}</text>`).join('')}
<text x="${L}" y="${H-24}" style="font-size:12px">${xa?'← '+esc(xa):''}</text><text x="${W-Rr}" y="${H-8}" text-anchor="end" style="font-size:12px">${xb?esc(xb)+' →':''}</text></svg><p class="nota">Horizontal: componente 1. Vertical: componente 2${yb?`, hacia arriba más ${esc(yb)}`:''}${ya?`${yb?' y':','} hacia abajo más ${esc(ya)}`:''}.</p>`;
  const g=$('gLugares').firstChild, cerca=e=>{const z=g.getBoundingClientRect(), a=(e.clientX-z.left)/z.width*W, b=(e.clientY-z.top)/z.height*H;let w=-1,d=300;xy.forEach(([x,y],i)=>{const t=(x-a)**2+(y-b)**2;if(t<d){d=t;w=i}});return w};
  g.onpointermove=e=>{const i=cerca(e);if(i<0){$('globo').hidden=true;return}globo(e,`${lugar(i)}. ${situacion(i)}. Desocupación ${pc(100*n.des[i]/n.ft[i],1)}`)};g.onpointerleave=()=>{$('globo').hidden=true};g.onclick=e=>{const i=cerca(e);if(i>=0)elegir(n.comuna[i])};
}
const lugar=i=>C[N().comuna[i]][1]+(N().id[i]?', distrito '+N().id[i]:'');
function fichas(){
  $('fichas').innerHTML=R.G.map((g,j)=>{const c=Object.entries(g.c).sort((a,b)=>b[1][1]-a[1][1]).slice(0,4).map(([i])=>C[i][1]).join(', ');
    return `<div style="--c:${col(j)}"><h4>Perfil ${j+1}</h4><div class="nota">${f(g.I.length)} ${NU[u][g.I.length==1?0:1]}, ${pc(100*g.ft/R.ft)} de la fuerza de trabajo. En la frontera, ${f(g.I.filter(i=>R.otro[i]).length)}</div><ul>${rasgos(j).map(v=>`<li>${esc(nv(v))}: <b>${val(v,g.prom[v])}</b> <span class="nota">(promedio ${val(v,R.total[v])})</span></li>`).join('')}</ul><div class="nota">Escolaridad, ${val(0,g.prom[0])}. Pobreza por ingresos, ${val(D.nEstructura,g.prom[D.nEstructura])}. Discapacidad, ${val(D.nEstructura+2,g.prom[D.nEstructura+2])}.</div><div style="font-size:14px">Desocupación: <b>${pc(g.t,1)}</b> ± ${f(g.e,1)}, con ${f(g.des)} desocupados (${pc(100*g.des/R.des)} del total).</div><div class="nota">Con más población activa en: ${esc(c)}.</div></div>`}).join('');
  $('nTasas').textContent=`Desocupados por cada 100 personas en la fuerza de trabajo. La línea punteada es el total, ${pc(100*R.des/R.ft,1)}. El margen trata a cada comuna como una unidad.`+(m in D.sinAcp?' Este método usa la desocupación para formar los perfiles, por lo que estas diferencias son en parte por construcción.':'');
  $('gTasas').innerHTML=puntos([['',R.G.map((g,j)=>[`Perfil ${j+1}`,[[g.t,g.e]]])]],['Desocupación'],[100*R.des/R.ft],{d:1,ancho:90,cab:36});
  const usa=new Set(P().js), CS=[-1,-.4,.4,1], fila=v=>`<tr><th scope="row">${esc(D.vars[v][0])}${usa.has(v)?'':' ‡'}</th>${R.G.map((g,j)=>`<td class="d${g.dif[v]==null?2:paso(g.dif[v],CS)}">${val(v,g.prom[v])}</td>`).join('')}<td class="tot">${val(v,R.total[v])}</td></tr>`;
  $('tPerfil').innerHTML=`<table class="calor"><thead><tr><th></th>${R.G.map((_,j)=>`<th scope="col">Perfil ${j+1}</th>`).join('')}<th scope="col">Todos</th></tr></thead><tbody>${D.vars.map((x,v)=>demo&&!x[1]?'':fila(v)).join('')}</tbody></table>`;
  if(!$('cPerfil'))$('tPerfil').insertAdjacentHTML('afterend','<div id="cPerfil">'+clave('d',['1 desviación o más bajo el promedio','algo menor','parecido','algo mayor','1 desviación o más sobre el promedio'])+'</div>');
}
function frontera(){
  const F=Object.keys(R.otro).map(Number), par={}, nucleo=R.G.map(g=>tasa(g.I.filter(i=>!R.otro[i]))), T=tasa(F), mk=j=>`<span class="clave" style="display:inline;margin:0"><i class="p" style="background:${col(j)}"></i></span>`;
  F.forEach(i=>{(par[[R.g[i],R.otro[i][0]].sort().join('|')]??=[]).push(i)});
  const L=Object.entries(par).map(([a,I])=>[...a.split('|').map(Number),tasa(I)]).sort((a,b)=>b[2].I.length-a[2].I.length), dos=100*media(F.map(i=>+(R.firme[i]+R.otro[i][1]>=.9))), dif=Math.max(...R.G.map((g,j)=>nucleo[j].I.length?Math.abs(g.t-nucleo[j].t):0));
  $('pFrontera').textContent=F.length?`En esta solución, ${f(F.length)} ${NU[u][F.length==1?0:1]} (${pc(100*F.length/R.g.length)}) están en la frontera y reúnen ${pc(100*T.ft/R.ft)} de la fuerza de trabajo. En ${pc(dos)} de ellos, dos perfiles suman 90% o más de las repeticiones. Por eso se informan como «entre» dos perfiles y no se fuerza una sola etiqueta.`:'En esta solución ningún lugar está en la frontera.';
  $('tFrontera').innerHTML=F.length?`<table><thead><tr><th scope="col" class="izq">Entre los perfiles</th><th scope="col">${may(NU[u][1])}</th><th scope="col">Fuerza de trabajo</th><th scope="col">Desocupación en la frontera</th><th scope="col">Núcleo del primero</th><th scope="col">Núcleo del segundo</th></tr></thead><tbody>${L.map(([a,b,x])=>`<tr><th scope="row">${mk(a)}${a+1} y ${mk(b)}${b+1}</th><td>${f(x.I.length)}</td><td>${pc(100*x.ft/R.ft,1)}</td><td>${conMargen(x)}</td><td>${conMargen(nucleo[a])}</td><td>${conMargen(nucleo[b])}</td></tr>`).join('')}<tr><th scope="row">Total</th><td>${f(F.length)}</td><td>${pc(100*T.ft/R.ft,1)}</td><td>${conMargen(T)}</td><td></td><td></td></tr></tbody></table>`:'';
  $('nFrontera').textContent=F.length?`Los pares con pocos lugares tienen cifras poco precisas. Si se dejan solo los núcleos, la desocupación de cada perfil cambia ${f(dif,1)} puntos o menos.`:'';
}
function tercero(){
  const m2=m in D.agrupar?m:'kmeans', p=P(), A=D.sol[[u,s,m2,2,k].join('|')], B=D.sol[[u,s,m2,3,k].join('|')], n=N(), t3=p.xy[2], [lo,hi]=extremos(2), g2=[...A.g].map(Number), g3=[...B.g].map(Number), fr=[...A.f].map(x=>veces(x)<D.regla.firme), mueve=g2.map((v,i)=>i).filter(i=>A.par[g2[i]]!=g3[i]), W={};
  n.comuna.forEach((c,i)=>{const x=W[c]??=[0,0];x[0]+=n.ft[i]*t3[i];x[1]+=n.ft[i]}); const O=Object.entries(W).filter(x=>x[1][1]>=30000).sort((a,b)=>a[1][0]/a[1][1]-b[1][0]/b[1][1]).map(x=>C[x[0]][1]);
  $('pTres').textContent=`El tercer componente resume ${pc(100*p.varianza[2])} de la variación. Un valor alto indica más ${hi||'de sus variables positivas'}. Es el caso de ${y1(O.slice(-4).reverse())}. Un valor bajo indica más ${lo||'de sus variables negativas'}, como en ${y1(O.slice(0,4))}. Los ejemplos son comunas con 30.000 o más personas en la fuerza de trabajo.`;
  $('pTresFirme').textContent=`${p.firmeza[0][2]<Math.min(p.firmeza[0][0],p.firmeza[0][1])-.03?'Es menos estable que los dos primeros.':'No es menos estable que los dos primeros.'} Al repetir el análisis con otras comunas, su parecido con el original (1 es idéntico) es de ${f(p.firmeza[0][2],2)} o menos en una de cada 20 repeticiones. En el primero, ese valor es de ${f(p.firmeza[0][0],2)}, y en el segundo, de ${f(p.firmeza[0][1],2)}. Su tamaño es de ${f(p.propios[2],1)} y el del cuarto, de ${f(p.propios[3],1)}. Mientras más parecidos son, más fácil es que intercambien su lugar.`;
  $('tTres').innerHTML='<table><thead><tr>'+['Cómo se usa','Explica','Estabilidad','En la frontera','Perfil más grande'].map((t,j)=>`<th scope="col"${j?'':' class="izq"'}>${t}</th>`).join('')+'</tr></thead><tbody>'+[['Dos componentes',A,A.explica],['Dos componentes, y el tercero como rasgo aparte',A,A.rasgo],['Tres componentes',B,B.explica]].map(([t,x,e])=>`<tr><th scope="row">${t}</th><td>${pc(e)}</td><td>${f(x.estable,2)}</td><td>${pc(x.dudosos)}</td><td>${pc(x.mayor)}</td></tr>`).join('')+'</tbody></table>';
  $('nRasgo').textContent=`Lo que agrega como rasgo depende de las variables. Al sumarlo, el porcentaje que se explica cambia en estos puntos: ${y1(Object.keys(D.conjuntos).map(z=>{const w=D.sol[[u,z,m2,2,k].join('|')];return `${sg(w.rasgo-w.explica,1)} (${D.conjuntos[z].toLowerCase()})`}))}.`;
  const cab=m2==m?'':'Este método no usa componentes, así que se comparan los perfiles de k-medias. ', J=[...Array(k).keys()], celda=(a,b)=>g2.reduce((z,v,i)=>z+(v==a&&g3[i]==b),0);
  $('pCambio').textContent=`${cab}${pc(100*(1-mueve.length/g2.length))} de los lugares queda en el perfil equivalente. Cambian ${f(mueve.length)}${mueve.length?`, y ${pc(100*media(mueve.map(i=>+fr[i])))} de ellos ya estaba en la frontera`:''}. El fondo gris marca los perfiles equivalentes.`;
  $('tCambio').innerHTML=`<table><thead><tr><th scope="col" class="izq">Con dos componentes</th>${J.map(j=>`<th scope="col">Con tres: ${j+1}</th>`).join('')}<th scope="col">Total</th></tr></thead><tbody>${J.map(a=>`<tr><th scope="row">Perfil ${a+1}</th>${J.map(b=>`<td${A.par[a]==b?' style="background:var(--sombra);font-weight:600"':''}>${f(celda(a,b))}</td>`).join('')}<td>${f(g2.filter(v=>v==a).length)}</td></tr>`).join('')}<tr><th scope="row">Total</th>${J.map(b=>`<td>${f(g3.filter(v=>v==b).length)}</td>`).join('')}<td>${f(g2.length)}</td></tr></tbody></table>`;
  const G=J.map(j=>{const I=g2.map((v,i)=>i).filter(i=>g2[i]==j).sort((a,b)=>t3[a]-t3[b]), z=Math.floor(I.length/3);return [`Perfil ${j+1}`,z?[I.slice(0,z),I.slice(-z)].map(i=>{const x=tasa(i);return [x.t,x.e]}):[null,null]]});
  $('nTres').textContent=`${cab}Dentro de cada perfil formado con dos componentes, compara el tercio de lugares con valores más bajos y el tercio con valores más altos. El margen trata a cada comuna como una unidad.`;
  $('gTres').innerHTML=puntos([['',G]],['Tercio más bajo','Tercio más alto'],null,{d:1,ancho:90,cab:36});
}
function tiempo(){
  const T=S().t, an=D.anios, J=[...Array(k).keys()], con=J.filter(j=>T.every(t=>t[0][j]!=null)), xs=an.map(Number), techo=Math.max(...T.flatMap(t=>con.map(j=>t[0][j]+Math.min(t[1][j],6)))), o=[...con].sort((a,b)=>T[0][0][b]-T[0][0][a]), pares=o.flatMap((a,i)=>o.slice(i+1).map(b=>[a,b])), firmes=pares.filter(([a,b])=>T.slice(1).every(t=>t[0][a]>t[0][b])), iA=an.indexOf('2024')+1, fuera=con.filter(j=>Math.abs(T[iA][0][j]-T[0][0][j])>T[iA][1][j]);
  $('pAnios').textContent=`De los ${pares.length} pares de perfiles, ${firmes.length} ${firmes.length==1?'mantiene':'mantienen'} en todos los años el orden que tienen en el censo${firmes.length&&firmes.length<=6?`: ${y1(firmes.map(([a,b])=>`${a+1} sobre ${b+1}`))}`:''}. ${fuera.length?`En 2024, el censo queda fuera del margen de la encuesta en ${fuera.length==1?'el perfil':'los perfiles'} ${y1(fuera.map(j=>j+1))}.`:'En 2024, el censo queda dentro del margen de la encuesta en todos los perfiles.'} Los perfiles sirven más para describir condiciones que como un orden fijo de desocupación.`;
  $('gAnios').innerHTML=con.map(j=>porNumero({titulo:`Perfil ${j+1}`,nota:`La línea gris es el censo 2024, ${pc(T[0][0][j],1)}.`,series:[{x:xs,y:xs.map(()=>T[0][0][j]),gris:true,nombre:'Censo'},{nombre:'ENE',x:xs,y:T.slice(1).map(t=>t[0][j]),lo:T.slice(1).map(t=>Math.max(0,t[0][j]-t[1][j])),hi:T.slice(1).map(t=>Math.min(techo,t[0][j]+t[1][j]))}],xs,sel:xs.at(-1),d:1,u:'%',techo,uno:['','(enero a septiembre)']})).join('');
  $('tAnios').innerHTML=tablaDe(['Desocupación, %','Censo 2024',...an.map(a=>'ENE '+a)],J.map(j=>[`Perfil ${j+1}`,...T.map(t=>t[0][j]==null?'–':`${f(t[0][j],1)} <span class="nota">± ${f(t[1][j],1)}</span>`)]));
  $('nAnios').textContent=`La ENE no identifica distritos. ${u=='distrito'?'Cada cifra se estima a partir de la desocupación de las comunas y de qué parte de su fuerza de trabajo vive en cada perfil. El censo se calcula aquí de la misma forma para poder comparar, y por eso puede diferir algo de las fichas.':'Cada comuna cuenta en su perfil.'} Se usan los trimestres de enero a septiembre en todos los años, porque el último aún no tiene el cuarto. En simulaciones, los márgenes contienen la cifra real entre 91% y 96% de las veces.${T.some(t=>t[0].some(v=>v<0))?' Una cifra negativa indica que los supuestos no se cumplen en ese perfil.':''}`;
}
function territorio(){
  const CT=[5,20,40,60,80], parte={}, orilla={}, n=N(); n.comuna.forEach((c,i)=>{(parte[c]??=Array(k).fill(0))[R.g[i]]+=n.ft[i];if(R.otro[i])orilla[c]=u=='comuna'?`en la frontera con el ${R.otro[i][0]+1}`:(orilla[c]||0)+n.ft[i]}); R.parte=parte;
  const borde=c=>!orilla[c]?'':u=='comuna'?', '+orilla[c]:`. En distritos de frontera, ${pc(100*orilla[c]/suma(parte[c]))}`;
  const pinta=c=>{const p=parte[c];if(!p)return ['var(--sup)','sin datos'];const t=suma(p), j=p.indexOf(Math.max(...p));return foco?[paso(100*p[foco-1]/t,CT)?`var(--r${paso(100*p[foco-1]/t,CT)-1})`:'var(--n0)',`${pc(100*p[foco-1]/t)} en el perfil ${foco}`]:[col(j),(u=='comuna'?`perfil ${j+1}`:`predomina el perfil ${j+1}, con ${pc(100*p[j]/t)}`)+borde(c)]};
  const dibuja=j=>Object.entries(M.comunas).filter(([,d])=>d[j]).map(([c,d])=>[iC[c],d[j]]).sort((a,b)=>(a[0]==sel)-(b[0]==sel)).map(([i,d])=>{const [t,x]=i==null?['var(--sup)','sin datos']:pinta(i);return `<path d="${d}" fill-rule="evenodd" fill="${t}"${i==sel?' class="sel"':''}${i==null?'':` data-ir="${i}"`} data-g="${i==null?'Sin datos':esc(C[i][1])+': '+x}"/>`}).join('');
  $('pMapa').textContent=u=='comuna'?(foco?`En azul oscuro, las comunas del perfil ${foco}.`:'El color indica el perfil de cada comuna.'):foco?`El color indica qué parte de la fuerza de trabajo de cada comuna vive en distritos del perfil ${foco}.`:'El color indica el perfil donde vive la mayor parte de la fuerza de trabajo de cada comuna. Una comuna puede tener distritos de varios perfiles. Para ver cada uno por separado, elija un perfil arriba.';
  $('cMapa').innerHTML=(foco?tramos(CT,x=>x+'%').map((t,j)=>`<span><i style="background:var(--${j?'r'+(j-1):'n0'})"></i>${t}</span>`):R.G.map((_,j)=>`<span><i style="background:${col(j)}"></i>Perfil ${j+1}</span>`)).join('')+'<span><i class="nada"></i>Sin datos</span>';
  $('mPais').innerHTML=`<svg viewBox="0 0 ${M.ancho} ${M.alto}" role="img" aria-label="Mapa de Chile por perfil">${dibuja(0)}</svg>`; $('mSantiago').innerHTML=`<svg class="rm" viewBox="0 0 ${M.rmAncho} ${M.rmAlto}" role="img" aria-label="Mapa de Santiago por perfil">${dibuja(1)}</svg>`;
}
function ficha(){
  const n=N(), I=n.comuna.map((c,i)=>c==sel?i:-1).filter(i=>i>=0), p=R.parte[sel];
  if(!p){$('ficha').innerHTML=`<h4>${esc(C[sel][1])}</h4><p class="nota">Ningún distrito alcanza el tamaño mínimo.</p>`;return}
  const t=suma(p), marca=j=>`<span class="clave" style="display:inline;margin:0"><i class="p" style="background:${col(j)}"></i></span>`;
  $('ficha').innerHTML=`<h4>${esc(C[sel][1])}</h4><p class="nota">${esc(region(C[sel]))}. ${f(t)} personas en la fuerza de trabajo${u=='distrito'?` y ${I.length} ${I.length==1?'distrito':'distritos'}`:''}.</p><div class="rueda"><table><thead><tr><th class="izq">Perfil</th><th>Fuerza de trabajo</th>${u=='distrito'?'<th>Distritos</th><th>En la frontera</th>':''}<th>Desocupación</th></tr></thead><tbody>${p.map((x,j)=>{const J=I.filter(i=>R.g[i]==j);return x?`<tr><th scope="row">${marca(j)}Perfil ${j+1}</th><td>${pc(100*x/t)}</td>${u=='distrito'?`<td>${J.length}</td><td>${J.filter(i=>R.otro[i]).length}</td>`:''}<td>${pc(100*suma(J.map(i=>n.des[i]))/x,1)}</td></tr>`:''}).join('')}</tbody></table></div>`+
   (u=='distrito'?`<details><summary>Ver sus distritos</summary><div class="rueda alta" id="tComuna"><table><thead><tr><th class="izq">Distrito</th><th>Perfil</th><th>Veces que lo conserva</th><th>Tercer componente</th><th>Fuerza de trabajo</th><th>Desocupación</th></tr></thead><tbody>${I.map(i=>`<tr><th scope="row">${esc(n.id[i])}</th><td>${R.otro[i]?`${R.g[i]+1}, entre el ${y1([R.g[i]+1,R.otro[i][0]+1].sort(),' ').replace(' y ',' y el ')}`:R.g[i]+1}</td><td>${pc(100*R.firme[i])}</td><td>${f(P().xy[2][i],1)}</td><td>${f(n.ft[i])}</td><td>${pc(100*n.des[i]/n.ft[i],1)}</td></tr>`).join('')}</tbody></table></div></details>`:`<p class="nota" style="margin-top:8px">${situacion(I[0])}. Tercer componente: ${f(P().xy[2][I[0]],1)}.</p>`);
}
function elegir(i){sel=i;$('elige').value=C[i][1];territorio();ficha()}
document.addEventListener('click',e=>{const b=e.target.closest?.('[data-ir]');if(b)elegir(+b.dataset.ir);const a=e.target.closest?.('[data-sol]');if(a)ver(a.dataset.sol)});
function acp(){
  const p=P(), xs=[1,2,3,4,5,6,7,8].slice(0,p.varianza.length), v=p.varianza.map(x=>100*x), ac=v.map((_,i)=>suma(v.slice(0,i+1))), nc=Math.min(5,p.cargas[0].length), o=p.js.map((_,i)=>i).sort((a,b)=>Math.hypot(...p.cargas[b].slice(0,2))-Math.hypot(...p.cargas[a].slice(0,2))), CC=[-.6,-.3,.3,.6], qq=m in D.sinAcp?2:q;
  $('pAcp').textContent=`El análisis de componentes principales resume ${p.js.length} variables en unas pocas dimensiones. ${p.sobre} componentes superan lo que se esperaría por azar. Usar menos simplifica los perfiles, pero deja fuera parte de la información: los primeros ${qq} conservan ${pc(ac[qq-1])} de la variación.`;
  $('gAcp').innerHTML=porNumero({titulo:'Variación acumulada',nota:'Parte de la variación que resumen los primeros componentes.',series:[{x:xs,y:ac}],xs,sel:qq,u:'%',techo:100,uno:['componente','componentes']})+porNumero({titulo:'Tamaño de cada componente',nota:'Valor propio. La línea gris es lo esperable por azar.',series:[{x:xs,y:p.azar,gris:true,nombre:'Azar'},{x:xs,y:p.propios,nombre:'Observado'}],xs,sel:qq,d:1,uno:['componente','componentes']});
  $('tCargas').innerHTML=`<table class="calor"><thead><tr><th></th>${[...Array(nc).keys()].map(c=>`<th scope="col">Componente ${c+1} (${pc(v[c])})</th>`).join('')}</tr></thead><tbody>${o.map(i=>`<tr><th scope="row">${esc(D.vars[p.js[i]][0])}</th>${p.cargas[i].slice(0,nc).map(x=>`<td class="d${paso(x,CC)}">${f(x,2)}</td>`).join('')}</tr>`).join('')}</tbody></table>`;
}
const T0=Object.entries(D.sol).map(([a,x])=>[a.split('|'),x,a]);
function todas(){
  const T=T0.filter(t=>t[0][0]==u).sort((a,b)=>b[1].cumple-a[1].cumple||b[1].explica-a[1].explica), W=860,H=400,L=52,Rr=16,B=346,A=12, my=marcas(Math.min(0,...T0.map(t=>t[1].explica)),Math.max(...T0.map(t=>t[1].explica)),5), X=v=>L+v*(W-L-Rr), Y=v=>B-(v-my[0])/(my.at(-1)-my[0])*(B-A), r=D.regla, act=id(), ref=D.referencia;
  $('pRegla').textContent=`Antes de estimar se fijó una regla: estabilidad de ${f(r.estable,2)} o más, ningún perfil con más de ${r.mayor}% de los lugares ni con menos de ${r.menor}%. Entre las que cumplen se prefiere la que más explica. Si la diferencia es menor que ${r.empate} puntos, se prefieren las que no usan la desocupación y luego las de menos perfiles. Los cortes son propios. Se muestran las ${T.length} alternativas por ${NU[u][0]}, de las que ${T.filter(t=>t[1].cumple).length} cumplen.`;
  $('cTodas').innerHTML=`<span><i class="p" style="background:var(--serie)"></i>Cumple los requisitos</span><span><i class="p" style="background:var(--eje)"></i>No cumple</span><span><i class="p hueco" style="border-color:var(--tinta)"></i>La que se muestra en esta página</span>${u=='comuna'?'<span><i style="background:var(--serie2)"></i>Tipos de comuna actuales</span>':''}`;
  const pt=[...T].reverse().sort((a,b)=>(a[2]==act)-(b[2]==act));
  $('gTodas').innerHTML=`<svg viewBox="0 0 ${W} ${H}" role="img" aria-label="Estabilidad y capacidad de explicar de cada alternativa"><rect x="${X(r.estable)}" y="${A}" width="${W-Rr-X(r.estable)}" height="${B-A}" fill="var(--sombra)"/>${[0,.25,.5,.75,1].map(v=>`<line x1="${X(v)}" x2="${X(v)}" y1="${A}" y2="${B}" stroke="var(--linea)"/><text x="${X(v)}" y="${B+17}" text-anchor="middle">${f(v,2)}</text>`).join('')}${my.map(v=>`<line x1="${L}" x2="${W-Rr}" y1="${Y(v)}" y2="${Y(v)}" stroke="var(--${v?'linea':'eje'})"/><text x="${L-6}" y="${Y(v)+4}" text-anchor="end">${f(v)}%</text>`).join('')}${pt.map(([a,x,i])=>`<circle cx="${X(Math.max(0,x.estable))}" cy="${Y(x.explica)}" r="${i==act?7:5}" fill="var(--${x.cumple?'serie':'eje'})" stroke="var(--${i==act?'tinta':'sup'})" stroke-width="${i==act?2.5:1}" data-sol="${i}" data-g="${esc(D.conjuntos[a[1]])}. ${esc(metodo(a[2],a[3]))}, ${a[4]} perfiles. Explica ${pc(x.explica)}, estabilidad ${f(x.estable,2)}"/>`).join('')}${u=='comuna'?`<rect x="${X(ref.estable)-6}" y="${Y(ref.explica)-6}" width="12" height="12" fill="var(--serie2)" stroke="var(--sup)" stroke-width="1.5" data-g="Tipos de comuna actuales. Explican ${pc(ref.explica)}, estabilidad ${f(ref.estable,2)}"/>`:''}<text x="${(W+L)/2}" y="${H-10}" text-anchor="middle" style="font-size:13px">Estabilidad</text></svg><p class="nota">Vertical: diferencias de desocupación que explica en otras comunas. La zona gris cumple el requisito de estabilidad.</p>`;
  $('tTabla').innerHTML='<table><thead><tr>'+['Variables','Método','Perfiles','Explica','Estabilidad','En la frontera','Perfil más grande','Perfil más pequeño','Silueta','Cumple'].map((t,j)=>`<th scope="col"${j<2?' class="izq"':''}>${t}</th>`).join('')+'</tr></thead><tbody>'+T.map(([a,x,i])=>`<tr${i==act?' class="elegida"':''}><th scope="row"><button class="ir" data-sol="${i}">${esc(D.conjuntos[a[1]])}</button></th><td class="izq">${esc(metodo(a[2],a[3]))}</td><td>${a[4]}</td><td>${pc(x.explica)}</td><td>${f(x.estable,2)}</td><td>${pc(x.dudosos)}</td><td>${pc(x.mayor)}</td><td>${pc(x.menor)}</td><td>${x.sil==null?'–':`${f(x.sil,2)} (${f(x.nulo,2)})${x.supera?'*':''}`}</td><td>${x.cumple?'Sí':'No'}</td></tr>`).join('')+'</tbody></table>';
}
function controles(){
  radios('rUnidad','u','',[['distrito','Distritos'],['comuna','Comunas']],u,v=>{u=v;pintar()});
  $('sConjunto').innerHTML=Object.entries(D.conjuntos).map(([v,t])=>`<option value="${v}"${v==s?' selected':''}>${t}</option>`).join('');
  $('sMetodo').innerHTML=Object.entries({...D.agrupar,...D.sinAcp}).map(([v,t])=>`<option value="${v}"${v==m?' selected':''}>${t}</option>`).join('');
  radios('rComp','q','Componentes',D.q.map(x=>[x,x]),q,v=>{q=qUlt=+v;pintar()}); $('rComp').hidden=m in D.sinAcp;
  radios('rK','k','Perfiles',D.k.map(x=>[x,x]),k,v=>{k=+v;if(foco>k)foco=0;destacar();pintar()}); destacar();
}
function destacar(){radios('rFoco','foco','Destacar',[[0,'Todos'],...[...Array(k).keys()].map(j=>[j+1,j+1])],foco,v=>{foco=+v;nube();territorio();ficha()});$('rFoco').querySelectorAll('label span').forEach((e,j)=>{if(j)e.insertAdjacentHTML('afterbegin',`<i class="m" style="background:${col(j-1)}"></i>`)})}
function ver(a){[u,s,m,q,k]=a.split('|').map((x,i)=>i>2?+x:x);if(q)qUlt=q;foco=0;controles();pintar()}
function pintar(){resumir();estado();nube();fichas();frontera();tercero();tiempo();territorio();ficha();acp();todas()}
$('sConjunto').onchange=e=>{s=e.target.value;pintar()};
$('sMetodo').onchange=e=>{m=e.target.value;q=m in D.sinAcp?0:qUlt;$('rComp').hidden=!q;pintar()};
$('volver').onclick=()=>{ver(RECO.join('|'));$('rUnidad').querySelector(':checked').focus()};
$('lComunas').innerHTML=C.map(c=>`<option value="${esc(c[1])}">`).join('');$('elige').value=C[sel][1];
$('elige').onchange=()=>{const t=$('elige').value.trim().toLowerCase(), i=C.findIndex(c=>c[1].toLowerCase()==t);if(i>=0)elegir(i);else $('elige').value=C[sel][1]};
radios('rVars','demo','',[[0,'Todas'],[1,'Sociodemográficas']],demo,v=>{demo=+v;fichas()});
controles();pintar();principal();
'''

def escribir(datos): pagina('perfiles.html', 'Perfiles de territorios', CUERPO, GUION, {**datos, 'mapa': mapa()})

def main(): escribir(calcular())

if __name__ == '__main__':
    main()

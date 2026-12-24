# Perfilamiento: clases latentes de los desocupados y perfiles de la fuerza de trabajo potencial, desde 2025.
# Lee la base y local/tipologia.csv; escribe local/modelos.md y local/modelos.json (lo usa resultados.py), solo con cifras agregadas.
import os
os.environ.setdefault('OMP_NUM_THREADS', '1')  # un hilo por proceso: el trabajo se reparte entre procesos
import csv, json, sqlite3
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor
from itertools import combinations
from pathlib import Path

import numpy as np
from scipy.optimize import linear_sum_assignment, minimize
from scipy.special import logsumexp, softmax
from stepmix.stepmix import StepMix

from construir import BD, INDICADORES, LOCAL, tramo_meses
from inspeccion import NOMBRES
from tipologia import CSV as TIPOLOGIA, TIPOS, f, md

DESDE, PROCESOS, INICIOS, MAX_CLASES, PLIEGUES, REPLICAS = '2025-01', 12, 40, 8, 5, 200
IND = INDICADORES['desocupado']
CATS = {'tiempo_sin_trabajo': ['menos_12_meses', '12_a_35_meses', '36_meses_o_mas', 'nunca_trabajo'],
        'motivo_salida': ['fin_contrato', 'despido', 'cierre_o_fin_cuenta_propia', 'renuncia_estudio_cuidado_salud', 'renuncia_otra'],
        'jornada_buscada': ['completa', 'parcial', 'cualquiera'], **{i: ['si', 'no'] for i in IND if i.startswith('canal') or i == 'estudia'}}
SIN_CANALES = tuple(i for i in IND if not i.startswith('canal'))
DETALLE = {'Trayectoria': (SIN_CANALES, 3, 5), 'Trayectoria y búsqueda': (IND, 6, 7)}  # indicadores, clases de la solución que describe modelos.md y hasta cuántas se examinan en modelos.json
MD, JSON = os.path.join(LOCAL, 'modelos.md'), os.path.join(LOCAL, 'modelos.json')

def leer(grupo, columnas):
    db = sqlite3.connect(Path(BD).as_uri() + '?mode=ro', uri=True); db.row_factory = sqlite3.Row
    r = [dict(x) for x in db.execute(f"SELECT trimestre, fact_cal, estrato, estrato || '-' || conglomerado conglomerado, codigo_comuna, {', '.join(columnas)} FROM personas WHERE grupo = ? AND trimestre >= ? ORDER BY trimestre, id_persona", (grupo, DESDE))]
    db.close(); return r

def matriz(filas, ind=IND):
    # Un código por categoría; NaN si falta el dato o si no corresponde (motivo de salida de quien nunca trabajó)
    return np.array([[CATS[i].index(v) if (v := 'renuncia_otra' if x[i] == 'jubilacion' else x[i]) else np.nan for i in ind] for x in filas])

def patrones(X):
    # La verosimilitud solo depende de la combinación de respuestas: se estima sobre las distintas, con sus pesos sumados
    U, inv = np.unique(np.nan_to_num(X, nan=-1), axis=0, return_inverse=True)
    return np.where(U < 0, np.nan, U), inv.ravel()

class Tibio(StepMix):
    # Parte de una solución conocida en vez de una al azar
    def _initialize_parameters(self, X, random_state):
        super()._initialize_parameters(X, random_state); self.set_parameters(self.partida)

def estimar(args):
    U, W, k, semilla, partida = args
    m = (Tibio if partida else StepMix)(n_components=k, measurement='categorical_nan', random_state=semilla, progress_bar=0, max_iter=3000, abs_tol=1e-7)
    m.partida = partida
    ok = W > 0
    m.fit(U[ok], sample_weight=W[ok])
    return m.lower_bound_ * W.sum(), m.get_parameters()

def lanzar(pool, U, W, k, inicios=INICIOS): return pool.map(estimar, [(U, W, k, i, None) for i in range(1 if k == 1 else inicios)])

def mejor(resultados):
    s = sorted(resultados, key=lambda s: -s[0])
    # Clases de mayor a menor
    par, o = s[0][1], np.argsort(-s[0][1]['weights'])
    par['weights'] = par['weights'][o]; par['measurement']['pis'] = par['measurement']['pis'][o]
    return s[0][0], par, float(np.mean([s[0][0] - x[0] < 2 for x in s]))

def perfil(par, ind=IND):
    p = par['measurement']['pis']; p = p.reshape(len(p), len(ind), -1)
    return {i: p[:, j, :len(CATS[i])] for j, i in enumerate(ind)}

def conjunta(par, U):
    # Logaritmo de la probabilidad de cada combinación de respuestas junto con cada clase; lo que falta no suma
    p = par['measurement']['pis']; p = np.log(np.clip(p, 1e-15, 1)).reshape(len(p), U.shape[1], -1); falta = np.isnan(U)
    return np.log(par['weights']) + sum(np.where(falta[:, [j]], 0, p[:, j, np.where(falta[:, j], 0, U[:, j]).astype(int)].T) for j in range(U.shape[1]))

def posterior(par, U): return softmax(conjunta(par, U), axis=1)

def residuos(par, U, W, ind=IND):
    # V de Cramér de lo que cada par conserva después de descontar las clases, entre quienes tienen ambos datos
    P, post, sale = perfil(par, ind), posterior(par, U), {}
    for (a, i), (b, j) in combinations(enumerate(ind), 2):
        ok = ~np.isnan(U[:, a]) & ~np.isnan(U[:, b])
        obs = np.zeros((len(CATS[i]), len(CATS[j]))); np.add.at(obs, (U[ok, a].astype(int), U[ok, b].astype(int)), W[ok])
        pi, pj = P[i] * (obs.sum(1) > 0), P[j] * (obs.sum(0) > 0)
        esp = np.einsum('c,ca,cb->ab', W[ok] @ post[ok], pi / pi.sum(1, keepdims=True), pj / pj.sum(1, keepdims=True))
        f, c = obs.sum(1) > 0, obs.sum(0) > 0
        chi = ((obs - esp)[np.ix_(f, c)] ** 2 / esp[np.ix_(f, c)]).sum()
        sale[i, j] = np.sqrt(chi / obs.sum() / (min(f.sum(), c.sum()) - 1))
    return sale

def pliegues(cong, semilla=1):
    nombres = sorted(set(cong)); f = dict(zip(nombres, np.random.default_rng(semilla).permutation(len(nombres)) % PLIEGUES))
    return np.array([f[c] for c in cong])

def seleccion(pool, U, inv, w, cong, ind=IND, hasta=MAX_CLASES):
    W, pl, tabla = np.bincount(inv, w, len(U)), pliegues(cong), []
    dentro = [np.bincount(inv, w * (pl != f), len(U)) for f in range(PLIEGUES)]
    pedidos = [(k, lanzar(pool, U, W, k), [lanzar(pool, U, d, k, 10) for d in dentro]) for k in range(1, hasta + 1)]
    for k, todo, partes in pedidos:
        ll, par, rep = mejor(todo)
        cv = np.array([(W - d) @ logsumexp(conjunta(mejor(x)[1], U), axis=1) / (W - d).sum() for d, x in zip(dentro, partes)])
        post, q = posterior(par, U), k - 1 + k * sum(len(CATS[i]) - 1 for i in ind)
        ent = 1 + (W @ (post * np.log(np.clip(post, 1e-300, 1))).sum(1)) / W.sum() / np.log(k) if k > 1 else np.nan
        res = residuos(par, U, W, ind)
        tabla.append({'k': k, 'll': ll, 'q': q, 'bic': -2 * ll + q * np.log(W.sum()), 'cv': cv, 'par': par, 'rep': rep, 'entropia': ent, 'menor': 100 * par['weights'].min(), 'res': res})
    return tabla

COVARIABLES = {'sexo': ['hombre', 'mujer'], 'edad_tramo': ['25_34', '15_24', '35_44', '45_54', '55_64', '65_mas'], 'educacion': ['media', 'basica_o_menos', 'tecnica_o_ip', 'universitaria'],
               'nacionalidad_chilena': ['si', 'no'], 'pueblo_originario': ['no', 'si'], 'parentesco': ['proveedor_principal', 'pareja', 'hijo', 'otro'],
               'estado_civil': ['soltero', 'en_pareja', 'separado_divorciado_viudo'], 'menores_6': ['no', 'si'], 'ocupados_en_hogar': ['ninguno', 'uno', 'dos_o_mas'],
               'zona': ['ciudad', 'rural'], 'tipo_comuna': ['intermedias', *(t for t in TIPOS if t != 'intermedias')], 'trimestre': None}  # la primera categoría es la de referencia
PERSONALES = ['sexo', 'edad_tramo', 'educacion', 'nacionalidad_chilena', 'pueblo_originario', 'parentesco', 'estado_civil', 'zona', 'hogar_menores_6', 'hogar_ocupados']

def completar(filas):
    # Agrega las covariables del hogar y de la comuna. Las comunas de menos de 2.000 habitantes quedan sin tipo
    with open(TIPOLOGIA, encoding='utf-8') as a: tipo = {r['codigo_comuna']: r['tipo'] for r in csv.DictReader(a)}
    COVARIABLES['trimestre'] = sorted({x['trimestre'] for x in filas})
    for x in filas:
        t = tipo.get(x['codigo_comuna'])
        x.update(menores_6='si' if x['hogar_menores_6'] else 'no', ocupados_en_hogar=('ninguno', 'uno', 'dos_o_mas')[min(x['hogar_ocupados'], 2)], tipo_comuna=t if t in COVARIABLES['tipo_comuna'] else None)

def disenar(filas, covs):
    # Variables indicadoras; devuelve también las columnas de cada covariable y qué casos tienen todos los datos
    cols, bloques = [np.ones(len(filas))], {}
    for v in covs:
        bloques[v] = list(range(len(cols), len(cols) + len(COVARIABLES[v]) - 1))
        cols += [np.array([float(x[v] == c) for x in filas]) for c in COVARIABLES[v][1:]]
    return np.column_stack(cols), bloques, np.array([all(x[v] is not None for v in covs) for x in filas])

def tercer_paso(Z, N, D, partida=None):
    # Regresión multinomial de la clase, corregida por error de clasificación: D[c, s] = P(asignada s | clase c).
    # Se programa aquí porque StepMix 3.0 ignora los pesos de la encuesta en su estimación de tres pasos.
    # Z tiene una fila por combinación de características y N[z, s], el peso de sus casos asignados a s.
    # Con D identidad es una multinomial común. La penalización es mínima y solo evita coeficientes infinitos
    k, N = len(D), N / N.sum(); n = N.sum(1, keepdims=True)
    def costo(b):
        b = b.reshape(Z.shape[1], k - 1); P = predecir(Z, b); Q = np.clip(P @ D, 1e-300, None)
        return -(N * np.log(Q)).sum() + 5e-6 * (b ** 2).sum(), (-(Z.T @ (P * ((N / Q) @ D.T - n))[:, 1:]) + 1e-5 * b).ravel()
    o = minimize(costo, np.zeros(Z.shape[1] * (k - 1)) if partida is None else partida.ravel(), jac=True, method='L-BFGS-B', options={'maxiter': 2000, 'maxfun': 3000, 'ftol': 1e-11, 'gtol': 1e-6})
    return o.x.reshape(Z.shape[1], k - 1)

def predecir(Z, b): return softmax(np.column_stack([np.zeros(len(Z)), Z @ b]), axis=1)

def margenes(Z, bloques, b, w):
    # Probabilidad media de cada clase si todos tuvieran esa categoría y conservaran lo demás
    sale = []
    for cs in bloques.values():
        for c in (None, *cs):
            Y = Z.copy(); Y[:, cs] = 0
            if c is not None: Y[:, c] = 1
            sale.append(w @ predecir(Y, b) / w.sum())
    return np.array(sale)

def replicar(estrato, cong, azar):
    # Factores para remuestrear n-1 conglomerados dentro de cada estrato (Rao y Wu). Incluye a las personas repetidas
    u, idx = np.unique(cong, return_inverse=True); est = np.empty(len(u), object); est[idx] = estrato
    fac = np.ones(len(u))
    for e in sorted(set(est)):
        h = np.where(est == e)[0]; n = len(h)
        if n > 1: fac[h] = np.bincount(azar.integers(0, n, n - 1), minlength=n) * n / (n - 1)
    return fac[idx]

def emparejar(a, b, w):
    # Orden de las clases de b que mejor coincide con las de a, según las probabilidades de los mismos casos
    return linear_sum_assignment(-(a * w[:, None]).T @ b)[1]

def cuantias(d, w, partida=None):
    # Todo lo que se informa con margen de error. Sin 'U' (fuerza potencial) el grupo se observa y no hay clases que estimar
    if 'U' in d:
        W = np.bincount(d['inv'], w, len(d['U'])); par = d['par']
        if partida is not None:
            par = estimar((d['U'], W, len(par['weights']), 1, d['par']))[1]
            o = emparejar(posterior(d['par'], d['U']), posterior(par, d['U']), W); par['weights'] = par['weights'][o]; par['measurement']['pis'] = par['measurement']['pis'][o]
        post = posterior(par, d['U']); a = post.argmax(1)
        D = np.stack([np.bincount(a, W * post[:, c], len(par['weights'])) for c in range(len(par['weights']))]); D /= D.sum(1, keepdims=True); s = a[d['inv']]
        tam, pis = par['weights'], par['measurement']['pis']
    else: s, D = d['s'], np.eye(d['s'].max() + 1); tam, pis = np.bincount(s, w) / w.sum(), np.zeros(1)
    p, ok, k = partida or {}, d['ok'], len(D)
    def sumar(fila, s, w, n): return np.bincount(fila * k + s, w, n * k).reshape(n, k)
    bt = tercer_paso(d['T'], sumar(d['iT'], s, w, len(d['T'])), D, p.get('bt'))
    N = sumar(d['iZ'], s[ok], w[ok], len(d['Z'])); b = tercer_paso(d['Z'], N, D, p.get('b'))
    return {'tam': tam, 'pis': pis, 'trim': predecir(d['T'], bt), 'marg': margenes(d['Z'], d['bloques'], b, N.sum(1)), 'bt': bt, 'b': b}

def tanda(args):
    d, base, semillas = args
    sale = []
    for i in semillas:
        q = cuantias(d, d['w'] * replicar(d['estrato'], d['cong'], np.random.default_rng(i)), base)
        sale.append({k: q[k] for k in ('tam', 'pis', 'trim', 'marg')})
    return sale

def con_error(pool, d):
    base = cuantias(d, d['w'])
    reps = [r for t in pool.map(tanda, [(d, base, range(i, REPLICAS, PROCESOS)) for i in range(PROCESOS)]) for r in t]
    return base, {k: 1.96 * np.std([r[k] for r in reps], axis=0, ddof=1) for k in reps[0]}

def preparar(filas, w):
    # Z y T guardan las combinaciones distintas de características y los trimestres; iZ e iT, la de cada caso
    Z, bloques, ok = disenar(filas, list(COVARIABLES)); Z, iZ = np.unique(Z[ok], axis=0, return_inverse=True)
    T = np.eye(len(COVARIABLES['trimestre'])); T[:, 0] = 1
    return {'w': w, 'estrato': np.array([x['estrato'] for x in filas]), 'cong': np.array([x['conglomerado'] for x in filas]), 'Z': Z, 'iZ': iZ.ravel(), 'bloques': bloques, 'ok': ok,
            'T': T, 'iT': np.array([COVARIABLES['trimestre'].index(x['trimestre']) for x in filas])}

def extremos(filas, cual):
    # Los tiempos dudosos, en el menor o el mayor tramo posible
    return [{**x, 'tiempo_sin_trabajo': x['tiempo_sin_trabajo'] or tramo_meses(x[cual])} for x in filas]

def variantes(pool, filas, w, k, ind):
    # Reestima el modelo con otros datos y mide cuánto cambian las clases respecto de la solución principal
    nunca = np.array([x['tiempo_sin_trabajo'] != 'nunca_trabajo' for x in filas]); a25 = np.array([x['trimestre'] < '2026' for x in filas]); todos = np.ones(len(filas), bool)
    casos = {'Sin quienes nunca trabajaron': (filas, nunca), 'Solo 2025': (filas, a25), 'Solo 2026': (filas, ~a25),
             'Tiempo dudoso, menor tramo posible': (extremos(filas, 'meses_min'), todos), 'Tiempo dudoso, mayor tramo posible': (extremos(filas, 'meses_max'), todos)}
    sale = {}
    for n, (fs, m) in casos.items():
        U, inv = patrones(matriz([x for x, z in zip(fs, m) if z], ind)); sale[n] = m, U, inv, lanzar(pool, U, np.bincount(inv, w[m], len(U)), k, 20)
    return sale

def comparar(par, X, w, var):
    m, U, inv, res = var; _, otro, rep = mejor(res)
    a, b = posterior(par, X[m]), posterior(otro, U)[inv]; o = emparejar(a, b, w[m]); b = b[:, o]
    # Las respuestas que no existen en estos datos (nunca trabajó, al excluir a esas personas) se descuentan antes de comparar
    p, q = (z['measurement']['pis'].reshape(len(o), U.shape[1], -1) for z in (par, otro)); p = p * np.array([[(U[:, j] == c).any() for c in range(p.shape[2])] for j in range(p.shape[1])])
    dif = np.abs(p / p.sum(2, keepdims=True) - q[o]).reshape(len(o), -1)
    return {'acuerdo': 100 * w[m] @ (a.argmax(1) == b.argmax(1)) / w[m].sum(), 'dif': 100 * dif.max(1), 'tam': 100 * otro['weights'][o], 'esperado': 100 * w[m] @ a / w[m].sum(), 'rep': rep}

def nom(c): return NOMBRES.get(c) or TIPOS.get(c, c.replace('_', ' ')) if not c[:2] == '20' else c
def pm(x, e, d=0): return f'{f(100 * x, d)} ± {f(100 * e, d)}'

def tabla_perfil(ind, base, err):
    P, E, k = perfil(base['par'], ind), err['pis'].reshape(len(base['tam']), len(ind), -1), len(base['tam'])
    filas = [['**Tamaño**', '', *(pm(t, e, 1) for t, e in zip(base['tam'], err['tam']))]]
    for j, i in enumerate(ind):
        for a, c in enumerate(CATS[i]):
            if c != 'no': filas.append([nom(i), nom(c), *(pm(P[i][g, a], E[g, j, a]) for g in range(k))])
    return filas

def tabla_margenes(base, err):
    cats = [(v, c) for v in COVARIABLES for c in COVARIABLES[v]]
    return [[nom(v), nom(c), *(pm(x, e) for x, e in zip(m, n))] for (v, c), m, n in zip(cats, base['marg'], err['marg']) if v != 'trimestre']

def tabla_trimestres(base, err): return [[t, *(pm(x, e, 1) for x, e in zip(a, b))] for t, a, b in zip(COVARIABLES['trimestre'], base['trim'], err['trim'])]

def tabla_seleccion(sel, k):
    filas, antes = [], None
    for r in sel:
        par, v = max(r['res'].items(), key=lambda z: z[1])
        mejora = '' if antes is None else f"{f(1000 * (r['cv'] - antes).mean())} ({f(1000 * (r['cv'] - antes).min())} a {f(1000 * (r['cv'] - antes).max())})"
        filas.append([f"**{r['k']}**" if r['k'] == k else r['k'], r['q'], f(r['ll'], 0), f(r['bic'], 0), mejora, f(r['menor']), '' if r['k'] == 1 else f(r['entropia'], 2), f(100 * r['rep'], 0), f"{f(v, 2)} ({nom(par[0])} con {nom(par[1])})"]); antes = r['cv']
    return filas

def cifras(base, err):
    # Valor y margen de error, para modelos.json
    par = lambda x, e: np.stack([x, e], -1)
    return {'tam': par(base['tam'], err['tam']), 'trim': par(base['trim'], err['trim']), 'marg': par(base['marg'], err['marg'])[:-len(COVARIABLES['trimestre'])]}

def detalle(y, ind, X, w):
    # Una solución completa. Certeza: probabilidad media de la clase asignada y porcentaje con 0,80 o más
    P, E, a = perfil(y['base']['par'], ind), y['err']['pis'].reshape(len(y['base']['tam']), len(ind), -1), y['post'].argmax(1); c = y['post'] * w[:, None]
    return {**cifras(y['base'], y['err']), 'perfil': {i: np.stack([P[i], E[:, j, :len(CATS[i])]], -1).transpose(1, 0, 2) for j, i in enumerate(ind)},
            'canales': {i: c[X[:, IND.index(i)] == 0].sum(0) / c.sum(0) for i in IND if i not in ind},
            'certeza': [[float(np.average(v[a == g], weights=w[a == g])) if (a == g).any() else None for g in range(c.shape[1])] for v in (y['post'].max(1), y['post'].max(1) >= .8)],
            'certezaTotal': [float(np.average(v, weights=w)) for v in (y['post'].max(1), y['post'].max(1) >= .8)], 'var': y['var']}

def redondear(x):
    # Pasa a listas y redondea a diez decimales; lo que no existe queda vacío
    if isinstance(x, dict): return {str(k): redondear(v) for k, v in x.items()}
    if isinstance(x, (list, tuple, np.ndarray)): return [redondear(v) for v in x]
    if isinstance(x, (float, np.floating)): return round(float(x), 10) if np.isfinite(x) else None
    return x.item() if isinstance(x, np.generic) else x

def main():
    filas = leer('desocupado', (*IND, *PERSONALES, 'meses_min', 'meses_max')); completar(filas)
    w = np.array([x['fact_cal'] for x in filas]); w /= w.mean(); cong = [x['conglomerado'] for x in filas]
    pot = [x for x in leer('potencial', ('razon_no_busca', 'tiempo_sin_trabajo', 'motivo_salida', 'estudia', *PERSONALES)) if x['razon_no_busca'] not in (None, 'busca_no_disponible')]; completar(pot)
    wp = np.array([x['fact_cal'] for x in pot]); wp /= wp.mean()
    peso = defaultdict(float)
    for x, y in zip(pot, wp): peso[x['razon_no_busca']] += y
    razones = sorted(peso, key=peso.get, reverse=True); s = np.array([razones.index(x['razon_no_busca']) for x in pot])
    d, sol, X = preparar(filas, w), {}, matriz(filas)
    with ProcessPoolExecutor(PROCESOS) as pool:
        for n, (ind, elegida, hasta) in DETALLE.items():
            Xi = matriz(filas, ind); U, inv = patrones(Xi); sel, alt = seleccion(pool, U, inv, w, cong, ind, MAX_CLASES if ind is IND else 6), {}
            for k in range(2, hasta + 1):
                par = sel[k - 1]['par']; var = variantes(pool, filas, w, k, ind)
                base, err = con_error(pool, {**d, 'U': U, 'inv': inv, 'par': par}); base['par'] = par
                alt[k] = {'base': base, 'err': err, 'post': posterior(par, U)[inv], 'var': {v: comparar(par, Xi, w, z) for v, z in var.items()}}
                print(n, k, 'listo', flush=True)
            sol[n] = {'ind': ind, 'k': elegida, 'sel': sel, 'alt': alt, **alt[elegida]}
        dp = {**preparar(pot, wp), 's': s}; bp, ep = con_error(pool, dp)
    t = [f"""# Modelos de personas sin trabajo, desde {DESDE}

Resultados para revisión interna. Todas las cifras usan los pesos de la encuesta. Lo que sigue a ± es el margen de error de 95%, con {REPLICAS} remuestreos de conglomerados dentro de cada estrato, lo que también considera a las personas entrevistadas más de una vez.

## Desocupados

{f(len(filas), 0)} registros. Las clases salen solo de las respuestas; las características personales se usan después.
"""]
    for n, z in sol.items():
        cab = [f'Clase {i + 1}' for i in range(z['k'])]
        t += [f"""
### {n}: {z['k']} clases

{'Sin los canales de búsqueda.' if z['ind'] is not IND else 'Con los ocho indicadores.'} Porcentaje de cada clase que da la respuesta. El motivo de salida se calcula entre quienes han trabajado.

""", md(['Variable', 'Respuesta', *cab], tabla_perfil(z['ind'], z['base'], z['err']))]
        if z['ind'] is not IND:
            c = z['post'] * w[:, None]
            t += ['\nCanales de búsqueda en cada clase, que no se usaron para definirla:\n\n', md(['Canal', *cab], [[nom(i), *(f(100 * c[X[:, IND.index(i)] == 0].sum(0)[g] / c[:, g].sum(), 0) for g in range(z['k']))] for i in IND if i not in z['ind']])]
        t += [f"""
**Número de clases.** La mejora es el aumento de la verosimilitud media en conglomerados no usados para estimar, multiplicado por mil, frente a una clase menos. Entre paréntesis, el menor y el mayor de los {PLIEGUES} grupos. El BIC supone casos independientes y aquí no lo son.

""", md(['Clases', 'Parámetros', 'Log-verosimilitud', 'BIC', 'Mejora', 'Clase menor, %', 'Entropía', '% de inicios que llegan', 'Mayor asociación restante (V)'], tabla_seleccion(z['sel'], z['k'])), """
**Robustez.** Acuerdo es el porcentaje que queda en la misma clase al reestimar. La diferencia es la mayor entre todas las respuestas, en puntos.

""", md(['Cambio', 'Acuerdo, %', *(f'Dif. máxima, {c.lower()}' for c in cab)], [[v, f(c['acuerdo'], 0), *(f(x, 0) for x in c['dif'])] for v, c in z['var'].items()]), """
**Tamaño por trimestre, %.**

""", md(['Trimestre', *cab], tabla_trimestres(z['base'], z['err'])), f"""
**Quién pertenece a cada clase.** Porcentaje esperado en cada clase si todos tuvieran esa característica y conservaran las demás. Usa {f(int(d['ok'].sum()), 0)} registros con todos los datos y controla por trimestre. Son asociaciones, no efectos causales.

""", md(['Característica', 'Categoría', *cab], tabla_margenes(z['base'], z['err']))]
    a, b = sol.values()
    m = (a['post'] * w[:, None]).T @ b['post']
    t += ['\n### Relación entre las dos soluciones\n\nCómo se reparte cada clase de la segunda solución entre las de la primera, en %.\n\n', md(['Segunda solución', *(f'Clase {i + 1} de trayectoria' for i in range(a['k']))], [[f'Clase {j + 1}', *(f(100 * x, 0) for x in m[:, j] / m[:, j].sum())] for j in range(b['k'])])]
    cab = [nom(x) for x in razones]
    desc = [('tiempo_sin_trabajo', CATS['tiempo_sin_trabajo']), ('motivo_salida', [*CATS['motivo_salida'], 'jubilacion']), ('estudia', ['si'])]
    def reparto(v, c):
        h, q = np.array([x[v] == c for x in pot]), np.array([x[v] is not None for x in pot])
        return [f(100 * wp[(s == g) & h].sum() / wp[(s == g) & q].sum(), 0) for g in range(len(razones))]
    t += [f"""
## Fuerza de trabajo potencial

{f(len(pot), 0)} registros. Los perfiles son las razones para no buscar trabajo, sin modelo de clases. Se dejó fuera a quienes buscaron pero no estaban disponibles.

""", md(['Variable', 'Respuesta', *cab], [['**Tamaño**', '', *(pm(x, e, 1) for x, e in zip(bp['tam'], ep['tam']))], *([nom(v), nom(c), *reparto(v, c)] for v, cs in desc for c in cs)]), '\n**Tamaño por trimestre, %.**\n\n', md(['Trimestre', *cab], tabla_trimestres(bp, ep)),
          f"\n**Quién da cada razón.** Se lee como la tabla equivalente de los desocupados. Usa {f(int(dp['ok'].sum()), 0)} registros con todos los datos.\n\n", md(['Característica', 'Categoría', *cab], tabla_margenes(bp, ep))]
    with open(MD, 'w', encoding='utf-8', newline='\n') as h: h.write(''.join(t))
    alternativas = {f'{i}-{k}': y['post'] for i, z in enumerate(sol.values()) for k, y in z['alt'].items()}
    sale = {'cats': CATS, 'covs': {v: c for v, c in COVARIABLES.items() if v != 'trimestre'}, 'trims': COVARIABLES['trimestre'], 'replicas': REPLICAS, 'casos': len(filas), 'casosPot': len(pot),
            'conjuntos': [{'nombre': n, 'ind': z['ind'], 'elegida': z['k'], 'total': {i: c[0] for i, c in perfil(z['sel'][0]['par'], z['ind']).items()},
                           'sel': [{**{q: r[q] for q in ('k', 'q', 'll', 'bic', 'cv', 'rep', 'entropia', 'menor')}, 'res': [[*q, v] for q, v in r['res'].items()]} for r in z['sel']],
                           'alt': {k: detalle(y, z['ind'], X, w) for k, y in z['alt'].items()}} for n, z in sol.items()],
            'cruces': {f'{a}|{b}': (alternativas[a] * w[:, None]).T @ alternativas[b] / w.sum() for a, b in combinations(alternativas, 2)},
            'potencial': {'razones': razones, **cifras(bp, ep), 'perfil': {v: [[float(wp[(s == g) & h].sum() / wp[(s == g) & q].sum()) for g in range(len(razones))] for c in cs for h, q in [(np.array([x[v] == c for x in pot]), np.array([x[v] is not None for x in pot]))]] for v, cs in desc},
                          'total': {v: [float(wp[h & q].sum() / wp[q].sum()) for c in cs for h, q in [(np.array([x[v] == c for x in pot]), np.array([x[v] is not None for x in pot]))]] for v, cs in desc}, 'cats': dict(desc)}}
    with open(JSON, 'w', encoding='utf-8', newline='\n') as h: json.dump(redondear(sale), h, ensure_ascii=False, separators=(',', ':'), allow_nan=False)
    print('Escritos', MD, 'y', JSON)

if __name__ == '__main__':
    main()

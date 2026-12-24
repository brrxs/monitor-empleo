# Perfilamiento: agrupa las comunas según sus condiciones de vida y describe el empleo de cada tipo.
# Escribe en perfilamiento/local: tipologia.csv (la usa modelos.py), tipologia.md y tipologia.json (todas las soluciones, para resultados.py).
import os
os.environ.setdefault('OMP_NUM_THREADS', '1')  # un hilo por proceso: el trabajo se reparte entre procesos
import csv, json, sqlite3
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
from sklearn.metrics import adjusted_rand_score
from sklearn.mixture import GaussianMixture

from construir import BD, LOCAL

CSV, MD, JSON = (os.path.join(LOCAL, 'tipologia.' + e) for e in ('csv', 'md', 'json'))
DESDE = '2025-01'
VARIABLES = {'pobreza_ingresos_2022': 'Pobreza por ingresos, %', 'pobreza_multidimensional_2022': 'Pobreza multidimensional, %', 'log_poblacion_2024': 'Población (media geométrica)',
             'prop_65_mas_2024': 'Personas de 65 años o más, %', 'prop_ingresos_propios_2024': 'Ingresos municipales propios, %'}
FORMAS = {'full': 'libre', 'tied': 'común', 'diag': 'diagonal', 'spherical': 'esférica'}
MIN_COMUNAS = 10  # corte propio: con menos comunas en un tipo no se informan sus cifras de la ENE
MARGEN_BIC = 30  # corte propio: dentro de este margen se elige la solución más estable
TIPOS = ['muy_pequenas_aisladas', 'urbanas_con_recursos', 'intermedias', 'pobres_envejecidas']  # de menor a mayor pobreza por ingresos
RAMAS = dict(zip('abcdefghijklmnopqrstu', ('Agricultura y pesca', 'Minería', 'Industria', 'Electricidad y gas', 'Agua y desechos', 'Construcción', 'Comercio', 'Transporte', 'Alojamiento y comidas',
             'Información y comunicaciones', 'Finanzas', 'Inmobiliarias', 'Servicios profesionales', 'Servicios administrativos', 'Administración pública', 'Enseñanza', 'Salud', 'Arte y recreación',
             'Otros servicios', 'Hogares como empleadores', 'Organismos extraterritoriales')))

def mezcla(z, k, forma, inicios, semilla=1):
    return GaussianMixture(k, covariance_type=forma, n_init=inicios, random_state=semilla, reg_covar=1e-3).fit(z)

def evaluar(args):
    # Estabilidad: índice de Rand ajustado (1 = mismos grupos) al remuestrear comunas y al quitar las extremas
    z, k, forma = args
    m = mezcla(z, k, forma, 30); g, azar, normal = m.predict(z), np.random.default_rng(1), (abs(z) < 3).all(1)
    rand = [adjusted_rand_score(g, mezcla(z[azar.integers(0, len(z), len(z))], k, forma, 5, b).predict(z)) for b in range(50)]
    orden = np.argsort(m.means_[:, 0])  # tipos de menor a mayor pobreza por ingresos
    return {'k': k, 'forma': forma, 'prob': m.predict_proba(z)[:, orden], 'bic': m.bic(z), 'menor': int(np.bincount(g, minlength=k).min()), 'estable': float(np.median(rand)),
            'sin_extremas': adjusted_rand_score(g[normal], mezcla(z[normal], k, forma, 30).predict(z[normal]))}

def f(x, d=1): return f'{x:,.{d}f}'.translate(str.maketrans(',.', '.,'))

def md(cabeza, filas):
    return '\n'.join('| ' + ' | '.join(map(str, r)) + ' |' for r in (cabeza, ['---'] * len(cabeza), *filas)) + '\n'

def razon(num, den):
    # Razón de totales y su error estándar, con la comuna como conglomerado
    r = num.sum() / den.sum()
    return 100 * r, 100 * np.sqrt(len(num) / (len(num) - 1) * ((num - r * den) ** 2).sum()) / den.sum()

def main():
    db = sqlite3.connect(Path(BD).as_uri() + '?mode=ro', uri=True); db.row_factory = sqlite3.Row
    todas = db.execute('SELECT * FROM comunas ORDER BY codigo_comuna').fetchall()
    com = [c for c in todas if all(c[v] is not None for v in VARIABLES)]
    x = np.array([[c[v] for v in VARIABLES] for c in com]); z = (x - x.mean(0)) / x.std(0)
    with ProcessPoolExecutor(8) as p: sol = list(p.map(evaluar, [(z, k, c) for k in range(7, 0, -1) for c in FORMAS]))
    sol.sort(key=lambda s: s['bic'])
    elegida = max((s for s in sol if s['bic'] <= sol[0]['bic'] + MARGEN_BIC), key=lambda s: s['estable'])
    if elegida['k'] != len(TIPOS): raise SystemExit(f"La solución elegida tiene {elegida['k']} tipos y hay {len(TIPOS)} nombres: revisar TIPOS")
    prob = elegida['prob']; g = prob.argmax(1)
    with open(CSV, 'w', encoding='utf-8', newline='') as a:
        w = csv.writer(a); w.writerow(('codigo_comuna', 'nombre_comuna', 'tipo', 'probabilidad'))
        w.writerows((c['codigo_comuna'], c['nombre_comuna'], TIPOS[t], round(p.max(), 4)) for c, t, p in zip(com, g, prob))

    pos = {c['codigo_comuna']: i for i, c in enumerate(com)}
    def leer(consulta, *a):
        d = defaultdict(lambda: np.zeros(len(com)))
        for r in db.execute(consulta, a):
            if r['codigo_comuna'] in pos:
                for k in r.keys()[1:]: d[k][pos[r['codigo_comuna']]] = r[k] or 0
        return d
    suma = lambda *cs: ', '.join(f'SUM({c}) {c}' for c in cs)
    ene = leer(f"SELECT codigo_comuna, {suma('n_edad_trabajar', 'edad_trabajar', 'ocupados', 'desocupados', 'potencial', 'n_desocupados', 'n_potencial')} FROM ene_comunal WHERE trimestre >= ? GROUP BY 1", DESDE)
    cen = leer('SELECT * FROM censo_comunal')
    sii = leer('SELECT codigo_comuna, SUM(trabajadores) trabajadores, SUM(CASE WHEN renta_neta_uf IS NOT NULL THEN trabajadores_por_meses END) meses, SUM(renta_neta_uf) renta FROM sii_comunal GROUP BY 1')
    T = range(len(TIPOS)); nombre = [t.replace('_', ' ').replace('pequenas', 'pequeñas') for t in TIPOS]
    ft, cft = ene['ocupados'] + ene['desocupados'], cen['ocupados'] + cen['desocupados']
    ramas = {r: cen['rama_' + r] for r in RAMAS}; total = sum(ramas.values())
    edad = cft + cen['fuera_fuerza']
    tasas = [('Desocupación, ENE', ene['desocupados'], ft), ('Participación laboral, ENE', ft, ene['edad_trabajar']), ('Fuerza de trabajo potencial, % de 15 años o más, ENE', ene['potencial'], ene['edad_trabajar']),
             ('Desocupación, censo 2024', cen['desocupados'], cft), ('Participación laboral, censo 2024', cft, edad), ('Independientes, % de ocupados, censo 2024', cen['independientes'], cen['ocupados'])]
    def explicado(y, peso, M):
        # Parte de las diferencias de y entre comunas que recogen las columnas de M, ponderada
        q = np.sqrt(peso); b = np.linalg.lstsq(M * q[:, None], y * q, rcond=None)[0]
        return 1 - (peso * (y - M @ b) ** 2).sum() / (peso * (y - np.average(y, weights=peso)) ** 2).sum()
    def explica_ambas(M): return [explicado(cen['desocupados'] / cft, cft, M), explicado(cft / edad, edad, M)]
    explica = explica_ambas(np.eye(len(T))[g])[0]
    fuera = [c['nombre_comuna'] for c in todas if c['codigo_comuna'] not in pos]
    dudosas = int((prob.max(1) < .8).sum())
    texto = [f'''# Tipología de comunas

Primer boceto. Agrupa {len(com)} comunas por pobreza, envejecimiento, tamaño y recursos municipales. El empleo no define los tipos: solo los describe. Quedan fuera {' y '.join(fuera)}, sin datos completos.

## Tipos

''', md(['', *nombre], [['Comunas', *(int((g == t).sum()) for t in T)],
        *([n, *(f(np.exp(x[g == t, j].mean()), 0) if v.startswith('log_') else f(x[g == t, j].mean() * (100 if v.startswith('prop_') else 1)) for t in T)] for j, (v, n) in enumerate(VARIABLES.items())),
        ['Las más pobladas', *(', '.join(com[i]['nombre_comuna'] for i in sorted(np.where(g == t)[0], key=lambda i: -com[i]['poblacion_2024'])[:4]) for t in T)]]),
        f'''
Las cifras son promedios simples entre comunas. {dudosas} comunas tienen una probabilidad menor que 0,80 de pertenecer a su tipo, así que los límites son graduales.

## Empleo por tipo

Porcentajes con su margen de error de 95%, que trata a cada comuna como una unidad. Las cifras de la ENE reúnen los trimestres desde {DESDE}.

''', md(['', *nombre], [
        *([n, *(f'{f(r)} ± {f(1.96 * e)}' for r, e in (razon(a[g == t], b[g == t]) for t in T))] for n, a, b in tasas),
        ['Desocupados entrevistados, ENE', *(f(ene['n_desocupados'][g == t].sum(), 0) for t in T)], ['Fuerza potencial entrevistada, ENE', *(f(ene['n_potencial'][g == t].sum(), 0) for t in T)],
        ['Asalariados formales por cada 100 ocupados residentes, SII y censo', *(f(100 * sii['trabajadores'][g == t].sum() / cen['ocupados'][g == t].sum(), 0) for t in T)],
        ['Renta neta mensual por asalariado, UF, SII', *(f(sii['renta'][g == t].sum() / sii['meses'][g == t].sum() / 12) for t in T)]]),
        f'''
El tipo explica el {f(100 * explica, 0)}% de las diferencias de desocupación entre comunas en el censo, ponderadas por su fuerza de trabajo.

El SII ubica a los trabajadores en el domicilio de la empresa, no donde trabajan. Por eso sus cifras quedan infladas donde hay casas matrices, y un asalariado con dos empleadores puede contarse dos veces.

## Ramas de actividad de los residentes, censo 2024

Porcentaje de los ocupados con rama conocida. Solo ramas que llegan a 5% en algún tipo.

''', md(['', *nombre], [[RAMAS[r], *(f(100 * v[g == t].sum() / total[g == t].sum()) for t in T)] for r, v in ramas.items() if max(v[g == t].sum() / total[g == t].sum() for t in T) >= .05]
        + [['*Ocupados con rama conocida*', *(f(100 * total[g == t].sum() / cen['ocupados'][g == t].sum()) for t in T)]]),
        f'''
## Cómo se eligió

Se compararon de 1 a 7 tipos con cuatro formas de covarianza. Entre las soluciones a {MARGEN_BIC} puntos o menos del mejor BIC se tomó la más estable. Ese margen es una regla propia. La estabilidad es el índice de Rand ajustado, donde 1 significa los mismos grupos.

''', md(['Tipos', 'Covarianza', 'BIC', 'Tipo más pequeño', 'Estabilidad al remuestrear', 'Estabilidad sin extremas'],
        [[('**' + str(s['k']) + '**' if s is elegida else s['k']), FORMAS[s['forma']], f(s['bic'], 0), s['menor'], f(s['estable'], 2), f(s['sin_extremas'], 2)] for s in sol[:12]])]
    with open(MD, 'w', encoding='utf-8', newline='\n') as a: a.write(''.join(texto))

    def describir(s):
        # Lo mismo que el informe, para cualquier solución
        g = s['prob'].argmax(1); G = [g == t for t in range(s['k'])]
        def tasa(n, a, b, h):
            if not h.any() or 'ENE' in n and h.sum() < MIN_COMUNAS: return None
            r, e = razon(a[h], b[h]) if h.sum() > 1 else (100 * a[h].sum() / b[h].sum(), None)
            return [r, None if e is None else 1.96 * e]
        return {**{q: s[q] for q in ('k', 'forma', 'bic', 'menor', 'estable', 'sin_extremas')}, 'dudosas': int((s['prob'].max(1) < .8).sum()), 'explica': explica_ambas(np.eye(s['k'])[g][:, [h.any() for h in G]]),
                'tipo': g.tolist(), 'prob': s['prob'].max(1).round(3).tolist(), 'media': [[float(x[h, j].mean()) if h.any() else None for h in G] for j in range(len(VARIABLES))],
                'tasas': [[tasa(n, a, b, h) for h in G] for n, a, b in tasas], 'entrevistas': [[int(ene[q][h].sum()) if h.sum() >= MIN_COMUNAS else None for h in G] for q in ('n_desocupados', 'n_potencial')],
                'formales': [100 * sii['trabajadores'][h].sum() / cen['ocupados'][h].sum() if h.any() else None for h in G], 'renta': [sii['renta'][h].sum() / sii['meses'][h].sum() / 12 if sii['meses'][h].sum() else None for h in G],
                'ramas': [[100 * v[h].sum() / total[h].sum() if h.any() else None for h in G] for v in ramas.values()]}
    pc = np.linalg.eigh(np.cov(z.T)); eje = pc[1][:, -1] * np.sign(pc[1][0, -1])
    sale = {'variables': list(VARIABLES.values()), 'elegida': [elegida['k'], elegida['forma']], 'nombres': nombre, 'formas': FORMAS, 'tasas': [n for n, _, _ in tasas], 'ramas': list(RAMAS.values()), 'minimo': MIN_COMUNAS, 'margen': MARGEN_BIC, 'ramasTotal': [100 * v.sum() / total.sum() for v in ramas.values()], 'fuera': fuera,
            'comunas': [[c['codigo_comuna'], c['nombre_comuna'], *(round(v, 4) for v in x[i].tolist()), round(100 * cen['desocupados'][i] / cft[i], 2), round(100 * cft[i] / edad[i], 2)] for i, c in enumerate(com)],
            'continuas': {'variables': explica_ambas(np.column_stack([np.ones(len(z)), z])), 'indice': explica_ambas(np.column_stack([np.ones(len(z)), z @ eje])), 'ejes': eje.tolist(), 'varianza': float(pc[0][-1] / pc[0].sum())},
            'soluciones': [describir(s) for s in sorted(sol, key=lambda s: (s['k'], s['bic']))]}
    with open(JSON, 'w', encoding='utf-8', newline='\n') as a: json.dump(json.loads(json.dumps(sale), parse_float=lambda v: round(float(v), 5)), a, ensure_ascii=False, separators=(',', ':'), allow_nan=False)
    print('Escritos', CSV, MD, 'y', JSON)

if __name__ == '__main__':
    main()

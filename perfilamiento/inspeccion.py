# Perfilamiento: escribe perfilamiento/local/inspeccion.html, una página para revisar los datos y los riesgos
# para los dos LCA. Solo lee la base y solo lleva a la página cifras agregadas, sin registros por persona.
import datetime as dt, json, math, os, sqlite3
from collections import Counter, defaultdict
from itertools import combinations
from pathlib import Path
from statistics import median

from construir import BD, INDICADORES, LOCAL, MAX_SIN_DATO, tramo_meses

SALIDA = os.path.join(LOCAL, 'inspeccion.html')
DEBILES = ('2024-01', '2024-04', '2024-07', '2024-10')  # trimestres donde más falta el tiempo sin trabajo
TIEMPO = ['menos_12_meses', '12_a_35_meses', '36_meses_o_mas', 'nunca_trabajo']
NO_APLICA = 'no_aplica'
SIN_MES, ATIPICO = 2023, 2020  # años de salida que no sirven para comparar: sin mes en el INE, y con la mayoría de las salidas al inicio de la pandemia
REGIONES = {'15': 'Arica y Parinacota', '01': 'Tarapacá', '02': 'Antofagasta', '03': 'Atacama', '04': 'Coquimbo', '05': 'Valparaíso',
            '13': 'Metropolitana', '06': "O'Higgins", '07': 'Maule', '16': 'Ñuble', '08': 'Biobío', '09': 'La Araucanía', '14': 'Los Ríos',
            '10': 'Los Lagos', '11': 'Aysén', '12': 'Magallanes'}  # de norte a sur
NOMBRES = {'razon_no_busca': 'razón de no buscar', 'motivo_salida': 'motivo de salida', 'canal_curriculum': 'canal currículum', '36_meses_o_mas': '36 meses o más',
           'nunca_trabajo': 'nunca trabajó', 'jubilacion': 'jubilación', 'jubilacion_renta': 'jubilación o renta', 'cuidado_familia': 'cuidado o familia',
           'renuncia_estudio_cuidado_salud': 'renuncia por estudio, cuidado o salud', 'espera_respuesta': 'espera de respuesta', 'si': 'sí',
           'menos_12_meses': 'menos de 12 meses', 'fin_contrato': 'fin de contrato', 'edad_tramo': 'edad', 'educacion': 'educación', 'region': 'región',
           'basica_o_menos': 'básica o menos', 'tecnica_o_ip': 'técnica o IP', '15_24': '15 a 24', '25_34': '25 a 34', '35_44': '35 a 44', '45_54': '45 a 54',
           '55_64': '55 a 64', '65_mas': '65 y más'}  # el resto solo cambia _ por espacio
# Cortes propios para la gravedad de cada riesgo: (alta, media). En los marcados con '<', lo grave es un valor bajo.
CORTES = {'nunca': (5, 1), 'debil': (.10, .20, '<'), 'fuerte': (.50, .30), 'indicadores': (4, 6, '<'), 'rara': (1, 5, '<'),
          'cambio': (20, 10), 'incompletos': (20, MAX_SIN_DATO), 'repetidas': (50, 10), 'pesos': (2, 1.5), 'celda': (50, 100, '<')}

def gravedad(k, v):
    alta, media, *bajo = CORTES[k]
    return 'alta' if (v < alta if bajo else v >= alta) else 'media' if (v < media if bajo else v >= media) else 'baja'

def cramer(t):
    # t: {(fila, columna): peso}
    fila, col = Counter(), Counter()
    for (a, b), w in t.items(): fila[a] += w; col[b] += w
    n = sum(fila.values())
    chi = sum((t.get((a, b), 0) - (e := fila[a] * col[b] / n)) ** 2 / e for a in fila for b in col)
    return math.sqrt(chi / n / (min(len(fila), len(col)) - 1))

def grupo(db, g, trims):
    ind = INDICADORES[g]
    # El motivo no existe para quien nunca trabajó: 'no_aplica' lo separa de un dato que falta
    cols = ', '.join(f"CASE WHEN tiempo_sin_trabajo = 'nunca_trabajo' THEN '{NO_APLICA}' ELSE {i} END" if i == 'motivo_salida' else i for i in ind)
    filas = db.execute(f"SELECT trimestre, id_persona, region, fact_cal, ine_e13 = '1', {cols} FROM personas WHERE grupo = ?", (g,)).fetchall()
    n, pos = Counter(), {t: k for k, t in enumerate(trims)}
    completos, veces, region, patron, pares, peso, peso_completos = Counter(), Counter(), Counter(), Counter(), defaultdict(Counter), Counter(), Counter()
    casos_par, serie, falta, base = defaultdict(Counter), {i: defaultdict(lambda: [0] * len(trims)) for i in ind}, defaultdict(Counter), defaultdict(Counter)
    for t, p, r, w, trabajo, *v in filas:
        n[t] += 1; peso[t] += w; veces[p] += 1; region[r, t] += 1
        for i, x in zip(ind, v):
            if i != 'motivo_salida' or trabajo:
                base[i][t] += 1; falta[i][t] += x is None
            if x not in (None, NO_APLICA): serie[i][x][pos[t]] += w
        for (i, a), (j, b) in combinations(zip(ind, v), 2):
            if a is not None and b is not None: pares[i, j][a, b] += w; casos_par[i, j][a] += 1
        if None not in v: completos[t] += 1; peso_completos[t] += w; patron[tuple(v)] += 1
    dist = {}
    for i in ind:
        tot = {c: sum(s) for c, s in serie[i].items()}
        orden = TIEMPO if i == 'tiempo_sin_trabajo' else sorted(tot, key=tot.get, reverse=True)
        por = [sum(s[k] for s in serie[i].values()) for k in range(len(trims))]
        dist[i] = [{'cat': c, 'total': 100 * tot[c] / sum(tot.values()), 'serie': [round(100 * x / y, 2) for x, y in zip(serie[i][c], por)]} for c in orden]
    tablas = []
    for (i, j), t in pares.items():
        fs, cs = ([d['cat'] for d in dist[x]] + ([NO_APLICA] if x == 'motivo_salida' else []) for x in (i, j))
        suma = {a: sum(t[a, b] for b in cs) for a in fs}
        tablas.append({'a': i, 'b': j, 'v': cramer(t), 'columnas': cs,
                       'filas': [{'cat': a, 'n': casos_par[i, j][a], 'pct': [round(100 * t[a, b] / suma[a], 1) for b in cs]} for a in fs]})
    # Categorías por indicador, sin 'no_aplica'. Una persona que nunca trabajó aporta una sola combinación de tiempo y motivo
    k = {i: len(dist[i]) for i in ind}
    otros = math.prod(c for i, c in k.items() if i not in ('tiempo_sin_trabajo', 'motivo_salida'))
    posibles, por_clase = otros * ((k['tiempo_sin_trabajo'] - 1) * k['motivo_salida'] + 1), sum(c - 1 for c in k.values())
    w = sorted(f[3] for f in filas)
    deff = len(w) * sum(x * x for x in w) / sum(w) ** 2
    d = {'ind': ind, 'casos': [n[t] for t in trims], 'personas': len(veces), 'completos': [100 * completos[t] / n[t] for t in trims],
         'completosTotal': 100 * completos.total() / len(filas), 'completosPond': [100 * peso_completos[t] / peso[t] for t in trims],
         'completosPondTotal': 100 * peso_completos.total() / peso.total(), 'falta': {i: [100 * falta[i][t] / base[i][t] for t in trims] for i in ind},
         'dist': dist, 'pares': tablas, 'patrones': [{'v': p, 'pct': 100 * c / completos.total(), 'n': c} for p, c in patron.most_common(10)],
         'observadas': len(patron), 'raras': sum(c < 5 for c in patron.values()), 'posibles': posibles, 'porClase': por_clase, 'maxClases': posibles // (por_clase + 1),
         'region': {r: [region[r, t] for t in trims] for r in REGIONES}, 'veces': sorted(Counter(veces.values()).items()),
         'pesos': {'min': w[0], 'mediana': median(w), 'max': w[-1], 'deff': deff, 'efectivos': len(w) / deff}}
    d['sesgo'] = sesgo(db, g, trims)
    d['riesgos'] = riesgos(d, trims)
    return d

def pct(c): return [100 * c[b] / sum(c.values()) for b in TIEMPO]

def estimar(sabido, dudoso, donantes, anios, solo=None):
    # Reparte los casos dudosos entre sus tramos posibles, como los de otros años con mes conocido. Sin comparables, según lo ya repartido.
    # solo: único año de comparación para las salidas de 2023
    e, resto = Counter(sabido), Counter()
    for (clave, posibles), w in dudoso.items():
        c = sum((donantes[clave][a] for a in ([solo] if solo and clave[0] else anios)), Counter()) if clave else None
        if c:
            for b in posibles: e[b] += w * c[b] / c.total()
        else: resto[posibles] += w
    base = Counter(e)
    for posibles, w in resto.items():
        for b in posibles: e[b] += w * base[b] / sum(base[x] for x in posibles)
    return e

def sesgo(db, g, trims):
    # Cuánto se aleja la distribución del tiempo sin trabajo por los casos que no se pueden clasificar
    otros = [i for i in INDICADORES[g] if i != 'tiempo_sin_trabajo']
    desc = otros + ['sexo', 'edad_tramo', 'educacion', 'region']
    n, sabido, dudoso, celda = (defaultdict(Counter) for _ in range(4))
    donantes, comp, salida, prueba = defaultdict(lambda: defaultdict(Counter)), defaultdict(Counter), defaultdict(Counter), {}
    anios = sorted({int(t[:4]) for t in trims})
    for t, w, b, lo, hi, e13, a, m, *v in db.execute(f"SELECT trimestre, fact_cal, tiempo_sin_trabajo, meses_min, meses_max, ine_e13, ine_e21_ano, ine_e21_mes, {', '.join(desc)} FROM personas WHERE grupo = ?", (g,)):
        x, anio, a, m = dict(zip(desc, v)), int(t[:4]), int(a or 9999), int(m or 99)
        atras, con_mes, fila = anio - a, lo is not None and m <= 12, (x['sexo'], x['edad_tramo'])
        celda[t][fila] += w; salida[t]['n'] += 1
        if b: n[t][b] += 1; sabido[t][b] += w; celda[t][fila, b] += w
        else:
            # clave: ¿se sabe que no fue enero ni febrero?, años desde la salida y mes de la entrevista
            clave = lo is not None and (a == SIN_MES, atras, hi + (3 if a == SIN_MES else 1) - 12 * atras)
            dudoso[t][clave, tuple(dict.fromkeys((tramo_meses(lo), tramo_meses(hi)))) if clave else tuple(TIEMPO[:3] if e13 == '1' else TIEMPO)] += w
        if a == SIN_MES: salida[t]['todos'] += 1; salida[t]['sin'] += not b
        if t in DEBILES:
            for i, c in x.items():
                if c is not None: comp[i][c, 'todos'] += w; comp[i][c, 'con'] += w * bool(b)
        mes = con_mes and lo + m - 12 * atras
        if con_mes and a not in (SIN_MES, ATIPICO):
            for desde in {False, m >= 3}: donantes[desde, atras, mes][anio][b] += w
        # Prueba: se borra el mes, como en las salidas de 2023, donde sí se conoce
        for k in (1, 3):
            if b and anio - k != SIN_MES:
                p = prueba.setdefault((k, t), {'real': Counter(), 'sabido': Counter(), 'dudoso': Counter(), 'v': defaultdict(lambda: (Counter(), Counter()))})
                extremos = tramo_meses(mes + 12 * k - 12), tramo_meses(mes + 12 * k - 3)
                borrado = con_mes and atras == k and m >= 3 and extremos[0] != extremos[1]
                p['real'][b] += w
                if borrado: p['dudoso'][(True, k, mes), extremos] += w
                else: p['sabido'][b] += w
                for i in otros:
                    if x[i] is not None:
                        p['v'][i][0][b, x[i]] += w
                        if not borrado: p['v'][i][1][b, x[i]] += w
    def periodo(ts):
        s, casos, e, ajuste, tope = Counter(), Counter(), Counter(), Counter(), Counter()
        for t in ts:
            s += sabido[t]; casos += n[t]; e += estimar(sabido[t], dudoso[t], donantes, anios)
            for (_, posibles), w in dudoso[t].items():
                for b in posibles: tope[b] += w
            for f, w in celda[t].items():
                if f[1] not in TIEMPO:
                    con = {b: celda[t][f, b] for b in TIEMPO}
                    for b in TIEMPO: ajuste[b] += w * con[b] / sum(con.values())
        total = sum(sum(sabido[t].values()) + sum(dudoso[t].values()) for t in ts)
        # La misma estimación con cada año de comparación por separado, si tiene casos para todas las salidas de 2023
        claves = {c for t in ts for c, _ in dudoso[t] if c and c[0]}
        solos = [pct(estimar(sabido[ts[0]], dudoso[ts[0]], donantes, anios, y)) for y in anios if all(donantes[c][y] for c in claves)] if len(ts) == 1 and claves else []
        return [{'cat': b, 'simple': q, 'pond': p, 'ajuste': j, 'est': z, 'min': 100 * s[b] / total, 'max': 100 * (s[b] + tope[b]) / total,
                 'anios': [min(x[k] for x in solos), max(x[k] for x in solos)] if len(solos) > 1 else None}
                for k, (b, q, p, j, z) in enumerate(zip(TIEMPO, pct(casos), pct(s), pct(ajuste), pct(e)))]
    pruebas = []
    for (k, t), p in sorted(prueba.items()):
        real, est = pct(p['real']), pct(estimar(p['sabido'], p['dudoso'], donantes, [a for a in anios if a != int(t[:4])]))
        if p['dudoso']: pruebas.append({'k': k, 't': t, 'atipico': int(t[:4]) - k == ATIPICO, 'sesgo': [x - y for x, y in zip(pct(p['sabido']), real)], 'error': [x - y for x, y in zip(est, real)],
                                        'v': [cramer(p['v'][i][1]) - cramer(p['v'][i][0]) for i in otros]})
    fuera = {}
    for i, c in comp.items():
        a, b = (sum(w for (_, z), w in c.items() if z == q) for q in ('todos', 'con'))
        cats = list(REGIONES) if i == 'region' else sorted({x for x, _ in c})
        fuera[i] = [{'cat': REGIONES.get(x, x), 'sin': 100 * (1 - c[x, 'con'] / c[x, 'todos']), 'todos': 100 * c[x, 'todos'] / a, 'cambio': 100 * c[x, 'con'] / b - 100 * c[x, 'todos'] / a} for x in cats]
    return {'periodos': {t: periodo([t]) for t in trims} | {'todos': periodo(trims)}, 'fuera': fuera, 'otros': otros, 'pruebas': pruebas,
            'salida': {t: [100 * c['sin'] / c['todos'], 100 * c['sin'] / c['n']] for t, c in salida.items() if c['sin']}}

def riesgos(d, trims):
    f = lambda x, dec=0: f'{x:,.{dec}f}'.translate(str.maketrans(',.', '.,'))
    nom = lambda s: NOMBRES.get(s, s.replace('_', ' '))
    mecanico = lambda p: {p['a'], p['b']} == {'tiempo_sin_trabajo', 'motivo_salida'}
    nunca = next(c['total'] for c in d['dist']['tiempo_sin_trabajo'] if c['cat'] == 'nunca_trabajo')
    vm = next(p['v'] for p in d['pares'] if mecanico(p))
    pares = sorted((p for p in d['pares'] if not mecanico(p)), key=lambda p: -p['v'])
    med, top = median(p['v'] for p in pares), pares[0]
    cats = [(c['total'], i, c['cat'], max(c['serie']) - min(c['serie']), min(c['serie']), max(c['serie'])) for i in d['ind'] for c in d['dist'][i]]
    rara, cambio = sorted(c for c in cats if c[0] < 5), max(cats, key=lambda c: c[3])
    peor = min(range(len(trims)), key=lambda k: d['completos'][k])
    rep = 100 * sum(c for v, c in d['veces'] if v > 1) / d['personas']
    celda, r, t = min((x, r, t) for r, xs in d['region'].items() for x, t in zip(xs, trims))
    ni, s = len(d['ind']), d['sesgo']
    vuelve = [x for t, x in s['salida'].items() if t[:4] == '2026']
    desvio, td, xd = max(((abs(x['pond'] - x['est']), t, x) for t in DEBILES for x in s['periodos'][t]), key=lambda z: z[0])
    return sorted([{'riesgo': a, 'gravedad': gravedad(k, v), 'evidencia': e, 'hacer': h} for a, k, v, e, h in (
        ('Quien nunca trabajó no tiene motivo de salida', 'nunca', nunca,
         f'Es el {f(nunca, 1)}% del grupo. Si «no aplica» se cuenta como una respuesta más, el tiempo y el motivo quedan ligados por construcción (V de {f(vm, 2)}) y el modelo tendería a formar una clase solo con esas personas.',
         'Dejar el motivo vacío en esos casos, como ya está en la base, y usar un paquete que estime con respuestas incompletas. Comparar con un modelo sin quienes nunca trabajaron.'),
        ('Poca asociación entre los indicadores', 'debil', med,
         f'La V mediana es de {f(med, 2)}, sin contar el tiempo sin trabajo con el motivo de salida. {sum(p["v"] < .1 for p in pares)} de {len(pares)} pares están bajo 0,10. Las clases existen para explicar asociaciones, y aquí ' + ('hay pocas que explicar.' if med < .1 else 'las hay.'),
         'Partir por el modelo de una clase y exigir que las demás soluciones lo mejoren con claridad. Revisar la separación entre clases antes de interpretarlas.'),
        ('Pares que pueden seguir asociados dentro de las clases', 'fuerte', top['v'],
         f'El par más asociado es {nom(top["a"])} con {nom(top["b"])}, con una V de {f(top["v"], 2)}. Solo se sabrá si es un problema después de estimar.',
         'Revisar los residuos de cada par. Si uno sigue asociado, permitir esa dependencia o unir las dos variables.'),
        ('Pocos indicadores para distinguir clases', 'indicadores', ni,
         f'Son {ni} indicadores y {f(d["posibles"])} combinaciones posibles. Por aritmética, el máximo es de {f(d["maxClases"])} clases.' + (f' Con cinco clases ya se usa el {f(100 * (4 + 5 * d["porClase"]) / (d["posibles"] - 1))}% de los grados de libertad, lo que deja poco margen para evaluar el ajuste.' if ni < 4 else ' En la práctica no es un límite.'),
         'Comparar pocas clases, repetir la estimación con muchos valores de partida y comprobar que se llegue a la misma solución.' if ni < 6 else 'Usar muchos valores de partida y comprobar que se llegue a la misma solución.'),
        ('Categorías con muy pocos casos', 'rara', min(c[0] for c in cats),
         ('Bajo 5%: ' + ', '.join(f'{nom(c[2])} ({f(c[0], 1)}%)' for c in rara) + '.') if rara else 'Ninguna categoría está bajo 5%.',
         'Unirlas a otra categoría cercana si producen probabilidades de 0 o 1 en alguna clase.'),
        ('Categorías que cambian mucho en el tiempo', 'cambio', cambio[3],
         f'La que más varía es {nom(cambio[2])}, en {nom(cambio[1])}: entre {f(cambio[4], 1)}% y {f(cambio[5], 1)}% según el trimestre.',
         'Probar si las clases significan lo mismo en todos los trimestres antes de comparar sus tamaños.'),
        ('Casos incompletos concentrados en 2024', 'incompletos', 100 - d['completos'][peor],
         f'En {trims[peor]} falta algún indicador en el {f(100 - d["completos"][peor], 1)}% de los casos, y en el {f(100 - d["completosPond"][peor], 1)}% con pesos, por lo que ponderar no lo corrige. La falta no es al azar. En {td}, {nom(xd["cat"])} figura con {f(xd["pond"], 1)}% y se estima en {f(xd["est"], 1)}%. En 2026 vuelve a faltar para quienes salieron en 2023, hasta un {f(max(x[1] for x in vuelve), 1)}% del grupo.',
         'No descartar los casos incompletos. Probar imputación múltiple de los tramos dudosos y contrastar con un modelo sin 2024-01 a 2024-10 ni los trimestres de 2026.'),
        ('Personas entrevistadas más de una vez', 'repetidas', rep,
         f'El {f(rep, 1)}% de las personas aparece en más de un trimestre dentro de este grupo.',
         'Calcular los errores estándar agrupando al menos por persona. Los conglomerados de la muestra también importan.'),
        ('Pesos muy desiguales', 'pesos', d['pesos']['deff'],
         f'Solo por los pesos, los {f(sum(d["casos"]))} registros equivalen a unos {f(d["pesos"]["efectivos"])} (efecto de diseño de {f(d["pesos"]["deff"], 1)}).',
         'Usar los pesos al estimar. No interpretar los criterios de ajuste como si todos los registros fueran independientes.'),
        ('Pocos casos por región y trimestre', 'celda', celda,
         f'El mínimo es de {celda} casos, en {REGIONES[r]}, {t}. Hay {sum(x < 100 for xs in d["region"].values() for x in xs)} de {len(trims) * len(REGIONES)} celdas con menos de 100.',
         'Unir trimestres o regiones antes de publicar la proporción de cada clase.'))], key=lambda x: ('alta', 'media', 'baja').index(x['gravedad']))

def main():
    db = sqlite3.connect(Path(BD).as_uri() + '?mode=ro', uri=True)
    trims = [t for t, in db.execute('SELECT DISTINCT trimestre FROM personas ORDER BY 1')]
    d = {'trims': trims, 'debiles': DEBILES, 'regiones': list(REGIONES.items()), 'cortes': CORTES, 'nombres': NOMBRES, 'grupos': {g: grupo(db, g, trims) for g in INDICADORES},
         'base': dt.datetime.fromtimestamp(os.path.getmtime(BD)).strftime('%d-%m-%Y %H:%M')}
    db.close()
    datos = json.dumps(d, ensure_ascii=False, separators=(',', ':')).replace('<', '\\u003c')
    with open(SALIDA, 'w', encoding='utf-8', newline='\n') as f: f.write(PAGINA.replace('__DATOS__', datos))
    print('Página:', SALIDA)

PAGINA = r'''<!DOCTYPE html>
<html lang="es">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Inspección de datos para el perfilamiento</title>
<style>
:root{color-scheme:light;--plano:#f9f9f9;--sup:#fff;--tinta:#191919;--tinta2:#666;--linea:#e7e7e7;--eje:#c2c2c2;--serie:#257de0;--serie2:#f47230;--sombra:#f1f1f1;
 --r0:#cce3fd;--r1:#9dc8f7;--r2:#6aabf1;--r3:#2370cd;--r4:#1757ac;--r5:#0e3d7e;--claro:#191919;--oscuro:#fff}
@media (prefers-color-scheme:dark){:root{color-scheme:dark;--plano:#0b0b0b;--sup:#191919;--tinta:#efefef;--tinta2:#9c9c9c;--linea:#303030;--eje:#474747;--serie:#338ced;--serie2:#e76624;--sombra:#262626;
 --r0:#0e3d7e;--r1:#1757ac;--r2:#2370cd;--r3:#6aabf1;--r4:#9dc8f7;--r5:#cce3fd;--claro:#fff;--oscuro:#0b0b0b}}
*{box-sizing:border-box}
body{margin:0;background:var(--plano);color:var(--tinta);font:16px/1.5 system-ui,-apple-system,"Segoe UI",sans-serif}
main,header>div,.barra>div{max-width:1180px;margin:0 auto;padding:0 20px}
header{padding:28px 0 12px}
h1{font-size:28px;line-height:1.2;margin:0 0 6px}
h2{font-size:20px;margin:0 0 6px}
p{margin:0 0 12px;max-width:75ch}
.nota,header p{color:var(--tinta2);font-size:14px}
.barra{position:sticky;top:0;z-index:5;background:var(--plano);border-bottom:1px solid var(--linea);padding:10px 0}
.barra>div{display:flex;flex-wrap:wrap;gap:8px 20px;align-items:center}
fieldset{border:0;margin:0;padding:0;display:flex;gap:6px;flex-wrap:wrap}
fieldset label{cursor:pointer}
fieldset input{position:absolute;opacity:0}
fieldset span{display:block;padding:6px 14px;border:1px solid var(--eje);border-radius:6px;background:var(--sup);font-size:15px}
fieldset input:checked+span{background:var(--tinta);color:var(--plano);border-color:var(--tinta)}
fieldset input:focus-visible+span,button:focus-visible,select:focus-visible,.rueda:focus-visible{outline:2px solid var(--serie);outline-offset:2px}
nav{display:flex;flex-wrap:wrap;gap:2px 14px;font-size:14px}
a{color:inherit}
section{background:var(--sup);border:1px solid var(--linea);border-radius:8px;padding:20px;margin:16px 0;scroll-margin-top:110px}
.cifras{display:grid;grid-template-columns:repeat(auto-fit,minmax(160px,1fr));gap:16px;margin:0}
.cifras dt{color:var(--tinta2);font-size:14px}
.cifras dd{margin:0;font-size:28px;font-weight:600;line-height:1.2}
.rueda{overflow-x:auto}
table{border-collapse:collapse;font-size:13px;font-variant-numeric:tabular-nums}
caption{text-align:left;color:var(--tinta2);font-size:14px;padding-bottom:6px}
th,td{padding:5px 8px;text-align:right;border-bottom:1px solid var(--linea);white-space:nowrap}
th{font-weight:600}
th[scope=row],th.izq,td.izq{text-align:left}
.riesgos{width:100%;font-size:14px}
.riesgos th,.riesgos td{white-space:normal;text-align:left;vertical-align:top;padding:10px 12px 10px 0}
.riesgos th[scope=row]{width:22%}.riesgos td:nth-child(2){width:84px;white-space:nowrap}
.g{display:inline-block;width:18px;font-weight:700}
.g.alta{color:#dc3c3d}.g.media{color:#b06f00}.g.baja{color:#0aac23}
@media (prefers-color-scheme:dark){.g.media{color:#fbb315}.g.alta{color:#eb6263}}
.calor{border-collapse:separate;border-spacing:2px}
.calor th,.calor td{border:0}
.calor td{border-radius:3px;text-align:center;padding:4px 5px;min-width:34px}
.calor thead th{text-align:center;color:var(--tinta2);font-weight:500}
.calor th[scope=row]{position:sticky;left:0;background:var(--sup);font-weight:500;padding-right:10px}
.c0,.c1,.c2{color:var(--claro)}.c3,.c4,.c5{color:var(--oscuro)}
.c0{background:var(--r0)}.c1{background:var(--r1)}.c2{background:var(--r2)}.c3{background:var(--r3)}.c4{background:var(--r4)}.c5{background:var(--r5)}
.calor button{font:inherit;color:inherit;background:none;border:0;padding:8px 6px;margin:-4px -5px;width:calc(100% + 10px);cursor:pointer;border-radius:3px}
.calor button[aria-pressed=true]{box-shadow:0 0 0 2px var(--sup),0 0 0 4px var(--tinta)}
.vert thead th{white-space:normal;max-width:92px;vertical-align:bottom;line-height:1.25}
.clave{display:flex;flex-wrap:wrap;gap:4px 12px;font-size:13px;color:var(--tinta2);margin:10px 0 0}
.clave i{display:inline-block;width:14px;height:14px;border-radius:3px;vertical-align:-2px;margin-right:5px}
.multi{display:grid;grid-template-columns:repeat(auto-fill,minmax(250px,1fr));gap:18px;margin:14px 0}
.multi h3{font-size:14px;margin:0}
.multi .nota{margin:0;font-size:13px}
svg{display:block;width:100%;height:auto;overflow:visible}
svg text{fill:var(--tinta2);font-size:11px}
select{font:inherit;font-size:15px;padding:5px 8px;border:1px solid var(--eje);border-radius:6px;background:var(--sup);color:var(--tinta);max-width:100%}
details{margin-top:12px;font-size:14px}summary{cursor:pointer}
.dos{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,420px),1fr));gap:24px}.dos>*{min-width:0}
h3{font-size:16px;margin:16px 0 6px}
.rango{max-width:760px;margin:12px 0}.rango svg{min-width:560px}.rango text{font-size:12px}.rango text.t{fill:var(--tinta);font-size:13px}
.clave .p{border-radius:50%;width:11px;height:11px}.clave .l{height:3px;width:18px;vertical-align:4px}
.barrita{display:inline-block;height:12px;background:var(--serie);border-radius:0 4px 4px 0;vertical-align:-1px}
#globo{position:fixed;pointer-events:none;background:var(--tinta);color:var(--plano);font-size:13px;padding:5px 9px;border-radius:5px;z-index:9;white-space:nowrap}
@media (max-width:700px){.barra{position:static}.riesgos,.riesgos tbody,.riesgos tr,.riesgos th,.riesgos td{display:block;width:auto!important}.riesgos thead{display:none}.riesgos th,.riesgos td{border:0;padding:2px 0}.riesgos tr{border-bottom:1px solid var(--linea);padding:12px 0}section{padding:16px}}
</style>
</head>
<body>
<header><div>
<h1>Inspección de datos para el perfilamiento</h1>
<p>Esta página permite revisar los indicadores de los dos modelos de clases latentes antes de estimarlos. Todavía no hay modelos: los riesgos se deducen de los datos. Base del <span id="base"></span>.</p>
</div></header>
<div class="barra"><div>
<fieldset aria-label="Grupo">
<label><input type="radio" name="g" value="desocupado" checked><span>Desocupados</span></label>
<label><input type="radio" name="g" value="potencial"><span>Fuerza de trabajo potencial</span></label>
</fieldset>
<nav aria-label="Secciones"><a href="#riesgos">Riesgos</a><a href="#falta">Datos faltantes</a><a href="#sesgo">Sesgo</a><a href="#tiempo">Distribución</a><a href="#asociaciones">Asociaciones</a><a href="#combinaciones">Clases posibles</a><a href="#muestra">Muestra</a></nav>
</div></div>
<main>
<section aria-label="Resumen"><dl class="cifras" id="cifras"></dl></section>

<section id="riesgos"><h2>Riesgos para el modelo</h2>
<p>La gravedad resume cuánto exige cada punto al estimar. No indica que el modelo vaya a fallar.</p>
<table class="riesgos"><thead><tr><th>Riesgo</th><th>Gravedad</th><th>Qué muestran los datos</th><th>Qué hacer al estimar</th></tr></thead><tbody id="tRiesgos"></tbody></table>
<details><summary>Cómo se asigna la gravedad</summary><p class="nota" style="margin-top:8px">Los cortes son reglas de trabajo propias, no estándares.</p><div class="rueda" id="cortes" tabindex="0"></div></details>
</section>

<section id="falta"><h2>Datos faltantes</h2>
<p>Porcentaje de casos sin dato, sin ponderar. En motivo de salida se consideran solo quienes han trabajado. La última fila indica en cuántos casos falta al menos un indicador.</p>
<div class="rueda" id="mFalta" tabindex="0" role="region" aria-label="Datos faltantes por trimestre"></div></section>

<section id="sesgo"><h2>Sesgo por datos incompletos</h2>
<p id="pCausa"></p>
<h3>¿Lo corrigen los pesos?</h3><p id="pPesos"></p>
<div id="gPesos" class="rango rueda" tabindex="0" role="region" aria-label="Casos incompletos por trimestre"></div>
<details><summary>Ver como tabla</summary><div class="rueda" id="tPesosFalta" tabindex="0"></div></details>
<h3>Cuánto se desvía el tiempo sin trabajo</h3>
<p>La barra marca los porcentajes posibles, según los meses que sí se conocen. La estimación reparte los casos dudosos como los de otros años: mismo grupo, mismo mes de entrevista y mismos años desde la salida, con el mes conocido.</p>
<label>Trimestre <select id="selSesgo"></select></label>
<div id="gRango" class="rango rueda" tabindex="0" role="region" aria-label="Tiempo sin trabajo por tramo"></div>
<div class="rueda vert" id="tRango" tabindex="0" role="region" aria-label="Tiempo sin trabajo según la forma de cálculo"></div>
<p class="nota" style="margin-top:8px">El sesgo es la diferencia entre lo ponderado y lo estimado, en puntos. La estimación supone que las salidas de 2023 se repartieron en el año como las de los años comparados, y que «no sabe» significa marzo a diciembre. Ninguno de los dos supuestos está confirmado por el INE.</p>
<h3>Quiénes quedan fuera en 2024</h3><p id="pFuera"></p>
<div class="rueda" id="tFuera" tabindex="0" role="region" aria-label="Cambio en la composición por variable"></div>
<details><summary>Ver todas las categorías</summary><div class="rueda" id="tFueraTodo" tabindex="0"></div></details>
<h3>Prueba con meses borrados</h3><p id="pPrueba"></p>
<div class="rueda" id="tPrueba" tabindex="0" role="region" aria-label="Resultado de la prueba"></div>
<p class="nota" style="margin-top:8px" id="pAtipico"></p>
<details><summary>Ver cada trimestre</summary><div class="rueda" id="tPruebaTodo" tabindex="0"></div></details></section>

<section id="tiempo"><h2>Distribución en el tiempo</h2>
<p>Porcentaje ponderado de cada categoría entre quienes tienen dato. La franja gris marca 2024-01 a 2024-10, donde falta más información sobre el tiempo sin trabajo.</p>
<label>Indicador <select id="sel"></select></label>
<div class="multi" id="multi"></div>
<details><summary>Ver como tabla</summary><div class="rueda" id="tDist" tabindex="0"></div></details></section>

<section id="asociaciones"><h2>Asociaciones entre indicadores</h2>
<p>La V de Cramér va de 0, sin asociación, a 1. Las clases deben explicar estas asociaciones. Si casi no las hay, no se justifican varias clases. Si un par sigue asociado dentro de las clases, el modelo está mal especificado, y eso solo se puede revisar después de estimar.</p>
<p class="nota">Cifras ponderadas. Quienes nunca trabajaron figuran con motivo de salida «no aplica», lo que eleva todas las asociaciones de esa variable. Al elegir un par se muestra su tabla.</p>
<div class="rueda" id="mV" tabindex="0" role="region" aria-label="V de Cramér por par"></div>
<div class="rueda" id="tPar" tabindex="0" role="region" aria-label="Tabla del par elegido" aria-live="polite" style="margin-top:18px"></div></section>

<section id="combinaciones"><h2>Combinaciones y número de clases</h2>
<p id="pComb"></p>
<h3>Las diez combinaciones más frecuentes</h3><div class="rueda" id="tPat" tabindex="0"></div>
<h3>Parámetros según el número de clases</h3><div class="rueda" id="tPar2" tabindex="0"></div>
<p class="nota" style="margin-top:8px">Es un límite superior, no un número recomendado. Tener grados de libertad es necesario, pero no asegura una solución única. El cálculo supone que el motivo queda vacío en quienes nunca trabajaron.</p></section>

<section id="muestra"><h2>Muestra</h2>
<p>Casos por región y trimestre, sin ponderar. Mientras menos casos, menos sostiene la celda una estimación propia.</p>
<div class="rueda" id="mReg" tabindex="0" role="region" aria-label="Casos por región y trimestre"></div>
<div class="dos"><div><h3>Trimestres en que aparece cada persona</h3><div id="tVeces"></div></div><div><h3>Pesos de la encuesta</h3><div id="tPesos"></div></div></div></section>
</main>
<div id="globo" hidden></div>
<script>
const D=__DATOS__;
const $=id=>document.getElementById(id), nom=s=>D.nombres[s]||s.replaceAll('_',' '), f=(x,d=0)=>x.toLocaleString('es-CL',{minimumFractionDigits:d,maximumFractionDigits:d,useGrouping:'always'});
const esc=s=>String(s).replace(/[&<>"]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]));
const T=D.trims, anos=[...new Set(T.map(t=>t.slice(0,4)))], trimestre=t=>'T'+((+t.slice(5)+2)/3);
const paso=(x,c)=>c.filter(k=>x>=k).length;
const CF=[1,3,6,10,20], CV=[.05,.1,.2,.3,.5], CN=[50,100,200,400,800];
const clave=(c,fmt)=>'<div class="clave">'+[...Array(6).keys()].map(k=>`<span><i class="c${k}"></i>${k==0?'menos de '+fmt(c[0]):k==5?fmt(c[4])+' o más':fmt(c[k-1])+' a '+fmt(c[k])}</span>`).join('')+'</div>';
const cabeza='<thead><tr><th></th>'+anos.map(a=>`<th scope="colgroup" colspan="${T.filter(t=>t.startsWith(a)).length}">${a}</th>`).join('')+'</tr><tr><th></th>'+T.map(t=>`<th scope="col" title="${t}">${trimestre(t)}</th>`).join('')+'</tr></thead>';
const calor=(filas,c,dec,uni)=>`<table class="calor">${cabeza}<tbody>`+filas.map(([n,v])=>`<tr><th scope="row">${esc(n)}</th>`+v.map((x,k)=>`<td class="c${paso(x,c)}" data-g="${esc(n)}, ${T[k]}: ${f(x,dec)}${uni}">${f(x,dec)}</td>`).join('')+'</tr>').join('')+'</tbody></table>';
let G, par;

function lineas(i){
  const c=G.dist[i], tope=Math.max(...c.flatMap(x=>x.serie)), max=[5,10,20,30,40,50,60,70,80,90,100].find(k=>k>=tope)||100;
  const W=260,H=120,L=30,B=100,R=8, x=k=>L+k*(W-L-R)/(T.length-1), y=v=>B-v/max*(B-8);
  const a=x(T.indexOf(D.debiles[0])-.5), b=x(T.indexOf(D.debiles.at(-1))+.5);
  $('multi').innerHTML=c.map((q,n)=>`<div><h3>${esc(nom(q.cat))}</h3><p class="nota">${f(q.total,1)}% en total, de ${f(Math.min(...q.serie),1)}% a ${f(Math.max(...q.serie),1)}%</p>
<svg viewBox="0 0 ${W} ${H}" data-n="${n}" role="img" aria-label="${esc(nom(q.cat))} por trimestre"><rect x="${a}" y="8" width="${b-a}" height="${B-8}" fill="var(--sombra)"/>
${[0,max/2,max].map(v=>`<line x1="${L}" x2="${W-R}" y1="${y(v)}" y2="${y(v)}" stroke="var(--${v?'linea':'eje'})"/><text x="${L-5}" y="${y(v)+4}" text-anchor="end">${f(v,v%1?1:0)}</text>`).join('')}
${anos.map(s=>`<text x="${x(T.findIndex(t=>t.startsWith(s)))}" y="${H-4}">${s}</text>`).join('')}
<polyline fill="none" stroke="var(--serie)" stroke-width="2" stroke-linejoin="round" points="${q.serie.map((v,k)=>x(k)+','+y(v)).join(' ')}"/>
<g class="cruz" visibility="hidden"><line y1="8" y2="${B}" stroke="var(--eje)"/><circle r="4" fill="var(--serie)" stroke="var(--sup)" stroke-width="2"/></g><rect width="${W}" height="${H}" fill="transparent"/></svg></div>`).join('');
  $('multi').querySelectorAll('svg').forEach(s=>{const q=c[s.dataset.n], g=s.querySelector('.cruz');
    s.onpointermove=e=>{const r=s.getBoundingClientRect(), k=Math.max(0,Math.min(T.length-1,Math.round(((e.clientX-r.left)/r.width*W-L)/(W-L-R)*(T.length-1))));
      g.setAttribute('visibility','visible');g.firstChild.setAttribute('x1',x(k));g.firstChild.setAttribute('x2',x(k));g.lastChild.setAttribute('cx',x(k));g.lastChild.setAttribute('cy',y(q.serie[k]));globo(e,`${T[k]}: ${f(q.serie[k],1)}%`)};
    s.onpointerleave=()=>{g.setAttribute('visibility','hidden');$('globo').hidden=true}});
  $('tDist').innerHTML='<table><thead><tr><th class="izq">Trimestre</th>'+c.map(q=>`<th>${esc(nom(q.cat))}</th>`).join('')+'</tr></thead><tbody>'+T.map((t,k)=>`<tr><th scope="row">${t}</th>${c.map(q=>`<td>${f(q.serie[k],1)}</td>`).join('')}</tr>`).join('')+'</tbody></table>';
}
const media=a=>a.reduce((x,y)=>x+y,0)/a.length, signo=(x,d=1)=>(+x.toFixed(d)>0?'+':'')+f(+x.toFixed(d)||0,d), TS=()=>G.dist.tiempo_sin_trabajo.map(c=>c.cat);
const tablaDe=(cab,filas)=>'<table><thead><tr>'+cab.map((c,k)=>`<th${k?'':' class="izq"'}>${esc(c)}</th>`).join('')+'</tr></thead><tbody>'+filas.map(q=>`<tr><th scope="row">${esc(q[0])}</th>${q.slice(1).map(v=>`<td>${v}</td>`).join('')}</tr>`).join('')+'</tbody></table>';
function sesgo(){
  const S=G.sesgo, sin=G.completos.map(x=>100-x), con=G.completosPond.map(x=>100-x), k=sin.indexOf(Math.max(...sin)), sal=Object.entries(S.salida), max=a=>a.reduce((x,y)=>y[1][0]>x[1][0]?y:x);
  const a24=max(sal.filter(([t])=>t<'2025')), a26=max(sal.filter(([t])=>t>'2026'));
  $('pCausa').textContent=`La mayor parte de lo que falta en 2024 tiene una sola causa: el INE registra como «no sabe» casi todos los meses de salida de 2023. En ${a24[0]} no se puede clasificar al ${f(a24[1][0])}% de quienes salieron ese año, y esos casos son el ${f(a24[1][1],1)}% del grupo. En ${a26[0]} ocurre de nuevo con el ${f(a26[1][0])}%, ahora porque no se sabe si llevan de 12 a 35 meses o 36 y más. Esos casos son el ${f(a26[1][1],1)}% del grupo.`;
  const d=Math.max(...sin.map((x,i)=>Math.abs(x-con[i]))), ds=con[k]-sin[k];
  $('pPesos').textContent=`${ds>-2?'No':'En parte'}. En ${T[k]} falta algún indicador en el ${f(sin[k],1)}% de los casos sin ponderar y en el ${f(con[k],1)}% con pesos. En el total pasa de ${f(100-G.completosTotal,1)}% a ${f(100-G.completosPondTotal,1)}%, y en ningún trimestre cambia más de ${f(Math.ceil(d*10)/10,1)} puntos. Los pesos corrigen a quién se entrevistó, no una respuesta que falta.`;
  const W=760,H=210,L=34,R=10,B=182, tope=Math.ceil(Math.max(...sin,...con)/5)*5, x=i=>L+i*(W-L-R)/(T.length-1), y=v=>B-v/tope*(B-10);
  const lin=(v,c)=>`<polyline fill="none" stroke="var(--${c})" stroke-width="2" stroke-linejoin="round" points="${v.map((q,i)=>x(i)+','+y(q)).join(' ')}"/>`;
  $('gPesos').innerHTML=`<div class="clave" style="margin:0 0 6px"><span><i class="l" style="background:var(--serie2)"></i>Sin ponderar</span><span><i class="l" style="background:var(--serie)"></i>Con pesos</span></div><svg viewBox="0 0 ${W} ${H}" role="img" aria-label="Porcentaje de casos incompletos por trimestre, sin ponderar y con pesos">${[...Array(tope/5+1).keys()].map(i=>`<line x1="${L}" x2="${W-R}" y1="${y(i*5)}" y2="${y(i*5)}" stroke="var(--${i?'linea':'eje'})"/><text x="${L-6}" y="${y(i*5)+4}" text-anchor="end">${i*5}%</text>`).join('')}${anos.map(s=>`<text x="${x(T.findIndex(t=>t.startsWith(s)))}" y="${H-8}">${s}</text>`).join('')}${lin(sin,'serie2')}${lin(con,'serie')}${T.map((t,i)=>`<rect x="${x(i)-(W-L-R)/(T.length-1)/2}" y="0" width="${(W-L-R)/(T.length-1)}" height="${B}" fill="transparent" data-g="${t}: ${f(sin[i],1)}% sin ponderar, ${f(con[i],1)}% con pesos"/>`).join('')}</svg>`;
  $('tPesosFalta').innerHTML=tablaDe(['Trimestre','Sin ponderar','Con pesos'],T.map((t,i)=>[t,f(sin[i],1),f(con[i],1)]));
  rango();
  const F=Object.entries(S.fuera).map(([i,c])=>[i,c,c.reduce((m,q)=>Math.abs(q.cambio)>Math.abs(m.cambio)?q:m)]), peor=F.reduce((m,q)=>Math.abs(q[2].cambio)>Math.abs(m[2].cambio)?q:m), va=(i,q)=>i=='region'?q.cat:nom(q.cat);
  $('pFuera').textContent=`Al descartar los casos sin tiempo sin trabajo de los cuatro trimestres de 2024, la composición del grupo cambia como máximo ${f(Math.abs(peor[2].cambio),1)} puntos (${nom(peor[0])}, ${va(peor[0],peor[2])}). Cifras ponderadas.`;
  $('tFuera').innerHTML=tablaDe(['Variable','% sin tiempo, menor y mayor','Mayor cambio, en puntos','Categoría'],F.map(([i,c,q])=>[nom(i),f(Math.min(...c.map(z=>z.sin)),1)+' a '+f(Math.max(...c.map(z=>z.sin)),1),signo(q.cambio),esc(va(i,q))]));
  $('tFueraTodo').innerHTML=tablaDe(['Categoría','% sin tiempo','% del grupo','Cambio, en puntos'],F.flatMap(([i,c])=>c.map(q=>[nom(i)+': '+va(i,q),f(q.sin,1),f(q.todos,1),signo(q.cambio)])));
  const N=S.pruebas.filter(p=>!p.atipico), abs=(P,q)=>media(P.flatMap(p=>p[q].slice(0,2).map(Math.abs))), uno=N.filter(p=>p.k==1), tres=N.filter(p=>p.k==3), v=Math.max(...N.flatMap(p=>p.v.map(Math.abs))), cota=Math.max(...N.flatMap(p=>p.error.map(Math.abs)));
  $('pPrueba').textContent=`Se borró el mes en años donde sí se conoce, para comparar con el valor real. Con salidas del año anterior, como en 2024, el sesgo medio de los dos tramos en duda es de ${f(abs(uno,'sesgo'),1)} puntos y baja a ${f(abs(uno,'error'),1)} con la estimación. El mayor error de la estimación es de ${f(cota,1)} puntos. Las asociaciones con el tiempo sin trabajo cambian poco: la V varía ${f(Math.ceil(v*100)/100,2)} o menos.`;
  const cab=['Prueba',...TS().map(nom)], par2=(P,b)=>`${f(media(P.map(p=>Math.abs(p.sesgo[b]))),1)} → ${f(media(P.map(p=>Math.abs(p.error[b]))),1)}`;
  $('tPrueba').innerHTML=tablaDe(cab,[['Salidas del año anterior, como en 2024',uno],['Salidas de tres años antes, como en 2026',tres]].map(([n,P])=>[n,...TS().map((_,b)=>par2(P,b))])).replace('<table>','<table><caption>Desviación media respecto del valor real, en puntos: solo con pesos → con la estimación.</caption>');
  const at=S.pruebas.filter(p=>p.atipico).reduce((m,p)=>Math.max(...p.error.map(Math.abs))>Math.max(...m.error.map(Math.abs))?p:m);
  $('pAtipico').textContent=`La estimación falla si el año tuvo un patrón de salidas distinto. Con las salidas de 2020, al inicio de la pandemia, el error llega a ${f(Math.max(...at.error.map(Math.abs)),1)} puntos en ${at.t}. Por eso ese año no se usa para comparar ni entra en los promedios.`;
  $('tPruebaTodo').innerHTML=tablaDe(['Trimestre y salidas',...TS().map(c=>nom(c)+': sesgo'),...TS().map(c=>nom(c)+': error'),'Mayor cambio en V'],S.pruebas.map(p=>[`${p.t}, salidas de ${+p.t.slice(0,4)-p.k}${p.atipico?' (atípico)':''}`,...p.sesgo.map(z=>signo(z)),...p.error.map(z=>signo(z)),signo(p.v.reduce((m,z)=>Math.abs(z)>Math.abs(m)?z:m),2)]));
}
function rango(){
  const t=$('selSesgo').value, P=G.sesgo.periodos[t], W=760,L=150,R=40,A=44, tope=Math.ceil(Math.max(...P.flatMap(p=>[p.max,p.pond,p.est]))/10)*10, x=v=>L+v/tope*(W-L-R), H=P.length*A+34, fuera=p=>p.pond<p.min-.05||p.pond>p.max+.05;
  $('gRango').innerHTML=`<div class="clave" style="margin:0 0 6px"><span><i style="background:var(--eje)"></i>Rango posible</span><span><i class="p" style="background:var(--serie)"></i>Ponderado, solo con dato</span><span><i style="background:var(--serie2);width:11px;height:11px;transform:rotate(45deg);border-radius:1px"></i>Estimado</span></div><svg viewBox="0 0 ${W} ${H}" role="img" aria-label="Rango posible, valor ponderado y estimación por tramo">${[...Array(tope/10+1).keys()].map(i=>`<line x1="${x(i*10)}" x2="${x(i*10)}" y1="0" y2="${H-30}" stroke="var(--linea)"/><text x="${x(i*10)}" y="${H-12}" text-anchor="middle">${i*10}%</text>`).join('')}${P.map((p,k)=>{const c=k*A+A/2, n=esc(nom(p.cat));return `<text class="t" x="0" y="${c+4}">${n}</text><rect x="${x(p.min)}" y="${c-12}" width="${Math.max(3,x(p.max)-x(p.min))}" height="24" rx="3" fill="var(--eje)" data-g="${n}: entre ${f(p.min,1)}% y ${f(p.max,1)}% posible"/><rect x="${x(p.est)-5}" y="${c-5}" width="10" height="10" transform="rotate(45 ${x(p.est)} ${c})" fill="var(--serie2)" stroke="var(--sup)" stroke-width="2" data-g="${n}: ${f(p.est,1)}% estimado"/><circle cx="${x(p.pond)}" cy="${c}" r="6" fill="var(--serie)" stroke="var(--sup)" stroke-width="2" data-g="${n}: ${f(p.pond,1)}% ponderado"/>`}).join('')}</svg>`;
  $('tRango').innerHTML=tablaDe(['Tramo','Sin ponderar','Ponderado','Ajustado por sexo y edad','Rango posible','¿Lo ponderado es posible?','Estimado','Según el año comparado','Sesgo, en puntos'],P.map(p=>[nom(p.cat),f(p.simple,1),f(p.pond,1),f(p.ajuste,1),f(p.min,1)+' a '+f(p.max,1),fuera(p)?'<span class="g alta" aria-hidden="true">▲</span>No':'<span class="g baja" aria-hidden="true">●</span>Sí',f(p.est,1),p.anios?f(p.anios[0],1)+' a '+f(p.anios[1],1):'–',signo(p.pond-p.est)]));
}
function matriz(){
  const I=G.ind, busca=(a,b)=>G.pares.findIndex(p=>p.a==a&&p.b==b||p.a==b&&p.b==a);
  $('mV').innerHTML='<table class="calor vert"><thead><tr><th></th>'+I.slice(0,-1).map(i=>`<th scope="col">${esc(nom(i))}</th>`).join('')+'</tr></thead><tbody>'+I.slice(1).map((i,r)=>`<tr><th scope="row">${esc(nom(i))}</th>`+I.slice(0,-1).map((j,c)=>{if(c>r)return '<td></td>';const k=busca(i,j),v=G.pares[k].v;return `<td class="c${paso(v,CV)}"><button data-k="${k}" aria-pressed="${k==par}" aria-label="${esc(nom(i))} con ${esc(nom(j))}, V de ${f(v,2)}">${f(v,2)}</button></td>`}).join('')+'</tr>').join('')+'</tbody></table>'+clave(CV,x=>f(x,2));
  $('mV').querySelectorAll('button').forEach(b=>b.onclick=()=>{par=+b.dataset.k;$('mV').querySelectorAll('button').forEach(o=>o.setAttribute('aria-pressed',o==b));tabla()});
  tabla();
}
function tabla(){
  const p=G.pares[par];
  $('tPar').innerHTML=`<table><caption>${esc(nom(p.a))} (filas) con ${esc(nom(p.b))} (columnas). Porcentaje ponderado de cada fila, V de ${f(p.v,2)}.</caption><thead><tr><th class="izq">${esc(nom(p.a))}</th><th>Casos</th>${p.columnas.map(c=>`<th>${esc(nom(c))}</th>`).join('')}</tr></thead><tbody>`+p.filas.map(r=>`<tr><th scope="row">${esc(nom(r.cat))}</th><td>${f(r.n)}</td>${r.pct.map(v=>`<td>${f(v,1)}</td>`).join('')}</tr>`).join('')+'</tbody></table>';
}
function pintar(g){
  G=D.grupos[g]; const n=G.casos.reduce((a,b)=>a+b);
  $('cifras').innerHTML=[['Registros',f(n)],['Personas distintas',f(G.personas)],['Trimestres',T.length],['Indicadores',G.ind.length],['Casos completos',f(G.completosTotal,1)+'%']].map(([a,b])=>`<div><dt>${a}</dt><dd>${b}</dd></div>`).join('');
  $('tRiesgos').innerHTML=G.riesgos.map(r=>`<tr><th scope="row">${esc(r.riesgo)}</th><td><span class="g ${r.gravedad}" aria-hidden="true">${{alta:'▲',media:'◆',baja:'●'}[r.gravedad]}</span>${r.gravedad[0].toUpperCase()+r.gravedad.slice(1)}</td><td>${esc(r.evidencia)}</td><td>${esc(r.hacer)}</td></tr>`).join('');
  $('mFalta').innerHTML=calor([...G.ind.map(i=>[nom(i),G.falta[i]]),['al menos uno',G.completos.map(x=>100-x)]],CF,1,'%')+clave(CF,x=>x+'%');
  sesgo();
  $('sel').innerHTML=G.ind.map(i=>`<option value="${i}">${esc(nom(i))}</option>`).join(''); lineas(G.ind[0]);
  par=G.pares.reduce((m,p,k)=>p.v>G.pares[m].v?k:m,0); matriz();
  const total=G.posibles;
  $('pComb').textContent=`Se observan ${f(G.observadas)} combinaciones completas de ${f(total)} posibles. ${f(G.raras)} tienen menos de cinco casos. Las diez más frecuentes reúnen el ${f(G.patrones.reduce((a,p)=>a+p.pct,0),1)}% de los casos completos.`;
  $('tPat').innerHTML='<table><thead><tr>'+G.ind.map(i=>`<th class="izq">${esc(nom(i))}</th>`).join('')+'<th>Casos</th><th>%</th></tr></thead><tbody>'+G.patrones.map(p=>`<tr>${p.v.map(v=>`<td class="izq">${esc(nom(v))}</td>`).join('')}<td>${f(p.n)}</td><td>${f(p.pct,1)}</td></tr>`).join('')+'</tbody></table>';
  $('tPar2').innerHTML='<table><thead><tr><th class="izq">Clases</th><th>Parámetros</th><th>Grados de libertad</th></tr></thead><tbody>'+[...Array(Math.min(12,G.maxClases+1)).keys()].map(k=>{const c=k+1,q=c-1+c*G.porClase,gl=total-1-q;return `<tr><th scope="row">${c}</th><td>${f(q)}</td><td>${gl<0?'no se puede estimar':f(gl)}</td></tr>`}).join('')+'</tbody></table>';
  $('mReg').innerHTML=calor(D.regiones.map(([r,n])=>[n,G.region[r]]),CN,0,' casos')+clave(CN,x=>f(x));
  const mx=Math.max(...G.veces.map(v=>v[1]));
  $('tVeces').innerHTML='<table><thead><tr><th class="izq">Trimestres</th><th>Personas</th><th>%</th><th></th></tr></thead><tbody>'+G.veces.map(([v,c])=>`<tr><th scope="row">${v}</th><td>${f(c)}</td><td>${f(100*c/G.personas,1)}</td><td class="izq"><span class="barrita" style="width:${Math.max(1,140*c/mx)}px"></span></td></tr>`).join('')+'</tbody></table>';
  const w=G.pesos;
  $('tPesos').innerHTML='<table><tbody>'+[['Mínimo',f(w.min)],['Mediana',f(w.mediana)],['Máximo',f(w.max)],['Efecto de diseño por los pesos',f(w.deff,2)],['Registros equivalentes',f(w.efectivos)]].map(([a,b])=>`<tr><th scope="row">${a}</th><td>${b}</td></tr>`).join('')+'</tbody></table><p class="nota" style="margin-top:8px">El efecto de diseño solo considera la desigualdad de los pesos. No incluye conglomerados ni personas repetidas.</p>';
}
function globo(e,t){const g=$('globo');g.textContent=t;g.hidden=false;const w=g.offsetWidth;g.style.left=Math.max(4,Math.min(innerWidth-w-4,e.clientX+12))+'px';g.style.top=Math.max(4,e.clientY-36)+'px'}
const MEDIDAS={nunca:['Nunca trabajó, % del grupo',0],debil:['V mediana entre indicadores',2],fuerte:['V del par más asociado',2],indicadores:['Número de indicadores',0],rara:['% de la categoría menos frecuente',0],cambio:['Diferencia entre trimestres, en puntos',0],incompletos:['% incompleto en el peor trimestre',0],repetidas:['% de personas repetidas',0],pesos:['Efecto de diseño',1],celda:['Casos en la celda más pequeña',0]};
$('cortes').innerHTML='<table><thead><tr><th class="izq">Medida</th><th>Alta</th><th>Media</th></tr></thead><tbody>'+Object.entries(D.cortes).map(([k,[a,m,b]])=>`<tr><th scope="row">${MEDIDAS[k][0]}</th><td>${b?'menos de':'desde'} ${f(a,MEDIDAS[k][1])}</td><td>${b?'menos de':'desde'} ${f(m,MEDIDAS[k][1])}</td></tr>`).join('')+'</tbody></table>';
$('base').textContent=D.base;
$('sel').onchange=e=>lineas(e.target.value);
$('selSesgo').innerHTML=[...T,'todos'].map(t=>`<option${t=='2024-04'?' selected':''}>${t}</option>`).join('');
$('selSesgo').onchange=rango;
document.addEventListener('pointerover',e=>{const c=e.target.closest?.('[data-g]');if(c)globo(e,c.dataset.g);else if(!e.target.closest?.('#multi svg'))$('globo').hidden=true});
document.querySelectorAll('[name=g]').forEach(r=>r.onchange=()=>pintar(r.value));
pintar(document.querySelector('[name=g]:checked').value);
</script>
</body>
</html>
'''

if __name__ == '__main__':
    main()

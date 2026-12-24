# Perfilamiento: arma perfilamiento/local/perfilamiento.sqlite con los microdatos de la ENE (INE),
# las series del monitor (datos/empleo.json) y el perfil comunal de chile-hub.
# Solo reemplaza la base anterior si pasan todas las verificaciones.
import csv, datetime as dt, hashlib, io, json, math, os, re, sqlite3, sys, unicodedata, zipfile
from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor

DIR = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(DIR))
from actualizar import OUT as EMPLEO, get

LOCAL = os.path.join(DIR, 'local')
BD = os.path.join(LOCAL, 'perfilamiento.sqlite')
INE = 'https://www.ine.gob.cl/docs/default-source/ocupacion-y-desocupacion/bbdd/{}/csv/{}'
HUB = 'https://raw.githubusercontent.com/cortega26/chile-hub/96e3cacf939a46d1574a1bc01f63495a978d6822/data/normalized/perfil_territorial_comunal.json'
HUB_ARCHIVO = 'perfil_territorial_comunal.json'
CENSO = 'https://storage.googleapis.com/bktdescargascenso2024/Datos_agregados/Base_manzana_entidad_CPV24.zip'
CENSO_ARCHIVO = 'Base_manzana_entidad_CPV24.zip'
SII = 'https://www.sii.cl/sobre_el_sii/empresas/EMPRESAS.zip'
SII_ARCHIVO = 'sii_empresas.zip'
# Columna nueva -> variable del censo. Cuentan a las personas donde viven
CENSO_VARS = {'poblacion': 'n_per', 'ocupados': 'n_ocupado', 'desocupados': 'n_desocupado', 'fuera_fuerza': 'n_fuera_fuerza_trabajo',
              'independientes': 'n_cise_rec_independientes', 'dependientes': 'n_cise_rec_dependientes', 'no_remunerados': 'n_cise_rec_trabajador_no_remunerado',
              **{f'ciuo_{k}': f'n_ciuo_{k}' for k in range(10)}, **{f'rama_{k.lower()}': f'n_caenes_{k}' for k in 'ABCDEFGHIJKLMNOPQRSTU'},
              'edad_18_24': 'n_edad_18_24', 'edad_60_mas': 'n_edad_60_mas', 'inmigrantes': 'n_inmigrantes', 'pueblos_originarios': 'n_pueblos_orig', 'discapacidad': 'n_discapacidad',
              'hogares': 'n_hog', 'hogares_jefa_mujer': 'n_jefatura_mujer', 'hogares_con_menores': 'n_hog_menores', 'arriendo_con_contrato': 'n_tenencia_arrendada_contrato', 'arriendo_sin_contrato': 'n_tenencia_arrendada_sin_contrato',
              'viviendas_ocupadas': 'n_vp_ocupada', 'viviendas_hacinadas': 'n_viv_hacinadas'}
CENSO_OCULTAS = ('inmigrantes', 'pueblos_originarios')  # el INE las oculta en cerca de una de cada cuatro manzanas
EDAD_18_MAS = ('n_edad_18_24', 'n_edad_25_44', 'n_edad_45_59', 'n_edad_60_mas')
SII_VARS = {'empresas': 'Número de empresas', 'trabajadores': 'Número de trabajadores dependientes informados',
            'trabajadores_por_meses': 'Trabajadores ponderados por meses trabajados', 'renta_neta_uf': 'Renta neta informada en UF'}
# El SII identifica las comunas solo por nombre, y estos difieren de los de la tabla comunas
SII_NOMBRES = {'lacalera': 'calera', 'coihaique': 'coyhaique', 'aisen': 'aysen', 'titil': 'tiltil', 'trehuaco': 'treguaco'}
# El INE nombra cada trimestre por su mes central; empleo.json, por el primero. Aquí se usa el primero.
MESES = {'02-efm': '01', '05-amj': '04', '08-jas': '07', '11-ond': '10'}
ULTIMO = '2026-07'
TRIMESTRES = {t: f'ene-{a}-{m}.csv' for a in range(2021, int(ULTIMO[:4]) + 1) for m, p in MESES.items() if (t := f'{a}-{p}') <= ULTIMO}
SEXO = {'1': 'M', '2': 'F'}  # en empleo.json: M hombres, F mujeres, AS ambos

def codigos(grupos):
    return {str(c): cat for cat, cs in grupos.items() for c in cs}

NSNR = (88, 99)
# Recodificaciones: columna nueva -> (variable INE, {código: categoría}). Un código que no esté aquí detiene el proceso.
NO_BUSCA = codigos({'cuidado_familia': (3, 11, 12, 14), 'estudio': (4,), 'salud': (8, 10), 'desaliento': (15, 16, 17, 18, 20),
                    'temporada': (9,), 'espera_respuesta': (1, 2, 13), 'jubilacion_renta': (5, 6, 7), 'otra': (19, 21, 22), None: NSNR})
CANAL = codigos({'si': (1,), 'no': (0,)})
CANALES = {'canal_curriculum': 'e3_1', 'canal_empleadores': 'e3_2', 'canal_contactos': 'e3_3', 'canal_avisos': 'e3_4'}
SALIDA = codigos({'despido': (1,), 'renuncia': (2,), 'fin_contrato': (3,), 'jubilacion': (4,), 'cierre_o_fin_cuenta_propia': (5, 6, 7, 8, 9), None: NSNR})
RENUNCIA = codigos({'renuncia_estudio_cuidado_salud': (1, 2, 3, 7), 'renuncia_otra': (4, 5, 6, 8, 9, 10), None: NSNR})
SI_NO = codigos({'si': (1,), 'no': (2,), None: NSNR})
SIMPLES = {
    'estudia': ('estudia_actual', SI_NO),
    'sexo': ('sexo', codigos({'hombre': (1,), 'mujer': (2,)})),
    'educacion': ('nivel', codigos({'basica_o_menos': (0, 1, 2, 3, 13), 'media': (4, 5, 6), 'tecnica_o_ip': (7, 8),
                                    'universitaria': (9, 10, 11, 12, 14), None: NSNR})),
    'pueblo_originario': ('orig1', SI_NO),
    'parentesco': ('parentesco', codigos({'proveedor_principal': (1,), 'pareja': (2, 3), 'hijo': (4,), 'otro': (5, 6, 7, 8, 9, 10, 11), None: NSNR})),
    'estado_civil': ('est_conyugal', codigos({'en_pareja': (1, 2), 'soltero': (3,), 'separado_divorciado_viudo': (4, 5, 6), None: NSNR})),
    'zona': ('tipo', codigos({'ciudad': (1,), 'resto_urbano': (2,), 'rural': (3,)})),
    'jornada_buscada': ('e7', codigos({'completa': (1,), 'parcial': (2,), 'cualquiera': (3,), None: NSNR})),
    'disponible': ('e11', SI_NO),
}
ORIGINALES = ('cae_especifico', 'e2', 'e3_total', 'e9', 'e13', 'e21_mes', 'e21_ano', 'e22', 'e23', 'e24', 'nivel', 'nacionalidad')
# Un modelo por grupo: a cada uno el INE le hace preguntas distintas sobre la búsqueda
INDICADORES = {'desocupado': ('tiempo_sin_trabajo', 'motivo_salida', 'estudia', 'jornada_buscada', *CANALES),
               'potencial': ('razon_no_busca', 'tiempo_sin_trabajo', 'motivo_salida')}
MAX_SIN_DATO = 6  # % por trimestre sobre el que se avisa

def recod(mapa, codigo, var):
    if codigo == '': return None
    if codigo not in mapa: raise ValueError(f'código sin definir: {var}={codigo!r}')
    return mapa[codigo]

def numero(s): return float(s.replace(',', '.'))

def busqueda(x):
    # e9 se pregunta exactamente a quienes no buscaron de forma activa en las últimas cuatro semanas
    if not x['e9'] and not (x['e3_total'].isdigit() and 1 <= int(x['e3_total']) <= 11): raise ValueError(f"búsqueda sin gestiones: e3_total={x['e3_total']!r}")
    if x['ftp'] == '1': return {'razon_no_busca': recod(NO_BUSCA, x['e9'], 'e9') if x['e9'] else 'busca_no_disponible', **dict.fromkeys(CANALES)}
    return {'razon_no_busca': None, **{k: recod(CANAL, x[v] or '0', v) for k, v in CANALES.items()}}

def meses_sin_trabajo(x):
    # Rango posible de meses desde el último trabajo; si no se sabe el mes, se consideran los doce. Excepción: en las
    # salidas de 2023 el INE solo conserva enero y febrero y casi todo el resto figura como 'no sabe', así que se parte en marzo
    if x['e13'] != '1' or not x['e21_ano'].isdigit() or int(x['e21_ano']) >= 8888: return None, None
    d = (int(x['ano_encuesta']) - int(x['e21_ano'])) * 12 + int(x['mes_encuesta'])
    m = int(x['e21_mes'] or 99)
    primero = 3 if x['e21_ano'] == '2023' and d >= 3 else 1
    lo, hi = (d - m, d - m) if 1 <= m <= 12 else (max(d - 12, 0), d - primero)
    return (lo, hi) if hi >= 0 and lo >= 0 else (None, None)

def tramo_meses(m):
    return None if m is None else 'menos_12_meses' if m < 12 else '12_a_35_meses' if m < 36 else '36_meses_o_mas'

def tiempo(x, lo, hi):
    if recod(SI_NO, x['e13'], 'e13') == 'no': return 'nunca_trabajo'
    return tramo_meses(lo) if tramo_meses(lo) == tramo_meses(hi) else None  # sin mes: solo si todo el rango cae en un tramo

def salida(x):
    if x['e13'] == '2': return None
    m = recod(SALIDA, x['e22'], 'e22')
    return recod(RENUNCIA, x['e24'], 'e24') if m == 'renuncia' else m

def edad_tramo(e):
    return '15_24' if e < 25 else '25_34' if e < 35 else '35_44' if e < 45 else '45_54' if e < 55 else '55_64' if e < 65 else '65_mas'

def sumar(tot, x, w):
    k = 'des' if x['cae_especifico'] in ('8', '9') else 'ocu' if x['activ'] == '1' else None
    if k:
        for s in (SEXO[x['sexo']], 'AS'):
            for a in (x['region'].zfill(2), '_T'): tot[k, a, s] += w

def sumar_comuna(com, x, w, edad):
    if edad < 15: return
    c = com[x['r_p_c'].zfill(5)]
    for k, si in (('edad_trabajar', True), ('ocupados', x['activ'] == '1'), ('desocupados', x['cae_especifico'] in ('8', '9')), ('potencial', x['ftp'] == '1')):
        c['n_' + k] += int(si); c[k] += w if si else 0.0

def sumar_conglomerado(con, x, w):
    if x['activ'] != '1': return
    if x['ocup_form'] not in ('1', '2'): raise ValueError(f"código sin definir: ocup_form={x['ocup_form']!r}")
    c, informal = con[x['r_p_c'].zfill(5), x['conglomerado']], x['ocup_form'] == '2'
    c['n_ocupados'] += 1; c['n_informales'] += int(informal); c['ocupados'] += w; c['informales'] += w if informal else 0.0

def leer(args):
    # Un trimestre: devuelve la población objetivo recodificada, los totales ponderados para contrastar con el INE y los totales por comuna y por conglomerado
    trim, archivo = args
    objetivo, tot, hog, com, con = [], defaultdict(float), defaultdict(Counter), defaultdict(Counter), defaultdict(Counter)
    with open(os.path.join(LOCAL, archivo), encoding='latin-1', newline='') as f:
        r = csv.DictReader(f, delimiter=';')
        r.fieldnames = [c.lower().strip('ï»¿"') for c in r.fieldnames]
        for x in r:
            w, h, edad = numero(x['fact_cal']), hog[x['id_identificacion'], x['hogar']], int(x['edad'])
            h.update(personas=1, menores_6=int(edad < 6), menores_15=int(edad < 15), ocupados=int(x['activ'] == '1'))
            sumar(tot, x, w); sumar_comuna(com, x, w, edad); sumar_conglomerado(con, x, w)
            if x['cae_especifico'] in ('8', '9') or x['ftp'] == '1': objetivo.append((x, w, edad))
    filas = []
    for x, w, edad in objetivo:
        h, (lo, hi) = hog[x['id_identificacion'], x['hogar']], meses_sin_trabajo(x)
        filas.append({
            'trimestre': trim, 'id_persona': x['idrph'], 'id_hogar': x['id_identificacion'] + '-' + x['hogar'],
            'region': x['region'].zfill(2), 'codigo_comuna': x['r_p_c'].zfill(5), 'estrato': x['estrato'], 'conglomerado': x['conglomerado'],
            'fact_cal': w, 'grupo': 'potencial' if x['ftp'] == '1' else 'desocupado',
            **busqueda(x), 'tiempo_sin_trabajo': tiempo(x, lo, hi), 'motivo_salida': salida(x),
            'meses_min': lo, 'meses_max': hi, 'edad': edad, 'edad_tramo': edad_tramo(edad),
            'nacionalidad_chilena': None if x['nacionalidad'] in ('', '888', '898', '999') else 'si' if x['nacionalidad'] == '152' else 'no',
            'hogar_personas': h['personas'], 'hogar_menores_6': h['menores_6'], 'hogar_menores_15': h['menores_15'], 'hogar_ocupados': h['ocupados'],
            **{k: recod(m, x[v], v) for k, (v, m) in SIMPLES.items()},
            **{'ine_' + v: x[v] or None for v in ORIGINALES}})
    return trim, filas, dict(tot), [{'trimestre': trim, 'codigo_comuna': c, **v} for c, v in com.items()], [{'trimestre': trim, 'codigo_comuna': c, 'conglomerado': k, **v} for (c, k), v in con.items()]

def bajar(archivo, url):
    ruta = os.path.join(LOCAL, archivo)
    if not os.path.exists(ruta):
        b = get(url)
        with open(ruta + '.tmp', 'wb') as f: f.write(b)
        os.replace(ruta + '.tmp', ruta)
    with open(ruta, 'rb') as f: h = hashlib.file_digest(f, 'sha256').hexdigest()
    return archivo, url, dt.date.fromtimestamp(os.path.getmtime(ruta)).isoformat(), h

def comunas():
    with open(os.path.join(LOCAL, HUB_ARCHIVO), encoding='utf-8') as f: d = json.load(f)
    div = lambda a, b: a / b if a is not None and b else None
    return [{
        'codigo_comuna': c['codigo_comuna'], 'nombre_comuna': c['nombre_comuna'], 'codigo_region': c['codigo_region'], 'nombre_region': c['nombre_region'],
        'pobreza_ingresos_2022': c['tasa_pobreza_ingresos_ultimo_anio'], 'pobreza_multidimensional_2022': c['tasa_pobreza_multidimensional_ultimo_anio'],
        'poblacion_2024': c['poblacion_censada'], 'log_poblacion_2024': math.log(c['poblacion_censada']) if c['poblacion_censada'] else None,
        'prop_15_29_2024': div(c['poblacion_15_29'], c['poblacion_censada']), 'prop_65_mas_2024': div(c['poblacion_65_mas'], c['poblacion_censada']),
        'personas_por_hogar_2024': c['promedio_personas_por_hogar'], 'asistencia_escolar_2024': c['asistencia_promedio'], 'retiro_escolar_2024': c['tasa_retiro'],
        'prop_ingresos_propios_2024': div(c['ingresos_propios_permanentes'], c['ingresos_totales']),
        'latitud': c['latitud_cabecera'] or None, 'longitud': c['longitud_cabecera'] or None,
    } for c in d]

def censo():
    # Suma manzanas y entidades por comuna y por distrito censal. INE oculta con '*' algunas celdas pequeñas: no se suman y se cuentan aparte
    # La escolaridad viene como promedio por manzana y se pondera por sus habitantes de 18 años o más
    # Una fila sin distrito por comuna reúne a quienes el INE no asigna a ninguno (1,4% de la población)
    com, dis = (defaultdict(lambda: dict.fromkeys((*CENSO_VARS, 'poblacion_urbana', 'celdas_ocultas', *('ocultas_' + k for k in CENSO_OCULTAS)), 0)) for _ in range(2)); esc = defaultdict(Counter)
    with zipfile.ZipFile(os.path.join(LOCAL, CENSO_ARCHIVO)) as z, z.open(CENSO_ARCHIVO.replace('.zip', '.csv')) as f:
        for x in csv.DictReader(io.TextIOWrapper(f, encoding='utf-8-sig'), delimiter=';'):
            claves = (cut := x['CUT'].zfill(5), (cut, x['ID_DISTRITO'])); a, b = com[claves[0]], dis[claves[1]]
            for k, v in CENSO_VARS.items():
                if x[v] == '*': k, n = 'ocultas_' + k if k in CENSO_OCULTAS else 'celdas_ocultas', 1
                else: n = int(x[v] or 0)
                a[k] += n; b[k] += n
            if x['AREA_C'] == '1': n = int(x['n_per']); a['poblacion_urbana'] += n; b['poblacion_urbana'] += n
            if x['prom_escolaridad18'] not in ('', '*'):
                n = sum(int(x[v]) for v in EDAD_18_MAS if x[v] not in ('', '*'))
                for c in claves: esc[c].update(n=n, anios=n * numero(x['prom_escolaridad18']))
    anios = lambda c: esc[c]['anios'] / esc[c]['n'] if esc[c]['n'] else None
    return ([{'codigo_comuna': c, **v, 'escolaridad_18_mas': anios(c)} for c, v in com.items()],
            [{'codigo_comuna': c[0], 'id_distrito': c[1], **v, 'escolaridad_18_mas': anios(c)} for c, v in dis.items()])

def nombre(s): return re.sub('[^a-z]', '', unicodedata.normalize('NFD', s.lower()))

def sii(comunas):
    # Último año por comuna y rubro. Un nombre de comuna desconocido detiene el proceso
    codigo, filas = {nombre(c['nombre_comuna']): c['codigo_comuna'] for c in comunas}, defaultdict(list)
    with zipfile.ZipFile(os.path.join(LOCAL, SII_ARCHIVO)) as z, z.open('PUB_COMURUBR.txt') as f:
        for x in csv.DictReader(io.TextIOWrapper(f, encoding='utf-8-sig'), delimiter='\t'):
            n = nombre(x['Comuna del domicilio o casa matriz'])
            if n == 'sininformacion': continue
            r = x['Rubro económico']
            filas[int(x['Año Comercial'])].append({'codigo_comuna': codigo[SII_NOMBRES.get(n, n)], 'rubro': r[0] if r[1:4] == ' - ' else 'sin_informacion', 'anio': int(x['Año Comercial']),
                                                   **{k: None if x[v] in ('', '*') else numero(x[v]) for k, v in SII_VARS.items()}})
    return filas[max(filas)]

def series():
    with open(EMPLEO, encoding='utf-8') as f: d = json.load(f)
    e, s = d['ene'], d['esi']
    reg = [{'region': a, 'sexo': x, 'trimestre': p, 'tasa_desocupacion': e['td'][a][x][i], 'ocupados': e['ocu'][a][x][i],
            'desocupados': e['des'][a][x][i], 'tasa_informalidad': e['toi'][a][x][i]} for a in e['td'] for x in e['td'][a] for i, p in enumerate(e['per'])]
    ing = [{'region': a, 'sexo': x, 'anio': p, 'ingreso_mediano_real': v[i]} for a in s['ym'] for x, v in s['ym'][a].items() for i, p in enumerate(s['anos'])]
    sol, cot = (dict(zip(d[k]['meses'], d[k]['n'])) for k in ('sol', 'cot'))
    return reg, ing, [{'mes': m, 'solicitudes': sol.get(m), 'cotizantes': cot.get(m)} for m in sorted({*sol, *cot})]

def diccionario():
    def txt(m):
        g = defaultdict(list)
        for c, cat in m.items(): g[cat or 'sin dato'].append(c)
        return '; '.join(f"{cat} = {', '.join(cs)}" for cat, cs in g.items())
    rol = {'estudia': 'indicador (desocupado), descriptor (potencial)', 'zona': 'descriptor', 'jornada_buscada': 'indicador (desocupado)', 'disponible': 'descriptor'}
    v = [
        ('personas', 'razon_no_busca', 'indicador (potencial)', 'e9', txt(NO_BUSCA), 'busca_no_disponible = sin e9: buscó, pero no estaba disponible. Vacío en desocupados'),
        *(('personas', k, 'indicador (desocupado)', v, txt(CANAL), 'Vacío en la fuerza de trabajo potencial') for k, v in CANALES.items()),
        ('personas', 'tiempo_sin_trabajo', 'indicador', 'e13, e21_mes, e21_ano', 'menos de 12 meses; 12 a 35; 36 y más; nunca trabajó', "Si no se sabe el mes, solo se clasifica cuando todos los meses posibles caen en un mismo tramo. En salidas de 2023 se supone que 'no sabe' es marzo a diciembre (inferencia propia, no documentada por el INE)"),
        ('personas', 'motivo_salida', 'indicador', 'e22, e24', f'e22: {txt(SALIDA)}. Si e22 = 2, e24: {txt(RENUNCIA)}', 'Vacío si nunca trabajó'),
        ('personas', 'meses_min, meses_max', 'descriptor', 'e21_mes, e21_ano', '', 'Rango posible de meses desde el último trabajo; iguales si se conoce el mes'),
        ('personas', 'edad, edad_tramo', 'control personal', 'edad', '', ''),
        ('personas', 'nacionalidad_chilena', 'control personal', 'nacionalidad', 'si = 152; no = otro país', ''),
        ('personas', 'hogar_personas, hogar_menores_6, hogar_menores_15, hogar_ocupados', 'control hogar', 'edad, activ', '', 'Calculadas con todas las personas del hogar'),
        ('personas', 'fact_cal, estrato, conglomerado', 'diseño muestral', 'fact_cal, estrato, conglomerado', '', 'El código de conglomerado cambia de formato después de 2021-01'),
        ('personas', 'id_persona, id_hogar', 'identificador', 'idrph, id_identificacion, hogar', '', 'id_persona se repite cuando la persona es reentrevistada en otro trimestre'),
        ('personas', 'grupo', 'población', 'cae_especifico, ftp', 'desocupado = cae_especifico 8-9; potencial = ftp 1', ''),
    ]
    v += [('personas', k, rol.get(k, 'control hogar' if k in ('parentesco', 'estado_civil') else 'control personal'), o, txt(m), '') for k, (o, m) in SIMPLES.items()]
    v += [('comunas', k, r, 'chile-hub', '', n) for k, r, n in (
        ('pobreza_ingresos_2022, pobreza_multidimensional_2022', 'control comunal y tipología', 'Porcentaje; estimación SAE del MDS'),
        ('poblacion_2024, log_poblacion_2024', 'control comunal y tipología', 'Censo 2024'),
        ('prop_ingresos_propios_2024', 'control comunal y tipología', 'Ingresos propios permanentes / ingresos totales; SINIM, términos de uso en revisión'),
        ('prop_15_29_2024, prop_65_mas_2024, personas_por_hogar_2024', 'tipología comunal', 'Censo 2024'),
        ('asistencia_escolar_2024, retiro_escolar_2024', 'tipología comunal', 'Porcentaje; Mineduc'))]
    v += [('ene_comunal', 'edad_trabajar, ocupados, desocupados, potencial', 'descripción de la tipología', 'edad, activ, cae_especifico, ftp', '', 'Con pesos; n_* son casos sin ponderar. La ENE no representa a cada comuna: usar solo sumas por tipo'),
          *(('censo_comunal', k, 'descripción de la tipología', o, '', 'Censo 2024, según la comuna de residencia') for k, o in CENSO_VARS.items()),
          ('censo_comunal', 'poblacion_urbana', 'modelo comunal', 'n_per, AREA_C', '', 'Habitantes de manzanas urbanas'),
          ('censo_comunal', 'escolaridad_18_mas', 'modelo comunal', 'prom_escolaridad18', '', 'Años; promedio de las manzanas, ponderado por sus habitantes de 18 años o más'),
          ('censo_comunal', 'celdas_ocultas', 'control de calidad', '', '', 'Celdas que el INE oculta por manzana, sin sumar'),
          *(('censo_comunal', 'ocultas_' + k, 'control de calidad', CENSO_VARS[k], '', f'Manzanas en que el INE oculta {k}: el total comunal queda subestimado') for k in CENSO_OCULTAS),
          ('censo_distrital', 'las mismas de censo_comunal', 'importancia de las variables', 'ID_DISTRITO', '', 'Censo 2024, por distrito censal. Los totales de cada comuna son iguales a los de censo_comunal'),
          ('ene_conglomerado', 'ocupados, informales', 'modelo comunal', 'activ, ocup_form', 'informal = ocup_form 2', 'Con pesos; n_* son casos sin ponderar. Permite calcular el error muestral de la informalidad por comuna'),
          ('comunas', 'latitud, longitud', 'modelo comunal', 'chile-hub', '', 'Cabecera comunal; solo para comprobar si las comunas vecinas se parecen'),
          *(('sii_comunal', k, 'descripción de la tipología', o, '', 'SII, según el domicilio o casa matriz de la empresa. Vacío si el SII no informa el dato') for k, o in SII_VARS.items())]
    return [dict(zip(('tabla', 'variable', 'rol', 'origen', 'codigos', 'nota'), x)) for x in v]

def tabla(db, nombre, filas, clave):
    tipo = {str: 'TEXT', int: 'INTEGER', float: 'REAL'}
    cols = {k: next((tipo[type(f[k])] for f in filas if f[k] is not None), 'TEXT') for k in filas[0]}
    db.execute(f"CREATE TABLE {nombre} ({', '.join(f'{k} {t}' for k, t in cols.items())}, PRIMARY KEY ({clave}))")
    db.executemany(f"INSERT INTO {nombre} VALUES ({', '.join(':' + k for k in cols)})", filas)

def verificar(db, totales):
    fallas, dif, comparados = [], 0, 0
    col = {'des': 'desocupados', 'ocu': 'ocupados'}
    for t, tot in totales.items():
        for (k, a, s), v in tot.items():
            r = db.execute(f'SELECT {col[k]} FROM ene_regional WHERE region=? AND sexo=? AND trimestre=?', (a, s, t)).fetchone()
            if not r or r[0] is None: fallas.append(f'{t} {a} {s}: sin cifra oficial de {col[k]}'); continue
            d = abs(v - r[0]); dif, comparados = max(dif, d), comparados + 1
            if d > 2: fallas.append(f'{t} {a} {s}: {col[k]} {v:.0f}, oficial {r[0]}')
    uno = lambda q: db.execute(q).fetchone()[0]
    for texto, n, ok in (
        ('trimestres', uno('SELECT COUNT(DISTINCT trimestre) FROM personas'), len(TRIMESTRES)),
        ('cifras comparadas', comparados, len(TRIMESTRES) * 2 * 17 * 3),
        ('comunas', uno('SELECT COUNT(*) FROM comunas'), 346),
        ('comunas del censo con otra población', uno('SELECT COUNT(*) FROM comunas LEFT JOIN censo_comunal USING (codigo_comuna) WHERE poblacion IS NOT poblacion_2024'), 0),
        ('comunas sin datos del SII', uno('SELECT COUNT(*) FROM comunas WHERE codigo_comuna NOT IN (SELECT codigo_comuna FROM sii_comunal)'), 0),
        ('trimestres con totales comunales distintos de los del INE', uno("SELECT COUNT(*) FROM (SELECT trimestre, SUM(ocupados) o, SUM(desocupados) d FROM ene_comunal GROUP BY 1) e JOIN ene_regional r USING (trimestre) WHERE region = '_T' AND sexo = 'AS' AND (ABS(o - r.ocupados) > 2 OR ABS(d - r.desocupados) > 2)"), 0),
        ('comunas y trimestres con otros ocupados por conglomerado', uno('SELECT COUNT(*) FROM ene_comunal e LEFT JOIN (SELECT trimestre, codigo_comuna, SUM(n_ocupados) n FROM ene_conglomerado GROUP BY 1, 2) c USING (trimestre, codigo_comuna) WHERE e.n_ocupados <> COALESCE(c.n, 0)'), 0),
        ('trimestres con informalidad distinta de la del INE', uno("SELECT COUNT(*) FROM (SELECT trimestre, 100 * SUM(informales) / SUM(ocupados) i FROM ene_conglomerado GROUP BY 1) c LEFT JOIN ene_regional r ON r.trimestre = c.trimestre AND r.region = '_T' AND r.sexo = 'AS' WHERE r.tasa_informalidad IS NULL OR ABS(i - r.tasa_informalidad) > 0.06"), 0),
        ('comunas cuyos distritos no suman su total', uno(f"SELECT COUNT(*) FROM censo_comunal c LEFT JOIN (SELECT codigo_comuna, {', '.join(f'SUM({k}) {k}' for k in (*CENSO_VARS, 'poblacion_urbana'))} FROM censo_distrital GROUP BY 1) d USING (codigo_comuna) WHERE {' OR '.join(f'c.{k} IS NOT d.{k}' for k in (*CENSO_VARS, 'poblacion_urbana'))}"), 0),
        ('comunas sin escolaridad', uno('SELECT COUNT(*) FROM censo_comunal WHERE escolaridad_18_mas IS NULL'), 0),
        ('personas sin comuna', uno('SELECT COUNT(*) FROM personas LEFT JOIN comunas USING (codigo_comuna) WHERE nombre_comuna IS NULL'), 0),
        ('pesos no positivos', uno('SELECT COUNT(*) FROM personas WHERE NOT fact_cal > 0'), 0),
        ('filas perdidas en la vista', uno('SELECT (SELECT COUNT(*) FROM personas) - (SELECT COUNT(*) FROM analisis)'), 0),
        ('potenciales sin razón', uno("SELECT COUNT(*) FROM personas WHERE grupo = 'potencial' AND razon_no_busca IS NULL AND COALESCE(ine_e9, '') NOT IN ('88', '99')"), 0),
        ('desocupados sin canales', uno(f"SELECT COUNT(*) FROM personas WHERE grupo = 'desocupado' AND ({' OR '.join(f'{c} IS NULL' for c in CANALES)})"), 0),
        ('indicadores del otro grupo', uno(f"SELECT COUNT(*) FROM personas WHERE grupo = 'desocupado' AND razon_no_busca IS NOT NULL OR grupo = 'potencial' AND COALESCE({', '.join(CANALES)}) IS NOT NULL"), 0)):
        if n != ok: fallas.append(f'{texto}: {n}, se esperaba {ok}')
    print(f'Contraste con el INE: {comparados} cifras, diferencia máxima {dif:.2f} personas')
    return fallas

def resumen(db):
    for g, ind in INDICADORES.items():
        print(f'\n== {g}: casos y % sin dato por trimestre (motivo_salida: entre quienes han trabajado)')
        print('trimestre    casos', *ind)
        falta = [f"100.0 * SUM({i} IS NULL{' AND ine_e13 = 1' if i == 'motivo_salida' else ''}) / {'SUM(ine_e13 = 1)' if i == 'motivo_salida' else 'COUNT(*)'}" for i in ind]
        for r in db.execute(f"SELECT trimestre, COUNT(*), {', '.join(falta)} FROM personas WHERE grupo = ? GROUP BY 1", (g,)):
            print(f'{r[0]}   {r[1]:7}', *(f'{v:{len(i)}.1f}' for v, i in zip(r[2:], ind)),
                  *(f'<- {i}: muchos sin dato' for v, i in zip(r[2:], ind) if v > MAX_SIN_DATO))
        for i in ind:
            print(f'\n{g}, {i}: % ponderado (total | mínimo y máximo trimestral)')
            por, tot = defaultdict(dict), Counter()
            for t, c, w in db.execute(f'SELECT trimestre, {i}, SUM(fact_cal) FROM personas WHERE grupo = ? AND {i} IS NOT NULL GROUP BY 1, 2', (g,)): por[t][c] = w; tot[c] += w
            for c, w in tot.most_common():
                p = [100 * d.get(c, 0) / sum(d.values()) for d in por.values()]
                print(f'  {c:32}{100 * w / sum(tot.values()):6.1f} | {min(p):5.1f} {max(p):5.1f}')

def main():
    os.makedirs(LOCAL, exist_ok=True)
    fuentes = [(a, INE.format(t[:4], a)) for t, a in TRIMESTRES.items()] + [(HUB_ARCHIVO, HUB), (CENSO_ARCHIVO, CENSO), (SII_ARCHIVO, SII)]
    with ThreadPoolExecutor(4) as p: bajados = list(p.map(lambda x: bajar(*x), fuentes))
    with ProcessPoolExecutor(4) as p: leidos = list(p.map(leer, TRIMESTRES.items()))
    reg, ing, seg = series(); com = comunas(); cen, dis = censo()
    if os.path.exists(BD + '.tmp'): os.remove(BD + '.tmp')
    db = sqlite3.connect(BD + '.tmp')
    tabla(db, 'personas', [f for _, fs, *_ in leidos for f in fs], 'trimestre, id_persona')
    tabla(db, 'ene_regional', reg, 'region, sexo, trimestre')
    tabla(db, 'ingresos_regional', ing, 'region, sexo, anio')
    tabla(db, 'seguro_cesantia', seg, 'mes')
    tabla(db, 'comunas', com, 'codigo_comuna')
    tabla(db, 'ene_comunal', [f for *_, cs, _ in leidos for f in cs], 'trimestre, codigo_comuna')
    tabla(db, 'ene_conglomerado', [f for *_, cs in leidos for f in cs], 'trimestre, codigo_comuna, conglomerado')
    tabla(db, 'censo_comunal', cen, 'codigo_comuna')
    tabla(db, 'censo_distrital', dis, 'codigo_comuna, id_distrito')
    tabla(db, 'sii_comunal', sii(com), 'codigo_comuna, rubro')
    tabla(db, 'variables', diccionario(), 'tabla, variable')
    tabla(db, 'fuentes', [dict(zip(('archivo', 'url', 'descargado', 'sha256'), b)) for b in bajados], 'archivo')
    db.execute('CREATE VIEW analisis AS SELECT * FROM personas JOIN comunas USING (codigo_comuna)')
    db.commit()
    fallas = verificar(db, {t: tot for t, _, tot, *_ in leidos})
    if not fallas: resumen(db)
    filas = {t: db.execute(f'SELECT COUNT(*) FROM {t}').fetchone()[0] for t in ('personas', 'ene_regional', 'ingresos_regional', 'seguro_cesantia', 'comunas', 'ene_comunal', 'ene_conglomerado', 'censo_comunal', 'censo_distrital', 'sii_comunal', 'variables', 'fuentes')}
    db.close()
    if fallas: sys.exit(f'{len(fallas)} verificaciones fallidas; se mantiene la base anterior:\n' + '\n'.join(fallas[:20]))
    os.replace(BD + '.tmp', BD)
    print('\nFilas:', filas)

if __name__ == '__main__':
    main()

# Perfilamiento de personas sin trabajo

Esta carpeta arma la base de datos sobre las personas sin trabajo en Chile entre 2021 y 2026, estima sus perfiles desde 2025 compara el empleo de cada comuna con lo esperable según sus condiciones y ordena las variables que más se asocian con la desocupación. Las decisiones, los resultados y los próximos pasos están en [HOJA_DE_RUTA.md](HOJA_DE_RUTA.md).

## Cómo se usa

```
pip install openpyxl xlrd
python perfilamiento/construir.py
```

La primera vez baja cerca de 1,2 GB del INE y del SII. Después reutiliza los archivos y tarda menos de un minuto. El resultado es `perfilamiento/local/perfilamiento.sqlite`. La carpeta `local/` contiene datos por persona y no se sube a GitHub.

La base anterior solo se reemplaza si pasan todas las verificaciones. Para agregar un trimestre nuevo se cambia `ULTIMO` en `construir.py`, una vez que `datos/empleo.json` ya lo incluya. Si el INE corrige un archivo ya bajado, hay que borrarlo de `local/` para que se descargue de nuevo.

## Cómo se revisan los datos

```
python perfilamiento/inspeccion.py
```

Escribe `perfilamiento/local/inspeccion.html`, una página que se abre en el navegador y muestra, para cada grupo, los riesgos para el modelo, los datos faltantes, el sesgo que producen, la distribución en el tiempo, las asociaciones entre indicadores y el tamaño de la muestra. Solo contiene cifras agregadas. Hay que volver a generarla cada vez que se rearma la base.

## Cómo se estiman los modelos

```
pip install stepmix
python perfilamiento/tipologia.py
python perfilamiento/modelos.py
python perfilamiento/resultados.py
```

Se corren en ese orden, porque cada uno usa lo que deja el anterior. `tipologia.py` y `resultados.py` tardan menos de un minuto y `modelos.py`, unos 11, con 12 procesos en paralelo. Los resultados quedan en `perfilamiento/local/`:

- `comunas.html`: todos los resultados comunales. Muestra cuánta desocupación, cuántas ocupaciones elementales y cuánta informalidad tiene cada comuna frente a lo esperable, en mapa, gráfico y tabla, junto con sus comunas parecidas, los tipos de comuna y las pruebas de solidez.
- `tipologia.md` y `tipologia.csv`: las cifras principales de esa página y el tipo de cada comuna.
- `modelos.md`: clases de los desocupados y perfiles de la fuerza de trabajo potencial, con márgenes de error, pruebas de robustez y características asociadas.

- `personas.html`: compara las soluciones alternativas del modelo de personas, con su ajuste, su estabilidad y el contenido de sus clases. Las dos páginas se abren en el navegador, sin conexión.
- `modelos.json` y `tipologia.json`: los datos de esas páginas, solo con cifras agregadas.

`resultados.py` no estima nada, así que basta con volver a correrlo si solo cambia la presentación. La primera vez baja cerca de 10 MB con los límites comunales de [chilemapas](https://github.com/pachadotdev/chilemapas) (licencia Apache 2.0). Son referenciales, sin validez legal.

Las semillas son fijas, por lo que los resultados se repiten. Los nombres de los tipos de comuna se eligieron a mano. Si los datos cambian y una comuna de referencia sale de su tipo, `tipologia.py` se detiene para que se revisen.

## Qué variables pesan más en la desocupación

```
python perfilamiento/importancia.py
```

Este comando hace todo lo necesario para dejar lista `local/comunas.html` y muestra su avance en la consola. Rehace la base solo si no existe o le falta la tabla de distritos, y corre `tipologia.py` solo si sus resultados son más antiguos que la base. Con ambas al día tarda unos 10 segundos. No corre `modelos.py`, por lo que `personas.html` queda igual.

Evalúa 75 variables con el censo 2024, primero por comuna y después por distrito censal. Además de la página, escribe en `perfilamiento/local/`:

- `importancia.md`: el informe, con las tablas de ambas vueltas, los límites y las variables que no se evaluaron.
- `importancia.csv`: todas las cifras, una fila por variable.
- `importancia.json`: los datos de la página.

Si se agrega una columna a las tablas comunales y nadie la evalúa ni explica por qué queda fuera, el proceso se detiene.

## Cómo se agrupan los territorios

```
python perfilamiento/perfiles.py
```

Forma perfiles de distritos censales y de comunas, y compara 440 alternativas: cuatro conjuntos de variables, componentes principales con tres técnicas de agrupación, y dos técnicas que usan la desocupación. Necesita la base y los resultados de `tipologia.py` e `importancia.py`. Tarda entre tres y cuatro minutos, con 12 procesos en paralelo. Escribe en `perfilamiento/local/`:

- `perfiles.html`: la solución recomendada y todas las demás, que se pueden elegir y comparar. Muestra los lugares, qué distingue a cada perfil, los casos de frontera, qué cambia con un tercer componente o sin resumir las variables, la desocupación de cada perfil por año, el mapa y el detalle de cada comuna.
- `perfiles.csv`: una fila por distrito, con su perfil y `veces_que_lo_conserva` al repetir el análisis con otras comunas. `situacion` es `nucleo` si lo conserva en 80% o más de las repeticiones y `frontera` si no. En ese caso, `segundo_perfil` y `veces_en_el_segundo` indican con cuál se confunde. `componente_3` es un rasgo aparte, que no forma los perfiles.

Los perfiles describen lugares, no personas, y son cortes de un continuo. Usan una sola medición, el censo 2024. La ENE solo se usa para comprobar si la desocupación de cada perfil se mantiene entre 2021 y 2026.

## Tablas

| Tabla | Cada fila es | Fuente |
|---|---|---|
| `personas` | una persona en un trimestre (solo población objetivo) | Microdatos ENE, INE |
| `ene_regional` | región, sexo y trimestre móvil | `datos/empleo.json` |
| `ingresos_regional` | región, sexo y año | `datos/empleo.json` |
| `seguro_cesantia` | un mes, total país | `datos/empleo.json` |
| `comunas` | una comuna (346) | [chile-hub](https://github.com/cortega26/chile-hub), versión fija |
| `ene_comunal` | una comuna en un trimestre, con todas las personas de 15 años o más | Microdatos ENE, INE |
| `ene_conglomerado` | un conglomerado de la muestra en un trimestre, con ocupados e informales | Microdatos ENE, INE |
| `censo_comunal` | una comuna (346), con empleo, ocupación, rama, educación, edad, hogares y vivienda de sus residentes | Censo 2024, INE |
| `censo_distrital` | un distrito censal, con las mismas columnas. Una fila sin distrito por comuna reúne a quienes el INE no asigna a ninguno (1,4% de la población) | Censo 2024, INE |
| `sii_comunal` | una comuna y un rubro en 2025, con empresas, asalariados y renta | Estadísticas de empresas, SII |
| `variables` | una variable, con su rol, origen y códigos | `construir.py` |
| `fuentes` | un archivo, con su dirección, fecha y huella SHA-256 | `construir.py` |

La vista `analisis` une `personas` con `comunas`. Los trimestres se nombran por su primer mes, igual que en `empleo.json`: `2026-07` es julio a septiembre de 2026.

## Población objetivo

- **Desocupados:** `cae_especifico` 8 o 9.
- **Fuerza de trabajo potencial:** `ftp` = 1. Son personas fuera de la fuerza de trabajo que buscan empleo o están disponibles para trabajar, según la definición del INE.

## Variables relevantes (indicadores de las clases)

Cada grupo tendrá su propio modelo, porque el INE pregunta a los desocupados cómo buscan y al resto por qué no lo hace.

| Variable | Desocupados | Fuerza potencial | Categorías |
|---|---|---|---|
| `tiempo_sin_trabajo` | sí | sí | menos de 12 meses, 12 a 35, 36 o más, nunca trabajó |
| `motivo_salida` | sí | sí | fin de contrato, despido, cierre o fin de la cuenta propia, renuncia por estudio, cuidado o salud, otra renuncia, jubilación. Vacío si nunca trabajó |
| `razon_no_busca` | | sí | cuidado o familia, estudio, salud, desaliento, espera de la temporada, espera de una respuesta o inicio próximo, jubilación o renta, otra razón, busca pero no está disponible |
| `estudia` | sí | | sí, no |
| `jornada_buscada` | sí | | completa, parcial, cualquiera |
| `canal_curriculum`, `canal_empleadores`, `canal_contactos`, `canal_avisos` | sí | | sí, no: envió currículum, consultó a empleadores, pidió ayuda a conocidos, revisó o contestó anuncios |

Los cortes de `tiempo_sin_trabajo` son propios, no del INE. `meses_min` y `meses_max` conservan el rango posible de meses para probar otros.

## Potenciales controles

| Grupo | Variables |
|---|---|
| Personales | `sexo`, `edad`, `edad_tramo`, `educacion`, `nacionalidad_chilena`, `pueblo_originario` |
| Hogar | `parentesco`, `estado_civil`, `hogar_personas`, `hogar_menores_6`, `hogar_menores_15`, `hogar_ocupados` |
| Comuna | pobreza por ingresos y multidimensional (2022), población (2024), proporción de ingresos municipales propios (2024) |
| Diseño muestral | `fact_cal`, `estrato`, `conglomerado`, `region`, `trimestre` |

`educacion` es el nivel más alto cursado, no necesariamente terminado. La tabla `variables` detalla qué códigos del INE forman cada categoría, y las columnas `ine_*` conservan las respuestas originales para poder recodificar.

## Limitaciones

- **Mes de salida en 2023.** Para quienes dejaron de trabajar en 2023, los archivos del INE conservan enero y febrero, pero registran casi todos los demás meses como "no sabe" (código 88). Por eso, en ese año "no sabe" se interpreta como marzo a diciembre. Es una inferencia propia, que falta confirmar con el INE. La respalda que enero y febrero tengan en 2023 un peso similar al de 2022 y 2024.
- **Datos que siguen faltando.** `tiempo_sin_trabajo` queda vacío en 8% a 19% de los casos entre `2024-01` y `2024-10`, y en 5% o menos en el resto. Esa falta no es al azar, y los pesos de la encuesta no la corrigen. Entre quienes tienen dato, el tramo de 12 a 35 meses queda subestimado en casi todos esos trimestres, y los de 36 meses o más y nunca trabajó, sobrestimados. El de menos de 12 meses se desvía en ambos sentidos. No conviene comparar los tramos entre esos trimestres sin una corrección. Las cifras están en los hallazgos 9 a 12 de la [hoja de ruta](HOJA_DE_RUTA.md).
- **El problema vuelve en 2026.** Quienes salieron en 2023 y siguen sin trabajo pueden llevar de 12 a 35 meses o 36 y más, y sin el mes no se puede saber. Son entre 3% y 4% de cada grupo en `2026-04` y `2026-07`.
- **Personas repetidas.** La ENE vuelve a entrevistar los mismos hogares. Los errores estándar deben considerarlo.
- **Estimaciones por comuna.** La mediana es de 15 casos por comuna y trimestre, por lo que no se deben publicar perfiles comunales.
- **Empleo comunal según la ENE.** `ene_comunal` sirve para sumar comunas de un mismo tipo, no para publicar la tasa de una comuna. Catorce comunas no tienen entrevistas desde 2025.
- **Brechas comunales.** Son asociaciones, no efectos. Las de informalidad son cautas, porque la ENE tiene pocos casos por comuna, y varias dejan de destacarse al cambiar el modelo.
- **Importancia de las variables.** Son asociaciones entre lugares, no efectos, y no indican qué personas tienen mayor riesgo. Comparar distritos de una misma comuna elimina lo que la comuna comparte, pero no el hecho de que cada persona vive donde puede pagar. Las cuatro comparaciones usan el mismo censo, de modo que no se confirman entre sí de forma independiente.
- **Inmigrantes y pueblos originarios en el censo.** El INE oculta estas cifras en cerca de una de cada cuatro manzanas. Los totales comunales están subestimados, y las columnas `ocultas_*` indican cuántas manzanas faltan.
- **Ubicación en el SII.** Cuenta a los trabajadores en el domicilio o casa matriz de la empresa. Las comunas con muchas casas matrices quedan infladas.
- **Celdas ocultas en el censo.** El INE oculta algunas cifras pequeñas por manzana. No se suman, y `celdas_ocultas` indica cuántas son en cada comuna.
- **Datos comunales de un solo año.** Sirven para comparar lugares, no para explicar cambios en el tiempo.
- **Términos de uso.** chile-hub marca los datos municipales (SINIM) como "términos en revisión". Conviene confirmarlos antes de publicar resultados que los usen.

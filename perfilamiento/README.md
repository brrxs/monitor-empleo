# Perfilamiento de personas sin trabajo

Esta carpeta arma la base de datos para un análisis de clases latentes (LCA) de las personas sin trabajo en Chile entre 2021 y 2026. No contiene modelos todavía. Las decisiones, los resultados y los próximos pasos están en [HOJA_DE_RUTA.md](HOJA_DE_RUTA.md).

## Cómo se usa

```
pip install openpyxl xlrd
python perfilamiento/construir.py
```

La primera vez baja cerca de 900 MB del INE. Después reutiliza los archivos y tarda menos de un minuto. El resultado es `perfilamiento/local/perfilamiento.sqlite`. La carpeta `local/` contiene datos por persona y no se sube a GitHub.

La base anterior solo se reemplaza si pasan todas las verificaciones. Para agregar un trimestre nuevo se cambia `ULTIMO` en `construir.py`, una vez que `datos/empleo.json` ya lo incluya. Si el INE corrige un archivo ya bajado, hay que borrarlo de `local/` para que se descargue de nuevo.

## Tablas

| Tabla | Cada fila es | Fuente |
|---|---|---|
| `personas` | una persona en un trimestre (solo población objetivo) | Microdatos ENE, INE |
| `ene_regional` | región, sexo y trimestre móvil | `datos/empleo.json` |
| `ingresos_regional` | región, sexo y año | `datos/empleo.json` |
| `seguro_cesantia` | un mes, total país | `datos/empleo.json` |
| `comunas` | una comuna (346) | [chile-hub](https://github.com/cortega26/chile-hub), versión fija |
| `variables` | una variable, con su rol, origen y códigos | `construir.py` |
| `fuentes` | un archivo, con su dirección, fecha y huella SHA-256 | `construir.py` |

La vista `analisis` une `personas` con `comunas`. Los trimestres se nombran por su primer mes, igual que en `empleo.json`: `2026-07` es julio a septiembre de 2026.

## Población objetivo

- **Desocupados:** `cae_especifico` 8 o 9.
- **Fuerza de trabajo potencial:** `ftp` = 1. Son personas fuera de la fuerza de trabajo que buscan empleo o están disponibles para trabajar, según la definición del INE.

## Variables relevantes (indicadores de las clases)

| Variable | Categorías |
|---|---|
| `vinculo_busqueda` | busca con 1 o 2 gestiones, busca con 3 o más, no busca por cuidado o familia, estudio, salud, desaliento, espera, jubilación o renta, u otra razón |
| `tiempo_sin_trabajo` | menos de 6 meses, 6 a 11, 12 a 35, 36 o más, nunca trabajó |
| `tiempo_calendario` (alternativa a la anterior) | mismo año, año anterior, 2 a 3 años, 4 o más, nunca trabajó |
| `motivo_salida` | fin de contrato, despido, cierre o fin de la cuenta propia, renuncia por estudio, cuidado o salud, otra renuncia, jubilación. Vacío si nunca trabajó |
| `estudia` | sí, no |

## Potenciales controles

| Grupo | Variables |
|---|---|
| Personales | `sexo`, `edad`, `edad_tramo`, `educacion`, `nacionalidad_chilena`, `pueblo_originario` |
| Hogar | `parentesco`, `estado_civil`, `hogar_personas`, `hogar_menores_6`, `hogar_menores_15`, `hogar_ocupados` |
| Comuna | pobreza por ingresos y multidimensional (2022), población (2024), proporción de ingresos municipales propios (2024) |
| Diseño muestral | `fact_cal`, `estrato`, `conglomerado`, `region`, `trimestre` |

`educacion` es el nivel más alto cursado, no necesariamente terminado. La tabla `variables` detalla qué códigos del INE forman cada categoría, y las columnas `ine_*` conservan las respuestas originales para poder recodificar.

## Limitaciones

- **Mes de salida en 2023.** Los archivos del INE casi siempre registran como "no sabe" el mes en que terminó el último trabajo cuando fue en 2023. Por eso `tiempo_sin_trabajo` no es comparable entre `2023-07` y `2024-10`.
- **Personas repetidas.** La ENE vuelve a entrevistar los mismos hogares. Los errores estándar deben considerarlo.
- **Estimaciones por comuna.** La mediana es de 15 casos por comuna y trimestre, por lo que no se deben publicar perfiles comunales.
- **Datos comunales de un solo año.** Sirven para comparar lugares, no para explicar cambios en el tiempo.
- **Términos de uso.** chile-hub marca los datos municipales (SINIM) como "términos en revisión". Conviene confirmarlos antes de publicar resultados que los usen.

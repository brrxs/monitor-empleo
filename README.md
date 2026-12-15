# Monitor del empleo

Indicadores oficiales del mercado laboral chileno desde 2010, para el recurso "Monitor del empleo" de agenda-publica.com.

- `actualizar.py` baja los datos y escribe `datos/empleo.json`. Solo reescribe el archivo si cambió algún dato.
  - INE, vía la API SDMX de SIMEL (`sdmx.ine.gob.cl/rest`): tasa de desocupación, ocupados, desocupados y tasa de ocupación informal de la ENE (trimestres móviles, nacional y 16 regiones, por sexo), e ingreso mediano real de la ESI (anual).
  - Superintendencia de Pensiones: solicitudes aceptadas y cotizantes del seguro de cesantía (mensual, total país).
  - Banco Central: índice de avisos laborales de internet (IALI), solo si existen las variables `BCCH_USER` y `BCCH_PASS` (cuenta gratuita de la API de la Base de Datos Estadísticos).
- Si una fuente falla, se conserva su dato anterior y el error queda en `errores` dentro del JSON.
- `.github/workflows/actualizar.yml` lo corre tres veces al día y sube los datos cuando cambian. Se puede lanzar a mano desde Actions.
- La página (`página web/sitio/recursos/empleo/`) lee los datos desde `raw.githubusercontent.com/brojasgonzalo/monitor-empleo/main/datos/` y, si no responde, desde su copia local. Al correr el script en este equipo, la copia local se actualiza sola.

- `mapa_chile.py` genera el contorno de las regiones que dibuja la página (`recursos/empleo/chile.js`) desde los límites del mapa del Censo. Se corre a mano junto a la carpeta del sitio y requiere `shapely`.

`actualizar.py` requiere `openpyxl` y `xlrd`.

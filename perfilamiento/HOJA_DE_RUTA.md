# Hoja de ruta del perfilamiento

El propósito de este documento es registrar qué se ha hecho, por qué se hizo así y qué falta. Última actualización: 23 de diciembre de 2026.

## Objetivo

El monitor muestra cuánto desempleo hay, pero no quiénes están detrás. Se busca identificar perfiles de personas sin trabajo, explicar quién pertenece a cada uno, seguir su evolución e informar políticas públicas. El uso previsto es primero una exploración interna, después una minuta o artículo y, finalmente, una sección del sitio.

## Decisiones tomadas

| Tema | Decisión | Razón |
|---|---|---|
| Fuente principal | Microdatos de la ENE | `empleo.json` solo tiene totales por región, sexo y trimestre. Un LCA necesita muchos casos individuales |
| Papel de chile-hub | Contexto comunal | No tiene datos de empleo, pero sí pobreza, población, educación y finanzas municipales |
| Población | Desocupados y fuerza de trabajo potencial | Incluye a quienes querrían trabajar y no cuentan como desocupados |
| Unidades | Personas, luego región y trimestre. Las comunas van en una tipología aparte | Hay muy pocos casos por comuna para estimar perfiles comunales |
| Período | 23 trimestres sin traslape, de enero de 2021 a septiembre de 2026 | El cuestionario cambió en 2020 y los trimestres móviles repiten entrevistas |
| Demografía | Se usa después de definir las clases | Así las clases no se limitan a repetir edad o sexo |
| Herramientas | Python para los datos, R para los modelos | Python ya se usa en el repositorio y R tiene más paquetes de LCA |

## Hecho en esta etapa

- [x] Descargar los 23 archivos trimestrales de la ENE.
- [x] Definir y recodificar variables relevantes y potenciales controles.
- [x] Reunir todas las fuentes en una base SQLite local con siete tablas.
- [x] Verificar la base y documentarla.

La base tiene **206.746 registros de 128.731 personas**: 83.064 registros de desocupados y 123.682 de la fuerza de trabajo potencial. Hay entre 6.818 y 10.133 registros por trimestre.

### Resultado de las verificaciones

| Verificación | Resultado |
|---|---|
| Ocupados y desocupados por región, sexo y trimestre frente a las cifras del INE | 2.346 cifras coinciden, con diferencia máxima de 0,5 personas |
| Cruce con comunas | Todos los registros tienen comuna |
| Duplicados y pesos | Sin personas repetidas en un trimestre ni pesos inválidos |
| Códigos desconocidos | Detienen el proceso |
| Falla simulada | La base anterior no se modifica |

### Hallazgos que afectan el modelo

1. **Falta el mes de salida para 2023.** Entre `2023-07` y `2024-10`, `tiempo_sin_trabajo` queda sin dato en 8% a 43% de los casos de cada trimestre. No es una falta al azar, porque afecta a quienes dejaron de trabajar en 2023. Se agregó `tiempo_calendario`, que solo usa el año y está casi completa, aunque su significado depende del mes de la entrevista.
2. **La búsqueda casi define el grupo.** Todos los desocupados buscan y solo 1.067 personas de la fuerza potencial lo hacen. Existe el riesgo de que las clases solo reproduzcan esa división oficial.
3. **`estudia` se superpone con no buscar por estudio.** El 57% de quienes estudian está en esa categoría. Esto puede violar el supuesto de independencia local.
4. **Se puede seguir a parte de las personas.** Un 37% aparece en más de un trimestre. Esto permitiría estudiar transiciones, pero quienes encuentran trabajo salen de la base actual.
5. **La disponibilidad no distingue.** Más del 99% está disponible para trabajar, por lo que no se propone como indicador.

## Por hacer

- [ ] **1. Revisar la codificación.** Acordar las categorías y decidir si se suman indicadores, porque cuatro son pocos y limitan el número de clases.
- [ ] **2. Resolver el problema de 2023.** Propuesta: estimar el modelo principal sin los trimestres `2023-07` a `2024-10` y contrastarlo con otro que use `tiempo_calendario` en todo el período. También conviene consultar al INE.
- [ ] **3. Estimar el LCA de personas en R.** Instalar `RSQLite` y un paquete de LCA. Comparar soluciones según ajuste, tamaño e interpretación, con los pesos de la encuesta, y revisar la dependencia local.
- [ ] **4. Probar la estabilidad.** Verificar que las clases signifiquen lo mismo entre trimestres y entre desocupados y fuerza potencial.
- [ ] **5. Explicar la pertenencia.** Relacionar las clases con variables personales, del hogar y de la comuna mediante un procedimiento de tres pasos.
- [ ] **6. Seguir los perfiles en el tiempo.** Calcular su proporción por región y trimestre, con márgenes de error y un mínimo de casos para publicar.
- [ ] **7. Construir la tipología comunal.** Aplicar un análisis de perfiles latentes a las 346 comunas.
- [ ] **8. Informar.** Redactar la minuta y luego preparar un JSON agregado para el sitio. Antes, confirmar los términos de uso de SINIM.
- [ ] **9. Opcional.** Crear una versión simple desde 2010 para comparar con el período previo a la pandemia, y automatizar la incorporación de trimestres nuevos.

## Preguntas abiertas

- ¿Conviene un solo modelo o dos, dado que la búsqueda casi separa a ambos grupos?
- ¿Interesa estudiar transiciones entre perfiles y hacia el empleo?
- ¿Quién leerá la minuta y qué decisión debería apoyar?
- ¿Qué perfiles y qué nivel territorial debería mostrar el sitio?

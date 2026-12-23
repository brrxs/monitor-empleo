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
| Modelos | Uno para desocupados y otro para la fuerza de trabajo potencial | El INE les hace preguntas distintas sobre la búsqueda, y un modelo único tendería a repetir la división oficial |
| Tiempo sin trabajo | Menos de 12 meses, 12 a 35, 36 o más, nunca trabajó | Doce meses es el umbral habitual del desempleo de larga duración y permite usar los 23 trimestres |
| Demografía | Se usa después de definir las clases | Así las clases no se limitan a repetir edad o sexo |
| Herramientas | Python para los datos, R para los modelos | Python ya se usa en el repositorio y R tiene más paquetes de LCA |

## Hecho en esta etapa

- [x] Descargar los 23 archivos trimestrales de la ENE.
- [x] Definir y recodificar variables relevantes y potenciales controles.
- [x] Reunir todas las fuentes en una base SQLite local con siete tablas.
- [x] Verificar la base y documentarla.
- [x] Corregir los hallazgos que podían dañar el modelo y acordar la codificación.
- [x] Crear una página para revisar los datos y los riesgos para los modelos (`inspeccion.py`).

La base tiene **206.746 registros de 128.731 personas**: 83.064 registros de desocupados y 123.682 de la fuerza de trabajo potencial. Hay entre 6.818 y 10.133 registros por trimestre.

### Resultado de las verificaciones

| Verificación | Resultado |
|---|---|
| Ocupados y desocupados por región, sexo y trimestre frente a las cifras del INE | 2.346 cifras coinciden, con diferencia máxima de 0,5 personas |
| Cruce con comunas | Todos los registros tienen comuna |
| Indicadores de búsqueda por grupo | Los canales están completos en desocupados y las razones en la fuerza potencial, sin mezclas entre grupos |
| Duplicados y pesos | Sin personas repetidas en un trimestre ni pesos inválidos |
| Códigos desconocidos | Detienen el proceso |
| Falla simulada | La base anterior no se modifica |

### Hallazgos que afectan el modelo

1. **Falta el mes de salida para 2023. Corregido en gran parte.** El INE conserva enero y febrero de 2023 y registra casi todos los demás meses como "no sabe". Ahora ese código se interpreta como marzo a diciembre, y se unieron los dos tramos de menos de 12 meses. El peor trimestre pasó de 43% a 19% sin dato. `2023-07` y `2023-10` quedaron en 3% o menos. Lo que falta se concentra entre `2024-01` y `2024-10` y no es al azar: casi todos esos casos llevan menos de 12 meses o de 12 a 35. El efecto sobre cada tramo está en el hallazgo 9. Se eliminó `tiempo_calendario`, que ya no hace falta.
2. **La búsqueda casi define el grupo. Resuelto con dos modelos.** Todos los desocupados buscan y solo 1.067 registros de la fuerza potencial lo hacen. Además, el número de gestiones casi no se asocia con las demás variables (V de Cramér de 0,08 o menos), por lo que se reemplazó por los cuatro canales de búsqueda más usados.
3. **`estudia` se superpone con no buscar por estudio. Resuelto.** En la fuerza potencial la asociación era de 0,81. Allí `estudia` deja de ser indicador y se conserva para describir las clases. En los desocupados se mantiene.
4. **Se puede seguir a parte de las personas.** Un 37% aparece en más de un trimestre. Esto permitiría estudiar transiciones, pero quienes encuentran trabajo salen de la base actual.
5. **La disponibilidad no distingue.** Más del 99% está disponible para trabajar, por lo que no se propone como indicador.
6. **Quedan asociaciones que vigilar.** En la fuerza potencial, `razon_no_busca` y `tiempo_sin_trabajo` tienen una V de 0,35. En los desocupados, las más altas son `estudia` con `jornada_buscada` (0,28) y consultar a empleadores con pedir ayuda a conocidos (0,27).
7. **Quien nunca trabajó no tiene motivo de salida.** Es el 10% de los desocupados y el 18% de la fuerza potencial. Si "no aplica" se cuenta como una respuesta más, `tiempo_sin_trabajo` y `motivo_salida` quedan ligados por construcción (V cercana a 0,6) y el modelo tendería a formar una clase solo con esas personas. En la base el motivo queda vacío en esos casos.
8. **Los indicadores de los desocupados se asocian poco.** Sin contar el par anterior, 18 de 27 pares tienen una V menor que 0,10. Puede que los datos no sostengan muchas clases.
9. **Los casos incompletos sesgan el tiempo sin trabajo, y los pesos no lo corrigen.** En `2024-04` falta algún indicador en el 24,1% de los desocupados sin ponderar y en el 24,4% con pesos. Los pesos corrigen a quién se entrevistó, no una respuesta que falta. La tabla compara lo ponderado con una estimación que reparte los casos dudosos como los de otros años. La dirección del sesgo cambia según el trimestre y puede confundirse con una tendencia.

   | Porcentaje ponderado → estimado | Menos de 12 meses | 12 a 35 meses | 36 meses o más | Nunca trabajó |
   |---|---|---|---|---|
   | Desocupados, `2024-01` | 61,6 → 64,1 | 15,7 → 15,7 | 10,9 → 9,9 | 11,8 → 10,3 |
   | Desocupados, `2024-04` | 63,7 → 66,8 | 12,3 → 14,4 | 13,4 → 10,7 | 10,7 → 8,1 |
   | Desocupados, `2024-07` | 69,3 → 66,9 | 10,4 → 14,4 | 11,0 → 10,3 | 9,4 → 8,4 |
   | Desocupados, `2024-10` | 64,4 → 60,5 | 13,0 → 18,7 | 11,7 → 11,0 | 10,9 → 9,8 |
   | Fuerza potencial, `2024-01` | 35,5 → 38,3 | 13,3 → 14,3 | 30,5 → 28,4 | 20,7 → 19,0 |
   | Fuerza potencial, `2024-04` | 36,4 → 41,3 | 11,9 → 14,4 | 33,7 → 29,2 | 18,0 → 15,2 |
   | Fuerza potencial, `2024-07` | 41,1 → 41,3 | 12,3 → 15,3 | 29,7 → 28,1 | 16,9 → 15,4 |
   | Fuerza potencial, `2024-10` | 34,6 → 34,3 | 10,9 → 14,2 | 30,8 → 29,4 | 23,7 → 22,1 |

10. **El problema de 2023 reaparece en 2026.** Quienes salieron en 2023 cumplen 36 meses durante 2026, y sin el mes no se sabe si llevan de 12 a 35 meses o 36 y más. En `2026-04` y `2026-07` no se puede clasificar a cerca del 90% de ellos. Esos casos son entre 3% y 4% de cada grupo.
11. **El sesgo casi no alcanza a las demás variables.** En 2024, descartar los casos sin tiempo sin trabajo cambia la composición por sexo, edad, educación, región y los demás indicadores en 0,8 puntos o menos. En una prueba con meses borrados, las asociaciones con el tiempo sin trabajo cambian en menos de 0,04. El riesgo principal parece estar en el tamaño de las clases y su evolución, aunque falta comprobarlo con los modelos.
12. **La estimación del sesgo depende de que 2023 haya sido un año normal.** Donde se conoce el mes, reduce el sesgo medio de los dos tramos en duda de cerca de 3 puntos a 0,5 en los desocupados y de cerca de 2 a 0,1 en la fuerza potencial. Con las salidas de 2020, al inicio de la pandemia, falla hasta en 10 puntos. Por eso ese año no se usa para comparar.

## Por hacer

- [x] **1. Revisar la codificación.** Los desocupados tienen ocho indicadores y la fuerza potencial, tres. `no_busca_espera` se separó en temporada y espera de respuesta. La duración de la búsqueda se descartó porque depende del tiempo sin trabajo.
- [ ] **2. Resolver el problema de 2023.** La codificación ya está corregida. Falta consultar al INE si los meses de marzo a diciembre de 2023 se registraron como "no sabe", y contrastar el modelo principal, con los 23 trimestres, con otro sin `2024-01` a `2024-10`. Ese segundo modelo aún contiene los casos de 2026, por lo que también conviene probar sin `2026-01` a `2026-07`.
- [ ] **3. Estimar los dos LCA de personas en R.** Instalar `RSQLite` y un paquete de LCA. Comparar soluciones según ajuste, tamaño e interpretación, con los pesos de la encuesta, y revisar la dependencia local. Los errores deben considerar a las personas repetidas. Para quienes nunca trabajaron, dejar el motivo de salida vacío, usar un paquete que admita respuestas incompletas y comparar con un modelo sin ellos. No descartar los casos incompletos ni esperar que los pesos los corrijan: probar imputación múltiple de los tramos dudosos con los otros años como referencia. Con tres indicadores, el modelo de la fuerza potencial admite menos clases y permite revisar menos su ajuste.
- [ ] **4. Probar la estabilidad.** Verificar que las clases signifiquen lo mismo entre trimestres, en cada modelo por separado.
- [ ] **5. Explicar la pertenencia.** Relacionar las clases con variables personales, del hogar y de la comuna mediante un procedimiento de tres pasos.
- [ ] **6. Seguir los perfiles en el tiempo.** Calcular su proporción por región y trimestre, con márgenes de error y un mínimo de casos para publicar.
- [ ] **7. Construir la tipología comunal.** Aplicar un análisis de perfiles latentes a las 346 comunas.
- [ ] **8. Informar.** Redactar la minuta y luego preparar un JSON agregado para el sitio. Antes, confirmar los términos de uso de SINIM.
- [ ] **9. Opcional.** Crear una versión simple desde 2010 para comparar con el período previo a la pandemia, y automatizar la incorporación de trimestres nuevos.

## Preguntas abiertas

- ¿Interesa estudiar transiciones entre perfiles y hacia el empleo?
- ¿Quién leerá la minuta y qué decisión debería apoyar?
- ¿Qué perfiles y qué nivel territorial debería mostrar el sitio?

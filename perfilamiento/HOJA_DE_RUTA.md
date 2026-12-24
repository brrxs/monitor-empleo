# Hoja de ruta del perfilamiento

El propósito de este documento es registrar qué se ha hecho, por qué se hizo así y qué falta. Última actualización: 23 de diciembre de 2026.

## Objetivo

El monitor muestra cuánto desempleo hay, pero no quiénes están detrás. Se busca identificar perfiles de personas sin trabajo, explicar quién pertenece a cada uno, seguir su evolución e informar políticas públicas. El uso previsto es primero una exploración interna, después una minuta o artículo y, finalmente, una sección del sitio.

## Decisiones tomadas

| Tema | Decisión | Razón |
|---|---|---|
| Fuente principal | Microdatos de la ENE | `empleo.json` solo tiene totales por región, sexo y trimestre. Un LCA necesita muchos casos individuales |
| Contexto comunal | chile-hub, censo 2024 y empresas del SII | chile-hub aporta pobreza, población, educación y finanzas municipales. El censo aporta empleo y ramas de los residentes, y el SII, rentas y trabajo formal |
| Población | Desocupados y fuerza de trabajo potencial | Incluye a quienes querrían trabajar y no cuentan como desocupados |
| Unidades | Personas, luego región y trimestre. Las comunas van en una tipología aparte | Hay muy pocos casos por comuna para estimar perfiles comunales |
| Período | La base cubre 23 trimestres sin traslape, de enero de 2021 a septiembre de 2026. Los modelos usan los siete desde `2025-01`, juntos | El mes de salida de 2023 falta casi siempre y distorsiona 2024. Los trimestres móviles repiten entrevistas |
| Modelos | Clases latentes solo para los desocupados. En la fuerza potencial, los perfiles son las razones para no buscar | El INE les hace preguntas distintas. En la fuerza potencial, tres indicadores alcanzan para poco y la razón ya separa a los grupos |
| Tiempo sin trabajo | Menos de 12 meses, 12 a 35, 36 o más, nunca trabajó | Doce meses es el umbral habitual del desempleo de larga duración |
| Demografía | Se usa después de definir las clases | Así las clases no se limitan a repetir edad o sexo |
| Tipos de comuna | Se definen por pobreza, envejecimiento, tamaño y recursos municipales. El empleo solo los describe | Así se puede preguntar si el empleo difiere entre tipos |
| Características y clases | Primero las clases y sus predictores. Los caminos (origen, situación del hogar, clase) solo si las clases son claras | La mayoría de las personas se observa una vez, de modo que los caminos no serían causales |
| Herramientas | Python, con StepMix para las clases | Es gratuito, admite respuestas incompletas y evita sumar R al proceso. Coincide con `poLCA` de R en los mismos datos |

## Hecho en esta etapa

- [x] Descargar los 23 archivos trimestrales de la ENE.
- [x] Definir y recodificar variables relevantes y potenciales controles.
- [x] Reunir todas las fuentes en una base SQLite local, hoy con diez tablas.
- [x] Verificar la base y documentarla.
- [x] Corregir los hallazgos que podían dañar el modelo y acordar la codificación.
- [x] Crear una página para revisar los datos y los riesgos para los modelos (`inspeccion.py`).
- [x] Sumar a la base el censo 2024, las empresas del SII y los totales comunales de la ENE.
- [x] Hacer un primer boceto de la tipología comunal (`tipologia.py`).
- [x] Estimar las clases de los desocupados y describir los perfiles de la fuerza potencial (`modelos.py`).
- [x] Crear dos páginas para comparar las soluciones alternativas, una de personas y otra de comunas (`resultados.py`).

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
| Censo 2024 | 346 comunas y 18.480.432 personas. La población de cada comuna es igual a la que ya estaba en la base |
| SII | Todas las comunas se reconocen por nombre. Quedan fuera 19 trabajadores sin comuna, de 9.913.491 |
| Clases con datos simulados | Recupera tamaños y perfiles conocidos, con error máximo de 5 puntos |
| Clases frente a `poLCA` | Misma verosimilitud con una, dos y tres clases, sin pesos |
| Repetición | Con las mismas semillas, los dos informes salen idénticos |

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

### Resultados de los primeros modelos

Los detalles están en `local/modelos.md` y `local/tipologia.md`, y las alternativas, en `local/personas.html` y `local/comunas.html`. Todo es exploratorio.

1. **La trayectoria laboral da tres clases de desocupados.** Sin los canales de búsqueda quedan personas que salieron hace poco de un trabajo (74%), personas con mucho tiempo sin trabajar o que lo dejaron por estudio, cuidado o salud (19%) y estudiantes que buscan sobre todo jornada parcial (7%). Los nombres son provisorios. Los tamaños de las dos primeras tienen un margen de cerca de 5 puntos. Una cuarta clase también es estable: separa a los recién salidos entre quienes buscan solo jornada completa y quienes aceptan otras. Mejora menos el ajuste y deja más dudas, porque solo 42% de las personas tiene una clase con probabilidad de 0,80 o más, frente a 70% con tres.
2. **Los canales de búsqueda agregan estilos, no trayectorias.** Con los ocho indicadores, el ajuste mejora con claridad hasta seis clases. Cuatro de ellas tienen trayectorias casi iguales y solo difieren en cómo buscan: empleadores y contactos, avisos, solo currículum, o todos los canales. Las otras dos se parecen a las clases 2 y 3 de trayectoria.
3. **No hay un factor único de intensidad de búsqueda.** Las correlaciones entre canales van de -0,18 a 0,42, por lo que se descartó un factor continuo.
4. **Las clases resisten los cambios probados, pero no separan con nitidez.** Al estimar solo 2025, solo 2026 o con los tiempos dudosos en cada extremo, entre 88% y 99% de los casos queda en la misma clase. Al excluir a quienes nunca trabajaron tampoco cambia la asignación (95% o más), aunque el perfil de los estudiantes varía hasta 20 puntos en alguna respuesta. La entropía es de 0,70 con tres clases y de 0,62 con seis, así que muchas personas tienen una clase dudosa. Las clases deben usarse como probabilidades, no como etiquetas.
5. **Sexo, edad y niños pequeños distinguen la clase de larga duración.** A igualdad de las demás características, se espera en ella a 30% de las mujeres y 8% de los hombres, a 62% de quienes tienen 65 años o más, y a 32% de quienes viven con menores de 6 años frente a 17% del resto. Son asociaciones, no efectos.
6. **El tipo de comuna casi no distingue las clases de trayectoria.** Las diferencias caben en los márgenes de error, salvo que hay algo más de estudiantes en las comunas urbanas con recursos.
7. **En la fuerza potencial pesa el cuidado.** Es la razón de 24% del grupo: 32% entre las mujeres y 8% entre los hombres, a igualdad de lo demás.
8. **Las comunas forman un gradiente más que grupos separados.** Se describen cuatro tipos, pero 56 de 344 comunas tienen una probabilidad menor que 0,80 de pertenecer al suyo. Las más pobres y envejecidas tienen menos participación laboral y más fuerza potencial, pero no claramente más desocupación. El tipo explica solo 10% de las diferencias de desocupación en el censo y 39% de las de participación. Un índice continuo con las mismas variables explica 28% y 61%.
9. **StepMix 3.0 ignora los pesos en su estimación de tres pasos.** No avisa. Por eso ese paso se programó en `modelos.py`; sin pesos, da lo mismo que StepMix.

## Por hacer

- [x] **1. Revisar la codificación.** Los desocupados tienen ocho indicadores y la fuerza potencial, tres. `no_busca_espera` se separó en temporada y espera de respuesta. La duración de la búsqueda se descartó porque depende del tiempo sin trabajo.
- [ ] **2. Resolver el problema de 2023.** Los modelos lo evitan al partir en `2025-01`. Los casos de 2026 que siguen en duda se probaron en su menor y su mayor tramo posible, y las clases casi no cambian. Esa prueba reemplaza la imputación múltiple. Falta consultar al INE si los meses de marzo a diciembre de 2023 se registraron como "no sabe", lo que permitiría sumar 2024.
- [ ] **3. Elegir las clases de los desocupados.** El modelo ya está estimado y `local/personas.html` permite comparar las alternativas. Falta decidir entre tres clases de trayectoria, seis con búsqueda, o tres de trayectoria con el estilo de búsqueda como dimensión aparte, y ponerles nombre.
- [x] **4. Probar la estabilidad.** Las clases se reestimaron por separado en 2025 y en 2026. Falta repetirlo si se agregan años.
- [ ] **5. Explicar la pertenencia.** La regresión de tres pasos con variables personales, del hogar y de la comuna está hecha. Después de elegir las clases, estimar los caminos desde sexo, edad, educación y tipo de comuna hacia la situación del hogar y la clase.
- [ ] **6. Seguir los perfiles en el tiempo.** Ya está su tamaño por trimestre. En los desocupados ningún cambio supera con claridad el margen de error. En la fuerza potencial, el estudio varía entre 16% y 23%. Falta por región, con un mínimo de casos para publicar.
- [ ] **7. Terminar la tipología comunal.** Hay un boceto con cuatro tipos. Falta decidir si se usan tipos o un índice continuo, porque los datos muestran un gradiente. `local/comunas.html` permite comparar las 28 soluciones.
- [ ] **8. Informar.** Redactar la minuta y luego preparar un JSON agregado para el sitio. Antes, confirmar los términos de uso de SINIM.
- [ ] **9. Opcional.** Crear una versión simple desde 2010 para comparar con el período previo a la pandemia, y automatizar la incorporación de trimestres nuevos.

## Preguntas abiertas

- ¿Interesa estudiar transiciones entre perfiles y hacia el empleo?
- ¿Quién leerá la minuta y qué decisión debería apoyar?
- ¿Qué perfiles y qué nivel territorial debería mostrar el sitio?

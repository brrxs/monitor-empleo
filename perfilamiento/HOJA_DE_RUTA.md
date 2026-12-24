# Hoja de ruta del perfilamiento

El propósito de este documento es registrar qué se ha hecho, por qué se hizo así y qué falta. Última actualización: 24 de diciembre de 2026.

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
| Modelo comunal | Compara la desocupación, las ocupaciones elementales y la informalidad de cada comuna con lo esperable según 22 condiciones de sus residentes y su región | Interesa explicar diferencias, y las comunas forman un gradiente más que grupos |
| Variables excluidas | La pobreza, la discapacidad y los recursos municipales no se usan para calcular lo esperable | Pueden ser en parte consecuencia del desempleo, y agregar la pobreza no cambia las brechas de desocupación |
| Tipos de comuna | Seis tipos, formados con las mismas 22 condiciones. Son una etiqueta para leer el mapa | Una de cada cuatro comunas queda entre dos tipos |
| Importancia de las variables | Cada variable se prueba por separado y solo se descuentan siete condiciones de fondo: escolaridad, dos tramos de edad, inmigrantes, pueblos originarios, ruralidad y población | Descontar todo a la vez ocultaba la escolaridad y cambiaba el signo de otras variables, porque los oficios y las ramas se superponen con ella |
| Vuelta por distrito | El mismo análisis se repite en los distritos censales y entre distritos de una misma comuna | Con 325 comunas quedan variables sin resolver, y comparar dentro de la comuna elimina lo que esta comparte |
| Lasso | Se usa como prueba de solidez, no para elegir variables | En datos simulados, cerca de dos tercios de las que elegía eran falsas |
| Perfiles de territorios | Se comparan 440 alternativas en distritos y comunas, con y sin componentes principales y demografía. Se elige con una regla fijada antes: estabilidad de 0,75 o más y perfiles de entre 5% y 40% de los lugares. Entre las que cumplen, la que más explica de la desocupación en otras comunas; si la diferencia es menor que 2 puntos, una que no use la desocupación | Los tipos de comuna se superponen y dicen poco sobre la desocupación. Los cortes de la regla son propios |
| Distritos de frontera | Los que conservan su perfil en menos de 80% de las repeticiones se informan como «entre» dos perfiles | Resultan de cortar un continuo y ninguna opción probada los elimina. El corte es propio |
| Tercer componente | No forma los perfiles. Se informa como un rasgo aparte de cada distrito | Usarlo para agrupar aumenta la frontera y no ayuda a explicar la desocupación. Como rasgo aparte agrega algo, aunque solo sin demografía |
| Características y clases | Primero las clases y sus predictores. Los caminos (origen, situación del hogar, clase) solo si las clases son claras | La mayoría de las personas se observa una vez, de modo que los caminos no serían causales |
| Herramientas | Python, con StepMix para las clases | Es gratuito, admite respuestas incompletas y evita sumar R al proceso. Coincide con `poLCA` de R en los mismos datos |

## Hecho en esta etapa

- [x] Descargar los 23 archivos trimestrales de la ENE.
- [x] Definir y recodificar variables relevantes y potenciales controles.
- [x] Reunir todas las fuentes en una base SQLite local, hoy con doce tablas.
- [x] Verificar la base y documentarla.
- [x] Corregir los hallazgos que podían dañar el modelo y acordar la codificación.
- [x] Crear una página para revisar los datos y los riesgos para los modelos (`inspeccion.py`).
- [x] Sumar a la base el censo 2024, las empresas del SII y los totales comunales de la ENE.
- [x] Hacer un primer boceto de la tipología comunal y reemplazarlo por un modelo de brechas (`tipologia.py`).
- [x] Estimar las clases de los desocupados y describir los perfiles de la fuerza potencial (`modelos.py`).
- [x] Crear dos páginas, una para comparar los modelos de personas y otra con todos los resultados comunales (`resultados.py`).
- [x] Evaluar 75 variables comunales y ordenarlas según su asociación con la desocupación (`importancia.py`).
- [x] Comparar técnicas para agrupar distritos y comunas, y mostrar los resultados en una página aparte (`perfiles.py`).
- [x] Separar los distritos de núcleo y de frontera, evaluar un tercer componente y comprobar los perfiles con la ENE de 2021 a 2026.
- [x] Comprobar cuánto dependen los perfiles de distritos de resumir las 34 variables en dos componentes.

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
| Informalidad por trimestre | Coincide con la tasa nacional del INE en los 23 trimestres |
| Brechas con datos simulados | Los márgenes de 95% contienen la brecha real entre 93% y 97% de las veces. La parte regional se subestima cerca de una quinta parte y las brechas de informalidad, cerca de la mitad |
| Página de comunas | Cinco comunas coinciden con los archivos originales, y las cifras del informe, con las de la página |
| Distritos censales | La suma de los distritos es igual al total de cada comuna en todas las cifras |
| Importancia con desocupación repartida al azar | En 150 repeticiones, ninguna variable resulta consistente |
| Importancia con efectos simulados | Tres efectos conocidos se reconocen en 98% o más de 150 repeticiones, y un rasgo propio de la comuna se distingue siempre. Los márgenes de 95% contienen el valor real entre 97% y 98% de las veces |
| Perfiles con grupos simulados | Las cinco técnicas recuperan cuatro grupos conocidos, con un parecido de 0,89 a 0,99 (1 es idéntico) |
| Perfiles sin grupos simulados | Solo 2 de 40 soluciones aparecen como más separadas que el azar, lo esperable. Algunas llegan a una estabilidad de 0,90, de modo que ser estable no prueba que haya grupos |
| Perfiles con desocupación repartida al azar | Lo que explican queda entre -2% y 0% |
| Página de perfiles | Las 440 alternativas se abren sin errores. Los tamaños, las tasas y los márgenes coinciden con `perfiles.csv` |
| Frontera con grupos simulados | Los casos de frontera quedan a medio camino entre los dos grupos, y con grupos separados no aparece ninguno |
| Desocupación por perfil y año con datos simulados | Recupera cifras conocidas con un sesgo menor que 0,1 puntos. Los márgenes de 95% las contienen entre 91% y 96% de las veces, y el valor más bajo es el del perfil 5, que predomina en pocas comunas |
| Desocupados y fuerza de trabajo de la ENE por año | Iguales a la suma de `ene_comunal` |
| Perfiles tras agregar la frontera y el tercer componente | Las 440 alternativas conservan los mismos grupos y cifras |
| Perfiles sin resumir las variables | Agrupar con los 34 componentes da los mismos grupos que agrupar con las 34 variables. K-medias necesita más inicios en este caso: con 5, la frontera parece ser de 31%, y con 50 o 100 queda en 22%. Las 440 alternativas y `perfiles.csv` no cambian |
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

Los detalles están en `local/modelos.md` y `local/personas.html`, y los de comunas, en `local/comunas.html`. Todo es exploratorio.

1. **La trayectoria laboral da tres clases de desocupados.** Sin los canales de búsqueda quedan personas que salieron hace poco de un trabajo (74%), personas con mucho tiempo sin trabajar o que lo dejaron por estudio, cuidado o salud (19%) y estudiantes que buscan sobre todo jornada parcial (7%). Los nombres son provisorios. Los tamaños de las dos primeras tienen un margen de cerca de 5 puntos. Una cuarta clase también es estable: separa a los recién salidos entre quienes buscan solo jornada completa y quienes aceptan otras. Mejora menos el ajuste y deja más dudas, porque solo 42% de las personas tiene una clase con probabilidad de 0,80 o más, frente a 70% con tres.
2. **Los canales de búsqueda agregan estilos, no trayectorias.** Con los ocho indicadores, el ajuste mejora con claridad hasta seis clases. Cuatro de ellas tienen trayectorias casi iguales y solo difieren en cómo buscan: empleadores y contactos, avisos, solo currículum, o todos los canales. Las otras dos se parecen a las clases 2 y 3 de trayectoria.
3. **No hay un factor único de intensidad de búsqueda.** Las correlaciones entre canales van de -0,18 a 0,42, por lo que se descartó un factor continuo.
4. **Las clases resisten los cambios probados, pero no separan con nitidez.** Al estimar solo 2025, solo 2026 o con los tiempos dudosos en cada extremo, entre 88% y 99% de los casos queda en la misma clase. Al excluir a quienes nunca trabajaron tampoco cambia la asignación (95% o más), aunque el perfil de los estudiantes varía hasta 20 puntos en alguna respuesta. La entropía es de 0,70 con tres clases y de 0,62 con seis, así que muchas personas tienen una clase dudosa. Las clases deben usarse como probabilidades, no como etiquetas.
5. **Sexo, edad y niños pequeños distinguen la clase de larga duración.** A igualdad de las demás características, se espera en ella a 30% de las mujeres y 8% de los hombres, a 62% de quienes tienen 65 años o más, y a 33% de quienes viven con menores de 6 años frente a 17% del resto. Son asociaciones, no efectos.
6. **El tipo de comuna casi no distingue las clases de trayectoria.** Con los seis tipos nuevos, las diferencias siguen dentro de los márgenes de error, salvo que hay algo más de estudiantes en las comunas urbanas de alta escolaridad (9% frente a 5% en las agrícolas y en las pequeñas). Sí cambia la forma de buscar: la clase que busca sobre todo por avisos reúne a cerca de 8% de los desocupados en esas dos y a 29% en las urbanas de comercio y transporte.
7. **En la fuerza potencial pesa el cuidado.** Es la razón de 24% del grupo: 32% entre las mujeres y 8% entre los hombres, a igualdad de lo demás.
8. **Las condiciones de los residentes explican buena parte de las diferencias entre comunas.** El modelo acierta 75% de las diferencias de desocupación, 85% de las de ocupaciones elementales y 72% de las de informalidad, medido en comunas que no usó. Con las cinco variables anteriores y la región, las cifras eran 43%, 55% y 64%. Parte del 85% no es un hallazgo, porque las ocupaciones elementales dependen casi por definición de la escolaridad y la agricultura.
9. **La antigua zona del carbón destaca en desocupación.** Curanilahue tiene 15,2% y se esperaba 9,2%. Los Álamos tiene 15,0% y se esperaba 9,4%. Coronel también supera lo esperable. En total se destacan 15 de 325 comunas, cerca de las que se esperarían por azar, de modo que la lista sirve para mirar casos y no prueba que tengan un problema propio.
10. **Las brechas de informalidad son frágiles.** Se destacan cinco de 280 comunas, y solo dos se mantienen al agregar la pobreza. En desocupación se mantienen las 15 y en ocupaciones elementales, las 14. Al dar el mismo peso a todas las comunas, en desocupación quedan 7 de 15.
11. **La región recoge lo que comparten las vecinas.** Sin ella, las comunas cercanas se parecen en lo que el modelo no explica (índice de Moran de 0,21 en desocupación). Con ella baja a 0,05, en el límite de lo atribuible al azar (p = 0,052).
12. **Los tipos de comuna son difusos.** Con mejores variables siguen sin aparecer grupos nítidos: 81 de 325 comunas quedan entre dos tipos.
13. **StepMix 3.0 ignora los pesos en su estimación de tres pasos.** No avisa. Por eso ese paso se programó en `modelos.py`; sin pesos, da lo mismo que StepMix.
14. **La escolaridad es la condición que más se asocia con la desocupación.** Una desviación estándar más de escolaridad entre comunas se asocia con 1,9 puntos menos de desocupación, y con 1,3 puntos menos entre distritos de una misma comuna. También son consistentes en las cuatro comparaciones la ruralidad y los agricultores calificados, con menos desocupación, y los operadores de máquinas, la minería, los oficios manuales, los hogares con menores de edad y la electricidad y el gas, con más.
15. **La población y las empresas por habitante solo se pueden comprobar entre comunas.** Las comunas más pobladas tienen más desocupación (1,2 puntos) y las que tienen más empresas por habitante, menos (0,6 puntos).
16. **La relación con los inmigrantes casi desaparece dentro de las comunas.** Entre comunas hay un punto menos de desocupación por desviación estándar. Entre distritos de una misma comuna la diferencia es de 0,2 y no se distingue de cero. Es probable que refleje otra característica de las comunas donde viven.
17. **La agricultura y los técnicos cambian de signo según lo que se descuente.** No conviene informarlos por separado.
18. **La pobreza no agrega evidencia clara.** Descontadas las condiciones de fondo, su relación con la desocupación cae dentro del margen de error al comparar comunas de una misma región.
19. **Cinco perfiles de distritos funcionan mejor que los tipos de comuna.** Salen de resumir 34 variables de trabajo y territorio en dos componentes y agrupar con k-medias. Explican 26% de las diferencias de desocupación en comunas que no se usaron, con una estabilidad de 0,90. Por comuna, los seis tipos actuales explican 8% y la mejor alternativa que cumple la regla, 21%.
20. **Los perfiles van de lo rural a lo urbano de alta escolaridad.** La desocupación es de 9,1% en los agrícolas, 9,5% en los de pueblos y ciudades intermedias, 9,9% en los urbanos de servicios y comercio, 7,6% en los urbanos de técnicos y arriendo y 5,1% en los de profesionales. El tercero reúne a 45% de los desocupados. Los tres primeros casi no se distinguen por su desocupación, sino por sus condiciones. Estas descripciones no son nombres definitivos.
21. **Siguen siendo cortes de un continuo.** El 11% de los distritos cambia de perfil con facilidad, y un método que solo reconoce concentraciones claras deja sin grupo a 46% o más. Los dos componentes conservan 49% de la variación.
22. **Sacar la demografía casi no cambia los perfiles.** Con ella, 90% de los distritos queda en el mismo perfil y se explica 24%. El perfil más pequeño tiene 5,05% de los distritos, apenas sobre el mínimo. Si ese corte subiera, la regla elegiría la versión con demografía.
23. **Los distritos de frontera no se pueden eliminar, pero sí identificar.** Son 11% de los distritos y 13% de la fuerza de trabajo, y casi siempre alternan entre los mismos dos perfiles. Asignar el perfil más repetido no los reduce, y no volver a estimar los componentes los baja solo a 9%. Con cuatro perfiles son 8%, pero se explica 18%. Al dejar solo los núcleos, la desocupación de cada perfil cambia 0,2 puntos o menos.
24. **Un tercer componente cambia poco los perfiles.** Opone lugares con más minería, operadores de máquinas y administración pública, como Calama y Copiapó, a otros con más servicio doméstico y trabajo independiente, como Lo Barnechea y Vitacura. Al usarlo para agrupar, 92% de los distritos queda en el mismo perfil, la frontera sube a 15% y se explica 24%. Como rasgo aparte, lo que se explica sube de 26% a 28%, pero esa ganancia no aparece si se incluye la demografía. Es menos estable que los dos primeros.
25. **Los perfiles no juntan años, y la encuesta confirma solo una parte del orden.** Provienen de una medición, el censo 2024. Según la ENE, el perfil 3 supera al 5 todos los años entre 2021 y 2026. En cambio, los agrícolas tienen 9,0% en el censo y entre 5,9% y 8,2% en la encuesta. En 2021, 2022 y 2026, el perfil 4 queda casi igual que el 3. Conviene usarlos para describir condiciones y no como un orden fijo de desocupación.
26. **Los perfiles dependen poco de resumir las variables, pero sin el resumen son menos estables.** Al agrupar con las 34 variables, 182 de 2.159 distritos (8,4%) cambian de perfil. Cerca de la mitad ya estaba en la frontera, y en el núcleo cambia 4,5%. La desocupación de cada perfil varía 0,2 puntos o menos y se explica 23% en vez de 26%. En cambio, la frontera sube de 11% a 22%. Hay una segunda solución casi igual de buena, que divide a los distritos rurales en dos y une a los de profesionales con parte de los de técnicos y arriendo. En 13 de 50 repeticiones el resultado se parece más a ella. En 11 de las 50 el perfil 5 desaparece, por lo que ninguno de sus distritos lo conserva más de 78% de las veces y todos quedan bajo el corte de 80%. Con o sin resumen, los cinco perfiles recogen 42% a 43% de la variación de las variables, de modo que ninguno describe por completo a un distrito.

## Por hacer

- [x] **1. Revisar la codificación.** Los desocupados tienen ocho indicadores y la fuerza potencial, tres. `no_busca_espera` se separó en temporada y espera de respuesta. La duración de la búsqueda se descartó porque depende del tiempo sin trabajo.
- [ ] **2. Resolver el problema de 2023.** Los modelos lo evitan al partir en `2025-01`. Los casos de 2026 que siguen en duda se probaron en su menor y su mayor tramo posible, y las clases casi no cambian. Esa prueba reemplaza la imputación múltiple. Falta consultar al INE si los meses de marzo a diciembre de 2023 se registraron como "no sabe", lo que permitiría sumar 2024.
- [ ] **3. Elegir las clases de los desocupados.** El modelo ya está estimado y `local/personas.html` permite comparar las alternativas. Falta decidir entre tres clases de trayectoria, seis con búsqueda, o tres de trayectoria con el estilo de búsqueda como dimensión aparte, y ponerles nombre.
- [x] **4. Probar la estabilidad.** Las clases se reestimaron por separado en 2025 y en 2026. Falta repetirlo si se agregan años.
- [ ] **5. Explicar la pertenencia.** La regresión de tres pasos con variables personales, del hogar y de la comuna está hecha. Después de elegir las clases, estimar los caminos desde sexo, edad, educación y tipo de comuna hacia la situación del hogar y la clase.
- [ ] **6. Seguir los perfiles en el tiempo.** Ya está su tamaño por trimestre. En los desocupados ningún cambio supera con claridad el margen de error. En la fuerza potencial, el estudio varía entre 16% y 23%. Falta por región, con un mínimo de casos para publicar.
- [ ] **7. Revisar el modelo comunal.** La segunda versión está en `local/comunas.html`. Ya está el orden de las variables según su asociación con la desocupación. Falta que se revisen las comunas destacadas, los nombres de los tipos y si conviene sumar otras fuentes.
- [ ] **8. Elegir los perfiles de territorios.** La comparación está en `local/perfiles.html`. Los componentes principales con dos dimensiones quedan como base. Falta ponerle nombre a cada perfil y decidir si reemplazan a los tipos de comuna.
- [ ] **9. Informar.** Redactar la minuta y luego preparar un JSON agregado para el sitio. Antes, confirmar los términos de uso de SINIM.
- [ ] **10. Opcional.** Crear una versión simple desde 2010 para comparar con el período previo a la pandemia, y automatizar la incorporación de trimestres nuevos.

## Preguntas abiertas

- ¿Interesa estudiar transiciones entre perfiles y hacia el empleo?
- ¿Quién leerá la minuta y qué decisión debería apoyar?
- ¿Interesa saber si los distritos cambiaron de perfil? Habría que sumar el censo 2017 y revisar si sus variables son comparables.
- ¿Qué perfiles y qué nivel territorial debería mostrar el sitio?

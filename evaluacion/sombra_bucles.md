# Señales de bucle en sombra

Detector 2.0.0. Esta medición no cambia el riesgo de producción ni los umbrales.
No se ajustó ningún umbral con estos videos. La señal sombra es haber medido un bucle, con inicio, fin, duración y periodo.
No predice sanciones de TikTok Shop.

El resultado de moderación solo aparece cuando fue indicado. En el resto queda desconocido.
El riesgo visual, la gravedad técnica, el riesgo global estimado y la confianza siguen en columnas distintas.

Videos medidos: 18. Bucles que no entran en el hallazgo porque duran menos de min_finding_s: 4.

- `4f0e309c655ffa9ba4a9cdf82cb7572f.mp4`: bucle de 13.147 s a 14.19 s (1.043 s, periodo 0.626 s). La duración 1.043 s es menor que min_finding_s (1.2 s). El riesgo de producción no usa este intervalo como hallazgo.
- `53753fd2a49429666ca9aa2e2ec68243.mp4`: bucle de 13.564 s a 14.608 s (1.043 s, periodo 0.626 s). La duración 1.043 s es menor que min_finding_s (1.2 s). El riesgo de producción no usa este intervalo como hallazgo.
- `e9a918652cbee53787952a2d76b94988.mp4`: bucle de 12.521 s a 13.147 s (0.626 s, periodo 0.626 s). La duración 0.626 s es menor que min_finding_s (1.2 s). El riesgo de producción no usa este intervalo como hallazgo.
- `c93a4d5d192db4eb6a15a165cbc73c42.mp4`: bucle de 1.461 s a 2.295 s (0.835 s, periodo 0.626 s). La duración 0.835 s es menor que min_finding_s (1.2 s). El riesgo de producción no usa este intervalo como hallazgo.

El informe de producción solo copia el intervalo cuando el bucle entra en un hallazgo. Por eso un bucle más corto quedaba como señal sí/no sin inicio ni fin.

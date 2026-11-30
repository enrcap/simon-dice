# Informe de evaluación — Simón Dice

Esta plantilla debe rellenarse con observaciones reales. No sustituye las pruebas con participantes.

## Configuración

- Fecha y versión del código:
- Ordenador, cámara, resolución y frecuencia observada:
- Distancia a cámara y condiciones de iluminación:
- Parámetros del juego y secuencia/semilla:
- Número de personas de ajuste y de evaluación (grupos separados):
- Identificadores anónimos de participantes:
- Archivos JSONL, anotaciones y vídeo asociados:

## Protocolo

Usar participantes distintos para ajustar y evaluar. Incluir órdenes válidas, trampas, lateralidad equivocada, ambas manos con desfase, anticipación, brazos ocultos y salidas del encuadre. Repetir cada condición varias veces, alternando quién la ejecuta. Anotar desde el vídeo antes de consultar los resultados automáticos. Para cada caso, identificar sesión, intento y jugador; no usar solo el número de ronda porque una ronda puede repetirse.

## Resultados

| Métrica | Valor real | Denominador / condiciones |
|---|---|---|
| Intentos completados | Pendiente | |
| Intentos invalidados por visibilidad | Pendiente | Todos los intentos completados |
| Filas anotadas válidas | Pendiente | Jugador × intento |
| Errores de gesto | Pendiente | Filas anotadas válidas |
| Eliminaciones incorrectas | Pendiente | Casos que debían sobrevivir |
| Eliminaciones omitidas | Pendiente | Casos que debían eliminarse |
| Latencia media / mediana / p95 | Pendiente | Inicio → confirmación del gesto |

Adjuntar matriz de confusión de `tools/evaluate.py`. Aclarar si hay filas sin anotar y si se excluyeron sesiones; justificar cualquier exclusión antes de interpretar métricas. Separar casos ordinarios de los ensayos deliberados de oclusión.

## Errores reales

| Sesión / intento / jugador | Esperado | Observado | Evidencia del vídeo | Hipótesis | Mejora propuesta |
|---|---|---|---|---|---|
| Pendiente | | | | | |

Incluir al menos un caso de confusión de gesto y uno de falta de visibilidad si aparecen. Si no aparecen, indicarlo junto al tamaño de muestra; no fabricar ejemplos. Distinguir la observación de la hipótesis sobre su causa.

## Interpretación

- ¿Qué gestos se confunden más y en qué personas/condiciones?
- ¿El margen entre manos evita dos eventos sin perjudicar demasiado la latencia?
- ¿Cuántas rondas se repiten por conservación de identidad o articulaciones ocultas?
- ¿El sistema protege frente a eliminaciones incorrectas? ¿A costa de qué tasa de invalidación?
- ¿Qué cambiarías: encuadre, umbrales por persona, estimador, seguimiento o protocolo?
- ¿Cómo validarías la mejora con otro conjunto de participantes sin sobreajustar a estos errores?

## Portfolio

Preparar un vídeo breve con permiso de las personas: montaje, orden válida, trampa, explicación visual de una eliminación y cierre con las métricas reales. Añadir una limitación observada y una mejora concreta. Evitar presentar el modo simulado como evidencia de funcionamiento con cámara.

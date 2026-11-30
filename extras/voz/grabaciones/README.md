# Voz de Simón Dice

Las frases se han generado con [Piper](https://github.com/OHF-Voice/piper1-gpl) y el modelo de español de España `es_ES-davefx-medium`. [Ficha del modelo](https://huggingface.co/datasets/rhasspy/piper-checkpoints/blob/main/es/es_ES/davefx/medium/MODEL_CARD)

El juego reproduce estos WAV locales y abre la respuesta al finalizar cada orden. Incluye ocho frases de órdenes y trampas, las instrucciones, la prueba de audio y los avisos de final de partida. El ejecutable incluye las grabaciones.

Un tono suave precede a la voz en la misma pista para dar tiempo a que se active la salida de audio. Dura 540 ms a velocidad normal y 400 ms a la velocidad máxima. El juego presenta la orden al llegar a la parte hablada.

Para regenerarlas, instala `piper-tts==1.4.2` en un entorno de generación y descarga el archivo ONNX y su JSON. Ejecuta `python extras/voz/generate_voice.py RUTA_AL_MODELO.onnx` desde el proyecto. [Archivos de la voz](https://huggingface.co/rhasspy/piper-voices/tree/49a0d23f04e055f1766e5ad15ea2d121a90fa17a/es/es_ES/davefx/medium)

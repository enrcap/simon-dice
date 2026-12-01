# Simón Dice · Visión por Ordenador

Abre la webcam y presenta las tarjetas en este orden: Brandenburgo, Coliseo,
Pirámide y Cristo. Retira cada tarjeta tras la lectura. Cuando se acepta la
secuencia, la ventana muestra el seguimiento de los jugadores.

## Ejecutar

```text
python -m pip install -r requirements.txt
python tools/download_model.py
python -m src.main
```

Para usar otra webcam, indica su índice con `--camera`. Pulsa R para reiniciar
la secuencia y Esc para salir.

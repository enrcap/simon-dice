# Simón Dice · Visión por Ordenador I

Juego para dos personas con una webcam. Se comprueba una clave por tarjetas,
se estiman las articulaciones con MediaPipe y se usan para reconocer los
gestos de cada jugador. La versión arcade incorpora voz, efectos y práctica.


## Instalar y ejecutar

Desde la carpeta del proyecto, con Python 3.12, 3.13 o 3.14 de 64 bits:

```text
python -m pip install -r requirements.txt
python tools/download_model.py
python -m src.main --arcade
```

Para el juego con órdenes en texto: `python -m src.main --camera 0`.

### Generar el ejecutable de Windows

Después de instalar las dependencias y descargar el modelo, ejecuta:

```text
python -m pip install "pyinstaller>=6.11,<7"
python -m PyInstaller --clean extras/build_windows/SimonDice.spec
```

El ejecutable queda en `dist/SimonDice/SimonDice.exe`. Si vas a reemplazar una
compilación anterior, guarda su carpeta `outputs/` antes de empaquetar.

## Tarjetas, cámara y partida

Imprime a tamaño real la [hoja A4 de tarjetas](assets/cards/tarjetas.pdf) y
recorta cada tarjeta con su margen blanco. En la interfaz arcade puedes abrir
el mismo PDF con **Abrir tarjetas**. Muestra Brandenburgo, Coliseo, Pirámide
y Cristo, uno a uno. Espera a que el programa lea cada tarjeta y retírala.
Pulsa R para reiniciar la clave. Respóndele a Simón cuando acabe de hablar.
Para probar sin tarjetas, inicia con `--debug`.

El perfil en `calibration/` corresponde a la webcam de referencia.
Para calibrar otra cámara, usa `python -m calibration.calibrate`.
El lector reutiliza filtro gaussiano, binarización y morfología de las
prácticas. Corrige la perspectiva y compara siluetas con cuatro plantillas.
MediaPipe Pose es el modelo externo que aporta las articulaciones.
Su uso cuenta con la aprobación del profesorado, según el equipo.
El código del proyecto sigue a los jugadores y decide qué gestos hacen.

Se usaron asistentes de IA para el diseño arcade, la voz, los sonidos y
otras funciones de `extras/`.

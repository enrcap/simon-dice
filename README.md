# Simón Dice · Visión por Ordenador

Juego con webcam para dos personas, con un modo de práctica individual. El
acceso se desbloquea con tarjetas y la partida se juega levantando las manos
o agachándose.

## Instalar y arrancar

Necesitas una webcam, salida de audio y Python 3.12, 3.13 o 3.14 de 64 bits.
En GitHub, pulsa **Code → Download ZIP** y extrae todos los archivos. Abre
una terminal en la carpeta descomprimida que contiene `requirements.txt`
y ejecuta estos comandos.

```text
python -m pip install -r requirements.txt
python tools/download_model.py
python -m src.main --arcade
```

Los dos primeros comandos preparan la instalación y descargan el modelo de
pose. En las siguientes partidas basta con el último. Si tu sistema usa
`python3` para Python, usa ese comando en su lugar.

## Jugar una partida

1. Imprime a tamaño real la [hoja A4 de tarjetas](assets/cards/tarjetas.pdf) y
   recórtalas con su margen blanco. También puedes abrir la hoja desde
   **Abrir tarjetas**.
2. Con la cámara activa, presenta **Brandenburgo → Coliseo → Pirámide → Cristo**
   dentro del recuadro. Espera a que se lea cada tarjeta y retírala antes de
   mostrar la siguiente. R reinicia la clave.
3. En **Duelo · 2 jugadores**, poneos en zonas distintas, de cuerpo entero
   y con los brazos abajo. Cuando ambos estéis listos, pulsad **Empezar partida**.
   Para jugar solo, elegid **Práctica · 1 jugador**.
4. Si la orden empieza por «Simón dice», esperad a que termine la voz y
   aparezca **¡Ahora!**. Haced el gesto, mantenedlo un instante y volved a
   reposo. Izquierda y derecha son las de vuestro cuerpo. Si la orden es
   una trampa, evitad el gesto que pide.

### Cámara, audio y prueba sin tarjetas

Arcade se abre con la cámara 0. Para elegir otra, cambia su índice y pulsa
**Conectar / aplicar**. Una vez desbloqueado el acceso, **Probar audio** permite
comprobar la salida. F11 activa o desactiva la pantalla completa.

Para probar el juego con webcam antes de imprimir las tarjetas, ejecuta el
siguiente comando y pulsa **Probar juego directamente** en el acceso.

```text
python -m src.main --arcade --debug
```

La vista de OpenCV con cajas y órdenes en texto se abre con
`python -m src.main --camera 0`. El perfil de `calibration/` corresponde a la
webcam de referencia. Para calibrar otra cámara, ejecuta
`python -m calibration.calibrate`.

## Generar el ejecutable de Windows

Después de instalar las dependencias y descargar el modelo, ejecuta:

```text
python -m pip install "pyinstaller>=6.11,<7"
python -m PyInstaller --clean extras/build_windows/SimonDice.spec
```

El ejecutable queda en `dist/SimonDice/SimonDice.exe`. Si vas a reemplazar una
compilación anterior, guarda su carpeta `outputs/` antes de empaquetar.

## Visión por ordenador

El lector reutiliza el filtro gaussiano, la binarización y la morfología de
las prácticas. Corrige la perspectiva y compara siluetas con cuatro
plantillas. MediaPipe Pose aporta las articulaciones. El código del proyecto
sigue a los jugadores y decide qué gestos hacen.

## Estructura del proyecto

```text
simon-dice/
├── src/
│   ├── main.py            # Arranque del juego
│   ├── camera.py          # Captura de la webcam y estimación de pose
│   ├── patterns.py        # Reconocimiento de tarjetas
│   ├── decoder.py         # Comprobación de la clave
│   ├── tracker.py         # Seguimiento de cada jugador
│   ├── gestures.py        # Reconocimiento de gestos
│   └── game.py            # Reglas y resultado de cada ronda
├── calibration/          # Calibración de la webcam y perfil de lente
├── assets/cards/         # PDF imprimible de las tarjetas
├── extras/
│   ├── interfaz_arcade/   # Pantalla de juego y coordinación de la partida
│   ├── voz/               # Locuciones y control del turno
│   ├── registro/          # Registro de partidas
│   └── repeticion/        # Reproducción del gesto de una eliminación
├── tools/                # Descarga del modelo de pose
├── ui/                   # Fuentes e iconos
└── requirements.txt      # Dependencias de Python
```

## Flujo de ejecución

```mermaid
flowchart TD
    A["Abrir arcade y conectar la webcam"] --> B["Capturar fotogramas y aplicar el perfil de lente si es compatible"]
    B --> C["Detectar las tarjetas y comprobar la clave"]
    C -->|Clave correcta| D["Estimar las articulaciones y asignar cada jugador"]
    D --> E["Calibrar la postura de reposo"]
    E --> F["Reproducir la orden y evaluar los gestos"]
    F --> G["Mostrar y registrar el resultado de la ronda"]
    G -->|Si continúa la partida| F
```

`extras/interfaz_arcade/app.py` coordina el paso del acceso a la partida.
En una orden válida, el turno se abre al terminar la voz. Si hay una
eliminación, la interfaz puede mostrar una repetición.

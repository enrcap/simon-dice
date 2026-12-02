import argparse
from pathlib import Path
import sys
import os
import json
from contextlib import redirect_stderr, redirect_stdout


def main(argv=None):
    parser = argparse.ArgumentParser(description="Simón Dice con visión por ordenador")
    parser.add_argument("--simulate", action="store_true", help="Jugadores sintéticos controlados desde la interfaz")
    parser.add_argument("--smoke-test", action="store_true", help="Prueba de arranque de 3 s, simulada y sin audio")
    parser.add_argument("--fullscreen", action="store_true")
    parser.add_argument("--verify", action="store_true", help="Comprueba voz, bibliotecas y modelo y guarda un informe")
    parser.add_argument("--verify-camera", action="store_true", help="Comprueba además captura e inferencia reales durante 8 s")
    parser.add_argument("--camera", type=int, choices=range(10), default=0, help="Webcam al abrir (0 por defecto)")
    parser.add_argument("--calibrate", action="store_true", help="Calibra la webcam con un tablero de ajedrez")
    parser.add_argument("--square-mm", type=float, default=25, help="Lado de un cuadrado del tablero en mm (25 por defecto)")
    parser.add_argument("--debug", action="store_true")
    args = parser.parse_args(argv)
    from PySide6.QtCore import QCoreApplication, QEvent, QTimer
    from PySide6.QtWidgets import QApplication
    from extras.interfaz_arcade.app import GameWindow
    assets = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parents[2]))
    root = Path(sys.executable).parent if getattr(sys, "frozen", False) else assets
    os.environ.setdefault("MPLCONFIGDIR", str(root / "outputs" / "cache" / "matplotlib"))
    app = QApplication(sys.argv)
    app.setApplicationName("Simón Dice")
    app.setStyle("Fusion")
    if args.calibrate:
        from calibration.calibrate import main as calibrate
        directory = root / "calibration"
        options = ["--camara", str(args.camera), "--lado-mm", str(args.square_mm)]
        if sys.stdout is not None:
            return calibrate(options, directory=directory)
        from PySide6.QtWidgets import QMessageBox
        try:
            directory.mkdir(parents=True, exist_ok=True)
            report_path = directory / "ultima_calibracion.txt"
            with report_path.open("w", encoding="utf-8") as report, redirect_stdout(report), redirect_stderr(report):
                result = calibrate(options, directory=directory)
        except OSError as exc:
            QMessageBox.warning(None, "Calibración de la cámara", str(exc))
            return 1
        if result == 0:
            QMessageBox.information(None, "Calibración de la cámara", f"Consulta el resultado en:\n{report_path}")
        else:
            QMessageBox.warning(None, "Calibración de la cámara", f"No se pudo completar la calibración.\n{report_path}")
        return result
    if args.verify or args.verify_camera:
        from extras.build_windows.checks import verify_runtime
        report = verify_runtime(root, assets, args.camera if args.verify_camera else None)
        if sys.stdout is not None:
            print(json.dumps(report, ensure_ascii=False))
        return 0 if report["ok"] else 1
    window = GameWindow(root, assets, simulate=args.simulate or args.smoke_test, smoke=args.smoke_test, debug=args.debug)
    window.showFullScreen() if args.fullscreen else window.show()
    if args.camera is not None and not (args.simulate or args.smoke_test):
        window.camera_index.setValue(args.camera)
        QTimer.singleShot(50, window.connect_camera)
    if args.smoke_test: QTimer.singleShot(3000, window.close)
    exit_code = app.exec()
    # Release the window and its multimedia children while Qt is still alive.
    window.deleteLater()
    QCoreApplication.sendPostedEvents(window, QEvent.Type.DeferredDelete)
    return exit_code


if __name__ == "__main__":
    raise SystemExit(main())

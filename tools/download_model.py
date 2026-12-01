"""Descarga el bundle oficial versionado; no se ejecuta código remoto."""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import sys
import urllib.request
import zipfile

URL = "https://storage.googleapis.com/mediapipe-models/pose_landmarker/pose_landmarker_full/float16/1/pose_landmarker_full.task"
DEFAULT = Path(__file__).resolve().parents[1] / "models" / "pose_landmarker_full.task"


def download(destination: Path = DEFAULT) -> Path:
    destination = Path(destination)
    destination.parent.mkdir(parents=True, exist_ok=True)
    if destination.exists() and zipfile.is_zipfile(destination):
        print(f"Modelo disponible: {destination}")
        return destination
    temporary = destination.with_suffix(".part")
    print("Descargando Pose Landmarker Full oficial (primera instalación)…")
    try:
        request = urllib.request.Request(URL, headers={"User-Agent": "SimonDice-Classroom/1.0"})
        with urllib.request.urlopen(request, timeout=90) as response, temporary.open("wb") as output:
            while chunk := response.read(1024 * 1024):
                output.write(chunk)
        if temporary.stat().st_size < 1_000_000 or not zipfile.is_zipfile(temporary):
            raise ValueError("La descarga no es un bundle MediaPipe válido.")
        with zipfile.ZipFile(temporary) as bundle:
            if bundle.testzip() is not None:
                raise ValueError("El modelo descargado está dañado.")
            if not any(name.endswith(".tflite") for name in bundle.namelist()):
                raise ValueError("El bundle no contiene los modelos esperados.")
        digest = hashlib.sha256(temporary.read_bytes()).hexdigest()
        temporary.replace(destination)
        destination.with_suffix(".metadata.json").write_text(
            json.dumps({"source": URL, "sha256": digest}, indent=2) + "\n", encoding="utf-8"
        )
    finally:
        if temporary.exists():
            temporary.unlink()
    print(f"Modelo preparado: {destination}")
    return destination


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=DEFAULT)
    args = parser.parse_args()
    try:
        download(args.output)
    except (OSError, ValueError, zipfile.BadZipFile) as error:
        print(f"No se pudo preparar el modelo: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

"""Lector construido con funciones de las prácticas de Visión por Ordenador.

lab_image.py contiene el filtrado, la binarización y la morfología de Lab 3.
La conversión a gris aparece en Lab 1 y Canny usa la
llamada de Lab 4, parte B. La adaptación del proyecto localiza el marco,
rectifica sus cuatro esquinas y compara cada máscara con su símbolo.
"""

import cv2
import numpy as np

from .monumentos import NOMBRES, render_card, symbol_mask
from .processing import binarize, custom_dilate, custom_erode, zona_tarjeta, candidatos_marco
from .rectificacion import _ordenar_esquinas, rectificar










def _normalizar_mascara(mask):
    rows, columns = np.nonzero(mask)
    if rows.size == 0:
        return None
    cropped = mask[rows.min():rows.max() + 1, columns.min():columns.max() + 1]
    small = cv2.resize(cropped, (64, 64), interpolation=cv2.INTER_NEAREST)
    return custom_dilate(custom_erode(small)) > 0


REFERENCIAS = {number: _normalizar_mascara(symbol_mask(number)) for number in NOMBRES}


def _leer_simbolo(tarjeta):
    # Binarización del Lab 3 para comprobar que hay un marco oscuro completo.
    negro = 255 - binarize(tarjeta)
    bordes = (negro[1:4, 10:90], negro[96:99, 10:90],
              negro[10:90, 1:4], negro[10:90, 96:99])
    if any(np.mean(borde) < 255 * .55 for borde in bordes):
        return None
    interior = negro[12:88, 12:88]
    ratio = cv2.countNonZero(interior) / interior.size
    if not .10 <= ratio <= .60:
        return None
    candidate = _normalizar_mascara(interior)
    coincidencias = sorted(
        ((np.count_nonzero(candidate & reference) / np.count_nonzero(candidate | reference), number)
         for number, reference in REFERENCIAS.items()), reverse=True)
    mejor, number = coincidencias[0]
    segunda = coincidencias[1][0]
    return number if mejor >= .80 and mejor - segunda >= .10 else None


def detectar_tarjeta(frame):
    """Devuelve el símbolo reconocido y las esquinas de su marco cuadrado."""
    resultado = (None, None)
    for region, cuadrado, (x1, y1) in candidatos_marco(frame):
        puntos = _ordenar_esquinas(cuadrado)
        if np.any(puntos < 2) or np.any(puntos > region.shape[0] - 3):
            continue
        lados = np.linalg.norm(puntos - np.roll(puntos, 1, axis=0), axis=1)
        if lados.min() < .5 * lados.max():
            continue
        rectificada = rectificar(region, puntos)
        number = _leer_simbolo(rectificada)
        if number is None:
            continue
        esquinas = (puntos + (x1, y1)).astype(np.int32)
        if resultado[0] is not None:
            distancia = np.linalg.norm(esquinas.mean(0) - resultado[1].mean(0))
            if distancia > .2 * lados.min():
                return None, None
            continue
        resultado = number, esquinas.reshape(4, 1, 2)
    return resultado

CLAVE = (2, 4, 1, 3)


class Acceso:
    """Una tarjeta estable cuenta una sola vez hasta que se retira del marco."""

    def __init__(self):
        self.secuencia = []
        self.candidata = None
        self.desde = 0.0
        self.retirada = None
        self.espera_retirada = False
        self.aviso = "Muestra una tarjeta dentro del marco"

    def actualizar(self, tarjeta, ahora):
        if self.espera_retirada:
            if tarjeta is not None:
                self.retirada = None
            elif self.retirada is None:
                self.retirada = ahora
            elif ahora - self.retirada >= 0.25:
                self.espera_retirada = False
                self.aviso = "Muestra la siguiente tarjeta" if self.secuencia else "Muestra la primera tarjeta"
            return False

        if tarjeta != self.candidata:
            self.candidata, self.desde = tarjeta, ahora
        if tarjeta is None or ahora - self.desde < 0.35:
            return False

        self.secuencia.append(tarjeta)
        self.candidata = None
        self.espera_retirada = True
        self.retirada = None
        self.aviso = "Tarjeta leída. Retírala"
        if tuple(self.secuencia) == CLAVE:
            return True
        if len(self.secuencia) == len(CLAVE):
            self.secuencia.clear()
            self.aviso = "Clave incorrecta. Retira la tarjeta y vuelve a intentarlo"
        return False

"""Conversión entre texto y montos, y dibujo de tablas/barras en la terminal."""

from __future__ import annotations

import re
from datetime import date

_MULTIPLICADORES = {"": 1, "k": 1_000, "mil": 1_000, "m": 1_000_000, "palo": 1_000_000, "palos": 1_000_000}
_PATRON_MONTO = re.compile(r"^\$?\s*([\d.,]+)\s*(k|mil|m|palos?)?$", re.IGNORECASE)


def parsear_monto(texto: str) -> int:
    """Convierte texto a pesos enteros.

    Acepta: 45000, 45.000, 45,000, $45.000, 45k, 45 mil, 1.5m, 1,5m, 2 palos.
    """
    coincidencia = _PATRON_MONTO.match(texto.strip())
    if not coincidencia:
        raise ValueError(f"Monto no válido: '{texto}'")
    numero, sufijo = coincidencia.group(1), (coincidencia.group(2) or "").lower()

    # Si el separador va seguido de exactamente 3 dígitos, es de miles (45.000);
    # si no, es decimal (1.5m, 1,5m).
    if re.fullmatch(r"\d{1,3}([.,]\d{3})+", numero):
        valor = float(numero.replace(".", "").replace(",", ""))
    else:
        valor = float(numero.replace(",", "."))

    monto = round(valor * _MULTIPLICADORES[sufijo])
    if monto <= 0:
        raise ValueError("El monto debe ser mayor que cero")
    return monto


def pesos(monto: int) -> str:
    """45000 -> '$45.000' (formato colombiano)."""
    signo = "-" if monto < 0 else ""
    return f"{signo}${abs(monto):,}".replace(",", ".")


def validar_fecha(texto: str) -> str:
    """Acepta 'hoy', 'ayer' o AAAA-MM-DD. Devuelve AAAA-MM-DD."""
    texto = texto.strip().lower()
    if texto == "hoy":
        return date.today().isoformat()
    if texto == "ayer":
        return date.fromordinal(date.today().toordinal() - 1).isoformat()
    try:
        return date.fromisoformat(texto).isoformat()
    except ValueError:
        raise ValueError(f"Fecha no válida: '{texto}' (usa AAAA-MM-DD, 'hoy' o 'ayer')") from None


def validar_mes(texto: str) -> str:
    if not re.fullmatch(r"\d{4}-(0[1-9]|1[0-2])", texto):
        raise ValueError(f"Mes no válido: '{texto}' (usa AAAA-MM)")
    return texto


def barra(valor: int, maximo: int, ancho: int = 20) -> str:
    if maximo <= 0:
        return ""
    llenos = round(ancho * min(valor, maximo) / maximo)
    return "█" * llenos + "░" * (ancho - llenos)


def tabla(encabezados: list[str], filas: list[list[str]], alinear_derecha: set[int] = frozenset()) -> str:
    anchos = [max(len(str(x)) for x in col) for col in zip(encabezados, *filas, strict=False)]

    def linea(celdas: list[str]) -> str:
        partes = [
            str(c).rjust(a) if i in alinear_derecha else str(c).ljust(a)
            for i, (c, a) in enumerate(zip(celdas, anchos, strict=False))
        ]
        return "  ".join(partes).rstrip()

    separador = "  ".join("─" * a for a in anchos)
    return "\n".join([linea(encabezados), separador, *(linea(f) for f in filas)])

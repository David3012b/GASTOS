"""Capa de base de datos: conexión, migraciones y consultas SQL.

Los montos se guardan como enteros (pesos) para evitar errores de redondeo
de los números decimales (float).
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from pathlib import Path

# Cada migración lleva el esquema de la versión N-1 a la N.
# Nunca se edita una migración ya publicada: se añade una nueva al final.
MIGRACIONES: list[str] = [
    # v1: tabla principal
    """
    CREATE TABLE movimientos (
        id          INTEGER PRIMARY KEY AUTOINCREMENT,
        fecha       TEXT    NOT NULL CHECK (fecha GLOB '[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]'),
        monto       INTEGER NOT NULL CHECK (monto > 0),
        tipo        TEXT    NOT NULL CHECK (tipo IN ('gasto', 'ingreso')),
        categoria   TEXT    NOT NULL,
        descripcion TEXT    NOT NULL DEFAULT ''
    );
    CREATE INDEX idx_movimientos_fecha ON movimientos (fecha);
    CREATE INDEX idx_movimientos_categoria ON movimientos (categoria);
    """,
    # v2: presupuestos mensuales por categoría
    """
    CREATE TABLE presupuestos (
        categoria TEXT    PRIMARY KEY,
        monto     INTEGER NOT NULL CHECK (monto > 0)
    );
    """,
]


@dataclass(frozen=True)
class Movimiento:
    id: int
    fecha: str
    monto: int
    tipo: str
    categoria: str
    descripcion: str


@dataclass(frozen=True)
class FilaResumen:
    categoria: str
    total: int
    cantidad: int
    presupuesto: int | None


def conectar(ruta: Path | str) -> sqlite3.Connection:
    con = sqlite3.connect(ruta)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA foreign_keys = ON")
    migrar(con)
    return con


def migrar(con: sqlite3.Connection) -> int:
    """Aplica las migraciones pendientes usando PRAGMA user_version. Devuelve la versión final."""
    version = con.execute("PRAGMA user_version").fetchone()[0]
    for numero, sql in enumerate(MIGRACIONES[version:], start=version + 1):
        with con:  # transacción: o se aplica entera o nada
            con.executescript(sql)
            con.execute(f"PRAGMA user_version = {numero}")
    return len(MIGRACIONES)


# --- movimientos ---------------------------------------------------------


def agregar(
    con: sqlite3.Connection, fecha: str, monto: int, tipo: str, categoria: str, descripcion: str = ""
) -> int:
    with con:
        cur = con.execute(
            "INSERT INTO movimientos (fecha, monto, tipo, categoria, descripcion) VALUES (?, ?, ?, ?, ?)",
            (fecha, monto, tipo, normalizar_categoria(categoria), descripcion.strip()),
        )
    return cur.lastrowid


def borrar(con: sqlite3.Connection, id_: int) -> bool:
    with con:
        cur = con.execute("DELETE FROM movimientos WHERE id = ?", (id_,))
    return cur.rowcount > 0


def listar(
    con: sqlite3.Connection,
    mes: str | None = None,
    categoria: str | None = None,
    buscar: str | None = None,
    limite: int | None = None,
) -> list[Movimiento]:
    condiciones, params = _filtros(mes, categoria)
    if buscar:
        condiciones.append("descripcion LIKE ?")
        params.append(f"%{buscar}%")
    sql = "SELECT * FROM movimientos"
    if condiciones:
        sql += " WHERE " + " AND ".join(condiciones)
    sql += " ORDER BY fecha DESC, id DESC"
    if limite:
        sql += " LIMIT ?"
        params.append(limite)
    return [Movimiento(**dict(f)) for f in con.execute(sql, params)]


def totales(con: sqlite3.Connection, mes: str | None = None) -> dict[str, int]:
    condiciones, params = _filtros(mes, None)
    where = " WHERE " + " AND ".join(condiciones) if condiciones else ""
    filas = con.execute(f"SELECT tipo, SUM(monto) AS total FROM movimientos{where} GROUP BY tipo", params)
    resultado = {"gasto": 0, "ingreso": 0}
    resultado.update({f["tipo"]: f["total"] for f in filas})
    return resultado


def resumen_por_categoria(con: sqlite3.Connection, mes: str | None = None) -> list[FilaResumen]:
    """Gastos agrupados por categoría, con su presupuesto (LEFT JOIN: puede no tener)."""
    condiciones, params = _filtros(mes, None)
    condiciones.append("m.tipo = 'gasto'")
    sql = f"""
        SELECT m.categoria, SUM(m.monto) AS total, COUNT(*) AS cantidad, p.monto AS presupuesto
        FROM movimientos AS m
        LEFT JOIN presupuestos AS p ON p.categoria = m.categoria
        WHERE {" AND ".join(condiciones)}
        GROUP BY m.categoria
        ORDER BY total DESC
    """
    return [FilaResumen(**dict(f)) for f in con.execute(sql, params)]


def evolucion_mensual(con: sqlite3.Connection, meses: int = 6) -> list[tuple[str, int, int]]:
    """(mes, ingresos, gastos) de los últimos N meses con movimientos."""
    sql = """
        SELECT substr(fecha, 1, 7) AS mes,
               SUM(CASE WHEN tipo = 'ingreso' THEN monto ELSE 0 END) AS ingresos,
               SUM(CASE WHEN tipo = 'gasto'   THEN monto ELSE 0 END) AS gastos
        FROM movimientos
        GROUP BY mes
        ORDER BY mes DESC
        LIMIT ?
    """
    filas = con.execute(sql, (meses,)).fetchall()
    return [(f["mes"], f["ingresos"], f["gastos"]) for f in reversed(filas)]


def categorias(con: sqlite3.Connection) -> list[str]:
    return [f[0] for f in con.execute("SELECT DISTINCT categoria FROM movimientos ORDER BY categoria")]


# --- presupuestos --------------------------------------------------------


def fijar_presupuesto(con: sqlite3.Connection, categoria: str, monto: int) -> None:
    with con:  # UPSERT: inserta o actualiza si ya existe
        con.execute(
            "INSERT INTO presupuestos (categoria, monto) VALUES (?, ?) "
            "ON CONFLICT (categoria) DO UPDATE SET monto = excluded.monto",
            (normalizar_categoria(categoria), monto),
        )


def quitar_presupuesto(con: sqlite3.Connection, categoria: str) -> bool:
    with con:
        cur = con.execute("DELETE FROM presupuestos WHERE categoria = ?", (normalizar_categoria(categoria),))
    return cur.rowcount > 0


def presupuestos(con: sqlite3.Connection) -> dict[str, int]:
    return {f["categoria"]: f["monto"] for f in con.execute("SELECT * FROM presupuestos ORDER BY categoria")}


# --- utilidades ----------------------------------------------------------


def normalizar_categoria(nombre: str) -> str:
    nombre = nombre.strip().lower()
    if not nombre:
        raise ValueError("La categoría no puede estar vacía")
    return nombre


def _filtros(mes: str | None, categoria: str | None) -> tuple[list[str], list]:
    condiciones: list[str] = []
    params: list = []
    if mes:
        condiciones.append("fecha LIKE ?")
        params.append(f"{mes}-%")
    if categoria:
        condiciones.append("categoria = ?")
        params.append(normalizar_categoria(categoria))
    return condiciones, params

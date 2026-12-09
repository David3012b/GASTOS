"""Interfaz de línea de comandos de gastos."""

from __future__ import annotations

import argparse
import csv
import os
import sys
from datetime import date
from pathlib import Path

from . import __version__, db
from .formato import barra, parsear_monto, pesos, tabla, validar_fecha, validar_mes

RUTA_POR_DEFECTO = Path.home() / ".gastos.db"
COLUMNAS_CSV = ["fecha", "monto", "tipo", "categoria", "descripcion"]


def _tipo(funcion):
    """Adapta un validador para que argparse muestre un error bonito."""

    def envoltura(texto: str):
        try:
            return funcion(texto)
        except ValueError as e:
            raise argparse.ArgumentTypeError(str(e)) from None

    envoltura.__name__ = funcion.__name__
    return envoltura


def crear_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="gastos", description="Controla tus gastos e ingresos desde la terminal.")
    p.add_argument("--db", type=Path, help=f"archivo de base de datos (por defecto: {RUTA_POR_DEFECTO})")
    p.add_argument("-V", "--version", action="version", version=f"%(prog)s {__version__}")
    sub = p.add_subparsers(dest="comando", required=True, metavar="COMANDO")

    a = sub.add_parser("agregar", aliases=["a"], help="registra un gasto o ingreso")
    a.add_argument("monto", type=_tipo(parsear_monto), help="ej: 45000, 45.000, 45k, 1.5m")
    a.add_argument("categoria", help="ej: comida, transporte, arriendo")
    a.add_argument("descripcion", nargs="*", help="texto libre")
    a.add_argument("-f", "--fecha", type=_tipo(validar_fecha), default="hoy", help="AAAA-MM-DD, hoy, ayer")
    a.add_argument("-i", "--ingreso", action="store_true", help="es un ingreso, no un gasto")

    ls = sub.add_parser("listar", aliases=["ls"], help="muestra los movimientos")
    ls.add_argument("-m", "--mes", type=_tipo(validar_mes), help="AAAA-MM")
    ls.add_argument("-c", "--categoria")
    ls.add_argument("-b", "--buscar", help="texto a buscar en la descripción")
    ls.add_argument("-n", "--limite", type=int, default=20, help="máximo de filas (0 = todas)")

    b = sub.add_parser("borrar", help="elimina un movimiento por su ID")
    b.add_argument("id", type=int)

    r = sub.add_parser("resumen", aliases=["r"], help="totales del mes por categoría")
    r.add_argument("-m", "--mes", type=_tipo(validar_mes), default=date.today().strftime("%Y-%m"))

    sub.add_parser("historial", help="ingresos y gastos de los últimos meses")

    pr = sub.add_parser("presupuesto", aliases=["p"], help="fija o muestra presupuestos mensuales")
    pr.add_argument("categoria", nargs="?")
    pr.add_argument("monto", nargs="?", type=_tipo(parsear_monto))
    pr.add_argument("--quitar", action="store_true", help="elimina el presupuesto de la categoría")

    ex = sub.add_parser("exportar", help="guarda los movimientos en un CSV")
    ex.add_argument("archivo", type=Path)
    ex.add_argument("-m", "--mes", type=_tipo(validar_mes))

    im = sub.add_parser("importar", help="carga movimientos desde un CSV")
    im.add_argument("archivo", type=Path)

    return p


def main(argv: list[str] | None = None) -> int:
    args = crear_parser().parse_args(argv)
    ruta = args.db or Path(os.environ.get("GASTOS_DB", RUTA_POR_DEFECTO))
    con = db.conectar(ruta)
    try:
        return COMANDOS[args.comando](con, args)
    except ValueError as e:
        print(f"Error: {e}", file=sys.stderr)
        return 2
    finally:
        con.close()


# --- comandos ------------------------------------------------------------


def cmd_agregar(con, args) -> int:
    tipo = "ingreso" if args.ingreso else "gasto"
    id_ = db.agregar(con, args.fecha, args.monto, tipo, args.categoria, " ".join(args.descripcion))
    signo = "+" if args.ingreso else "-"
    print(f"✔  #{id_}  {args.fecha}  {signo}{pesos(args.monto)}  [{args.categoria.lower()}]")
    _avisar_presupuesto(con, args.categoria, args.fecha[:7])
    return 0


def cmd_listar(con, args) -> int:
    movs = db.listar(con, args.mes, args.categoria, args.buscar, args.limite or None)
    if not movs:
        print("No hay movimientos con esos filtros.")
        return 0
    filas = [
        [str(m.id), m.fecha, ("+" if m.tipo == "ingreso" else "-") + pesos(m.monto), m.categoria, m.descripcion]
        for m in movs
    ]
    print(tabla(["ID", "Fecha", "Monto", "Categoría", "Descripción"], filas, alinear_derecha={0, 2}))
    return 0


def cmd_borrar(con, args) -> int:
    if db.borrar(con, args.id):
        print(f"🗑  Movimiento #{args.id} eliminado.")
        return 0
    print(f"No existe el movimiento #{args.id}.", file=sys.stderr)
    return 1


def cmd_resumen(con, args) -> int:
    t = db.totales(con, args.mes)
    print(f"Resumen de {args.mes}\n")
    print(f"  Ingresos  {pesos(t['ingreso']):>14}")
    print(f"  Gastos    {pesos(t['gasto']):>14}")
    print(f"  Balance   {pesos(t['ingreso'] - t['gasto']):>14}\n")

    filas_db = db.resumen_por_categoria(con, args.mes)
    if not filas_db:
        print("Sin gastos este mes.")
        return 0

    maximo = max(f.total for f in filas_db)
    filas = []
    for f in filas_db:
        if f.presupuesto:
            pct = round(100 * f.total / f.presupuesto)
            estado = f"{pct}% de {pesos(f.presupuesto)}" + ("  ⚠ excedido" if pct > 100 else "")
            grafico = barra(f.total, f.presupuesto)
        else:
            estado, grafico = "", barra(f.total, maximo)
        filas.append([f.categoria, pesos(f.total), str(f.cantidad), grafico, estado])
    print(tabla(["Categoría", "Total", "Nº", "", "Presupuesto"], filas, alinear_derecha={1, 2}))
    return 0


def cmd_historial(con, args) -> int:
    datos = db.evolucion_mensual(con)
    if not datos:
        print("Todavía no hay movimientos.")
        return 0
    maximo = max(max(i, g) for _, i, g in datos)
    for mes, ingresos, gastos in datos:
        print(f"{mes}  ingresos {barra(ingresos, maximo, 25)} {pesos(ingresos)}")
        print(f"{'':7}  gastos   {barra(gastos, maximo, 25)} {pesos(gastos)}\n")
    return 0


def cmd_presupuesto(con, args) -> int:
    if args.categoria and args.quitar:
        ok = db.quitar_presupuesto(con, args.categoria)
        print("Presupuesto eliminado." if ok else "Esa categoría no tenía presupuesto.")
        return 0
    if args.categoria and args.monto:
        db.fijar_presupuesto(con, args.categoria, args.monto)
        print(f"✔  Presupuesto de '{args.categoria.lower()}': {pesos(args.monto)} al mes.")
        return 0
    if args.categoria:
        raise ValueError("Indica también el monto, ej: gastos presupuesto comida 600k")

    actuales = db.presupuestos(con)
    if not actuales:
        print("No hay presupuestos. Crea uno con: gastos presupuesto comida 600k")
        return 0
    print(tabla(["Categoría", "Mensual"], [[c, pesos(m)] for c, m in actuales.items()], {1}))
    return 0


def cmd_exportar(con, args) -> int:
    movs = db.listar(con, mes=args.mes)
    with args.archivo.open("w", newline="", encoding="utf-8") as f:
        escritor = csv.writer(f)
        escritor.writerow(COLUMNAS_CSV)
        for m in reversed(movs):
            escritor.writerow([m.fecha, m.monto, m.tipo, m.categoria, m.descripcion])
    print(f"✔  {len(movs)} movimiento(s) exportados a {args.archivo}")
    return 0


def cmd_importar(con, args) -> int:
    with args.archivo.open(newline="", encoding="utf-8-sig") as f:
        lector = csv.DictReader(f)
        faltan = set(COLUMNAS_CSV[:4]) - set(lector.fieldnames or [])
        if faltan:
            raise ValueError(f"Al CSV le faltan columnas: {', '.join(sorted(faltan))}")
        filas = []
        for n, fila in enumerate(lector, start=2):
            try:
                tipo = fila["tipo"].strip().lower()
                if tipo not in {"gasto", "ingreso"}:
                    raise ValueError(f"tipo '{tipo}' debe ser gasto o ingreso")
                filas.append((
                    validar_fecha(fila["fecha"]), parsear_monto(fila["monto"]), tipo,
                    db.normalizar_categoria(fila["categoria"]), (fila.get("descripcion") or "").strip(),
                ))
            except ValueError as e:
                raise ValueError(f"línea {n}: {e}") from None

    with con:  # todo o nada: si una fila falla, no se importa ninguna
        con.executemany(
            "INSERT INTO movimientos (fecha, monto, tipo, categoria, descripcion) VALUES (?, ?, ?, ?, ?)", filas
        )
    print(f"✔  {len(filas)} movimiento(s) importados.")
    return 0


def _avisar_presupuesto(con, categoria: str, mes: str) -> None:
    for f in db.resumen_por_categoria(con, mes):
        if f.categoria == categoria.lower() and f.presupuesto:
            pct = round(100 * f.total / f.presupuesto)
            if pct >= 100:
                print(f"⚠  Superaste el presupuesto de '{f.categoria}': {pesos(f.total)} de {pesos(f.presupuesto)}")
            elif pct >= 80:
                print(f"⚠  Llevas el {pct}% del presupuesto de '{f.categoria}'")


COMANDOS = {
    "agregar": cmd_agregar, "a": cmd_agregar,
    "listar": cmd_listar, "ls": cmd_listar,
    "borrar": cmd_borrar,
    "resumen": cmd_resumen, "r": cmd_resumen,
    "historial": cmd_historial,
    "presupuesto": cmd_presupuesto, "p": cmd_presupuesto,
    "exportar": cmd_exportar,
    "importar": cmd_importar,
}

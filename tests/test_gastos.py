import sqlite3

import pytest

from gastos import db
from gastos.cli import main
from gastos.formato import parsear_monto, pesos, validar_mes


@pytest.fixture
def con():
    c = db.conectar(":memory:")
    yield c
    c.close()


@pytest.fixture
def ruta_db(tmp_path):
    return str(tmp_path / "prueba.db")


# --- formato -------------------------------------------------------------


@pytest.mark.parametrize(
    ("texto", "esperado"),
    [
        ("45000", 45_000),
        ("45.000", 45_000),
        ("45,000", 45_000),
        ("$1.250.000", 1_250_000),
        ("45k", 45_000),
        ("45 mil", 45_000),
        ("1.5m", 1_500_000),
        ("1,5m", 1_500_000),
        ("2 palos", 2_000_000),
        ("12.7", 13),
    ],
)
def test_parsear_monto(texto, esperado):
    assert parsear_monto(texto) == esperado


@pytest.mark.parametrize("texto", ["", "abc", "0", "-5", "10x"])
def test_parsear_monto_invalido(texto):
    with pytest.raises(ValueError):
        parsear_monto(texto)


def test_pesos():
    assert pesos(1_250_000) == "$1.250.000"
    assert pesos(-500) == "-$500"


def test_validar_mes():
    assert validar_mes("2026-11") == "2026-11"
    with pytest.raises(ValueError):
        validar_mes("2026-13")


# --- base de datos -------------------------------------------------------


def test_migraciones_quedan_en_la_ultima_version(con):
    assert con.execute("PRAGMA user_version").fetchone()[0] == len(db.MIGRACIONES)
    assert db.migrar(con) == len(db.MIGRACIONES)  # idempotente


def test_check_rechaza_datos_invalidos(con):
    with pytest.raises(sqlite3.IntegrityError):
        db.agregar(con, "2026-11-01", -100, "gasto", "comida")
    with pytest.raises(sqlite3.IntegrityError):
        db.agregar(con, "ayer", 100, "gasto", "comida")


def test_resumen_y_presupuesto(con):
    db.agregar(con, "2026-11-01", 30_000, "gasto", "Comida", "almuerzo")
    db.agregar(con, "2026-11-02", 20_000, "gasto", "comida", "mercado")
    db.agregar(con, "2026-11-03", 10_000, "gasto", "transporte")
    db.agregar(con, "2026-10-30", 99_000, "gasto", "comida")  # otro mes
    db.agregar(con, "2026-11-01", 2_000_000, "ingreso", "salario")
    db.fijar_presupuesto(con, "comida", 40_000)

    resumen = db.resumen_por_categoria(con, "2026-11")
    assert [(f.categoria, f.total, f.cantidad, f.presupuesto) for f in resumen] == [
        ("comida", 50_000, 2, 40_000),
        ("transporte", 10_000, 1, None),
    ]
    assert db.totales(con, "2026-11") == {"gasto": 60_000, "ingreso": 2_000_000}


def test_upsert_presupuesto(con):
    db.fijar_presupuesto(con, "comida", 100)
    db.fijar_presupuesto(con, "COMIDA", 200)
    assert db.presupuestos(con) == {"comida": 200}
    assert db.quitar_presupuesto(con, "comida")
    assert db.presupuestos(con) == {}


def test_listar_filtros(con):
    db.agregar(con, "2026-11-01", 1, "gasto", "comida", "pizza grande")
    db.agregar(con, "2026-11-02", 2, "gasto", "ocio", "cine")
    assert [m.descripcion for m in db.listar(con, buscar="pizza")] == ["pizza grande"]
    assert [m.categoria for m in db.listar(con, categoria="Ocio")] == ["ocio"]
    assert len(db.listar(con, limite=1)) == 1


def test_evolucion_mensual(con):
    db.agregar(con, "2026-10-05", 100, "ingreso", "x")
    db.agregar(con, "2026-11-05", 40, "gasto", "x")
    assert db.evolucion_mensual(con) == [("2026-10", 100, 0), ("2026-11", 0, 40)]


# --- CLI de punta a punta ------------------------------------------------


def test_cli_flujo_completo(ruta_db, tmp_path, capsys):
    assert main(["--db", ruta_db, "agregar", "45k", "Comida", "almuerzo", "-f", "2026-11-10"]) == 0
    assert main(["--db", ruta_db, "agregar", "3m", "salario", "-i", "-f", "2026-11-01"]) == 0
    assert main(["--db", ruta_db, "presupuesto", "comida", "50k"]) == 0
    assert main(["--db", ruta_db, "agregar", "10k", "comida", "-f", "2026-11-11"]) == 0
    assert "Superaste el presupuesto" in capsys.readouterr().out

    assert main(["--db", ruta_db, "resumen", "-m", "2026-11"]) == 0
    salida = capsys.readouterr().out
    assert "$3.000.000" in salida and "excedido" in salida

    csv_ = tmp_path / "export.csv"
    assert main(["--db", ruta_db, "exportar", str(csv_)]) == 0
    otra_db = str(tmp_path / "otra.db")
    assert main(["--db", otra_db, "importar", str(csv_)]) == 0
    assert len(db.listar(db.conectar(otra_db))) == 3


def test_importar_es_todo_o_nada(ruta_db, tmp_path, capsys):
    csv_ = tmp_path / "malo.csv"
    csv_.write_text("fecha,monto,tipo,categoria\n2026-11-01,100,gasto,a\n2026-11-02,abc,gasto,b\n")
    assert main(["--db", ruta_db, "importar", str(csv_)]) == 2
    assert "línea 3" in capsys.readouterr().err
    assert db.listar(db.conectar(ruta_db)) == []


def test_borrar(ruta_db):
    main(["--db", ruta_db, "agregar", "100", "x"])
    assert main(["--db", ruta_db, "borrar", "1"]) == 0
    assert main(["--db", ruta_db, "borrar", "1"]) == 1

# 💸 gastos

![tests](../../actions/workflows/tests.yml/badge.svg)
![Python](https://img.shields.io/badge/python-3.11%2B-blue)
![SQLite](https://img.shields.io/badge/base%20de%20datos-SQLite-003B57)
![Licencia](https://img.shields.io/badge/licencia-MIT-green)

**Controla tus gastos, ingresos y presupuestos desde la terminal.** Rápido de usar, sin apps ni cuentas: tus datos viven en un archivo SQLite en tu computador.

```text
$ gastos a 120k comida restaurante
✔  #5  2026-11-20  -$120.000  [comida]
⚠  Llevas el 95% del presupuesto de 'comida'

$ gastos resumen
Resumen de 2026-11

  Ingresos      $3.500.000
  Gastos        $1.915.000
  Balance       $1.585.000

Categoría        Total  Nº                        Presupuesto
──────────  ──────────  ──  ────────────────────  ───────────────
arriendo    $1.200.000   1  ████████████████████
comida        $570.000   2  ███████████████████░  95% de $600.000
transporte     $85.000   1  █░░░░░░░░░░░░░░░░░░░
ocio           $60.000   1  █░░░░░░░░░░░░░░░░░░░
```

## ✨ Características

- **Escribe los montos como hablas**: `45000`, `45.000`, `45k`, `45 mil`, `1.5m`, `2 palos`.
- **Presupuestos mensuales** por categoría, con avisos al llegar al 80 % y al pasarte.
- **Resumen mensual** con gráfico de barras y **historial** de los últimos meses.
- **Búsqueda y filtros** por mes, categoría o texto.
- **Exportar / importar CSV** para abrirlo en Excel o migrar desde otra app.
- **Cero dependencias**: solo Python y su `sqlite3` incorporado.

## 📦 Instalación

```bash
git clone https://github.com/David3012b/gastos.git
cd gastos
pip install .
```

## 🚀 Uso

```bash
gastos agregar 45k comida almuerzo          # gasto de hoy (alias: gastos a)
gastos agregar 3.5m salario --ingreso       # ingreso
gastos agregar 80000 transporte -f ayer     # con fecha: hoy, ayer o 2026-11-30
gastos listar                               # últimos 20 (alias: ls)
gastos listar -m 2026-11 -c comida          # filtros
gastos listar -b pizza                      # buscar en la descripción
gastos borrar 7                             # por ID
gastos resumen                              # mes actual (alias: r)
gastos resumen -m 2026-10
gastos historial                            # últimos 6 meses
gastos presupuesto comida 600k              # fijar (alias: p)
gastos presupuesto                          # ver todos
gastos presupuesto comida --quitar
gastos exportar noviembre.csv -m 2026-11
gastos importar movimientos.csv
```

Los datos se guardan en `~/.gastos.db`. Puedes usar otro archivo con `--db ruta.db` o la variable de entorno `GASTOS_DB` (útil para tener uno personal y otro del negocio).

## 🗄️ Lo que hay por dentro (conceptos de bases de datos)

Este proyecto también sirve para aprender SQL aplicado. Todo está en [`src/gastos/db.py`](src/gastos/db.py):

| Concepto | Dónde se usa |
|---|---|
| **Migraciones con `PRAGMA user_version`** | El esquema evoluciona sin perder datos: cada versión añade una migración nueva. |
| **Restricciones `CHECK`** | La base de datos misma rechaza montos negativos, tipos inválidos o fechas mal escritas. |
| **Índices** | Sobre `fecha` y `categoria`, que son las columnas por las que más se filtra. |
| **Consultas parametrizadas (`?`)** | Evitan inyección SQL: nunca se concatena texto del usuario. |
| **`GROUP BY` + `SUM` / `COUNT`** | Totales por categoría y por mes. |
| **`LEFT JOIN`** | Une gastos con presupuestos, incluso cuando una categoría no tiene presupuesto. |
| **`CASE WHEN`** | Separa ingresos y gastos en una sola consulta (tabla pivote). |
| **UPSERT (`ON CONFLICT ... DO UPDATE`)** | Crear o actualizar un presupuesto en una sola instrucción. |
| **Transacciones** | La importación de CSV es todo o nada: si una línea está mal, no se guarda ninguna. |
| **Enteros para dinero** | Los montos se guardan como `INTEGER`, nunca `float`, para evitar errores de redondeo. |

Para explorar tus datos directamente:

```bash
sqlite3 ~/.gastos.db "SELECT categoria, SUM(monto) FROM movimientos GROUP BY categoria;"
```

## 🧪 Desarrollo

```bash
pip install -e ".[dev]"
pytest -v
ruff check .
```

## 🗺️ Ideas futuras

- [ ] Gastos recurrentes (arriendo, suscripciones) que se registran solos cada mes
- [ ] Varias cuentas (efectivo, débito, tarjeta de crédito)
- [ ] Gráficos en una página web con los mismos datos

## 📄 Licencia

MIT

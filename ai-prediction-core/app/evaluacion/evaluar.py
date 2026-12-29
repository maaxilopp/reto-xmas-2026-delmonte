"""Medición del error con leave-one-out: cada ítem se saca del historial, se estima con los
demás y se compara con sus horas reales, como si fuera una obra nueva.

Se comparan tres formas de estimar:
  * reglas solas
  * reglas × factor del ítem (un solo factor para todas las tareas)
  * reglas × factor por tarea, con el del ítem como respaldo (lo que hace el sistema)

Y se miden dos cosas, que no hay que mezclar:
  * el error del TOTAL del ítem (cuántas horas lleva el trabajo)
  * el error de CADA TAREA (cómo se reparten esas horas: lo que ve el cliente por fila)

Uso:  python -m app.evaluacion.evaluar
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Sequence
from statistics import mean
from typing import Any

from app.domain.knn import Config, estimar_factor


def _error(estimado: float, real: float) -> float:
    return abs(estimado - real) / real


def _prom(valores: list[float]) -> float | None:
    return round(100 * mean(valores), 2) if valores else None


def evaluar_loo(historial: Sequence[dict[str, Any]], cfg: Config | None = None) -> dict[str, Any]:
    filas = []  # una por ítem evaluado
    tareas = []  # una por tarea de los ítems con horas por tarea
    for i, entrada in enumerate(historial):
        if not entrada.get("es_medido", True):
            continue  # solo se evalúa contra horas medidas
        resto = list(historial[:i]) + list(historial[i + 1 :])
        res = estimar_factor(entrada["item"], resto, cfg)
        f_item, f_tarea = res["factor_analogia"], res["factores_por_tarea"]
        tipo = entrada["item"].get("tipo_trabajo")

        if entrada.get("registro_completo", True):  # el total solo se compara si está completo
            real, reglas = entrada["horas_reales"], entrada["horas_reglas"]
            fila = {
                "id": entrada["item"].get("id"),
                "tipo_trabajo": tipo,
                "usa_knn": res["usa_knn"],
                "error_reglas": _error(reglas, real),
                "error_item": _error(reglas * f_item, real),
            }
            por_tarea = entrada.get("por_tarea")
            if por_tarea:  # con horas por tarea se puede armar el total tarea por tarea
                hibrido = sum(
                    h["horas_reglas"] * f_tarea.get(t, {}).get("factor_analogia", f_item)
                    for t, h in por_tarea.items()
                )
                fila["error_hibrido"] = _error(hibrido, real)
            filas.append(fila)

        for tarea, h in (entrada.get("por_tarea") or {}).items():
            propio = tarea in f_tarea
            f = f_tarea[tarea]["factor_analogia"] if propio else f_item
            tareas.append(
                {
                    "tarea": tarea,
                    "factor_propio": propio,
                    "error_reglas": _error(h["horas_reglas"], h["horas_reales"]),
                    "error_item": _error(h["horas_reglas"] * f_item, h["horas_reales"]),
                    "error_hibrido": _error(h["horas_reglas"] * f, h["horas_reales"]),
                }
            )

    con_tareas = [f for f in filas if "error_hibrido" in f]
    por_tipo = defaultdict(list)
    for f in filas:
        por_tipo[f["tipo_trabajo"]].append(f)
    por_nombre = defaultdict(list)
    for t in tareas:
        por_nombre[t["tarea"]].append(t)

    tres = ["error_reglas", "error_item", "error_hibrido"]

    def resumen(lista: list[dict[str, Any]], campos: Sequence[str]) -> dict[str, Any]:
        return {c: _prom([x[c] for x in lista]) for c in campos}

    return {
        "total": {
            "n": len(filas),
            "n_con_knn": sum(f["usa_knn"] for f in filas),
            **resumen(filas, ["error_reglas", "error_item"]),
        },
        "total_con_horas_por_tarea": {
            "n": len(con_tareas),
            **resumen(con_tareas, tres),
        },
        "por_tarea": {
            "n": len(tareas),
            "n_con_factor_propio": sum(t["factor_propio"] for t in tareas),
            **resumen(tareas, tres),
            "detalle": {
                nombre: {"n": len(ts), **resumen(ts, tres)}
                for nombre, ts in sorted(por_nombre.items())
            },
        },
        "por_tipo": {
            tipo: {
                "n": len(fs),
                "n_con_knn": sum(f["usa_knn"] for f in fs),
                **resumen(fs, ["error_reglas", "error_item"]),
            }
            for tipo, fs in sorted(por_tipo.items())
        },
        "detalle": filas,
    }


def _imprimir(r: dict[str, Any]) -> None:
    def fila(nombre: str, d: dict[str, Any], campos: Sequence[str]) -> str:
        return f"{nombre:22s}{d['n']:>5d}" + "".join(f"{str(d.get(c, '-')):>12s}" for c in campos)

    cab = f"{'':22s}{'n':>5s}{'reglas %':>12s}{'f. ítem %':>12s}{'f. tarea %':>12s}"
    tres = ["error_reglas", "error_item", "error_hibrido"]
    print("DATOS FICTICIOS: prueban el mecanismo, no cuánto acierta con obras reales.\n")
    print("Error medio (reglas solas / × factor del ítem / × factor por tarea con respaldo)\n")
    print(cab)
    print(fila("Total del ítem", r["total"], ["error_reglas", "error_item"]))
    print(fila("  con horas por tarea", r["total_con_horas_por_tarea"], tres))
    print(fila("Cada tarea", r["por_tarea"], tres))
    for nombre, d in r["por_tarea"]["detalle"].items():
        print(fila(f"  {nombre}", d, tres))
    print(f"\nk-NN activo en {r['total']['n_con_knn']} de {r['total']['n']} ítems.")
    print(
        f"Factor propio en {r['por_tarea']['n_con_factor_propio']} de "
        f"{r['por_tarea']['n']} tareas; el resto usó el del ítem."
    )


if __name__ == "__main__":
    from .sinteticos import generar_historial

    _imprimir(evaluar_loo(generar_historial()))

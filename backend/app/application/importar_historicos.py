import csv
import re
import unicodedata
from collections import defaultdict
from decimal import Decimal, InvalidOperation
from io import StringIO
from typing import Any

from pydantic import ValidationError

from app.api.v1.schemas.calculos_historicos import CalculoHistoricoIn, ItemHistoricoIn
from app.domain.valores import CARACTERISTICAS_POR_TIPO, COMPLEJIDAD

_CONTEOS = {
    "cantidad",
    "cantidad_barras",
    "n_cortes",
    "perforaciones",
    "uniones",
    "cant_herrajes",
    "anclajes",
}
_TAREAS = {"armado_soldadura": "soldadura", "colocacion_herrajes": "herrajes"}


class CsvHistoricoInvalido(ValueError):
    """Un CSV del historial contiene datos inválidos."""


def codigo_catalogo(nombre: str) -> str:
    sin_tildes = unicodedata.normalize("NFKD", nombre).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", "_", sin_tildes.lower()).strip("_")


def _filas(
    archivos: dict[str, bytes], archivo: str, requeridas: set[str]
) -> list[tuple[str, dict[str, str]]]:
    if archivo not in archivos:
        return []
    try:
        lector = csv.DictReader(
            StringIO(archivos[archivo].decode("utf-8-sig"), newline=""), strict=True
        )
        campos = lector.fieldnames or []
        if len(campos) != len(set(campos)) or requeridas - set(campos):
            raise CsvHistoricoInvalido(f"{archivo}: faltan encabezados o hay encabezados repetidos")
        filas = []
        for fila in lector:
            lugar = f"{archivo} fila {lector.line_num}"
            if None in fila or None in fila.values():
                raise CsvHistoricoInvalido(f"{lugar}: cantidad incorrecta de columnas")
            filas.append((lugar, {k: v.strip() for k, v in fila.items() if v.strip()}))
        return filas
    except (UnicodeDecodeError, csv.Error) as error:
        raise CsvHistoricoInvalido(f"{archivo}: CSV UTF-8 inválido") from error


def _entero(valor: str, lugar: str) -> int:
    try:
        return int(valor)
    except ValueError as error:
        raise CsvHistoricoInvalido(f"{lugar}: '{valor}' debe ser un entero") from error


def _id(valor: str, lugar: str) -> int:
    numero = _entero(valor, lugar)
    if not 0 < numero <= 2_147_483_647:
        raise CsvHistoricoInvalido(f"{lugar}: se esperaba un identificador entero positivo")
    return numero


def _booleano(valor: str) -> str:
    return {"sí": "true", "si": "true", "s": "true", "n": "false", "x": "true"}.get(
        valor.lower(), valor
    )


def _valor_caracteristica(esperado: object, valor: str) -> Any:
    """Convierte el texto del CSV según la pregunta: sí/no, decimal, entero o texto."""
    if esperado is bool:
        si_no = {"sí": True, "si": True, "s": True, "x": True, "true": True}
        return si_no.get(valor.lower(), False if valor.lower() in {"no", "n", "false"} else valor)
    if esperado is Decimal and re.fullmatch(r"[0-9]+([.,][0-9]+)?", valor):
        return float(valor.replace(",", "."))
    return int(valor) if re.fullmatch(r"-?[0-9]{1,10}", valor) else valor


def _catalogo(mapa: dict[str, int], valor: str, lugar: str) -> int:
    id_catalogo = mapa.get(codigo_catalogo(valor))
    if id_catalogo is None:
        raise CsvHistoricoInvalido(f"{lugar}: '{valor}' no existe en el catálogo")
    return id_catalogo


def leer_historicos(
    archivos: dict[str, bytes],
    *,
    tipos: dict[str, int],
    roles: dict[str, int],
    tareas: dict[str, int],
    horas_por_jornada: int,
) -> list[CalculoHistoricoIn]:
    obras, errores = leer_historicos_lote(
        archivos, tipos=tipos, roles=roles, tareas=tareas, horas_por_jornada=horas_por_jornada
    )
    if errores:
        raise CsvHistoricoInvalido(errores[0]["error"])
    return obras


def leer_historicos_lote(
    archivos: dict[str, bytes],
    *,
    tipos: dict[str, int],
    roles: dict[str, int],
    tareas: dict[str, int],
    horas_por_jornada: int,
) -> tuple[list[CalculoHistoricoIn], list[dict[str, Any]]]:
    """Parsea el lote: errores estructurales del CSV hacen 422; errores por obra se reportan."""
    obras: dict[int, tuple[str, dict[str, Any]]] = {}
    for lugar, fila in _filas(archivos, "calculos.csv", {"id", "nombre", "fecha", "estado"}):
        id_obra = _id(fila.get("id", ""), lugar)
        if id_obra in obras:
            raise CsvHistoricoInvalido(f"{lugar}: id de cálculo repetido")
        datos = {k: fila[k] for k in ("nombre", "fecha", "referencia", "distancia_km") if k in fila}
        obras[id_obra] = (
            lugar,
            {
                **datos,
                "origen": "importado",
                "items": [],
                "_estado": fila.get("estado"),
            },
        )
    if not obras:
        raise CsvHistoricoInvalido("calculos.csv: se requiere al menos una obra")

    items: dict[int, dict[str, Any]] = {}
    codigos_tipo: dict[int, str] = {}
    obra_por_item: dict[int, int] = {}
    orden: dict[int, dict[int, dict[str, Any]]] = defaultdict(dict)
    columnas_item = set(ItemHistoricoIn.model_fields) - {
        "tipo_trabajo_id",
        "caracteristicas",
        "materiales",
        "registros_horas",
    }
    errores: list[dict[str, Any]] = []
    obras_invalidas: set[int] = set()

    def marcar_error(id_obra: int | None, nombre: str | None, fila: int | None, error: str) -> None:
        if id_obra is None:
            raise CsvHistoricoInvalido(error)
        errores.append({"fila": fila, "nombre": nombre, "error": error})
        obras_invalidas.add(id_obra)

    for lugar, fila in _filas(
        archivos, "items.csv", {"id", "calculo_id", "nro_item", "tipo_trabajo", "nombre"}
    ):
        try:
            id_item = _id(fila.get("id", ""), lugar)
            id_obra = _id(fila.get("calculo_id", ""), lugar)
            numero = _id(fila.get("nro_item", ""), lugar)
            if id_obra not in obras:
                raise CsvHistoricoInvalido(f"{lugar}: calculo_id no existe en calculos.csv")
            obra_por_item[id_item] = id_obra
            if id_item in items or numero in orden[id_obra]:
                raise CsvHistoricoInvalido(f"{lugar}: id o número de ítem repetido")
            if fila.get("subtipo"):
                raise CsvHistoricoInvalido(f"{lugar}: el subtipo debe ir en las características")
            item: dict[str, Any] = {k: fila[k] for k in columnas_item & fila.keys()}
            codigos_tipo[id_item] = codigo_catalogo(fila.get("tipo_trabajo", ""))
            item["tipo_trabajo_id"] = _catalogo(tipos, fila.get("tipo_trabajo", ""), lugar)
            for campo in _CONTEOS & item.keys():
                item[campo] = _entero(item[campo], f"{lugar}, {campo}")
            for campo in {"lleva_colocacion", "registro_completo"} & item.keys():
                item[campo] = _booleano(item[campo])
            if "complejidad" in item and item["complejidad"] in {"1", "2", "3"}:
                item["complejidad"] = COMPLEJIDAD[int(item["complejidad"]) - 1]
            if "tercerizado" in item:
                item["tercerizado"] = [valor.strip() for valor in item["tercerizado"].split("|")]
            item["caracteristicas"] = {}
            item["registros_horas"] = []
            items[id_item] = orden[id_obra][numero] = item
        except CsvHistoricoInvalido as error:
            id_obra = None
            nombre = None
            try:
                id_obra = _id(fila.get("calculo_id", ""), lugar)
                if id_obra in obras:
                    nombre = str(obras[id_obra][1].get("nombre", ""))
            except Exception:
                pass
            marcar_error(id_obra, nombre, _entero_o_none(fila.get("calculo_id")), str(error))

    for lugar, fila in _filas(
        archivos, "caracteristicas.csv", {"item_id", "caracteristica", "valor"}
    ):
        try:
            id_item = _id(fila.get("item_id", ""), lugar)
            item = items.get(id_item)
            campo, valor = fila.get("caracteristica"), fila.get("valor")
            if item is None or not campo or valor is None:
                raise CsvHistoricoInvalido(f"{lugar}: ítem, característica o valor inválido")
            if campo in item["caracteristicas"]:
                raise CsvHistoricoInvalido(f"{lugar}: característica repetida")
            item["caracteristicas"][campo] = _valor_caracteristica(
                CARACTERISTICAS_POR_TIPO.get(codigos_tipo[id_item], {}).get(campo), valor
            )
        except CsvHistoricoInvalido as error:
            id_obra = obra_por_item.get(_entero_o_none(fila.get("item_id")))
            nombre = str(obras[id_obra][1].get("nombre", "")) if id_obra else None
            marcar_error(id_obra, nombre, _entero_o_none(fila.get("item_id")), str(error))

    registros: dict[int, dict[int, dict[str, Any]]] = defaultdict(dict)
    for lugar, fila in _filas(
        archivos, "registro_horas.csv", {"item_id", "nro_registro", "fecha_trabajo", "es_medido"}
    ):
        try:
            id_item = _id(fila.get("item_id", ""), lugar)
            numero = _id(fila.get("nro_registro", ""), lugar)
            if id_item not in items or numero in registros[id_item]:
                raise CsvHistoricoInvalido(
                    f"{lugar}: ítem inexistente o número de registro repetido"
                )
            if not fila.get("fecha_trabajo"):
                raise CsvHistoricoInvalido(f"{lugar}: falta fecha_trabajo")
            registros[id_item][numero] = _registro(fila, lugar, roles, tareas, horas_por_jornada)
        except CsvHistoricoInvalido as error:
            id_obra = obra_por_item.get(_entero_o_none(fila.get("item_id")))
            nombre = str(obras[id_obra][1].get("nombre", "")) if id_obra else None
            marcar_error(id_obra, nombre, _entero_o_none(fila.get("item_id")), str(error))

    for id_item, filas in registros.items():
        if id_item in items:
            items[id_item]["registros_horas"] = [filas[n] for n in sorted(filas)]

    resultado: list[CalculoHistoricoIn] = []
    for id_obra, (lugar, obra) in obras.items():
        nombre = str(obra.get("nombre", ""))
        if obra.get("_estado") not in {"realizado", "terminado"}:
            marcar_error(id_obra, nombre, id_obra, f"{lugar}: el cálculo debe estar terminado")
            continue
        obra.pop("_estado", None)
        obra["items"] = [orden[id_obra][n] for n in sorted(orden[id_obra])]
        if id_obra in obras_invalidas:
            continue
        try:
            resultado.append(CalculoHistoricoIn.model_validate(obra))
        except ValidationError as error:
            detalle = "; ".join(
                f"{'.'.join(map(str, e['loc']))}: {e['msg']}" for e in error.errors()
            )
            marcar_error(id_obra, nombre, id_obra, f"{lugar}: {detalle}")
    return resultado, [e for e in errores if e.get("nombre") or e.get("error")]


def _entero_o_none(valor: str | None) -> int | None:
    try:
        return int(valor) if valor is not None else None
    except ValueError:
        return None


def _registro(
    fila: dict[str, str],
    lugar: str,
    roles: dict[str, int],
    tareas: dict[str, int],
    horas_por_jornada: int,
) -> dict[str, Any]:
    horas = fila.get("horas")
    jornales = fila.get("jornales")
    if (horas is None) == (jornales is None):
        raise CsvHistoricoInvalido(f"{lugar}: indicar horas o jornales")
    if jornales is not None:
        try:
            total = Decimal(jornales.replace(",", ".")) * horas_por_jornada
            horas = str(total.quantize(Decimal("0.01"))) if total.is_finite() else None
        except InvalidOperation as error:
            raise CsvHistoricoInvalido(f"{lugar}: jornales inválidos") from error
        if horas is None:
            raise CsvHistoricoInvalido(f"{lugar}: jornales inválidos")
    registro: dict[str, Any] = {
        "horas": horas.replace(",", ".") if horas is not None else None,
        "fecha": fila.get("fecha_trabajo"),
        "es_medido": _booleano(fila.get("es_medido", "")),
        "notas": fila.get("nota"),
    }
    if fila.get("rol"):
        registro["rol_id"] = _catalogo(roles, fila["rol"], lugar)
    if fila.get("tarea"):
        tarea = codigo_catalogo(fila["tarea"])
        registro["tarea_id"] = _catalogo(tareas, _TAREAS.get(tarea, tarea), lugar)
    return registro

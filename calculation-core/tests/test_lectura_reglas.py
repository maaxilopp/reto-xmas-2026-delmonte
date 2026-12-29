from decimal import Decimal

import pytest

from app.infrastructure.db.lectura_reglas import LectorReglasDb, ParametroInvalido


class Resultado:
    def __init__(self, filas):
        self.filas = filas

    def mappings(self):
        return self

    def all(self):
        return self.filas

    def first(self):
        return self.filas[0] if self.filas else None


class SesionFalsa:
    def __init__(self):
        self.info = {}
        self.consultas: list[str] = []

    def execute(self, sentencia, parametros=None):
        sql = str(sentencia).strip()
        self.consultas.append(sql)
        minuscula = sql.lower()
        if "set transaction" in minuscula:
            return Resultado([])
        if "from regla_tiempo" in minuscula:
            return Resultado(
                [
                    {
                        "id": 7,
                        "tarea_id": 3,
                        "tarea_nombre": "soldadura",
                        "rubro": "taller",
                        "se_cuenta_por": "uniones",
                        "condicion": None,
                        "preparacion_min": Decimal("15.00"),
                        "min_oficial": Decimal("5.00"),
                        "min_medio_oficial": Decimal("0.00"),
                        "min_peon": Decimal("0.50"),
                        "activa": True,
                    }
                ]
            )
        if "from tarea" in minuscula:
            return Resultado(
                [
                    {
                        "id": 3,
                        "nombre": "soldadura",
                        "rubro": "taller",
                        "activa": True,
                    }
                ]
            )
        if "from rol" in minuscula:
            return Resultado(
                [
                    {"id": 1, "nombre": "oficial"},
                    {"id": 2, "nombre": "medio_oficial"},
                    {"id": 3, "nombre": "peon"},
                ]
            )
        if "from parametro" in minuscula:
            return Resultado(
                [
                    {"clave": "margen_error_pct", "valor": "10"},
                    {"clave": "factor_complejidad_complejo", "valor": "1.3"},
                ]
            )
        return Resultado([])


def test_leer_contexto_lee_reglas_tareas_roles_y_parametros():
    db = SesionFalsa()
    contexto = LectorReglasDb(db).leer_contexto()

    assert len(contexto.reglas) == 1
    regla = contexto.reglas[0]
    assert regla.regla.regla_id == 7
    assert regla.tarea_nombre == "soldadura"
    assert regla.regla.tiempo_fijo_min == pytest.approx(15)
    assert regla.regla.minutos_por_unidad == pytest.approx(5.5)
    assert regla.regla.minutos_por_rol == {
        "oficial": 5.0,
        "medio_oficial": 0.0,
        "peon": 0.5,
    }
    assert regla.regla.se_cuenta_por == "uniones"
    assert contexto.tareas[3].nombre == "soldadura"
    assert contexto.roles == {1: "oficial", 2: "medio_oficial", 3: "peon"}
    assert contexto.parametros["margen_error_pct"] == "10"


def test_leer_contexto_no_escribe_en_la_base():
    db = SesionFalsa()
    LectorReglasDb(db).leer_contexto()

    assert db.consultas[0].upper() == "SET TRANSACTION READ ONLY"
    assert all(sql.upper().startswith("SELECT") for sql in db.consultas[1:])
    escrituras = ("INSERT ", "UPDATE ", "DELETE ", "ALTER ", "DROP ", "TRUNCATE ")
    assert not any(escritura in sql.upper() for sql in db.consultas for escritura in escrituras)


def test_leer_reglas_por_ids_trae_solo_las_reglas_pedidas():
    db = SesionFalsa()
    contexto = LectorReglasDb(db).leer_reglas_por_ids([7, 7])

    assert len(contexto.reglas) == 1
    assert contexto.reglas[0].regla.regla_id == 7
    assert contexto.tareas[3].nombre == "soldadura"
    assert contexto.parametros["factor_complejidad_complejo"] == "1.3"


def test_factor_complejidad_faltante_avisa_cual_parametro():
    with pytest.raises(ParametroInvalido) as error:
        LectorReglasDb.obtener_factor_complejidad({}, "complejo")

    assert "factor_complejidad_complejo" in str(error.value)


def test_factor_complejidad_no_numerico_avisa_cual_parametro():
    with pytest.raises(ParametroInvalido) as error:
        LectorReglasDb.obtener_factor_complejidad(
            {"factor_complejidad_complejo": "abc"}, "complejo"
        )

    assert "factor_complejidad_complejo" in str(error.value)


@pytest.mark.parametrize("valor", ["0", "-1", "nan", "inf"])
def test_factor_complejidad_debe_ser_finito_y_mayor_que_cero(valor):
    with pytest.raises(ParametroInvalido) as error:
        LectorReglasDb.obtener_factor_complejidad(
            {"factor_complejidad_complejo": valor}, "complejo"
        )

    assert "factor_complejidad_complejo" in str(error.value)


def test_margen_no_numerico_avisa_cual_parametro():
    with pytest.raises(ParametroInvalido) as error:
        LectorReglasDb.obtener_float_parametro(
            {"margen_error_pct": "abc"}, "margen_error_pct", 10.0
        )

    assert "margen_error_pct" in str(error.value)


def test_parametro_ausente_usa_el_defecto():
    assert LectorReglasDb.obtener_float_parametro({}, "margen_error_pct", 10.0) == 10.0

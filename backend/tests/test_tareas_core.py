from datetime import datetime

import pytest

from permisos_core import efectivos
from tareas_core import (
    aplicar_estado,
    asignable,
    puede_crear,
    puede_editar,
    validar_tarea,
)


@pytest.fixture
def defaults_tecnico():
    return efectivos("tecnico", False, {})


def test_validar_minimo_ok():
    datos, errores = validar_tarea({"titulo": " Revisar IP ", "asignado": "3"}, False)
    assert errores == []
    assert datos["titulo"] == "Revisar IP"
    assert datos["asignado"] == 3


def test_validar_requeridos():
    _, errores = validar_tarea({"asignado": 3}, False)
    assert any("título" in e for e in errores)
    _, errores = validar_tarea({"titulo": "x"}, False)
    assert errores


def test_parcial_solo_presentes():
    datos, errores = validar_tarea({"estado": "hecha"}, True)
    assert errores == []
    assert datos == {"estado": "hecha"}


@pytest.mark.parametrize("fecha", ["2026-02-30", "0202-11-05"])
def test_fecha_imposible(fecha):
    _, errores = validar_tarea({"titulo": "x", "asignado": 1, "fecha_limite": fecha}, False)
    assert errores


def test_fecha_ok():
    datos, errores = validar_tarea({"titulo": "x", "asignado": 1, "fecha_limite": "2026-12-05"}, False)
    assert errores == []


def test_hora_mala():
    _, errores = validar_tarea({"titulo": "x", "asignado": 1, "hora": "25:00"}, False)
    assert errores


def test_enum_invalido():
    _, errores = validar_tarea({"titulo": "x", "asignado": 1, "prioridad": "urgente"}, False)
    assert errores


def test_telefono_y_largos():
    _, errores = validar_tarea({"titulo": "x", "asignado": 1, "telefono": "12ab"}, False)
    assert errores
    _, errores = validar_tarea({"titulo": "x" * 201, "asignado": 1}, False)
    assert errores


def test_asignable():
    ok = {"id": 1, "rol": "tecnico", "habilitado": 1}
    assert asignable(ok, False) is True
    assert asignable({**ok, "rol": "invitado"}, False) is False
    assert asignable({**ok, "habilitado": 0}, False) is False
    assert asignable(ok, True) is False
    assert asignable(None, False) is False
    assert asignable({**ok, "rol": " Tecnico "}, False) is True


def test_puede_crear(defaults_tecnico):
    assert puede_crear(5, 7, defaults_tecnico) is None
    sin_asignar = {**defaults_tecnico, "tareas.asignar": False}
    assert puede_crear(5, 7, sin_asignar)
    assert puede_crear(5, 5, sin_asignar) is None


def test_tecnico_no_edita_ajena(defaults_tecnico):
    assert puede_editar(5, {"asignado": 7, "creador": 1}, {"estado": "hecha"}, defaults_tecnico)


def test_edita_propia(defaults_tecnico):
    assert puede_editar(5, {"asignado": 5, "creador": 1}, {"estado": "hecha"}, defaults_tecnico) is None


def test_reasignar_exige_asignar(defaults_tecnico):
    p = {**defaults_tecnico, "tareas.asignar": False}
    assert puede_editar(5, {"asignado": 5, "creador": 5}, {"asignado": 9}, p)


def test_aplicar_estado():
    ahora = datetime(2026, 12, 1, 10, 0)
    r = aplicar_estado({"estado": "hecha"}, 5, ahora)
    assert r["completada_en"] == ahora and r["completada_por"] == 5
    r = aplicar_estado({"estado": "pendiente"}, 5, ahora)
    assert r["completada_en"] is None and r["completada_por"] is None


def test_aplicar_estado_hecha_sobre_hecha_conserva_completada():
    ahora = datetime(2026, 12, 1, 10, 0)
    r = aplicar_estado({"estado": "hecha", "titulo": "x"}, 5, ahora, "hecha")
    assert "completada_en" not in r and "completada_por" not in r
    r = aplicar_estado({"estado": "hecha"}, 5, ahora, "pendiente")
    assert r["completada_en"] == ahora and r["completada_por"] == 5
    r = aplicar_estado({"estado": "pendiente"}, 5, ahora, "hecha")
    assert r["completada_en"] is None


def test_contacto_con_cliente_se_anula():
    from tareas_core import normalizar_contacto
    res, err = normalizar_contacto({"idcliente": 5, "telefono": "", "direccion": ""}, {})
    assert err is None
    assert res["telefono"] is None and res["direccion"] is None


def test_contacto_con_cliente_rechaza_texto():
    from tareas_core import MSG_CONTACTO_CLIENTE, normalizar_contacto
    _, err = normalizar_contacto({"idcliente": 5, "telefono": "809"}, {})
    assert err == MSG_CONTACTO_CLIENTE
    _, err = normalizar_contacto({"direccion": "Calle 1"}, {"idcliente": 5})
    assert err == MSG_CONTACTO_CLIENTE


def test_contacto_asignar_cliente_limpia_propio():
    from tareas_core import normalizar_contacto
    res, err = normalizar_contacto({"idcliente": 5}, {"idcliente": None, "telefono": "809"})
    assert err is None
    assert res["telefono"] is None and res["direccion"] is None


def test_contacto_sin_cliente_se_conserva():
    from tareas_core import normalizar_contacto
    res, err = normalizar_contacto({"telefono": "809"}, {"idcliente": None})
    assert err is None and res == {"telefono": "809"}
    res, err = normalizar_contacto({"idcliente": None, "titulo": "x"}, {"idcliente": 5})
    assert err is None and res == {"idcliente": None, "titulo": "x"}

from permisos_core import CATALOGO, efectivos, validar_cambios

TODAS = [p["clave"] for m in CATALOGO for p in m["permisos"]]


def test_defaults_tecnico():
    r = efectivos("tecnico", False, {})
    assert {k for k, v in r.items() if v} == {"tareas.crear", "tareas.asignar"}


def test_override_quita():
    assert efectivos("usuario", False, {"tareas.asignar": False})["tareas.asignar"] is False


def test_superadmin_siempre_todo():
    r = efectivos("superadmin", False, {"tareas.crear": False})
    assert all(r.values()) and set(r) == set(TODAS)


def test_invitado_y_solo_lectura_nada():
    assert not any(efectivos("invitado", False, {"tareas.crear": True}).values())
    assert not any(efectivos("administrador", True, {"tareas.crear": True}).values())


def test_validar_cambios_rechaza():
    assert len(validar_cambios("tecnico", False, {"tareas.nada": True})) == 1
    assert len(validar_cambios("superadmin", False, {"tareas.crear": False})) == 1
    assert len(validar_cambios("invitado", False, {"tareas.crear": True})) == 1
    assert validar_cambios("tecnico", False, {"tareas.acceso": True}) == []

"""Generador (08-09/12/2026, Hardy): condición «Gestionado hoy» y campo PDP caída (mes + históricas)."""
from datetime import date

from app.services import generador_bases_reglas as r


def test_gestionado_hoy_en_el_catalogo_y_en_la_foto():
    meta = r.CONDICIONES["GESTIONADO_HOY"]
    assert meta["nivel"] == "CLIENTE"
    assert "GESTIONADO_HOY" in r.CONDICIONES_CACHE


def test_gestionado_hoy_cuenta_cualquier_tipificacion_del_asesor():
    sql = r.sql_refrescar_condicion("GESTIONADO_HOY", 133)
    assert sql[2] == "DELETE FROM score.CondicionDia WHERE Codigo = N'GESTIONADO_HOY' AND IdCartera = 133;"
    cuerpo = sql[1]
    assert "siscob.dbo.gestion AS g" in cuerpo and "g.idCartera IN (133)" in cuerpo
    assert "g.Fecha >= :hoy AND g.Fecha < :manana" in cuerpo
    # Sin filtro por resultado: CEF, CNE y NOC cuentan igual; la máquina (pgestion) no entra
    assert "IndicadorResultado" not in cuerpo and "pgestion" not in cuerpo
    assert "x.DNI, NULL FROM" in cuerpo


def test_quitar_gestionados_hoy_es_un_paso_por_cliente():
    c = r.construir_consulta(133, {"condiciones": {"GESTIONADO_HOY": "QUITAR"}}, {}, hoy=date(2026, 12, 8))
    assert "Sin gestionado hoy" in [p[0] for p in c.pasos]
    assert r.condiciones_usadas(c) == ["GESTIONADO_HOY"]


def test_pdp_caida_mes_mas_historica_es_un_campo_de_la_vista():
    # Fase 24 (09/12/2026): la unión de PDP caídas del mes e históricas necesita su propia columna
    assert "PdpCaida" in r.COLUMNAS_VISTA

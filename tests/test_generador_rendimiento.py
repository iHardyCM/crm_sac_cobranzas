import pytest

from app.services import generador_rendimiento_service as r


def test_sql_una_lectura_con_grouping_sets_y_filtros_parametrizados():
    sql, params = r.sql_rendimiento([126, 128], "BASES", {"Osiptel": ["1", "LN"], "Tramo": ["D", "E"]})
    assert "IdCartera IN (126, 128)" in sql
    assert "Canal <> 'SIN BASE'" in sql
    assert "GROUPING SETS ((Tramo), (Orden, Tramo)" in sql and "(Fecha, Tramo)" in sql
    assert "Osiptel IN (:f0_0, :f0_1)" in sql and "Tramo IN (:f1_0, :f1_1)" in sql
    assert params == {"f0_0": "1", "f0_1": "LN", "f1_0": "D", "f1_1": "E"}
    assert "'LN'" not in sql          # los valores nunca van pegados al SQL


def test_cartera_no_filtra_canal():
    sql, _ = r.sql_rendimiento([112], "CARTERA", {})
    assert "SIN BASE" not in sql.split("FROM score.RendimientoDia")[1]


def test_filtros_invalidos():
    with pytest.raises(r.ConsultaInvalida):
        r._filtros_validos({"DNI": ["1"]})
    with pytest.raises(r.ConsultaInvalida):
        r._filtros_validos({"Tramo": "A"})
    assert r._filtros_validos({"Tramo": ["A", "", None]}) == {"Tramo": ["A"]}
    assert r._filtros_validos({"Tramo": []}) == {}


def test_cobertura_sin_filtros_no_une_bases_ni_atributos():
    sql, params = r.sql_cobertura([126], "CARTERA", {})
    assert "score.BaseDetalle" not in sql and "score.Caracteristicas" not in sql
    assert "COUNT(*) AS TelefonosDistintos" in sql and params == {}


def test_cobertura_bases_y_atributos_parametrizados():
    sql, params = r.sql_cobertura([126, 128], "BASES", {"Osiptel": ["SI"], "Tramo": ["A"], "Orden": ["1"]})
    assert "IdCartera IN (126, 128)" in sql
    assert "b.Canal IS NOT NULL" in sql and "score.BaseDetalle" in sql
    assert "ISNULL(c.S_OSIPTEL, 'SIN_DATO') IN (:c1_0)" in sql
    assert "p.Tramo IN (:c2_0)" in sql and "p.Orden IN (:c0_0)" in sql
    assert params == {"c0_0": "1", "c1_0": "SI", "c2_0": "A"}


def test_cobertura_clasifica_por_que_no_se_llamo():
    sql, _ = r.sql_cobertura([112], "CARTERA", {})
    assert "gc.EstadoPdp IN (N'VIGENTE', N'PAGADA')" in sql
    assert "SinLlamadaCliente" in sql and "ClientesSinLlamada" in sql


def test_rendimiento_bases_ventana_y_atribucion():
    sql = "\n".join(r.sql_rendimiento_bases())
    assert "'18:00'" in sql and "DATEADD(DAY, 2" in sql            # bases de la noche: hasta el fin del día siguiente
    assert "ORDER BY d.FechaGeneracion DESC" in sql                  # la base más reciente antes de la llamada
    assert "d.FechaGeneracion <= e.Momento AND e.Momento < d.VentanaFin" in sql
    assert "siscob.dbo.COMPROMISO" in sql and "cp.Monto > 0" in sql
    with pytest.raises(r.ConsultaInvalida):
        r.rendimiento_bases(126, 30)


def test_bases_sms_no_se_llevan_llamadas():
    sql = "\n".join(r.sql_rendimiento_bases())
    assert "CASE WHEN b.Canal IN ('SMS') THEN 0 ELSE 1 END AS Exclusiva" in sql
    exclusiva, sms = sql.split("INSERT INTO #ra")
    assert "d.Exclusiva = 1" in exclusiva and "TOP (1)" in exclusiva   # una llamada, una sola base de llamada
    assert "d.Exclusiva = 0" in sms and "GROUP BY d.IdBase" in sms       # el SMS ve lo que pasó después, sin quitarle nada a nadie


# ------------------------------------------------------------------ resultados guardados (27/11/2026)
from datetime import datetime


def test_ventana_de_la_base():
    assert r.ventana_fin(datetime(2026, 11, 26, 10, 5)) == datetime(2026, 11, 27)
    assert r.ventana_fin(datetime(2026, 11, 26, 17, 59)) == datetime(2026, 11, 27)
    # Desde las 18:00 la base trabaja hasta el fin del día siguiente
    assert r.ventana_fin(datetime(2026, 11, 26, 18, 0)) == datetime(2026, 11, 28)


def test_se_guarda_un_dia_despues_de_cerrar_la_ventana():
    generada = datetime(2026, 11, 26, 10, 0)            # ventana hasta el 27/11 00:00
    assert not r.listo_para_guardar(generada, datetime(2026, 11, 27, 9, 0))
    assert r.listo_para_guardar(generada, datetime(2026, 11, 28, 0, 0))


def test_base_sin_maquina_espera_tres_dias():
    base = {"FechaGeneracion": datetime(2026, 11, 23, 10, 0), "SinMaquina": True}
    assert not r.guardar_ahora(base, datetime(2026, 11, 25, 12, 0))
    assert r.guardar_ahora(base, datetime(2026, 11, 27, 0, 0))
    assert r.guardar_ahora({"FechaGeneracion": datetime(2026, 11, 23, 10, 0), "SinMaquina": False},
                           datetime(2026, 11, 25, 0, 0))


def test_normalizar_base_marca_sin_maquina_solo_en_llamadas():
    pred = r._normalizar_base({"Canal": "PRED", "MaquinaEnVentana": 0, "MontoPdp": None, "Exclusiva": 1})
    prev = r._normalizar_base({"Canal": "PREVIEW", "MaquinaEnVentana": 0, "MontoPdp": 10, "Exclusiva": 1})
    assert pred["SinMaquina"] is True and pred["MontoPdp"] == 0.0
    assert prev["SinMaquina"] is False and prev["MontoPdp"] == 10.0


def test_rendimiento_bases_va_en_un_solo_lote():
    """Las temporales (#rb, #rd…) deben crearse y usarse en el mismo lote: con parámetros, cada execute separado
    corre en su propio sp_executesql y la temporal desaparece (error 208 del 01/12/2026)."""
    llamadas = []

    class Resultado:
        def mappings(self):
            class M:
                def all(self_m):
                    return [{"IdBase": 1, "Canal": "PRED", "MontoPdp": None, "Exclusiva": 1, "EnCurso": 0}]
            return M()

    class Conn:
        def execute(self, sql, params=None):
            llamadas.append((str(sql), params))
            return Resultado()

    datos = r._calcular_bases(Conn(), 117, datetime(2026, 12, 1).date())
    assert len(llamadas) == 1
    sql, params = llamadas[0]
    assert sql.startswith("SET NOCOUNT ON;")
    assert sql.index("INTO #rb") < sql.index("FROM #rb") and params == {"id": 117, "desde": datetime(2026, 12, 1).date()}
    assert datos[0]["IdBase"] == 1

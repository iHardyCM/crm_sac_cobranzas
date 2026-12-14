"""Rango de campaña del generador para todas las carteras con campaña (14/12/2026)."""
from datetime import datetime, timedelta
from decimal import Decimal

import pytest

from app.services import generador_descargas as d
from app.services import rango_campania_programador as prog
from app.services import rango_campania_service as r


# ---------------------------------------------------------------- escala
@pytest.mark.parametrize("monto, tramo", [
    ("0.01", "1. [0 - 199.99]"), ("199.99", "1. [0 - 199.99]"), ("200", "2. [200 - 499.99]"),
    ("999.99", "3. [500 - 999.99]"), ("1000", "4. [1000 - 1499.99]"), ("2499.99", "5. [1500 - 2499.99]"),
    ("3499.99", "6. [2500 - 3499.99]"), ("4999.99", "7. [3500 - 4999.99]"), ("5000", "8. [5000 - 9999.99]"),
    ("10000", "9. [10000 - 19999.99]"), ("19999.99", "9. [10000 - 19999.99]"),
    ("20000", "10. [20000 - +["), ("150000", "10. [20000 - +["),
])
def test_escala_del_dashboard_con_tramo_de_20_mil(monto, tramo):
    assert r.etiqueta(Decimal(monto)) == tramo


def test_sin_monto_positivo_no_hay_tramo():
    assert r.etiqueta(None) is None
    assert r.etiqueta(Decimal("0")) is None
    assert r.etiqueta(Decimal("-5")) is None


def test_orden_del_filtro_de_mayor_a_menor_y_sin_informacion_al_final():
    valores = r.ORDEN_VALORES.split("|")
    assert valores[0] == "10. [20000 - +["
    assert valores[-2:] == ["1. [0 - 199.99]", "0. SIN INFORMACION"]
    assert len(valores) == 11


# ---------------------------------------------------------------- carteras
def test_carteras_acordadas_sin_vigentes():
    assert set(r.CARTERAS) == {112, 117, 124, 132, 137, 144, 148}
    for c in (126, 128, 133):
        with pytest.raises(r.RangoNoDisponible):
            r.regla_cartera(c)


def test_cada_cartera_usa_la_regla_de_las_descargas():
    for c in r.CARTERAS:
        assert r.regla_cartera(c) is d.CAMPANIA_MARCADOR[c]
        assert d.CAMPANIA_MARCADOR[c]["regla"]
    assert d.CAMPANIA_MARCADOR[112]["fuente"] is d.montos_mibanco    # MiBanco: campaña SISCOB
    assert d.CAMPANIA_MARCADOR[148]["factor_capital"] == Decimal("0.5")


# ---------------------------------------------------------------- filas por cliente
def test_un_tramo_por_cliente_del_score_y_sin_informacion_si_no_hay_campania():
    montos = {"8139483": Decimal("180"), "22222222": None, "33333333": Decimal("25000")}
    res = r.armar_filas(["08139483", "22222222", "33333333", "44444444", "08139483", " "], montos)
    assert res["filas"] == [
        {"DNI": "08139483", "Valor": "1. [0 - 199.99]"},        # cero a la izquierda: cruza igual
        {"DNI": "22222222", "Valor": "0. SIN INFORMACION"},     # en la asignación sin monto (o en conflicto)
        {"DNI": "33333333", "Valor": "10. [20000 - +["},
        {"DNI": "44444444", "Valor": "0. SIN INFORMACION"},     # fuera de la asignación
    ]
    assert res["clientes"] == 4 and res["con_campania"] == 2 and res["sin_informacion"] == 2
    assert res["campania_total"] == 25180.0
    assert list(res["por_rango"]) == ["10. [20000 - +[", "1. [0 - 199.99]", "0. SIN INFORMACION"]


def test_mibanco_suma_la_campania_siscob_del_cliente():
    filas = [
        {"NRO_DOC": "01234567", "COD_PRE": 1.0, "SAL_PRE": 1000, "IMP_TOT_DEU": 1500,
         "PRIORIDAD_CAST_COBEX": "PRIORIDAD 1", "MAX_MOR_CLI": 400, "DIA_MOR": 400},
        {"NRO_DOC": "1234567", "COD_PRE": 2.0, "SAL_PRE": 500, "IMP_TOT_DEU": 600,
         "PRIORIDAD_CAST_COBEX": "PRIORIDAD 1", "MAX_MOR_CLI": 400, "DIA_MOR": 200},
    ]
    montos = {k: v["campania"] for k, v in d.agrupar_mibanco(filas).items()}
    # 361–720 días, prioridad 1 → descuento 0.75; SISCOB = CEILING(capital × 0.45): 450 + 225
    assert montos["1234567"] == Decimal("675")
    assert r.armar_filas(["01234567"], montos)["filas"][0]["Valor"] == "3. [500 - 999.99]"


# ---------------------------------------------------------------- lectura y carga con conexión simulada
class Resultado:
    def __init__(self, filas=None, escalar=None):
        self._filas, self._escalar = filas or [], escalar

    def fetchall(self):
        return self._filas

    def scalar(self):
        return self._escalar

    def first(self):
        return self._filas[0] if self._filas else None


class Conexion:
    def __init__(self, universo, capital=(), candado=0, entidad=7, fuente_campo=None, id_carga=55):
        self.universo, self.capital, self.candado = universo, capital, candado
        self.entidad, self.fuente_campo, self.id_carga = entidad, fuente_campo, id_carga
        self.sql = []
        self.insertados = None

    def execute(self, sql, params=None):
        q = " ".join(str(sql).split())
        self.sql.append(q)
        if "sp_getapplock" in q:
            return Resultado(escalar=self.candado)
        if "FROM score.TelefonoScore" in q:
            return Resultado([(x,) for x in self.universo])
        if "FROM score.vw_BaseTrabajo" in q:
            return Resultado(list(self.capital))
        if q.startswith("SELECT Fuente FROM score.Campo"):
            return Resultado([(self.fuente_campo,)] if self.fuente_campo else [])
        if "EntidadCartera" in q:
            return Resultado(escalar=self.entidad)
        if q.startswith("INSERT INTO score.SegmentoCarga"):
            return Resultado(escalar=self.id_carga)
        if q.startswith("INSERT INTO score.SegmentoCliente"):
            self.insertados = params
        return Resultado()


def test_148_usa_el_50_por_ciento_del_capital_del_score():
    conn = Conexion(["11111111", "22222222", "33333333"],
                    capital=[("11111111", Decimal("1000")), ("22222222", None), ("33333333", Decimal("0"))])
    res = r.calcular(conn, 148)
    assert [f["Valor"] for f in res["filas"]] == ["3. [500 - 999.99]", "0. SIN INFORMACION", "0. SIN INFORMACION"]


def test_carga_reemplaza_la_vigente_de_la_cartera(monkeypatch):
    monkeypatch.setitem(d.CAMPANIA_MARCADOR, 117, dict(d.CAMPANIA_MARCADOR[117],
                        fuente=lambda conn: {"8139483": {"campania": Decimal("180")}}))
    conn = Conexion(["08139483", "99999999"])
    res = r.cargar(conn, 117, "40000000")
    assert res["id_carga"] == 55 and res["clientes"] == 2 and res["con_campania"] == 1
    assert conn.insertados == [
        {"IdCarga": 55, "Campo": "RANGO_CAMPANA", "DNI": "08139483", "Valor": "1. [0 - 199.99]"},
        {"IdCarga": 55, "Campo": "RANGO_CAMPANA", "DNI": "99999999", "Valor": "0. SIN INFORMACION"},
    ]
    orden = [q.split()[0] + " " + q.split()[1] for q in conn.sql]
    assert orden.index("UPDATE score.SegmentoCarga") < orden.index("INSERT INTO") < orden.index("DELETE s")


def test_sin_ningun_cliente_con_campania_no_se_reemplaza(monkeypatch):
    monkeypatch.setitem(d.CAMPANIA_MARCADOR, 132, dict(d.CAMPANIA_MARCADOR[132], fuente=lambda conn: {}))
    conn = Conexion(["11111111"])
    with pytest.raises(r.RangoNoDisponible):
        r.cargar(conn, 132)
    assert not any(q.startswith(("UPDATE", "INSERT", "DELETE", "MERGE")) for q in conn.sql)


def test_otra_corrida_en_curso_no_escribe(monkeypatch):
    conn = Conexion(["11111111"], candado=-1)
    res = r.cargar(conn, 124)
    assert res["omitida"] is True
    assert not any(q.startswith(("UPDATE", "INSERT", "DELETE", "MERGE")) for q in conn.sql)


def test_no_pisa_un_rango_de_otro_origen(monkeypatch):
    monkeypatch.setitem(d.CAMPANIA_MARCADOR, 117, dict(d.CAMPANIA_MARCADOR[117],
                        fuente=lambda conn: {"1": {"campania": Decimal("10")}}))
    conn = Conexion(["00000001"], fuente_campo="Analytics.dbo.CORTE")
    with pytest.raises(r.RangoNoDisponible):
        r.cargar(conn, 117)


# ---------------------------------------------------------------- programador
def test_programador_solo_con_la_variable(monkeypatch):
    monkeypatch.delenv(prog.VARIABLE_ACTIVAR, raising=False)
    assert prog.iniciar(engine=object()) is None
    monkeypatch.setenv(prog.VARIABLE_ACTIVAR, "0")
    assert prog.iniciar(engine=object()) is None


def test_programador_espera_60_minutos_tras_una_falla():
    ahora = datetime(2026, 12, 14, 8, 0)
    fallas = {112: ahora - timedelta(minutes=30), 117: ahora - timedelta(minutes=60)}
    assert prog.por_correr([112, 117, 132], fallas, ahora) == [117, 132]


def test_vuelta_recalcula_pendientes_y_anota_fallas(monkeypatch):
    class Engine:
        def connect(self):
            class Ctx:
                def __enter__(s):
                    return object()

                def __exit__(s, *a):
                    return False
            return Ctx()

    llamadas = []

    def recalcular(c, usuario, engine=None):
        llamadas.append((c, usuario))
        if c == 132:
            raise r.RangoNoDisponible("asignación vacía")
        return {"omitida": False}

    prog._fallas.clear()
    monkeypatch.setattr(r, "carteras_pendientes", lambda conn: [112, 132])
    monkeypatch.setattr(r, "recalcular", recalcular)
    ahora = datetime(2026, 12, 14, 8, 0)
    assert prog.vuelta(Engine(), ahora) == [112]
    assert llamadas == [(112, "PROGRAMADA"), (132, "PROGRAMADA")]
    assert prog._fallas == {132: ahora}
    llamadas.clear()
    assert prog.vuelta(Engine(), ahora + timedelta(minutes=5)) == [112]
    assert llamadas == [(112, "PROGRAMADA")]       # la 132 espera su hora
    prog._fallas.clear()


# ---------------------------------------------------------------- botón Actualizar
def test_actualizar_avisa_si_el_rango_no_se_pudo_calcular(monkeypatch):
    from app.services import generador_bases_service as s

    def falla(c, usuario, engine=None):
        raise r.RangoNoDisponible("Ningún cliente del score de la 132 tiene campaña")

    monkeypatch.setattr(r, "recalcular", falla)
    assert s._rango_campania(132, "40000000") == "Rango de campaña no actualizado: Ningún cliente del score de la 132 tiene campaña"
    assert s._rango_campania(126, "40000000") is None          # vigentes: sin rango
    monkeypatch.setattr(r, "recalcular", lambda c, u, engine=None: {"omitida": False})
    assert s._rango_campania(112, "40000000") is None

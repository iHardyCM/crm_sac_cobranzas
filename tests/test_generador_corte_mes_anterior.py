"""Fase 22 (04/12/2026): después de "Actualizar", los datos del mes de un corte de un mes anterior quedan vacíos."""
from app.services import generador_bases_service as s


class _Cursor:
    def __init__(self, resultado):
        self.description = [("Resultado",), ("Estado",)]
        self._filas = [(resultado, "OK")]

    def execute(self, *args): pass
    def fetchall(self): return self._filas
    def nextset(self): return False
    def close(self): pass


class _Dbapi:
    def __init__(self, resultado): self.autocommit = False; self._c = _Cursor(resultado)
    def cursor(self): return self._c


class _Raw:
    def __init__(self, resultado): self.driver_connection = _Dbapi(resultado)
    def close(self): pass


class _Motor:
    def __init__(self, resultado, falla=False):
        self.resultado, self.falla, self.sql = resultado, falla, []

    def raw_connection(self): return _Raw(self.resultado)

    def begin(self):
        motor = self

        class Ctx:
            def __enter__(self_c):
                class Conn:
                    def execute(self_x, sql, params=None):
                        if motor.falla:
                            raise RuntimeError("no existe el procedimiento")
                        motor.sql.append((str(sql), params))

                        class R:
                            def mappings(self_r):
                                class M:
                                    def first(self_m): return {"ClientesVaciados": 3, "DatosDelMesQuitados": 9}
                                return M()
                        return R()
                return Conn()

            def __exit__(self_c, *a): return False
        return Ctx()


def test_actualizar_aplica_la_regla_a_la_cartera(monkeypatch):
    motor = _Motor("OK")
    monkeypatch.setattr(s, "engine_siscob", motor)
    fila = s._actualizar_una(117, "71333556")
    assert fila["Resultado"] == "OK"
    assert len(motor.sql) == 1
    assert "sp_VaciarDatosMesAnterior" in motor.sql[0][0] and motor.sql[0][1] == {"idcartera": 117}


def test_cartera_ocupada_no_toca_nada(monkeypatch):
    motor = _Motor("OCUPADA")
    monkeypatch.setattr(s, "engine_siscob", motor)
    assert s._actualizar_una(117, "x")["Resultado"] == "OCUPADA"
    assert motor.sql == []


def test_si_falta_el_procedimiento_la_actualizacion_igual_responde(monkeypatch):
    motor = _Motor("OK", falla=True)
    monkeypatch.setattr(s, "engine_siscob", motor)
    assert s._actualizar_una(117, "x")["Resultado"] == "OK"

"""Pasos después de "Actualizar" (04/12/2026):
fase 22 vacía los datos del mes de un corte anterior; fase 23 agrega los datos complementarios."""
from app.services import generador_bases_service as s


class _Cursor:
    """Cursor falso: la actualización devuelve 'Resultado'; los procedimientos posteriores, varios resultados."""

    def __init__(self, motor):
        self.motor, self.description, self._sets = motor, None, []

    def execute(self, sql, *params):
        self.motor.ejecutados.append((sql, params))
        if self.motor.falla and "sp_ActualizarCartera" not in sql:
            raise RuntimeError("no existe el procedimiento")
        if "sp_ActualizarCartera" in sql:
            self._sets = [([("Resultado",), ("Estado",)], [(self.motor.resultado, "OK")])]
        elif "sp_DespuesDeArmar" in sql:
            self._sets = [([("Modo",), ("ClientesVaciados",)], [("APLICADO", 3)]),
                          ([("IdCartera",), ("FilasAgregadas",)], [(117, 9)])]
        else:
            self._sets = [([("Modo",), ("ClientesVaciados",), ("DatosDelMesQuitados",)], [("APLICADO", 3, 9)])]
        self._cargar()

    def _cargar(self):
        self.description, self._filas = self._sets.pop(0) if self._sets else (None, [])

    def fetchall(self): return self._filas

    def nextset(self):
        if not self._sets:
            return False
        self.motor.sets_leidos += 1
        self._cargar()
        return True

    def close(self): pass


class _Dbapi:
    def __init__(self, motor): self.autocommit = False; self.motor = motor
    def cursor(self): return _Cursor(self.motor)


class _Raw:
    def __init__(self, motor): self.driver_connection = _Dbapi(motor)
    def close(self): pass


class _Motor:
    def __init__(self, resultado, instalado=True, falla=False):
        self.resultado, self.instalado, self.falla = resultado, instalado, falla
        self.ejecutados, self.sets_leidos = [], 0

    def raw_connection(self): return _Raw(self)

    def connect(self):
        motor = self

        class Ctx:
            def __enter__(self_c):
                class Conn:
                    def execute(self_x, sql, params=None):
                        class R:
                            def scalar(self_r): return 1 if motor.instalado else None
                        return R()
                return Conn()

            def __exit__(self_c, *a): return False
        return Ctx()


def _procs(motor):
    return [sql for sql, _ in motor.ejecutados if "sp_ActualizarCartera" not in sql]


def test_actualizar_aplica_despues_de_armar_y_lee_todos_los_resultados(monkeypatch):
    motor = _Motor("OK")
    monkeypatch.setattr(s, "engine_siscob", motor)
    assert s._actualizar_una(117, "71333556")["Resultado"] == "OK"
    assert _procs(motor) == ["EXEC score.sp_DespuesDeArmar @IdCartera = ?"]
    assert ("EXEC score.sp_DespuesDeArmar @IdCartera = ?", (117,)) in motor.ejecutados
    assert motor.sets_leidos >= 1        # leyó el segundo resultado: el procedimiento terminó completo


def test_sin_fase_23_usa_solo_la_fase_22(monkeypatch):
    motor = _Motor("OK", instalado=False)
    monkeypatch.setattr(s, "engine_siscob", motor)
    s._actualizar_una(117, "x")
    assert _procs(motor) == ["EXEC score.sp_VaciarDatosMesAnterior @IdCartera = ?, @Simular = 0"]


def test_cartera_ocupada_no_toca_nada(monkeypatch):
    motor = _Motor("OCUPADA")
    monkeypatch.setattr(s, "engine_siscob", motor)
    assert s._actualizar_una(117, "x")["Resultado"] == "OCUPADA"
    assert _procs(motor) == []


def test_si_falla_el_procedimiento_la_actualizacion_igual_responde(monkeypatch):
    motor = _Motor("OK", falla=True)
    monkeypatch.setattr(s, "engine_siscob", motor)
    assert s._actualizar_una(117, "x")["Resultado"] == "OK"

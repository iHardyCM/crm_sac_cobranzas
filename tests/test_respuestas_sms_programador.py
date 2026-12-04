"""Carga automática de respuestas SMS (04/12/2026): cuándo corre y cuándo no."""
from datetime import datetime, timedelta
from unittest.mock import patch

from app.services import respuestas_sms_programador as prog

HOY = datetime(2026, 12, 4, 10, 0, 0)


def test_corre_cada_10_minutos_en_horario():
    assert prog.debe_correr(HOY, None)
    assert prog.debe_correr(HOY, HOY - timedelta(minutes=10))
    assert not prog.debe_correr(HOY, HOY - timedelta(minutes=9))


def test_no_corre_fuera_de_horario():
    assert not prog.debe_correr(HOY.replace(hour=6, minute=59), None)
    assert not prog.debe_correr(HOY.replace(hour=22, minute=1), None)
    assert prog.debe_correr(HOY.replace(hour=22, minute=0), None)


def test_solo_se_activa_con_la_variable(monkeypatch):
    monkeypatch.delenv(prog.VARIABLE_ACTIVAR, raising=False)
    assert prog.iniciar(engine=object()) is None
    monkeypatch.setenv(prog.VARIABLE_ACTIVAR, "0")
    assert prog.iniciar(engine=object()) is None


def test_vuelta_lanza_la_carga_solo_si_toca():
    class Resumen:
        omitida = False
        resultado = "OK"
    with patch.object(prog, "ultimo_inicio", return_value=HOY - timedelta(minutes=3)), \
         patch.object(prog.sync, "ejecutar") as ejecutar:
        assert prog.vuelta(None, ahora=HOY) is False
        ejecutar.assert_not_called()
    with patch.object(prog, "ultimo_inicio", return_value=HOY - timedelta(minutes=15)), \
         patch.object(prog.sync, "ejecutar", return_value=Resumen()) as ejecutar:
        assert prog.vuelta(None, ahora=HOY) is True
        ejecutar.assert_called_once_with(None, "PROGRAMADA", ahora=HOY)

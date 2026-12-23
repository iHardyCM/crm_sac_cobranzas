"""Radar Compartamos: las cuentas castigadas se muestran por saldo capital y campaña. No consulta la base de datos."""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.services import cliente_crm_service as crm  # noqa: E402

CASTIGO = {"CodOperacion": "00000000000000000101", "Condicion": "CASTIGADO", "SdoCapital": 1000.0, "SdoCapitalVencido": 0.0, "Deuda_Total": 1900.0}
VIGENTE = {"CodOperacion": "00000000000000000202", "Condicion": "VENCIDO", "SdoCapital": 500.0, "SdoCapitalVencido": 300.0, "Deuda_Total": 650.0}
CAMPANAS = {"101": {"saldo_capital": 1000.0, "descuento": 60.0, "monto": 400.0}, "202": {"saldo_capital": 500.0, "descuento": 50.0, "monto": 250.0}}


class RadarCastigoTest(unittest.TestCase):
    def test_solo_castigo(self):
        operacion = crm.normalizar_operacion(CASTIGO)
        crm.aplicar_campana_castigo(operacion, CAMPANAS)
        self.assertTrue(operacion["es_castigo"])
        self.assertEqual([(a["nombre"], a["monto"]) for a in operacion["alternativas_cobro"]], [("Cancelación con campaña", 400.0)])
        situacion = crm.construir_situacion([operacion])
        self.assertTrue(situacion["es_castigo"])
        self.assertEqual((situacion["capital"], situacion["capital_castigado"]), (1000.0, 1000.0))

    def test_vigente_no_cambia(self):
        operacion = crm.normalizar_operacion(VIGENTE)
        crm.aplicar_campana_castigo(operacion, CAMPANAS)
        self.assertFalse(operacion["es_castigo"])
        self.assertNotIn("campana_castigo", operacion)
        self.assertFalse(crm.construir_situacion([operacion])["es_castigo"])

    def test_cliente_con_castigo_y_vigente(self):
        situacion = crm.construir_situacion([crm.normalizar_operacion(CASTIGO), crm.normalizar_operacion(VIGENTE)])
        self.assertFalse(situacion["es_castigo"])
        self.assertEqual((situacion["capital_vencido"], situacion["capital_castigado"]), (300.0, 1000.0))

    def test_sin_campana_no_inventa_monto(self):
        operacion = crm.normalizar_operacion(CASTIGO)
        crm.aplicar_campana_castigo(operacion, {})
        self.assertEqual(operacion["alternativas_cobro"], [])
        self.assertFalse(crm.es_condicion_castigo(None))


if __name__ == "__main__":
    unittest.main()

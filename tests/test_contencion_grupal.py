"""Contención grupal: qué cuotas cubre el monto del banco y cuánto cobrar. No consulta la base de datos."""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.services.contencion_grupal import calcular_contencion, descuento_capital  # noqa: E402


def montos(resultado):
    return [(p["cuotas"], p["monto"], p["regla"]) for p in resultado["propuestas"]]


class ContencionGrupalTest(unittest.TestCase):
    def test_catorce_dias_cubre_dos_cuotas(self):
        r = calcular_contencion([10.56, 269.25, 278.43], [12.99, 369.36, 357.54], 5, 153.8955, 470.01,
                                "45% Capital", "45% Capital", "45% Capital", 8)
        self.assertEqual((r["estado"], r["cuotas"], r["numeros"]), ("CAMPANA", 2, [5, 6]))
        self.assertEqual([d["pago"] for d in r["detalle"]], [5.81, 148.09])
        self.assertEqual(montos(r), [(1, 12.99, "COMPLETA"), (2, 153.9, "CAMPANA"), (3, 307.03, "DESCUENTO")])

    def test_monto_del_banco_es_la_cancelacion(self):
        r = calcular_contencion([174.26, 598.98, 0], [279.26, 1018.53, 0], 5, 463.944, 463.944,
                                "45% Capital", None, "40% Capital", 6)
        self.assertEqual((r["estado"], r["cuotas"], r["numeros"]), ("CANCELACION", 2, [5, 6]))
        self.assertEqual(montos(r), [(1, 95.84, "DESCUENTO"), (2, 463.94, "CANCELACION")])

    def test_una_cuota(self):
        r = calcular_contencion([300, 310, 0], [420, 400, 0], 3, 165, 900, "45% Capital", None, None, 8)
        self.assertEqual((r["estado"], r["cuotas"]), ("CAMPANA", 1))
        self.assertEqual(montos(r)[0], (1, 165.0, "CAMPANA"))

    def test_limite_de_cien(self):
        self.assertEqual(montos(calcular_contencion([90], [99.99], 1, 49.5, None, "45% Capital"))[0], (1, 99.99, "COMPLETA"))
        self.assertEqual(montos(calcular_contencion([90], [100], 1, 49.5, None, "45% Capital"))[0], (1, 49.5, "CAMPANA"))

    def test_no_cuadra_no_inventa_cuotas(self):
        r = calcular_contencion([200, 200], [250, 250], 1, 777, None, "45% Capital")
        self.assertEqual((r["estado"], r["cuotas"], r["numeros"]), ("NO_CUADRA", None, []))
        self.assertEqual(montos(r)[1], (2, 220.0, "DESCUENTO"))

    def test_pago_cuotas_despues_de_la_asignacion(self):
        r = calcular_contencion([278.43, 296.33], [357.54, 354.96], 7, 153.8955, 598.2, "45% Capital", "50% Capital",
                                "30% Capital", 8, cuotas_pagadas=4)
        self.assertEqual((r["estado"], r["cuotas"], r["cuotas_pagadas_asignacion"]), ("YA_PAGO", None, 4))
        self.assertEqual([q["cobrar_sola"] for q in r["desglose"]], [153.14, 162.98])
        self.assertEqual([q["contener"] for q in r["desglose"]], [None, None])

    def test_sin_campana_es_capital_completo(self):
        r = calcular_contencion([924.63, 993.03], [1135.22, 1063.15], 5, 924.63, None, "Sin Campaña", None, None, 6, cuotas_pagadas=4)
        self.assertEqual((r["estado"], r["cuotas"], r["descuento"]), ("CAMPANA", 1, 0.0))
        self.assertEqual(r["desglose"][1]["cobrar_sola"], 993.03)

    def test_desglose_cuadra_con_el_total_y_la_contencion(self):
        r = calcular_contencion([10.56, 269.25, 278.43], [12.99, 369.36, 357.54], 5, 153.8955, 598.2, "45% Capital",
                                "50% Capital", "30% Capital", 8, cuotas_pagadas=4, seguro=[0, 3.38, 2.30])
        self.assertEqual([(q["cobrar_sola"], q["contener"]) for q in r["desglose"]],
                         [(12.99, 5.81), (148.09, 148.09), (153.14, None)])
        for q in r["desglose"]:
            self.assertAlmostEqual(q["capital"] + q["seguro"] + q["otros_cargos"], q["total"], 2)

    def test_sin_descuento_legible_no_propone(self):
        r = calcular_contencion([200], [250], 1, 110, None, "100% Intereses")
        self.assertEqual(montos(r), [(1, None, "SIN_REGLA")])
        self.assertIsNone(descuento_capital(None))
        self.assertEqual(calcular_contencion([None], [None], None, None)["estado"], "SIN_DATO")


if __name__ == "__main__":
    unittest.main()

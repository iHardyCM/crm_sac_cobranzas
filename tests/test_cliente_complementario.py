"""Información complementaria en Más datos del cliente (Hardy, 09/12/2026). Sin base de datos."""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.services.cliente_crm_service import construir_complementario  # noqa: E402

IMPORTADO = {
    "CODMES": 202612, "DOCUMENTO": "01234567", "FechaCarga": "2026-12-05 10:00:00",
    "ruc_estado": "A", "ruc_empresa": "EMPRESA SAC", "ruc_trabajo": "20123456789", "anio_mes_cobro": "202610",
    "ruc_sueldo": "1850.50", "cantidad_empresas": "3", "calificacion_normal": "66.67", "calificacion_cpp": "0",
    "calificacion_deficiente": "", "calificacion_dudoso": None, "calificacion_perdida": "33.33",
    "numero_vehiculos": "1", "numero_copropiedad": "0", "vehiculo_clase": "AUTOMOVIL", "vehiculo_marca": "TOYOTA",
    "vehiculo_compra": "2019.0", "vehiculo_fabricacion": "2018", "vehiculo_placa": "ABC123",
    "departamento": "AREQUIPA", "provincia": "AREQUIPA", "distrito": "CAYMA", "direccion": "AV. X 123",
    "data_procedencia": "RENIEC",
}
CONSOLIDADO = {"DNI": "01234567", "Fuente": "CobAuto.score.DatoComplementarioImportado", "Codmes": 202612,
               "SituacionLaboral": "DEPENDIENTE", "EntidadesReportantes": 3, "Departamento": "AREQUIPA",
               "FechaCarga": "2026-12-06 05:00:00"}


class ComplementarioTest(unittest.TestCase):
    def test_sin_datos_no_disponible(self):
        r = construir_complementario(None, None, [], True)
        self.assertFalse(r["disponible"])
        self.assertIn("no tiene", r["motivo"])

    def test_grupos_desde_lo_importado(self):
        r = construir_complementario(IMPORTADO, CONSOLIDADO, [], True)
        self.assertTrue(r["disponible"])
        self.assertEqual(r["codmes"], 202612)
        self.assertEqual(r["laboral"]["situacion"], "DEPENDIENTE")          # la del generador
        self.assertEqual(r["laboral"]["sueldo"], 1850.5)
        self.assertEqual(r["financiero"]["entidades"], 3)
        self.assertEqual(r["financiero"]["calificacion"], {"normal": 66.67, "cpp": 0.0, "perdida": 33.33})  # vacíos fuera
        self.assertEqual(r["bienes"]["anio_compra"], 2019)
        self.assertEqual(r["ubicacion"]["distrito"], "CAYMA")
        self.assertEqual(r["financiero"]["detalle"], [])

    def test_detalle_por_entidad(self):
        detalle = [{"Periodo": "202609", "Entidad": "BANCO X", "Deuda": 1500.5, "DiasAtraso": 12, "Rango": 4,
                    "Castigado": 1, "Judicial": 0}]
        r = construir_complementario(IMPORTADO, None, detalle, True)
        d = r["financiero"]["detalle"][0]
        self.assertEqual((d["entidad"], d["calificacion"], d["deuda"], d["dias_atraso"]), ("BANCO X", "Pérdida", 1500.5, 12))
        self.assertTrue(d["castigado"])
        self.assertFalse(d["judicial"])
        self.assertNotIn("situacion", r["laboral"])                         # sin consolidado no se inventa

    def test_solo_consolidado(self):
        r = construir_complementario(None, CONSOLIDADO, [], False)
        self.assertEqual(r["fuente"], "CobAuto.score.DatoComplementarioImportado")
        self.assertEqual(r["financiero"]["entidades"], 3)
        self.assertEqual(r["ubicacion"], {"departamento": "AREQUIPA"})
        self.assertFalse(r["financiero"]["detalle_instalado"])


if __name__ == "__main__":
    unittest.main()

"""Excel de respuestas, sin conexión a Mowa ni SQL."""

import unittest
from datetime import date
from io import BytesIO
from unittest.mock import patch

from fastapi import HTTPException
from openpyxl import load_workbook

from app.api.routes_respuestas_mowa import ExportacionSms, exportar_sms_mowa
from app.services.respuestas_mowa_export import generar_excel_respuestas


class ExportacionMowaTests(unittest.TestCase):
    def setUp(self):
        self.fila = {
            "cuenta": "INTERBANK_BC", "campana_id": 100, "campana": "Aviso",
            "id": "1", "mensaje_id": "501", "idcartera": 117, "idcliente": 11,
            "dni": "04066636", "cliente": "Cliente A", "telefono": "956300337",
            "recibido": "2026-11-18T17:59:34", "texto": "=SUM(1,1)",
            "estado": "PENDIENTE", "estado_mowa_etiqueta": "ASESORAMIENTO",
            "mensaje_enviado_fecha": "2026-11-18", "mensaje_enviado": "Aviso SMS",
            "gestion_posterior": None, "gestion_posterior_id": None,
            "gestion_posterior_texto": None, "motivo": None,
        }
        self.datos = {
            "desde": "2026-11-01", "hasta": "2026-11-19", "cuenta": None,
            "estado_filtro": "PENDIENTE", "completo": False,
            "advertencias": ["PROPIA_BIZNES: lectura incompleta"],
            "conversaciones": [{"estado": "PENDIENTE", "filas": [
                self.fila, {**self.fila, "id": "2", "texto": "Segunda respuesta",
                            "recibido": "2026-11-18T17:59:35"},
                {**self.fila, "id": "3", "texto": "Tercera respuesta",
                 "recibido": "2026-11-18T17:59:36"},
            ]}],
        }

    def test_excel_una_fila_cliente_tres_respuestas_y_parcial(self):
        archivo = generar_excel_respuestas(self.datos, {117})
        libro = load_workbook(BytesIO(archivo), read_only=False)
        self.assertEqual(libro.sheetnames, ["Clientes", "Respuestas", "Consulta"])
        self.assertEqual(libro["Clientes"].max_row, 2)
        self.assertEqual(libro["Clientes"]["H2"].value, 3)
        encabezados = [c.value for c in libro["Clientes"][1]]
        sms = encabezados.index("SMS enviado (al que respondió)") + 1
        self.assertEqual(libro["Clientes"].cell(2, sms).value, "Aviso SMS")
        self.assertEqual(libro["Clientes"].cell(2, sms + 1).value, "Tercera respuesta")  # Última respuesta al lado.
        self.assertEqual(libro["Respuestas"].max_row, 4)
        self.assertEqual(libro["Respuestas"]["K2"].value, "=SUM(1,1)")
        self.assertEqual(libro["Respuestas"]["K2"].data_type, "s")
        metadatos = {a: b for a, b in libro["Consulta"].iter_rows(min_row=2, values_only=True)}
        self.assertEqual(metadatos["Consulta"], "Parcial")
        self.assertEqual(metadatos["Carteras autorizadas"], "117")
        self.assertEqual(metadatos["Respuestas exportadas"], 3)

    def test_supervisor_no_exporta_cartera_ajena(self):
        payload = ExportacionSms(**self.datos)
        supervisor = {"dni": "s", "tipo": "SUPERVISOR", "idcartera": 124,
                      "permisos_vistas": {"respuestas_mowa": True}}
        with patch("app.api.routes_respuestas_mowa.generar_excel_respuestas") as generar:
            with self.assertRaises(HTTPException) as error:
                exportar_sms_mowa(payload, usuario=supervisor).send(None)
        self.assertEqual(error.exception.status_code, 403)
        generar.assert_not_called()

    def test_excel_conserva_tipo_e_indicador_de_primera_gestion(self):
        fila = {**self.fila, "estado": "ATENDIDA", "gestion_posterior": "2026-11-18T18:00:00",
                "gestion_posterior_id": 42, "gestion_posterior_tipo": "NOC",
                "gestion_posterior_indicador": "No contesta", "gestion_posterior_texto": "Llamada sin respuesta"}
        datos = {**self.datos, "conversaciones": [{"estado": "ATENDIDA", "filas": [fila]}]}
        libro = load_workbook(BytesIO(generar_excel_respuestas(datos, {117})), read_only=True)
        for nombre in ("Clientes", "Respuestas"):
            valores = dict(zip((c.value for c in libro[nombre][1]),
                              (c.value for c in libro[nombre][2])))
            self.assertEqual(valores["Tipo primera gestión"], "NOC")
            self.assertEqual(valores["Indicador"], "No contesta")

    def test_excel_con_asignaciones_muestra_agente_y_sin_asignar(self):
        otro = {**self.fila, "idcliente": 12, "dni": "11111111", "cliente": "Cliente B", "id": "9"}
        datos = {**self.datos, "conversaciones": [
            {"estado": "PENDIENTE", "filas": [self.fila]}, {"estado": "INTENTADA", "filas": [otro]}]}
        mapa = {(117, 11): {"agente_usuario": "45678901", "agente_nombre": "Ana Ruiz",
                            "fecha_asignacion": "2026-12-07 10:30"}}
        libro = load_workbook(BytesIO(generar_excel_respuestas(datos, {117}, mapa)), read_only=True)
        filas = list(libro["Clientes"].iter_rows(values_only=True))
        encabezados = filas[0]
        self.assertEqual(encabezados[:4], ("Estado conversación", "Asignado a", "Usuario asignado", "Fecha de asignación"))
        por_dni = {f[encabezados.index("DNI")]: f for f in filas[1:]}
        self.assertEqual(por_dni["04066636"][1:4], ("Ana Ruiz", "45678901", "2026-12-07 10:30"))
        self.assertEqual(por_dni["11111111"][1], "Sin asignar")
        self.assertEqual(por_dni["04066636"][encabezados.index("Respuestas")], 1)   # sigue siendo número
        resp = list(libro["Respuestas"].iter_rows(values_only=True))
        self.assertEqual(resp[0][-2:], ("Asignado a", "Usuario asignado"))
        self.assertEqual(resp[1][-2:], ("Ana Ruiz", "45678901"))

    def test_excel_sin_asignaciones_no_agrega_columnas(self):
        libro = load_workbook(BytesIO(generar_excel_respuestas(self.datos, {117})), read_only=True)
        self.assertNotIn("Asignado a", [c.value for c in libro["Clientes"][1]])


if __name__ == "__main__":
    unittest.main()

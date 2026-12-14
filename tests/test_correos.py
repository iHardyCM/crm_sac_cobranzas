"""Correos de cobranza (14/12/2026): lectura de Teleprom, fuentes, reglas de la base y archivos."""
import io
import zipfile

import pandas as pd
import pytest

from app.services import correos_export as ce
from app.services import correos_service as cs


def _excel(hojas):
    salida = io.BytesIO()
    with pd.ExcelWriter(salida, engine="openpyxl") as w:
        for nombre, df in hojas.items():
            df.to_excel(w, sheet_name=nombre, index=False)
    return salida.getvalue()


# ---------------------------------------------------------------- categorías de Teleprom
@pytest.mark.parametrize("estado, causa, categoria", [
    ("Envío exitoso", "Aceptado_por_Destino", cs.EXITO),
    ("Envío exitoso", "Abierto_por_Destinatario", cs.EXITO),
    ("Envío exitoso", "Esperando_Entrega", cs.PENDIENTE),
    ("Envío fallido", "Mailbox_Full", cs.TEMPORAL),
    ("Envío fallido", "Soft_Bounce", cs.TEMPORAL),
    ("Envío fallido", "Rechazado_por_Destino", cs.PERMANENTE),
    ("Envío fallido", "Mailbox_Notfound", cs.PERMANENTE),
    ("Envío fallido", "Desuscripto", cs.DESUSCRITO),
    ("Envío exitoso", "Marcado_como_SPAM", cs.SPAM),
    ("Inválido", None, cs.INVALIDO),
    ("Envío fallido", "Causa_Nueva", cs.OTRO),
])
def test_categoria_de_cada_causa(estado, causa, categoria):
    assert cs.categoria(estado, causa) == categoria


def test_desuscrito_y_spam_solo_para_su_banco():
    assert cs.QUITAN_PARA_SU_ENTIDAD == {cs.DESUSCRITO, cs.SPAM}
    assert cs.TEMPORAL in cs.QUITAN_PARA_TODOS and cs.EXITO not in cs.QUITAN_PARA_TODOS


# ---------------------------------------------------------------- lectura de archivos
def test_devoluciones_lee_las_hojas_con_correo_y_estado():
    contenido = _excel({
        "Hoja1": pd.DataFrame({"DOCUMENTO": ["1"], "EMAIL": ["a@b.com"]}),        # base de envío: se ignora
        "Fallido": pd.DataFrame({"Correo": [" X@Gmail.com ", "y@b.com"], "Estado": ["Envío fallido"] * 2,
                                 "Causa": ["Mailbox_Full", "Desuscripto"], "Fecha/Hora": ["03/09/2026 13:16:37"] * 2,
                                 "Dato1": ["44104575", "07284076"]}),
        "Invalido": pd.DataFrame({"Correo": ["juan_oca a@hotmail.com"], "Estado": ["Inválido"], "Causa": [None]}),
    })
    p = cs.preparar("DEVOLUCIONES", cs.leer_hojas(contenido, "x.xlsx"))
    assert p["resumen"]["hojas_usadas"] == ["Fallido", "Invalido"] and p["resumen"]["hojas_ignoradas"] == ["Hoja1"]
    f = p["filas"].set_index("Email")
    assert f.loc["x@gmail.com", "Categoria"] == cs.TEMPORAL and f.loc["x@gmail.com", "Documento"] == "44104575"
    assert f.loc["y@b.com", "Categoria"] == cs.DESUSCRITO
    assert f.loc["juan_oca a@hotmail.com", "Categoria"] == cs.INVALIDO
    assert f.loc["x@gmail.com", "FechaHora"].month == 9                       # día primero (03/09 = 3 de setiembre)


def test_correos_toma_todas_las_columnas_de_correo_y_recupera_ceros():
    contenido = _excel({"EMPRESA": pd.DataFrame({
        "NRO_DOCUMENTO": ["1234567", "48715048"], "EMAIL_1": ["a@x.com", None], "EMAIL_2": ["b@x.com", "c@x.com"],
        "GESTOR_CORREO": ["gestor@ibk.pe", "gestor@ibk.pe"]})})
    f = cs.preparar("CORREOS", cs.leer_hojas(contenido, "x.xlsx"))["filas"]
    assert sorted(f.Email) == ["a@x.com", "b@x.com", "c@x.com"]                 # el correo del gestor no cuenta
    assert set(f.Documento) == {"01234567", "48715048"} and "1234567" in set(f.Clave)


def test_archivo_sin_columnas_se_rechaza():
    contenido = _excel({"Hoja1": pd.DataFrame({"A": [1]})})
    with pytest.raises(cs.CorreosInvalido):
        cs.preparar("DEVOLUCIONES", cs.leer_hojas(contenido, "x.xlsx"))


# ---------------------------------------------------------------- asignación
def _ibk():
    return pd.DataFrame({
        "PERIODO": ["202612"] * 4, "NRO_DOCUMENTO": ["10001351", "10001351", "20002964", "30000001"],
        "CJ": ["0001", "0002", "0003", "0004"], "PRIMER_NOMBRE": ["JESSICA", "JESSICA", "URBANO", "ANA"],
        "SEGUNDO_NOMBRE": ["MERCEDES", "MERCEDES", None, None], "APELLIDO_PATERNO": ["RUIZ", "RUIZ", "SANTA CRUZ", "LUNA"],
        "APELLIDO_MATERNO": ["KAWAMOTO", "KAWAMOTO", "CAJA", "SOL"],
        "DEUDA_TOTAL_MN": ["1000", "500", "2000", "300"], "CAPITAL_MN": ["800", "400", "1500", "250"],
        "IMPORTE_CANCELACION_OPTIMO": ["560", "0", "1050", "200"],
        "TIPO_CARTERA": ["STOCK", "STOCK", "TRANSACCION", "CANCELACION SIN NOTA DE ABONO"],
        "SUB_TIPO_CARTERA": ["STOCK", "NUEVO - JUDICIAL", "TRANSACCION", "NUEVO - CANCELACION"],
        "EMAIL_1": ["j@x.com", "j@x.com", "u@x.com", "a@x.com"], "EMAIL_2": [None, "j2@x.com", None, None],
        "EMAIL_3": [None] * 4, "GESTOR_CORREO": ["g@ibk.pe"] * 4})


def test_interbank_optimo_o_capital_y_tipos_excluidos():
    c = cs.cuentas_interbank(_ibk())
    assert list(c.IMPORTE) == [560, 400, 1050, 200]
    assert list(c.IMPORTE_FUENTE) == ["OPTIMO", "CAPITAL", "OPTIMO", "OPTIMO"]
    assert list(c.EXCLUIDA.fillna("")) == ["", "", "TRANSACCION", "CANCELACION SIN NOTA DE ABONO"]
    assert c.NOMBRE[0] == "JESSICA MERCEDES RUIZ KAWAMOTO" and c.NOMBRE[2] == "URBANO SANTA CRUZ CAJA"
    assert c.EMAILS[1] == ["j@x.com", "j2@x.com"]


def test_mibanco_operacion_float_correos_y_moneda():
    df = pd.DataFrame({"NRO_DOC": ["620"], "COD_PRE": [113004414566000.0], "NOM_CLI": ["REATEGUI  MORI"],
                       "IMP_TOT_DEU": [1000.5], "SAL_PRE": [800], "CORREO_1": ["R@Gmail.com"], "MONEDA": ["1"]})
    c = cs.cuentas_mibanco(df)
    assert c.OPERACION[0] == "113004414566000" and c.DOCUMENTO[0] == "00000620" and c.CLAVE[0] == "620"
    assert c.EMAILS[0] == ["r@gmail.com"] and c.NOMBRE[0] == "REATEGUI MORI" and c.MONEDA[0] == "1"


def test_falta_una_columna_de_la_asignacion():
    with pytest.raises(cs.CorreosInvalido, match="SAL_PRE"):
        cs.cuentas_mibanco(pd.DataFrame({"NRO_DOC": ["1"], "COD_PRE": [1], "NOM_CLI": ["A"], "IMP_TOT_DEU": [1]}))


# ---------------------------------------------------------------- reglas de la base
def _otras(*filas):
    return pd.DataFrame(list(filas), columns=["CLAVE", "EMAIL", "FUENTE"])


def test_base_interbank_reglas():
    cuentas = cs.cuentas_interbank(_ibk())
    estado = {"10001351": {"CONDICION": "NUEVO", "ESTADO_PDP": "VIGENTE", "ESTADO_SEGUIMIENTO": "SIN SEG"}}
    otras = _otras(("10001351", "J@X.COM", "BASES INTERNAS"), ("10001351", "malo@x.com", "BASES INTERNAS"),
                   ("99999999", "otro@x.com", "SEARCH"))
    r = cs.armar(cuentas, estado, otras, {"malo@x.com": "Mailbox_Notfound"}, (set(), set()), cs.Opciones())
    base = r["base"].set_index("EMAIL")
    assert list(base.index) == ["j2@x.com", "j@x.com"]
    j = base.loc["j@x.com"]
    assert j.FUENTE == "ASIGNACION + BASES INTERNAS"
    assert (j.DEUDA_TOTAL, j.IMPORTE, j.MARCA) == (1500, 960, "OPTIMO+CAPITAL")
    motivos = dict(zip(r["quitados"].EMAIL, r["quitados"].MOTIVO))
    assert motivos["malo@x.com"] == "DEVOLUCIÓN: Mailbox_Notfound"
    assert motivos["u@x.com"] == "TIPO DE CARTERA: TRANSACCION"
    assert motivos["a@x.com"] == "TIPO DE CARTERA: CANCELACION SIN NOTA DE ABONO"
    assert motivos["otro@x.com"] == "NO ESTÁ EN LA ASIGNACIÓN"
    # PDP vigente y cuenta judicial no salen: van a revisar
    assert set(r["revisar"].EMAIL) == {"j@x.com", "j2@x.com"}
    assert "Cuenta judicial" in r["revisar"].MOTIVO_REVISION.iloc[0] and "PDP VIGENTE" in r["revisar"].MOTIVO_REVISION.iloc[0]
    # marcando PDP vigente, sale
    r2 = cs.armar(cuentas, estado, otras, {}, (set(), set()), cs.Opciones(quitar_pdp=["VIGENTE"]))
    assert r2["base"].empty and set(r2["quitados"].MOTIVO) >= {"PDP VIGENTE"}


def test_condicion_lista_negra_y_sintaxis():
    cuentas = cs.cuentas_interbank(_ibk().iloc[:2])
    estado = {"10001351": {"CONDICION": "CANCELADO"}}
    r = cs.armar(cuentas, estado, _otras(), {}, (set(), set()), cs.Opciones())
    assert set(r["quitados"].MOTIVO) == {"CONDICIÓN CANCELADO"}
    r = cs.armar(cuentas, {}, _otras(), {}, ({"10001351"}, set()), cs.Opciones())
    assert set(r["quitados"].MOTIVO) == {"LISTA NEGRA"}
    r = cs.armar(cuentas, {}, _otras(("10001351", "sin arroba", "SEARCH")), {}, (set(), {"j2@x.com"}), cs.Opciones())
    motivos = dict(zip(r["quitados"].EMAIL, r["quitados"].MOTIVO))
    assert motivos == {"j2@x.com": "LISTA NEGRA", "sin arroba": "SINTAXIS INVÁLIDA"}


def test_mibanco_moneda_dudosa_sale_a_revisar():
    df = pd.DataFrame({"NRO_DOC": ["1", "1", "2"], "COD_PRE": [1.0, 2.0, 3.0], "NOM_CLI": ["A", "A", "B"],
                       "IMP_TOT_DEU": [100, 9089.53, 500], "SAL_PRE": [90, 25900.66, 400],
                       "CORREO": ["a@x.com", "a@x.com", "b@x.com"]})
    r = cs.armar(cs.cuentas_mibanco(df), {}, _otras(), {}, (set(), set()), cs.Opciones(), revisar_moneda=True)
    assert list(r["base"].EMAIL) == ["b@x.com"]
    assert r["quitados"].MOTIVO.iloc[0].startswith("REVISAR MONEDA")
    assert len(r["moneda"]) == 2                                             # todas las operaciones del cliente


# ---------------------------------------------------------------- archivos
def test_archivos_interbank_con_variables_de_teleprom():
    cuentas = cs.cuentas_interbank(_ibk().iloc[:2])
    r = cs.armar(cuentas, {}, _otras(), {}, (set(), set()), cs.Opciones())
    r.update(cartera=cs.CARTERAS[117], opciones=cs.Opciones())
    r["resumen"]["avisos"] = ["Bases internas no disponibles"]
    archivos = ce.bases(r)
    (nombre, contenido), = archivos.items()
    base = pd.read_excel(io.BytesIO(contenido), dtype=str)
    assert list(base.columns) == ["Correo", "Nombre", "Dato1", "Dato2", "Dato3", "Dato4", "Dato5", "Dato6"]
    assert base.iloc[0].to_dict()["Dato5"] == "1,500.00" and base.iloc[0].to_dict()["Dato6"] == "960.00"
    assert base.iloc[0].Dato2 == "OPTIMO+CAPITAL" and base.iloc[0].Dato1 == "10001351"
    z = zipfile.ZipFile(io.BytesIO(ce.zip_envio(r)))
    control = [n for n in z.namelist() if n.startswith("CONTROL_")][0]
    hojas = pd.ExcelFile(io.BytesIO(z.read(control))).sheet_names
    assert hojas[:3] == ["RESUMEN", "QUITADOS", "REVISAR"] and "IMPORTE_CON_CAPITAL" in hojas


def test_archivos_mibanco_cliente_y_operacion():
    df = pd.DataFrame({"NRO_DOC": ["620", "620"], "COD_PRE": [1.0, 2.0], "NOM_CLI": ["A", "A"],
                       "IMP_TOT_DEU": [100, 50], "SAL_PRE": [90, 40], "CORREO": ["a@x.com", "a@x.com"]})
    r = cs.armar(cs.cuentas_mibanco(df), {}, _otras(), {}, (set(), set()), cs.Opciones(), revisar_moneda=True)
    r.update(cartera=cs.CARTERAS[112], opciones=cs.Opciones())
    r["resumen"]["avisos"] = []
    archivos = ce.bases(r)
    cliente = pd.read_excel(io.BytesIO(next(v for k, v in archivos.items() if k.endswith("_CLIENTE.xlsx"))), dtype=str)
    operacion = pd.read_excel(io.BytesIO(next(v for k, v in archivos.items() if k.endswith("_OPERACION.xlsx"))), dtype=str)
    assert cliente.to_dict("records") == [{"DOCUMENTO": "00000620", "EMAIL": "a@x.com", "NOMBRE": "A",
                                           "DEUDA_TOTAL": "150", "CAPITAL": "130"}]
    assert list(operacion.OPERACION) == ["1", "2"] and list(operacion.CAPITAL) == ["90", "40"]

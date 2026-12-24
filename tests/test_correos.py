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
    ("Envio_Exitoso", "Marcado_como_SPAM", cs.SPAM),       # formato de la descarga histórica
    ("Envio_Fallido", "Mailbox_Notfound", cs.PERMANENTE),
    ("Invalido", None, cs.INVALIDO),
    ("Envio_Exitoso", None, cs.EXITO),
])
def test_categoria_de_cada_causa(estado, causa, categoria):
    assert cs.categoria(estado, causa) == categoria


def test_categorias_por_columnas_igual_que_una_por_una():
    estado = pd.Series(["Envio_Exitoso", "Envio_Fallido", "Invalido", "Envío fallido", "Envío exitoso", "Envio_Exitoso"])
    causa = pd.Series(["Abierto_por_Destinatario", "Soft_Bounce", None, "Causa_Nueva", "Esperando_Entrega", None])
    assert list(cs.categorias(estado, causa)) == [cs.categoria(e, c) for e, c in zip(estado, causa)]


HISTORICO = (
    "Id;Nombre_Cliente;Nombre_base;Fecha_Hora(America/Lima);Fecha_Hora_Resultado(America/Lima);Mail_Remitente;"
    "Mail_Destino;Resultado;Detalle_Causa;Nombre_Contacto;Apellido_Contacto;Url;Dato_1;Dato_2;Dato_3;Dato4\r\n"
    "1431504984;BIZNESCOB;2810 MAIL SIP;2/11/2026 10:03:03;2/11/2026 10:03:03;supervisor.sip@biznescob.pe;"
    "Ceili@Gmail.com;Envio_Exitoso;Abierto_por_Destinatario;CEILI;;;40026635;4040719008117664;1278.44;\r\n"
    "1456120699;BIZNESCOB;117 2311_0909_MAIL;23/11/2026 9:10:00;23/11/2026 9:10:00;supervisor.interbank@biznescob.pe;"
    "davila@gmail.com;Envio_Exitoso;Marcado_como_SPAM;ELVIA;;;16678827;;;\r\n"
    "1435374441;BIZNESCOB;0411 MAIL IBK;4/11/2026 11:40:46;4/11/2026 11:40:46;supervisor.interbank@biznescob.pe;"
    "noria@movistar.pe;Invalido;;;;;;;;\r\n"
    "1500000001;BIZNESCOB;X;5/12/2026 8:00:00;5/12/2026 8:00:00;nuevo@biznescob.pe;z@x.com;Envio_Fallido;Mailbox_Full;;;;;;;\r\n"
)


def _zip_historico():
    salida = io.BytesIO()
    lineas = HISTORICO.split("\r\n")
    with zipfile.ZipFile(salida, "w") as z:
        z.writestr("2795-1-EMAIL_Full.csv", HISTORICO.encode("utf-8"))
        z.writestr("2795-1-EMAIL_0.csv", "\r\n".join(lineas[:3]).encode("utf-8"))   # partes: se ignoran
        z.writestr("2795-1-EMAIL_1.csv", "\r\n".join([lineas[0]] + lineas[3:]).encode("utf-8"))
    return salida.getvalue()


def test_descarga_historica_zip_usa_el_full_y_no_lee_los_datos():
    hojas = cs.leer_hojas(_zip_historico(), "2795-1-EMAIL.zip")
    assert list(hojas) == ["2795-1-EMAIL_Full.csv"]
    assert not any(c.upper().startswith("DATO") for c in hojas["2795-1-EMAIL_Full.csv"].columns)
    p = cs.preparar("DEVOLUCIONES", hojas)
    f = p["filas"].set_index("Email")
    assert len(f) == 4 and f.loc["ceili@gmail.com", "Categoria"] == cs.EXITO
    assert f.loc["davila@gmail.com", "Categoria"] == cs.SPAM and f.loc["noria@movistar.pe", "Categoria"] == cs.INVALIDO
    assert f.loc["davila@gmail.com", "IdTeleprom"] == 1456120699 and f.loc["davila@gmail.com", "Base"] == "117 2311_0909_MAIL"
    assert f.loc["ceili@gmail.com", "FechaHora"].day == 2 and f.loc["ceili@gmail.com", "FechaHora"].month == 11
    assert f.loc["ceili@gmail.com", "Remitente"] == "supervisor.sip@biznescob.pe"
    assert p["resumen"]["por_remitente"]["supervisor.interbank@biznescob.pe"] == 2
    assert (p["resumen"]["desde"], p["resumen"]["hasta"]) == ("2026-11-02", "2026-12-05")


def test_banco_por_remitente():
    filas = cs.preparar("DEVOLUCIONES", cs.leer_hojas(_zip_historico(), "h.zip"))["filas"]
    mapa = {"supervisor.sip@biznescob.pe": 4, "supervisor.interbank@biznescob.pe": 3}
    entidad, desconocidos = cs.entidades_por_remitente(filas, mapa, None)
    assert desconocidos == ["nuevo@biznescob.pe"] and entidad.isna().sum() == 1
    entidad, _ = cs.entidades_por_remitente(filas, mapa, 3)          # con banco elegido: completa el desconocido
    assert list(entidad) == [4, 3, 3, 3]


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
    # Las columnas Dato no se leen: cada envío las usa para otra cosa (Hardy, 14/12/2026)
    assert f.loc["x@gmail.com", "Categoria"] == cs.TEMPORAL and pd.isna(f.loc["x@gmail.com", "Documento"])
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
    assert "otro@x.com" not in motivos and r["resumen"]["correos_otras_carteras"] == 1   # cliente de otra cartera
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
    contenido = next(v for k, v in archivos.items() if k.endswith("_CLIENTE.xlsx"))
    op = pd.read_excel(io.BytesIO(next(v for k, v in archivos.items() if k.endswith("_OPERACION.xlsx"))), dtype=str)
    op = op[op.Correo == "j@x.com"].set_index("Dato4")                       # una fila por cuenta, con sus montos
    assert op.loc["0001", ["Dato2", "Dato5", "Dato6"]].tolist() == ["OPTIMO", "1,000.00", "560.00"]
    assert op.loc["0002", ["Dato2", "Dato5", "Dato6"]].tolist() == ["CAPITAL", "500.00", "400.00"]
    base = pd.read_excel(io.BytesIO(contenido), dtype=str)
    assert list(base.columns) == ["Correo", "Nombre", "Dato1", "Dato2", "Dato3", "Dato4", "Dato5", "Dato6"]
    assert base.iloc[0].to_dict()["Dato5"] == "1,500.00" and base.iloc[0].to_dict()["Dato6"] == "960.00"
    assert base.iloc[0].Dato2 == "OPTIMO+CAPITAL" and base.iloc[0].Dato1 == "10001351"
    todos = ce.archivos(r)
    assert set(todos) == {"base", "operacion", "control"} and todos["control"][0].startswith("CONTROL_CORREOS_")
    hojas = pd.ExcelFile(io.BytesIO(todos["control"][1])).sheet_names
    assert hojas[:3] == ["RESUMEN", "QUITADOS", "REVISAR"]
    assert {"IMPORTE_CON_CAPITAL", "INVALIDOS", "CORREGIDOS"} <= set(hojas)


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
    assert set(ce.archivos(r)) == {"base", "operacion", "control"}


class _Res:
    def __init__(self, filas=(), escalar=None, rowcount=0):
        self._f, self._e, self.rowcount = list(filas), escalar, rowcount

    def fetchall(self):
        return self._f

    def first(self):
        return self._f[0] if self._f else None

    def scalar(self):
        return self._e


class _Conn:
    def __init__(self):
        self.sql, self.lotes = [], []

    def execute(self, sql, params=None):
        q = " ".join(str(sql).split())
        self.sql.append(q)
        if "FROM ControlCobranza.bl.Entidad" in q:
            return _Res([(1,)])
        if "FROM correo.Remitente" in q:
            return _Res([("supervisor.sip@biznescob.pe", 4), ("supervisor.interbank@biznescob.pe", 3)])
        if q.startswith("INSERT INTO correo.Carga"):
            return _Res(escalar=7)
        if q.startswith("INSERT INTO #dev"):
            self.lotes.append(params)
        if q.startswith("INSERT INTO correo.Devolucion"):
            return _Res(rowcount=3)
        return _Res()


def test_guardar_historico_por_remitente_y_sin_repetir_ids():
    conn = _Conn()
    with pytest.raises(cs.CorreosInvalido, match="nuevo@biznescob.pe"):      # remitente sin banco y sin banco elegido
        cs.guardar(conn, "DEVOLUCIONES", None, "h.zip", _zip_historico(), "40000000")
    conn = _Conn()
    r = cs.guardar(conn, "DEVOLUCIONES", 3, "h.zip", _zip_historico(), "40000000")
    assert r["id_carga"] == 7 and r["filas_guardadas"] == 3 and r["filas_ya_cargadas"] == 1
    assert r["remitentes_sin_banco"] == ["nuevo@biznescob.pe"]
    filas = conn.lotes[0]
    assert {f["Email"]: f["IdEntidad"] for f in filas} == {"ceili@gmail.com": 4, "davila@gmail.com": 3,
                                                           "noria@movistar.pe": 3, "z@x.com": 3}
    assert all(isinstance(f["IdTeleprom"], int) for f in filas)
    assert "NOT EXISTS" in next(q for q in conn.sql if q.startswith("INSERT INTO correo.Devolucion"))


def test_guardar_correos_de_search_para_todos_los_bancos():
    conn = _Conn()
    filas = pd.DataFrame({"Documento": ["1234567", "1234567", "48715048", ""], "Email": ["A@x.com", "a@x.com", "no-es", "b@x.com"]})
    n = cs.guardar_correos(conn, filas, "search", "Busqueda_1.xlsx", "40000000")
    assert n == 1
    carga = next(q for q in conn.sql if q.startswith("INSERT INTO correo.Carga"))
    assert "'CORREOS'" in carga
    assert cs.guardar_correos(conn, filas.iloc[0:0], "SEARCH", "x", "u") == 0


def test_correccion_reemplaza_al_original_y_lista_de_invalidos():
    cuentas = cs.cuentas_interbank(_ibk().iloc[:2])
    otras = _otras(("10001351", "juanperez@gmial.com", "SEARCH"), ("10001351", "malo@x", "SEARCH"),
                   ("10001351", "rebote@x.com", "SEARCH"))
    supresion = {"juanperez@gmial.com": "INVALIDO", "rebote@x.com": "INVALIDO"}
    r = cs.armar(cuentas, {}, otras, supresion, (set(), set()), cs.Opciones())
    inv = r["invalidos"].set_index("EMAIL")
    assert inv.loc["juanperez@gmial.com", "SUGERENCIA"] == "juanperez@gmail.com"
    assert set(inv.index) == {"juanperez@gmial.com", "malo@x", "rebote@x.com"}
    # Corregido: el correcto entra, con su original anotado; ya no aparece como inválido
    r = cs.armar(cuentas, {}, otras, supresion, (set(), set()), cs.Opciones(),
                 correcciones={"juanperez@gmial.com": "juanperez@gmail.com", "rebote@x.com": "j@x.com"})
    base = r["base"].set_index("EMAIL")
    assert base.loc["juanperez@gmail.com", "CORREGIDO_DE"] == "juanperez@gmial.com"
    assert base.loc["j@x.com", "CORREGIDO_DE"] == "rebote@x.com" and "ASIGNACION" in base.loc["j@x.com", "FUENTE"]
    assert set(r["invalidos"].EMAIL) == {"malo@x"} and r["resumen"]["corregidos"] == 2


def test_descartados_no_vuelven_a_invalidos_y_mal_escritos_en_base():
    cuentas = cs.cuentas_interbank(_ibk().iloc[:2])
    otras = _otras(("10001351", "..@hotmail.com", "SEARCH"), ("10001351", "pepe@gmail.comp", "SEARCH"))
    r = cs.armar(cuentas, {}, otras, {"..@hotmail.com": "INVALIDO"}, (set(), set()), cs.Opciones())
    inv = r["invalidos"].set_index("EMAIL")
    assert set(inv.index) == {"..@hotmail.com", "pepe@gmail.comp"}
    assert inv.loc["pepe@gmail.comp", "MOTIVO"].startswith("EN LA BASE") and inv.loc["pepe@gmail.comp", "SUGERENCIA"] == "pepe@gmail.com"
    r = cs.armar(cuentas, {}, otras, {"..@hotmail.com": "INVALIDO"}, (set(), set()), cs.Opciones(),
                 descartados={"..@hotmail.com"})
    assert "..@hotmail.com" not in set(r["invalidos"].EMAIL)
    assert r["quitados"].set_index("EMAIL").loc["..@hotmail.com", "MOTIVO"].startswith("DESCARTADO")


def test_sugerencias():
    assert cs.sugerencia("olgaccahuanacutipá@gmail.cm") == "olgaccahuanacutipa@gmail.com"
    assert cs.sugerencia("espinozapablo009@gmail.comp") == "espinozapablo009@gmail.com"
    assert cs.sugerencia("..@hotmail.com") == "" and cs.sugerencia("azarate@prolimpsac.com") == ""


# ---------------------------------------------------------------- fase 2 (24/12/2026): relleno, SIP y propias
@pytest.mark.parametrize("email", ["-@iclaro.com.pe", "0@iclaro.com.pe", "a@gmail.com", "a@hotmail.com", "aaa@gmail.com",
    "aaaaaaaaaa@hotmail.com", "01@hotmail.com", "00090145@sincorreo.com", "not@ny.com", "notengo@gmail.com",
    "notengofgt@gmail.com", "notenien@gmail.com", "notien@gmsil.com", "notiene@claro.com", "no_tiene@gmail.com", "ana@gmail.com"])
def test_correos_de_relleno(email):
    assert cs.relleno(email)


@pytest.mark.parametrize("email", ["ana@hotmail.com", "noticias@gmail.com", "noelia@hotmail.com", "norma.t@gmail.com",
    "notario@estudio.pe", "aajyrf@gmail.com", "nora@empresa.pe", "45678912@gmail.com", "jc@empresa.pe", "j@empresa.pe", "nathaly@yahoo.com"])
def test_correos_reales_no_son_relleno(email):
    assert cs.relleno(email) is None


def test_relleno_sale_no_va_a_invalidos_y_se_puede_validar():
    cuentas = cs.cuentas_interbank(_ibk().iloc[:2])
    otras = _otras(("10001351", "notien@gmsil.com", "SEARCH"), ("10001351", "ana@gmail.com", "SEARCH"))
    r = cs.armar(cuentas, {}, otras, {}, (set(), set()), cs.Opciones())
    assert r["resumen"]["quitados_por_motivo"] == {"CORREO DE RELLENO": 2} and r["invalidos"].empty
    r = cs.armar(cuentas, {}, otras, {}, (set(), set()), cs.Opciones(), validos={"ana@gmail.com"})
    assert "ana@gmail.com" in set(r["base"].EMAIL)


def _sip():
    return pd.DataFrame({"DNI": ["1234567", "1234567", "20000002", "30000003", "30000003"],
        "NUM_CUENTA_ORI": ["A1", "A2", "B1", "C1", "C1"], "NOMBRE_COMPLETO": ["ANA  LUNA"] * 2 + ["B", "C", "C"],
        "SLD_TOTAL_ASIG": [1000.0, 500.0, 300.0, 100.0, 120.0], "SLD_CAPITAL_ASIG": [800.0, 400.0, 200.0, 90.0, 95.0],
        "LTD_PLUS": [None, 0.0, None, None, None], "LTD_ESPECIAL_FERIA": ["350.50", None, "", None, None],
        "LTD": [400.0, 200.0, None, 50.0, 50.0], "TIPO_CARTERA": ["X"] * 5, "DIRECCION_CORRESPONDENCIA": ["d"] * 5,
        "EMAIL": ["Luna@x.com", "luna@x.com", "b@x.com".replace("b@", "beto@"), "carla@x.com", "carla@x.com"]})


def test_sip_campania_y_cuenta_repetida():
    c = cs.cuentas_sip(_sip())
    assert list(c.IMPORTE[:3]) == [350.5, 200, 200] and list(c.IMPORTE_FUENTE[:3]) == ["LTD_ESPECIAL_FERIA", "LTD", "CAPITAL"]
    r = cs.armar(c, {}, _otras(), {}, (set(), set()), cs.Opciones())
    luna = r["base"].set_index("EMAIL").loc["luna@x.com"]
    assert (luna.DOCUMENTO, luna.DEUDA_TOTAL, luna.CAPITAL, luna.IMPORTE) == ("01234567", 1500, 1200, 550.5)
    assert dict(zip(r["quitados"].EMAIL, r["quitados"].MOTIVO)) == {
        "carla@x.com": "REVISAR CUENTA: cuenta repetida con montos distintos"}
    # Fila idéntica repetida: cuenta una sola vez
    doble = pd.concat([_sip().iloc[:1]] * 2, ignore_index=True)
    assert len(cs.cuentas_sip(doble)) == 1


def test_propia_interbank_dolares_salen_a_revisar():
    df = pd.DataFrame({"NRO_DOCUMENTO": ["1", "2", "3"], "CJ": ["10", "20", "30"], "CAPITAL": [100, 100, 100],
        "CAPITAL_MN": [100, 375, 100], "INTERES_REGULAR": [10, 1, None], "INTERES_COMPENSATORIO": [5, 1, 0],
        "IMPORTE_CANCELACION": [40, 40, 0], "PRIMER_NOMBRE": ["ANA", "BETO", "CARLA"], "SEGUNDO_NOMBRE": [None] * 3,
        "APELLIDO_PATERNO": ["SOL"] * 3, "APELLIDO_MATERNO": ["PAZ"] * 3, "MONEDA": ["PEN", "USD", "PEN"]})
    c = cs.cuentas_ibk_propia(df)
    assert list(c.DEUDA_TOTAL) == [115, 102, 100] and c.NOMBRE[0] == "ANA SOL PAZ"
    r = cs.armar(c, {}, _otras(("1", "anasol@x.com", "SEARCH"), ("2", "beto@x.com", "SEARCH"), ("3", "carla@x.com", "SEARCH")),
                 {}, (set(), set()), cs.Opciones())
    base = r["base"].set_index("EMAIL")
    assert list(base.index) == ["anasol@x.com", "carla@x.com"]
    assert base.loc["carla@x.com", "IMPORTE"] == 100 and base.loc["carla@x.com", "MARCA"] == "CAPITAL"
    assert list(r["moneda"].DOCUMENTO) == ["00000002"]


def test_propia_sip_mitad_del_capital_archivos_y_compartidos():
    df = pd.DataFrame({"DOCUMENTO": ["1", "2", "3"], "NUM_CUENTA_ORIGEN": [4040719008117664.0, 2.0, 3.0],
        "TITULAR": ["A", "B", "C"], "DEUDA_TOTAL": [300.0, 20.0, 30.0], "CAPITAL": [100.25, 10.0, 10.0], "MONEDA": ["SOLES"] * 3})
    c = cs.cuentas_sip_propia(df)
    assert c.IMPORTE[0] == 50.13 and c.OPERACION[0] == "4040719008117664"
    r = cs.armar(c, {}, _otras(*((k, "familia@x.com", "SEARCH") for k in "123")), {}, (set(), set()), cs.Opciones())
    assert r["resumen"]["compartidos"] == 1 and len(r["base"]) == 3
    r.update(cartera=cs.CARTERAS[148], opciones=cs.Opciones())
    r["resumen"]["avisos"] = []
    a = ce.archivos(r)
    assert set(a) == {"base", "operacion", "control"}
    base = pd.read_excel(io.BytesIO(a["base"][1]), dtype=str)
    assert list(base.columns) == ["DOCUMENTO", "EMAIL", "NOMBRE", "DEUDA_TOTAL", "CAPITAL", "IMPORTE_CANCELACION",
                                  "ORIGEN_IMPORTE", "FUENTE"] and base.ORIGEN_IMPORTE[0] == "50% CAPITAL"
    op = pd.read_excel(io.BytesIO(a["operacion"][1]), dtype=str)
    assert op.OPERACION[0] == "4040719008117664" and op.IMPORTE_CANCELACION[0] == "50.13"
    assert {"REVISAR_CUENTAS", "COMPARTIDOS"} <= set(pd.ExcelFile(io.BytesIO(a["control"][1])).sheet_names)


def test_carteras_disponibles():
    assert set(cs.CARTERAS) == {112, 117, 124, 126, 128, 132, 133, 137, 144, 148}


# ---------------------------------------------------------------- Compartamos (24/12/2026)
def _sac():
    return cs.preparar_sac(pd.DataFrame({
        "OPERACION": ["00000000000000000101", "00000000000000000102", "00000000000000000102", "00000000000000000301"],
        "CAPITAL": [900.0, 50.0, 7.0, 10.0], "DEUDA": [1000.0, 60.0, 8.0, 500.0],
        "SEGMENTO": [None, "X", "INCENTIVO DOBLE", None], "FECHA": pd.to_datetime(["2026-12-23"] * 4)}))


def test_compartamos_vigente_montos_del_sac():
    df = pd.DataFrame({"NumDoc": ["1", "1", "2", "3"], "Operacion": ["101", "102", "201", "301"],
                       "Nomcliente": ["ANA", "ANA", "BETO", "CARLA"], "Saldo Total x Cliente": [9999.0] * 4})
    c = cs.CARTERAS[126].normalizar(df, _sac())
    otras = _otras(("1", "anasol@x.com", "SEARCH"), ("2", "beto@x.com", "SEARCH"), ("3", "carla@x.com", "SEARCH"))
    r = cs.armar(c, {"3": {"CONDICION": "PAGO DICIEMBRE"}}, otras, {}, (set(), set()), cs.Opciones(), quitar_pago=True)
    f = r["base"].iloc[0]
    assert len(r["base"]) == 1 and (f.DEUDA_TOTAL, f.CAPITAL, f.IMPORTE, f.MARCA) == (1060, 950, 950, "SALDO CAPITAL")
    assert list(r["operaciones"].DEUDA_TOTAL) == [1000, 60]
    assert dict(zip(r["quitados"].EMAIL, r["quitados"].MOTIVO)) == {
        "beto@x.com": "NO ESTÁ EN EL SAC", "carla@x.com": "CONDICIÓN PAGO DICIEMBRE"}
    with pytest.raises(cs.CorreosInvalido, match="SAC"):
        cs.CARTERAS[126].normalizar(df, _sac().iloc[0:0])


def test_compartamos_ccm_y_grupal_columnas():
    ccm = pd.DataFrame({"DNI": ["1"], "Operacion": ["101"], "Nombre Cliente": ["ANA  LUZ"]})
    gru = pd.DataFrame({"NumDocumento": ["1"], "Operacion": ["101"], "NomCliente": ["ANA"]})
    assert cs.CARTERAS[128].normalizar(ccm, _sac()).NOMBRE[0] == "ANA LUZ"
    assert cs.CARTERAS[133].normalizar(gru, _sac()).DEUDA_TOTAL[0] == 1000


def test_compartamos_castigo_campania_y_deuda_vacia():
    df = pd.DataFrame({"NumDoc": ["1", "2", "2"], "Operacion": [101.0, 102.0, 999.0], "NomCliente": ["A", "B", "B"],
                       "SdoCap": [1000.0, 100.0, 200.0], "SdoCapSoles": [1000.0, 100.0, 200.0], "Porcent_Camp": [0.7, None, 0.5]})
    c = cs.CARTERAS[124].normalizar(df, _sac())
    assert list(c.IMPORTE) == [300, 100, 100] and list(c.IMPORTE_FUENTE) == ["CAMPAÑA", "CAPITAL", "CAMPAÑA"]
    r = cs.armar(c, {}, _otras(("1", "anasol@x.com", "S"), ("2", "beto@x.com", "S")), {}, (set(), set()), cs.Opciones())
    base = r["base"].set_index("EMAIL")
    assert base.loc["anasol@x.com", "DEUDA_TOTAL"] == 1000 and pd.isna(base.loc["beto@x.com", "DEUDA_TOTAL"])
    r.update(cartera=cs.CARTERAS[124], opciones=cs.Opciones())
    r["resumen"]["avisos"] = ["SAC del 23/12/2026."]
    assert set(ce.archivos(r)) == {"base", "operacion", "control"}


def test_aviso_sac_desactualizado():
    from datetime import date
    f = pd.Timestamp("2026-12-19")                                            # sábado
    assert "desactualizado" not in cs.aviso_sac(f, True, date(2026, 12, 21))   # lunes
    assert "desactualizado" in cs.aviso_sac(f, True, date(2026, 12, 23))
    assert "desactualizado" not in cs.aviso_sac(f, False, date(2026, 12, 23)) and "vacía" in cs.aviso_sac(pd.NaT, False)


def test_generar_compartamos_lee_asignacion_y_sac(monkeypatch):
    class R(_Res):
        def __init__(self, df): self.df = df
        def fetchall(self): return [tuple(x) for x in self.df.itertuples(index=False)]
        def keys(self): return list(self.df.columns)
    class C(_Conn):
        def execute(self, sql, params=None):
            q = " ".join(str(sql).split())
            if "EntidadCartera" in q or "COL_LENGTH" in q or "OBJECT_ID" in q:
                return _Res(escalar=1)
            if "SAC_CAR_BIZNESCOB" in q:
                return R(pd.DataFrame({"OPERACION": ["00101"], "CAPITAL": [900.0], "DEUDA": [1000.0], "SEGMENTO": [None],
                                       "FECHA": [pd.Timestamp("2026-12-23")]}))
            if "compartamos_individual" in q:
                return R(pd.DataFrame({"NumDoc": ["1"], "Operacion": ["101"], "Nomcliente": ["ANA"]}))
            return _Res()
    monkeypatch.setattr(cs, "leer_estado", lambda *a: {})
    monkeypatch.setattr(cs, "leer_correos_archivos", lambda *a: _otras(("1", "anasol@x.com", "SEARCH")))
    r = cs.generar(C(), 126, cs.Opciones(usar_bases_internas=False))
    assert list(r["base"].DEUDA_TOTAL) == [1000] and r["resumen"]["avisos"][0].startswith("SAC del 23/12/2026")
    assert len(ce.archivos(r)) == 3

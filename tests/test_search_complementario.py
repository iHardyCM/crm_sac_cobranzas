"""Pruebas de app/services/search_complementario.py con un Search inventado (sin datos de clientes).

Cubre las reglas reconstruidas del exe y las de VW_FONOS_VALIDOS (diseño del 04/12/2026).
"""

from io import BytesIO

import pandas as pd
import pytest

from app.services import search_complementario as sc


def _libro(hojas):
    buf = BytesIO()
    with pd.ExcelWriter(buf, engine="openpyxl") as w:
        for nombre, filas in hojas.items():
            pd.DataFrame(filas).to_excel(w, sheet_name=nombre, index=False)
    return buf.getvalue()


SBS_COLS = ["COD_SBS", "FECHA_REPORTE_SBS", "DOCUMENTO", "RUC", "CANTIDAD_EMPRESAS", "CALIFICACION_NORMAL",
            "CALIFICACION_CPP", "CALIFICACION_DEFICIENTE", "CALIFICACION_DUDOSO", "CALIFICACION_PERDIDAD"]


def _search():
    persona = [
        {"DOCUMENTO": 11111111, "PATERNO": "PEREZ", "MATERNO": "SOTO", "NOMBRES": "ANA", "NACIMIENTO": "1990-01-02",
         "DIRECCION": "LIMA-LIMA-ATE", "SEXO": 2, "ESTADO CIVIL": "SOLTERO", "PADRE": "LUIS", "MADRE": "ROSA",
         "FALLECIMIENTO": None},
        # DNI con cero adelante que Excel guardó como número
        {"DOCUMENTO": 2222222, "PATERNO": "QUISPE", "MATERNO": "ROJAS", "NOMBRES": "JOSE", "NACIMIENTO": "1980-05-06",
         "DIRECCION": "PIURA-PIURA-PIURA", "SEXO": "M", "ESTADO CIVIL": "CASADO", "PADRE": None, "MADRE": None,
         "FALLECIMIENTO": "01/02/2021"},
    ]
    telefonos = [
        # mismo número en dos meses: gana el más reciente
        {"DOCUMENTO": 11111111, "TELEFONO": 912345678, "TIPO TELEFONO": "CELULAR", "ORGIGEN DATA": "CLARO MAYO 2025"},
        {"DOCUMENTO": 11111111, "TELEFONO": 912345678, "TIPO TELEFONO": "CELULAR", "ORGIGEN DATA": "ENTEL NOVIEMBRE 2026"},
        # antiguo
        {"DOCUMENTO": 11111111, "TELEFONO": 923456781, "TIPO TELEFONO": "CELULAR", "ORGIGEN DATA": "SEPTIEMBRE MOVISTAR 2020"},
        # con prefijo 51 → últimos 9 dígitos
        {"DOCUMENTO": 11111111, "TELEFONO": 51934567812, "TIPO TELEFONO": "CELULAR", "ORGIGEN DATA": "BITEL ENERO 2026"},
        # fijo, relleno y corto
        {"DOCUMENTO": 11111111, "TELEFONO": 5114567890, "TIPO TELEFONO": "TELEFONO", "ORGIGEN DATA": "FIJOS ENERO 2018"},
        {"DOCUMENTO": 11111111, "TELEFONO": 999999999, "TIPO TELEFONO": "CELULAR", "ORGIGEN DATA": "CLARO MAYO 2025"},
        {"DOCUMENTO": 11111111, "TELEFONO": 98765, "TIPO TELEFONO": "CELULAR", "ORGIGEN DATA": "CLARO MAYO 2025"},
        # sin fecha del dato
        {"DOCUMENTO": 2222222, "TELEFONO": 945678123, "TIPO TELEFONO": "CELULAR", "ORGIGEN DATA": "ESSALUD"},
        # ficticio: escalera y compartido por 3 DNI
        {"DOCUMENTO": 11111111, "TELEFONO": 987654321, "TIPO TELEFONO": "CELULAR", "ORGIGEN DATA": "CLARO MAYO 2025"},
        {"DOCUMENTO": 2222222, "TELEFONO": 987654321, "TIPO TELEFONO": "CELULAR", "ORGIGEN DATA": "CLARO MAYO 2025"},
        {"DOCUMENTO": 33333333, "TELEFONO": 987654321, "TIPO TELEFONO": "CELULAR", "ORGIGEN DATA": "CLARO MAYO 2025"},
        {"DOCUMENTO": 2222222, "TELEFONO": 956781234, "TIPO TELEFONO": "CELULAR", "ORGIGEN DATA": "MINSA MARZO 2024"},
    ]
    direcciones = [
        {"DOCUMENTO": 11111111, "DIRECCION": "JR A 1", "DEPARTAMENTO": "LIMA", "PROVINCIA": "LIMA", "DISTRITO": "ATE",
         "DATA PROCEDENCIA": "RENIEC 2022"},
        {"DOCUMENTO": 11111111, "DIRECCION": "MZ B LT 2", "DEPARTAMENTO": "TUMBES", "PROVINCIA": "TUMBES",
         "DISTRITO": "TUMBES", "DATA PROCEDENCIA": "RENIEC 2025"},
        {"DOCUMENTO": 11111111, "DIRECCION": "CAL A 1 MZ C", "DEPARTAMENTO": "LIMA", "PROVINCIA": "LIMA",
         "DISTRITO": "ATE", "DATA PROCEDENCIA": "MOVISTAR NOVIEMBRE 2017"},
        {"DOCUMENTO": 2222222, "DIRECCION": "AV REAL", "DEPARTAMENTO": "PIURA", "PROVINCIA": "FERREÃ‘AFE",
         "DISTRITO": "X", "DATA PROCEDENCIA": "RENIEC_2018"},
        {"DOCUMENTO": 2222222, "DIRECCION": "AV REAL 2", "DEPARTAMENTO": "PIURA", "PROVINCIA": "PIURA",
         "DISTRITO": "Y", "DATA PROCEDENCIA": "RENIEC 2025"},
    ]
    essalud = [  # viene ordenada por período descendente, como Search
        {"DOCUMENTO": 11111111, "FECHA": 202607, "RUC": 20100000001, "NOMBRE EMPRESA": "PRIMERA SAC", "SUELDO": 1000, "SITUACION": "A"},
        {"DOCUMENTO": 11111111, "FECHA": 202607, "RUC": 20100000002, "NOMBRE EMPRESA": None, "SUELDO": 3000, "SITUACION": "A"},
        {"DOCUMENTO": 11111111, "FECHA": 202606, "RUC": 20100000001, "NOMBRE EMPRESA": "PRIMERA SAC", "SUELDO": 1000, "SITUACION": "A"},
        {"DOCUMENTO": 2222222, "FECHA": 201909, "RUC": 20100000003, "NOMBRE EMPRESA": "VIEJA SA", "SUELDO": 900, "SITUACION": "C"},
    ]
    autos = [
        {"DOCUMENTO 1": 2222222, "NOMBRE COMPLETO 1": "QUISPE", "DOCUMENTO 2": None, "NOMBRE COMPLETO 2": "  ",
         "CLASE": "AUTOMOVIL", "COMPRA": " 2015", "FABRICACION": " 1967", "MARCA": "FORD", "PLACA": "AAA111",
         "# TRANSFERENCIA": " 4", "TIPO PROPIEDAD": None},
        {"DOCUMENTO 1": 2222222, "NOMBRE COMPLETO 1": "QUISPE", "DOCUMENTO 2": 44444444, "NOMBRE COMPLETO 2": "OTRO",
         "CLASE": "MOTO", "COMPRA": " 1981", "FABRICACION": " 1981", "MARCA": "HONDA", "PLACA": "BBB222",
         "# TRANSFERENCIA": " 1", "TIPO PROPIEDAD": None},
    ]
    sbs = [dict(zip(SBS_COLS, ["01", 202609, 11111111, None, 3, 0, 0, 19.37, 80.63, 0]))]
    sunarp = [dict(zip(SBS_COLS, ["DNI", "02222222", None, "QUISPE ROJAS JOSE", "P0001", "ZONA REGISTRAL I", "PIURA", None, None, None]))]
    return _libro({
        "BUSQUEDA PERSONAL": persona, "Telefonos": telefonos,
        "FAMILIA": [{"DOCUMENTO": 11111111, "PATERNO": "PEREZ", "MATERNO": "SOTO", "NOMBRE": "ANA",
                     "DOCUMENTO FAM.": 11111112, "PATERNO FAM.": "PEREZ", "MATERNO FAM.": "SOTO",
                     "NOMBRES FAM.": "LUIS", "NACIMIENTO FAM.": "01/01/1992", "TIPO FAM.": " H"}],
        "DIRECCIONES": direcciones, "ESSALUD": essalud, "AUTOS": autos, "SUNARP": sunarp,
        "CORREOS": [{"DOCUMENTO": 11111111, "CORREO": "a@b.com"}, {"DOCUMENTO": 11111111, "CORREO": "c@d.com"}],
        "SUNAT": [{"RUC": 10111111111, "RAZON SOCIAL": "PEREZ SOTO ANA", "DOCUMENTO 2": 11111111, "ESTADO": "ACTIVO",
                   "CONDICION": "HABIDO"}],
        "SBS": sbs,
    })


@pytest.fixture(scope="module")
def lectura():
    return sc.leer_search(_search(), "prueba.xlsx")


def test_lectura_normaliza_dni_y_sunarp(lectura):
    p = lectura.tabla("persona")
    assert list(p["dni"]) == ["11111111", "02222222"]
    assert list(p["sexo"]) == ["F", "M"]
    assert list(p["fallecido"]) == [False, True]
    prop = lectura.tabla("propiedad")
    assert prop.loc[0, "dni"] == "02222222" and prop.loc[0, "partida"] == "P0001"
    assert any("SBS DETALLE" in a for a in lectura.avisos)   # hoja faltante avisada, no rompe


def test_lectura_rechaza_archivo_sin_persona():
    with pytest.raises(sc.SearchInvalido):
        sc.leer_search(_libro({"Telefonos": [{"DOCUMENTO": 1, "TELEFONO": 912345678}]}))


def test_resumen_compatible_reglas_exe(lectura):
    r = sc.resumen_compatible(lectura).set_index("DOCUMENTO")
    assert list(r.columns) == sc.COLUMNAS_COMPATIBLES[1:]
    a = r.loc["11111111"]
    # empleo: último período y, dentro de él, el primero de la hoja (no el de mayor sueldo)
    assert (a["anio_mes_cobro"], a["ruc_trabajo"], a["ruc_sueldo"]) == ("202607", "20100000001", 1000)
    # dirección: la fuente de operador va antes que RENIEC
    assert (a["data_procedencia"], a["departamento"]) == ("MOVISTAR NOVIEMBRE 2017", "LIMA")
    assert a["calificacion_dudoso"] == pytest.approx(80.63)
    b = r.loc["02222222"]
    assert b["data_procedencia"] == "RENIEC 2025"           # sin operador: RENIEC más reciente
    assert b["vehiculo_placa"] == "BBB222"                 # fabricación más reciente
    assert (b["numero_vehiculos"], b["numero_copropiedad"]) == (2, 1)
    assert pd.isna(b["cantidad_empresas"])                 # sin SBS → vacío


def test_tildes_corregidas(lectura):
    d = lectura.tabla("direccion")
    assert "FERREÑAFE" in set(d["provincia"])


def test_resumen_ampliado(lectura):
    r = sc.resumen_ampliado(lectura).set_index("DOCUMENTO")
    a = r.loc["11111111"]
    assert a["ubicacion_departamento"] == "TUMBES"         # RENIEC más reciente, aparte de la dirección de visita
    assert (a["empleo_ruc"], a["empleo_sueldo"]) == ("20100000002", 3000)
    assert (a["empleadores_ultimo_mes"], a["sueldo_total_ultimo_mes"]) == (2, 4000)
    assert a["meses_desde_ultimo_aporte"] == 0
    assert (a["correos"], a["familiares"]) == (2, 1)
    assert a["ruc_propio"] == "10111111111"
    b = r.loc["02222222"]
    assert b["meses_desde_ultimo_aporte"] == 82           # 201909 contra 202607
    assert bool(b["fallecido"]) is True


def test_candidatos_regla_vista(lectura):
    c = sc.candidatos_telefono(lectura).set_index(["dni", "telefono"])
    assert c.loc[("11111111", "912345678"), "periodo"] == "202611"     # gana el más reciente
    assert c.loc[("11111111", "912345678"), "letra"] == "E"
    assert pd.isna(c.loc[("11111111", "934567812"), "motivo"])         # 51 + 9 dígitos
    assert c.loc[("11111111", "923456781"), "letra"] == "M"            # "SEPTIEMBRE MOVISTAR" no es S
    assert c.loc[("11111111", "114567890"), "motivo"] == "NO_ES_CELULAR"
    assert c.loc[("11111111", "999999999"), "motivo"] == "RELLENO"
    assert c.loc[("11111111", "98765"), "motivo"] == "MENOS_DE_9_DIGITOS"
    assert c.loc[("02222222", "945678123"), "motivo"] == "SIN_FECHA_DEL_DATO"
    assert c.loc[("02222222", "987654321"), "motivo"] == "FICTICIO"
    assert c.loc[("02222222", "956781234"), "letra"] == "M"            # MINSA queda en M, como hoy


def test_exportar_opciones_disjuntas(lectura):
    cand = sc.candidatos_telefono(lectura)
    todo = sc.exportar_telefonos(cand, "TODO", periodo_referencia="202612").filas
    rec = sc.exportar_telefonos(cand, "RECIENTES", 36, "202612").filas
    ant = sc.exportar_telefonos(cand, "ANTIGUOS", 36, "202612").filas
    assert list(rec.columns) == sc.COLUMNAS_CARGA
    assert len(rec) + len(ant) == len(todo)
    assert set(ant["ORIGEN"]) == {"M 202009"}
    assert "E 202611" in set(rec["ORIGEN"]) and "M 202403" in set(rec["ORIGEN"])
    rec24 = sc.exportar_telefonos(cand, "RECIENTES", 24, "202612").filas
    assert "M 202403" not in set(rec24["ORIGEN"])                       # 24 meses: desde 202501


def test_exportar_ya_cargados_y_ficticios(lectura):
    cand = sc.candidatos_telefono(lectura)
    ex = sc.exportar_telefonos(cand, "RECIENTES", 36, "202612", ya_cargados=[("11111111", "912345678")])
    assert ("11111111", 912345678) not in set(zip(ex.filas["IDCLIENTE"], ex.filas["TELEFONO"]))
    assert ex.resumen["descarte_ya_cargado"] == 1
    con = sc.exportar_telefonos(cand, "RECIENTES", 36, "202612", excluir_ficticios=False).filas
    assert 987654321 in set(con["TELEFONO"])


def test_exportar_valida_parametros(lectura):
    cand = sc.candidatos_telefono(lectura)
    with pytest.raises(ValueError):
        sc.exportar_telefonos(cand, "OTRA")
    with pytest.raises(ValueError):
        sc.exportar_telefonos(cand, "RECIENTES", 12, "202612")


def test_combinar_carga_respeta_orden():
    bi = pd.DataFrame({"IDCLIENTE": ["11111111"], "TELEFONO": ["912345678"], "ORIGEN": ["C 202306"],
                       "TIPOCONTACTO": ["BI CONTROL"], "PRIORIDAD": ["P"]})
    se = pd.DataFrame({"IDCLIENTE": ["11111111", "11111111"], "TELEFONO": ["912345678", "923456781"],
                       "ORIGEN": ["E 202611", "M 202009"], "TIPOCONTACTO": ["SEARCH", "SEARCH"], "PRIORIDAD": ["P", "P"]})
    comb = sc.combinar_carga(bi, se)
    assert list(comb["TIPOCONTACTO"]) == ["BI CONTROL", "SEARCH"]


def test_leer_formato_carga():
    contenido = sc.a_excel({"Hoja1": pd.DataFrame({"IDCLIENTE": [2222222], "TELEFONO": [912345678], "ORIGEN": ["M 202611"],
                                                    "TIPOCONTACTO": ["BI CONTROL"], "PRIORIDAD": ["P"]})})
    df = sc.leer_formato_carga(contenido)
    assert df.loc[0, "IDCLIENTE"] == "02222222"
    with pytest.raises(sc.SearchInvalido):
        sc.leer_formato_carga(sc.a_excel({"Hoja1": pd.DataFrame({"DNI": [1]})}))


def test_unir_lecturas_igual_que_un_archivo(lectura):
    contenido = _search()
    libro = pd.read_excel(BytesIO(contenido), sheet_name=None, dtype=object)
    clave = {"AUTOS": "DOCUMENTO 1", "SUNARP": "FECHA_REPORTE_SBS", "SUNAT": "DOCUMENTO 2"}

    def parte(dnis):
        hojas = {}
        for h, df in libro.items():
            col = df[clave.get(h, "DOCUMENTO")].map(lambda v: str(v).strip().zfill(8) if pd.notna(v) else None)
            hojas[h] = df[col.isin(dnis)]
        return sc.leer_search(_libro({h: d.to_dict("records") for h, d in hojas.items()}), "parte.xlsx")

    union = sc.unir_lecturas([parte({"11111111"}), parte({"02222222", "33333333"})])
    a = sc.resumen_compatible(lectura).set_index("DOCUMENTO").sort_index()
    b = sc.resumen_compatible(union).set_index("DOCUMENTO").sort_index()
    norm = lambda d: d.astype(object).where(d.notna(), "").astype(str)
    assert (norm(a) == norm(b)).all().all()
    # el ficticio se detecta en la carga completa aunque sus 3 DNI vengan en archivos distintos
    c = sc.candidatos_telefono(union).set_index(["dni", "telefono"])
    assert c.loc[("02222222", "987654321"), "motivo"] == "FICTICIO"


def test_unir_lecturas_dni_repetido_toma_el_ultimo():
    def uno(nombre, ruc):
        return sc.leer_search(_libro({
            "BUSQUEDA PERSONAL": [{"DOCUMENTO": 11111111, "SEXO": 1}],
            "ESSALUD": [{"DOCUMENTO": 11111111, "FECHA": 202601, "RUC": ruc, "SUELDO": 1, "SITUACION": "A"}]}), nombre)
    union = sc.unir_lecturas([uno("a.xlsx", 20100000001), uno("b.xlsx", 20100000009)])
    assert list(union.tabla("empleo")["ruc"]) == ["20100000009"]
    assert any("más de un archivo" in a for a in union.avisos)


def test_aviso_dni_sin_persona(lectura):
    assert any("no vienen en BUSQUEDA PERSONAL" in a for a in lectura.avisos)   # 33333333 solo tiene teléfono


def test_partir_archivo_no_separa_dni():
    df = pd.DataFrame({"IDCLIENTE": ["1"] * 3 + ["2"] * 3 + ["3"] * 2, "TELEFONO": range(8)})
    partes = sc.partir_archivo(df, 4)
    assert [len(p) for p in partes] == [3, 3, 2]
    assert sum(len(p) for p in partes) == len(df)
    assert sc.partir_archivo(df, 100)[0].shape == df.shape


def test_dni_por_buscar_mes_siguiente():
    ultima = {"11111111": "202612", "22222222": "202606"}
    asignacion = ["11111111", "22222222", "33333333", 4444444, "33333333"]
    solo_nuevos = sc.dni_por_buscar(asignacion, ultima, periodo_referencia="202701")
    assert list(solo_nuevos[0]["DOCUMENTO"]) == ["33333333", "04444444"]
    con_vigencia = pd.concat(sc.dni_por_buscar(asignacion, ultima, meses_vigencia=6,
                                               periodo_referencia="202701", max_por_archivo=2))
    assert dict(zip(con_vigencia["DOCUMENTO"], con_vigencia["MOTIVO"])) == {
        "22222222": "BUSQUEDA_ANTIGUA", "33333333": "SIN_BUSQUEDA", "04444444": "SIN_BUSQUEDA"}


def test_ventana_avanza_sola_en_enero(lectura):
    cand = sc.candidatos_telefono(lectura)
    assert sc.exportar_telefonos(cand, "RECIENTES", 36, "202612").resumen["desde"] == "202401"
    assert sc.exportar_telefonos(cand, "RECIENTES", 36, "202701").resumen["desde"] == "202402"


def test_dni_a_txt_formato_search():
    partes = sc.dni_por_buscar([11111111, "02222222"], periodo_referencia="202701")
    assert sc.dni_a_txt(partes[0]) == b"11111111\r\n02222222\r\n"
    muchos = sc.dni_por_buscar(range(10000000, 10045000), periodo_referencia="202701")
    assert [len(p) for p in muchos] == [20000, 20000, 5000]

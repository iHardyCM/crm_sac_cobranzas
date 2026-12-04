"""T1 Search: cola, persistencia y reconstrucción con una conexión falsa."""

from __future__ import annotations

from contextlib import contextmanager
from copy import deepcopy
from io import BytesIO
import json
import re

import pandas as pd

from app.services import search_lotes_service as lotes


class _Resultado:
    def __init__(self, filas=(), escalar=None):
        self.filas = list(filas)
        self.escalar = escalar

    def scalar_one(self):
        return self.escalar

    def mappings(self):
        return self

    def first(self):
        return self.filas[0] if self.filas else None

    def __iter__(self):
        return iter(self.filas)


class _Motor:
    def __init__(self):
        self.tablas = {n: [] for n in ("Carga", "Lote", "Resumen", *(t for t, _ in lotes.TABLAS.values()))}
        self.eventos = []

    @contextmanager
    def begin(self):
        anterior = deepcopy(self.tablas)
        try:
            yield _Conexion(self)
        except Exception:
            self.tablas = anterior
            raise

    @contextmanager
    def connect(self):
        yield _Conexion(self)

    def tomar(self, id_lote, worker="worker-1"):
        fila = next(r for r in self.tablas["Lote"] if r["IdLote"] == id_lote)
        fila.update(Estado="PROCESANDO", TomadoPor=worker, Intentos=1)
        self.eventos.append((id_lote, "PROCESANDO", "Iniciando", 0))


class _Conexion:
    def __init__(self, motor):
        self.motor = motor

    def execute(self, sentencia, params=None):
        sql = str(sentencia)
        match = re.search(r"(?:INSERT INTO|DELETE FROM|FROM) search\.([A-Za-z]+)", sql)
        tabla = match.group(1) if match else None
        filas = self.motor.tablas
        if sql.lstrip().startswith("INSERT INTO search.Carga"):
            id_carga = len(filas["Carga"]) + 1
            filas["Carga"].append({"IdCarga": id_carga, **params})
            return _Resultado(escalar=id_carga)
        if sql.lstrip().startswith("INSERT INTO search.Lote"):
            id_lote = len(filas["Lote"]) + 1
            filas["Lote"].append({"IdLote": id_lote, "IdCarga": params["id_carga"],
                                  "Archivo": params["archivo"], "RutaArchivo": None,
                                  "Estado": "EN_COLA", "TomadoPor": None,
                                  "Conteos": None, "Avisos": None, "Intentos": 0})
            self.motor.eventos.append((id_lote, "EN_COLA", None, 0))
            return _Resultado(escalar=id_lote)
        if sql.lstrip().startswith("UPDATE search.Lote"):
            fila = next(r for r in filas["Lote"] if r["IdLote"] == params["id_lote"])
            if "ruta" in params:
                fila["RutaArchivo"] = params["ruta"]
            else:
                assert fila["Estado"] == "PROCESANDO" and fila["TomadoPor"] == params["worker"]
                for campo in ("estado", "etapa", "avance", "Error", "Conteos", "Avisos", "DniTotal"):
                    if campo in params:
                        fila[campo[0].upper() + campo[1:]] = params[campo]
                self.motor.eventos.append((fila["IdLote"], fila["Estado"],
                                           fila.get("Etapa"), fila.get("Avance")))
            return _Resultado()
        if sql.lstrip().startswith("DELETE FROM search."):
            filas[tabla] = [r for r in filas[tabla] if r["IdLote"] != params["id_lote"]]
            return _Resultado()
        if sql.lstrip().startswith("INSERT INTO search."):
            assert isinstance(params, list)
            filas[tabla].extend(deepcopy(params))
            return _Resultado()
        if tabla == "Lote" and "IdCarga = :id_carga" in sql:
            return _Resultado(sorted((deepcopy(r) for r in filas["Lote"]
                                      if r["IdCarga"] == params["id_carga"] and r["Estado"] != "ANULADO"),
                                     key=lambda r: r["IdLote"]))
        if tabla == "Lote":
            return _Resultado(deepcopy(r) for r in filas["Lote"]
                              if r["IdLote"] == params["id_lote"] and r["Estado"] == "PROCESANDO"
                              and r["TomadoPor"] == params["worker"])
        if tabla in filas:
            return _Resultado(sorted((deepcopy(r) for r in filas[tabla]
                                      if r["IdLote"] == params["id_lote"]),
                                     key=lambda r: r.get("Orden", 0)))
        raise AssertionError(sql)


def _excel(dni: str, nombre: str, nacimiento: str = "1990-01-02") -> bytes:
    salida = BytesIO()
    with pd.ExcelWriter(salida, engine="openpyxl") as writer:
        pd.DataFrame([{"DOCUMENTO": dni, "PATERNO": nombre, "MATERNO": "PRUEBA",
                       "NOMBRES": "ANA", "NACIMIENTO": nacimiento, "SEXO": "F"}]).to_excel(
                           writer, sheet_name="BUSQUEDA PERSONAL", index=False)
        pd.DataFrame([{"DOCUMENTO": dni, "TELEFONO": "912345678",
                       "TIPO TELEFONO": "CELULAR", "ORIGEN DATA": "CLARO ENERO 2026",
                       "FECHA DATA": "31/01/2026", "PLAN": "PLAN DE PRUEBA"}]).to_excel(
                           writer, sheet_name="TELEFONOS", index=False)
    return salida.getvalue()


def test_registrar_no_lee_excel_y_crea_una_cola_por_archivo(tmp_path, monkeypatch):
    motor = _Motor()
    monkeypatch.setattr(lotes.search, "leer_search", lambda *_: (_ for _ in ()).throw(
        AssertionError("La subida no debe leer el Excel")))
    resultado = lotes.registrar_carga(
        [("uno.xlsx", b"bytes sin analizar"), ("..\\dos.xlsx", b"otro archivo")],
        "analista", "IBK enero", 117, engine=motor, raiz_upload=tmp_path)
    assert resultado == {"IdCarga": 1, "IdLotes": [1, 2]}
    assert [r["Estado"] for r in motor.tablas["Lote"]] == ["EN_COLA", "EN_COLA"]
    assert [(tmp_path / f"{r['IdLote']}_{r['Archivo']}").read_bytes()
            for r in motor.tablas["Lote"]] == [b"bytes sin analizar", b"otro archivo"]


def test_procesar_guarda_solo_su_lote_y_reconstruye_la_carga(tmp_path, monkeypatch):
    motor = _Motor()
    registro = lotes.registrar_carga(
        [("primero.xlsx", _excel("11111111", "PRIMERO")),
         ("segundo.xlsx", _excel("11111111", "SEGUNDO", "01/02/2021"))],
        "analista", engine=motor, raiz_upload=tmp_path)
    primero, segundo = registro["IdLotes"]
    motor.tomar(primero)
    assert lotes.procesar_lote(primero, "worker-1", engine=motor, raiz_upload=tmp_path)["Estado"] == "LISTO"
    assert {r["IdLote"] for tabla in ("Persona", "Telefono", "Resumen")
            for r in motor.tablas[tabla]} == {primero}
    assert motor.tablas["Persona"][0]["FechaNacimiento"] == pd.Timestamp("1990-01-02").date()
    assert motor.tablas["Telefono"][0]["FechaDato"] == pd.Timestamp("2026-01-31").date()
    assert lotes._fecha("31/02/2021") is None
    assert motor.tablas["Telefono"][0]["PlanLinea"] == "PLAN DE PRUEBA"
    assert json.loads(motor.tablas["Lote"][0]["Conteos"])["persona"] == {"filas": 1, "dni": 1}
    assert motor.tablas["Lote"][0]["DniTotal"] == 1
    assert [e[1] for e in motor.eventos if e[0] == primero] == [
        "EN_COLA", "PROCESANDO", "PROCESANDO", "PROCESANDO", "PROCESANDO", "LISTO"]
    motor.tomar(segundo)
    assert lotes.procesar_lote(segundo, "worker-1", engine=motor, raiz_upload=tmp_path)["Estado"] == "LISTO"
    monkeypatch.setattr(lotes.search, "leer_search", lambda *_: (_ for _ in ()).throw(
        AssertionError("La reconstrucción debe consultar CobAuto, no abrir el Excel")))
    lectura = lotes.lectura_de_carga(registro["IdCarga"], engine=motor)
    assert lectura.tabla("persona")["paterno"].tolist() == ["SEGUNDO"]
    assert lectura.tabla("telefono")["telefono"].tolist() == ["912345678"]
    assert lectura.tabla("persona")["fecha_nacimiento"].tolist() == ["01/02/2021"]
    assert motor.tablas["Persona"][1]["FechaNacimiento"] == pd.Timestamp("2021-02-01").date()


def test_error_queda_en_su_lote_sin_borrar_otro(tmp_path):
    motor = _Motor()
    registro = lotes.registrar_carga(
        [("bueno.xlsx", _excel("22222222", "BUENO")), ("malo.xlsx", b"no es Excel")],
        "analista", engine=motor, raiz_upload=tmp_path)
    bueno, malo = registro["IdLotes"]
    motor.tomar(bueno)
    assert lotes.procesar_lote(bueno, "worker-1", engine=motor, raiz_upload=tmp_path)["Estado"] == "LISTO"
    motor.tomar(malo)
    resultado = lotes.procesar_lote(malo, "worker-1", engine=motor, raiz_upload=tmp_path)
    assert resultado["Estado"] == "ERROR"
    assert motor.tablas["Lote"][1]["Estado"] == "ERROR"
    assert motor.tablas["Lote"][1]["Error"]
    assert motor.tablas["Lote"][0]["Estado"] == "LISTO"
    assert {r["IdLote"] for tabla in ("Persona", "Telefono", "Resumen")
            for r in motor.tablas[tabla]} == {bueno}


def test_telefonos_ficticios_se_detectan_en_toda_la_carga(tmp_path):
    motor = _Motor()
    registro = lotes.registrar_carga(
        [(f"parte-{n}.xlsx", _excel(f"{n:08d}", "PRUEBA")) for n in (1, 2, 3)],
        "analista", engine=motor, raiz_upload=tmp_path)
    for id_lote in registro["IdLotes"]:
        motor.tomar(id_lote)
        assert lotes.procesar_lote(id_lote, "worker-1", engine=motor,
                                   raiz_upload=tmp_path)["Estado"] == "LISTO"
    lectura = lotes.lectura_de_carga(registro["IdCarga"], engine=motor)
    candidatos = lotes.search.candidatos_telefono(lectura)
    assert len(candidatos) == 3
    assert candidatos["motivo"].tolist() == ["FICTICIO"] * 3

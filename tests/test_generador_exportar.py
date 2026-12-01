"""CSV del marcador (24/11/2026): solo IDCLIENTE y TELEFONO, con encabezado. El Excel conserva todas las columnas."""
from app.services import generador_bases_service as s


def test_csv_solo_idcliente_y_telefono(monkeypatch):
    monkeypatch.setattr(s, "obtener_base", lambda _id: {"Codigo": "B50"})
    monkeypatch.setattr(s, "_filas_archivo", lambda _id, _c: [["B50", 126, 1, "01234567", 555, "987654321", 1, 80, "A"],
                                                              ["B50", 126, 2, "07654321", None, "912345678", 1, 70, "A"]])
    texto = s.exportar_base(50, "csv").decode("utf-8")
    assert texto == "IDCLIENTE,TELEFONO\r\n555,987654321\r\n,912345678\r\n"


def test_generar_base_sale_de_la_copia_con_mascara(monkeypatch):
    """01/12/2026: generar usa la misma copia (#gb_a, Fallo = 0) que la pantalla, no la consulta de una pasada."""
    from app.services import generador_bases_service as s
    from app.services import generador_bases_reglas as r
    ejecutadas = []

    class Res:
        def __init__(self, sql): self.sql = sql
        def scalar(self): return 77 if "OUTPUT inserted.IdBase" in self.sql else None
        def mappings(self):
            outer = self
            class M:
                def first(self_m):
                    return {"Telefonos": 300, "Clientes": 280, "Capital": 1000, "ScorePromedio": 80,
                            "FechaScore": None, "Version": "v1", "FechaCorteCliente": None}
            return M()

    class Conn:
        def execute(self, sql, params=None):
            ejecutadas.append(str(sql))
            return Res(str(sql))
        def __enter__(self): return self
        def __exit__(self, *a): return False

    class Motor:
        def begin(self): return Conn()

    monkeypatch.setattr(s, "engine_siscob", Motor())
    monkeypatch.setattr(s, "asegurar_sac", lambda: None)
    monkeypatch.setattr(s, "_combinadas", lambda conn: {})
    monkeypatch.setattr(s, "_leer_catalogo", lambda conn, carteras: {})
    monkeypatch.setattr(s, "hay_zonas", lambda conn, carteras: False)
    monkeypatch.setattr(s, "asegurar_condiciones", lambda consulta, tiempos: True)
    monkeypatch.setattr(s, "_prefijo_nombre", lambda idc, comb: ("133", "133"))
    salida = s.generar_base(133, {"canal": "SMS", "filtros": [], "condiciones": []}, "71333556")
    assert salida["Codigo"] == "B77" and salida["Telefonos"] == 300
    detalle = next(x for x in ejecutadas if "INSERT INTO score.BaseDetalle" in x)
    assert f"FROM {r.TEMP_TODO} AS a WHERE a.Fallo = 0" in detalle and "score.vw_BaseTrabajo" not in detalle
    assert any(x.startswith(f"INSERT INTO {r.TEMP_TODO}") for x in ejecutadas)
    assert ejecutadas.index(detalle) > max(i for i, x in enumerate(ejecutadas) if x.startswith("UPDATE t SET Fallo"))

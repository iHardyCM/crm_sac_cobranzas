"""
Lista las operaciones Individual / CCM a las que solo les quedan cuotas vencidas: pagarlas todas cierra el credito
y se cobra la cancelacion (regla de Hardy, 22/12/2026).

SOLO LEE la base. Usa construir_estado_cuenta() del CRM: la misma regla que muestra el Radar.

USO (desde la carpeta del proyecto, con el mismo Python y .env del backend)
    python tools/listar_cierres_credito.py

SALIDA
    Resumen en pantalla y detalle en tools/salidas/cierres_credito.csv
    (contiene datos personales: no subir a Git; borrar al terminar)
"""
from __future__ import annotations

import csv
import sys
from collections import Counter
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))

COLUMNAS = ["cartera", "dni", "operacion", "cuotas_que_cierran", "cuotas", "dias_atraso", "deuda_total", "saldo_capital",
            "cancelacion_pct", "cancelacion_monto", "campana_banco_pct", "campana_banco_monto", "diferencia",
            "campana_1_pct", "campana_1_monto"]


def main() -> int:
    from sqlalchemy import text

    from app.core.db_siscob import engine_siscob
    from app.services import cliente_crm_service as crm

    asignaciones = {}
    with engine_siscob.connect() as conn:
        for tabla, cartera, cols_dni in crm.FUENTES_ESTADO_CUENTA:
            for fila in conn.execute(text(f"SELECT * FROM Desarrollo.dbo.{tabla} WITH(NOLOCK)")).mappings():
                indice = crm.indexar_fila(dict(fila))
                operacion = crm.clave_documento(crm.valor_columna(indice, *crm.COLUMNAS_OPERACION_ASIGNACION))
                if operacion:
                    asignaciones.setdefault(operacion, {"tabla": tabla, "cartera": cartera, "indice": indice,
                                                        "dni": crm.identificador(crm.valor_columna(indice, *cols_dni))})
        filas_sac = {}
        for fila in conn.execute(text("SELECT * FROM Desarrollo.dbo.SAC_CAR_BIZNESCOB WITH(NOLOCK)")).mappings():
            fila = dict(fila)
            operacion = crm.clave_documento(crm.valor_columna(crm.indexar_fila(fila), "Cod Operación", "CodOperacion"))
            if operacion in asignaciones:
                filas_sac.setdefault(operacion, []).append(fila)

    salida, disponibles = [], 0
    for operacion, asignacion in asignaciones.items():
        ec = crm.construir_estado_cuenta({"operacion": operacion}, filas_sac.get(operacion, []), asignacion)
        disponibles += bool(ec.get("disponible"))
        cierre = ec.get("cuotas_cierre_credito")
        if not cierre:
            continue
        cancelacion, campanas = ec["campanas"]["cancelacion"], ec["campanas"]["cuotas"]
        banco = campanas[cierre - 1]
        monto_c, monto_b = cancelacion["monto"], banco["monto_asignacion"]
        salida.append({
            "cartera": asignacion["cartera"], "dni": asignacion["dni"], "operacion": operacion,
            "cuotas_que_cierran": cierre, "cuotas": " y ".join(str(c["numero"]) for c in ec["cuotas"]),
            "dias_atraso": ec["dias_atraso_hoy"], "deuda_total": ec["totales"]["total"],
            "saldo_capital": cancelacion["base_capital"], "cancelacion_pct": cancelacion["porcentaje"],
            "cancelacion_monto": monto_c, "campana_banco_pct": banco["porcentaje"], "campana_banco_monto": monto_b,
            "diferencia": round(monto_c - monto_b, 2) if monto_c is not None and monto_b is not None else None,
            "campana_1_pct": campanas[0]["porcentaje"],
            "campana_1_monto": campanas[0]["monto"] if cierre > 1 else None,
        })
    salida.sort(key=lambda f: (-f["cuotas_que_cierran"], f["cartera"], f["operacion"]))

    destino = RAIZ / "tools" / "salidas" / "cierres_credito.csv"
    destino.parent.mkdir(parents=True, exist_ok=True)
    with open(destino, "w", encoding="utf-8-sig", newline="") as archivo:
        escritor = csv.DictWriter(archivo, fieldnames=COLUMNAS, delimiter=";")
        escritor.writeheader()
        escritor.writerows(salida)

    print(f"Operaciones en la asignacion: {len(asignaciones)} | con estado de cuenta: {disponibles}")
    conteo = Counter((f["cartera"], f["cuotas_que_cierran"]) for f in salida)
    for (cartera, cuotas), cantidad in sorted(conteo.items()):
        print(f"  {cartera}: {cantidad} operaciones cierran el credito con {cuotas} cuota(s)")
    con_menor = sum(1 for f in salida if (f["diferencia"] or 0) > 0)
    print(f"  En {con_menor} de {len(salida)}, la campana del banco es menor que la cancelacion")
    print(f"Detalle: {destino}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

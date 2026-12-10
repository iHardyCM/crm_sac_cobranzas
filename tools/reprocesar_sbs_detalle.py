"""Guarda el detalle SBS (deudas por entidad) de las cargas de Search ya confirmadas, sin volver a subirlas.

Uso, desde la carpeta del CRM:
    python tools\\reprocesar_sbs_detalle.py

Toma las cargas guardadas en uploads/search_resultados que traen sbs_detalle.pkl y las inserta en
score.DatoComplementarioSbsDetalle en el orden en que se confirmaron (la última manda, como al importar).
Requiere tools/sql/score_telefonico_fase25_sbs_detalle.sql instalado. Hardy, 10/12/2026.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.services.datos_complementarios_import import reprocesar_sbs_guardadas  # noqa: E402


def main() -> int:
    resultados = reprocesar_sbs_guardadas()
    if not resultados:
        print("No hay cargas confirmadas con detalle SBS (sbs_detalle.pkl).")
        return 1
    fallas = 0
    for r in resultados:
        estado = f"{r['Filas']:,} filas" if r["Filas"] is not None else "NO GUARDADO"
        print(f"{r['Confirmado']}  CODMES {r['Codmes']}  {r['Archivos']} archivos  ->  {estado}")
        if r["Aviso"]:
            fallas += 1
            print(f"    Aviso: {r['Aviso']}")
    print("Listo." if not fallas else "Terminó con avisos: revisa logs/app.log.")
    return 1 if fallas else 0


if __name__ == "__main__":
    raise SystemExit(main())

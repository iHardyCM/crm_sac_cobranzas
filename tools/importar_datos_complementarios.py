"""
Importa archivos con el formato de datos complementarios (salida de Search_complementario.exe) a
CobAuto.score.DatoComplementarioImportado, para las carteras que no tienen su tabla en su base.

Requiere haber ejecutado tools/sql/score_telefonico_fase23c_corrige_situacion_laboral.sql.

USO (desde la carpeta del CRM)
    python tools/importar_datos_complementarios.py archivo1.xlsx archivo2.xlsx
    python tools/importar_datos_complementarios.py --codmes 202612 --carteras 126,128,133 "C:\\ruta\\*.xlsx"
    python tools/importar_datos_complementarios.py --revisar ibk_202612primero_exc.xlsx

No pide cartera: el dato es por DNI y un archivo puede traer DNI de varias carteras. --carteras es solo
informativo. Al terminar muestra con cuántos clientes de cada cartera del generador cruzó.

--codmes: período de la búsqueda (AAAAMM). Si no se indica, se toma del nombre del primer archivo.
--revisar: solo lee y muestra el resumen; no escribe en la base.

Después de importar, el generador lo toma en el siguiente "Actualizar" de la cartera o en el job diario
(score.sp_DespuesDeArmar recarga score.DatoComplementario).
"""
from __future__ import annotations

import argparse
import glob
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from dotenv import load_dotenv  # noqa: E402

load_dotenv()

from app.services import datos_complementarios_import as imp  # noqa: E402


def main() -> int:
    p = argparse.ArgumentParser(description="Importa datos complementarios (formato del exe) a CobAuto.")
    p.add_argument("--carteras", default=None, help="Informativo: p. ej. 126,128,133.")
    p.add_argument("--codmes", type=int, default=None, help="Período AAAAMM de la búsqueda.")
    p.add_argument("--usuario", default="HCRUZ")
    p.add_argument("--revisar", action="store_true", help="Solo leer; no escribe.")
    p.add_argument("archivos", nargs="+")
    a = p.parse_args()

    rutas = sorted({r for patron in a.archivos for r in (glob.glob(patron) or [patron])})
    archivos = []
    for ruta in rutas:
        archivo = Path(ruta)
        if not archivo.is_file():
            print(f"No existe: {ruta}")
            return 1
        archivos.append((archivo.name, archivo.read_bytes()))

    try:
        if a.revisar:
            tabla, avisos, detalle, _ = imp.preparar(archivos)
            codmes = a.codmes or imp.codmes_de_nombre(archivos[0][0]) or imp.periodo_actual()
            print(f"CODMES {codmes} · {len(tabla)} DNI")
            for d in detalle:
                print(f"  {d['Archivo']}: {d['Filas']} filas")
            estados = Counter((tabla["ruc_estado"].fillna("(vacío)")).tolist())
            print("  ruc_estado:", dict(estados.most_common(6)))
            print("  con anio_mes_cobro:", int(tabla["anio_mes_cobro"].notna().sum()),
                  "· con departamento:", int(tabla["departamento"].notna().sum()))
        else:
            r = imp.importar(archivos, a.codmes, a.usuario, a.carteras)
            print(f"CODMES {r['Codmes']} · {r['Dni']} DNI · insertados {r['Insertados']} · "
                  f"reemplazados {r['Reemplazados']}")
            for f in r["CrucePorCartera"]:
                print(f"  Cartera {f['IdCartera']}: {f['EnLaCarga']} de {f['ClientesCartera']} clientes")
        for aviso in (avisos if a.revisar else r["Avisos"]):
            print("  Aviso:", aviso)
    except ValueError as e:
        print("Error:", e)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())

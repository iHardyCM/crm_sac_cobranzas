"""
Consulta un cliente con la misma logica del Radar Compartamos y guarda la respuesta en un JSON.

SOLO LEE la base. Usa buscar_cliente() del CRM: mismas fuentes y mismas reglas que la pantalla.
No aplica el permiso por cartera de la pantalla: es una herramienta de administracion.

USO (desde la carpeta del proyecto, con el mismo Python y .env del backend)
    python tools/consultar_cliente_radar.py 12345678

SALIDA
    tools/salidas/radar_<valor>.json   (contiene datos personales: no subir a Git; borrar al terminar)
"""
from __future__ import annotations

import json
import re
import sys
from datetime import datetime
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))


def main() -> int:
    if len(sys.argv) != 2 or not sys.argv[1].strip():
        print(__doc__)
        return 1
    valor = sys.argv[1].strip()

    from app.services.cliente_service import buscar_cliente

    resultado = buscar_cliente(valor=valor)
    if not resultado.get("encontrado"):
        print("Sin resultados: el valor no figura en las fuentes del Radar. No se genero archivo.")
        return 2

    carpeta = RAIZ / "tools" / "salidas"
    carpeta.mkdir(parents=True, exist_ok=True)
    destino = carpeta / f"radar_{re.sub(r'[^0-9A-Za-z_-]', '_', valor)}.json"
    contenido = {"consultado_en": datetime.now().isoformat(timespec="seconds"), "resultado": resultado}
    destino.write_text(json.dumps(contenido, ensure_ascii=False, indent=2, default=str), encoding="utf-8")
    print(f"Listo: {destino}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

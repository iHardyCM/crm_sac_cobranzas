"""Conexión a las bases internas de teléfonos y correos (PC 192.168.9.227, BIZNES-ADM-227\\SQLEXPRESS).

Usuario de solo búsqueda (tools/sql/fonos_bi_paso4_acceso_crm.sql): solo puede ejecutar
dbo.SP_BUSQUEDA_FONO_CRM y dbo.SP_BUSQUEDA_EMAIL_CRM. La clave va solo en el .env del servidor:

    BI_DB_SERVER=192.168.9.227,1433
    BI_DB_NAME=db_pruebas_tel
    BI_DB_USER=crm_bi_lectura
    BI_DB_PASSWORD=...
    BI_DB_DRIVER=ODBC Driver 17 for SQL Server   (opcional; por defecto, el mismo del CRM)

Sin esas variables, la búsqueda en bases internas queda deshabilitada (el resto del CRM no cambia).
"""
from __future__ import annotations

import os
import threading
from typing import Optional
from urllib.parse import quote_plus

from dotenv import load_dotenv
from sqlalchemy import create_engine
from sqlalchemy.engine import Engine

load_dotenv()

_lock = threading.Lock()
_engine: Optional[Engine] = None


def configurado() -> bool:
    return all(os.getenv(v) for v in ("BI_DB_SERVER", "BI_DB_USER", "BI_DB_PASSWORD"))


def engine_bi() -> Engine:
    """Engine perezoso: se crea al primer uso, no al iniciar el CRM (si la PC está apagada, el CRM igual arranca)."""
    global _engine
    if not configurado():
        raise RuntimeError("Falta configurar la conexión a las bases internas (BI_DB_* en el .env).")
    with _lock:
        if _engine is None:
            driver = os.getenv("BI_DB_DRIVER") or os.getenv("DB_DRIVER", "ODBC Driver 17 for SQL Server")
            cadena = (
                f"DRIVER={{{driver}}};"
                f"SERVER={os.getenv('BI_DB_SERVER')};"
                f"DATABASE={os.getenv('BI_DB_NAME', 'db_pruebas_tel')};"
                f"UID={os.getenv('BI_DB_USER')};"
                f"PWD={os.getenv('BI_DB_PASSWORD')};"
                "Encrypt=no;TrustServerCertificate=yes;Connection Timeout=10;"
            )
            _engine = create_engine(f"mssql+pyodbc:///?odbc_connect={quote_plus(cadena)}", pool_pre_ping=True)
        return _engine

/* G1 · Forma de siscob.dbo.Cliente.NOMBRECLIENTE. Solo lectura.
   Devuelve metadatos y conteos agrupados; no devuelve nombres ni documentos.
   Los conteos de palabras se basan en espacios, no prueban qué parte es apellido.
*/
USE CobAuto;
GO

-- 1. Confirmar si Cliente tiene columnas separadas de nombres y apellidos.
SELECT COLUMN_NAME, DATA_TYPE
FROM siscob.INFORMATION_SCHEMA.COLUMNS
WHERE TABLE_SCHEMA = 'dbo' AND TABLE_NAME = 'Cliente'
  AND (UPPER(COLUMN_NAME) LIKE '%NOM%' OR UPPER(COLUMN_NAME) LIKE '%APELL%')
ORDER BY ORDINAL_POSITION;
GO

-- 2. Patrones del campo completo que el CRM ya consulta.
;WITH nombres AS (
    SELECT NULLIF(LTRIM(RTRIM(REPLACE(REPLACE(REPLACE(REPLACE(
               CONVERT(NVARCHAR(500), NOMBRECLIENTE), CHAR(9), N' '),
               N'  ', N' '), N'  ', N' '), N'  ', N' '))), N'') AS Nombre
    FROM siscob.dbo.Cliente
), partes AS (
    SELECT Nombre,
           LEN(Nombre) - LEN(REPLACE(Nombre, N',', N'')) AS Comas,
           CASE WHEN CHARINDEX(N',', Nombre) > 0 THEN LEFT(Nombre, CHARINDEX(N',', Nombre) - 1)
                ELSE Nombre END AS Izquierda,
           CASE WHEN CHARINDEX(N',', Nombre) > 0 THEN
                LTRIM(RTRIM(SUBSTRING(Nombre, CHARINDEX(N',', Nombre) + 1, 500)))
                ELSE N'' END AS Derecha
    FROM nombres
), patron AS (
    SELECT CASE WHEN Nombre IS NULL THEN N'VACIO'
                WHEN Comas = 0 THEN N'SIN_COMA'
                WHEN Comas = 1 THEN N'UNA_COMA: PARTE_IZQUIERDA, PARTE_DERECHA'
                ELSE N'VARIAS_COMAS' END AS Separador,
           CASE WHEN Nombre IS NULL THEN 0
                ELSE LEN(LTRIM(RTRIM(Izquierda))) - LEN(REPLACE(LTRIM(RTRIM(Izquierda)), N' ', N'')) + 1
                END AS PalabrasIzquierda,
           CASE WHEN Derecha = N'' THEN 0
                ELSE LEN(Derecha) - LEN(REPLACE(Derecha, N' ', N'')) + 1
                END AS PalabrasDerecha
    FROM partes
)
SELECT Separador,
       CASE WHEN PalabrasIzquierda >= 5 THEN N'5+' ELSE CONVERT(NVARCHAR(10), PalabrasIzquierda) END
           AS PalabrasIzquierda,
       CASE WHEN PalabrasDerecha >= 5 THEN N'5+' ELSE CONVERT(NVARCHAR(10), PalabrasDerecha) END
           AS PalabrasDerecha,
       COUNT_BIG(*) AS Clientes
FROM patron
GROUP BY Separador,
         CASE WHEN PalabrasIzquierda >= 5 THEN N'5+' ELSE CONVERT(NVARCHAR(10), PalabrasIzquierda) END,
         CASE WHEN PalabrasDerecha >= 5 THEN N'5+' ELSE CONVERT(NVARCHAR(10), PalabrasDerecha) END
ORDER BY Separador, PalabrasIzquierda, PalabrasDerecha;
GO

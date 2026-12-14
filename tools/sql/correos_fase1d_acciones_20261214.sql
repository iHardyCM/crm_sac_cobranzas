/* =====================================================================================
   Correos de cobranza · FASE 1d · qué hacer con cada correo inválido                    (14/12/2026)
   Base: CobAuto. Ejecutar DESPUÉS de correos_fase1c_gestion_20261214.sql. Se puede volver a ejecutar.

   Pedido de Hardy (14/12/2026), sobre la lista «Inválidos de esta cartera»:
     - Hay correos que no se pueden corregir (..@hotmail.com, .@iclaro.com.pe): se DESCARTAN y no vuelven a aparecer.
     - Muchos inválidos de Teleprom están mal tipificados: el correo está bien y se quiere USAR IGUAL (VALIDO).
       Se ignoran las devoluciones «inválido» de ese correo hasta la fecha de la marca; si Teleprom lo vuelve a
       devolver como inválido después, vuelve a salir.
   correo.Correccion pasa a guardar una acción por correo: CORREGIR (con el corregido), VALIDO o DESCARTAR.
   ===================================================================================== */
USE CobAuto;
GO

IF OBJECT_ID(N'correo.Correccion', N'U') IS NULL
    THROW 51510, 'Falta correo.Correccion: ejecutar primero correos_fase1c_gestion_20261214.sql.', 1;
GO
IF EXISTS (SELECT 1 FROM sys.columns WHERE object_id = OBJECT_ID(N'correo.Correccion') AND name = N'EmailCorregido' AND is_nullable = 0)
    ALTER TABLE correo.Correccion ALTER COLUMN EmailCorregido NVARCHAR(320) NULL;
IF COL_LENGTH('correo.Correccion', 'Tipo') IS NULL
    ALTER TABLE correo.Correccion ADD Tipo VARCHAR(10) NOT NULL CONSTRAINT DF_correo_Correccion_Tipo DEFAULT ('CORREGIR');
GO
IF NOT EXISTS (SELECT 1 FROM sys.check_constraints WHERE name = N'CK_correo_Correccion_Tipo')
    ALTER TABLE correo.Correccion ADD CONSTRAINT CK_correo_Correccion_Tipo
        CHECK (Tipo IN ('CORREGIR', 'VALIDO', 'DESCARTAR') AND (Tipo <> 'CORREGIR' OR EmailCorregido IS NOT NULL));
GO

/* Verificación */
SELECT Tipo, COUNT(*) AS Correos, SUM(CASE WHEN Activo = 1 THEN 1 ELSE 0 END) AS Activos
FROM correo.Correccion GROUP BY Tipo;
GO

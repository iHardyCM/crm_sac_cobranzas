/* Permite asignar individualmente la vista Search desde Usuarios y accesos.
   Hardy ejecuta este script en CobAuto antes de habilitar la pantalla.
   Se puede repetir. No concede el permiso a ningún usuario. */
USE CobAuto;
GO

IF OBJECT_ID('dbo.CRM_USUARIO_VISTA', 'U') IS NULL
    THROW 50001, 'Falta dbo.CRM_USUARIO_VISTA; ejecuta crear_crm_usuario_vista.sql.', 1;
GO

IF NOT EXISTS (
    SELECT 1 FROM sys.check_constraints
    WHERE parent_object_id = OBJECT_ID('dbo.CRM_USUARIO_VISTA')
      AND name = 'CK_CRM_USUARIO_VISTA_CATALOGO'
      AND definition LIKE '%search%'
)
BEGIN
    IF EXISTS (SELECT 1 FROM sys.check_constraints
               WHERE parent_object_id = OBJECT_ID('dbo.CRM_USUARIO_VISTA')
                 AND name = 'CK_CRM_USUARIO_VISTA_CATALOGO')
        ALTER TABLE dbo.CRM_USUARIO_VISTA DROP CONSTRAINT CK_CRM_USUARIO_VISTA_CATALOGO;
    ALTER TABLE dbo.CRM_USUARIO_VISTA WITH CHECK ADD CONSTRAINT CK_CRM_USUARIO_VISTA_CATALOGO
        CHECK (VISTA IN ('clientes', 'compromisos', 'gestiones', 'telefonos',
                         'respuestas_mowa', 'ia_feedback', 'search'));
END;
GO

SELECT name, definition FROM sys.check_constraints
WHERE parent_object_id = OBJECT_ID('dbo.CRM_USUARIO_VISTA')
  AND name = 'CK_CRM_USUARIO_VISTA_CATALOGO';
GO

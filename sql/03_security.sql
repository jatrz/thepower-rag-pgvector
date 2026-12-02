-- Aislamiento multiempresa de documentos y fragmentos mediante roles y RLS.
-- Ejecutar con psql, conectado a rag_corrective como rag_admin:
--   psql -h 127.0.0.1 -p 5435 -U rag_admin -d rag_corrective -f sql/03_security.sql
--
-- No usar los puertos 5433 o 5434 ni las bases rag_multitenant o rag_chatbot:
-- pertenecen a infraestructuras anteriores. La primera instrucción aborta si
-- la base activa no es rag_corrective, antes de crear roles o cambiar permisos.
-- No hay fallback hacia esas bases.
-- Los roles se crean sin contraseña. La autenticación por contraseña fallará
-- hasta configurarla fuera de este archivo, para no versionar secretos:
--   \password rag_empresa_1
-- Repetir el script no restablece contraseñas, no borra documentos ni
-- fragmentos y no añade políticas distintas de las seis de lectura.
-- No inserta empresas ni documentos y no crea índices.
-- contrato_vectorial no tiene RLS. Los roles de empresa solo reciben SELECT.

\set ON_ERROR_STOP on

-- Comprueba la base de datos antes de crear roles, conceder permisos o activar RLS.
DO $$
BEGIN
    IF current_database() IN ('rag_multitenant', 'rag_chatbot') THEN
        RAISE EXCEPTION
            'Rechazado: % pertenece a una infraestructura anterior. Este script solo puede ejecutarse en rag_corrective. No hay fallback.',
            current_database();
    END IF;

    IF current_database() <> 'rag_corrective' THEN
        RAISE EXCEPTION
            'Ejecute este script en rag_corrective, no en %',
            current_database();
    END IF;

    IF current_user <> 'rag_admin' THEN
        RAISE EXCEPTION
            'Ejecute este script como rag_admin, no como %.',
            current_user;
    END IF;

    IF to_regclass('public.empresas') IS NULL
        OR to_regclass('public.documentos') IS NULL
        OR to_regclass('public.fragmentos') IS NULL
        OR to_regclass('public.contrato_vectorial') IS NULL THEN
        RAISE EXCEPTION 'Ejecute antes sql/02_schema.sql';
    END IF;

    IF to_regclass('public.empresas_id_seq') IS NULL
        OR to_regclass('public.fragmentos_id_seq') IS NULL THEN
        RAISE EXCEPTION
            'Faltan las secuencias de empresas o fragmentos. Revise sql/02_schema.sql.';
    END IF;
END
$$;

BEGIN;

SET LOCAL search_path TO pg_catalog, public;

-- La creación condicional de roles se realiza dentro de la transacción
-- de permisos y políticas RLS. Se utiliza \gexec, metaorden de psql,
-- para crear únicamente los roles que todavía no existen.
-- No se incluye PASSWORD: repetir el script tampoco borra una contraseña ya configurada.
SELECT format(
    'CREATE ROLE %I LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS NOINHERIT',
    'rag_empresa_1'
)
WHERE NOT EXISTS (
    SELECT 1 FROM pg_catalog.pg_roles WHERE rolname = 'rag_empresa_1'
)
\gexec

SELECT format(
    'CREATE ROLE %I LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS NOINHERIT',
    'rag_empresa_2'
)
WHERE NOT EXISTS (
    SELECT 1 FROM pg_catalog.pg_roles WHERE rolname = 'rag_empresa_2'
)
\gexec

SELECT format(
    'CREATE ROLE %I LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS NOINHERIT',
    'rag_empresa_3'
)
WHERE NOT EXISTS (
    SELECT 1 FROM pg_catalog.pg_roles WHERE rolname = 'rag_empresa_3'
)
\gexec

-- Refuerza los atributos en cada ejecución, también si el rol ya existía.
-- NOINHERIT evita heredar privilegios o políticas de otro rol.
-- No se incluye PASSWORD, así una contraseña ya configurada permanece.
-- Hornos Alba, Clínica Sonrisa y Ruta Norte se asocian después por política,
-- no por una variable de sesión que el usuario pueda modificar.
ALTER ROLE rag_empresa_1
    WITH LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS NOINHERIT;
ALTER ROLE rag_empresa_2
    WITH LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS NOINHERIT;
ALTER ROLE rag_empresa_3
    WITH LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS NOINHERIT;

-- Segunda comprobación de seguridad dentro de la transacción.
DO $$
BEGIN
    IF current_database() IN ('rag_multitenant', 'rag_chatbot') THEN
        RAISE EXCEPTION
            'Rechazado: % pertenece a una infraestructura anterior. Este script solo puede ejecutarse en rag_corrective. No hay fallback.',
            current_database();
    END IF;

    IF current_database() <> 'rag_corrective' THEN
        RAISE EXCEPTION
            'Ejecute este script en rag_corrective, no en %',
            current_database();
    END IF;

    IF current_user <> 'rag_admin' THEN
        RAISE EXCEPTION
            'Ejecute este script como rag_admin, no como %.',
            current_user;
    END IF;
END
$$;

-- Impide que una empresa adopte el rol de otra o el rol administrativo.
-- Sin membresía no puede usar SET ROLE ni heredar sus políticas.
REVOKE rag_admin FROM rag_empresa_1, rag_empresa_2, rag_empresa_3;
REVOKE rag_empresa_1 FROM rag_empresa_2, rag_empresa_3, rag_admin;
REVOKE rag_empresa_2 FROM rag_empresa_1, rag_empresa_3, rag_admin;
REVOKE rag_empresa_3 FROM rag_empresa_1, rag_empresa_2, rag_admin;

-- Retira permisos amplios antes de conceder solo los necesarios.
-- Así el script corrige una concesión previa de escritura o administración.
REVOKE ALL PRIVILEGES ON TABLE public.empresas FROM PUBLIC;
REVOKE ALL PRIVILEGES ON TABLE public.documentos FROM PUBLIC;
REVOKE ALL PRIVILEGES ON TABLE public.fragmentos FROM PUBLIC;
REVOKE ALL PRIVILEGES ON TABLE public.contrato_vectorial FROM PUBLIC;
REVOKE ALL PRIVILEGES ON SEQUENCE public.empresas_id_seq FROM PUBLIC;
REVOKE ALL PRIVILEGES ON SEQUENCE public.fragmentos_id_seq FROM PUBLIC;

REVOKE ALL PRIVILEGES ON TABLE public.empresas
    FROM rag_empresa_1, rag_empresa_2, rag_empresa_3;
REVOKE ALL PRIVILEGES ON TABLE public.documentos
    FROM rag_empresa_1, rag_empresa_2, rag_empresa_3;
REVOKE ALL PRIVILEGES ON TABLE public.fragmentos
    FROM rag_empresa_1, rag_empresa_2, rag_empresa_3;
REVOKE ALL PRIVILEGES ON TABLE public.contrato_vectorial
    FROM rag_empresa_1, rag_empresa_2, rag_empresa_3;
REVOKE ALL PRIVILEGES ON SEQUENCE public.empresas_id_seq
    FROM rag_empresa_1, rag_empresa_2, rag_empresa_3;
REVOKE ALL PRIVILEGES ON SEQUENCE public.fragmentos_id_seq
    FROM rag_empresa_1, rag_empresa_2, rag_empresa_3;
REVOKE CREATE ON SCHEMA public
    FROM PUBLIC, rag_empresa_1, rag_empresa_2, rag_empresa_3;

-- Conexión y lectura mínima. No se concede INSERT, UPDATE, DELETE ni TRUNCATE.
-- empresas permanece sin acceso directo para los roles de empresa.
GRANT CONNECT ON DATABASE rag_corrective
    TO rag_empresa_1, rag_empresa_2, rag_empresa_3;
GRANT USAGE ON SCHEMA public
    TO rag_empresa_1, rag_empresa_2, rag_empresa_3;
GRANT SELECT ON TABLE public.documentos
    TO rag_empresa_1, rag_empresa_2, rag_empresa_3;
GRANT SELECT ON TABLE public.fragmentos
    TO rag_empresa_1, rag_empresa_2, rag_empresa_3;
GRANT SELECT ON TABLE public.contrato_vectorial
    TO rag_empresa_1, rag_empresa_2, rag_empresa_3;

-- El propietario rag_admin es superusuario y conserva la ingesta.
-- FORCE ROW LEVEL SECURITY aplica las políticas también a un propietario
-- que no sea superusuario. No crea una política USING (true) para rag_admin:
-- las políticas se heredan por membresía y esa política abriría una fuga.
ALTER TABLE public.documentos ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.documentos FORCE ROW LEVEL SECURITY;
ALTER TABLE public.fragmentos ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.fragmentos FORCE ROW LEVEL SECURITY;

-- Cada política es de solo SELECT y nombra a un único rol.
-- La condición es constante: no depende de current_setting() ni de un parámetro
-- que la sesión pueda cambiar. Recrearlas no borra filas.
DROP POLICY IF EXISTS documentos_select_empresa_1 ON public.documentos;
CREATE POLICY documentos_select_empresa_1
    ON public.documentos
    AS PERMISSIVE
    FOR SELECT
    TO rag_empresa_1
    USING (empresa_id = 1);

DROP POLICY IF EXISTS documentos_select_empresa_2 ON public.documentos;
CREATE POLICY documentos_select_empresa_2
    ON public.documentos
    AS PERMISSIVE
    FOR SELECT
    TO rag_empresa_2
    USING (empresa_id = 2);

DROP POLICY IF EXISTS documentos_select_empresa_3 ON public.documentos;
CREATE POLICY documentos_select_empresa_3
    ON public.documentos
    AS PERMISSIVE
    FOR SELECT
    TO rag_empresa_3
    USING (empresa_id = 3);

DROP POLICY IF EXISTS fragmentos_select_empresa_1 ON public.fragmentos;
CREATE POLICY fragmentos_select_empresa_1
    ON public.fragmentos
    AS PERMISSIVE
    FOR SELECT
    TO rag_empresa_1
    USING (empresa_id = 1);

DROP POLICY IF EXISTS fragmentos_select_empresa_2 ON public.fragmentos;
CREATE POLICY fragmentos_select_empresa_2
    ON public.fragmentos
    AS PERMISSIVE
    FOR SELECT
    TO rag_empresa_2
    USING (empresa_id = 2);

DROP POLICY IF EXISTS fragmentos_select_empresa_3 ON public.fragmentos;
CREATE POLICY fragmentos_select_empresa_3
    ON public.fragmentos
    AS PERMISSIVE
    FOR SELECT
    TO rag_empresa_3
    USING (empresa_id = 3);

-- Aborta si queda otra política o si alguna condición no es fija.
DO $$
DECLARE
    politica_inesperada text;
    expresion text;
    politica record;
    empresa_esperada integer;
    rol_esperado text;
    rol_empresa text;
    tabla_protegida text;
BEGIN
    SELECT string_agg(c.relname || '.' || p.polname, ', ' ORDER BY c.relname, p.polname)
    INTO politica_inesperada
    FROM pg_policy AS p
    JOIN pg_class AS c ON c.oid = p.polrelid
    JOIN pg_namespace AS n ON n.oid = c.relnamespace
    WHERE n.nspname = 'public'
      AND c.relname IN ('documentos', 'fragmentos')
      AND p.polname NOT IN (
          'documentos_select_empresa_1',
          'documentos_select_empresa_2',
          'documentos_select_empresa_3',
          'fragmentos_select_empresa_1',
          'fragmentos_select_empresa_2',
          'fragmentos_select_empresa_3'
      );

    IF politica_inesperada IS NOT NULL THEN
        RAISE EXCEPTION
            'Hay políticas no previstas en documentos o fragmentos: %',
            politica_inesperada;
    END IF;

    IF (
        SELECT count(*)
        FROM pg_policy AS p
        WHERE p.polrelid IN (
            'public.documentos'::regclass,
            'public.fragmentos'::regclass
        )
    ) <> 6 THEN
        RAISE EXCEPTION 'Deben existir exactamente seis políticas SELECT.';
    END IF;

    FOR politica IN
        SELECT p.polname, p.polcmd, p.polpermissive, p.polroles, p.polqual, p.polrelid
        FROM pg_policy AS p
        WHERE p.polrelid IN (
            'public.documentos'::regclass,
            'public.fragmentos'::regclass
        )
    LOOP
        IF politica.polcmd <> 'r' OR NOT politica.polpermissive THEN
            RAISE EXCEPTION 'La política % no es SELECT permisiva.', politica.polname;
        END IF;

        IF array_length(politica.polroles, 1) IS DISTINCT FROM 1 THEN
            RAISE EXCEPTION 'La política % no está asignada a un único rol.', politica.polname;
        END IF;

        empresa_esperada := right(politica.polname, 1)::integer;
        rol_esperado := 'rag_empresa_' || empresa_esperada;

        IF politica.polname <>
            (SELECT relname FROM pg_class
             WHERE oid = politica.polrelid)
            || '_select_empresa_' || empresa_esperada THEN
            RAISE EXCEPTION
                'La política % no corresponde a su tabla.',
                politica.polname;
        END IF;

        IF politica.polroles IS DISTINCT FROM
            ARRAY[(rol_esperado::regrole)::oid] THEN
            RAISE EXCEPTION
                'La política % no corresponde al rol %.',
                politica.polname, rol_esperado;
        END IF;

        expresion := pg_get_expr(politica.polqual, politica.polrelid);

        IF expresion IS DISTINCT FROM
            format('(empresa_id = %s)', empresa_esperada) THEN
            RAISE EXCEPTION
                'La política % tiene una condición incorrecta: %',
                politica.polname, expresion;
        END IF;
    END LOOP;

    -- Comprueba que RLS está habilitado y forzado.
    IF EXISTS (
        SELECT 1
        FROM pg_class
        WHERE oid IN (
            'public.documentos'::regclass,
            'public.fragmentos'::regclass
        )
        AND (
            NOT relrowsecurity
            OR NOT relforcerowsecurity
        )
    ) THEN
        RAISE EXCEPTION 'RLS debe estar habilitado y forzado.';
    END IF;

    -- Comprueba los permisos efectivos de cada empresa.
    FOREACH rol_empresa IN ARRAY ARRAY[
        'rag_empresa_1',
        'rag_empresa_2',
        'rag_empresa_3'
    ]
    LOOP
        IF EXISTS (
            SELECT 1
            FROM pg_auth_members
            WHERE member = (rol_empresa::regrole)::oid
               OR roleid = (rol_empresa::regrole)::oid
        ) THEN
            RAISE EXCEPTION
                'El rol % tiene membresías inesperadas en cualquier dirección.',
                rol_empresa;
        END IF;

        IF has_table_privilege(
            rol_empresa, 'public.empresas',
            'SELECT, INSERT, UPDATE, DELETE, TRUNCATE, REFERENCES, TRIGGER'
        ) OR has_any_column_privilege(
            rol_empresa, 'public.empresas',
            'SELECT, INSERT, UPDATE, REFERENCES'
        ) THEN
            RAISE EXCEPTION
                'El rol % tiene acceso indebido a empresas.',
                rol_empresa;
        END IF;

        FOREACH tabla_protegida IN ARRAY ARRAY[
            'public.documentos',
            'public.fragmentos',
            'public.contrato_vectorial'
        ]
        LOOP
            IF NOT has_table_privilege(
                rol_empresa, tabla_protegida, 'SELECT'
            ) THEN
                RAISE EXCEPTION
                    'Falta permiso SELECT para % sobre %.',
                    rol_empresa, tabla_protegida;
            END IF;

            IF has_table_privilege(
                rol_empresa, tabla_protegida,
                'INSERT, UPDATE, DELETE, TRUNCATE, REFERENCES, TRIGGER, SELECT WITH GRANT OPTION'
            ) OR has_any_column_privilege(
                rol_empresa, tabla_protegida,
                'INSERT, UPDATE, REFERENCES, SELECT WITH GRANT OPTION'
            ) THEN
                RAISE EXCEPTION
                    'Permisos excesivos para % sobre %.',
                    rol_empresa, tabla_protegida;
            END IF;
        END LOOP;

        IF has_sequence_privilege(
            rol_empresa, 'public.empresas_id_seq',
            'USAGE, SELECT, UPDATE'
        ) OR has_sequence_privilege(
            rol_empresa, 'public.fragmentos_id_seq',
            'USAGE, SELECT, UPDATE'
        ) THEN
            RAISE EXCEPTION
                'El rol % tiene acceso indebido a secuencias.',
                rol_empresa;
        END IF;

        IF has_schema_privilege(
            rol_empresa, 'public', 'CREATE'
        ) THEN
            RAISE EXCEPTION
                'El rol % puede crear objetos en public.',
                rol_empresa;
        END IF;

        IF NOT has_schema_privilege(
            rol_empresa, 'public', 'USAGE'
        ) THEN
            RAISE EXCEPTION
                'El rol % no tiene acceso al esquema public.',
                rol_empresa;
        END IF;
    END LOOP;

    IF EXISTS (
        SELECT 1
        FROM information_schema.role_table_grants
        WHERE table_schema = 'public'
          AND grantee IN ('PUBLIC', 'rag_empresa_1', 'rag_empresa_2', 'rag_empresa_3')
          AND (
              table_name = 'empresas'
              OR (
                  table_name IN ('documentos', 'fragmentos', 'contrato_vectorial')
                  AND privilege_type <> 'SELECT'
              )
              OR (
                  table_name = 'contrato_vectorial'
                  AND grantee = 'PUBLIC'
              )
          )
    ) THEN
        RAISE EXCEPTION
            'PUBLIC o un rol de empresa conserva acceso a empresas o permiso de escritura.';
    END IF;

    IF (
        SELECT count(*)
        FROM information_schema.role_table_grants
        WHERE table_schema = 'public'
          AND table_name IN ('documentos', 'fragmentos')
          AND grantee IN ('rag_empresa_1', 'rag_empresa_2', 'rag_empresa_3')
          AND privilege_type = 'SELECT'
    ) <> 6 THEN
        RAISE EXCEPTION
            'Falta SELECT sobre documentos o fragmentos para algún rol de empresa.';
    END IF;

    IF (
        SELECT count(*)
        FROM information_schema.role_table_grants
        WHERE table_schema = 'public'
          AND table_name = 'contrato_vectorial'
          AND grantee IN ('rag_empresa_1', 'rag_empresa_2', 'rag_empresa_3')
          AND privilege_type = 'SELECT'
          AND is_grantable = 'NO'
    ) <> 3 THEN
        RAISE EXCEPTION
            'Falta SELECT sin GRANT OPTION sobre contrato_vectorial para algún rol de empresa.';
    END IF;

    IF EXISTS (
        SELECT 1
        FROM pg_class AS c
        CROSS JOIN LATERAL aclexplode(
            COALESCE(c.relacl, acldefault('r', c.relowner))
        ) AS permiso
        WHERE c.oid = 'public.contrato_vectorial'::regclass
          AND permiso.grantee = 0
    ) OR EXISTS (
        SELECT 1
        FROM pg_attribute AS a
        CROSS JOIN LATERAL aclexplode(a.attacl) AS permiso
        WHERE a.attrelid = 'public.contrato_vectorial'::regclass
          AND a.attnum > 0
          AND NOT a.attisdropped
          AND permiso.grantee = 0
    ) THEN
        RAISE EXCEPTION
            'PUBLIC conserva privilegios sobre contrato_vectorial.';
    END IF;

    IF EXISTS (
        SELECT 1
        FROM pg_class
        WHERE oid = 'public.contrato_vectorial'::regclass
          AND (relrowsecurity OR relforcerowsecurity)
    ) OR EXISTS (
        SELECT 1
        FROM pg_policy
        WHERE polrelid = 'public.contrato_vectorial'::regclass
    ) THEN
        RAISE EXCEPTION
            'contrato_vectorial no debe tener RLS ni políticas.';
    END IF;

    IF EXISTS (
        SELECT 1
        FROM pg_class AS c
        JOIN pg_namespace AS n ON n.oid = c.relnamespace
        CROSS JOIN LATERAL aclexplode(c.relacl) AS permiso
        WHERE n.nspname = 'public'
          AND c.relkind = 'S'
          AND c.relname IN ('empresas_id_seq', 'fragmentos_id_seq')
          AND (
              permiso.grantee = 0
              OR permiso.grantee IN (
                  SELECT oid
                  FROM pg_roles
                  WHERE rolname IN ('rag_empresa_1', 'rag_empresa_2', 'rag_empresa_3')
              )
          )
    ) THEN
        RAISE EXCEPTION
            'PUBLIC o un rol de empresa conserva permisos sobre una secuencia.';
    END IF;
END
$$;

COMMIT;

-- Verificación de solo lectura. No muestra contraseñas, filas ni secretos.
SELECT current_database() AS base_activa;

SELECT c.relname AS tabla, a.attname AS columna,
       format_type(a.atttypid, a.atttypmod) AS tipo
FROM pg_class AS c
JOIN pg_namespace AS n ON n.oid = c.relnamespace
JOIN pg_attribute AS a ON a.attrelid = c.oid
WHERE n.nspname = 'public'
  AND c.relname IN ('empresas', 'documentos', 'fragmentos')
  AND a.attnum > 0
  AND NOT a.attisdropped
  AND (
      a.attname IN (
          'id', 'empresa_id', 'documento_id', 'chunk_id', 'embedding',
          'formato', 'origen', 'sha256', 'numero_paginas'
      )
  )
ORDER BY c.relname, a.attnum;

SELECT conrelid::regclass AS tabla, conname, contype,
       pg_get_constraintdef(oid) AS definicion
FROM pg_constraint
WHERE conrelid IN (
    'public.empresas'::regclass,
    'public.documentos'::regclass,
    'public.fragmentos'::regclass
)
  AND contype IN ('p', 'f', 'u')
ORDER BY conrelid::regclass::text, conname;

SELECT attname, format_type(atttypid, atttypmod) AS tipo
FROM pg_attribute
WHERE attrelid = 'public.fragmentos'::regclass
  AND attname = 'embedding';

SELECT tablename, indexname, indexdef
FROM pg_indexes
WHERE schemaname = 'public'
  AND tablename IN ('empresas', 'documentos', 'fragmentos', 'contrato_vectorial')
ORDER BY tablename, indexname;

SELECT rolname, rolsuper, rolcreatedb, rolcreaterole, rolreplication,
       rolbypassrls, rolcanlogin, rolinherit
FROM pg_roles
WHERE rolname IN ('rag_empresa_1', 'rag_empresa_2', 'rag_empresa_3')
ORDER BY rolname;

SELECT c.relname, c.relrowsecurity, c.relforcerowsecurity
FROM pg_class AS c
JOIN pg_namespace AS n ON n.oid = c.relnamespace
WHERE n.nspname = 'public'
  AND c.relname IN ('documentos', 'fragmentos', 'contrato_vectorial')
ORDER BY c.relname;

SELECT c.relname AS tabla,
       pol.polname,
       pol.polcmd,
       pol.polpermissive,
       pg_get_expr(pol.polqual, pol.polrelid) AS using_expr,
       pol.polroles::regrole[] AS roles
FROM pg_policy AS pol
JOIN pg_class AS c ON c.oid = pol.polrelid
WHERE pol.polrelid IN (
    'public.documentos'::regclass,
    'public.fragmentos'::regclass
)
ORDER BY c.relname, pol.polname;

SELECT grantee, table_name, privilege_type
FROM information_schema.role_table_grants
WHERE table_schema = 'public'
  AND table_name IN ('empresas', 'documentos', 'fragmentos', 'contrato_vectorial')
  AND grantee IN ('PUBLIC', 'rag_empresa_1', 'rag_empresa_2', 'rag_empresa_3')
ORDER BY table_name, grantee, privilege_type;

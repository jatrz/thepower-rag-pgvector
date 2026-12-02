-- Habilita pgvector en la base de datos actual.
-- Ejecutar con psql, conectado a rag_corrective. ON_ERROR_STOP impide continuar
-- si la guarda rechaza otra base.
-- IF NOT EXISTS hace la instrucción idempotente: si la extensión ya está
-- instalada, PostgreSQL no devuelve error al ejecutar el script de nuevo.

\set ON_ERROR_STOP on

-- Aborta antes de crear la extensión si la base activa no es rag_corrective.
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
END
$$;

CREATE EXTENSION IF NOT EXISTS vector;

-- Comprueba que la extensión quedó registrada y muestra su versión.
-- Es una consulta de verificación: no modifica datos y puede repetirse.
SELECT extname, extversion
FROM pg_extension
WHERE extname = 'vector';

-- The API server owns access to these tables. Do not expose them via PostgREST.
DO $$
DECLARE
    table_name text;
    role_name text;
BEGIN
    FOREACH table_name IN ARRAY ARRAY['documents', 'ingestion_jobs', 'query_log', 'users', 'sourciq_chunks']
    LOOP
        EXECUTE format('ALTER TABLE public.%I ENABLE ROW LEVEL SECURITY', table_name);
        EXECUTE format('REVOKE ALL ON public.%I FROM PUBLIC', table_name);
        FOR role_name IN SELECT rolname FROM pg_roles WHERE rolname IN ('anon', 'authenticated')
        LOOP
            EXECUTE format('REVOKE ALL ON public.%I FROM %I', table_name, role_name);
        END LOOP;
    END LOOP;
END;
$$;

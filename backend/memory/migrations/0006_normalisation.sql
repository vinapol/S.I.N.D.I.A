-- Migration 0006 — normalisation canonique des symboles de relations
-- Accents et casse : toute colonne de symbole est réécrite sans accents ni
-- majuscules (lower + translittération), puis les doublons créés par la
-- normalisation sont fusionnés (le plus ancien gagne, via ctid).
-- Le code applicatif applique la même règle via core.relations_store.norm_symbol
-- (qui ajoute en plus des règles de pluriel naïves, hors portée SQL ici).
--
-- NB : ne pas étendre unaccent (extension indisponible sur cette instance).

CREATE OR REPLACE FUNCTION norm_symbol_sql(s TEXT) RETURNS TEXT AS $$
BEGIN
    IF s IS NULL THEN RETURN NULL; END IF;
    RETURN lower(translate(s,
        'àáâãäåéèêëìíîïòóôõöùúûüçñ',
        'aaaaaaeeeeiiiiooooouuuucn'));
END;
$$ LANGUAGE plpgsql IMMUTABLE;

-- relations : tables et colonnes de symboles concernées
DO $$
DECLARE
    t TEXT;
    cols TEXT[];
    c TEXT;
BEGIN
    FOREACH t IN ARRAY ARRAY[
        'relation_subsets', 'relation_instances', 'relation_set_ops',
        'relation_decls', 'relation_pairs', 'relation_negatives',
        'relation_rules', 'relation_tool_triggers', 'relation_candidates'
    ] LOOP
        CASE t
            WHEN 'relation_subsets' THEN cols := ARRAY['child', 'parent'];
            WHEN 'relation_instances' THEN cols := ARRAY['element', 'set_name'];
            WHEN 'relation_set_ops' THEN cols := ARRAY['result', 'left_set', 'right_set'];
            WHEN 'relation_decls' THEN cols := ARRAY['name', 'domain', 'codomain'];
            WHEN 'relation_pairs' THEN cols := ARRAY['rel_name', 'left_el', 'right_el'];
            WHEN 'relation_negatives' THEN cols := ARRAY['left_el', 'right_el'];
            WHEN 'relation_rules' THEN cols := ARRAY['condition', 'conclusion', 'exception'];
            WHEN 'relation_tool_triggers' THEN cols := ARRAY['condition'];
            WHEN 'relation_candidates' THEN cols := ARRAY['gauche', 'droite'];
        END CASE;

        FOREACH c IN ARRAY cols LOOP
            EXECUTE format('UPDATE %I SET %I = norm_symbol_sql(%I) WHERE %I IS NOT NULL AND %I <> norm_symbol_sql(%I)',
                           t, c, c, c, c, c);
        END LOOP;
    END LOOP;
END $$;

-- fusion des doublons induits par la normalisation (mêmes colonnes de symboles)
DO $$
DECLARE
    t TEXT;
    cols TEXT[];
    match_conds TEXT;
    dupes BOOLEAN;
BEGIN
    FOREACH t IN ARRAY ARRAY[
        'relation_subsets', 'relation_instances', 'relation_set_ops',
        'relation_decls', 'relation_pairs', 'relation_negatives',
        'relation_rules', 'relation_tool_triggers', 'relation_candidates'
    ] LOOP
        CASE t
            WHEN 'relation_subsets' THEN cols := ARRAY['child', 'parent'];
            WHEN 'relation_instances' THEN cols := ARRAY['element', 'set_name'];
            WHEN 'relation_set_ops' THEN cols := ARRAY['result', 'left_set', 'right_set'];
            WHEN 'relation_decls' THEN cols := ARRAY['name', 'domain', 'codomain'];
            WHEN 'relation_pairs' THEN cols := ARRAY['rel_name', 'left_el', 'right_el'];
            WHEN 'relation_negatives' THEN cols := ARRAY['left_el', 'right_el'];
            WHEN 'relation_rules' THEN cols := ARRAY['condition', 'conclusion', 'exception'];
            WHEN 'relation_tool_triggers' THEN cols := ARRAY['condition'];
            WHEN 'relation_candidates' THEN cols := ARRAY['gauche', 'droite'];
        END CASE;

        SELECT bool_and(x) INTO dupes FROM (
            SELECT (SELECT to_regclass(format('%I', t)) IS NOT NULL) x
        ) q;

        match_conds := (
            SELECT string_agg(format('a.%I = b.%I', c, c), ' AND ')
            FROM unnest(cols) AS c
        );

        -- supprimer les doublons exacts post-normalisation (le plus ancien gagne)
        EXECUTE format(
            'DELETE FROM %I a USING %I b WHERE a.user_id = b.user_id AND %s AND a.ctid > b.ctid',
            t, t, match_conds
        );
    END LOOP;
END $$;

DROP FUNCTION norm_symbol_sql(TEXT);

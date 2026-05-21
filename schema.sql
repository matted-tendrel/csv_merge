-- ============================================================
-- Peruvian university enrollment statistics — database schema
-- ============================================================
-- Creates the `matriculas` schema with 13 tables (6 dimensions,
-- 7 fact/stats), full PK/FK integrity, and loads CSVs from
-- ./tables_clean/ via \copy.
--
-- Run from /Users/matias/Tendrel/csv_merge/ :
--     psql "<connection-string>" -f schema.sql
--
-- For Supabase: paste this entire file into the SQL Editor and
-- run, then upload the CSVs separately via the Table Editor's
-- "Import data" — \copy only works via psql, NOT the SQL Editor.
-- If you have psql installed locally, just point it at your
-- Supabase connection string (Project Settings -> Database ->
-- Connection string).
--
-- Requires Postgres 15+ (uses UNIQUE NULLS NOT DISTINCT).
-- Supabase is on 15+, so this works there.
-- ============================================================

BEGIN;

DROP SCHEMA IF EXISTS matriculas CASCADE;
CREATE SCHEMA matriculas;
SET search_path TO matriculas;

-- ============================================================
-- Tier 1: independent dimensions
-- ============================================================

CREATE TABLE universities (
    codigo_inei         text PRIMARY KEY,
    nombre_entidad      text NOT NULL,
    tipo_entidad        text,
    tipo_gestion        text,
    tipo_constitucion   text,
    licencia            text
);

CREATE TABLE periods (
    periodo_estandarizado   text PRIMARY KEY,
    periodo_lectivo         text,
    fecha_inicio_periodo    date,
    fecha_fin_periodo       date
);

CREATE TABLE career_groups_broad (
    codigo_grupo_1   text PRIMARY KEY,
    nombre_grupo_1   text NOT NULL
);

CREATE TABLE career_groups_narrow (
    codigo_grupo_3   text PRIMARY KEY,
    nombre_grupo_3   text NOT NULL
);

-- ============================================================
-- Tier 2: dimensions with FKs into Tier 1
-- ============================================================

CREATE TABLE campuses (
    codigo_inei                 text NOT NULL REFERENCES universities,
    codigo_local                text NOT NULL,
    es_local_principal          text,
    departamento_local          text,
    provincia_local             text,
    distrito_local              text,
    codigo_ubigeo_inei_local    text,
    PRIMARY KEY (codigo_inei, codigo_local)
);

CREATE TABLE programs (
    codigo_inei             text NOT NULL REFERENCES universities,
    codigo_siu_programa     text NOT NULL,
    nombre_programa         text,
    nivel_academico         text,
    codigo_grupo_1          text NOT NULL REFERENCES career_groups_broad,
    codigo_grupo_3          text NOT NULL REFERENCES career_groups_narrow,
    nombre_grupo_1          text,
    nombre_grupo_3          text,
    PRIMARY KEY (codigo_inei, codigo_siu_programa)
);

-- ============================================================
-- Tier 3: stats / fact tables
-- ============================================================

-- Composite-PK stats: all key columns are guaranteed non-null
CREATE TABLE stats_enrollment_by_uni_period (
    codigo_inei             text NOT NULL REFERENCES universities,
    periodo_estandarizado   text NOT NULL REFERENCES periods,
    count                   integer NOT NULL,
    PRIMARY KEY (codigo_inei, periodo_estandarizado)
);

CREATE TABLE stats_enrollment_by_program_period (
    codigo_inei             text NOT NULL,
    codigo_siu_programa     text NOT NULL,
    periodo_estandarizado   text NOT NULL REFERENCES periods,
    count                   integer NOT NULL,
    PRIMARY KEY (codigo_inei, codigo_siu_programa, periodo_estandarizado),
    FOREIGN KEY (codigo_inei, codigo_siu_programa)
        REFERENCES programs (codigo_inei, codigo_siu_programa)
);

CREATE TABLE stats_enrollment_by_career_group_period (
    codigo_grupo_3          text NOT NULL REFERENCES career_groups_narrow,
    periodo_estandarizado   text NOT NULL REFERENCES periods,
    count                   integer NOT NULL,
    PRIMARY KEY (codigo_grupo_3, periodo_estandarizado)
);

CREATE TABLE stats_demographics_by_uni_period (
    codigo_inei             text NOT NULL REFERENCES universities,
    periodo_estandarizado   text NOT NULL REFERENCES periods,
    sexo                    text NOT NULL,
    age_bucket              text NOT NULL,
    count                   integer NOT NULL,
    PRIMARY KEY (codigo_inei, periodo_estandarizado, sexo, age_bucket)
);

-- Surrogate-PK stats: one or more dimension columns are nullable
-- (nacionalidad / cert_gravedad / departamento_nacimiento can be
-- "unknown"). The UNIQUE NULLS NOT DISTINCT constraint still
-- prevents accidental duplicate aggregations.
CREATE TABLE stats_nationality_by_uni_period (
    id                      bigserial PRIMARY KEY,
    codigo_inei             text NOT NULL REFERENCES universities,
    periodo_estandarizado   text NOT NULL REFERENCES periods,
    nacionalidad            text,
    count                   integer NOT NULL,
    UNIQUE NULLS NOT DISTINCT (codigo_inei, periodo_estandarizado, nacionalidad)
);

CREATE TABLE stats_origin_by_campus_period (
    id                          bigserial PRIMARY KEY,
    codigo_inei                 text NOT NULL,
    codigo_local                text NOT NULL,
    periodo_estandarizado       text NOT NULL REFERENCES periods,
    departamento_nacimiento     text,
    count                       integer NOT NULL,
    FOREIGN KEY (codigo_inei, codigo_local)
        REFERENCES campuses (codigo_inei, codigo_local),
    UNIQUE NULLS NOT DISTINCT (codigo_inei, codigo_local, periodo_estandarizado, departamento_nacimiento)
);

CREATE TABLE stats_disability_by_uni_period (
    id                      bigserial PRIMARY KEY,
    codigo_inei             text NOT NULL REFERENCES universities,
    periodo_estandarizado   text NOT NULL REFERENCES periods,
    has_disability          text NOT NULL,
    cert_gravedad           text,
    count                   integer NOT NULL,
    UNIQUE NULLS NOT DISTINCT (codigo_inei, periodo_estandarizado, has_disability, cert_gravedad)
);

-- ============================================================
-- Load CSVs via \copy (psql meta-command — runs client-side,
-- so file paths are local to wherever you invoke psql).
-- Run psql from /Users/matias/Tendrel/csv_merge/ .
-- ============================================================

-- Tier 1
\copy matriculas.universities          (codigo_inei, nombre_entidad, tipo_entidad, tipo_gestion, tipo_constitucion, licencia) FROM 'tables_clean/universities.csv' WITH (FORMAT csv, HEADER true, NULL '');
\copy matriculas.periods               (periodo_estandarizado, periodo_lectivo, fecha_inicio_periodo, fecha_fin_periodo) FROM 'tables_clean/periods.csv' WITH (FORMAT csv, HEADER true, NULL '');
\copy matriculas.career_groups_broad   (codigo_grupo_1, nombre_grupo_1) FROM 'tables_clean/career_groups_broad.csv' WITH (FORMAT csv, HEADER true, NULL '');
\copy matriculas.career_groups_narrow  (codigo_grupo_3, nombre_grupo_3) FROM 'tables_clean/career_groups_narrow.csv' WITH (FORMAT csv, HEADER true, NULL '');

-- Tier 2
\copy matriculas.campuses (codigo_inei, codigo_local, es_local_principal, departamento_local, provincia_local, distrito_local, codigo_ubigeo_inei_local) FROM 'tables_clean/campuses.csv' WITH (FORMAT csv, HEADER true, NULL '');
\copy matriculas.programs (codigo_inei, codigo_siu_programa, nombre_programa, nivel_academico, codigo_grupo_1, codigo_grupo_3, nombre_grupo_1, nombre_grupo_3) FROM 'tables_clean/programs.csv' WITH (FORMAT csv, HEADER true, NULL '');

-- Tier 3 (order within tier doesn't matter)
\copy matriculas.stats_enrollment_by_uni_period          (codigo_inei, periodo_estandarizado, count) FROM 'tables_clean/stats_enrollment_by_uni_period.csv' WITH (FORMAT csv, HEADER true, NULL '');
\copy matriculas.stats_enrollment_by_program_period      (codigo_inei, codigo_siu_programa, periodo_estandarizado, count) FROM 'tables_clean/stats_enrollment_by_program_period.csv' WITH (FORMAT csv, HEADER true, NULL '');
\copy matriculas.stats_enrollment_by_career_group_period (codigo_grupo_3, periodo_estandarizado, count) FROM 'tables_clean/stats_enrollment_by_career_group_period.csv' WITH (FORMAT csv, HEADER true, NULL '');
\copy matriculas.stats_demographics_by_uni_period        (codigo_inei, periodo_estandarizado, sexo, age_bucket, count) FROM 'tables_clean/stats_demographics_by_uni_period.csv' WITH (FORMAT csv, HEADER true, NULL '');
\copy matriculas.stats_nationality_by_uni_period         (codigo_inei, periodo_estandarizado, nacionalidad, count) FROM 'tables_clean/stats_nationality_by_uni_period.csv' WITH (FORMAT csv, HEADER true, NULL '');
\copy matriculas.stats_origin_by_campus_period           (codigo_inei, codigo_local, periodo_estandarizado, departamento_nacimiento, count) FROM 'tables_clean/stats_origin_by_campus_period.csv' WITH (FORMAT csv, HEADER true, NULL '');
\copy matriculas.stats_disability_by_uni_period          (codigo_inei, periodo_estandarizado, has_disability, cert_gravedad, count) FROM 'tables_clean/stats_disability_by_uni_period.csv' WITH (FORMAT csv, HEADER true, NULL '');

-- ============================================================
-- Useful indexes for analytics queries
-- ============================================================

CREATE INDEX ON campuses (departamento_local);
CREATE INDEX ON programs (codigo_grupo_3);
CREATE INDEX ON programs (codigo_grupo_1);
CREATE INDEX ON stats_enrollment_by_program_period (periodo_estandarizado);
CREATE INDEX ON stats_origin_by_campus_period (departamento_nacimiento);

-- ============================================================
-- Sanity check counts
-- ============================================================

SELECT 'universities' AS table, count(*) FROM universities
UNION ALL SELECT 'periods', count(*) FROM periods
UNION ALL SELECT 'career_groups_broad', count(*) FROM career_groups_broad
UNION ALL SELECT 'career_groups_narrow', count(*) FROM career_groups_narrow
UNION ALL SELECT 'campuses', count(*) FROM campuses
UNION ALL SELECT 'programs', count(*) FROM programs
UNION ALL SELECT 'stats_enrollment_by_uni_period', count(*) FROM stats_enrollment_by_uni_period
UNION ALL SELECT 'stats_enrollment_by_program_period', count(*) FROM stats_enrollment_by_program_period
UNION ALL SELECT 'stats_enrollment_by_career_group_period', count(*) FROM stats_enrollment_by_career_group_period
UNION ALL SELECT 'stats_demographics_by_uni_period', count(*) FROM stats_demographics_by_uni_period
UNION ALL SELECT 'stats_nationality_by_uni_period', count(*) FROM stats_nationality_by_uni_period
UNION ALL SELECT 'stats_origin_by_campus_period', count(*) FROM stats_origin_by_campus_period
UNION ALL SELECT 'stats_disability_by_uni_period', count(*) FROM stats_disability_by_uni_period
ORDER BY 1;

COMMIT;

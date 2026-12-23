-- Executado apenas na primeira inicialização do volume do Postgres.
-- Habilita as extensões no banco principal e cria o banco de testes com as mesmas extensões.
CREATE EXTENSION IF NOT EXISTS vector;
CREATE EXTENSION IF NOT EXISTS unaccent;

CREATE DATABASE radar_test;
\connect radar_test
CREATE EXTENSION IF NOT EXISTS vector;
CREATE EXTENSION IF NOT EXISTS unaccent;

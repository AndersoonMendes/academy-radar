# Postgres 16 + pgvector com os scripts de inicialização embutidos.
# (Embutir em vez de montar evita depender da integração WSL do Docker Desktop.)
FROM pgvector/pgvector:pg16
COPY init/ /docker-entrypoint-initdb.d/

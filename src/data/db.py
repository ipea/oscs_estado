"""Acesso seguro ao banco de dados do Atlas do Estado Brasileiro.

Credenciais são carregadas de variáveis de ambiente (arquivo .env na raiz do
projeto). Nenhuma credencial é armazenada no código-fonte.

Uso típico::

    from src.data.db import query, db_cursor

    df = query("SELECT * FROM vinculos_v6.tb_vinculos_2018 LIMIT 10")

    with db_cursor() as cur:
        cur.execute("SELECT count(*) FROM public.tb_cbo")
        print(cur.fetchone()[0])
"""

from __future__ import annotations

import os
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator

import pandas as pd
import psycopg2
from dotenv import load_dotenv

_PROJETO_RAIZ = Path(__file__).resolve().parents[2]
load_dotenv(_PROJETO_RAIZ / ".env")

DB_HOST = os.getenv("DB_HOST", "psql10-df")
DB_PORT = os.getenv("DB_PORT", "5432")
DB_NAME = os.getenv("DB_NAME", "rais_2019")
DB_USER = os.getenv("DB_USER", "")
DB_PASSWORD = os.getenv("DB_PASSWORD", "")


def get_connection():
    """Retorna uma conexão psycopg2 com o banco configurado via .env."""
    return psycopg2.connect(
        host=DB_HOST,
        port=DB_PORT,
        dbname=DB_NAME,
        user=DB_USER,
        password=DB_PASSWORD,
    )


@contextmanager
def db_cursor() -> Iterator:
    """Context manager que abre conexão e cursor, fechando ambos ao final."""
    conn = get_connection()
    try:
        cur = conn.cursor()
        try:
            yield cur
        finally:
            cur.close()
    finally:
        conn.close()


def query(sql: str, params: dict | tuple | None = None) -> pd.DataFrame:
    """Executa uma consulta SQL e retorna o resultado como DataFrame."""
    with db_cursor() as cur:
        cur.execute(sql, params)
        colunas = [d[0] for d in cur.description] if cur.description else []
        dados = cur.fetchall()
    return pd.DataFrame(dados, columns=colunas)


def query_rows(sql: str, params: dict | tuple | None = None) -> list[tuple]:
    """Executa uma consulta e retorna lista de tuplas (sem carregar em pandas)."""
    with db_cursor() as cur:
        cur.execute(sql, params)
        return cur.fetchall()


def list_schemas() -> pd.DataFrame:
    """Lista os schemas do banco (excluindo schemas internos do PostgreSQL)."""
    return query(
        """
        SELECT schema_name
        FROM information_schema.schemata
        WHERE schema_name NOT IN ('pg_catalog', 'information_schema', 'pg_toast')
        ORDER BY schema_name
        """
    )


def list_tables(schema: str) -> pd.DataFrame:
    """Lista as tabelas de um schema, com contagem aproximada de linhas."""
    return query(
        """
        SELECT table_name
        FROM information_schema.tables
        WHERE table_schema = %s
          AND table_type = 'BASE TABLE'
        ORDER BY table_name
        """,
        (schema,),
    )


def describe_table(schema: str, table: str) -> pd.DataFrame:
    """Descreve as colunas de uma tabela (nome, tipo, nulabilidade)."""
    return query(
        """
        SELECT column_name, data_type, is_nullable, character_maximum_length
        FROM information_schema.columns
        WHERE table_schema = %s AND table_name = %s
        ORDER BY ordinal_position
        """,
        (schema, table),
    )


def table_count(schema: str, table: str) -> int:
    """Retorna o número total de linhas de uma tabela."""
    with db_cursor() as cur:
        cur.execute(f'SELECT count(*) FROM "{schema}"."{table}"')
        return cur.fetchone()[0]


if __name__ == "__main__":
    print(f"Conectando a {DB_HOST}:{DB_PORT}/{DB_NAME} como {DB_USER}...")
    try:
        with db_cursor() as cur:
            cur.execute("SELECT current_database(), current_user, version()")
            row = cur.fetchone()
        print(f"Banco: {row[0]}")
        print(f"Usuário: {row[1]}")
        print(f"Versão: {row[2]}")
        print("\nSchemas disponíveis:")
        print(list_schemas().to_string(index=False))
    except Exception as e:
        print(f"Erro de conexão: {e}")

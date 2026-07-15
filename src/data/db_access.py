"""Exemplo de acesso ao banco usando o módulo seguro src.data.db.

Substitui a versão anterior que continha credenciais em texto plano.
Executar:  python -m src.data.db_access
"""

from src.data.db import db_cursor


def main():
    with db_cursor() as cur:
        cur.execute("SELECT * FROM vinculos_v6.tb_vinculos_2018 LIMIT 100")
        sample = cur.fetchall()
        cur.execute("SELECT * FROM public.tb_cbo LIMIT 10")
        cbos = cur.fetchall()

    print("--- amostra tb_vinculos_2018 ---")
    for row in sample:
        print(row)
    print("--- tb_cbo ---")
    for row in cbos:
        print(row)


if __name__ == "__main__":
    main()

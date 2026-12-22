"""Onde ficam guardados os lançamentos e o que se aprende de cada fornecedor.

Com a variável DATABASE_URL definida usa PostgreSQL (armazem_pg.py). Sem ela usa ficheiros JSON
na pasta dados/ (armazem_json.py), só para experimentar no próprio computador.
"""

from __future__ import annotations

import os

from . import armazem_json, armazem_pg


def usa_postgres() -> bool:
    return bool(os.environ.get("DATABASE_URL"))


def _onde():
    return armazem_pg if usa_postgres() else armazem_json


def preparar() -> None:
    if usa_postgres():
        armazem_pg.preparar(os.environ["DATABASE_URL"])


def fechar() -> None:
    armazem_pg.fechar()


def verificar() -> None:
    if usa_postgres():
        armazem_pg.verificar()


def perfil_fornecedor(entidade: str, nif: str) -> dict | None:
    return _onde().perfil_fornecedor(entidade, nif)


def regra_cc(entidade: str, nif: str) -> dict | None:
    return _onde().regra_cc(entidade, nif)


def ja_lancado(entidade: str, chave: str) -> dict | None:
    return _onde().ja_lancado(entidade, chave)


def confirmar(entidade: str, chave: str, fornecedor: dict, lancamento: dict, utilizador: str,
              dados: dict | None = None) -> dict:
    """Grava o lançamento e atualiza o perfil do fornecedor. Lança JaLancado se o documento já existir."""
    return _onde().confirmar(entidade, chave, fornecedor, lancamento, utilizador, dados)


def anular(entidade: str, chave: str, utilizador: str) -> bool:
    return _onde().anular(entidade, chave, utilizador)


def listar_faturas() -> list[dict]:
    return _onde().listar_faturas()


def listar_fornecedores() -> list[dict]:
    return _onde().listar_fornecedores()

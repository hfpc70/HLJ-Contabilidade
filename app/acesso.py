"""Palavra-passe de entrada, para o servidor poder estar na internet.

HLJ_UTILIZADORES = "ana:palavra-passe-longa;rui:outra-palavra-passe"
O nome de quem entra fica registado em cada lançamento.
"""

from __future__ import annotations

import base64
import binascii
import os
import secrets

from fastapi import Request
from fastapi.responses import JSONResponse

MINIMO = 12


def _utilizadores() -> dict[str, str]:
    pares = (p.strip().partition(":") for p in os.environ.get("HLJ_UTILIZADORES", "").split(";") if p.strip())
    return {nome.strip(): palavra.strip() for nome, _, palavra in pares}


def confirmar_configuracao() -> None:
    """Impede o arranque com a base de dados real aberta a qualquer pessoa."""
    utilizadores = _utilizadores()
    if os.environ.get("DATABASE_URL") and not utilizadores:
        raise RuntimeError("Com DATABASE_URL é obrigatório definir HLJ_UTILIZADORES (nome:palavra-passe;...).")
    if any(not nome or len(palavra) < MINIMO for nome, palavra in utilizadores.items()):
        raise RuntimeError(f"Em HLJ_UTILIZADORES, cada palavra-passe precisa de pelo menos {MINIMO} caracteres.")


def _quem(cabecalho: str, utilizadores: dict[str, str]) -> str | None:
    tipo, _, valor = cabecalho.partition(" ")
    if tipo.lower() != "basic":
        return None
    try:
        nome, _, palavra = base64.b64decode(valor, validate=True).decode("utf-8").partition(":")
    except (binascii.Error, UnicodeDecodeError):
        return None
    certa = secrets.compare_digest(palavra.encode(), utilizadores.get(nome, "").encode())
    return nome if certa and nome in utilizadores else None


async def pedir_palavra_passe(request: Request, seguinte):
    request.state.utilizador = ""
    # O navegador envia a palavra-passe sozinho; não aceitar gravações pedidas por outros sites.
    if request.method == "POST" and request.headers.get("sec-fetch-site") in ("cross-site", "same-site"):
        return JSONResponse({"detail": "Pedido recusado."}, 403)
    utilizadores = _utilizadores()
    if utilizadores and request.url.path != "/saude":
        nome = _quem(request.headers.get("authorization", ""), utilizadores)
        if nome is None:
            return JSONResponse({"detail": "Entre com o seu utilizador e palavra-passe."}, 401,
                                {"WWW-Authenticate": 'Basic realm="HLJ Contabilidade", charset="UTF-8"'})
        request.state.utilizador = nome
    return await seguinte(request)

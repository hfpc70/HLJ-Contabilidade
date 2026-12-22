"""Armazenamento simples em ficheiros JSON (só para o protótipo; a versão real usa PostgreSQL).

Guarda, por empresa (NIF da entidade):
- o perfil aprendido de cada fornecedor (conta de gasto, % de IVA dedutível, nome);
- os lançamentos confirmados, para deteção de duplicados e pista de auditoria.
"""

from __future__ import annotations

import json
import os
import threading
from datetime import datetime, timezone
from pathlib import Path

PASTA = Path(os.environ.get("HLJ_PASTA_DADOS", Path(__file__).resolve().parent.parent / "dados"))
_trinco = threading.Lock()


def _ficheiro(nome: str) -> Path:
    PASTA.mkdir(parents=True, exist_ok=True)
    return PASTA / nome


def _ler(nome: str) -> dict:
    f = _ficheiro(nome)
    if not f.exists():
        return {}
    return json.loads(f.read_text(encoding="utf-8"))


def _gravar(nome: str, dados: dict) -> None:
    f = _ficheiro(nome)
    tmp = f.with_suffix(".tmp")
    tmp.write_text(json.dumps(dados, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(f)


def perfil_fornecedor(entidade: str, nif: str) -> dict | None:
    return _ler("fornecedores.json").get(entidade or "-", {}).get(nif)


def regra_cc(entidade: str, nif: str) -> dict | None:
    """Regras definidas pelo contabilista em dados/regras.json: {entidade: {nif: {conta, deducao}}}."""
    return _ler("regras.json").get(entidade or "-", {}).get(nif)


def ja_lancado(entidade: str, chave: str) -> dict | None:
    return _ler("lancamentos.json").get(entidade or "-", {}).get(chave)


def confirmar(entidade: str, chave: str, fornecedor: dict, lancamento: dict, utilizador: str) -> dict:
    """Grava o lançamento confirmado e atualiza o perfil do fornecedor (aprendizagem)."""
    entidade = entidade or "-"
    agora = datetime.now(timezone.utc).isoformat(timespec="seconds")
    with _trinco:
        lanc = _ler("lancamentos.json")
        registo = {**lancamento, "confirmado_por": utilizador, "confirmado_em": agora}
        lanc.setdefault(entidade, {})[chave] = registo
        _gravar("lancamentos.json", lanc)

        forn = _ler("fornecedores.json")
        nif = fornecedor["nif"]
        atual = forn.setdefault(entidade, {}).get(nif, {"vezes": 0})
        atual.update({
            "nome": fornecedor.get("nome") or atual.get("nome", ""),
            "conta_gasto": fornecedor["conta_gasto"],
            "deducao_iva": fornecedor["deducao_iva"],
            "vezes": atual.get("vezes", 0) + 1,
            "atualizado_em": agora,
        })
        forn[entidade][nif] = atual
        _gravar("fornecedores.json", forn)
    return registo

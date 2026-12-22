"""Armazenamento em PostgreSQL. As tabelas estão em esquema.sql."""

from __future__ import annotations

from datetime import date
from pathlib import Path

from psycopg.errors import UniqueViolation
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb
from psycopg_pool import ConnectionPool

from .modelo import JaLancado

ESQUEMA = Path(__file__).with_name("esquema.sql")
_ligacoes: ConnectionPool | None = None


def preparar(url: str) -> None:
    """Liga à base de dados e cria as tabelas que faltarem."""
    global _ligacoes
    fechar()
    ligacoes = ConnectionPool(url, min_size=1, max_size=5, open=False, check=ConnectionPool.check_connection,
                              kwargs={"row_factory": dict_row})
    try:
        ligacoes.open(wait=True, timeout=30)
        with ligacoes.connection() as c:
            c.execute("SELECT pg_advisory_xact_lock(4850)")  # dois arranques ao mesmo tempo não se atropelam
            c.execute(ESQUEMA.read_text(encoding="utf-8"))
    except BaseException:
        ligacoes.close()
        raise
    _ligacoes = ligacoes


def fechar() -> None:
    global _ligacoes
    if _ligacoes:
        _ligacoes.close()
        _ligacoes = None


def ligacao():
    """Uma ligação em transação: grava tudo no fim ou, havendo erro, não grava nada."""
    if _ligacoes is None:
        raise RuntimeError("A base de dados ainda não foi aberta.")
    return _ligacoes.connection()


def verificar() -> None:
    with ligacao() as c:
        c.execute("SELECT 1")


def _um(sql: str, *valores) -> dict | None:
    with ligacao() as c:
        return c.execute(sql, valores).fetchone()


def _iso(momento) -> str:
    return momento.isoformat(timespec="milliseconds")


def _data(texto: str) -> date | None:
    try:
        return date.fromisoformat(texto)
    except ValueError:  # data em falta ou mal lida pela IA; o texto original fica em "dados"
        return None


def perfil_fornecedor(entidade: str, nif: str) -> dict | None:
    return _um("""SELECT f.nome, f.conta_gasto, f.deducao_iva, f.vezes FROM fornecedores f
                  JOIN empresas e ON e.id = f.empresa_id WHERE e.nif = %s AND f.nif = %s""", entidade or "-", nif)


def regra_cc(entidade: str, nif: str) -> dict | None:
    return _um("""SELECT r.conta, r.deducao, r.nota FROM regras r
                  JOIN empresas e ON e.id = r.empresa_id WHERE e.nif = %s AND r.nif = %s""", entidade or "-", nif)


def ja_lancado(entidade: str, chave: str) -> dict | None:
    r = _um("""SELECT f.confirmado_por, f.confirmado_em FROM faturas f JOIN empresas e ON e.id = f.empresa_id
               WHERE e.nif = %s AND f.chave = %s AND f.anulado_em IS NULL""", entidade or "-", chave)
    return r and {**r, "confirmado_em": _iso(r["confirmado_em"])}


def confirmar(entidade: str, chave: str, fornecedor: dict, lancamento: dict, utilizador: str,
              dados: dict | None = None) -> dict:
    dados = dados or {}
    proposta = {k: v for k, v in lancamento.items() if k != "linhas"}
    with ligacao() as c:
        empresa = c.execute("""INSERT INTO empresas (nif) VALUES (%s)
                               ON CONFLICT (nif) DO UPDATE SET nif = excluded.nif RETURNING id""",
                            (entidade or "-",)).fetchone()["id"]
        try:
            fatura = c.execute(
                """INSERT INTO faturas (empresa_id, chave, nif_emitente, tipo_documento, numero, data, total,
                                        dados, proposta, confirmado_por)
                   VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s) RETURNING id, confirmado_em""",
                (empresa, chave, fornecedor["nif"], dados.get("tipo_documento", ""), dados.get("numero", ""),
                 _data(dados.get("data", "")), dados.get("total", "0"), Jsonb(dados), Jsonb(proposta), utilizador),
            ).fetchone()
        except UniqueViolation:
            raise JaLancado(chave) from None
        for ordem, l in enumerate(lancamento.get("linhas", []), 1):
            c.execute("""INSERT INTO linhas_lancamento
                           (fatura_id, ordem, conta, nome_conta, descricao, debito, credito, campo_dp)
                         VALUES (%s, %s, %s, %s, %s, %s, %s, %s)""",
                      (fatura["id"], ordem, l["conta"], l["nome_conta"], l["descricao"],
                       l["debito"], l["credito"], l["campo_dp"]))
        c.execute("""INSERT INTO fornecedores (empresa_id, nif, nome, conta_gasto, deducao_iva)
                     VALUES (%s, %s, %s, %s, %s)
                     ON CONFLICT (empresa_id, nif) DO UPDATE SET
                       nome = coalesce(nullif(excluded.nome, ''), fornecedores.nome),
                       conta_gasto = excluded.conta_gasto, deducao_iva = excluded.deducao_iva,
                       vezes = fornecedores.vezes + 1, atualizado_em = now()""",
                  (empresa, fornecedor["nif"], fornecedor.get("nome") or "",
                   fornecedor["conta_gasto"], fornecedor["deducao_iva"]))
    return {**lancamento, "confirmado_por": utilizador, "confirmado_em": _iso(fatura["confirmado_em"])}


def anular(entidade: str, chave: str, utilizador: str) -> bool:
    """Marca o lançamento como anulado; nada é apagado. Devolve False se não existir."""
    return _um("""UPDATE faturas f SET anulado_em = now(), anulado_por = %s FROM empresas e
                  WHERE e.id = f.empresa_id AND e.nif = %s AND f.chave = %s AND f.anulado_em IS NULL
                  RETURNING f.id""", utilizador, entidade or "-", chave) is not None


def listar_faturas() -> list[dict]:
    with ligacao() as c:
        faturas = c.execute("""SELECT f.id, e.nif AS entidade, f.chave, f.confirmado_por, f.confirmado_em, f.dados, f.proposta
                               FROM faturas f JOIN empresas e ON e.id = f.empresa_id
                               WHERE f.anulado_em IS NULL ORDER BY f.confirmado_em DESC, f.id DESC""").fetchall()
        linhas: dict[int, list] = {}
        for l in c.execute("""SELECT l.* FROM linhas_lancamento l JOIN faturas f ON f.id = l.fatura_id
                              WHERE f.anulado_em IS NULL ORDER BY l.fatura_id, l.ordem"""):
            linhas.setdefault(l.pop("fatura_id"), []).append(
                {**l, "debito": f"{l['debito']:.2f}", "credito": f"{l['credito']:.2f}"})
    for f in faturas:
        f["confirmado_em"] = _iso(f["confirmado_em"])
        f["proposta"]["linhas"] = linhas.get(f.pop("id"), [])
    return faturas


def listar_fornecedores() -> list[dict]:
    with ligacao() as c:
        return c.execute("""SELECT e.nif AS entidade, f.nif, f.nome, f.conta_gasto, f.deducao_iva, f.vezes
                            FROM fornecedores f JOIN empresas e ON e.id = f.empresa_id""").fetchall()

"""Proposta de lançamento contabilístico SNC a partir dos dados de uma fatura de compra."""

from __future__ import annotations

from decimal import ROUND_HALF_UP, Decimal

from . import armazem
from .modelo import NOMES_REGIAO, TAXAS_IVA, ZERO, DadosFatura
from .nif import CONSUMIDOR_FINAL
from .plano_snc import (
    CONTA_FORNECEDOR,
    CONTA_GASTO_OMISSAO,
    CONTA_IVA_LIQUIDADO,
    CONTA_RETENCAO,
    REGRAS_PALAVRAS,
    campo_dp,
    conta_iva_dedutivel,
    nome_conta,
)

CENT = Decimal("0.01")


def escolher_conta(dados: DadosFatura, entidade: str) -> dict:
    """Decide a conta de gasto e a % de IVA dedutível, pela ordem da especificação:
    regras do CC > histórico do fornecedor > palavras-chave no descritivo > conta por omissão."""
    regra = armazem.regra_cc(entidade, dados.nif_emitente)
    if regra:
        return {
            "conta_gasto": regra["conta"], "deducao_iva": int(regra.get("deducao", 100)),
            "origem": "regra do contabilista", "confianca": 0.95, "nota": regra.get("nota", ""),
        }
    perfil = armazem.perfil_fornecedor(entidade, dados.nif_emitente)
    if perfil:
        vezes = perfil.get("vezes", 1)
        return {
            "conta_gasto": perfil["conta_gasto"], "deducao_iva": int(perfil["deducao_iva"]),
            "origem": f"histórico deste fornecedor ({vezes} lançamento{'s' if vezes != 1 else ''})",
            "confianca": min(0.6 + 0.1 * vezes, 0.95), "nota": "",
            "nome": perfil.get("nome", ""),
        }
    texto = f"{dados.descritivo} {dados.nome_emitente}".lower()
    for palavras, conta, deducao, nota in REGRAS_PALAVRAS:
        if any(p in texto for p in palavras):
            return {
                "conta_gasto": conta, "deducao_iva": deducao,
                "origem": "palavra-chave no descritivo", "confianca": 0.6, "nota": nota,
            }
    return {
        "conta_gasto": CONTA_GASTO_OMISSAO, "deducao_iva": 100,
        "origem": "conta por omissão (fornecedor novo, sem descritivo)", "confianca": 0.3,
        "nota": "Fornecedor novo: escolha a conta de gasto; o sistema aprende para as próximas faturas.",
    }


def _linha(conta, debito=ZERO, credito=ZERO, descricao="", iva_campo_dp=""):
    return {
        "conta": conta,
        "nome_conta": nome_conta(conta),
        "descricao": descricao,
        "debito": debito.quantize(CENT),
        "credito": credito.quantize(CENT),
        "campo_dp": iva_campo_dp,
    }


def propor(
    dados: DadosFatura,
    entidade: str = "",
    conta_gasto: str | None = None,
    deducao_iva: int | None = None,
    autoliquidacao: bool = False,
) -> dict:
    """Gera a proposta de lançamento. conta_gasto/deducao_iva permitem ao CC forçar valores."""
    escolha = escolher_conta(dados, entidade)
    if conta_gasto:
        escolha.update(conta_gasto=conta_gasto, origem="escolhido pelo contabilista", confianca=1.0)
    if deducao_iva is not None:
        escolha["deducao_iva"] = int(deducao_iva)
    elif dados.nif_adquirente == CONSUMIDOR_FINAL:
        escolha["deducao_iva"] = 0  # sem NIF do adquirente, o IVA não é dedutível
    conta = escolha["conta_gasto"]
    pct = Decimal(escolha["deducao_iva"]) / 100

    linhas = []
    gasto = ZERO
    for e in dados.espacos:
        regiao = NOMES_REGIAO.get(e.regiao, e.regiao)
        gasto += e.base_isenta
        for escalao in ("reduzida", "intermedia", "normal"):
            base = getattr(e, f"base_{escalao}")
            iva = getattr(e, f"iva_{escalao}")
            if base == 0 and iva == 0:
                continue
            dedutivel = (iva * pct).quantize(CENT, ROUND_HALF_UP)
            gasto += base + (iva - dedutivel)
            if dedutivel:
                taxa = TAXAS_IVA.get(e.regiao, {}).get(escalao)
                rotulo = f"IVA {escalao} {f'{taxa}% ' if taxa is not None else ''}{regiao}"
                if pct < 1:
                    rotulo += f" ({escolha['deducao_iva']}% dedutível)"
                linhas.append(_linha(conta_iva_dedutivel(conta), debito=dedutivel, descricao=rotulo,
                                     iva_campo_dp=campo_dp(conta, escalao)))
    gasto += dados.nao_sujeito

    # Autoliquidação (ex.: serviços intracomunitários): o adquirente liquida e deduz o IVA.
    if autoliquidacao:
        base_auto = sum((e.total_bases for e in dados.espacos), ZERO) + dados.nao_sujeito
        iva_auto = (base_auto * TAXAS_IVA["PT"]["normal"] / 100).quantize(CENT, ROUND_HALF_UP)
        ded_auto = (iva_auto * pct).quantize(CENT, ROUND_HALF_UP)
        gasto += iva_auto - ded_auto
        linhas.append(_linha(conta_iva_dedutivel(conta), debito=ded_auto,
                             descricao="IVA autoliquidado - dedução (campo DP a confirmar)"))
        linhas.append(_linha(CONTA_IVA_LIQUIDADO, credito=iva_auto,
                             descricao="IVA autoliquidado - liquidação (campo DP a confirmar)"))

    linhas.insert(0, _linha(conta, debito=gasto, descricao=dados.descritivo or "Compra"))
    if dados.imposto_selo:
        linhas.append(_linha("6812", debito=dados.imposto_selo, descricao="Imposto do selo"))

    a_pagar = dados.total - dados.retencao
    if dados.retencao:
        linhas.append(_linha(CONTA_RETENCAO, credito=dados.retencao, descricao="Retenção na fonte"))
    nome = dados.nome_emitente or escolha.get("nome", "")
    linhas.append(_linha(CONTA_FORNECEDOR, credito=a_pagar,
                         descricao=f"{nome or 'Fornecedor'} NIF {dados.nif_emitente} - {dados.numero}"))

    # Nota de crédito: inverte débitos e créditos
    if dados.tipo_documento == "NC":
        for l in linhas:
            l["debito"], l["credito"] = l["credito"], l["debito"]

    linhas = [l for l in linhas if l["debito"] or l["credito"]]
    total_d = sum((l["debito"] for l in linhas), ZERO)
    total_c = sum((l["credito"] for l in linhas), ZERO)
    alertas = []
    if total_d != total_c:
        alertas.append({"nivel": "erro",
                        "mensagem": f"O lançamento não está equilibrado: débito {total_d:.2f}, crédito {total_c:.2f}."})
    if escolha.get("nota"):
        alertas.append({"nivel": "aviso", "mensagem": escolha["nota"]})

    return {
        "diario": "Compras",
        "data": dados.data,
        "documento": dados.numero,
        "fornecedor": {"nif": dados.nif_emitente, "nome": nome},
        "conta_gasto": conta,
        "deducao_iva": escolha["deducao_iva"],
        "origem_sugestao": escolha["origem"],
        "confianca": escolha["confianca"],
        "linhas": [{**l, "debito": f"{l['debito']:.2f}", "credito": f"{l['credito']:.2f}"} for l in linhas],
        "total_debito": f"{total_d:.2f}",
        "total_credito": f"{total_c:.2f}",
        "alertas": alertas,
    }

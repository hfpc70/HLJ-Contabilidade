"""Leitura e validação do texto do QR code das faturas portuguesas.

Formato definido pela Portaria 195/2020 e pelas especificações técnicas da AT:
campos "Código:Valor" separados por "*", por exemplo
A:123456789*B:999999990*C:PT*D:FT*E:N*F:20191231*G:FT AB2019/0035*H:CSDF7T5H-0035*I1:PT*...
"""

from __future__ import annotations

from decimal import Decimal, InvalidOperation

from .modelo import TAXAS_IVA, DadosFatura, EspacoFiscal, dec
from .nif import CONSUMIDOR_FINAL, nif_valido

CAMPOS_OBRIGATORIOS = ["A", "B", "C", "D", "E", "F", "G", "H", "I1", "N", "O", "Q", "R"]
TOLERANCIA = Decimal("0.05")  # arredondamentos linha a linha

_SUFIXOS = {
    "2": "base_isenta",
    "3": "base_reduzida",
    "4": "iva_reduzida",
    "5": "base_intermedia",
    "6": "iva_intermedia",
    "7": "base_normal",
    "8": "iva_normal",
}


class QRInvalido(ValueError):
    """O texto não é um QR code de fatura da AT."""


def parece_qr_at(texto: str) -> bool:
    t = (texto or "").strip()
    return t.startswith("A:") and "*B:" in t and "*H:" in t


def separar_campos(texto: str) -> dict[str, str]:
    campos: dict[str, str] = {}
    for parte in texto.strip().split("*"):
        if ":" not in parte:
            continue
        codigo, valor = parte.split(":", 1)
        campos[codigo.strip()] = valor.strip()
    return campos


def ler_qr(texto: str) -> DadosFatura:
    """Converte o texto do QR em DadosFatura. Lança QRInvalido se não for um QR da AT."""
    if not parece_qr_at(texto):
        raise QRInvalido("O texto não tem o formato do QR code das faturas portuguesas.")
    c = separar_campos(texto)
    try:
        espacos = []
        for letra in ("I", "J", "K"):
            regiao = c.get(f"{letra}1")
            if regiao is None:
                continue
            esp = EspacoFiscal(regiao=regiao)
            for sufixo, nome in _SUFIXOS.items():
                setattr(esp, nome, dec(c.get(f"{letra}{sufixo}")))
            espacos.append(esp)

        f = c.get("F", "")
        data = f"{f[0:4]}-{f[4:6]}-{f[6:8]}" if len(f) == 8 and f.isdigit() else f

        return DadosFatura(
            nif_emitente=c.get("A", ""),
            nif_adquirente=c.get("B", ""),
            pais_adquirente=c.get("C", ""),
            tipo_documento=c.get("D", ""),
            estado=c.get("E", ""),
            data=data,
            numero=c.get("G", ""),
            atcud=c.get("H", ""),
            espacos=espacos,
            nao_sujeito=dec(c.get("L")),
            imposto_selo=dec(c.get("M")),
            total_impostos=dec(c.get("N")),
            total=dec(c.get("O")),
            retencao=dec(c.get("P")),
            origem="qr",
            confianca={"todos": 1.0},
            texto_qr=texto.strip(),
        )
    except (InvalidOperation, ValueError) as e:
        raise QRInvalido(f"Valor numérico inválido no QR: {e}") from e


def validar(dados: DadosFatura, nif_entidade: str | None = None, campos: dict | None = None) -> list[dict]:
    """Devolve uma lista de alertas {nivel: erro|aviso, mensagem}. Lista vazia = tudo certo."""
    alertas: list[dict] = []

    def erro(msg):
        alertas.append({"nivel": "erro", "mensagem": msg})

    def aviso(msg):
        alertas.append({"nivel": "aviso", "mensagem": msg})

    if campos is not None:
        em_falta = [k for k in CAMPOS_OBRIGATORIOS if k not in campos]
        if em_falta:
            aviso("Faltam campos obrigatórios no QR: " + ", ".join(em_falta))

    if not nif_valido(dados.nif_emitente):
        erro(f"NIF do fornecedor inválido: {dados.nif_emitente or '(vazio)'}")

    if dados.nif_adquirente == CONSUMIDOR_FINAL:
        erro("A fatura foi emitida a consumidor final (sem NIF). O IVA não é dedutível.")
    elif dados.pais_adquirente in ("", "PT") and not nif_valido(dados.nif_adquirente):
        erro(f"NIF do adquirente inválido: {dados.nif_adquirente or '(vazio)'}")

    if nif_entidade and dados.nif_adquirente and dados.nif_adquirente != CONSUMIDOR_FINAL:
        if dados.nif_adquirente != nif_entidade.strip():
            erro(
                f"A fatura está passada ao NIF {dados.nif_adquirente}, "
                f"que não é o da empresa selecionada ({nif_entidade})."
            )

    if dados.estado == "A":
        erro("O documento está anulado (estado A).")

    if dados.tipo_documento in ("RC", "RG"):
        aviso("É um recibo, não uma fatura. Normalmente não dá origem a lançamento de compra.")

    iva = sum((e.total_iva for e in dados.espacos), Decimal("0"))
    bases = sum((e.total_bases for e in dados.espacos), Decimal("0"))
    if abs(iva + dados.imposto_selo - dados.total_impostos) > TOLERANCIA:
        aviso(
            f"O IVA por taxa ({iva:.2f}) + imposto do selo ({dados.imposto_selo:.2f}) "
            f"não bate com o total de impostos ({dados.total_impostos:.2f})."
        )
    calculado = bases + dados.nao_sujeito + dados.total_impostos
    if abs(calculado - dados.total) > TOLERANCIA:
        aviso(
            f"Bases + não sujeito + impostos = {calculado:.2f}, "
            f"mas o total do documento é {dados.total:.2f}."
        )

    for e in dados.espacos:
        taxas = TAXAS_IVA.get(e.regiao)
        if not taxas:
            continue
        for escalao in ("reduzida", "intermedia", "normal"):
            base = getattr(e, f"base_{escalao}")
            imposto = getattr(e, f"iva_{escalao}")
            if base == 0:
                continue
            esperado = (base * taxas[escalao] / 100).quantize(Decimal("0.01"))
            if abs(esperado - imposto) > max(TOLERANCIA, base * Decimal("0.005")):
                aviso(
                    f"IVA à taxa {escalao} ({e.regiao}) é {imposto:.2f}; "
                    f"a {taxas[escalao]}% sobre {base:.2f} seria {esperado:.2f}."
                )
    return alertas

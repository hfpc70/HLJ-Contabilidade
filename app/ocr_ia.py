"""Leitura de faturas por IA (Claude com visão), para documentos sem QR code
ou para completar o que o QR não traz (nome do fornecedor, descritivo).

Precisa da variável de ambiente ANTHROPIC_API_KEY. Sem ela, esta via fica desligada.
"""

from __future__ import annotations

import base64
import json
import os

from .leitor import eh_pdf
from .modelo import DadosFatura, EspacoFiscal, dec

MODELO = os.environ.get("HLJ_MODELO_IA", "claude-opus-5-5")

_NUM = {"type": "number"}
_ESPACO = {
    "type": "object",
    "additionalProperties": False,
    "properties": {
        "regiao": {"type": "string", "description": "PT, PT-AC, PT-MA, ou código ISO do país"},
        "base_isenta": _NUM,
        "base_reduzida": _NUM,
        "iva_reduzida": _NUM,
        "base_intermedia": _NUM,
        "iva_intermedia": _NUM,
        "base_normal": _NUM,
        "iva_normal": _NUM,
    },
    "required": [
        "regiao", "base_isenta", "base_reduzida", "iva_reduzida",
        "base_intermedia", "iva_intermedia", "base_normal", "iva_normal",
    ],
}
_CAMPOS_CONFIANCA = ["nif_emitente", "nome_emitente", "data", "numero", "total", "iva"]

ESQUEMA = {
    "type": "object",
    "additionalProperties": False,
    "properties": {
        "nif_emitente": {"type": "string"},
        "nome_emitente": {"type": "string"},
        "nif_adquirente": {"type": "string"},
        "pais_emitente": {"type": "string", "description": "Código ISO de 2 letras"},
        "tipo_documento": {"type": "string", "enum": ["FT", "FS", "FR", "ND", "NC", "RC", "RG", "OUTRO"]},
        "data": {"type": "string", "description": "AAAA-MM-DD"},
        "numero": {"type": "string"},
        "atcud": {"type": "string"},
        "espacos": {"type": "array", "items": _ESPACO},
        "nao_sujeito": _NUM,
        "imposto_selo": _NUM,
        "total_impostos": _NUM,
        "total": _NUM,
        "retencao": _NUM,
        "descritivo": {
            "type": "string",
            "description": "Resumo curto do que foi comprado, em português (ex.: 'gasóleo', 'eletricidade', 'honorários')",
        },
        "autoliquidacao": {"type": "boolean", "description": "True se a fatura indica IVA autoliquidação / reverse charge"},
        "confianca": {
            "type": "object",
            "additionalProperties": False,
            "properties": {k: _NUM for k in _CAMPOS_CONFIANCA},
            "required": _CAMPOS_CONFIANCA,
        },
    },
    "required": [
        "nif_emitente", "nome_emitente", "nif_adquirente", "pais_emitente", "tipo_documento",
        "data", "numero", "atcud", "espacos", "nao_sujeito", "imposto_selo", "total_impostos",
        "total", "retencao", "descritivo", "autoliquidacao", "confianca",
    ],
}

INSTRUCOES = """És um assistente de um gabinete de contabilidade português.
Extrai os dados desta fatura de compra exatamente como aparecem no documento.
- Valores em euros, com ponto decimal. Usa 0 quando um valor não existe.
- Agrupa as bases e o IVA por taxa (reduzida, intermédia, normal) e por região fiscal
  (PT = Continente 6/13/23%, PT-AC = Açores 4/9/16%, PT-MA = Madeira 4/12/22%).
  Bases isentas vão em base_isenta; operações não sujeitas em nao_sujeito.
- Faturas estrangeiras: usa o código do país em regiao e coloca a base em base_isenta se não houver IVA português.
- NIF sem prefixo de país quando for português.
- Se um campo não estiver legível, deixa-o vazio e baixa a confiança (0 a 1) desse campo.
Nunca inventes valores."""


def ia_disponivel() -> bool:
    return bool(os.environ.get("ANTHROPIC_API_KEY"))


class ErroIA(RuntimeError):
    pass


def _bloco_documento(conteudo: bytes, tipo: str | None) -> dict:
    dados = base64.standard_b64encode(conteudo).decode()
    if eh_pdf(conteudo, tipo):
        return {"type": "document", "source": {"type": "base64", "media_type": "application/pdf", "data": dados}}
    media = tipo if tipo in ("image/jpeg", "image/png", "image/gif", "image/webp") else "image/jpeg"
    return {"type": "image", "source": {"type": "base64", "media_type": media, "data": dados}}


def extrair_com_ia(conteudo: bytes, tipo: str | None = None, cliente=None) -> tuple[DadosFatura, bool]:
    """Lê a fatura com IA. Devolve (dados, autoliquidacao)."""
    if cliente is None:
        if not ia_disponivel():
            raise ErroIA("A leitura por IA não está configurada (falta ANTHROPIC_API_KEY).")
        import anthropic

        cliente = anthropic.Anthropic()

    resposta = cliente.beta.messages.create(
        model=MODELO,
        max_tokens=16000,
        betas=["server-side-fallback-2026-07-01"],
        fallbacks="default",
        output_config={"effort": "medium", "format": {"type": "json_schema", "schema": ESQUEMA}},
        messages=[{
            "role": "user",
            "content": [_bloco_documento(conteudo, tipo), {"type": "text", "text": INSTRUCOES}],
        }],
    )
    if resposta.stop_reason == "refusal":
        raise ErroIA("A IA recusou ler este documento.")
    if resposta.stop_reason == "max_tokens":
        raise ErroIA("A resposta da IA ficou incompleta.")
    texto = "".join(b.text for b in resposta.content if getattr(b, "type", "") == "text")
    try:
        j = json.loads(texto)
    except json.JSONDecodeError as e:
        raise ErroIA("A IA devolveu uma resposta que não foi possível interpretar.") from e
    return de_json_ia(j), bool(j.get("autoliquidacao"))


def de_json_ia(j: dict) -> DadosFatura:
    espacos = [
        EspacoFiscal(
            regiao=e.get("regiao") or "PT",
            **{k: dec(e.get(k)) for k in _ESPACO["required"] if k != "regiao"},
        )
        for e in j.get("espacos", [])
    ]
    tipo = j.get("tipo_documento") or "FT"
    return DadosFatura(
        nif_emitente=(j.get("nif_emitente") or "").replace(" ", "").removeprefix("PT"),
        nif_adquirente=(j.get("nif_adquirente") or "").replace(" ", "").removeprefix("PT"),
        pais_adquirente="PT",
        tipo_documento="FT" if tipo == "OUTRO" else tipo,
        data=j.get("data", ""),
        numero=j.get("numero", ""),
        atcud=j.get("atcud", ""),
        espacos=espacos,
        nao_sujeito=dec(j.get("nao_sujeito")),
        imposto_selo=dec(j.get("imposto_selo")),
        total_impostos=dec(j.get("total_impostos")),
        total=dec(j.get("total")),
        retencao=dec(j.get("retencao")),
        nome_emitente=j.get("nome_emitente", ""),
        descritivo=j.get("descritivo", ""),
        origem="ia",
        confianca={k: float(v) for k, v in (j.get("confianca") or {}).items()},
    )

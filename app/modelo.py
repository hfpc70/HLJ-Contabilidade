"""Estrutura comum dos dados de uma fatura, venham do QR code ou do OCR por IA."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from decimal import Decimal

ZERO = Decimal("0.00")


class JaLancado(Exception):
    """O documento já tem um lançamento confirmado nesta empresa."""

# Taxas de IVA por região fiscal (consultadas em 18-12-2026; confirmar a cada Orçamento do Estado).
TAXAS_IVA = {
    "PT": {"reduzida": Decimal("6"), "intermedia": Decimal("13"), "normal": Decimal("23")},
    "PT-AC": {"reduzida": Decimal("4"), "intermedia": Decimal("9"), "normal": Decimal("16")},
    "PT-MA": {"reduzida": Decimal("4"), "intermedia": Decimal("12"), "normal": Decimal("22")},
}

NOMES_REGIAO = {"PT": "Continente", "PT-AC": "Açores", "PT-MA": "Madeira"}

TIPOS_DOCUMENTO = {
    "FT": "Fatura",
    "FS": "Fatura simplificada",
    "FR": "Fatura-recibo",
    "ND": "Nota de débito",
    "NC": "Nota de crédito",
    "RC": "Recibo (regime de caixa)",
    "RG": "Outro recibo",
}


@dataclass
class EspacoFiscal:
    """Valores de um espaço fiscal (campos I, J ou K do QR)."""

    regiao: str  # PT, PT-AC, PT-MA, código de país estrangeiro, ou "0"
    base_isenta: Decimal = ZERO
    base_reduzida: Decimal = ZERO
    iva_reduzida: Decimal = ZERO
    base_intermedia: Decimal = ZERO
    iva_intermedia: Decimal = ZERO
    base_normal: Decimal = ZERO
    iva_normal: Decimal = ZERO

    @property
    def total_bases(self) -> Decimal:
        return self.base_isenta + self.base_reduzida + self.base_intermedia + self.base_normal

    @property
    def total_iva(self) -> Decimal:
        return self.iva_reduzida + self.iva_intermedia + self.iva_normal


@dataclass
class DadosFatura:
    nif_emitente: str = ""
    nif_adquirente: str = ""
    pais_adquirente: str = "PT"
    tipo_documento: str = "FT"
    estado: str = "N"
    data: str = ""  # AAAA-MM-DD
    numero: str = ""
    atcud: str = ""
    espacos: list[EspacoFiscal] = field(default_factory=list)
    nao_sujeito: Decimal = ZERO
    imposto_selo: Decimal = ZERO
    total_impostos: Decimal = ZERO
    total: Decimal = ZERO
    retencao: Decimal = ZERO
    # Campos que o QR não tem e que vêm do OCR ou do utilizador
    nome_emitente: str = ""
    descritivo: str = ""
    origem: str = "qr"  # qr | ia | manual
    confianca: dict[str, float] = field(default_factory=dict)
    texto_qr: str = ""

    @property
    def chave_duplicado(self) -> str:
        return f"{self.nif_emitente}|{self.atcud or '-'}|{self.numero}"

    def para_json(self) -> dict:
        d = asdict(self)
        d["tipo_documento_nome"] = TIPOS_DOCUMENTO.get(self.tipo_documento, self.tipo_documento)
        return _decimais_para_str(d)


def _decimais_para_str(obj):
    if isinstance(obj, Decimal):
        return f"{obj:.2f}"
    if isinstance(obj, dict):
        return {k: _decimais_para_str(v) for k, v in obj.items()}
    if isinstance(obj, list):
        return [_decimais_para_str(v) for v in obj]
    return obj


def dec(valor) -> Decimal:
    """Converte para Decimal com 2 casas; aceita str, int, float ou None."""
    if valor is None or valor == "":
        return ZERO
    if isinstance(valor, str):
        valor = valor.strip().replace(",", ".")
    return Decimal(str(valor)).quantize(Decimal("0.01"))


_DECIMAIS = {"nao_sujeito", "imposto_selo", "total_impostos", "total", "retencao"}


def de_json(d: dict) -> DadosFatura:
    """Reconstrói DadosFatura a partir do JSON devolvido por para_json (ida e volta ao ecrã)."""
    campos = {f for f in DadosFatura.__dataclass_fields__}
    kw = {k: v for k, v in d.items() if k in campos and k != "espacos"}
    for k in _DECIMAIS & kw.keys():
        kw[k] = dec(kw[k])
    esp_campos = EspacoFiscal.__dataclass_fields__
    kw["espacos"] = [
        EspacoFiscal(**{k: (v if k == "regiao" else dec(v)) for k, v in e.items() if k in esp_campos})
        for e in d.get("espacos", [])
    ]
    return DadosFatura(**kw)

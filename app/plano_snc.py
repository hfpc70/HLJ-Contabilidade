"""Excerto do plano de contas SNC usado pelo protótipo.

Suposição: cada gabinete tem as suas subcontas. Aqui usamos as contas de 3 a 5 dígitos
do código de contas SNC (Portaria 218/2015). Na versão real, o plano vem da entidade.
"""

CONTAS = {
    "2211": "Fornecedores c/c - gerais",
    "2421": "Retenção de impostos sobre rendimentos",
    "24321": "IVA dedutível - existências",
    "24322": "IVA dedutível - outros bens e serviços",
    "24323": "IVA dedutível - investimentos",
    "2433": "IVA liquidado",
    "312": "Compras de mercadorias",
    "3162": "Compras de matérias-primas",
    "4351": "Equipamento básico",
    "436": "Equipamento administrativo",
    "6221": "Trabalhos especializados",
    "6222": "Publicidade e propaganda",
    "6224": "Honorários",
    "6226": "Conservação e reparação",
    "6232": "Livros e documentação técnica",
    "6233": "Material de escritório",
    "6241": "Eletricidade",
    "6242": "Combustíveis",
    "6243": "Água",
    "6251": "Deslocações e estadas",
    "6261": "Rendas e alugueres",
    "6262": "Comunicação",
    "6263": "Seguros",
    "6266": "Despesas de representação",
    "6267": "Limpeza, higiene e conforto",
    "6268": "Outros serviços",
    "6812": "Impostos indiretos (imposto do selo)",
}

CONTA_FORNECEDOR = "2211"
CONTA_RETENCAO = "2421"
CONTA_IVA_LIQUIDADO = "2433"
CONTA_GASTO_OMISSAO = "6268"


def nome_conta(codigo: str) -> str:
    return CONTAS.get(codigo, "")


def conta_iva_dedutivel(conta_gasto: str) -> str:
    """Escolhe a subconta de IVA dedutível pela natureza da conta de gasto/ativo."""
    if conta_gasto.startswith("3"):
        return "24321"
    if conta_gasto.startswith("4"):
        return "24323"
    return "24322"


def campo_dp(conta_gasto: str, escalao: str) -> str:
    """Campo da declaração periódica de IVA para o IVA dedutível.

    20 imobilizado; 21/23/22 existências à taxa reduzida/intermédia/normal; 24 outros bens e serviços.
    Suposição a validar com o CC: para operações nas Regiões Autónomas usamos os mesmos campos.
    """
    if conta_gasto.startswith("4"):
        return "20"
    if conta_gasto.startswith("3"):
        return {"reduzida": "21", "intermedia": "23", "normal": "22"}[escalao]
    return "24"


# Regras por palavra-chave no descritivo: (palavras, conta, % de IVA dedutível, nota)
# Suposição: percentagens do art. 21.º do CIVA para casos comuns; o CC confirma sempre.
REGRAS_PALAVRAS = [
    (("gasóleo", "gasoleo", "diesel"), "6242", 50, "Gasóleo de viatura ligeira: IVA dedutível a 50% (art. 21.º CIVA)."),
    (("gasolina",), "6242", 0, "Gasolina: IVA não dedutível em viaturas ligeiras de passageiros."),
    (("eletricidade", "electricidade", "energia"), "6241", 100, ""),
    (("água", "agua"), "6243", 100, ""),
    (("telecomunica", "telefone", "internet", "telemóvel", "comunicações"), "6262", 100, ""),
    (("renda", "aluguer"), "6261", 100, ""),
    (("seguro",), "6263", 100, "Seguros são isentos de IVA."),
    (("honorário", "honorarios", "avença"), "6224", 100, ""),
    (("restaurante", "refeição", "refeicao", "almoço", "jantar"), "6266", 0,
     "Refeições/representação: IVA normalmente não dedutível (art. 21.º CIVA)."),
    (("hotel", "alojamento", "estadia", "portagem", "viagem"), "6251", 0,
     "Deslocações: IVA dedutível só em casos previstos (ex.: congressos); confirmar."),
    (("reparação", "reparacao", "manutenção", "manutencao"), "6226", 100, ""),
    (("papel", "toner", "material de escritório", "economato"), "6233", 100, ""),
    (("limpeza", "higiene"), "6267", 100, ""),
    (("publicidade", "anúncio", "marketing"), "6222", 100, ""),
    (("mercadoria",), "312", 100, ""),
    (("computador", "portátil", "impressora", "mobiliário"), "436", 100,
     "Bem de investimento: confirmar se é ativo fixo."),
]

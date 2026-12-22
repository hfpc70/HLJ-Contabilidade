import json

from decimal import Decimal

from app import armazem, armazem_pg
from app.lancamento import propor
from app.qr_at import ler_qr
from tests.conftest import EMPRESA, FORNECEDOR, QR_SIMPLES


def _linhas(p):
    return {(l["conta"], l["descricao"][:9]): (Decimal(l["debito"]), Decimal(l["credito"])) for l in p["linhas"]}


def test_proposta_basica_equilibrada():
    p = propor(ler_qr(QR_SIMPLES), EMPRESA)
    assert p["total_debito"] == p["total_credito"] == "352.00"
    contas = [l["conta"] for l in p["linhas"]]
    assert contas == ["6268", "24322", "24322", "2211"]
    assert p["linhas"][0]["debito"] == "300.00"
    assert {l["campo_dp"] for l in p["linhas"] if l["conta"] == "24322"} == {"24"}
    assert p["confianca"] < 0.5  # fornecedor novo


def test_deducao_parcial_gasoleo():
    d = ler_qr(QR_SIMPLES)
    d.descritivo = "Gasóleo"
    p = propor(d, EMPRESA)
    assert p["conta_gasto"] == "6242" and p["deducao_iva"] == 50
    iva = sum(Decimal(l["debito"]) for l in p["linhas"] if l["conta"] == "24322")
    assert iva == Decimal("26.00")  # 50% de 52.00
    assert p["linhas"][0]["debito"] == "326.00"
    assert p["total_debito"] == p["total_credito"]


def test_aprende_com_confirmacao():
    d = ler_qr(QR_SIMPLES)
    p = propor(d, EMPRESA, conta_gasto="6241")
    armazem.confirmar(EMPRESA, d.chave_duplicado,
                      {"nif": FORNECEDOR, "nome": "EDP", "conta_gasto": "6241", "deducao_iva": 100}, p, "ana")
    p2 = propor(ler_qr(QR_SIMPLES.replace("A2026/123", "A2026/124")), EMPRESA)
    assert p2["conta_gasto"] == "6241"
    assert "histórico" in p2["origem_sugestao"]
    assert p2["fornecedor"]["nome"] == "EDP"
    assert armazem.ja_lancado(EMPRESA, d.chave_duplicado)


def test_regra_do_cc_tem_prioridade(dados_vazios, tmp_path):
    if dados_vazios == "postgres":
        with armazem_pg.ligacao() as c:
            c.execute("""WITH e AS (INSERT INTO empresas (nif) VALUES (%s) RETURNING id)
                         INSERT INTO regras (empresa_id, nif, conta) SELECT id, %s, '6262' FROM e""", (EMPRESA, FORNECEDOR))
    else:
        (tmp_path / "regras.json").write_text(json.dumps({EMPRESA: {FORNECEDOR: {"conta": "6262", "deducao": 100}}}))
    p = propor(ler_qr(QR_SIMPLES), EMPRESA)
    assert p["conta_gasto"] == "6262" and p["origem_sugestao"] == "regra do contabilista"


def test_nota_de_credito_inverte():
    p = propor(ler_qr(QR_SIMPLES.replace("D:FT", "D:NC")), EMPRESA)
    forn = next(l for l in p["linhas"] if l["conta"] == "2211")
    assert forn["debito"] == "352.00" and forn["credito"] == "0.00"


def test_retencao_e_selo():
    qr = QR_SIMPLES.replace("N:52.00*O:352.00", "M:2.00*N:54.00*O:354.00*P:50.00")
    p = propor(ler_qr(qr), EMPRESA)
    l = {x["conta"]: x for x in p["linhas"]}
    assert l["2421"]["credito"] == "50.00"
    assert l["2211"]["credito"] == "304.00"
    assert l["6812"]["debito"] == "2.00"
    assert p["total_debito"] == p["total_credito"]


def test_autoliquidacao():
    qr = f"A:{FORNECEDOR}*B:{EMPRESA}*C:PT*D:FT*E:N*F:20261215*G:INV 1*H:0*I1:IE*I2:1000.00*N:0.00*O:1000.00*Q:abcd*R:0000"
    p = propor(ler_qr(qr), EMPRESA, autoliquidacao=True)
    l = {x["conta"]: x for x in p["linhas"]}
    assert l["2433"]["credito"] == "230.00"
    assert l["24322"]["debito"] == "230.00"
    assert p["total_debito"] == p["total_credito"] == "1230.00"

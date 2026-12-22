"""Gravação das faturas lidas. Corre com ficheiros JSON e, com HLJ_TESTE_BD, também com PostgreSQL."""

from concurrent.futures import ThreadPoolExecutor

import pytest
from fastapi.testclient import TestClient

from app import acesso, armazem, armazem_pg
from app.main import app
from tests.conftest import EMPRESA, FORNECEDOR, QR_SIMPLES

cliente = TestClient(app)


def _confirmar(nif_entidade=EMPRESA, c=cliente, qr=QR_SIMPLES, **extra):
    dados = c.post("/api/qr-texto", json={"texto": qr}).json()["dados"]
    return c.post("/api/confirmar", json={"dados": dados, "nif_entidade": nif_entidade, "conta_gasto": "6241",
                                          "deducao_iva": 100, "nome_emitente": "Energia SA", "utilizador": "ana", **extra})


def test_lista_o_que_foi_confirmado():
    assert _confirmar().status_code == 200
    j = cliente.get("/api/lancamentos").json()
    [f] = j["faturas"]
    assert (f["entidade"], f["confirmado_por"], f["dados"]["total"]) == (EMPRESA, "ana", "352.00")
    assert f["chave"] == f"{FORNECEDOR}|JJ4K7PQR-123|FT A2026/123"
    assert [(l["conta"], l["debito"], l["credito"]) for l in f["proposta"]["linhas"]] == [
        ("6241", "300.00", "0.00"), ("24322", "6.00", "0.00"), ("24322", "46.00", "0.00"), ("2211", "0.00", "352.00")]
    [p] = j["fornecedores"]
    assert (p["nif"], p["nome"], p["conta_gasto"], p["vezes"]) == (FORNECEDOR, "Energia SA", "6241", 1)


def test_sem_empresa_indicada_usa_o_nif_da_fatura():
    assert _confirmar(nif_entidade="").status_code == 200
    assert cliente.get("/api/lancamentos").json()["faturas"][0]["entidade"] == EMPRESA
    assert _confirmar(nif_entidade=EMPRESA).status_code == 409


def test_anular_permite_lancar_outra_vez():
    _confirmar()
    f = cliente.get("/api/lancamentos").json()["faturas"][0]
    corpo = {"entidade": f["entidade"], "chave": f["chave"]}
    assert cliente.post("/api/anular", json=corpo).status_code == 200
    assert cliente.post("/api/anular", json=corpo).status_code == 404
    assert cliente.get("/api/lancamentos").json()["faturas"] == []
    assert _confirmar().status_code == 200


def test_duas_pessoas_ao_mesmo_tempo_so_grava_uma():
    def gravar(_):
        try:
            armazem.confirmar(EMPRESA, "x", {"nif": FORNECEDOR, "conta_gasto": "6241", "deducao_iva": 100}, {}, "ana")
            return 1
        except armazem_pg.JaLancado:
            return 0

    with ThreadPoolExecutor(4) as t:
        assert sum(t.map(gravar, range(8))) == 1
    assert armazem.perfil_fornecedor(EMPRESA, FORNECEDOR)["vezes"] == 1


def test_postgres_guarda_os_anulados(dados_vazios):
    if dados_vazios != "postgres":
        pytest.skip("só com PostgreSQL")
    _confirmar()
    armazem.anular(EMPRESA, f"{FORNECEDOR}|JJ4K7PQR-123|FT A2026/123", "rui")
    with armazem_pg.ligacao() as c:
        r = c.execute("SELECT anulado_por, total, data::text FROM faturas").fetchone()
        assert (r["anulado_por"], str(r["total"]), r["data"]) == ("rui", "352.00", "2026-12-15")
        assert c.execute("SELECT count(*) AS n FROM linhas_lancamento").fetchone()["n"] == 4


def test_palavra_passe(monkeypatch):
    monkeypatch.setenv("HLJ_UTILIZADORES", "ana:palavra-comprida;rui:outra-comprida-ç")
    for auth in (None, ("ana", "errada"), ("zé", ""), ("ana", "")):
        assert cliente.get("/api/lancamentos", auth=auth).status_code == 401
        assert cliente.get("/movel/", auth=auth).status_code == 401
    assert cliente.get("/saude").status_code == 200
    rui = TestClient(app)
    rui.auth = ("rui", "outra-comprida-ç".encode())
    assert _confirmar(c=rui, utilizador="outra pessoa").status_code == 200
    assert rui.get("/api/lancamentos").json()["faturas"][0]["confirmado_por"] == "rui"
    r = rui.post("/api/anular", json={"entidade": "x", "chave": "y"}, headers={"Sec-Fetch-Site": "cross-site"})
    assert r.status_code == 403


def test_nao_arranca_com_base_de_dados_sem_palavra_passe(monkeypatch):
    monkeypatch.setenv("DATABASE_URL", "postgresql://x")
    with pytest.raises(RuntimeError, match="HLJ_UTILIZADORES"):
        acesso.confirmar_configuracao()
    monkeypatch.setenv("HLJ_UTILIZADORES", "ana:curta")
    with pytest.raises(RuntimeError, match="12"):
        acesso.confirmar_configuracao()

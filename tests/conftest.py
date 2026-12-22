import os

import pytest

FORNECEDOR = "512345678"
EMPRESA = "509999999"

QR_SIMPLES = (
    f"A:{FORNECEDOR}*B:{EMPRESA}*C:PT*D:FT*E:N*F:20261215*G:FT A2026/123*H:JJ4K7PQR-123*"
    "I1:PT*I3:100.00*I4:6.00*I7:200.00*I8:46.00*N:52.00*O:352.00*Q:ab1C*R:1234"
)


# Para testar também com PostgreSQL: HLJ_TESTE_BD=postgresql://... (uma base só para testes, que é apagada).
BD_TESTE = os.environ.get("HLJ_TESTE_BD", "")


@pytest.fixture(autouse=True, params=["json", "postgres"] if BD_TESTE else ["json"])
def dados_vazios(request, tmp_path, monkeypatch):
    from app import armazem, armazem_json, armazem_pg

    for v in ("ANTHROPIC_API_KEY", "HLJ_UTILIZADORES", "DATABASE_URL"):
        monkeypatch.delenv(v, raising=False)
    monkeypatch.setattr(armazem_json, "PASTA", tmp_path)
    if request.param == "postgres":
        monkeypatch.setenv("DATABASE_URL", BD_TESTE)
        armazem.preparar()
        with armazem_pg.ligacao() as c:
            c.execute("TRUNCATE empresas CASCADE")
        yield request.param
        armazem.fechar()
    else:
        yield request.param

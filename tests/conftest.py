import pytest

FORNECEDOR = "512345678"
EMPRESA = "509999999"

QR_SIMPLES = (
    f"A:{FORNECEDOR}*B:{EMPRESA}*C:PT*D:FT*E:N*F:20261215*G:FT A2026/123*H:JJ4K7PQR-123*"
    "I1:PT*I3:100.00*I4:6.00*I7:200.00*I8:46.00*N:52.00*O:352.00*Q:ab1C*R:1234"
)


@pytest.fixture(autouse=True)
def pasta_dados(tmp_path, monkeypatch):
    from app import armazem

    monkeypatch.setattr(armazem, "PASTA", tmp_path)
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    return tmp_path

from decimal import Decimal

import pytest

from app.nif import nif_valido
from app.qr_at import QRInvalido, ler_qr, separar_campos, validar
from tests.conftest import EMPRESA, FORNECEDOR, QR_SIMPLES

# Exemplo das especificações técnicas da AT (três espaços fiscais)
QR_EXEMPLO_AT = (
    "A:123456789*B:999999990*C:PT*D:FT*E:N*F:20191231*G:FT AB2019/0035*H:CSDF7T5H-0035*"
    "I1:PT*I2:12000.00*I3:15000.00*I4:900.00*I5:50000.00*I6:6500.00*I7:80000.00*I8:18400.00*"
    "J1:PT-AC*J2:10000.00*J3:25000.56*J4:1000.02*J5:75000.00*J6:6750.00*J7:100000.00*J8:18000.00*"
    "K1:PT-MA*K2:5000.00*K3:12500.00*K4:625.00*K5:25000.00*K6:3000.00*K7:40000.00*K8:8800.00*"
    "L:100.00*M:25.00*N:64000.02*O:513600.58*P:100.00*Q:kLp0*R:9999*S:TB;PT00000000000000000000000;513500.58"
)


def test_nif():
    assert nif_valido("123456789")
    assert nif_valido(EMPRESA)
    assert not nif_valido("123456780")
    assert not nif_valido("12345678")
    assert not nif_valido("abcdefghi")


def test_ler_qr_simples():
    d = ler_qr(QR_SIMPLES)
    assert d.nif_emitente == FORNECEDOR
    assert d.data == "2026-12-15"
    assert d.numero == "FT A2026/123"
    assert d.atcud == "JJ4K7PQR-123"
    assert len(d.espacos) == 1
    assert d.espacos[0].base_normal == Decimal("200.00")
    assert d.total == Decimal("352.00")
    assert validar(d, EMPRESA, separar_campos(QR_SIMPLES)) == []


def test_exemplo_oficial_tres_regioes():
    d = ler_qr(QR_EXEMPLO_AT)
    assert [e.regiao for e in d.espacos] == ["PT", "PT-AC", "PT-MA"]
    assert d.imposto_selo == Decimal("25.00")
    assert d.retencao == Decimal("100.00")
    msgs = [a["mensagem"] for a in validar(d)]
    # consumidor final é assinalado; os totais do exemplo oficial conferem
    assert any("consumidor final" in m for m in msgs)
    assert not any("total do documento" in m for m in msgs)


def test_nif_adquirente_diferente():
    d = ler_qr(QR_SIMPLES)
    alertas = validar(d, "123456789")
    assert any(a["nivel"] == "erro" and "não é o da empresa" in a["mensagem"] for a in alertas)


def test_totais_errados():
    d = ler_qr(QR_SIMPLES.replace("O:352.00", "O:400.00"))
    assert any("total do documento" in a["mensagem"] for a in validar(d, EMPRESA))


def test_taxa_errada():
    d = ler_qr(QR_SIMPLES.replace("I8:46.00", "I8:30.00").replace("N:52.00", "N:36.00").replace("O:352.00", "O:336.00"))
    assert any("taxa normal" in a["mensagem"] for a in validar(d, EMPRESA))


def test_texto_invalido():
    with pytest.raises(QRInvalido):
        ler_qr("https://exemplo.pt")

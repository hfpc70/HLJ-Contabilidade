import io
from types import SimpleNamespace

import qrcode
from fastapi.testclient import TestClient

from app import ocr_ia
from app.main import app
from tests.conftest import EMPRESA, FORNECEDOR, QR_SIMPLES

cliente = TestClient(app)


def _png_com_qr(texto: str) -> bytes:
    from PIL import Image, ImageDraw

    qr = qrcode.make(texto, box_size=6).convert("RGB")
    pagina = Image.new("RGB", (1240, 1754), "white")  # A4 a 150 dpi
    ImageDraw.Draw(pagina).text((80, 80), "FATURA FT A2026/123", fill="black")
    pagina.paste(qr, (80, 1754 - qr.size[1] - 80))
    buf = io.BytesIO()
    pagina.save(buf, "PNG")
    return buf.getvalue()


def _pdf_com_qr(texto: str) -> bytes:
    from PIL import Image

    img = Image.open(io.BytesIO(_png_com_qr(texto)))
    buf = io.BytesIO()
    img.save(buf, "PDF", resolution=150)
    return buf.getvalue()


def test_pagina():
    assert "Leitura de faturas" in cliente.get("/").text


def test_ler_imagem_com_qr():
    r = cliente.post("/api/ler", files={"ficheiro": ("f.png", _png_com_qr(QR_SIMPLES), "image/png")},
                     data={"nif_entidade": EMPRESA})
    assert r.status_code == 200, r.text
    j = r.json()
    assert j["dados"]["origem"] == "qr"
    assert j["dados"]["nif_emitente"] == FORNECEDOR
    assert j["proposta"]["total_debito"] == "352.00"


def test_ler_pdf_com_qr():
    r = cliente.post("/api/ler", files={"ficheiro": ("f.pdf", _pdf_com_qr(QR_SIMPLES), "application/pdf")},
                     data={"nif_entidade": EMPRESA})
    assert r.status_code == 200, r.text
    assert r.json()["dados"]["atcud"] == "JJ4K7PQR-123"


def test_sem_qr_sem_ia():
    from PIL import Image

    buf = io.BytesIO()
    Image.new("RGB", (400, 400), "white").save(buf, "PNG")
    r = cliente.post("/api/ler", files={"ficheiro": ("f.png", buf.getvalue(), "image/png")})
    assert r.status_code == 422
    assert "QR" in r.json()["detail"]


def test_fluxo_completo_confirmar_e_duplicado():
    j = cliente.post("/api/qr-texto", json={"texto": QR_SIMPLES, "nif_entidade": EMPRESA}).json()
    corpo = {"dados": j["dados"], "nif_entidade": EMPRESA, "conta_gasto": "6241", "deducao_iva": 100,
             "nome_emitente": "Energia SA", "utilizador": "ana"}
    r = cliente.post("/api/confirmar", json=corpo)
    assert r.status_code == 200, r.text
    assert cliente.post("/api/confirmar", json=corpo).status_code == 409
    j2 = cliente.post("/api/qr-texto", json={"texto": QR_SIMPLES, "nif_entidade": EMPRESA}).json()
    assert j2["duplicado"] is True
    assert j2["proposta"]["conta_gasto"] == "6241"


def test_ocr_ia_com_cliente_simulado():
    """Testa a interpretação da resposta da IA sem chamar a API real."""
    resposta_ia = {
        "nif_emitente": "PT " + FORNECEDOR, "nome_emitente": "Bomba Lda", "nif_adquirente": EMPRESA,
        "pais_emitente": "PT", "tipo_documento": "FT", "data": "2026-12-10", "numero": "FS 9/88", "atcud": "",
        "espacos": [{"regiao": "PT", "base_isenta": 0, "base_reduzida": 0, "iva_reduzida": 0,
                     "base_intermedia": 0, "iva_intermedia": 0, "base_normal": 50, "iva_normal": 11.5}],
        "nao_sujeito": 0, "imposto_selo": 0, "total_impostos": 11.5, "total": 61.5, "retencao": 0,
        "descritivo": "gasóleo", "autoliquidacao": False,
        "confianca": {"nif_emitente": 0.99, "nome_emitente": 0.9, "data": 0.95, "numero": 0.6, "total": 0.99, "iva": 0.97},
    }
    import json

    falso = SimpleNamespace(beta=SimpleNamespace(messages=SimpleNamespace(create=lambda **kw: SimpleNamespace(
        stop_reason="end_turn", content=[SimpleNamespace(type="text", text=json.dumps(resposta_ia))]))))
    dados, autoliq = ocr_ia.extrair_com_ia(b"\xff\xd8 imagem", "image/jpeg", cliente=falso)
    assert dados.nif_emitente == FORNECEDOR and dados.origem == "ia" and not autoliq
    from app.lancamento import propor

    p = propor(dados, EMPRESA)
    assert p["conta_gasto"] == "6242" and p["total_debito"] == p["total_credito"] == "61.50"

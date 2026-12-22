"""Procura QR codes numa imagem ou num PDF."""

from __future__ import annotations

import io

import zxingcpp
from PIL import Image, ImageOps

from .qr_at import parece_qr_at

TIPOS_PDF = {"application/pdf"}
MAX_PAGINAS_PDF = 5


def eh_pdf(conteudo: bytes, tipo: str | None = None) -> bool:
    return (tipo in TIPOS_PDF) or conteudo[:5] == b"%PDF-"


def imagens_do_ficheiro(conteudo: bytes, tipo: str | None = None) -> list[Image.Image]:
    """Converte um PDF (primeiras páginas) ou uma imagem em imagens PIL."""
    if eh_pdf(conteudo, tipo):
        import pypdfium2 as pdfium

        pdf = pdfium.PdfDocument(conteudo)
        imagens = []
        for i in range(min(len(pdf), MAX_PAGINAS_PDF)):
            # escala 3 ≈ 216 dpi: suficiente para QR pequenos no rodapé
            imagens.append(pdf[i].render(scale=3).to_pil())
        return imagens
    img = Image.open(io.BytesIO(conteudo))
    img = ImageOps.exif_transpose(img)  # fotos de telemóvel rodadas
    return [img.convert("RGB")]


def procurar_qr_at(conteudo: bytes, tipo: str | None = None) -> str | None:
    """Devolve o texto do primeiro QR code de fatura da AT encontrado, ou None."""
    for img in imagens_do_ficheiro(conteudo, tipo):
        for tentativa in (img, ImageOps.grayscale(img), ImageOps.autocontrast(ImageOps.grayscale(img))):
            for r in zxingcpp.read_barcodes(tentativa):
                if r.format == zxingcpp.BarcodeFormat.QRCode and parece_qr_at(r.text):
                    return r.text
    return None

"""Servidor web do protótipo: recebe a fatura, lê-a e propõe o lançamento."""

from __future__ import annotations

from pathlib import Path

from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from . import armazem, leitor, ocr_ia
from .lancamento import propor
from .modelo import DadosFatura, de_json
from .qr_at import QRInvalido, ler_qr, separar_campos, validar

ESTATICOS = Path(__file__).parent / "static"
MOVEL = Path(__file__).resolve().parent.parent / "movel"
TAMANHO_MAX = 15 * 1024 * 1024

app = FastAPI(title="HLJ Contabilidade - protótipo de leitura de faturas")
app.mount("/static", StaticFiles(directory=ESTATICOS), name="static")
app.mount("/movel", StaticFiles(directory=MOVEL, html=True), name="movel")  # app de telemóvel


def _resultado(dados: DadosFatura, nif_entidade: str, autoliquidacao: bool = False,
               conta_gasto: str | None = None, deducao_iva: int | None = None) -> dict:
    campos = separar_campos(dados.texto_qr) if dados.texto_qr else None
    alertas = validar(dados, nif_entidade or None, campos)
    if dados.origem == "ia":
        baixos = [k for k, v in dados.confianca.items() if v < 0.8]
        if baixos:
            alertas.append({"nivel": "aviso",
                            "mensagem": "Rever com atenção (confiança baixa da IA): " + ", ".join(baixos)})
    if autoliquidacao:
        alertas.append({"nivel": "aviso",
                        "mensagem": "Fatura com autoliquidação: o IVA foi liquidado e deduzido à taxa normal do Continente."})
    duplicado = armazem.ja_lancado(nif_entidade, dados.chave_duplicado)
    if duplicado:
        alertas.append({"nivel": "erro",
                        "mensagem": f"Documento já lançado em {duplicado['confirmado_em']} por {duplicado['confirmado_por']}."})
    proposta = propor(dados, nif_entidade, conta_gasto, deducao_iva, autoliquidacao)
    return {
        "dados": dados.para_json(),
        "autoliquidacao": autoliquidacao,
        "alertas": alertas + proposta.pop("alertas"),
        "proposta": proposta,
        "duplicado": bool(duplicado),
    }


@app.get("/")
def pagina():
    return FileResponse(ESTATICOS / "index.html")


@app.get("/api/estado")
def estado():
    return {"ia_disponivel": ocr_ia.ia_disponivel(), "modelo_ia": ocr_ia.MODELO}


@app.post("/api/ler")
async def ler_ficheiro(
    ficheiro: UploadFile = File(...),
    nif_entidade: str = Form(""),
    completar_com_ia: bool = Form(False),
):
    conteudo = await ficheiro.read()
    if len(conteudo) > TAMANHO_MAX:
        raise HTTPException(413, "Ficheiro demasiado grande (máximo 15 MB).")
    try:
        texto_qr = leitor.procurar_qr_at(conteudo, ficheiro.content_type)
    except Exception:
        raise HTTPException(400, "Não foi possível abrir o ficheiro. Envie um PDF, JPG ou PNG.")

    autoliq = False
    if texto_qr:
        dados = ler_qr(texto_qr)
        if completar_com_ia and ocr_ia.ia_disponivel():
            try:
                extra, autoliq = ocr_ia.extrair_com_ia(conteudo, ficheiro.content_type)
                # Os valores fiscais vêm sempre do QR; a IA só completa o resto.
                dados.nome_emitente = extra.nome_emitente
                dados.descritivo = extra.descritivo
            except ocr_ia.ErroIA:
                pass
    elif ocr_ia.ia_disponivel():
        try:
            dados, autoliq = ocr_ia.extrair_com_ia(conteudo, ficheiro.content_type)
        except ocr_ia.ErroIA as e:
            raise HTTPException(422, str(e))
    else:
        raise HTTPException(
            422,
            "Não encontrei QR code neste documento e a leitura por IA não está configurada. "
            "Pode colar o texto do QR manualmente.",
        )
    return _resultado(dados, nif_entidade, autoliq)


class PedidoTexto(BaseModel):
    texto: str
    nif_entidade: str = ""


@app.post("/api/qr-texto")
def ler_texto(p: PedidoTexto):
    try:
        dados = ler_qr(p.texto)
    except QRInvalido as e:
        raise HTTPException(422, str(e))
    return _resultado(dados, p.nif_entidade)


class PedidoProposta(BaseModel):
    dados: dict
    nif_entidade: str = ""
    conta_gasto: str | None = None
    deducao_iva: int | None = None
    autoliquidacao: bool = False
    nome_emitente: str | None = None
    descritivo: str | None = None
    utilizador: str = "contabilista"


def _dados_do_pedido(p: PedidoProposta) -> DadosFatura:
    dados = de_json(p.dados)
    if p.nome_emitente is not None:
        dados.nome_emitente = p.nome_emitente
    if p.descritivo is not None:
        dados.descritivo = p.descritivo
    return dados


@app.post("/api/propor")
def repropor(p: PedidoProposta):
    return _resultado(_dados_do_pedido(p), p.nif_entidade, p.autoliquidacao, p.conta_gasto, p.deducao_iva)


@app.post("/api/confirmar")
def confirmar(p: PedidoProposta):
    dados = _dados_do_pedido(p)
    r = _resultado(dados, p.nif_entidade, p.autoliquidacao, p.conta_gasto, p.deducao_iva)
    if r["duplicado"]:
        raise HTTPException(409, "Este documento já foi lançado.")
    prop = r["proposta"]
    if prop["total_debito"] != prop["total_credito"]:
        raise HTTPException(422, "O lançamento não está equilibrado; corrija antes de confirmar.")
    registo = armazem.confirmar(
        p.nif_entidade,
        dados.chave_duplicado,
        {"nif": dados.nif_emitente, "nome": dados.nome_emitente,
         "conta_gasto": prop["conta_gasto"], "deducao_iva": prop["deducao_iva"]},
        {**prop, "origem_leitura": dados.origem},
        p.utilizador,
    )
    return {"ok": True, "lancamento": registo}


@app.get("/api/contas")
def contas():
    from .plano_snc import CONTAS

    return [{"codigo": k, "nome": v} for k, v in CONTAS.items() if k[0] in "346"]

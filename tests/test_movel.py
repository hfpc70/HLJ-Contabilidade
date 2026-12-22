"""As regras da app de telemóvel (movel/contabilidade.js) têm de dar o mesmo resultado que o Python."""

import json
import shutil
import subprocess
from pathlib import Path

import pytest

from app import armazem
from app.lancamento import propor
from app.main import _resultado
from app.ocr_ia import de_json_ia
from app.qr_at import ler_qr
from tests.conftest import EMPRESA, FORNECEDOR, QR_SIMPLES
from tests.test_qr import QR_EXEMPLO_AT

JS = Path(__file__).resolve().parent.parent / "movel" / "contabilidade.js"
S = QR_SIMPLES
CASOS = [
    {"qr": S},
    {"qr": S, "descritivo": "Gasóleo"},
    {"qr": S, "descritivo": "Computador portátil"},
    {"qr": S, "descritivo": "mercadorias", "deducao": 33},
    {"qr": S, "conta": "6241", "deducao": 0},
    {"qr": S, "perfil": {"nome": "EDP", "conta_gasto": "6241", "deducao_iva": 50}},
    {"qr": S, "entidade": "123456789"},
    {"qr": S.replace("D:FT", "D:NC"), "descritivo": "gasóleo"},
    {"qr": S.replace("E:N", "E:A").replace("D:FT", "D:RC")},
    {"qr": S.replace("N:52.00*O:352.00", "M:2.00*N:54.00*O:354.00*P:50.00")},
    {"qr": S.replace("I8:46.00", "I8:30.00")},
    {"qr": S.replace("O:352.00", "O:400.00").replace("*R:1234", "")},
    {"qr": S.replace("I4:6.00", "I4:6.01").replace("I8:46.00", "I8:45.97"), "deducao": 50},
    {"qr": S.replace("I7:200.00*I8:46.00", "I7:0.50*I8:0.12").replace("I3:100.00*I4:6.00", "I3:0.25*I4:0.02"), "deducao": 50},
    {"qr": QR_EXEMPLO_AT},
    {"qr": QR_EXEMPLO_AT, "deducao": 100},
    {"qr": f"A:{FORNECEDOR}*B:{EMPRESA}*C:PT*D:FT*E:N*F:20261215*G:INV 1*H:0*I1:IE*I2:1000.55*N:0.00*O:1000.55*Q:a*R:0",
     "autoliquidacao": True, "deducao": 50},
    {"ia": {"nif_emitente": "PT 512 345 678", "nif_adquirente": EMPRESA, "nome_emitente": "Restaurante X", "data": "2026-12-01",
            "numero": "FT 1", "tipo_documento": "OUTRO", "espacos": [{"regiao": "PT", "base_intermedia": 10.5, "iva_intermedia": 1.37}],
            "total_impostos": 1.37, "total": 11.87, "confianca": {"total": 0.9, "data": 0.4}}},
]

GUIAO = """
const H = require(process.argv[1]);
const casos = JSON.parse(require("fs").readFileSync(0, "utf8"));
console.log(JSON.stringify(casos.map((c) => {
  const d = c.qr ? H.lerQR(c.qr) : H.dadosDaIA(c.ia);
  if (c.descritivo) d.descritivo = c.descritivo;
  return H.resultado(d, { entidade: c.entidade, perfil: c.perfil && { ...c.perfil, vezes: 1 },
    conta: c.conta, deducao: c.deducao ?? null, autoliquidacao: !!c.autoliquidacao });
})));
"""


@pytest.fixture(scope="module")
def resultados_js():
    if not shutil.which("node"):
        pytest.skip("precisa do Node.js")
    casos = [{**c, "entidade": c.get("entidade", EMPRESA)} for c in CASOS]
    r = subprocess.run(["node", "-e", GUIAO, str(JS)], input=json.dumps(casos), capture_output=True, text=True, check=True)
    return json.loads(r.stdout)


@pytest.mark.parametrize("i", range(len(CASOS)))
def test_igual_ao_python(i, resultados_js):
    c = CASOS[i]
    entidade = c.get("entidade", EMPRESA)
    dados = ler_qr(c["qr"]) if "qr" in c else de_json_ia(c["ia"])
    dados.descritivo = c.get("descritivo", dados.descritivo)
    if "perfil" in c:
        armazem.confirmar(entidade, "outro", {"nif": FORNECEDOR, **c["perfil"]}, {}, "ana")
    esperado = _resultado(dados, entidade, c.get("autoliquidacao", False), c.get("conta"), c.get("deducao"))
    assert resultados_js[i] == json.loads(json.dumps(esperado))


def test_consumidor_final_nao_deduz_iva():
    p = propor(ler_qr(S.replace(f"B:{EMPRESA}", "B:999999990")), EMPRESA)
    assert p["deducao_iva"] == 0
    assert not [l for l in p["linhas"] if l["conta"].startswith("2432")]
    assert p["total_debito"] == p["total_credito"] == "352.00"

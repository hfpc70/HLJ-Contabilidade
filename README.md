# HLJ Contabilidade

Software de contabilidade na nuvem para gabinetes de contabilidade, feito para o regime fiscal português.
Especificação v1: ver o documento partilhado no projeto.

## Fase 0: protótipo de leitura de faturas

O objetivo desta fase é validar a ideia central: **o documento entra, o lançamento sai**, e o contabilista só confirma.

O que o protótipo faz:

1. Recebe uma fatura de compra em PDF ou fotografia (ou o texto do QR colado à mão).
2. Procura o **QR code** da fatura (Portaria 195/2020) e lê NIF, data, número, ATCUD, bases e IVA por taxa e região, imposto do selo, retenção e total.
3. Valida: NIF com dígito de controlo, NIF do adquirente igual ao da empresa cliente, consumidor final, documento anulado, soma das bases + IVA = total, IVA coerente com as taxas em vigor, e faturas já lançadas (duplicados).
4. Se não houver QR, usa **leitura por IA** (Claude com visão) para extrair os mesmos dados, com grau de confiança por campo. Com QR, a IA pode opcionalmente completar o nome do fornecedor e o descritivo; os valores fiscais vêm sempre do QR.
5. Propõe o **lançamento SNC**: gasto, IVA dedutível com campo da declaração periódica, fornecedor, retenção e imposto do selo. Trata IVA parcialmente dedutível (ex.: gasóleo 50%), notas de crédito e autoliquidação.
6. O contabilista ajusta a conta ou a % dedutível, e confirma. O sistema **aprende** com a confirmação: a próxima fatura do mesmo fornecedor já vem com a conta certa.

Ordem da sugestão de conta (como na especificação): regra do contabilista, histórico do fornecedor, palavra-chave no descritivo, conta por omissão.

### Suposições a validar com um contabilista certificado

- Plano de contas: excerto do código de contas SNC (`app/plano_snc.py`); cada gabinete terá o seu.
- Campos da declaração periódica: 20 (imobilizado), 21/23/22 (existências), 24 (outros bens e serviços); usamos os mesmos para Açores e Madeira.
- Percentagens de dedução por palavra-chave (gasóleo 50%, gasolina 0%, refeições 0%, deslocações 0%) seguem o art. 21.º do CIVA nos casos comuns.
- Autoliquidação calculada à taxa normal do Continente (23%); campo da DP a confirmar.
- Taxas de IVA em `app/modelo.py` (Continente 6/13/23, Açores 4/9/16, Madeira 4/12/22), a confirmar a cada Orçamento do Estado.

### Limitações do protótipo

- Os utilizadores são uma lista fixa numa variável; ainda não há perfis nem acesso limitado a certas empresas. Uma instalação serve um gabinete.
- Não guarda a fotografia nem o PDF da fatura, só os dados lidos.
- Não exporta SAF-T nem cria diários; mostra e grava a proposta.
- Só uma conta de gasto por fatura (sem divisão por linhas).

## Como experimentar

Precisa de Python 3.11 ou mais recente.

```bash
python -m venv .venv
source .venv/bin/activate          # no Windows: .venv\Scripts\activate
pip install -r requirements.txt
uvicorn app.main:app --reload
```

Abrir http://localhost:8000 no navegador.

Para ligar a leitura por IA (faturas sem QR), definir a chave da API da Anthropic antes de arrancar:

```bash
export ANTHROPIC_API_KEY=...       # no Windows: set ANTHROPIC_API_KEY=...
```

Regras fixas do contabilista por fornecedor podem ser postas em `dados/regras.json`:

```json
{ "509999999": { "512345678": { "conta": "6262", "deducao": 100, "nota": "Telecomunicações" } } }
```

## Base de dados

| Variável | Para que serve |
|---|---|
| `DATABASE_URL` | Endereço da base PostgreSQL. Sem ela, os dados ficam em ficheiros JSON na pasta `dados/`, só para experimentar. |
| `HLJ_UTILIZADORES` | Quem pode entrar: `ana:palavra-passe-longa;rui:outra-palavra-passe` (12 caracteres ou mais). Obrigatória com `DATABASE_URL`. |

As tabelas (`app/esquema.sql`) são criadas no primeiro arranque: empresas, fornecedores, regras, faturas e linhas de lançamento.
A base recusa o mesmo documento duas vezes na mesma empresa. "Apagar" um lançamento marca-o como anulado, com quem e quando.
Com PostgreSQL, as regras fixas do contabilista ficam na tabela `regras` em vez de `dados/regras.json`.

### Pôr na internet (Render, Frankfurt)

O ficheiro `render.yaml` descreve o servidor e a base de dados, ambos na União Europeia. No Render: **New > Blueprint**,
escolher este repositório e preencher `HLJ_UTILIZADORES`. É um serviço pago; confirmar os preços em render.com/pricing.
A app de telemóvel fica em `https://<endereço>/movel/`. Para ler faturas sem QR, juntar `ANTHROPIC_API_KEY` nas variáveis do serviço.

## App de telemóvel (`movel/`)

Página para o iPhone (ou qualquer telemóvel): fotografa a fatura ou abre um PDF, lê o QR code no próprio aparelho,
sugere o lançamento e guarda o que for confirmado. Não precisa do servidor Python.

- Publicada como página privada no claude.ai, guarda os lançamentos na conta do dono e usa a IA do Claude para faturas sem QR.
- Aberta a partir do servidor, em `/movel/`, grava na mesma base de dados que o ecrã do contabilista em `/`.
- A página do claude.ai não consegue falar com o servidor; os lançamentos feitos lá ficam lá.
- As regras estão em `movel/contabilidade.js`, uma tradução das do Python. Ao mudar uma regra, mudar nos dois lados:
  `tests/test_movel.py` compara os resultados (precisa do Node.js).

## Testes

```bash
pip install -r requirements-dev.txt
python -m pytest
```

Para testar também com PostgreSQL, indicar uma base só para testes (é apagada): `HLJ_TESTE_BD=postgresql://... python -m pytest`.

## Estrutura

| Ficheiro | O que faz |
|---|---|
| `app/qr_at.py` | Lê e valida o texto do QR code da AT |
| `app/leitor.py` | Encontra o QR em imagens e PDF |
| `app/ocr_ia.py` | Leitura por IA para faturas sem QR |
| `app/lancamento.py` | Proposta de lançamento SNC com IVA |
| `app/plano_snc.py` | Contas SNC, campos da DP e regras por palavra-chave |
| `app/armazem.py` | Guarda lançamentos e aprende por fornecedor: PostgreSQL (`armazem_pg.py`) ou JSON (`armazem_json.py`) |
| `app/esquema.sql` | Tabelas da base de dados |
| `app/acesso.py` | Utilizadores e palavra-passe |
| `app/main.py` | Servidor web (FastAPI) |
| `app/static/index.html` | Ecrã do contabilista |

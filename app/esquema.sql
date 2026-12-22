-- Base de dados do gabinete (PostgreSQL 15 ou mais recente). Corre em cada arranque, por isso só cria o que falta.

CREATE TABLE IF NOT EXISTS empresas (
    id        bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    nif       text NOT NULL UNIQUE,             -- '-' quando a fatura não diz a que empresa pertence
    criada_em timestamptz NOT NULL DEFAULT now()
);

-- O que se aprendeu com as confirmações, por empresa e fornecedor
CREATE TABLE IF NOT EXISTS fornecedores (
    empresa_id    bigint NOT NULL REFERENCES empresas,
    nif           text NOT NULL,
    nome          text NOT NULL DEFAULT '',
    conta_gasto   text NOT NULL,
    deducao_iva   smallint NOT NULL CHECK (deducao_iva BETWEEN 0 AND 100),
    vezes         integer NOT NULL DEFAULT 1,
    atualizado_em timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (empresa_id, nif)
);

-- Regras fixas do contabilista; passam à frente do que se aprendeu
CREATE TABLE IF NOT EXISTS regras (
    empresa_id  bigint NOT NULL REFERENCES empresas,
    nif         text NOT NULL,
    conta       text NOT NULL,
    deducao     smallint NOT NULL DEFAULT 100 CHECK (deducao BETWEEN 0 AND 100),
    nota        text NOT NULL DEFAULT '',
    PRIMARY KEY (empresa_id, nif)
);

CREATE TABLE IF NOT EXISTS faturas (
    id             bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    empresa_id     bigint NOT NULL REFERENCES empresas,
    chave          text NOT NULL,               -- NIF do fornecedor | ATCUD | número
    nif_emitente   text NOT NULL,
    tipo_documento text NOT NULL,
    numero         text NOT NULL,
    data           date,
    total          numeric(14,2) NOT NULL,
    dados          jsonb NOT NULL,              -- tudo o que foi lido da fatura
    proposta       jsonb NOT NULL,              -- lançamento confirmado, sem as linhas
    confirmado_por text NOT NULL,
    confirmado_em  timestamptz NOT NULL DEFAULT now(),
    anulado_por    text,
    anulado_em     timestamptz
);
-- O mesmo documento só pode estar lançado uma vez; os anulados ficam guardados e não contam
CREATE UNIQUE INDEX IF NOT EXISTS faturas_sem_repetidas ON faturas (empresa_id, chave) WHERE anulado_em IS NULL;
CREATE INDEX IF NOT EXISTS faturas_por_data ON faturas (empresa_id, data);

CREATE TABLE IF NOT EXISTS linhas_lancamento (
    fatura_id bigint NOT NULL REFERENCES faturas,
    ordem     smallint NOT NULL,
    conta     text NOT NULL,
    nome_conta text NOT NULL,
    descricao text NOT NULL,
    debito    numeric(14,2) NOT NULL,
    credito   numeric(14,2) NOT NULL,
    campo_dp  text NOT NULL DEFAULT '',
    PRIMARY KEY (fatura_id, ordem)
);
CREATE INDEX IF NOT EXISTS linhas_por_conta ON linhas_lancamento (conta);

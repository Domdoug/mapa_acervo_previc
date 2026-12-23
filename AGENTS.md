# Acervo de normativos da previdência

Cópia local dos atos do Busca-Normas da PREVIC e de atos do Ministério da
Previdência (RPPS), convertidos em Markdown para leitura, busca e consulta.

## Como consultar

```text
uv run previc buscar duração do passivo --json
uv run previc buscar taxa de juros --tipo "Resolução CNPC" --ano 2018 --json
uv run previc buscar licenciamento --situacao vigente --json
```

- Cada resultado traz ato, situação, versão, artigo, trecho e caminho do
  Markdown. Leia o artigo inteiro no arquivo antes de responder.
- A busca ignora acentos e maiúsculas. Primeiro vem a frase exata.
- Buscar pelo nome, como `buscar Portaria MTP 1467/2022`, traz primeiro o ato.
- `--redacao-anterior` inclui o texto riscado. `--tudo` inclui outras versões,
  documentos de apoio e a coletânea.
- Se faltar o índice: `uv run previc indexar`.

## Como interpretar

- **Texto entre `~~` não vale mais.** É a redação anterior, mantida como
  histórico. Nunca a apresente como regra vigente.
- Confira `situacao` nos metadados antes de citar:
  - `vigente`, `alterado` e `revogado` seguem o que o Busca-Normas informa;
  - `a-confirmar` indica ato do Ministério, cuja página não informa vigência.
- Confira `versao_texto`. Se a situação for `alterado` e a versão for
  `publicação original`, o texto não traz as alterações: veja `alterada_por`.
- `extracao` com `ocr` indica leitura de imagem, sujeita a erro. Confira no PDF.
- O acervo não substitui o Diário Oficial nem equivale a parecer jurídico.

## Como citar

Informe ato, dispositivo, versão e endereço do campo `fonte`. Exemplo:
Resolução Previc nº 23/2023, art. 48, versão consolidada até 17/12/2025.

## Estrutura

| Caminho | Conteúdo |
|---|---|
| `normas/<tipo>/<ano>/*.md` | texto dos atos |
| `fonte/<tipo>/<ano>/*.pdf` | PDFs originais (fora do Git) |
| `catalogo/atos.jsonl` | um ato por linha, com relações e SHA-256 |
| `catalogo/correcoes.toml` | acertos manuais, com motivo |
| `catalogo/falhas.jsonl` | pendências atuais |
| `fontes_complementares.toml` | páginas do Ministério acompanhadas |
| `docs/mapa_acervo.html` | mapa do acervo |

`normas/`, `docs/mapa_acervo.html` e `catalogo/*.jsonl` são gerados. Não os
edite à mão: corrija em `catalogo/correcoes.toml` ou no programa.

## Ao alterar o programa

```text
uv run ruff format --check .
uv run ruff check .
uv run mypy
uv run pytest -q
```

Os testes não acessam a internet nem exigem o Tesseract. No Busca-Normas, use
só a API `bnmapi.exe`, a única área liberada pelo `robots.txt` do portal.

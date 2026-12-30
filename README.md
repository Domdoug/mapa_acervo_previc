# Acervo de normativos da previdência

Baixa, cataloga e converte em Markdown os atos do
[Busca-Normas da PREVIC](https://previc.bnweb.org/bnportal/pt-BR/) e atos do
Ministério da Previdência sobre RPPS. Serve para ler, pesquisar e consultar com
IA mesmo quando o portal está fora do ar.

## Instalação

Requer Python 3.14 e [uv](https://docs.astral.sh/uv/).

```powershell
uv sync
```

### OCR

Alguns PDFs são imagens. Para lê-los, instale o
[Tesseract](https://github.com/tesseract-ocr/tesseract) com o idioma `por`. Se
ele não estiver no `PATH`, informe onde está:

```powershell
$env:PREVIC_TESSERACT = "C:\caminho\tesseract.exe"
```

```powershell
$env:PREVIC_TESSDATA = "C:\caminho\tessdata"
```

Sem o Tesseract, o restante funciona e esses atos ficam como pendência.

## Uso

| Objetivo | Comando |
|---|---|
| Baixar e converter tudo | `uv run previc completo` |
| Trazer novidades e tentar as pendências | `uv run previc atualizar` |
| Também detectar PDFs trocados na fonte | `uv run previc atualizar --conferir-arquivos` |
| Pesquisar | `uv run previc buscar duração do passivo` |

A coleta pode ser interrompida: `uv run previc atualizar` continua do ponto em que
ela parou. Se a fonte deixar de responder, o programa para e avisa.

As etapas também rodam separadas: `catalogar`, `baixar`, `converter`, `indexar`
e `mapa`. `baixar`, `converter` e `buscar` aceitam `--tipo`, `--ano`, `--numero`
e `--origem`:

```powershell
uv run previc baixar --tipo "Resolução Previc" --numero 23 --ano 2023
```

```powershell
uv run previc converter --tipo "Resolução Previc" --numero 23 --ano 2023
```

```powershell
uv run previc buscar taxa de juros --situacao vigente
```

A busca ignora acentos. Ela deixa de fora o texto riscado, as outras versões, os
documentos de apoio e a coletânea; use `--redacao-anterior` e `--tudo` para
incluí-los. `--json` gera saída para programas e IA.

Código de saída: `0` sem pendências, `1` com pendências, `2` erro.

## Pastas

| Caminho | Conteúdo |
|---|---|
| `normas/<tipo>/<ano>/` | atos em Markdown |
| `fonte/<tipo>/<ano>/` | PDFs originais, fora do Git |
| `catalogo/atos.jsonl` | dados, relações e SHA-256 de cada ato |
| `catalogo/falhas.jsonl` | pendências |
| `catalogo/correcoes.toml` | acertos manuais do catálogo |
| `docs/mapa_acervo.html` | mapa do acervo |
| `indice/` | índice de busca, fora do Git |

## Mapa do acervo

Abra `docs/mapa_acervo.html` no navegador. Cada número é a quantidade de atos de
um tipo em um ano; clique nele para ver a lista e abrir o texto ou o PDF. A cor
mostra o que falta baixar ou converter, e as pendências aparecem no fim.

## Acrescentar uma norma

Para atos fora do Busca-Normas, edite `fontes_complementares.toml` e rode
`uv run previc atualizar`:

```toml
[[ato]]
url = "https://www.gov.br/.../portaria.pdf"
tipo = "Portaria MPS"
orgao = "MPS"
titulo = "Portaria MPS nº 1, de 2 de janeiro de 2026"
```

Normas do CMN e do Banco Central vêm do site deles, com a situação informada:

```toml
[[banco_central]]
tipo = "Resolução CMN"
numero = "5272"
```

`[[pagina]]` acompanha uma página inteira e traz os PDFs publicados nela.

Se o ato está no Busca-Normas, mas sem arquivo, indique outro endereço oficial em
`catalogo/correcoes.toml`: um PDF ou a página do ato no Diário Oficial.

```toml
[[correcao]]
id = "bn1721"
campo = "documento"
valor = "https://normativos.bcb.gov.br/.../Res_3305_v2_L.pdf"
descricao = "PDF do Banco Central"
motivo = "o Busca-Normas só traz a página do Diário Oficial"
```
## Disponibilidade dos documentos originais

A versão disponibilizada pelo GitHub Pages permite consultar e pesquisar o acervo de atos normativos, acessar os documentos convertidos para Markdown e navegar pelos links das fontes oficiais.
Os arquivos PDF e demais documentos originais armazenados na pasta `fonte/` não são versionados no GitHub, a fim de evitar o aumento excessivo do tamanho do repositório.
Para acessar o acervo completo, incluindo os documentos originais, é necessário clonar o repositório e executar localmente os procedimentos de obtenção e processamento dos arquivos descritos neste README.
Essa abordagem mantém o repositório leve, facilita sua distribuição e preserva a reprodutibilidade do projeto.

## Limites

- O acervo cobre o que as fontes publicam; o portal não é exaustivo.
- A situação (vigente, alterado, revogado) é a informada pelo Busca-Normas. Atos
  do Ministério ficam como `a-confirmar`.
- Texto entre `~~` é redação anterior. Texto lido por OCR pode ter erros e não
  mostra riscos.
- O Markdown é uma cópia de trabalho. Em caso de dúvida, vale o PDF, e acima
  dele o Diário Oficial da União.

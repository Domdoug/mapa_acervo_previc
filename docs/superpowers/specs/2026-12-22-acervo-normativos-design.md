# Acervo local de normativos da previdência — desenho

Data: 2026-12-22. Estado: **aprovado pelo responsável em 2026-12-22**.

Os itens marcados com **[proposta]** foram escolhas do desenvolvedor, aprovadas
com o documento. Os demais foram decididos pelo responsável ou medidos nas
fontes.

## 1. Intenção

O trabalho atuarial depende da legislação em vigor. O portal da PREVIC às vezes
sai do ar à noite e nos fins de semana, e os documentos na web podem ser
alterados pelo dono do site. O projeto cria um acervo local, rastreável e
pesquisável para leitura, busca e consulta por IA.

É uma aplicação própria e independente. No futuro, ela poderá ser formatada
como módulo do Sistema Atuarial (`modelo_atuarial_claude`).

## 2. Objetivos e limites

**Objetivos**

1. Baixar todos os atos do Busca-Normas da PREVIC e os de fontes complementares.
2. Organizar originais e Markdowns por tipo e ano.
3. Gerar Markdown limpo, com tabela de metadados, no estilo do projeto `leis`.
4. Buscar no acervo local, com filtros.
5. Atualizar o acervo e baixar tipos ou atos específicos.
6. Acompanhar a cobertura em um mapa do acervo.

**Fora desta versão**

- Gravar ou sugerir linhas no `normativos.csv` do Sistema Atuarial. Será
  discutido quando esta aplicação estiver estruturada.
- Coletor automático dos cards de normas da PREVIC no gov.br.
- Chat próprio ou chamada a serviço de IA.
- Extrair tabelas de cálculo, como a ETTJ, para banco de dados.
- **[proposta]** Legislação do RGPS. As páginas do Ministério levam a leis e
  decretos por outro caminho, e o Sistema Atuarial trata de EFPC e RPPS
  (DEC-035). Pode entrar depois pela lista complementar.

**O que seria fracasso, mesmo funcionando**

- Apresentar redação revogada como se fosse vigente.
- Omitir em silêncio um ato que não foi baixado ou convertido.
- Perder a versão anterior de um PDF trocado na origem.

## 3. Fontes, como medidas em 2026-12-22

### 3.1 Busca-Normas (fonte principal)

- Portal Angular sobre BNWeb, com API JSON pública:
  `https://previc.bnweb.org/scripts/bnweb/bnmapi.exe`.
- Lista: `router=search`, com `exp_default=^(ACP/TIPO)`. Aceita 200 registros
  por página, ou seja, 11 requisições para tudo.
- PDF: `router=upload/<cod_anexo>`. O `robots.txt` libera essa API e bloqueia
  `/bnweb/` e outros executáveis; o coletor usa só a API.
- 2.169 atos, 31 tipos, 1974 a 2026, 2.233 PDFs próprios (cerca de 0,5 GB,
  estimativa por amostra).
- Relações entre atos em `andamentos`: revoga, altera, prorroga, retifica.
- Anexos com `cod_fonte` pertencem a outro ato e devem ser ignorados.
- Em 25 atos, o ano do título difere do ano do campo de data. Três títulos não
  têm ano legível.
- Três atos não têm PDF: Portaria Previc 208/2019 (só link da intranet),
  Portaria Previc 884/2018 e Resolução CMN 3.305/2005 (links do DOU). O
  responsável informou que a 208/2019 só tramitou internamente e não a encontrou
  no acervo da Abrapp; ela fica como pendência conhecida.
- Há três títulos repetidos; o código do portal é o identificador seguro.
- O portal não é exaustivo. Em 2022, por exemplo, a numeração das Portarias
  Previc chega a 1.325, e há 33 no portal.

### 3.2 Ministério da Previdência Social (fontes complementares)

Base: `https://www.gov.br/previdencia/pt-br/assuntos/`. São páginas HTML
simples, com links diretos.

| Página | Conteúdo |
|---|---|
| `rpps/legislacao-dos-rpps/notas-tecnicas` | cerca de 90 notas |
| `rpps/legislacao-dos-rpps/notas-de-edicao-ou-alteracao-de-atos-normativos` | 9 notas |
| `rpps/legislacao-dos-rpps/oficios-circulares` | 10 ofícios |
| `rpps/legislacao-dos-rpps/orientacoes` | 4 orientações, inclusive a 3/2026 |
| `rpps/legislacao-dos-rpps/pareceres` | 23 pareceres |
| `rpps/destaques/portaria-mtp-no-1-467-de-02-junho-de-2022` | Portaria MTP 1.467/2022 |
| `previdencia-complementar/coletanea-de-normas` | coletânea de normas, 670 páginas |

O PDF da Portaria 1.467 traz a data da atualização no próprio nome
(`...Atualizadaat29dez2025.pdf`), então seu endereço tende a mudar. Por isso o
coletor acompanha a **página**, não só o PDF. Da coletânea, interessa apenas a
edição atual de normas, sem a de jurisprudência.

## 4. Abordagens consideradas

| Abordagem | Vantagem | Desvantagem |
|---|---|---|
| A. Script único | rápido de escrever | mistura baixar e converter; difícil de testar e retomar |
| **B. Etapas separadas, catálogo em texto (escolhida)** | reconverte sem baixar; retoma; `git diff` mostra o que mudou | mais estrutura inicial |
| C. Etapas separadas, SQLite como catálogo | consultas mais ricas | o Git não mostra diferenças do banco |

Quanto às fontes, o responsável escolheu Busca-Normas mais lista complementar
com links oficiais. As alternativas eram só o Busca-Normas ou incluir também os
cards do gov.br.

## 5. Estrutura

```text
previc/
├── src/previc/                     pacote Python
├── tests/                          testes sem rede
├── fontes_complementares.toml      páginas e links escolhidos pelo responsável
├── catalogo/
│   ├── atos.jsonl                  um ato por linha, em ordem estável
│   ├── correcoes.toml              acertos manuais, com motivo
│   └── falhas.jsonl                pendências atuais, com motivo
├── fonte/<tipo>/<ano>/*.pdf        originais imutáveis (fora do Git)
├── normas/<tipo>/<ano>/*.md        Markdowns (no Git)
├── indice/                         busca, regenerável (fora do Git)
└── docs/mapa_acervo.html           mapa do acervo
```

- PDFs ficam fora do Git, com SHA-256 no catálogo, como na DEC-029.
- **[proposta]** Nome do arquivo: tipo, número, data e identificador da origem,
  como `portaria-previc-1020-2026-12-15-bn2265.md`.
- **[proposta]** O ano da pasta vem do título. Sem ano legível, usa-se a data do
  documento e, por fim, a de publicação. `correcoes.toml` prevalece. Toda
  divergência aparece no mapa.

### Lista complementar

```toml
[[pagina]]                      # baixa todos os documentos listados
url   = "https://www.gov.br/previdencia/.../orientacoes"
tipo  = "orientacao-mps"
orgao = "MPS"

[[pagina]]                      # baixa só o link que casar com o filtro
url    = "https://www.gov.br/previdencia/.../portaria-mtp-no-1-467-..."
tipo   = "portaria-mtp"
orgao  = "MTP"
filtro = "Portaria MTP nº 1.467"

[[ato]]                         # link direto de um PDF
url    = "https://..."
titulo = "Portaria Previc nº 344, de 19 de abril de 2023"
tipo   = "portaria-previc"
orgao  = "Previc"
```

**[proposta]** O identificador desses atos vem do título, não do endereço. Se o
link mudar e o título continuar igual, trata-se de nova versão do mesmo ato.

## 6. Comandos

```text
previc completo                    cataloga, baixa, converte, indexa e gera o mapa
previc atualizar                   só novos, alterados e pendentes
previc catalogar | baixar | converter | indexar | mapa
previc baixar --tipo "Resolução CNPC" --ano 2024
previc baixar --tipo "Portaria Previc" --numero 1020 --ano 2026
previc buscar "duração do passivo" --tipo ... --ano ... --situacao ...
```

Os filtros `--tipo`, `--ano`, `--numero` e `--origem` valem para baixar e
converter. O programa executado sem comando mostra a ajuda e não baixa nada.

## 7. Comportamento

### 7.1 Catalogar

- Compara o catálogo recebido com o anterior e informa incluídos, alterados e
  ausentes. Um ato que some da origem é marcado como ausente, nunca apagado.
- Se a contagem recebida não bater com o total informado pela API, a operação
  falha sem substituir o catálogo.

### 7.2 Baixar

- Requisições em sequência, com pausa, nova tentativa em erro transitório e
  identificação genérica do programa, sem dados pessoais.
- Só aceita arquivo que comece com a assinatura de PDF. Grava em arquivo
  temporário e renomeia no fim; uma interrupção não deixa PDF pela metade.
- PDF já baixado e com hash correto não é baixado de novo.
- Se o conteúdo mudar, a versão anterior é preservada com seu hash no nome.
- Limite conhecido: troca silenciosa de um PDF sob o mesmo código não aparece
  nos metadados. `previc atualizar --conferir-arquivos` baixa de novo e compara.
- Itens que não são PDF, como planilhas, são registrados em `falhas.jsonl`.

### 7.3 Escolher o texto principal

Todos os PDFs próprios do ato são baixados e recebem um papel: `principal`,
`versao`, `anexo`, `retificacao` ou `apoio` (pareceres, notas e AIR).

A ordem de preferência para o principal é: **CONSOLIDADA**, COMPILADA, com
alterações, publicação original. O responsável escolheu a consolidada porque
ela mantém a redação anterior.

O documento só pode ser principal se tratar do próprio ato. A Resolução Previc
26/2025, por exemplo, traz como anexo a consolidada da Resolução **23/2023**;
o mesmo ocorre na Portaria 995/2025 e na Resolução CMN 5.202/2025.

`correcoes.toml` resolve exceções. Cada documento gera um Markdown, e o do
principal tem links para os demais.

### 7.4 Converter

Na consolidada da Resolução 23/2023, 46.062 de 393.099 caracteres (12%) são
redação anterior, marcada só por um risco desenhado sobre o texto. A versão
oficial da Portaria MTP 1.467/2022 não traz a redação anterior. Portanto:

- O texto riscado é detectado pela posição dos traços e gravado como
  `~~texto~~`. Ele nunca aparece sem essa marca.
- Linhas quebradas são reunidas em parágrafos; artigos, capítulos e anexos
  recebem destaque; tabelas viram tabelas Markdown quando a extração é segura.
- Cabeçalhos e rodapés da página do DOU são removidos do texto, mas edição,
  seção e página vão para os metadados.
- Página sem texto passa por OCR (Tesseract em português). Na amostra de 89
  PDFs, 3 não tinham texto algum. O caminho do programa é configurável; se ele
  não existir, o ato fica como `ocr-pendente`.
- OCR não detecta risco. Esses arquivos levam um aviso nos metadados.
- Conferência: o Markdown deve conservar o texto do PDF, descontado o que foi
  removido por regra. Perda acima do limite vira pendência, não sucesso.

Metadados no cabeçalho YAML, que o GitHub mostra como tabela:

```yaml
---
titulo: "Resolução Previc nº 23, de 14 de agosto de 2023"
orgao: "Previc"
tipo: "Resolução Previc"
numero: "23"
data: 2023-08-14
situacao: "alterado"
revogada: ""
alterada_por: ["Resolução Previc 24, de 21 de novembro de 2023"]
versao_texto: "consolidada até 17/12/2025"
redacao_anterior: "marcada com ~~riscado~~"
publicacao: "..."
ementa: "..."
fonte: "https://previc.bnweb.org/bnportal/pt-BR/search/49"
sha256_pdf: "..."
extracao: "texto"
baixado_em: 2026-12-22
---
```

**[proposta]** `situacao` recebe `vigente`, `alterado`, `revogado` ou
`a-confirmar`. Os três primeiros seguem o que o Busca-Normas informa, o que não
equivale a parecer jurídico. Atos do Ministério entram como `a-confirmar`, pois
as páginas não informam vigência.

### 7.5 Buscar

- Índice SQLite FTS5 da biblioteca padrão, sem diferenciar acentos ou
  maiúsculas. É derivado dos Markdowns e pode ser apagado e refeito.
- Cada resultado mostra título, situação, versão do texto, trecho e caminho.
- Por padrão, ignora a redação anterior; `--redacao-anterior` a inclui, sempre
  identificada.
- **[proposta]** Também ignora versões alternativas, documentos de apoio e a
  coletânea, que repetem textos. `--tudo` os inclui.
- `--json` entrega o resultado para uso por IA. Um `AGENTS.md` ensinará a
  consultar o acervo e a respeitar situação e texto riscado.

### 7.6 Mapa do acervo

Página HTML única, que abre em qualquer navegador e não depende de rede.

```text
 Catalogados | Baixados | Convertidos | OCR | Pendências

 Tipo \ Ano         2022   2023   2024   2025   2026
 Portaria Previc     ██     ██     ██     ██     ▒▒     clique: lista os atos
 Resolução CNPC      ██     ██     ██     ░░     ██
 Orientação MPS      ··     ··     ··     ··     ██

 ██ completo   ▒▒ com pendência   ░░ não baixado   ·· sem atos
```

A lista da célula mostra título, situação e links para o Markdown e o PDF. Há
filtros por origem, tipo e situação, além de uma seção de pendências e de datas
divergentes. O arquivo é gerado por `previc mapa` a partir do catálogo e refeito
ao fim de `completo` e `atualizar`; ninguém o edita à mão. A cor nunca é o único
sinal: cada célula também traz os números.

## 8. Restrições técnicas

- Python 3.14, `uv`, `pytest`, `ruff` e `mypy` estrito, como no Sistema Atuarial.
- Código de domínio em português (DEC-040).
- Dependências: `requests`, `lxml` e `pymupdf`. Sem navegador automatizado.
- O pacote não importa nada do Sistema Atuarial nem usa seus caminhos.
- Testes não acessam a rede; usam respostas reduzidas e PDFs gerados no teste.

## 9. Estágios e commits propostos

Ao fim de cada estágio: testes, resumo para conferência e mensagem de commit
sugerida. O responsável faz commit e push.

| # | Entrega | Commit sugerido |
|---|---|---|
| 0 | Este desenho e o plano | `docs: registra desenho do acervo de normativos` |
| 1 | Pacote, ferramentas de qualidade e `.gitignore` | `chore: estrutura pacote e ferramentas de qualidade` |
| 2 | Catálogo do Busca-Normas | `feat: cataloga atos do Busca-Normas` |
| 3 | Download com filtros e retomada | `feat: baixa PDFs com verificação de integridade` |
| 4 | Fontes complementares do Ministério | `feat: inclui fontes complementares` |
| 5 | Conversão, com texto riscado | `feat: converte PDFs em Markdown com redação anterior` |
| 6 | OCR | `feat: aplica OCR a páginas sem texto` |
| 7 | Busca local e `AGENTS.md` | `feat: adiciona busca no acervo local` |
| 8 | Mapa do acervo | `feat: gera mapa do acervo` |
| 9 | Coleta completa e README | `data: adiciona acervo completo de normativos` |

Antes da coleta completa, um piloto inclui as quatro normas que motivaram o
projeto, um ofício que precisa de OCR e atos com vários PDFs.

## 10. Critérios de aceite

1. O catálogo tem o mesmo total informado pela API na data da coleta.
2. Todo ato tem Markdown ou pendência explicada; a soma fecha com o catálogo.
3. Portaria Previc 324/2026, Resolução Previc 23/2023, Portaria MTP 1.467/2022 e
   Orientação 3/2026 estão no acervo e são encontradas pela busca.
4. Na Resolução 23/2023, a redação antiga do art. 4º (prazo de 30 de junho)
   aparece riscada, e a atual (31 de agosto), sem risco.
5. Repetir `atualizar` sem mudança na origem não altera nenhum arquivo do Git.
6. Busca, leitura e mapa funcionam com a rede desligada.

## 11. A cargo do desenvolvedor

Divisão interna dos módulos, duração da pausa entre requisições, limite da
conferência de texto, regras finas de limpeza e aparência do mapa.

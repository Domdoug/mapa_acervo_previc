# Acervo Local de Normativos — Plano de Implementação

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** criar o programa `previc`, que cataloga, baixa, converte em Markdown, pesquisa e mapeia os normativos da PREVIC e do Ministério da Previdência.

**Architecture:** etapas independentes que se comunicam por arquivos: catálogo em JSONL, PDFs em `fonte/`, Markdowns em `normas/`. Busca (SQLite FTS5) e mapa (HTML) são derivados e podem ser refeitos. Só `rede.py` acessa a rede.

**Tech Stack:** Python 3.14, uv, requests, lxml, PyMuPDF, SQLite FTS5, Tesseract (opcional); pytest, ruff, mypy.

**Spec:** [2026-12-22-acervo-normativos-design.md](../specs/2026-12-22-acervo-normativos-design.md)

## Global Constraints

- Python `>=3.14`; dependências só `requests`, `lxml`, `pymupdf`; sem navegador automatizado.
- Domínio em português; `mypy` estrito; avisos são erros nos testes. Exceção só com linha própria e justificativa no `pyproject.toml`.
- Testes não acessam a rede nem dependem do Tesseract instalado.
- Nada importa ou usa caminhos do Sistema Atuarial; `normativos.csv` está fora do escopo.
- Rede: em sequência, pausa padrão de 0,5 s, 3 tentativas, User-Agent `Mozilla/5.0 (coletor de normas; uso pessoal)`, sem dados pessoais. No Busca-Normas, só `https://previc.bnweb.org/scripts/bnweb/bnmapi.exe`.
- Todo texto é gravado em UTF-8 com `\n`. Arquivos são gravados em temporário e renomeados.
- PDFs, `indice/` e `.venv` ficam fora do Git; catálogo, `normas/` e `docs/mapa_acervo.html` entram.
- Texto riscado nunca aparece sem `~~`.
- Portão de cada tarefa, na raiz: `uv run ruff format --check . && uv run ruff check . && uv run mypy && uv run pytest -q`, tudo sem falhas.
- Commits em português, `tipo: resumo` com até 72 caracteres, na branch `main`. O push é do responsável.

## Review Focus

1. **Portal fora do ar ou respondendo HTML com status 200:** mensagem clara, código 2 e catálogo anterior intacto (Tarefa 2).
2. **Interrupção no meio do download:** nenhum PDF parcial é aceito; a próxima execução retoma (Tarefa 3).
3. **Títulos longos ou com caracteres proibidos no Windows (`/ : ? "`):** nomes válidos, curtos e únicos (Tarefa 1).
4. **Busca com pontuação, como `art. 4º`, `23/2023` ou aspas soltas:** resultado ou "nada encontrado", nunca erro de sintaxe do FTS5 (Tarefa 8).
5. **Saída com acentos em terminal ou redirecionamento cp1252 do Windows:** não falha (Tarefa 2).

## Arquivos

| Arquivo | Responsabilidade |
|---|---|
| `src/previc/modelo.py` | tipos de dados |
| `src/previc/texto.py` | slug, números, datas e nomes de arquivo |
| `src/previc/catalogo.py` | ler, gravar, comparar e corrigir o catálogo; pendências |
| `src/previc/rede.py` | sessão HTTP com pausa e novas tentativas |
| `src/previc/busca_normas.py` | API do BNWeb → `Ato` |
| `src/previc/complementares.py` | lista complementar → `Ato` |
| `src/previc/papeis.py` | papel de cada documento |
| `src/previc/baixar.py` | download e integridade |
| `src/previc/pdf.py` | PDF → linhas com marca de risco e tabelas |
| `src/previc/ocr.py` | Tesseract |
| `src/previc/converter.py` | linhas → Markdown, metadados e conferência |
| `src/previc/indice.py` | índice e busca |
| `src/previc/mapa.py`, `mapa_modelo.html` | mapa do acervo |
| `src/previc/cli.py`, `__main__.py` | comandos |

---

### Task 1: Pacote, tipos e catálogo em arquivo

**Files:**
- Create: `src/previc/{__init__,modelo,texto,catalogo}.py`, `catalogo/correcoes.toml`, `tests/{test_texto,test_catalogo}.py`
- Modify: `pyproject.toml`, `.gitignore`, `.gitattributes`
- Delete: `main.py` (só o exemplo do `uv init`)

**Interfaces — Produces:**

```python
# modelo.py — dataclasses frozen
type Papel = Literal["principal", "versao", "anexo", "retificacao", "apoio"]
type Situacao = Literal["vigente", "alterado", "revogado", "a-confirmar"]
class Documento: id: str; descricao: str; arquivo: str; url: str; papel: Papel = "principal"; caminho: str = ""; sha256: str = ""; bytes: int = 0; baixado_em: str = ""; anteriores: tuple[str, ...] = ()
class Relacao: tipo: str; direcao: int; alvo_id: str; alvo_titulo: str     # direcao 1 = este ato sofreu
class Ato: id: str; origem: str; tipo: str; orgao: str; numero: str; titulo: str; ementa: str; data: str; data_publicacao: str; ano: int; situacao: Situacao; url: str; links: tuple[str, ...] = (); relacoes: tuple[Relacao, ...] = (); documentos: tuple[Documento, ...] = (); ausente: bool = False; divergencia: str = ""
class Falha: ato_id: str; documento_id: str; etapa: str; motivo: str       # etapa: catalogar | baixar | converter
class Filtro: tipo: str = ""; ano: int | None = None; numero: str = ""; origem: str = ""
# texto.py
def slug(texto: str, maximo: int = 100) -> str
def numero_do_titulo(titulo: str) -> str              # "1020"; "" se não houver
def data_do_titulo(titulo: str) -> date | None
def ano_do_titulo(titulo: str) -> int | None
def nome_base(ato: Ato) -> str
def nome_documento(ato: Ato, doc: Documento) -> str   # sem extensão
# catalogo.py
class ErroCatalogo(ValueError)
def ler_atos(caminho: Path) -> tuple[Ato, ...]         # vazio se o arquivo não existir
def gravar_atos(caminho: Path, atos: Iterable[Ato]) -> None
def ler_falhas(caminho: Path) -> tuple[Falha, ...]
def gravar_falhas(caminho: Path, falhas: Iterable[Falha]) -> None
def gravar_texto(caminho: Path, texto: str) -> bool    # False se já era igual
def aplicar_correcoes(atos: Sequence[Ato], caminho: Path) -> tuple[Ato, ...]
def filtrar(atos: Sequence[Ato], filtro: Filtro) -> tuple[Ato, ...]
def mesclar(antigos: Sequence[Ato], novos: Sequence[Ato], origem: str) -> tuple[tuple[Ato, ...], Mudancas]
class Mudancas: incluidos: tuple[str, ...]; alterados: tuple[str, ...]; ausentes: tuple[str, ...]
```

- [ ] **Step 1: Configurar o projeto**

`pyproject.toml` no molde do Sistema Atuarial: `uv_build`, `link-mode = "copy"`, script `previc = "previc.cli:main"`, mesmas regras de ruff e mypy estrito para `src` e `tests`. Dev: `pytest`, `ruff`, `mypy`, `types-requests`, `lxml-stubs`; para `pymupdf`, `ignore_missing_imports`. `.gitignore`: `/fonte/`, `/indice/`, caches. `.gitattributes`: `*.jsonl` e `*.html` com `eol=lf`; `*.pdf binary`. Rodar `uv sync`.

- [ ] **Step 2: Escrever os testes**

```python
def test_numero_e_data_do_titulo():
    t = "Portaria Previc n.º 1.020, de 15 de dezembro de 2026"
    assert numero_do_titulo(t) == "1020"
    assert data_do_titulo(t) == date(2026, 12, 15)
    assert data_do_titulo("Portaria MPS nº 2, de 1º de março de 2008") == date(2008, 3, 1)
    assert ano_do_titulo("Portaria Previc n.º 1.024, de 4 de novembto de2025") == 2025
    assert ano_do_titulo("Edital Previc n.º Acordo de Cooperação Técnica") is None
    assert numero_do_titulo("Lei Complementar nº 109, de 29 de maio de 2001") == "109"

def test_nome_base_do_busca_normas():
    assert nome_base(ATO_1020) == "portaria-previc-1020-2026-12-15-bn2265"

def test_nome_documento_e_valido_curto_e_unico_no_windows():
    a, b = (nome_documento(ATO_1020, d) for d in DOIS_ANEXOS_COM_MESMO_TITULO_DE_300_CARACTERES)
    assert a != b
    assert len(a) <= 150 and not set('<>:"/\\|?*') & set(a)

def test_gravar_e_ler_preserva_e_ordena(tmp_path):
    gravar_atos(p, [ATO_B, ATO_A]); assert ler_atos(p) == (ATO_A, ATO_B)
    assert gravar_texto(p, p.read_text(encoding="utf-8")) is False

def test_mesclar_marca_ausente_e_preserva_download():
    # ANTIGO tem documento com sha256; NOVO traz o mesmo id sem sha256 e ementa diferente
    atos, m = mesclar([ANTIGO, SUMIU], [NOVO], "busca-normas")
    # sha256 mantido; SUMIU.ausente is True; m.alterados == (NOVO.id,); m.ausentes == (SUMIU.id,)

def test_mesclar_nao_toca_outra_origem(): ...  # ato "complementar" permanece e não fica ausente
def test_correcao_sem_motivo_falha(tmp_path): ...  # ErroCatalogo cita o id
def test_filtro_por_numero_aceita_ponto_e_tipo_ignora_acento(): ...  # numero "1.020" == "1020"; "resolucao cnpc"
```

- [ ] **Step 3: Rodar e ver falhar.** `uv run pytest -q` → erros de importação.
- [ ] **Step 4: Implementar.** `nome_base`: `<slug do tipo>-<número>-<data>-<sufixo>` para o Busca-Normas, omitindo partes vazias; para complementares, o próprio `id`. `nome_documento`: `nome_base` para o principal; nos demais, `<nome_base>--<slug da descrição>-<id do documento>`. `correcoes.toml`: tabelas `[[correcao]]` com `id`, `campo` (`ano`, `data`, `situacao` ou `papel`), `valor`, `motivo` e, para `papel`, `documento`.
- [ ] **Step 5: Portão e commit:** `chore: estrutura pacote, tipos e catálogo em texto`

---

### Task 2: Catalogar o Busca-Normas

**Files:** Create `src/previc/{rede,busca_normas,cli,__main__}.py`, `tests/{test_rede,test_busca_normas,test_cli}.py`, `tests/dados/busca_normas.json` (resposta reduzida com os atos 49, 1020/2026, 1222, 258, 1555 e 2 do portal)

**Interfaces — Consumes:** Task 1. **Produces:**

```python
# rede.py
class ErroRede(RuntimeError)
class Cliente:
    def __init__(self, pausa: float = 0.5, tentativas: int = 3, sessao: requests.Session | None = None, dormir: Callable[[float], None] = time.sleep) -> None
    def json(self, url: str, params: Mapping[str, str]) -> dict[str, Any]
    def bytes(self, url: str) -> bytes
# busca_normas.py
API = "https://previc.bnweb.org/scripts/bnweb/bnmapi.exe"
def url_anexo(cod_anexo: int) -> str                    # f"{API}?router=upload/{cod_anexo}"
def coletar(cliente: Cliente) -> tuple[Ato, ...]
def converter_registro(r: Mapping[str, Any]) -> Ato
def situacao_das_relacoes(relacoes: Sequence[Relacao]) -> Situacao
# cli.py
def main(argv: Sequence[str] | None = None) -> int      # 0 ok, 1 há pendências, 2 erro
```

Opção global `--raiz` (padrão: pasta atual), usada por todos os comandos.

- [ ] **Step 1: Escrever os testes**

```python
def test_registro_ignora_anexos_e_links_de_outros_atos():
    ato = converter_registro(REG_1018)      # anexos 2628 e 1707, este com cod_fonte
    assert [d.id for d in ato.documentos] == ["2628"]
    assert ato.id == "bn2266" and ato.orgao == "Previc"

def test_ano_vem_do_titulo_e_divergencia_e_registrada():
    ato = converter_registro(REG_258)       # título 2002, campo 23/12/2022
    assert ato.ano == 2002 and ato.data == "2002-12-23" and "2022" in ato.divergencia

def test_situacao():
    # direção 1: "Revogada" ou "Tornada Sem Efeito Por" -> revogado
    # direção 1: outra ("Alterada", "Revogada Parcialmente"...) -> alterado
    # só direção 0, ou nenhuma -> vigente

def test_coleta_incompleta_falha():
    # total 3 e 2 códigos únicos -> ErroCatalogo com "3" e "2"

def test_html_no_lugar_de_json_vira_erro_de_rede(): ...   # ErroRede após 3 tentativas
def test_catalogar_com_portal_fora_do_ar_preserva_catalogo(tmp_path, capsys):
    # retorno 2; bytes de atos.jsonl idênticos; stderr diz que o portal não respondeu
def test_sem_comando_mostra_ajuda_e_nao_acessa_rede(): ...
def test_saida_em_cp1252_nao_falha(): ...                 # stdout TextIOWrapper(BytesIO(), "cp1252")
```

- [ ] **Step 2: Rodar e ver falhar.** `uv run pytest tests/test_busca_normas.py tests/test_cli.py -q`
- [ ] **Step 3: Implementar.** Parâmetros: `router=search`, `limit=200`, `sort=codigo asc`, `expand=links,anexos,andamentos`, `fields=codigo,titulo,ementa,nome_especie,numero,data_processo,data_documento`, `exp=`, `exp_default=^(ACP/TIPO)`. `anexos`, `links` e `andamentos` podem faltar no registro. Datas `dd/mm/aaaa` viram ISO; `data_processo` é a publicação. URL do ato: `https://previc.bnweb.org/bnportal/pt-BR/search/<codigo>`. Órgão: o que sobra do tipo sem a espécie; `Lei` e `Decreto` → `Presidência da República`; `Ofício Circular` → `Previc`; `Ministério da Fazenda` → `MF`. `main` reconfigura stdout e stderr para UTF-8 com `errors="replace"`.
- [ ] **Step 4: Rodar os testes** → PASS.
- [ ] **Step 5: Conferir na rede.** `uv run previc catalogar --origem busca-normas` → total igual ao "Encontrado(s)" do portal (2.169 em 2026-12-22). Repetir: "0 incluídos, 0 alterados" e `git status` sem mudança nova no catálogo.
- [ ] **Step 6: Portão e commit** (com `catalogo/atos.jsonl`): `feat: cataloga atos do Busca-Normas`

---

### Task 3: Baixar com integridade

**Files:** Create `src/previc/baixar.py`, `tests/test_baixar.py`; Modify `cli.py`

**Interfaces — Consumes:** `Cliente.bytes`, `nome_documento`, `gravar_atos`. **Produces:**

```python
def caminho_pdf(ato: Ato, doc: Documento) -> str         # "fonte/<slug tipo>/<ano>/<nome>.pdf"
def baixar_documento(cliente: Cliente, raiz: Path, ato: Ato, doc: Documento, hoje: date, conferir: bool = False) -> Documento
def baixar(cliente: Cliente, raiz: Path, atos: Sequence[Ato], hoje: date, conferir: bool = False, salvar: Callable[[Ato], None] = ...) -> tuple[tuple[Ato, ...], tuple[Falha, ...]]
```

- [ ] **Step 1: Escrever os testes**

```python
def test_baixa_e_registra_hash(): ...          # sha256, bytes, baixado_em "2026-12-22", caminho
def test_nao_baixa_de_novo_se_hash_confere(): ...   # cliente sem chamadas
def test_arquivo_local_corrompido_e_baixado_de_novo(): ...
def test_resposta_que_nao_e_pdf_vira_falha(): ...   # b"<html>" -> Falha etapa "baixar"; nada em fonte/
def test_interrupcao_nao_deixa_pdf_parcial(monkeypatch): ...  # os.replace falha -> nenhum *.pdf; repetir conclui
def test_conteudo_trocado_preserva_versao_anterior():
    # conferir=True com bytes novos: o antigo vira "<nome>.<8 primeiros do hash antigo>.pdf"
    # e entra em doc.anteriores; o novo fica no caminho normal
def test_ato_sem_documento_vira_pendencia_com_links(): ...   # caso 208/2019: motivo cita o link da intranet
def test_progresso_e_salvo_a_cada_ato(): ...    # erro no 3º ato: os 2 primeiros já foram salvos
```

- [ ] **Step 2: Rodar e ver falhar.** `uv run pytest tests/test_baixar.py -q`
- [ ] **Step 3: Implementar.** PDF é reconhecido por `%PDF-` nos primeiros 1.024 bytes. `salvar` grava o catálogo a cada 25 atos e em `finally`. Falhas anteriores dos atos tratados são substituídas; as demais permanecem. Na CLI: `--tipo`, `--ano`, `--numero`, `--origem`, `--conferir-arquivos`; filtro sem resultado → mensagem e código 2.
- [ ] **Step 4: Conferir na rede.** `uv run previc baixar --tipo "Portaria Previc" --numero 1020 --ano 2026` → 1 PDF. Repetir → "já baixado".
- [ ] **Step 5: Portão e commit:** `feat: baixa PDFs com verificação de integridade`

---

### Task 4: Fontes complementares

**Files:** Create `src/previc/complementares.py`, `fontes_complementares.toml`, `tests/test_complementares.py`, `tests/dados/{notas,portaria_1467,coletanea}.html` (trechos reduzidos); Modify `cli.py`

**Interfaces — Consumes:** `Cliente.bytes`, `slug`, `Ato`, `Falha`. **Produces:**

```python
class ErroComplementares(ValueError)
class Entrada: especie: Literal["pagina", "ato"]; url: str; tipo: str; orgao: str; titulo: str = ""; filtro: str = ""
def ler_entradas(caminho: Path) -> tuple[Entrada, ...]
def atos_da_pagina(html: bytes, entrada: Entrada) -> tuple[tuple[Ato, ...], tuple[Falha, ...]]
def coletar(cliente: Cliente, entradas: Sequence[Entrada]) -> tuple[tuple[Ato, ...], tuple[Falha, ...]]
```

- [ ] **Step 1: Escrever os testes**

```python
def test_links_repetidos_e_vazios_viram_um_ato(): ...   # texto e âncora vazia com o mesmo href
def test_identificador_vem_do_titulo():
    # "Orientação nº 3/2026/DRPPS/SRPC-MPS, de 13 de outubro de 2026."
    # id "orientacao-n-3-2026-drpps-srpc-mps-de-13-de-outubro-de-2026"; numero "3"; situacao "a-confirmar"
def test_filtro_pega_so_a_portaria_1467(): ...          # links de compartilhamento ignorados
def test_link_novo_com_mesmo_titulo_e_nova_versao(): ... # mesclar: mesmo id; a próxima baixa preserva o PDF antigo
def test_planilha_vira_pendencia(): ...                 # .xlsx -> Falha "não é PDF", etapa "catalogar"
def test_pagina_sem_nenhum_link_falha(): ...            # layout mudou: ErroComplementares, sem marcar ausentes
def test_entrada_sem_https_ou_tipo_falha(): ...
```

- [ ] **Step 2: Rodar e ver falhar.** `uv run pytest tests/test_complementares.py -q`
- [ ] **Step 3: Implementar.** Links dentro do último `//*[@id="content-core"]`. `titulo` na página, junto com `filtro`, substitui o texto do link. Títulos iguais com endereços diferentes na mesma página recebem sufixo `-2`, `-3`. O documento desses atos tem sempre `id="pdf"`. Quando a URL muda, `mesclar` zera `sha256`, mas mantém o `caminho`; a Task 3 calcula o hash do arquivo local e preserva a versão antiga. Entrada `[[ato]]` já presente no Busca-Normas (mesmo tipo, número e ano) gera aviso.
- [ ] **Step 4: Preencher `fontes_complementares.toml`** com as sete páginas da seção 3.2 do desenho. Tipos: `Nota MPS`, `Nota de Ato Normativo MPS`, `Ofício Circular MPS`, `Orientação MPS`, `Parecer MPS`, `Portaria MTP` (filtro `Portaria MTP nº 1.467`) e `Coletânea` (filtro `Atualizado em`, título `Coletânea de Normas da Previdência Complementar`). Deixar comentado um exemplo de `[[ato]]`.
- [ ] **Step 5: Conferir na rede.** `uv run previc catalogar --origem complementar` → contagens próximas às do desenho. `uv run previc baixar --tipo "Orientação MPS"` → a 3/2026 entre os baixados.
- [ ] **Step 6: Portão e commit:** `feat: inclui fontes complementares do Ministério`

---

### Task 5: Papel de cada documento

**Files:** Create `src/previc/papeis.py`, `tests/test_papeis.py`; Modify `busca_normas.py`

**Interfaces — Produces:** `def definir_papeis(ato: Ato) -> Ato` — exatamente um `principal` quando houver documentos. Chamado em `converter_registro`; `aplicar_correcoes` prevalece.

- [ ] **Step 1: Escrever os testes, com as descrições reais**

```python
def test_resolucao_23_usa_consolidada():
    # 1539 principal; 1541 (COMPILADA) e 31 (original) versao; 2312 a 2315 anexo;
    # 32, 33, 34 e 456 retificacao; 448 (nota), 1542, 446 e 35 (resoluções alteradoras) apoio
def test_resolucao_26_nao_usa_consolidada_da_23(): ...   # principal "Resolução Previc nº 26, de 16..."
def test_portaria_995_nao_usa_consolidada_da_875(): ...
def test_resolucao_cmn_5202_nao_usa_consolidada_da_4994(): ...
def test_portaria_835_usa_consolidada_com_revogacao_parcial_da_262():
    # "Consolidada com revogação parcial da Portaria nº 262, de 2024" é do próprio ato
def test_parecer_listado_primeiro_nao_vira_principal(): ...   # Resolução 7/2022
def test_retificacao_listada_primeiro_nao_vira_principal(): ... # Portaria 227/2026
def test_conjunta_1_2023_usa_resolucao_valida(): ...
def test_resolucao_cnpc_50_usa_texto_com_alteracoes(): ...  # "Com alterações pela RESOLUÇÃO CNPC/MPS nº 65"
def test_numero_errado_no_original_ainda_gera_principal(): ...  # IN 12/2019 publicada como "nº 1" e retificada
def test_documento_unico_e_sempre_principal(): ...
```

- [ ] **Step 2: Rodar e ver falhar.** `uv run pytest tests/test_papeis.py -q`
- [ ] **Step 3: Implementar.** Um documento trata de **outro** ato quando a descrição começa por espécie normativa com número diferente do número do ato. Número citado depois de "com", "pela" ou "da" não conta. Ordem do principal: consolidada, compilada, "com alterações", original; empate fica com o primeiro da lista. Descrições iniciadas por `Alterações da`, `art.`, `Nota`, `Parecer`, `AIR`, `Despacho` ou `Quadro`, ou que contenham `ANULADA`, são `apoio`. Sem candidato, o principal é o primeiro que não seja retificação, anexo nem apoio por essas palavras; em último caso, o primeiro. `Resolução CMN n° 4.994 ... CONSOLIDADA` no ato 5.202 é, assim, `apoio`.
- [ ] **Step 4: Rodar os testes; refazer o catálogo** e listar os atos com mais de um documento, com o papel atribuído, para revisão. Exceções entram em `correcoes.toml` com motivo.
- [ ] **Step 5: Portão e commit:** `feat: identifica texto principal, versões e anexos`

---

### Task 6: Converter em Markdown

**Files:** Create `src/previc/{pdf,converter}.py`, `tests/{fabrica_pdf,test_pdf,test_converter}.py`; Modify `cli.py`

**Interfaces — Produces:**

```python
# pdf.py
class Trecho: texto: str; riscado: bool
class Linha: trechos: tuple[Trecho, ...]; x: float; y: float; pagina: int; negrito: bool = False; tabela: tuple[tuple[str, ...], ...] = ()
class Pagina: numero: int; linhas: tuple[Linha, ...]; sem_texto: bool
def ler_pdf(caminho: Path) -> tuple[Pagina, ...]
# converter.py
class LeitorOcr(Protocol): def pagina(self, imagem_png: bytes) -> str: ...   # implementado na Task 7
class Conversao: markdown: str; publicacao: str; aproveitamento: float; extracao: str; paginas_sem_texto: tuple[int, ...]
def montar_corpo(paginas: Sequence[Pagina]) -> Conversao
def cabecalho(ato: Ato, doc: Documento, conversao: Conversao) -> str
def caminho_md(ato: Ato, doc: Documento) -> str           # "normas/<slug tipo>/<ano>/<nome>.md"
def converter_ato(raiz: Path, ato: Ato, ocr: LeitorOcr | None = None) -> tuple[Falha, ...]
def converter(raiz: Path, atos: Sequence[Ato], processos: int = 4) -> tuple[Falha, ...]
APROVEITAMENTO_MINIMO = 0.98
```

Detecção do risco, que os testes sozinhos não determinam:

```python
def _tracos(pagina) -> list[tuple[float, float, float]]:
    """(x0, x1, y) de linhas e retângulos horizontais finos."""
    # item "l": |y1 - y2| < 1;  item "re": altura < 2.5 e largura > altura
def _riscado(bbox, tracos) -> bool:
    x0, y0, x1, y1 = bbox                  # caixa do CARACTERE, de get_text("rawdict")
    meio, altura = (x0 + x1) / 2, y1 - y0
    return any(a <= meio <= b and y0 + 0.30 * altura < y < y0 + 0.72 * altura
               for a, b, y in tracos)      # sublinhado fica abaixo de 0.72
```

- [ ] **Step 1: Escrever os testes** (PDFs criados em `fabrica_pdf.py` com PyMuPDF)

```python
def test_risco_por_retangulo_e_por_linha(): ...        # só as palavras cobertas ficam riscadas
def test_sublinhado_e_borda_de_tabela_nao_sao_risco(): ...
def test_paragrafo_justificado_e_reunido():
    # "Previdência / Complementar, / bem / como / normas" em linhas soltas -> uma frase
def test_dispositivos_iniciam_paragrafo():
    # Art., §, Parágrafo único, I -, a), CAPÍTULO, Seção, TÍTULO e ANEXO separados;
    # "**Art. 1º**" em negrito; "## CAPÍTULO II"
def test_redacao_antiga_sai_riscada_e_a_nova_nao():
    assert "~~Art. 4º" in md and "30 de junho" in riscado(md) and "31 de agosto" not in riscado(md)
def test_cabecalho_do_dou_vai_para_metadados():
    # "Publicado em: 18/12/2025 | Edição: 241 | Seção: 1 | Página: 138"
    assert c.publicacao == "DOU de 18/12/2025, edição 241, seção 1, p. 138"
    assert "BAIXAR" not in c.markdown and "Imprensa Nacional" not in c.markdown
def test_tabela_vira_markdown_e_mantem_risco_na_celula(): ...
def test_perda_de_texto_vira_falha_e_nao_grava(): ...  # aproveitamento < 0.98
def test_caracteres_especiais_nao_quebram_markdown(): ...  # "*", "_", "|" e "~" do original escapados
def test_cabecalho_e_yaml_valido_com_aspas_e_quebra_na_ementa(): ...
def test_principal_tem_links_para_demais_documentos(): ...
def test_converter_duas_vezes_nao_altera_arquivos(): ...
def test_pagina_sem_texto_sem_ocr_vira_ocr_pendente(): ...
```

- [ ] **Step 2: Rodar e ver falhar.** `uv run pytest tests/test_pdf.py tests/test_converter.py -q`
- [ ] **Step 3: Implementar `pdf.py`.** Agrupar caracteres por linha visual (mesma base, tolerância de 2 pt) antes de formar palavras. Tabelas por `find_tables()`, aceitas com ao menos 2 linhas e 2 colunas preenchidas; as células usam os mesmos caracteres com risco. Caso contrário, texto corrido.
- [ ] **Step 4: Implementar `converter.py`.** Novo parágrafo: início de dispositivo, espaço vertical maior que 1,6 vez o entrelinhamento ou mudança entre riscado e não riscado no começo da linha. Remover números de página isolados no topo ou no pé. Cabeçalho com os campos da seção 7.4 do desenho, na mesma ordem, e valores escapados por `json.dumps(..., ensure_ascii=False)`. Depois dele: `# título`, link relativo ao PDF, documentos relacionados e corpo. `versao_texto`: descrição do documento quando for consolidada, compilada ou com alterações; `conforme arquivo <nome>` nos complementares; senão, `publicação original`. Aproveitamento: letras e dígitos do corpo mais os removidos por regra, dividido pelos do PDF. `converter` usa `ProcessPoolExecutor`; a ordem das falhas é estável.
- [ ] **Step 5: Conferir com arquivos reais.** Baixar e converter Resolução Previc 23/2023, Portaria Previc 324/2026, Portaria MTP 1.467/2022 e Orientação MPS 3/2026. Abrir cada Markdown ao lado do PDF. Na 23, a redação antiga do art. 4º aparece riscada. Na 324, conferir a tabela da ETTJ linha a linha em amostra.
- [ ] **Step 6: Portão e commit:** `feat: converte PDFs em Markdown com redação anterior`

---

### Task 7: OCR

**Files:** Create `src/previc/ocr.py`, `tests/test_ocr.py`; Modify `converter.py`, `cli.py`

**Interfaces — Produces:**

```python
class Ocr:
    def __init__(self, executavel: Path, tessdata: Path | None = None) -> None
    def pagina(self, imagem_png: bytes) -> str
def localizar() -> Ocr | None        # PREVIC_TESSERACT e PREVIC_TESSDATA; senão, PATH; senão, None
def corrigir(texto: str) -> str
```

- [ ] **Step 1: Escrever os testes**

```python
def test_corrigir_erros_sistematicos():
    assert corrigir("Ill - renda") == "III - renda"
    assert corrigir("|V - prazo") == "IV - prazo"
    assert corrigir("8 3º O plano") == "§ 3º O plano"
    assert corrigir("LL. Na intenção") == "LL. Na intenção"      # não inventa correção
def test_so_paginas_sem_texto_passam_por_ocr(): ...   # Ocr falso; extracao "texto e OCR"
def test_ocr_avisa_que_nao_detecta_risco(): ...       # aviso no YAML e no corpo
def test_pagina_em_branco_nao_e_pendencia(): ...      # página branca sem imagem nem desenho
def test_erro_do_tesseract_vira_falha(): ...
```

- [ ] **Step 2: Rodar e ver falhar.** `uv run pytest tests/test_ocr.py -q`
- [ ] **Step 3: Implementar.** Página em 300 dpi, cinza, por `subprocess` com `stdin`: `tesseract stdin stdout -l por --psm 3`, limite de 120 s. O aproveitamento não se aplica às páginas de OCR.
- [ ] **Step 4: Conferir com arquivo real.** Ofício Circular 23/2016 (código 1682), com o Tesseract de `D:\projetos_ia\leis\_ocr_tools` nas variáveis de ambiente.
- [ ] **Step 5: Portão e commit:** `feat: aplica OCR a páginas sem texto`

---

### Task 8: Busca local

**Files:** Create `src/previc/indice.py`, `AGENTS.md`, `tests/test_indice.py`; Modify `cli.py`

**Interfaces — Produces:**

```python
class Resultado: ato_id: str; titulo: str; situacao: str; versao: str; dispositivo: str; trecho: str; caminho: str; redacao_anterior: bool
def indexar(raiz: Path, atos: Sequence[Ato]) -> int      # número de trechos; grava indice/normas.sqlite
def buscar(raiz: Path, consulta: str, filtro: Filtro = Filtro(), situacao: str = "", redacao_anterior: bool = False, tudo: bool = False, limite: int = 20) -> tuple[Resultado, ...]
```

- [ ] **Step 1: Escrever os testes**

```python
def test_ignora_acento_e_mostra_artigo(): ...         # "duracao do passivo" -> dispositivo "Art. 48"
def test_frase_exata_vem_antes_de_termos_soltos(): ...
def test_redacao_anterior_so_com_opcao(): ...         # "30 de junho": 0 sem opção; 1 com, redacao_anterior=True
def test_versoes_apoio_e_coletanea_so_com_tudo(): ...
@pytest.mark.parametrize("q", ["art. 4º", "23/2023", '"', "a AND", "taxa -real", "(", "*", "   "])
def test_consulta_com_pontuacao_nao_quebra(q): buscar(raiz, q)
def test_filtros_por_tipo_ano_e_situacao(): ...
def test_sem_indice_orienta_a_indexar(): ...          # código 2, cita "previc indexar"
def test_json_e_valido_e_sem_marcacao(): ...
```

- [ ] **Step 2: Rodar e ver falhar.** `uv run pytest tests/test_indice.py -q`
- [ ] **Step 3: Implementar.** Tabela FTS5 `unicode61 remove_diacritics 2`, uma linha por dispositivo (`Art.`, `ANEXO` ou parágrafo inicial), com `texto` e `anterior` em colunas separadas. A consulta vira tokens alfanuméricos entre aspas: primeiro a frase, depois todos os termos. Até 3 trechos por ato. Índice montado em temporário e trocado no fim; conexões fechadas com `closing`.
- [ ] **Step 4: Escrever `AGENTS.md`:** estrutura do acervo, `previc buscar ... --json`, conferir `situacao` e `versao_texto` antes de citar, nunca tratar `~~texto~~` como vigente, citar ato, dispositivo e fonte, e lembrar que o texto não substitui o DOU.
- [ ] **Step 5: Portão e commit:** `feat: adiciona busca no acervo local`

---

### Task 9: Mapa do acervo

**Files:** Create `src/previc/mapa.py`, `src/previc/mapa_modelo.html`, `tests/test_mapa.py`; Modify `cli.py`

**Interfaces — Produces:**

```python
type Estado = Literal["convertido", "baixado", "nao-baixado", "pendente"]
def estado(raiz: Path, ato: Ato, falhas: Sequence[Falha]) -> Estado
def dados_do_mapa(raiz: Path, atos: Sequence[Ato], falhas: Sequence[Falha]) -> dict[str, Any]
def gerar(raiz: Path, atos: Sequence[Ato], falhas: Sequence[Falha]) -> Path   # docs/mapa_acervo.html
```

- [ ] **Step 1: Escrever os testes**

```python
def test_totais_fecham_com_o_catalogo(): ...          # soma dos estados == nº de atos
def test_fechamento_de_script_na_ementa_e_escapado(): ...   # "</script>" não encerra o bloco
def test_nao_ha_recurso_externo(): ...                # sem src/href http em script, link ou img
def test_links_relativos_existem(): ...               # a partir de docs/: ../normas/... e ../fonte/...
def test_mapa_e_reprodutivel(): ...                   # duas gerações, mesmos bytes, sem data de geração
def test_pendencias_e_divergencias_sao_listadas(): ...
```

- [ ] **Step 2: Rodar e ver falhar.** `uv run pytest tests/test_mapa.py -q`
- [ ] **Step 3: Implementar.** HTML único com JSON embutido, conforme a seção 7.6: totais, grade tipo × ano com números, filtros (origem, tipo, situação), lista ao clicar, pendências, datas divergentes e legenda "Como ler este mapa". Células são botões acessíveis por teclado; primeira coluna e cabeçalho fixos; tema claro e escuro. Ementas inseridas por `textContent`.
- [ ] **Step 4: Conferir no navegador:** clicar em célula, filtrar, abrir um Markdown e um PDF, largura estreita e tema escuro.
- [ ] **Step 5: Portão e commit:** `feat: gera mapa do acervo`

---

### Task 10: Comandos completos e piloto

**Files:** Create `tests/test_fluxo.py`; Modify `cli.py`, `README.md`

**Interfaces — Consumes:** todas as etapas. **Produces:** `previc completo` e `previc atualizar`.

- [ ] **Step 1: Escrever os testes** (cliente falso, sem rede)

```python
def test_completo_executa_todas_as_etapas(): ...
def test_atualizar_trata_so_novos_alterados_e_pendentes(): ...
def test_atualizar_sem_mudanca_nao_altera_arquivos_versionados(): ...   # compara os bytes
def test_falha_no_ministerio_nao_impede_busca_normas(): ...   # segue, relata e devolve 1
def test_ato_agora_revogado_tem_markdown_refeito_sem_baixar(): ...
```

- [ ] **Step 2: Rodar e ver falhar.** `uv run pytest tests/test_fluxo.py -q`
- [ ] **Step 3: Implementar.** Ordem: catalogar, baixar, converter, indexar, mapa. Resumo final com contagens e pendências por motivo.
- [ ] **Step 4: Piloto.** Baixar e converter: as quatro normas motivadoras; atos 1682 (OCR), 1222, 1136, 735 e 65 (papéis); 208/2019 (sem PDF). Conferir os Markdowns, três buscas e o mapa.
- [ ] **Step 5: Escrever o `README.md`:** finalidade, instalação, comandos, estrutura, OCR, como acrescentar norma à lista complementar, como ler o mapa e limites (portal não exaustivo; situação informada pelo portal; não substitui o DOU).
- [ ] **Step 6: Portão e commit:** `feat: integra coleta completa e atualização`
- [ ] **Step 7: Mostrar o piloto ao responsável** e aguardar o aval do formato antes da coleta completa.

---

### Task 11: Coleta completa

- [ ] **Step 1:** `uv run previc completo`, em segundo plano.
- [ ] **Step 2: Conferir os seis critérios da seção 10 do desenho.** Para o 5, rodar `previc atualizar` e ver `git status` sem mudança. Para o 6, repetir busca e mapa com o cliente de rede bloqueado.
- [ ] **Step 3: Amostra.** Comparar 20 Markdowns, de tipos e décadas diferentes, com seus PDFs. Defeito encontrado ganha teste de regressão antes da correção.
- [ ] **Step 4: Analisar `falhas.jsonl` por motivo.** Corrigir o que for do programa e explicar no README o que for da origem.
- [ ] **Step 5: Commit** de `catalogo/`, `normas/`, `docs/mapa_acervo.html` e README: `data: adiciona acervo completo de normativos`

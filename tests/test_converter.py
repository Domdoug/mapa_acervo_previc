import json
import re
from dataclasses import replace
from pathlib import Path

import pytest

import previc.converter
from exemplos import ATO_1020, ORIENTACAO_3
from fabrica_pdf import Folha
from previc.converter import (
    Conversao,
    atualizado,
    cabecalho,
    caminho_md,
    converter,
    converter_ato,
    montar_corpo,
)
from previc.modelo import Ato, Documento, Relacao
from previc.pdf import ler_pdf

DOC = ATO_1020.documentos[0]


def _converter(folha: Folha, pasta: Path) -> Conversao:
    return montar_corpo(ler_pdf(folha.salvar(pasta / "x.pdf")))


def _riscado(md: str) -> str:
    return " ".join(re.findall(r"~~(.+?)~~", md))


def test_paragrafo_justificado_e_reunido(tmp_path: Path) -> None:
    folha = Folha()
    folha.linhas(100, "Estabelece normas da Superintendência Nacional de")
    for x, palavra in ((60, "Previdência"), (150, "Complementar,"), (260, "bem")):
        folha.texto(x, 114, palavra)
    folha.linhas(128, "como normas complementares.")
    assert _converter(folha, tmp_path).markdown == (
        "Estabelece normas da Superintendência Nacional de Previdência "
        "Complementar, bem como normas complementares.\n"
    )


def test_dispositivos_iniciam_paragrafo(tmp_path: Path) -> None:
    folha = Folha()
    folha.linhas(
        100,
        "TÍTULO I",
        "CAPÍTULO II",
        "DAS REGRAS GERAIS",
        "Seção III",
        "Dos limites",
        "Art. 1º Esta norma trata do disposto no",
        "§ 2º do art. 5º e dá outras providências:",
        "I - primeiro item; e",
        "II - segundo item:",
        "a) alínea.",
        "§ 1º Outra regra.",
        "Parágrafo único. Mais uma.",
        "Art. 2º-A Fim.",
        "ANEXO I",
    )
    assert _converter(folha, tmp_path).markdown.split("\n\n") == [
        "## TÍTULO I",
        "## CAPÍTULO II – DAS REGRAS GERAIS",
        "### Seção III – Dos limites",
        (
            "**Art. 1º** Esta norma trata do disposto no § 2º do art. 5º e dá "
            "outras providências:"
        ),
        "I - primeiro item; e",
        "II - segundo item:",
        "a) alínea.",
        "§ 1º Outra regra.",
        "Parágrafo único. Mais uma.",
        "**Art. 2º-A** Fim.",
        "## ANEXO I\n",
    ]


def test_sumario_nao_vira_titulo(tmp_path: Path) -> None:
    folha = Folha()
    folha.linhas(100, "CAPÍTULO I............................ 3", "Regras........ 4")
    md = _converter(folha, tmp_path).markdown
    assert md == "CAPÍTULO I … 3\n\nRegras … 4\n"


def test_espaco_maior_separa_paragrafos(tmp_path: Path) -> None:
    folha = Folha()
    y = folha.linhas(100, "O DIRETOR, no uso de suas", "atribuições, resolve")
    folha.linhas(y + 8, "FULANO DE TAL", "Diretor")
    assert _converter(folha, tmp_path).markdown.split("\n\n")[0] == (
        "O DIRETOR, no uso de suas atribuições, resolve"
    )


def test_paragrafo_continua_na_pagina_seguinte(tmp_path: Path) -> None:
    folha = Folha()
    folha.linhas(760, "Art. 1º O valor da")
    folha.texto(300, 820, "1")
    folha.nova()
    folha.linhas(100, "penalidade é atualizado.")
    folha.texto(300, 820, "2")
    assert _converter(folha, tmp_path).markdown == (
        "**Art. 1º** O valor da penalidade é atualizado.\n"
    )


def test_hifen_no_fim_da_linha(tmp_path: Path) -> None:
    folha = Folha()
    folha.linhas(100, "Os benefícios têm natureza econômico-", "financeira e os bene-")
    folha.linhas(128, "fícios são pagos.")
    md = _converter(folha, tmp_path).markdown
    assert "econômico-financeira" in md
    assert "os benefícios são pagos" in md


def test_redacao_antiga_sai_riscada_e_a_nova_nao(tmp_path: Path) -> None:
    folha = Folha()
    folha.riscado(60, 100, "Art. 4º A Previc divulgará a lista até o dia")
    folha.riscado(60, 114, "30 de junho de cada ano.")
    folha.linhas(128, "Art. 4º A Previc divulgará a lista até o dia")
    folha.linhas(142, "31 de agosto de cada ano.")
    md = _converter(folha, tmp_path).markdown
    antiga, nova = md.strip().split("\n\n")
    assert antiga == (
        "~~Art. 4º A Previc divulgará a lista até o dia 30 de junho de cada ano.~~"
    )
    assert nova.startswith("**Art. 4º** A Previc")
    assert "31 de agosto" not in _riscado(md)


def test_risco_no_meio_da_frase(tmp_path: Path) -> None:
    folha = Folha()
    fim = folha.texto(60, 100, "Prazo de ")
    fim = folha.riscado(fim, 100, "doze meses.")
    folha.texto(fim, 100, "seis meses.")
    md = _converter(folha, tmp_path).markdown
    # O espaço é necessário para o risco funcionar após pontuação.
    assert md == "Prazo de ~~doze meses.~~ seis meses.\n"


def test_cabecalho_do_dou_vai_para_metadados(tmp_path: Path) -> None:
    folha = Folha()
    folha.texto(60, 12, "28/12/25, 08:48")
    folha.texto(200, 12, "Resolução 26 - DOU - Imprensa Nacional")
    folha.texto(200, 50, "DIÁRIO OFICIAL DA UNIÃO")
    folha.texto(
        60, 70, "Publicado em: 18/12/2025 | Edição: 241 | Seção: 1 | Página: 138"
    )
    folha.texto(60, 90, "Órgão: Ministério da Previdência Social/Superintendência")
    folha.texto(60, 104, "Nacional de Previdência Complementar")
    folha.texto(60, 140, "Art. 1º Texto.")
    folha.texto(
        60, 700, "Este conteúdo não substitui o publicado na versão certificada."
    )
    folha.texto(60, 835, "https://www.in.gov.br/web/dou/-/resolucao-26")
    folha.texto(560, 835, "1/1")
    c = _converter(folha, tmp_path)
    assert c.publicacao == "DOU de 18/12/2025, edição 241, seção 1, p. 138"
    assert c.markdown == "**Art. 1º** Texto.\n"
    assert c.aproveitamento == pytest.approx(1)


def test_rodape_repetido_sai_do_texto(tmp_path: Path) -> None:
    folha = Folha()
    for i in range(1, 5):
        folha.texto(60, 100, f"Art. {i}º Regra {i}.")
        folha.texto(
            60, 830, f"Resolução 25 (0727134) SEI 44011.002724/2023-39 / pg. {i}"
        )
        if i < 4:
            folha.nova()
    c = _converter(folha, tmp_path)
    assert "SEI" not in c.markdown
    assert c.markdown.count("**Art.") == 4


def test_tabela_vira_markdown_e_mantem_risco_na_celula(tmp_path: Path) -> None:
    folha = Folha()
    folha.grade(60, 100, [["Prazo", "Taxa a|b"], ["1", "6,58"], ["2", ""]])
    folha.riscado(210, 154, "6,23")
    assert _converter(folha, tmp_path).markdown == (
        "| Prazo | Taxa a\\|b |\n| --- | --- |\n| 1 | 6,58 |\n| 2 | ~~6,23~~ |\n"
    )


def test_tabela_dividida_entre_paginas_e_unida(tmp_path: Path) -> None:
    folha = Folha()
    folha.grade(60, 700, [["Prazo", "Taxa"], ["1", "6,58"]])
    folha.texto(300, 830, "1")
    folha.nova()
    folha.grade(60, 60, [["2", "6,23"], ["3", "6,10"], ["4", "6"]])
    md = _converter(folha, tmp_path).markdown
    assert md.count("---") == 2
    assert md.endswith("| 1 | 6,58 |\n| 2 | 6,23 |\n| 3 | 6,10 |\n| 4 | 6 |\n")


def test_caracteres_especiais_nao_quebram_markdown(tmp_path: Path) -> None:
    folha = Folha()
    folha.linhas(100, "# a*b_c~d <e> `f`")
    folha.linhas(140, "1. Item numerado")
    folha.linhas(180, "- traço")
    assert _converter(folha, tmp_path).markdown.split("\n\n") == [
        "\\# a\\*b\\_c\\~d \\<e> \\`f\\`",
        "1\\. Item numerado",
        "\\- traço\n",
    ]


def test_cabecalho_e_yaml_valido_com_aspas_e_quebra_na_ementa() -> None:
    ato = replace(
        ATO_1020,
        ementa='Trata de "prazos":\nregra # 1',
        relacoes=(
            Relacao("Alterada", 1, "bn9", "Portaria 9"),
            Relacao("Revoga", 0, "bn8", "Portaria 8"),
        ),
    )
    texto = cabecalho(ato, DOC, Conversao("", "DOU de 1", 1.0, "texto", ()))
    linhas = texto.splitlines()
    assert linhas[0] == linhas[-1] == "---"
    campos = dict(x.split(": ", 1) for x in linhas[1:-1])
    assert json.loads(campos["ementa"]) == ato.ementa
    assert campos["data"] == "2026-12-15"
    assert json.loads(campos["alterada_por"]) == ["Portaria 9"]
    assert json.loads(campos["versao_texto"]) == "publicação original"
    assert list(campos) == [
        "titulo",
        "orgao",
        "tipo",
        "numero",
        "data",
        "situacao",
        "revogada",
        "alterada_por",
        "versao_texto",
        "redacao_anterior",
        "publicacao",
        "ementa",
        "fonte",
        "sha256_pdf",
        "extracao",
        "baixado_em",
    ]


def _baixado(raiz: Path, ato: Ato, *folhas: Folha) -> Ato:
    documentos = []
    for i, (doc, folha) in enumerate(zip(ato.documentos, folhas, strict=True)):
        caminho = f"fonte/{ato.id}-{i}.pdf"
        folha.salvar(raiz / caminho)
        documentos.append(replace(doc, caminho=caminho, sha256=f"{i}" * 64))
    return replace(ato, documentos=tuple(documentos))


def _folha(texto: str = "Art. 1º Texto.") -> Folha:
    folha = Folha()
    folha.texto(60, 100, texto)
    return folha


def test_principal_tem_links_para_demais_documentos(tmp_path: Path) -> None:
    anexo = Documento("9", "Anexo I - [Plano]", "a.pdf", "https://x", papel="anexo")
    ato = replace(ATO_1020, documentos=(DOC, anexo))
    ato = _baixado(tmp_path, ato, _folha(), _folha("Contas"))
    assert converter_ato(tmp_path, ato) == ()
    principal = tmp_path / caminho_md(ato, ato.documentos[0])
    texto = principal.read_text(encoding="utf-8")
    assert f"# {ato.titulo}\n" in texto
    links = re.findall(r"\]\(([^)]+)\)", texto)
    destinos = [(principal.parent / x).resolve() for x in links]
    assert tmp_path.resolve() / "fonte" / "bn2265-0.pdf" in destinos
    assert (tmp_path / caminho_md(ato, ato.documentos[1])).resolve() in destinos
    assert all(d.exists() for d in destinos)


def test_complementar_informa_o_arquivo_como_versao(tmp_path: Path) -> None:
    ato = _baixado(tmp_path, ORIENTACAO_3, _folha())
    converter_ato(tmp_path, ato)
    texto = (tmp_path / caminho_md(ato, ato.documentos[0])).read_text(encoding="utf-8")
    assert 'versao_texto: "conforme arquivo orientacao_3_2026.pdf"' in texto


def test_converter_duas_vezes_nao_altera_arquivos(tmp_path: Path) -> None:
    ato = _baixado(tmp_path, ATO_1020, _folha())
    assert converter(tmp_path, [ato], processos=1) == ()
    destino = tmp_path / caminho_md(ato, ato.documentos[0])
    antes = destino.stat().st_mtime_ns
    assert converter(tmp_path, [ato], processos=1) == ()
    assert destino.stat().st_mtime_ns == antes


def test_mudanca_de_papel_nao_deixa_markdown_antigo(tmp_path: Path) -> None:
    outro = Documento("9", "Versão CONSOLIDADA", "c.pdf", "https://x", papel="versao")
    ato = replace(ATO_1020, documentos=(DOC, outro))
    ato = _baixado(tmp_path, ato, _folha("Original"), _folha("Consolidada"))
    converter_ato(tmp_path, ato)
    a, b = ato.documentos
    trocado = replace(
        ato, documentos=(replace(a, papel="versao"), replace(b, papel="principal"))
    )
    converter_ato(tmp_path, trocado)
    arquivos = {p.relative_to(tmp_path).as_posix() for p in tmp_path.rglob("*.md")}
    assert arquivos == {caminho_md(trocado, d) for d in trocado.documentos}


def test_perda_de_texto_vira_falha_e_nao_grava(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    ruim = Conversao("x", "", 0.9, "texto", ())
    monkeypatch.setattr(previc.converter, "montar_corpo", lambda *_: ruim)
    ato = _baixado(tmp_path, ATO_1020, _folha())
    (falha,) = converter_ato(tmp_path, ato)
    assert "90,0%" in falha.motivo
    assert not list(tmp_path.rglob("*.md"))


def test_pagina_sem_texto_sem_ocr_vira_ocr_pendente(tmp_path: Path) -> None:
    folha = _folha()
    folha.nova()
    folha.imagem()
    ato = _baixado(tmp_path, ATO_1020, folha)
    (falha,) = converter_ato(tmp_path, ato)
    assert (falha.etapa, falha.motivo) == ("converter", "ocr-pendente: página 2")
    texto = (tmp_path / caminho_md(ato, ato.documentos[0])).read_text(encoding="utf-8")
    assert 'extracao: "ocr-pendente"' in texto
    assert "Página 2 sem texto" in texto


def test_pdf_ilegivel_vira_falha_e_nao_impede_os_outros(tmp_path: Path) -> None:
    bom = _baixado(tmp_path, replace(ATO_1020, id="bn1"), _folha())
    ruim = _baixado(tmp_path, ATO_1020, _folha())
    (tmp_path / ruim.documentos[0].caminho).write_bytes(b"%PDF-1.5 quebrado")
    falhas = converter(tmp_path, [ruim, bom], processos=1)
    assert [f.ato_id for f in falhas] == ["bn2265"]
    assert (tmp_path / caminho_md(bom, bom.documentos[0])).exists()


def test_documento_nao_baixado_e_ignorado(tmp_path: Path) -> None:
    assert converter(tmp_path, [ATO_1020], processos=1) == ()
    assert not list(tmp_path.rglob("*.md"))


def test_converter_em_paralelo(tmp_path: Path) -> None:
    atos = [
        _baixado(tmp_path, replace(ATO_1020, id=f"bn{i}"), _folha()) for i in (1, 2, 3)
    ]
    grandes = [
        replace(a, documentos=(replace(a.documentos[0], bytes=2_000_000),))
        for a in atos
    ]
    assert converter(tmp_path, grandes, processos=2) == ()
    assert len(list(tmp_path.rglob("*.md"))) == 3


def test_artigo_com_reticencias_e_dispositivo_entre_aspas(tmp_path: Path) -> None:
    folha = Folha()
    folha.linhas(100, "Passa a vigorar:", '"Art. 24. ...', '"§ 1º Nova regra."')
    folha.linhas(200, "Art. 25. ....", "Art. 1.024. Fim.")
    assert _converter(folha, tmp_path).markdown.split("\n\n") == [
        "Passa a vigorar:",
        '"Art. 24. ...',
        '"§ 1º Nova regra."',
        "**Art. 25.** ....",
        "**Art. 1.024.** Fim.\n",
    ]


def test_marca_interna_do_dou_antigo_sai_do_texto(tmp_path: Path) -> None:
    folha = Folha()
    folha.linhas(100, "<!ID61868-0> PORTARIA Nº 1, DE 23 DE ABRIL DE 2004")
    c = _converter(folha, tmp_path)
    assert c.markdown == "PORTARIA Nº 1, DE 23 DE ABRIL DE 2004\n"
    assert c.aproveitamento == pytest.approx(1)


def test_falha_ao_converter_pdf_novo_retira_o_texto_antigo(tmp_path: Path) -> None:
    ato = _baixado(tmp_path, ATO_1020, _folha())
    assert converter_ato(tmp_path, ato) == ()
    destino = tmp_path / caminho_md(ato, ato.documentos[0])
    assert destino.exists()
    (tmp_path / ato.documentos[0].caminho).write_bytes(b"%PDF-1.5 ilegivel")
    trocado = replace(ato, documentos=(replace(ato.documentos[0], sha256="novo"),))
    assert len(converter_ato(tmp_path, trocado)) == 1
    assert not destino.exists()


def test_principal_ainda_nao_baixado_nao_herda_o_texto_do_anterior(
    tmp_path: Path,
) -> None:
    ato = _baixado(tmp_path, ATO_1020, _folha())
    converter_ato(tmp_path, ato)
    novo = Documento("1", "Versão consolidada", "c.pdf", "u")
    versao = replace(ato.documentos[0], papel="versao")
    trocado = replace(ato, documentos=(novo, versao))
    assert not atualizado(tmp_path, trocado)
    converter_ato(tmp_path, trocado)
    assert not (tmp_path / caminho_md(trocado, novo)).exists()
    assert (tmp_path / caminho_md(trocado, versao)).exists()
    assert atualizado(tmp_path, trocado)


def test_orgao_do_dou_nao_engole_o_ato(tmp_path: Path) -> None:
    folha = Folha()
    folha.texto(60, 70, "Publicado em: 18/12/2025 | Edição: 241 | Seção: 1 | Página: 1")
    folha.linhas(
        90,
        "Órgão: Ministério da Previdência Social",
        "PORTARIA Nº 1, DE 2 DE JANEIRO DE 2026",
        "Aprova o regulamento.",
        "Art. 1º Texto.",
    )
    md = _converter(folha, tmp_path).markdown
    assert "PORTARIA Nº 1" in md
    assert "Aprova o regulamento." in md
    assert "Ministério" not in md

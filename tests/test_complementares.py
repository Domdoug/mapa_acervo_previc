from dataclasses import replace
from datetime import date
from pathlib import Path

import pytest

from falsos import DADOS, ClienteFalso
from previc.baixar import baixar, caminho_pdf
from previc.catalogo import mesclar
from previc.complementares import (
    Entrada,
    ErroComplementares,
    atos_da_pagina,
    coletar,
    ler_entradas,
)
from previc.modelo import Ato, Falha

ORIENTACOES = Entrada("pagina", "https://mps.test/orientacoes", "Orientação MPS", "MPS")
NOTAS = Entrada("pagina", "https://mps.test/notas", "Nota MPS", "MPS")
PORTARIA = Entrada(
    "pagina",
    "https://mps.test/1467",
    "Portaria MTP",
    "MTP",
    filtro="Portaria MTP nº 1.467",
)
COLETANEA = Entrada(
    "pagina",
    "https://mps.test/coletanea",
    "Coletânea",
    "MPS",
    titulo="Coletânea de Normas da Previdência Complementar",
    filtro="Atualizado em",
)


def _ler(arquivo: str, entrada: Entrada) -> tuple[tuple[Ato, ...], tuple[Falha, ...]]:
    return atos_da_pagina((DADOS / arquivo).read_bytes(), entrada)


def _pagina(*links: tuple[str, str]) -> bytes:
    itens = "".join(f'<li><a href="{u}">{t}</a></li>' for u, t in links)
    return f'<meta charset="utf-8"><div id="content-core">{itens}</div>'.encode()


def test_links_repetidos_e_vazios_viram_um_ato() -> None:
    atos, falhas = _ler("orientacoes.html", ORIENTACOES)
    assert [a.numero for a in atos] == ["3", "2"]
    assert falhas == ()


def test_identificador_vem_do_titulo() -> None:
    ato = _ler("orientacoes.html", ORIENTACOES)[0][0]
    assert ato.id == "orientacao-n-3-2026-drpps-srpc-mps-de-13-de-outubro-de-2026"
    assert (ato.numero, ato.data, ato.ano) == ("3", "2026-10-13", 2026)
    assert (ato.origem, ato.situacao) == ("complementar", "a-confirmar")
    assert ato.ementa.startswith("Taxa de juros parâmetro aplicável")
    assert ato.url == ORIENTACOES.url
    (doc,) = ato.documentos
    assert (doc.id, doc.arquivo) == ("pdf", "orientacao_3_2026.pdf")


def test_titulo_dividido_em_varias_marcas_e_lido_inteiro() -> None:
    atos, _ = _ler("notas.html", NOTAS)
    titulo = "Nota Técnica SEI nº 1107/2026/MPS, de 11 de setembro de 2026"
    assert titulo in [a.titulo for a in atos]


def test_ano_vem_do_endereco_quando_falta_no_titulo() -> None:
    atos, _ = _ler("notas.html", NOTAS)
    ato = next(a for a in atos if "Mortalidade" in a.titulo)
    assert (ato.ano, ato.numero) == (2016, "")


def test_planilha_vira_pendencia() -> None:
    _, falhas = _ler("notas.html", NOTAS)
    assert len(falhas) == 1
    assert falhas[0].etapa == "catalogar"
    assert "não é PDF" in falhas[0].motivo
    assert ".xlsx" in falhas[0].motivo


def test_filtro_pega_so_a_portaria_1467() -> None:
    (ato,), falhas = _ler("portaria_1467.html", PORTARIA)
    assert (ato.numero, ato.ano, falhas) == ("1467", 2022, ())


def test_coletanea_usa_titulo_fixo_e_ignora_outros_links() -> None:
    (ato,), falhas = _ler("coletanea.html", COLETANEA)
    assert ato.id == "coletanea-de-normas-da-previdencia-complementar"
    # Documento vivo: sem ano, para não mudar de pasta a cada edição.
    assert (ato.ano, ato.numero, falhas) == (0, "", ())
    assert "agosto de 2026" in ato.ementa


def test_mesmo_titulo_com_enderecos_diferentes() -> None:
    pagina = _pagina(("/a.pdf", "Parecer nº 1/2026"), ("/b.pdf", "Parecer nº 1/2026"))
    atos, _ = atos_da_pagina(pagina, ORIENTACOES)
    assert [a.id for a in atos] == ["parecer-n-1-2026", "parecer-n-1-2026-2"]
    assert atos[0].documentos[0].url == "https://mps.test/a.pdf"


def test_link_sem_titulo_vira_pendencia() -> None:
    pagina = _pagina(("/a.pdf", "Parecer nº 1/2026"), ("/b.pdf", " "))
    atos, falhas = atos_da_pagina(pagina, ORIENTACOES)
    assert len(atos) == 1
    assert "sem título" in falhas[0].motivo


def test_link_novo_com_mesmo_titulo_e_nova_versao(tmp_path: Path) -> None:
    hoje = date(2026, 12, 22)
    v1, v2 = "https://mps.test/v1.pdf", "https://mps.test/v2.pdf"
    titulo = "Orientação nº 3/2026"
    antes, _ = atos_da_pagina(_pagina((v1, titulo)), ORIENTACOES)
    antes, _ = baixar(ClienteFalso({v1: b"%PDF-1"}), tmp_path, antes, hoje)
    depois, _ = atos_da_pagina(_pagina((v2, titulo)), ORIENTACOES)
    atos, mudancas = mesclar(antes, depois, "complementar")
    assert mudancas.alterados == ("orientacao-n-3-2026",)
    (ato,), _ = baixar(ClienteFalso({v2: b"%PDF-2"}), tmp_path, atos, hoje)
    (doc,) = ato.documentos
    assert (tmp_path / doc.caminho).read_bytes() == b"%PDF-2"
    assert (tmp_path / doc.anteriores[0]).read_bytes() == b"%PDF-1"


@pytest.mark.parametrize(
    "html", [b"", b"<html><body>manutencao</body></html>", _pagina()]
)
def test_pagina_sem_nenhum_link_falha(html: bytes) -> None:
    with pytest.raises(ErroComplementares, match="nenhum documento"):
        atos_da_pagina(html, ORIENTACOES)


def test_ato_citado_em_duas_paginas_entra_uma_vez() -> None:
    outra = replace(ORIENTACOES, url="https://mps.test/outra")
    html = (DADOS / "orientacoes.html").read_bytes()
    cliente = ClienteFalso({ORIENTACOES.url: html, outra.url: html})
    atos, _ = coletar(cliente, [ORIENTACOES, outra])
    assert len(atos) == 2


def test_ato_avulso_nao_acessa_a_rede_ao_catalogar() -> None:
    avulso = Entrada(
        "ato",
        "https://mps.test/x.pdf",
        "Portaria MTP",
        "MTP",
        titulo="Portaria MTP nº 9, de 1º de março de 2022",
    )
    cliente = ClienteFalso()
    (ato,), falhas = coletar(cliente, [avulso])
    assert (ato.numero, ato.data, falhas) == ("9", "2022-03-01", ())
    assert cliente.pedidos == []


def test_le_entradas(tmp_path: Path) -> None:
    arquivo = tmp_path / "f.toml"
    arquivo.write_text(
        '[[pagina]]\nurl = "https://a.test"\ntipo = "Nota"\norgao = "MPS"\n'
        '[[ato]]\nurl = "https://b.test/x.pdf"\ntipo = "Lei"\norgao = "PR"\n'
        'titulo = "Lei nº 1, de 2 de maio de 2020"\n',
        encoding="utf-8",
    )
    pagina, ato = ler_entradas(arquivo)
    assert (pagina.especie, ato.especie) == ("pagina", "ato")


@pytest.mark.parametrize(
    ("texto", "motivo"),
    [
        ('[[pagina]]\nurl = "http://a"\ntipo = "N"\norgao = "M"', "https"),
        ('[[pagina]]\nurl = "https://a"\norgao = "M"', "tipo"),
        ('[[ato]]\nurl = "https://a"\ntipo = "N"\norgao = "M"', "titulo"),
        ('[[pagina]]\nurl = "https://a"\ntipo="N"\norgao="M"\nx="y"', "x"),
        ("[[pagina", "f.toml"),
        ("", "nenhuma"),
    ],
)
def test_entrada_invalida_falha(tmp_path: Path, texto: str, motivo: str) -> None:
    arquivo = tmp_path / "f.toml"
    arquivo.write_text(texto, encoding="utf-8")
    with pytest.raises(ErroComplementares, match=motivo):
        ler_entradas(arquivo)


def test_lista_do_projeto_e_valida() -> None:
    raiz = Path(__file__).parents[1]
    entradas = ler_entradas(raiz / "fontes_complementares.toml")
    assert len([e for e in entradas if e.especie == "pagina"]) == 7


def test_titulos_longos_iguais_nao_dividem_o_mesmo_arquivo() -> None:
    titulo = "Nota Técnica " + "muito " * 13 + "a 1/2026"
    links = "".join(f'<li><a href="/{n}.pdf">{titulo}</a></li>' for n in (1, 2))
    pagina = f'<div id="content-core">{links}</div>'.encode()
    entrada = Entrada("pagina", "https://mps.test/", "Nota MPS", "MPS")
    atos, _ = atos_da_pagina(pagina, entrada)
    assert len({caminho_pdf(a, a.documentos[0]) for a in atos}) == 2


def test_link_a_ignorar_nao_vira_ato_nem_pendencia() -> None:
    entrada = replace(NOTAS, ignorar="quadro comparativo")
    atos, falhas = atos_da_pagina(
        _pagina(
            ("https://mps.test/a.pdf", "Nota Técnica nº 1, de 2 de janeiro de 2026"),
            ("https://mps.test/q.xlsx", "Quadro Comparativo DE PARA"),
        ),
        entrada,
    )
    assert len(atos) == 1
    assert not falhas

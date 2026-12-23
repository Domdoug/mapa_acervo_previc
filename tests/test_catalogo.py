from dataclasses import replace
from pathlib import Path

import pytest

from exemplos import ATO_1020, ORIENTACAO_3
from previc.catalogo import (
    ErroCatalogo,
    aplicar_correcoes,
    filtrar,
    gravar_atos,
    gravar_falhas,
    gravar_texto,
    ler_atos,
    ler_falhas,
    mesclar,
)
from previc.modelo import Ato, Falha, Filtro, Relacao


def _baixado(ato: Ato) -> Ato:
    doc = replace(
        ato.documentos[0],
        caminho="fonte/a.pdf",
        sha256="abc",
        bytes=3,
        baixado_em="2026-12-01",
        anteriores=("fonte/a.0.pdf",),
    )
    return replace(ato, documentos=(doc,))


def test_gravar_e_ler_preserva_e_ordena(tmp_path: Path) -> None:
    caminho = tmp_path / "catalogo" / "atos.jsonl"
    relacao = Relacao("Revoga", 0, "bn1", "Portaria nº 1")
    dois = replace(_baixado(ATO_1020), id="bn2", relacoes=(relacao,), links=("x",))
    dez = replace(ATO_1020, id="bn10")
    gravar_atos(caminho, [dez, dois])
    assert ler_atos(caminho) == (dois, dez)
    assert gravar_texto(caminho, caminho.read_text(encoding="utf-8")) is False
    assert b"\r" not in caminho.read_bytes()


def test_catalogo_inexistente_e_vazio(tmp_path: Path) -> None:
    assert ler_atos(tmp_path / "nada.jsonl") == ()
    assert ler_falhas(tmp_path / "nada.jsonl") == ()


def test_linha_invalida_informa_a_linha(tmp_path: Path) -> None:
    caminho = tmp_path / "atos.jsonl"
    caminho.write_text("{quebrado\n", encoding="utf-8")
    with pytest.raises(ErroCatalogo, match="linha 1"):
        ler_atos(caminho)


def test_falhas_ida_e_volta(tmp_path: Path) -> None:
    falhas = (Falha("bn1", "2", "baixar", "não é PDF"),)
    gravar_falhas(tmp_path / "f.jsonl", falhas)
    assert ler_falhas(tmp_path / "f.jsonl") == falhas


def test_mesclar_marca_ausente_e_preserva_download() -> None:
    antigo = _baixado(ATO_1020)
    sumiu = replace(ATO_1020, id="bn7")
    novo = replace(ATO_1020, ementa="Outra ementa")
    chegou = replace(ATO_1020, id="bn9")
    atos, mudancas = mesclar([antigo, sumiu], [novo, chegou], "busca-normas")
    por_id = {a.id: a for a in atos}
    assert por_id[novo.id].documentos == antigo.documentos
    assert por_id[novo.id].ementa == "Outra ementa"
    assert por_id["bn7"].ausente is True
    assert mudancas.incluidos == ("bn9",)
    assert mudancas.alterados == (novo.id,)
    assert mudancas.ausentes == ("bn7",)


def test_mesclar_sem_mudanca() -> None:
    antigo = _baixado(ATO_1020)
    atos, mudancas = mesclar([antigo], [ATO_1020], "busca-normas")
    assert atos == (antigo,)
    assert mudancas == type(mudancas)((), (), ())


def test_mesclar_com_url_nova_pede_novo_download() -> None:
    antigo = _baixado(ORIENTACAO_3)
    doc = replace(ORIENTACAO_3.documentos[0], url="https://exemplo.test/nova.pdf")
    atos, mudancas = mesclar(
        [antigo], [replace(ORIENTACAO_3, documentos=(doc,))], "complementar"
    )
    (novo,) = atos[0].documentos
    assert (novo.sha256, novo.caminho) == ("", "fonte/a.pdf")
    assert novo.anteriores == ("fonte/a.0.pdf",)
    assert mudancas.alterados == (ORIENTACAO_3.id,)


def test_mesclar_nao_toca_outra_origem() -> None:
    atos, mudancas = mesclar([ORIENTACAO_3], [ATO_1020], "busca-normas")
    assert ORIENTACAO_3 in atos
    assert mudancas.ausentes == ()


def _correcao(tmp_path: Path, texto: str) -> Path:
    caminho = tmp_path / "correcoes.toml"
    caminho.write_text("[[correcao]]\n" + texto, encoding="utf-8")
    return caminho


def test_correcoes_de_ano_e_papel(tmp_path: Path) -> None:
    ano = _correcao(tmp_path, 'id="bn2265"\ncampo="ano"\nvalor=2025\nmotivo="x"')
    assert aplicar_correcoes([ATO_1020], ano)[0].ano == 2025
    papel = _correcao(
        tmp_path,
        'id="bn2265"\ncampo="papel"\nvalor="apoio"\ndocumento="2627"\nmotivo="x"',
    )
    assert aplicar_correcoes([ATO_1020], papel)[0].documentos[0].papel == "apoio"


@pytest.mark.parametrize(
    "texto",
    [
        'id="bn2265"\ncampo="ano"\nvalor=2025',
        'id="bn2265"\ncampo="titulo"\nvalor="x"\nmotivo="x"',
        'id="bn2265"\ncampo="papel"\nvalor="apoio"\ndocumento="9"\nmotivo="x"',
        'id="bn2265"\ncampo="situacao"\nvalor="talvez"\nmotivo="x"',
    ],
)
def test_correcao_invalida_falha_e_cita_o_ato(tmp_path: Path, texto: str) -> None:
    with pytest.raises(ErroCatalogo, match="bn2265"):
        aplicar_correcoes([ATO_1020], _correcao(tmp_path, texto))


def test_filtro() -> None:
    atos = (ATO_1020, ORIENTACAO_3)
    assert filtrar(atos, Filtro()) == atos
    assert filtrar(atos, Filtro(numero="1.020")) == (ATO_1020,)
    assert filtrar(atos, Filtro(tipo="orientacao mps", ano=2026)) == (ORIENTACAO_3,)
    assert filtrar(atos, Filtro(origem="complementar")) == (ORIENTACAO_3,)
    assert filtrar(atos, Filtro(tipo="orientacao mps", ano=2020)) == ()


def test_novo_principal_por_correcao_rebaixa_o_anterior(tmp_path: Path) -> None:
    outro = replace(ATO_1020.documentos[0], id="9", papel="apoio")
    ato = replace(ATO_1020, documentos=(*ATO_1020.documentos, outro))
    correcao = _correcao(
        tmp_path,
        'id="bn2265"\ncampo="papel"\nvalor="principal"\ndocumento="9"\nmotivo="x"',
    )
    documentos = aplicar_correcoes([ato], correcao)[0].documentos
    assert [d.papel for d in documentos] == ["versao", "principal"]


_ALTERNATIVO = (
    'id="bn2265"\ncampo="documento"\nvalor="https://www.bcb.gov.br/x/Res_1.pdf"\n'
    'descricao="PDF do Banco Central"\nmotivo="o portal só traz um link"'
)


def test_documento_alternativo_para_ato_sem_arquivo(tmp_path: Path) -> None:
    correcao = _correcao(tmp_path, _ALTERNATIVO)
    (ato,) = aplicar_correcoes([replace(ATO_1020, documentos=())], correcao)
    (doc,) = ato.documentos
    assert (doc.id, doc.arquivo, doc.papel) == ("alternativo", "Res_1.pdf", "principal")
    assert doc.url == "https://www.bcb.gov.br/x/Res_1.pdf"
    assert doc.descricao == "PDF do Banco Central"


def test_documento_do_portal_prevalece_sobre_o_alternativo(tmp_path: Path) -> None:
    correcao = _correcao(tmp_path, _ALTERNATIVO)
    assert aplicar_correcoes([ATO_1020], correcao) == (ATO_1020,)


def test_documento_alternativo_em_pagina(tmp_path: Path) -> None:
    pagina = _ALTERNATIVO.replace("bcb.gov.br/x/Res_1.pdf", "in.gov.br/web/dou/-/p-1")
    (ato,) = aplicar_correcoes(
        [replace(ATO_1020, documentos=())], _correcao(tmp_path, pagina)
    )
    assert ato.documentos[0].arquivo == "p-1.html"


def test_documento_alternativo_exige_https(tmp_path: Path) -> None:
    texto = _ALTERNATIVO.replace("https://", "http://")
    with pytest.raises(ErroCatalogo, match="bn2265"):
        aplicar_correcoes(
            [replace(ATO_1020, documentos=())], _correcao(tmp_path, texto)
        )


def test_documento_dispensado_sai_do_ato(tmp_path: Path) -> None:
    apoio = replace(ATO_1020.documentos[0], id="9", papel="apoio")
    ato = replace(ATO_1020, documentos=(*ATO_1020.documentos, apoio))
    texto = 'id="bn2265"\ncampo="dispensar"\ndocumento="9"\nmotivo="x"'
    correcao = _correcao(tmp_path, texto)
    assert aplicar_correcoes([ato], correcao) == (ATO_1020,)
    # Se o portal retirar o documento, a correção não vira erro.
    assert aplicar_correcoes([ATO_1020], correcao) == (ATO_1020,)


def test_texto_principal_nao_pode_ser_dispensado(tmp_path: Path) -> None:
    principal = ATO_1020.documentos[0].id
    texto = f'id="bn2265"\ncampo="dispensar"\ndocumento="{principal}"\nmotivo="x"'
    with pytest.raises(ErroCatalogo, match="bn2265"):
        aplicar_correcoes([ATO_1020], _correcao(tmp_path, texto))

from pathlib import Path
from typing import Any

import pytest

from fabrica_pdf import Folha
from falsos import DADOS, ClienteFalso, resposta_busca_normas
from previc.busca_normas import converter_registro
from previc.catalogo import gravar_falhas, ler_atos, ler_falhas
from previc.cli import ATOS, FALHAS, main
from previc.converter import caminho_md
from previc.indice import buscar

FONTE = "https://mps.test/orientacoes"
PDFS_MPS = [
    "https://www.gov.br/previdencia/pt-br/assuntos/rpps/legislacao-dos-rpps/"
    f"orientacoes-1/orientacao_{n}_2026.pdf"
    for n in (2, 3)
]


@pytest.fixture(scope="session")
def pdf(tmp_path_factory: pytest.TempPathFactory) -> bytes:
    folha = Folha()
    folha.texto(60, 100, "Art. 1º A duração do passivo será calculada.")
    return folha.salvar(tmp_path_factory.mktemp("pdf") / "x.pdf").read_bytes()


def _cliente(pdf: bytes, registros: dict[str, Any] | None = None) -> ClienteFalso:
    dados = registros or resposta_busca_normas()
    urls = [d.url for r in dados["data"] for d in converter_registro(r).documentos]
    arquivos = dict.fromkeys([*urls, *PDFS_MPS], pdf)
    arquivos[FONTE] = (DADOS / "orientacoes.html").read_bytes()
    return ClienteFalso(arquivos, dados)


def _rodar(raiz: Path, cliente: ClienteFalso, *comando: str) -> int:
    return main(["--raiz", str(raiz), *comando], cliente=cliente)


@pytest.fixture
def raiz(tmp_path: Path) -> Path:
    (tmp_path / "fontes_complementares.toml").write_text(
        f'[[pagina]]\nurl = "{FONTE}"\ntipo = "Orientação MPS"\norgao = "MPS"\n',
        encoding="utf-8",
    )
    return tmp_path


def _baixados(cliente: ClienteFalso) -> list[str]:
    return [p for p in cliente.pedidos if "upload/" in p or p.endswith(".pdf")]


def _versionados(raiz: Path) -> dict[str, bytes]:
    return {
        p.relative_to(raiz).as_posix(): p.read_bytes()
        for pasta in ("catalogo", "normas", "docs")
        for p in (raiz / pasta).rglob("*")
        if p.is_file()
    }


def test_completo_executa_todas_as_etapas(
    raiz: Path, pdf: bytes, capsys: pytest.CaptureFixture[str]
) -> None:
    # Devolve 1 porque a Portaria 208/2019 não tem PDF no portal.
    assert _rodar(raiz, _cliente(pdf), "completo") == 1
    atos = ler_atos(raiz / ATOS)
    assert len(atos) == 9
    for ato in atos:
        for doc in ato.documentos:
            assert (raiz / caminho_md(ato, doc)).exists()
    assert (raiz / "docs" / "mapa_acervo.html").exists()
    assert buscar(raiz, "duração do passivo")
    saida = capsys.readouterr().out
    assert "1 × sem PDF na fonte" in saida


def test_atualizar_sem_mudanca_nao_altera_arquivos_versionados(
    raiz: Path, pdf: bytes
) -> None:
    _rodar(raiz, _cliente(pdf), "completo")
    antes = _versionados(raiz)
    cliente = _cliente(pdf)
    assert _rodar(raiz, cliente, "atualizar") == 1
    assert _versionados(raiz) == antes
    assert _baixados(cliente) == []


def test_atualizar_trata_so_novos_alterados_e_pendentes(raiz: Path, pdf: bytes) -> None:
    dados = resposta_busca_normas()
    novo = next(r for r in dados["data"] if r["codigo"] == 2266)
    dados["data"].remove(novo)
    dados["pagination"]["total"] = 6
    primeiro = _cliente(pdf, dados)
    pendente = converter_registro(
        next(r for r in dados["data"] if r["codigo"] == 2265)
    ).documentos[0]
    del primeiro.arquivos[pendente.url]
    _rodar(raiz, primeiro, "completo")

    cliente = _cliente(pdf)
    assert _rodar(raiz, cliente, "atualizar") == 1
    urls = {d.url for d in converter_registro(novo).documentos} | {pendente.url}
    assert set(_baixados(cliente)) == urls
    assert [f.ato_id for f in ler_falhas(raiz / FALHAS)] == ["bn1555"]


def test_ato_agora_revogado_tem_markdown_refeito_sem_baixar(
    raiz: Path, pdf: bytes
) -> None:
    _rodar(raiz, _cliente(pdf), "completo")
    dados = resposta_busca_normas()
    registro = next(r for r in dados["data"] if r["codigo"] == 2265)
    registro["andamentos"] = [
        {
            "alteracao": "Revogada",
            "cod_acervo": 9999,
            "direcao": 1,
            "nome": "Portaria Previc 5, de 4 de janeiro de 2027 05/01/2027",
            "cod_relacao": 1,
        }
    ]
    cliente = _cliente(pdf, dados)
    _rodar(raiz, cliente, "atualizar")
    assert _baixados(cliente) == []
    ato = next(a for a in ler_atos(raiz / ATOS) if a.id == "bn2265")
    texto = (raiz / caminho_md(ato, ato.documentos[0])).read_text(encoding="utf-8")
    assert 'situacao: "revogado"' in texto
    assert "Portaria Previc 5, de 4 de janeiro de 2027" in texto
    assert buscar(raiz, "passivo", situacao="revogado")


def test_falha_no_ministerio_nao_impede_busca_normas(
    raiz: Path, pdf: bytes, capsys: pytest.CaptureFixture[str]
) -> None:
    cliente = _cliente(pdf)
    del cliente.arquivos[FONTE]
    assert _rodar(raiz, cliente, "completo") == 1
    assert len(ler_atos(raiz / ATOS)) == 7
    assert "Complementares" in capsys.readouterr().err


def test_sem_rede_na_primeira_vez(
    raiz: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert _rodar(raiz, ClienteFalso(), "completo") == 2
    assert "catálogo está vazio" in capsys.readouterr().err


def test_conferir_arquivos_detecta_troca_silenciosa(raiz: Path, pdf: bytes) -> None:
    _rodar(raiz, _cliente(pdf), "completo")
    folha = Folha()
    folha.texto(60, 100, "Art. 1º Texto trocado sem aviso.")
    novo = folha.salvar(raiz / "novo.pdf").read_bytes()
    cliente = _cliente(novo)
    _rodar(raiz, cliente, "atualizar", "--conferir-arquivos")
    assert buscar(raiz, "trocado sem aviso")
    ato = next(a for a in ler_atos(raiz / ATOS) if a.id == "bn2265")
    assert len(ato.documentos[0].anteriores) == 1


def _com_revogacao() -> dict[str, Any]:
    dados = resposta_busca_normas()
    registro = next(r for r in dados["data"] if r["codigo"] == 2265)
    registro["andamentos"] = [
        {
            "alteracao": "Revogada",
            "cod_acervo": 9999,
            "direcao": 1,
            "nome": "Portaria Previc 5, de 4 de janeiro de 2027 05/01/2027",
            "cod_relacao": 1,
        }
    ]
    return dados


def _markdown(raiz: Path, identificador: str) -> str:
    ato = next(a for a in ler_atos(raiz / ATOS) if a.id == identificador)
    return (raiz / caminho_md(ato, ato.documentos[0])).read_text(encoding="utf-8")


def test_revogacao_catalogada_antes_de_interrupcao_chega_ao_markdown(
    raiz: Path, pdf: bytes
) -> None:
    _rodar(raiz, _cliente(pdf), "completo")
    # Só a primeira etapa roda, como em uma interrupção logo depois dela.
    _rodar(raiz, _cliente(pdf, _com_revogacao()), "catalogar")
    assert 'situacao: "vigente"' in _markdown(raiz, "bn2265")
    _rodar(raiz, _cliente(pdf, _com_revogacao()), "atualizar")
    assert 'situacao: "revogado"' in _markdown(raiz, "bn2265")


def test_pagina_sem_ocr_e_retomada_mesmo_sem_registro(raiz: Path) -> None:
    folha = Folha()
    folha.imagem()
    imagem = folha.salvar(raiz / "imagem.pdf").read_bytes()
    _rodar(raiz, _cliente(imagem), "completo")
    falhas = ler_falhas(raiz / FALHAS)
    gravar_falhas(raiz / FALHAS, [f for f in falhas if f.etapa != "converter"])
    _rodar(raiz, _cliente(imagem), "atualizar")
    assert ler_falhas(raiz / FALHAS) == falhas


def test_markdown_de_caminho_antigo_e_retirado(raiz: Path, pdf: bytes) -> None:
    _rodar(raiz, _cliente(pdf), "completo")
    antigo = next(a for a in ler_atos(raiz / ATOS) if a.id == "bn2265")
    caminho = raiz / caminho_md(antigo, antigo.documentos[0])
    anotacao = caminho.with_name("minha-anotacao.md")
    anotacao.write_text("texto meu", encoding="utf-8")
    (raiz / "catalogo" / "correcoes.toml").write_text(
        '[[correcao]]\nid = "bn2265"\ncampo = "ano"\nvalor = 2025\nmotivo = "x"\n',
        encoding="utf-8",
    )
    _rodar(raiz, _cliente(pdf), "atualizar")
    assert not caminho.exists()
    assert anotacao.exists()
    assert "Portaria" in _markdown(raiz, "bn2265")

import hashlib
import os
from dataclasses import replace
from datetime import date
from pathlib import Path

import pytest

from exemplos import ATO_1020
from falsos import ClienteFalso
from previc.baixar import baixar, baixar_documento, caminho_pdf
from previc.modelo import Ato, Documento

HOJE = date(2026, 12, 22)
DEPOIS = date(2027, 1, 5)
DOC = ATO_1020.documentos[0]
PDF = b"%PDF-1.5 original"
NOVO = b"%PDF-1.5 trocado"


def _baixar(
    raiz: Path, cliente: ClienteFalso, doc: Documento = DOC, conferir: bool = False
) -> Documento:
    hoje = DEPOIS if conferir else HOJE
    return baixar_documento(cliente, raiz, ATO_1020, doc, hoje, conferir)


def test_baixa_e_registra_hash(tmp_path: Path) -> None:
    doc = _baixar(tmp_path, ClienteFalso({DOC.url: PDF}))
    assert doc.caminho == (
        "fonte/portaria-previc/2026/portaria-previc-1020-2026-12-15-bn2265.pdf"
    )
    assert (tmp_path / doc.caminho).read_bytes() == PDF
    assert doc.sha256 == hashlib.sha256(PDF).hexdigest()
    assert (doc.bytes, doc.baixado_em) == (len(PDF), "2026-12-22")


def test_nao_baixa_de_novo_se_hash_confere(tmp_path: Path) -> None:
    doc = _baixar(tmp_path, ClienteFalso({DOC.url: PDF}))
    cliente = ClienteFalso()
    assert _baixar(tmp_path, cliente, doc) == doc
    assert cliente.pedidos == []


def test_arquivo_local_corrompido_e_baixado_de_novo(tmp_path: Path) -> None:
    doc = _baixar(tmp_path, ClienteFalso({DOC.url: PDF}))
    (tmp_path / doc.caminho).write_bytes(b"lixo")
    refeito = _baixar(tmp_path, ClienteFalso({DOC.url: PDF}), doc)
    assert (tmp_path / doc.caminho).read_bytes() == PDF
    assert refeito.anteriores == ()


def test_conteudo_trocado_preserva_versao_anterior(tmp_path: Path) -> None:
    doc = _baixar(tmp_path, ClienteFalso({DOC.url: PDF}))
    trocado = _baixar(tmp_path, ClienteFalso({DOC.url: NOVO}), doc, conferir=True)
    antigo = doc.caminho.replace(".pdf", f".{doc.sha256[:8]}.pdf")
    assert trocado.anteriores == (antigo,)
    assert (tmp_path / antigo).read_bytes() == PDF
    assert (tmp_path / trocado.caminho).read_bytes() == NOVO
    assert trocado.baixado_em == "2027-01-05"


def test_conferir_sem_troca_nao_muda_o_registro(tmp_path: Path) -> None:
    doc = _baixar(tmp_path, ClienteFalso({DOC.url: PDF}))
    assert _baixar(tmp_path, ClienteFalso({DOC.url: PDF}), doc, conferir=True) == doc


def test_url_nova_preserva_versao_anterior(tmp_path: Path) -> None:
    doc = _baixar(tmp_path, ClienteFalso({DOC.url: PDF}))
    # Estado que `mesclar` deixa quando o endereço muda.
    pendente = replace(doc, url="https://exemplo.test/novo", sha256="", bytes=0)
    novo = _baixar(tmp_path, ClienteFalso({pendente.url: NOVO}), pendente)
    assert len(novo.anteriores) == 1
    assert (tmp_path / novo.anteriores[0]).read_bytes() == PDF


def _lote(raiz: Path, cliente: ClienteFalso, *atos: Ato) -> list[str]:
    _, falhas = baixar(cliente, raiz, atos, HOJE)
    return [f.motivo for f in falhas]


def test_resposta_que_nao_e_pdf_vira_falha(tmp_path: Path) -> None:
    motivos = _lote(tmp_path, ClienteFalso({DOC.url: b"<html>"}), ATO_1020)
    assert motivos == ["a resposta não é um PDF"]
    assert not list(tmp_path.rglob("*.pdf"))


def test_fonte_sem_resposta_vira_falha_e_segue(tmp_path: Path) -> None:
    outro = replace(ATO_1020, id="bn1", documentos=(replace(DOC, url="https://b"),))
    atos, falhas = baixar(
        ClienteFalso({"https://b": PDF}), tmp_path, [ATO_1020, outro], HOJE
    )
    assert [f.ato_id for f in falhas] == ["bn2265"]
    assert atos[1].documentos[0].sha256


def test_ato_sem_documento_vira_pendencia_com_links(tmp_path: Path) -> None:
    ato = replace(ATO_1020, documentos=(), links=("http://intraprevic/x",))
    (motivo,) = _lote(tmp_path, ClienteFalso(), ato)
    assert "sem PDF" in motivo
    assert "http://intraprevic/x" in motivo


def test_interrupcao_nao_deixa_pdf_parcial(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def cair(*_: object) -> None:
        raise KeyboardInterrupt

    with monkeypatch.context() as m:
        m.setattr(os, "replace", cair)
        with pytest.raises(KeyboardInterrupt):
            _baixar(tmp_path, ClienteFalso({DOC.url: PDF}))
    assert not list(tmp_path.rglob("*.pdf"))
    assert _baixar(tmp_path, ClienteFalso({DOC.url: PDF})).sha256


def test_progresso_e_salvo_a_cada_ato(tmp_path: Path) -> None:
    class Cai(ClienteFalso):
        def bytes(self, url: str) -> bytes:
            if len(self.pedidos) == 2:
                raise KeyboardInterrupt
            return super().bytes(url)

    atos = [replace(ATO_1020, id=f"bn{i}") for i in (1, 2, 3)]
    salvos: list[Ato] = []
    with pytest.raises(KeyboardInterrupt):
        baixar(Cai({DOC.url: PDF}), tmp_path, atos, HOJE, salvar=salvos.append)
    assert [a.id for a in salvos] == ["bn1", "bn2"]


def test_ato_sem_ano(tmp_path: Path) -> None:
    del tmp_path
    assert "/sem-ano/" in caminho_pdf(replace(ATO_1020, ano=0), DOC)


def test_novo_principal_nao_sobrescreve_o_pdf_do_antigo(tmp_path: Path) -> None:
    consolidada = Documento("9", "Versão CONSOLIDADA", "c.pdf", "https://c")
    antigo = _baixar(tmp_path, ClienteFalso({DOC.url: PDF}))
    ato = replace(ATO_1020, documentos=(replace(antigo, papel="versao"), consolidada))
    cliente = ClienteFalso({"https://c": NOVO})
    (atual,), falhas = baixar(cliente, tmp_path, [ato], HOJE)
    assert falhas == ()
    original, nova = atual.documentos
    assert original.caminho != nova.caminho
    assert (tmp_path / original.caminho).read_bytes() == PDF
    assert (tmp_path / nova.caminho).read_bytes() == NOVO


def test_para_quando_o_portal_deixa_de_responder(tmp_path: Path) -> None:
    atos = [replace(ATO_1020, id=f"bn{i}") for i in range(1, 21)]
    cliente = ClienteFalso()
    tratados, falhas = baixar(cliente, tmp_path, atos, HOJE)
    assert len(cliente.pedidos) == len(tratados) == len(falhas) == 5


def test_anexo_recriado_com_outro_codigo_preserva_o_pdf_antigo(tmp_path: Path) -> None:
    antigo = _baixar(tmp_path, ClienteFalso({DOC.url: PDF}), DOC)
    recriado = replace(DOC, id="9999", url="https://previc.test/9999")
    novo = _baixar(tmp_path, ClienteFalso({recriado.url: NOVO}), recriado)
    assert novo.caminho == antigo.caminho
    assert (tmp_path / novo.caminho).read_bytes() == NOVO
    assert [(tmp_path / a).read_bytes() for a in novo.anteriores] == [PDF]


def test_links_quebrados_nao_interrompem_o_download(tmp_path: Path) -> None:
    quebrados = [
        replace(ATO_1020, id=f"bn{i}", documentos=(replace(DOC, url=f"https://x/{i}"),))
        for i in range(6)
    ]
    cliente = ClienteFalso(
        {DOC.url: PDF}, inexistentes={f"https://x/{i}" for i in range(6)}
    )
    tratados, falhas = baixar(cliente, tmp_path, [*quebrados, ATO_1020], HOJE)
    assert len(tratados) == 7
    assert len(falhas) == 6

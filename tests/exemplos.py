"""Atos de exemplo usados por vários testes."""

from previc.modelo import Ato, Documento

ATO_1020 = Ato(
    id="bn2265",
    origem="busca-normas",
    tipo="Portaria Previc",
    orgao="Previc",
    numero="1020",
    titulo="Portaria Previc n.º 1.020, de 15 de dezembro de 2026",
    ementa="Dispõe sobre a atualização dos valores da penalidade pecuniária.",
    data="2026-12-15",
    data_publicacao="2026-12-22",
    ano=2026,
    situacao="vigente",
    url="https://previc.bnweb.org/bnportal/pt-BR/search/2265",
    documentos=(
        Documento(
            id="2627",
            descricao="PORTARIA PREVIC Nº 1.020",
            arquivo="PORTARIA 1.020.pdf",
            url="https://exemplo.test/2627",
        ),
    ),
)

ORIENTACAO_3 = Ato(
    id="orientacao-n-3-2026-drpps",
    origem="complementar",
    tipo="Orientação MPS",
    orgao="MPS",
    numero="3",
    titulo="Orientação nº 3/2026/DRPPS, de 13 de outubro de 2026",
    ementa="",
    data="2026-10-13",
    data_publicacao="",
    ano=2026,
    situacao="a-confirmar",
    url="https://exemplo.test/orientacoes",
    documentos=(
        Documento(
            id="pdf",
            descricao="",
            arquivo="orientacao_3_2026.pdf",
            url="https://exemplo.test/orientacao_3_2026.pdf",
        ),
    ),
)

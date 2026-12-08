"""Testes da checagem por nome ou ISSN (sem rede)."""

import json

import pytest

from tools.journals import db as jdb
from tools.journals.checar import (checar, exportar_indice, irmaos,
                                   reindexar_titulos, resolver)


@pytest.fixture
def conn():
    c = jdb.connect(":memory:")
    jdb.init_db(c)
    # revista A: na Scopus (par de ISSNs), categoria de saúde no 1º quartil
    c.execute(
        "INSERT INTO scopus_fontes (issn, titulo, ativo, descontinuado, cobertura, tipo, "
        "asjc, fonte, ingerido_em, par) VALUES (?,?,?,?,?,?,?,?,?,?)",
        ("1111-1111", "Revista de Saúde Digital", 1, 0, None, "Journal", "[]", "t", "2026-12-08", "1111-222X"),
    )
    c.execute(
        "INSERT INTO scopus_fontes (issn, titulo, ativo, descontinuado, cobertura, tipo, "
        "asjc, fonte, ingerido_em, par) VALUES (?,?,?,?,?,?,?,?,?,?)",
        ("1111-222X", "Revista de Saúde Digital", 1, 0, None, "Journal", "[]", "t", "2026-12-08", "1111-1111"),
    )
    c.execute(
        "INSERT INTO scimago_categorias (issn, categoria, quartil, ano, ingerido_em) "
        "VALUES (?,?,?,?,?)", ("1111-1111", "Health Informatics", "Q1", 2025, "2026-12-08"),
    )
    # revista B: só no Qualis
    c.execute(
        "INSERT INTO qualis_raw (issn, titulo, estrato, areas, fonte, ingerido_em) "
        "VALUES (?,?,?,?,?,?)",
        ("3333-3333", "REVISTA DE SAÚDE COMUNITÁRIA", "A2", "[]", "t", "2026-12-08"),
    )
    c.commit()
    reindexar_titulos(c)
    yield c
    c.close()


def test_irmaos_junta_impresso_e_eletronico(conn):
    assert irmaos(conn, "1111-222X") == ["1111-1111", "1111-222X"]


def test_checar_por_issn_eletronico_usa_dados_do_impresso(conn):
    r = checar(conn, "1111-222X")
    assert len(r) == 1
    assert r[0]["veredito"] == "consolidado"
    assert r[0]["titulo"] == "Revista de Saúde Digital"
    assert r[0]["area_interesse"] is True


def test_checar_por_nome_sem_acento_e_parcial(conn):
    r = checar(conn, "saude digital")
    assert [x["titulo"] for x in r] == ["Revista de Saúde Digital"]


def test_checar_revista_so_do_qualis(conn):
    r = checar(conn, "Revista de Saúde Comunitária")
    assert r[0]["veredito"] == "nao_consolidado"
    assert r[0]["qualis"] == "A2"
    assert r[0]["pontos"] == 85


def test_nome_exato_vem_antes_do_parcial(conn):
    conn.execute(
        "INSERT INTO qualis_raw (issn, titulo, estrato, areas, fonte, ingerido_em) "
        "VALUES (?,?,?,?,?,?)",
        ("4444-4444", "REVISTA DE SAÚDE DIGITAL E SOCIEDADE", "B1", "[]", "t", "2026-12-08"),
    )
    conn.commit()
    reindexar_titulos(conn)
    grupos = resolver(conn, "revista de saude digital")
    assert grupos[0] == ["1111-1111", "1111-222X"]
    assert len(grupos) == 2


def test_issn_desconhecido_e_sinalizado(conn):
    r = checar(conn, "9999-9999")
    assert r[0]["conhecido"] is False


def test_nome_inexistente_devolve_vazio(conn):
    assert checar(conn, "zzzz qqqq") == []


def test_exportar_indice(conn, tmp_path):
    destino = tmp_path / "indice.json"
    stats = exportar_indice(conn, destino)
    dados = json.loads(destino.read_text(encoding="utf-8"))
    assert stats["periodicos"] == 2 == len(dados["itens"])
    item = next(i for i in dados["itens"] if "1111-1111" in i[1])
    assert item[2] == "c" and item[7] == 1

"""Testes das melhorias 2 e 3 do Radar Qualis (13/12/2026), sem rede."""

import json

import pytest

from tools.journals import db as jdb
from tools.journals.ampliar import selecionar
from tools.journals.import_extraction import importar
from tools.journals.instrucoes import (_bloqueio_previo, _links_da_pagina,
                                       _urls_por_padrao)
from tools.journals.melhor_qualis import consultar, normalizar_tipo, tipos_que_casam


@pytest.fixture
def conn():
    c = jdb.connect(":memory:")
    jdb.init_db(c)
    yield c
    c.close()


def _qualis(conn, issn, titulo, estrato, areas):
    conn.execute("INSERT INTO qualis_raw (issn, titulo, estrato, areas, fonte, ingerido_em) "
                 "VALUES (?,?,?,?,?,?)", (issn, titulo, estrato, json.dumps(areas), "teste", "2026-12-13"))


def test_selecao_pega_a1_a_b1_da_area_e_marca_quem_ja_esta(conn):
    _qualis(conn, "1111-1111", "REVISTA A", "A1", ["SAÚDE COLETIVA"])
    _qualis(conn, "2222-2222", "REVISTA B", "B2", ["SAÚDE COLETIVA"])
    _qualis(conn, "3333-3333", "REVISTA C", "A2", ["MEDICINA I"])
    _qualis(conn, "4444-4444", "REVISTA D", "B1", ["SAÚDE COLETIVA", "ENFERMAGEM"])
    jdb.upsert_periodico(conn, "4444-4444", titulo="Revista D")
    grupos, resumo = selecionar(conn)
    assert {g["issn"] for g in grupos} == {"1111-1111", "4444-4444"}
    assert resumo == {"grupos": 2, "ja_na_base": 1}


def test_sage_e_taylor_nao_sao_tentadas():
    assert "SAGE" in _bloqueio_previo({"homepage_url": "https://journals.sagepub.com/home/x", "editora": ""})
    assert "Taylor" in _bloqueio_previo({"homepage_url": "", "editora": "Taylor & Francis"})
    assert _bloqueio_previo({"homepage_url": "https://www.scielo.br/j/csp/", "editora": "Fiocruz"}) is None


def test_padroes_de_editora():
    assert _urls_por_padrao("https://www.mdpi.com/journal/ijerph")[0].endswith("/journal/ijerph/instructions")
    assert "/about/submissions" in _urls_por_padrao("https://rev.ufmg.br/index.php/rev/index")[0]
    assert _urls_por_padrao("https://exemplo.org/") == []


def test_links_preferem_instrucoes_da_propria_revista():
    html = ('<a href="/about">About</a><a href="/for-authors">Instructions for authors</a>'
            '<a href="https://editora.com/about">About</a>')
    links = _links_da_pagina(html, "https://revista.org/")
    assert links[0] == "https://revista.org/for-authors"
    assert "https://editora.com/about" not in links


def test_tipo_por_nome_ou_chave():
    assert normalizar_tipo("relato de experiência") == "relato-de-experiencia"
    assert normalizar_tipo("original") == "original"
    assert tipos_que_casam(["Artigo", "Relato de Experiência", "Ensaio"], "relato-de-experiencia") == ["Relato de Experiência"]
    assert tipos_que_casam(["Original Article", "Review"], "relato-de-experiencia") == []


def _revista(conn, issn, titulo, estrato, tipos, veredito="consolidado"):
    jdb.upsert_periodico(conn, issn, titulo=titulo, qualis_estrato=estrato, area_interesse=1,
                         veredito=veredito, tipos_artigo=json.dumps(tipos),
                         tipos_trecho="trecho", tipos_fonte="https://x")


def test_melhor_qualis_ordena_pelo_estrato_e_conta_lacunas(conn):
    _revista(conn, "1111-1111", "Revista A2", "A2", ["Relato de experiência"])
    _revista(conn, "2222-2222", "Revista A1", "A1", ["Relato de experiência", "Artigo original"])
    _revista(conn, "3333-3333", "Revista A1 sem relato", "A1", ["Original article"])
    _revista(conn, "4444-4444", "Revista sem tipos", "A1", [])
    _revista(conn, "5555-5555", "Revista B2", "B2", ["Relato de experiência"])
    r = consultar(conn, "relato de experiência")
    assert [d["titulo"] for d in r["revistas"]] == ["Revista A1", "Revista A2"]
    assert r["sem_tipos_lidos"] == 1 and r["tipos_lidos_sem_este"] == 1


def test_importacao_guarda_trecho_e_aceita_url_por_campo(conn, tmp_path):
    jdb.upsert_periodico(conn, "1111-1111", titulo="Revista")
    for nome, texto in (("a", "Article types: Original Article, Review"),
                        ("b", "The article processing charge is USD 3,090.")):
        p = tmp_path / f"{nome}.txt"
        p.write_text(texto, encoding="utf-8")
        conn.execute("INSERT INTO snapshots VALUES (?,?,?,?)",
                     ("1111-1111", f"https://r/{nome}", "2026-12-13", str(p)))
    arq = tmp_path / "ext.json"
    arq.write_text(json.dumps([{
        "issn_l": "1111-1111",
        "tipos_artigo": ["Original Article", "Review"],
        "tipos_trecho": "Article types: Original Article, Review", "tipos_artigo_url": "https://r/a",
        "apc_valor_pagina": 3090, "apc_moeda_pagina": "USD",
        "apc_trecho": "article processing charge is USD 3,090", "apc_valor_pagina_url": "https://r/b",
        "tempo_1a_decisao_dias": 10, "tempo_trecho": "inventado", "tempo_1a_decisao_dias_url": "https://r/a",
    }]), encoding="utf-8")
    importar(conn, arq)
    row = jdb.get_periodico(conn, "1111-1111")
    assert json.loads(row["tipos_artigo"]) == ["Original Article", "Review"]
    assert row["tipos_trecho"] == "Article types: Original Article, Review"
    assert row["apc_pagina_valor"] == 3090 and row["apc_pagina_moeda"] == "USD"
    assert row["apc_pagina_fonte"] == "https://r/b"
    assert row["tempo_1a_decisao_dias"] is None  # trecho que não está na página é recusado


def test_cli_nao_sombreia_db_path():
    """Importar DB_PATH dentro de _dispatch o torna local e quebra `recalcular` (13/12/2026)."""
    from tools.journals import cli
    assert "DB_PATH" not in cli._dispatch.__code__.co_varnames


def test_motivo_legivel():
    from tools.journals.instrucoes import legivel
    assert legivel("não lida: página inicial — bloqueio: HTTP 200 (Client Challenge)").endswith("(desafio anti-robô)")
    assert "404" in legivel("não lida: página inicial — falha: HTTP 404")
    assert legivel("não lida: página inicial — falha: ConnectTimeout") == "não lida: o site da revista não respondeu"
    assert legivel("lida") == "lida"

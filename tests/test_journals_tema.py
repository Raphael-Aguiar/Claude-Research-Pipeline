"""Busca e ordenação pelo tema (melhoria 1 da revisão de 07/12/2026)."""

import json

from tools.journals.candidates import _lotes, _pares, LIMITE_BUSCA
from tools.journals.rank import aderencia_topicos, nao_e_revista


def test_pares_combina_duas_a_duas():
    pares = _pares(["rural medical education", "faculty workload", "k-means"])
    assert len(pares) == 3
    assert '("rural medical education" AND "faculty workload")' in pares


def test_pares_com_uma_palavra_so():
    assert _pares(["dashboard"]) == ['"dashboard"']


def test_lotes_respeitam_o_limite_do_openalex():
    termos = [f"termo bem comprido numero {i}" for i in range(12)]
    lotes = _lotes(_pares(termos))
    assert len(lotes) > 1
    assert all(len(l) <= LIMITE_BUSCA for l in lotes)
    assert sum(l.count(" AND ") for l in lotes) == 66


def test_aderencia_distingue_o_tema():
    consulta = {"keywords_en": ["rural medical education", "clinical supervision"]}
    educacao = json.dumps(["Innovations in Medical Education", "Rural development and sustainability",
                           "Clinical Reasoning and Diagnostic Skills"])
    imagem = json.dumps(["Radiomics and Machine Learning in Medical Imaging", "AI in cancer detection"])
    assert aderencia_topicos(consulta, educacao) > 0.5
    assert aderencia_topicos(consulta, imagem) < 0.3


def test_aderencia_sem_topicos_e_zero():
    assert aderencia_topicos({"keywords_en": ["x y"]}, None) == 0.0
    assert aderencia_topicos({"keywords_en": ["x y"]}, "[]") == 0.0


def test_aderencia_usa_o_tema_sem_palavras_chave():
    consulta = {"tema": "health services management"}
    assert aderencia_topicos(consulta, json.dumps(["Health Services Management and Policy"])) == 1.0


def test_plural_conta_igual():
    consulta = {"keywords_en": ["home care services"]}
    assert aderencia_topicos(consulta, json.dumps(["Home Care Service Delivery"])) == 1.0


def test_nao_e_revista():
    assert nao_e_revista({"nao_sao_revistas": ["2331-8422"]}, "2331-8422")
    assert not nao_e_revista({"nao_sao_revistas": []}, "2331-8422")

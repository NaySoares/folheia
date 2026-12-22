from app.image_ops import analyze_layout, find_gutter_x, preprocess, split_spread
from tests.conftest import make_page, make_spread


def test_pagina_unica_em_pe():
    decision = analyze_layout(make_page())
    assert decision.layout == "single"
    assert decision.confidence > 0.8


def test_livro_aberto_duas_paginas():
    decision = analyze_layout(make_spread())
    assert decision.layout == "spread"


def test_pagina_larga_unica_nao_vira_dupla():
    # Texto cruzando o centro: é uma página larga, não livro aberto.
    wide = make_page(width=1600, height=1100, x0=90, x1=1510)
    assert analyze_layout(wide).layout == "single"


def test_corte_na_dobra_esquerda_depois_direita():
    spread = make_spread()
    gutter = find_gutter_x(spread)
    assert 700 < gutter < 900
    left, right = split_spread(spread)
    assert left.width + right.width == spread.width
    assert left.height == right.height == spread.height


def test_preprocess_amplia_pagina_pequena():
    small = make_page(width=500, height=700)
    assert preprocess(small).width >= 1600

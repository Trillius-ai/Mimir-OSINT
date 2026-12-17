"""UI do Mimir em mobile, desktop e TV (Playwright, estado sintético).

Cada viewport percorre as 8 tabs: clica, confirma painel visível, screenshot,
sem overflow horizontal e sem erros de consola. TV (≥1100px, inclui o
browser da Samsung ~1280) não pode ter scroll da página; mobile tem de
manter header/tabs utilizáveis e a grelha do Espaço sem transbordar.
"""
import pytest

from tests.ui.conftest import SCREENSHOTS

pytestmark = pytest.mark.ui

TABS = ["geral", "noticias", "desastres", "mercados",
        "ciber", "previsoes", "espaco", "portugal"]

VIEWPORTS = {
    "mobile": ({"width": 390, "height": 844}, True),
    "desktop": ({"width": 1440, "height": 900}, False),
    "tv": ({"width": 1920, "height": 1080}, False),
    "tv-samsung": ({"width": 1280, "height": 720}, False),
}


def _overflow_x(page):
    return page.evaluate("""() => Math.max(
        document.documentElement.scrollWidth,
        document.body ? document.body.scrollWidth : 0) - window.innerWidth""")


def _canvas_painted(page, selector):
    """Canvas com conteúdo real: muitos píxeis diferentes do fundo #02100a."""
    return page.evaluate("""(sel) => {
        const cv = document.querySelector(sel);
        if (!cv || !cv.width) return 0;
        const x = cv.getContext('2d');
        const img = x.getImageData(0, 0, cv.width, cv.height).data;
        let painted = 0;
        for (let i = 0; i < img.length; i += 16) {
            if (Math.abs(img[i] - 2) > 12 || Math.abs(img[i+1] - 16) > 12
                    || Math.abs(img[i+2] - 10) > 12) painted++;
        }
        return painted;
    }""", selector)


@pytest.mark.parametrize("nome", list(VIEWPORTS))
def test_todas_as_tabs(page_factory, nome):
    viewport, touch = VIEWPORTS[nome]
    page, errors = page_factory(viewport, touch=touch)
    SCREENSHOTS.mkdir(parents=True, exist_ok=True)

    for tab_id in TABS:
        page.click(f'button[data-tab="{tab_id}"]')
        page.wait_for_timeout(350)
        panel = page.locator(f"#panel-{tab_id}")
        assert panel.is_visible(), f"{nome}/{tab_id}: painel não visível"
        assert page.locator(f'button[data-tab="{tab_id}"].on').count() == 1
        # conteúdo principal presente (cartões com texto)
        texto = panel.inner_text().strip()
        assert len(texto) > 40, f"{nome}/{tab_id}: painel quase vazio: {texto[:80]!r}"
        assert _overflow_x(page) <= 1, \
            f"{nome}/{tab_id}: overflow horizontal de {_overflow_x(page)}px"
        page.screenshot(path=str(SCREENSHOTS / f"{nome}-{tab_id}.png"))

    assert not errors, f"{nome}: erros de consola/JS: {errors}"


@pytest.mark.parametrize("nome", list(VIEWPORTS))
def test_mapa_desenhado(page_factory, nome):
    viewport, touch = VIEWPORTS[nome]
    page, errors = page_factory(viewport, touch=touch)
    assert _canvas_painted(page, "#map") > 500, f"{nome}: mapa em branco"
    assert _canvas_painted(page, "#spark") > 20, f"{nome}: sparkline em branco"
    assert not errors, f"{nome}: erros de consola/JS: {errors}"


@pytest.mark.parametrize("nome", ["desktop", "tv", "tv-samsung"])
def test_tv_sem_scroll_da_pagina(page_factory, nome):
    viewport, touch = VIEWPORTS[nome]
    page, errors = page_factory(viewport, touch=touch)
    for tab_id in TABS:
        page.click(f'button[data-tab="{tab_id}"]')
        page.wait_for_timeout(250)
        estado = page.evaluate("""() => {
            window.scrollTo(0, 500);
            return {y: window.scrollY,
                    bodyOverflow: getComputedStyle(document.body).overflow,
                    docH: document.documentElement.scrollHeight,
                    winH: window.innerHeight};
        }""")
        assert estado["y"] == 0, f"{nome}/{tab_id}: página fez scroll ({estado})"
        assert estado["docH"] <= estado["winH"] + 1, \
            f"{nome}/{tab_id}: documento mais alto que o ecrã ({estado})"
        # cartões fazem scroll por dentro em vez de cortarem conteúdo
        cartoes = page.evaluate("""(sel) => [...document.querySelectorAll(sel + ' .card')]
            .map(c => getComputedStyle(c).overflowY)""", f"#panel-{tab_id}")
        assert cartoes and all(o == "auto" for o in cartoes), \
            f"{nome}/{tab_id}: cartões sem scroll interno: {cartoes}"
    assert not errors, f"{nome}: erros de consola/JS: {errors}"


def test_mobile_header_e_espaco(page_factory):
    page, errors = page_factory(*[VIEWPORTS["mobile"][0]], touch=True)
    # header e tabs utilizáveis: título visível, botões com altura de toque
    assert page.locator("h1").is_visible()
    alturas = page.evaluate("""() => [...document.querySelectorAll('.tabs button')]
        .map(b => b.getBoundingClientRect().height)""")
    assert alturas and min(alturas) >= 40, f"tabs baixas demais para toque: {alturas}"
    page.click('button[data-tab="espaco"]')
    page.wait_for_timeout(600)
    assert _overflow_x(page) <= 1, "mobile/espaco: overflow horizontal"
    assert _canvas_painted(page, "#globe") > 200, "mobile: globo em branco"
    assert not errors, f"mobile: erros de consola/JS: {errors}"


def test_clima_com_previsao_mockada(page_factory):
    page, errors = page_factory(VIEWPORTS["desktop"][0])
    page.click('button[data-tab="portugal"]')
    page.wait_for_function(
        "document.querySelectorAll('#forecast5 .day').length === 5")
    assert _canvas_painted(page, "#radar") > 200, "radar em branco"
    assert not errors, f"clima: erros de consola/JS: {errors}"


def test_tv_samsung_mapa_e_radar_inteiros(page_factory):
    """A 1280x720 o mapa e o radar têm de caber inteiros no cartão,
    sem ficarem cortados à espera de scroll interno."""
    page, errors = page_factory(VIEWPORTS["tv-samsung"][0])
    for tab_id, canvas in [("geral", "#map"), ("portugal", "#radar")]:
        page.click(f'button[data-tab="{tab_id}"]')
        page.wait_for_timeout(400)
        vis = page.evaluate("""(sel) => {
            const cv = document.querySelector(sel);
            const card = cv.closest('.card');
            const a = cv.getBoundingClientRect(), b = card.getBoundingClientRect();
            const visivel = Math.max(0, Math.min(a.bottom, b.bottom)
                                         - Math.max(a.top, b.top));
            return {altura: a.height, fracao: a.height ? visivel / a.height : 0};
        }""", canvas)
        assert vis["altura"] >= 110, f"{canvas} baixo demais: {vis}"
        assert vis["fracao"] >= 0.9, f"{canvas} cortado no cartão: {vis}"
    assert not errors, f"tv-samsung: erros de consola/JS: {errors}"

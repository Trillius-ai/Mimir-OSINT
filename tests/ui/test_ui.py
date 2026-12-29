"""UI do Mimir em mobile, desktop e TV (Playwright, estado sintético).

Cada viewport percorre as 9 tabs: clica, confirma painel visível, screenshot,
sem overflow horizontal e sem erros de consola. TV (≥1100px, inclui o
browser da Samsung ~1280) não pode ter scroll da página; mobile tem de
manter header/tabs utilizáveis e a grelha do Espaço sem transbordar.
"""
import pytest

from tests.ui.conftest import SCREENSHOTS

pytestmark = pytest.mark.ui

TABS = ["geral", "noticias", "eventos", "desastres", "mercados",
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
        # cartões contêm o layout; scroll interno só em listas longas
        cartoes = page.evaluate("""(sel) => [...document.querySelectorAll(sel + ' .card')]
            .map(c => getComputedStyle(c).overflowY)""", f"#panel-{tab_id}")
        assert cartoes and all(o == "hidden" for o in cartoes), \
            f"{nome}/{tab_id}: cartões não contêm o layout: {cartoes}"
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
        "() => (document.querySelectorAll('#forecast5 .day').length === 5)")
    assert _canvas_painted(page, "#radar") > 200, "radar em branco"
    assert not errors, f"clima: erros de consola/JS: {errors}"


@pytest.mark.parametrize("nome", ["desktop", "tv", "tv-samsung"])
def test_tv_samsung_mapa_e_radar_inteiros(page_factory, nome):
    """A 1280x720 o mapa e o radar têm de caber inteiros no cartão,
    sem ficarem cortados à espera de scroll interno."""
    page, errors = page_factory(VIEWPORTS[nome][0])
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
    assert not errors, f"{nome}: erros de consola/JS: {errors}"


@pytest.mark.parametrize("nome", ["desktop", "tv", "tv-samsung"])
def test_formato_proporcional_cartoes_no_ecra(page_factory, nome):
    """Desktop/TV: formato único proporcional — todos os cartões da tab
    ativa totalmente dentro do viewport, sem cortes nem scroll da página."""
    viewport, touch = VIEWPORTS[nome]
    page, errors = page_factory(viewport, touch=touch)
    for tab_id in TABS:
        page.click(f'button[data-tab="{tab_id}"]')
        page.wait_for_timeout(250)
        fora = page.evaluate("""(sel) => {
            const W = window.innerWidth, H = window.innerHeight;
            return [...document.querySelectorAll(sel + ' .card')]
                .map(c => c.getBoundingClientRect())
                .filter(r => r.width > 0 && (r.left < -1 || r.top < -1
                    || r.right > W + 1 || r.bottom > H + 1))
                .map(r => [r.left, r.top, r.right, r.bottom].map(Math.round));
        }""", f"#panel-{tab_id}")
        assert not fora, f"{nome}/{tab_id}: cartões fora do ecrã: {fora}"
    assert not errors, f"{nome}: erros de consola/JS: {errors}"


def test_tipografia_escala_com_o_ecra(page_factory):
    """A fonte base cresce com a resolução: 720p < 900p < 1080p, para o
    formato se manter igual em vez de encolher/cortar."""
    tamanhos = {}
    for nome in ["tv-samsung", "desktop", "tv"]:
        page, errors = page_factory(VIEWPORTS[nome][0])
        tamanhos[nome] = page.evaluate(
            "() => parseFloat(getComputedStyle(document.documentElement).fontSize)")
        assert not errors, f"{nome}: erros de consola/JS: {errors}"
    assert tamanhos["tv-samsung"] < tamanhos["desktop"] < tamanhos["tv"], \
        f"fontes não escalam com o ecrã: {tamanhos}"


@pytest.mark.parametrize("nome", ["desktop", "tv", "tv-samsung"])
def test_sem_buracos_na_grelha(page_factory, nome):
    """Desktop/TV: os cartões preenchem a grelha — sem buracos vazios
    grandes (canto sem cartão) em nenhuma tab."""
    viewport, touch = VIEWPORTS[nome]
    page, errors = page_factory(viewport, touch=touch)
    for tab_id in TABS:
        page.click(f'button[data-tab="{tab_id}"]')
        page.wait_for_timeout(250)
        cobertura = page.evaluate("""(sel) => {
            const panel = document.querySelector(sel);
            const pr = panel.getBoundingClientRect();
            const cards = [...panel.querySelectorAll('.card')]
                .map(c => c.getBoundingClientRect())
                .filter(r => r.width > 0 && r.height > 0);
            // área coberta por amostragem de pontos da grelha do painel
            let dentro = 0, total = 0;
            for (let y = pr.top + 6; y < pr.bottom - 4; y += 14)
                for (let x = pr.left + 6; x < pr.right - 4; x += 14) {
                    total++;
                    if (cards.some(r => x >= r.left && x <= r.right
                                     && y >= r.top && y <= r.bottom)) dentro++;
                }
            return total ? dentro / total : 0;
        }""", f"#panel-{tab_id}")
        assert cobertura >= 0.9, \
            f"{nome}/{tab_id}: buracos na grelha, cobertura {cobertura:.2f}"
    assert not errors, f"{nome}: erros de consola/JS: {errors}"


@pytest.mark.parametrize("nome", ["desktop", "tv", "tv-samsung"])
def test_mapa_preenche_e_componentes_visiveis(page_factory, nome):
    """Mapa ocupa a largura útil do cartão (terra pintada até às margens,
    sem letterbox) e os componentes do índice estão todos visíveis."""
    viewport, touch = VIEWPORTS[nome]
    page, errors = page_factory(viewport, touch=touch)
    page.wait_for_timeout(400)
    estado = page.evaluate("""() => {
        const cv = document.querySelector('#map');
        const card = cv.closest('.card').getBoundingClientRect();
        const r = cv.getBoundingClientRect();
        const x = cv.getContext('2d');
        const faixa = (x0, x1) => {
            const img = x.getImageData(x0, 0, x1 - x0, cv.height).data;
            let n = 0;
            for (let i = 0; i < img.length; i += 16)
                if (Math.abs(img[i] - 2) > 12 || Math.abs(img[i+1] - 16) > 12
                        || Math.abs(img[i+2] - 10) > 12) n++;
            return n;
        };
        const tparts = document.querySelector('#tparts');
        const icard = tparts.closest('.card').getBoundingClientRect();
        const itens = [...tparts.querySelectorAll('li')];
        return {
            largura: r.width / card.width,
            esquerda: faixa(0, Math.round(cv.width * 0.08)),
            direita: faixa(Math.round(cv.width * 0.92), cv.width),
            componentes: itens.length,
            componentes_fora: itens.filter(li => {
                const b = li.getBoundingClientRect();
                return b.bottom > icard.bottom + 1 || b.top < icard.top - 1;
            }).length,
            tparts_scroll: tparts.scrollHeight - tparts.clientHeight,
        };
    }""")
    assert estado["largura"] >= 0.8, f"{nome}: mapa estreito no cartão: {estado}"
    assert estado["esquerda"] > 30 and estado["direita"] > 30, \
        f"{nome}: letterbox lateral no mapa: {estado}"
    assert estado["componentes"] >= 8, f"{nome}: poucos componentes: {estado}"
    assert estado["componentes_fora"] == 0, \
        f"{nome}: componentes do índice escondidos: {estado}"
    assert estado["tparts_scroll"] <= 2, \
        f"{nome}: componentes do índice com scroll: {estado}"
    assert not errors, f"{nome}: erros de consola/JS: {errors}"


@pytest.mark.parametrize("nome", list(VIEWPORTS))
def test_cogwheel_opcoes_em_todas_as_tabs(page_factory, nome):
    """Cogwheel no header, visível em todas as tabs/viewports; modal abre
    e fecha por Esc, X e clique fora."""
    viewport, touch = VIEWPORTS[nome]
    page, errors = page_factory(viewport, touch=touch)
    cog = page.locator("#options-open")
    modal = page.locator("#options-modal")
    assert cog.get_attribute("aria-label") == "Opções"
    assert cog.locator("svg").count() == 1
    for tab_id in TABS:
        page.click(f'button[data-tab="{tab_id}"]')
        page.wait_for_timeout(120)
        assert cog.is_visible(), f"{nome}/{tab_id}: cogwheel não visível"
        caixa = cog.bounding_box()
        assert caixa and caixa["width"] >= 40 and caixa["height"] >= 40, \
            f"{nome}/{tab_id}: cogwheel pequeno demais: {caixa}"
    assert modal.is_hidden()
    cog.click()
    assert modal.is_visible(), f"{nome}: modal não abriu"
    assert cog.get_attribute("aria-expanded") == "true"
    for selector in ["#lang", "#focountry", "#focity", "#unit", "#localdate"]:
        assert page.locator(selector).is_visible(), \
            f"{nome}: opção {selector} não visível no modal"
    page.keyboard.press("Escape")
    assert modal.is_hidden(), f"{nome}: Esc não fechou o modal"
    cog.click()
    page.click("#options-close")
    assert modal.is_hidden(), f"{nome}: X não fechou o modal"
    cog.click()
    page.mouse.click(8, 8)  # backdrop, fora do cartão do modal
    assert modal.is_hidden(), f"{nome}: clique fora não fechou o modal"
    assert cog.get_attribute("aria-expanded") == "false"
    assert not errors, f"{nome}: erros de consola/JS: {errors}"


def test_opcoes_modal_funcional_e_screenshots(page_factory):
    """Mudar língua/país/cidade/temperatura no modal continua a funcionar
    e a guardar em localStorage; screenshots desktop+mobile do modal."""
    SCREENSHOTS.mkdir(parents=True, exist_ok=True)
    page, errors = page_factory(VIEWPORTS["desktop"][0])
    page.click("#options-open")
    page.wait_for_timeout(250)
    page.screenshot(path=str(SCREENSHOTS / "desktop-opcoes-modal.png"))

    page.select_option("#lang", "en")
    assert page.evaluate("localStorage.getItem('osint-lang')") == "en"
    assert page.locator("#options-title").text_content().strip() == "Options // Mimir"
    assert page.locator("#options-open").get_attribute("aria-label") == "Options"
    page.select_option("#lang", "pt")
    assert page.locator("#options-title").text_content().strip() == "Opções // Mimir"

    page.fill("#focountry", "Espanha")
    page.wait_for_function("() => (localStorage.getItem('mimir-country') === 'Espanha')")
    assert page.input_value("#focity") == "Madrid"
    page.fill("#focountry", "Portugal")
    page.wait_for_function("() => (localStorage.getItem('mimir-country') === 'Portugal')")

    page.fill("#focity", "Porto")
    page.wait_for_function(
        "() => (document.querySelectorAll('#citylist option').length === 1)")
    page.locator("#focity").press("Tab")  # onchange -> pickCity
    page.wait_for_function("() => (localStorage.getItem('mimir-city') === 'Porto')")
    assert page.input_value("#focity") == "Porto"

    page.select_option("#unit", "f")
    assert page.evaluate("localStorage.getItem('mimir-unit')") == "f"
    page.keyboard.press("Escape")
    page.click('button[data-tab="portugal"]')
    page.wait_for_function(
        "() => (document.querySelectorAll('#forecast5 .day').length === 5)")
    assert "°F" in page.locator("#forecast5").inner_text()
    assert not errors, f"opções desktop: erros de consola/JS: {errors}"

    page, errors = page_factory(VIEWPORTS["mobile"][0], touch=True)
    page.click("#options-open")
    page.wait_for_timeout(250)
    assert page.locator("#options-modal").is_visible()
    assert _overflow_x(page) <= 1, "mobile/modal: overflow horizontal"
    page.screenshot(path=str(SCREENSHOTS / "mobile-opcoes-modal.png"))
    page.keyboard.press("Escape")
    assert page.locator("#options-modal").is_hidden()
    assert not errors, f"opções mobile: erros de consola/JS: {errors}"


def test_clima_sem_cartao_opcoes_e_sem_buraco(page_factory):
    """O cartão Opções saiu do Clima; previsão+radar preenchem o painel."""
    page, errors = page_factory(VIEWPORTS["desktop"][0])
    page.click('button[data-tab="portugal"]')
    page.wait_for_function(
        "() => (document.querySelectorAll('#forecast5 .day').length === 5)")
    estado = page.evaluate("""() => {
        const panel = document.querySelector('#panel-portugal');
        const pr = panel.getBoundingClientRect();
        const cards = [...panel.querySelectorAll('.card')]
            .map(c => c.getBoundingClientRect())
            .filter(r => r.width > 0 && r.height > 0);
        let dentro = 0, total = 0;
        for (let y = pr.top + 6; y < pr.bottom - 4; y += 14)
            for (let x = pr.left + 6; x < pr.right - 4; x += 14) {
                total++;
                if (cards.some(r => x >= r.left && x <= r.right
                                 && y >= r.top && y <= r.bottom)) dentro++;
            }
        return {
            texto: panel.innerText,
            modal_no_painel: !!panel.querySelector('#options-modal'),
            cobertura: total ? dentro / total : 0,
        };
    }""")
    assert "Opções // Mimir" not in estado["texto"], "cartão Opções continua no Clima"
    assert not estado["modal_no_painel"], "modal não deve viver dentro do painel Clima"
    assert estado["cobertura"] >= 0.9, \
        f"clima: buracos na grelha, cobertura {estado['cobertura']:.2f}"
    assert _canvas_painted(page, "#radar") > 200, "radar em branco"
    assert not errors, f"clima: erros de consola/JS: {errors}"


@pytest.mark.parametrize("nome", list(VIEWPORTS))
def test_radar_enquadra_portugal_inteiro(page_factory, nome):
    """Radar zoomed out o suficiente: Portugal continental inteiro
    (norte 43.25, sul 36.85, oeste -9.65, este -6.05) dentro da vista
    em qualquer proporção, com o scaling a acompanhar o elemento."""
    viewport, touch = VIEWPORTS[nome]
    page, errors = page_factory(viewport, touch=touch)
    page.click('button[data-tab="portugal"]')
    page.wait_for_function("() => (window.__RADAR_VIEW && window.__RADAR_VIEW.country)")
    page.wait_for_timeout(400)
    v = page.evaluate("window.__RADAR_VIEW")
    assert v["country"] == "Portugal", v
    b, vis = v["bounds"], v["visible"]
    assert vis["lon0"] <= b[0] and vis["lon1"] >= b[2], \
        f"{nome}: radar corta oeste/este de Portugal: {v}"
    assert vis["lat0"] <= b[1] and vis["lat1"] >= b[3], \
        f"{nome}: radar corta sul/norte de Portugal: {v}"
    # margem real, não encostado às bordas
    assert vis["lat1"] - b[3] > 0.05 and b[1] - vis["lat0"] > 0.05, \
        f"{nome}: Portugal sem margem norte/sul: {v}"
    assert _canvas_painted(page, "#radar") > 200, f"{nome}: radar em branco"
    assert _overflow_x(page) <= 1, f"{nome}: overflow horizontal no Clima"
    page.locator("#radar").scroll_into_view_if_needed()
    page.wait_for_timeout(250)
    SCREENSHOTS.mkdir(parents=True, exist_ok=True)
    page.screenshot(path=str(SCREENSHOTS / f"{nome}-clima-radar.png"))
    assert not errors, f"{nome}: erros de consola/JS: {errors}"


def test_radar_scaling_acompanha_elemento(page_factory):
    """Ao redimensionar, a vista recalcula: continua a caber Portugal
    inteiro e a escala muda com o tamanho do elemento."""
    page, errors = page_factory(VIEWPORTS["desktop"][0])
    page.click('button[data-tab="portugal"]')
    page.wait_for_function("() => (window.__RADAR_VIEW)")
    page.wait_for_timeout(300)
    antes = page.evaluate("window.__RADAR_VIEW")
    page.set_viewport_size({"width": 1100, "height": 1400})
    page.wait_for_function(
        f"() => (window.__RADAR_VIEW && window.__RADAR_VIEW.width !== {antes['width']})")
    page.wait_for_timeout(300)
    depois = page.evaluate("window.__RADAR_VIEW")
    assert depois["scale"] != antes["scale"], \
        f"escala não acompanhou o elemento: {antes} -> {depois}"
    b, vis = depois["bounds"], depois["visible"]
    assert vis["lon0"] <= b[0] and vis["lon1"] >= b[2] \
        and vis["lat0"] <= b[1] and vis["lat1"] >= b[3], \
        f"após resize corta Portugal: {depois}"
    assert not errors, f"resize radar: erros de consola/JS: {errors}"


@pytest.mark.parametrize("nome", list(VIEWPORTS))
def test_comparacao_sismica_responsiva(page_factory, nome):
    """Quatro cartões, sem buracos; correspondências possíveis com fontes."""
    viewport, touch = VIEWPORTS[nome]
    page, errors = page_factory(viewport, touch=touch)
    page.click('button[data-tab="desastres"]')
    page.evaluate("""() => renderSeismic({seismic_comparison: {
        observed: new Date().toISOString(),
        sources: {USGS: 'ok', EMSC: 'ok'},
        counts: {USGS: 1, EMSC: 1}, ambiguous: 0,
        matches: [{
            usgs: {url: 'https://example.com/usgs', mag: 5.4, place: 'Azores'},
            emsc: {url: 'https://example.com/emsc', mag: 5.3},
            difference: {km: 8, seconds: 12, magnitude: 0.1}
        }]
    }})""")
    grid = page.locator("#panel-desastres > .grid")
    assert grid.locator(".card").count() == 4
    cols = grid.evaluate("e => getComputedStyle(e).gridTemplateColumns.split(' ').length")
    assert cols == (1 if nome == "mobile" else 2)
    assert "1/1" in page.locator("#seismic-matches").inner_text()
    assert "sem divergências relevantes" in page.locator("#seismic-matches").inner_text()
    assert "não confirmação independente" in page.locator("#seismic-status").inner_text()
    assert _overflow_x(page) <= 1
    assert not errors, errors


def test_forecast_calibration_and_analytical_notices(page_factory):
    page, errors = page_factory(VIEWPORTS["desktop"][0])
    page.click('button[data-tab="previsoes"]')
    page.evaluate("""() => renderForecastReview({
        forecast_calibration: {model_version: 2, groups: {
            sismo7: {resolved: 2, brier: .09, baseline: .25, indeterminate: 1, sample: 'limited',
              shadow: {n: 2, distinct_n: 0, verdict: 'abstain', brier_delta: null}}
        }},
        analytical_notices: {observed: new Date().toISOString(), comparison_available: false,
            events: [{kind: 'coverage', status: 'active', coverage: 65, time: new Date().toISOString()}]}
    })""")
    assert "65%" in page.locator("#analytical-notices").inner_text()
    assert "Não são alertas oficiais" in page.locator("#notices-status").inner_text()
    page.locator("#calibration-title").click()
    calibration_text = page.locator("#calibration-groups").inner_text()
    assert "abstém-se" in calibration_text
    assert "shadow n=2/2" in calibration_text and "shadow abstém-se" in calibration_text
    assert "ΔBrier" not in calibration_text
    assert page.locator("#forecast-archive").get_attribute("href") == "/api/forecasts"
    fscore = page.locator("#fscore").inner_text()
    assert "2 emitidos / 0 bloqueados" in fscore
    assert "Quota30 GDELT aposentada" in fscore
    assert "RSS: 20% (10/50, 6 domínios)" in fscore
    assert "UCDP 26.0.10" in fscore
    assert not errors, errors


def test_archive_search_ui(page_factory):
    page, errors = page_factory(VIEWPORTS["desktop"][0])
    page.click('button[data-tab="noticias"]')
    page.locator("#archive-search-label").click()
    page.evaluate("""() => {
        window.__archiveSearchUrl = null;
        const originalFetch = window.fetch;
        window.fetch = (url, options) => {
            if (String(url).startsWith('/api/search?')) {
                window.__archiveSearchUrl = String(url);
                return Promise.resolve(new Response(JSON.stringify({
                    count: 1,
                    results: [{
                        kind: 'headline', title: 'Ação humanitária em Lisboa',
                        source: 'example.com', url: 'https://example.com/lisboa',
                        timestamp: new Date().toISOString(), snippet: 'Humanitário Portugal'
                    }]
                }), {status: 200, headers: {'Content-Type': 'application/json'}}));
            }
            return originalFetch(url, options);
        };
    }""")
    page.fill("#archive-q", "acao lisboa")
    page.select_option("#archive-kind", "headline")
    page.click("#archive-search-button")
    page.wait_for_function("() => (document.querySelector('#archive-results').textContent.includes('Lisboa'))")
    assert "q=acao%20lisboa" in page.evaluate("window.__archiveSearchUrl")
    assert "kind=headline" in page.evaluate("window.__archiveSearchUrl")
    assert "manchete não verificada" in page.locator("#archive-results").inner_text()
    assert page.locator("#archive-results a").get_attribute("href") == "https://example.com/lisboa"
    assert _overflow_x(page) <= 1
    assert not errors, errors


def test_risco_local_sem_dupla_contagem_nem_avisos_de_outra_zona(page_factory):
    """Vermelho costeiro em Lisboa + ondulação 6,06 m = 20 (mar), não soma.

    Aviso vermelho de outra área (Faro) e GDACS distante não contam;
    o rótulo diz o tipo dominante e a zona.
    """
    page, errors = page_factory(VIEWPORTS["desktop"][0])
    # O cartão de emergência/risco local vive na Visão geral; clicar em
    # Clima escondia o canvas e bounding_box() devolvia None.
    page.click('button[data-tab="geral"]')
    page.evaluate("""() => {
        DATA.quakes = [];
        DATA.alerts = [{title: 'Flood', level: 'Orange', lat: 0, lon: 0}];
        DATA.ipma = [
          {level: 'red', type: 'Agitação Marítima', area: 'LSB', end: '', text: ''},
          {level: 'red', type: 'Vento', area: 'FAR', end: '', text: ''}];
        DATA.marine.wave_height = 6.06;
        DATA.air_quality.european_aqi = 30;
        DATA.electricity.pt_avg = 100;
        DATA.food.change_pct = 0;
        DATA.space_weather.kp = 1;
        const now = new Date();
        const ym = d => d.toISOString().slice(0, 7);
        const row = (period, value, previous_value) =>
          ({rows: [{period, value, previous_value}]});
        DATA.socioeconomic = {
          prc_hicp_minr: row(ym(now), 3.4, 3.9),
          prc_hpi_q: row(now.getFullYear() + '-Q2', 16.5, 17.8),
          une_rt_m: row(ym(now), 5.7, 5.9),
          migr_imm1ctz: row(String(now.getFullYear() - 1), 394904, 461751),
          demo_pjan: row(String(now.getFullYear()), 11387222, null)};
        DATA.tension = {index: 40, parts: {'Conflitos ativos (War Map)': 21.6,
          'Mercados em queda': 3.9, 'Bens essenciais': 4, 'Cibersegurança': 4.5}};
        const ts = new Date().toISOString().replace(/[-:T]/g, '').slice(0, 14);
        DATA.war_events = Array.from({length: 50}, () => ({ts, lat: 49, lon: 32}));
        // Fonte única (23c): o score vem canónico do servidor; os dados
        // brutos acima só alimentam o detalhe (área IPMA, fontes, Europa).
        // Valores = fórmula do servidor para este cenário (mar sem dupla
        // contagem: vermelho costeiro 20, ondulação não soma).
        DATA.local_risks = {Lisboa: {index: 34, denom: 100, ref: 'Lisboa',
          parts: {quakes: 0, ipma: 0, sea: 20, gdacs: 0, env: 0, cost: 0.9,
                  housing: 4.0, unemployment: 0.8, immigration: 3.0,
                  external: 5.5}}};
        DATA.local_risk = DATA.local_risks.Lisboa;
        renderClimate();
    }""")
    page.wait_for_function(
        "() => (document.getElementById('emergency').textContent.includes('COSTEIRO'))")
    texto = page.locator("#emergency").inner_text()
    assert "RISCO COSTEIRO MODERADO" in texto, texto
    assert "Lisboa (LSB)" in texto, texto
    assert "Alertas GDACS" not in texto, texto
    barras = page.locator("#emergency .local-parts .bar")
    assert barras.count() == 10
    assert "Mar: 20/20" in texto and "Sismos: 0/15" in texto, texto
    assert "Custo de vida: 0,9/5" in texto and "Habitação: 4/5" in texto, texto
    assert "Imigração: 3/5" in texto and "fluxo migratório" in texto, texto
    assert "Exposição externa:" in texto and "conflitos Europa 24 h 50" in texto, texto
    assert barras.nth(2).get_attribute("aria-valuenow") == "20.0"
    assert "cobertura 100/100" in texto, texto
    assert "Histórico do risco local" in texto, texto
    assert page.locator("#localspark").count() == 1
    caixa = page.locator("#localspark").bounding_box()
    assert caixa and caixa["height"] >= 60, caixa
    # Cartões global/local uniformes: componentes antes do gráfico nos
    # dois, gráfico ancorado ao fundo com a mesma caixa/altura.
    assert texto.index("Componentes do índice local") < texto.index(
        "Histórico do risco local"), texto
    uniforme = page.evaluate("""() => {
      const cards = document.querySelectorAll('#panel-geral .index-card');
      const box = el => { const r = el.getBoundingClientRect();
        return {top: r.top, bottom: r.bottom, height: r.height}; };
      const g = cards[0], l = cards[1];
      return {
        cards: [box(g), box(l)],
        big: [getComputedStyle(g.querySelector('.big')).fontSize,
              getComputedStyle(l.querySelector('.big')).fontSize],
        charts: [box(g.querySelector('.index-chart')),
                 box(l.querySelector('.index-chart'))],
        parts: [g.querySelectorAll('.index-parts .bar').length,
                l.querySelectorAll('.index-parts .bar').length],
      };
    }""")
    assert abs(uniforme["cards"][0]["height"]
               - uniforme["cards"][1]["height"]) <= 1, uniforme
    assert uniforme["big"][0] == uniforme["big"][1], uniforme
    assert abs(uniforme["charts"][0]["height"]
               - uniforme["charts"][1]["height"]) <= 1, uniforme
    assert abs((uniforme["cards"][0]["bottom"]
                - uniforme["charts"][0]["bottom"])
               - (uniforme["cards"][1]["bottom"]
                  - uniforme["charts"][1]["bottom"])) <= 2, uniforme
    # Snapshot antigo/offline sem socioeconómico nem exposição externa:
    # o índice não pode apresentar-se como 0 definitivo — cobertura
    # parcial visível e rótulo provisório.
    page.evaluate("""async () => {
        DATA.socioeconomic = {};
        DATA.tension = {index: 40, parts: {}};
        DATA.ipma = []; DATA.marine.wave_height = 1;
        DATA.local_risks = {Lisboa: {index: 0, denom: 70, ref: 'Lisboa',
          parts: {quakes: 0, ipma: 0, sea: 0, gdacs: 0, env: 0, cost: null,
                  housing: null, unemployment: null, immigration: null,
                  external: null}}};
        DATA.local_risk = DATA.local_risks.Lisboa;
        await renderClimate();
    }""")
    texto = page.locator("#emergency").inner_text()
    assert "cobertura 70/100" in texto and "provisório" in texto, texto
    # Cidade livre pesquisada (ex. Loures) não é zona canónica: usa a
    # zona mais próxima do mesmo país, assinalada — nunca score 0.
    page.evaluate("""async () => {
        FCITY = 'Loures'; CITYCOORDS = [38.83, -9.17];
        DATA.local_risks = {Lisboa: {index: 15, denom: 100, ref: 'Lisboa',
          parts: {quakes: 0, ipma: 0, sea: 0, gdacs: 0, env: 1.0, cost: 0.9,
                  housing: 4.0, unemployment: 0.8, immigration: 3.0,
                  external: 4.9}}};
        DATA.local_risk = DATA.local_risks.Lisboa;
        await renderClimate();
    }""")
    texto = page.locator("#emergency").inner_text()
    assert page.locator("#emergency .big").inner_text() == "15", texto
    assert "zona canónica mais próxima: Lisboa" in texto, texto
    # Sem objeto canónico nenhum (snapshot antigo): —/SEM DADOS, não 0.
    page.evaluate("""async () => {
        DATA.local_risks = {}; DATA.local_risk = null;
        await renderClimate();
    }""")
    texto = page.locator("#emergency").inner_text()
    assert page.locator("#emergency .big").inner_text() == "—", texto
    assert "SEM DADOS" in texto and "cobertura 0/100" in texto, texto
    assert not errors, f"risco local: erros de consola/JS: {errors}"


def test_forecast_review_uses_nonoverlap_and_uncertainty(page_factory):
    page, errors = page_factory(VIEWPORTS["desktop"][0])
    page.click('button[data-tab="previsoes"]')
    page.evaluate("""() => renderForecastReview({
        forecast_calibration: {model_version: 2, cohorts: [{
          topic: 'sismo7', model_version: 2, formula_version: 4, horizon_days: 7,
          resolved: 30, brier: .2, sample: 'limited', verdict: 'abstain', indeterminate: 0,
          remaining_to_descriptive: {windows: 25, positives: 0, negatives: 5},
          shadow: {n: 5, distinct_n: 5, verdict: 'abstain', brier_delta: -0.01},
          non_overlapping: {resolved: 5, brier: .09, baseline: .25, bins: [
            {range: [.6,.8], n: 5, observed_rate_wilson95: [.43,.99]}
          ]}
        }]}
    })""")
    page.locator("#calibration-title").click()
    text = page.locator("#calibration-groups").inner_text()
    assert "5 / 30" in text
    assert "Brier 0.09 / 0.25" in text
    assert "abstém-se" in text and "faltam 25 janelas" in text
    # Shadow abstém-se: n com denominador visível, sem ΔBrier.
    assert "shadow n=5/5" in text and "shadow abstém-se" in text
    assert "ΔBrier" not in text
    assert "independência não demonstrada" in text
    assert not errors, errors


def test_forecast_shadow_delta_only_when_shadow_descriptive(page_factory):
    page, errors = page_factory(VIEWPORTS["desktop"][0])
    page.click('button[data-tab="previsoes"]')
    page.evaluate("""() => renderForecastReview({
        forecast_calibration: {model_version: 2, cohorts: [{
          topic: 'petroleo7', model_version: 2, formula_version: 5, horizon_days: 7,
          resolved: 30, indeterminate: 0, verdict: 'descriptive',
          shadow: {n: 30, distinct_n: 30, verdict: 'descriptive', brier_delta: -0.03,
            brier_delta_ci95_illustrative: [-0.0664, 0.0064]},
          non_overlapping: {resolved: 30, positives: 15, negatives: 15,
            brier: .29, baseline: .25, bins: []}
        }]}
    })""")
    page.locator("#calibration-title").click()
    text = page.locator("#calibration-groups").inner_text()
    assert "shadow n=30/30" in text
    assert "ΔBrier shadow" in text and "-0.03" in text
    assert "shadow abstém-se" not in text
    assert not errors, errors


@pytest.mark.parametrize("nome", list(VIEWPORTS))
def test_forecast_tab_denominators_and_next_resolutions(page_factory, nome):
    """Fase 38: denominadores, baseline vs modelo, abstain, proximas
    resolucoes e escalada legiveis sem overflow em qualquer ecra."""
    viewport, touch = VIEWPORTS[nome]
    page, errors = page_factory(viewport, touch=touch)
    page.click('button[data-tab="previsoes"]')
    page.wait_for_timeout(350)
    fscore = page.locator("#fscore").inner_text()
    assert "35/90" in fscore and "indeterminadas 18" in fscore
    assert "Brier legado misto modelo 0.3177 vs baseline 0.3014" in fscore
    assert "pior" in fscore and "precisão não provada" in fscore
    assert "24/24 abstêm-se" in fscore
    nxt = page.locator("#forecast-next").inner_text()
    assert "Próximas resoluções: 1 nas 24 h" in nxt
    assert "3 em 7 dias" in nxt and "3 activas futuras" in nxt
    assert "Activas futuras (3)" in page.locator("#forecast-active-title").inner_text()
    assert "Arquivo resolvidas/indeterminadas (0)" in page.locator("#forecast-archive-title").inner_text()
    forecasts = page.locator("#forecasts").inner_text()
    assert "(+5 pp)" in forecasts and "(-10 pp)" in forecasts
    assert "24/24 coortes abstêm-se" in page.locator(
        "#calibration-title").inner_text()
    esc = page.locator("#escalation-status").inner_text()
    assert "sem ligação 10" in esc and "cadeias 1" in esc
    assert "bloqueadas 1" in esc and "abstain (faltam 30 janelas)" in esc
    rating = page.locator("#source-rating-status").inner_text()
    assert "Registo 12" in rating and "observadas 2" in rating
    assert "com adjudicações suficientes 0/12" in rating
    assert "insuficiente 12" in rating
    rating_list = page.locator("#source-rating").inner_text()
    assert "BBC" in rating_list and "adjudicadas 0/20" in rating_list
    assert "RTP" in rating_list
    assert _overflow_x(page) <= 1
    assert not errors, errors


def _wait_for_offline_snapshot(page):
    for _ in range(50):
        state = page.evaluate("""async () => {
            const reg = await navigator.serviceWorker.getRegistration('/');
            const keys = await caches.keys();
            const data = await caches.open('mimir-data-v2');
            const api = await data.match('/api');
            const history = await data.match('/api/history');
            const forecasts = await data.match('/api/forecasts');
            let snapshot = null;
            if (api) snapshot = await api.clone().json();
            return {
                active: !!(reg && reg.active),
                keys,
                api: !!api, history: !!history, forecasts: !!forecasts,
                private: snapshot ? ['mil','ships','iss','satellites']
                    .filter(k => k in snapshot) : ['missing'],
                asOf: snapshot?.offline_snapshot?.as_of || null,
            };
        }""")
        if state["active"] and state["api"] and state["history"] and state["forecasts"]:
            return state
        page.wait_for_timeout(200)
    raise AssertionError(f"snapshot offline não ficou pronto: {state}")


@pytest.mark.parametrize("nome", ["mobile", "desktop"])
def test_pwa_online_offline_online_e_pesquisa_local(page_factory, nome):
    viewport, touch = VIEWPORTS[nome]
    page, errors = page_factory(viewport, touch=touch)
    state = _wait_for_offline_snapshot(page)
    assert state["private"] == []
    assert state["asOf"]
    assert "mimir-shell-v2" in state["keys"]
    assert "mimir-data-v2" in state["keys"]
    assert page.locator("#connection").get_attribute("data-state") == "online"

    page.context.set_offline(True)
    page.reload(wait_until="domcontentloaded")
    page.wait_for_function(
        "() => (document.getElementById('tindex').textContent.trim() === '54')")
    page.wait_for_function(
        "() => (document.getElementById('connection').dataset.state === 'offline')")
    assert "OFFLINE" in page.locator("#connection").inner_text()
    assert "snapshot" in page.locator("#sub").inner_text()

    page.click('button[data-tab="noticias"]')
    page.locator("#archive-search-label").click()
    page.fill("#archive-q", "governo habitacao")
    page.select_option("#archive-kind", "headline")
    page.click("#archive-search-button")
    page.wait_for_function(
        "() => (document.querySelector('#archive-results')"
        ".textContent.includes('habitação'))")
    assert "snapshot local offline" in page.locator(
        "#archive-search-status").inner_text()

    page.context.set_offline(False)
    page.wait_for_function(
        "() => (document.getElementById('connection').dataset.state === 'online')",
        timeout=15000)
    assert "ONLINE" in page.locator("#connection").inner_text()
    # Pedidos externos mockados podem falhar durante o período offline;
    # erros JS reais continuam a falhar o teste.
    js_errors = [e for e in errors if "Failed to load resource" not in e
                 and "net::ERR_" not in e]
    assert not js_errors, f"{nome}: erros JS offline/online: {js_errors}"


def test_pwa_invalida_cache_antiga(page_factory):
    page, errors = page_factory(VIEWPORTS["desktop"][0])
    _wait_for_offline_snapshot(page)
    keys = page.evaluate("""async () => {
        const old = await caches.open('mimir-offline-v1');
        await old.put('/api', new Response('{}'));
        const reg = await navigator.serviceWorker.getRegistration('/');
        await reg.unregister();
        await navigator.serviceWorker.register('/sw.js?phase9-invalidation-test=1');
        await navigator.serviceWorker.ready;
        for (let i = 0; i < 50; i++) {
            const names = await caches.keys();
            if (!names.includes('mimir-offline-v1')) return names;
            await new Promise(resolve => setTimeout(resolve, 100));
        }
        return caches.keys();
    }""")
    assert "mimir-offline-v1" not in keys
    assert "mimir-shell-v2" in keys and "mimir-data-v2" in keys
    assert not errors, errors


def test_pwa_503_serve_snapshot_marcado(page_factory, ui_server):
    page, errors = page_factory(VIEWPORTS["desktop"][0])
    _wait_for_offline_snapshot(page)
    # 503 do servidor com snapshot: serve cache explicitamente marcada.
    page.context.route(
        ui_server + "/api",
        lambda route: route.fulfill(
            status=503, content_type="application/json",
            body='{"error":"temporarily unavailable"}'))
    result = page.evaluate("""async () => {
        const response = await fetch('/api');
        const data = await response.json();
        return {status: response.status, offline: !!data.offline,
                header: response.headers.get('X-Mimir-Offline'),
                index: data.tension?.index};
    }""")
    assert result["status"] == 200
    assert result["index"] == 54
    assert result["offline"] is True
    assert result["header"] == "1"
    js_errors = [e for e in errors if "Failed to load resource" not in e]
    assert not js_errors, js_errors


@pytest.mark.parametrize("nome", list(VIEWPORTS))
def test_mercados_range_temporal_e_projecao_opcional(page_factory, nome):
    viewport, touch = VIEWPORTS[nome]
    page, errors = page_factory(viewport, touch=touch)
    page.click('button[data-tab="mercados"]')
    page.wait_for_timeout(350)

    # Fixture: 60 fechos reais diários. 1A mostra todos; 1M filtra por
    # timestamp (32 pontos inclusive), sem inventar nem pedir novos dados.
    # Fase 44: selector cobre os 10 activos live/backfill.
    options = page.locator("#essasset option").all_inner_texts()
    assert len(options) == 10, options
    assert {"Ouro", "EUR/USD", "Bitcoin"} <= set(options)
    assert page.locator('[data-ess-range="366"]').get_attribute(
        "aria-pressed") == "true"
    assert "60 fechos reais" in page.locator("#esschartinfo").inner_text()
    page.click('[data-ess-range="31"]')
    assert page.locator('[data-ess-range="31"]').get_attribute(
        "aria-pressed") == "true"
    info_1m = page.locator("#esschartinfo").inner_text()
    assert "1M" in info_1m and "32 fechos reais" in info_1m, info_1m
    assert "120 dias" in info_1m

    # Projecção é opcional e desaparece da legenda/info quando desligada.
    page.uncheck("#essprojection")
    info_sem = page.locator("#esschartinfo").inner_text()
    assert "32 fechos reais" in info_sem and "120 dias" not in info_sem
    assert "120" not in page.locator("#esschartlegend").inner_text()
    page.check("#essprojection")
    assert "120 dias" in page.locator("#esschartinfo").inner_text()

    page.click('[data-ess-range="93"]')
    assert "60 fechos reais" in page.locator("#esschartinfo").inner_text()
    assert _canvas_painted(page, "#esschart") > 100
    assert _overflow_x(page) <= 1, f"{nome}/mercados: overflow horizontal"
    controls = page.evaluate("""() => {
        const card = document.querySelector('#esschart').closest('.card');
        const cr = card.getBoundingClientRect();
        return [...card.querySelectorAll('.ess-controls button, .ess-controls select, .ess-controls input')]
            .map(el => { const r = el.getBoundingClientRect();
                         return {left: r.left, right: r.right, width: r.width,
                                 cardLeft: cr.left, cardRight: cr.right}; });
    }""")
    assert controls and all(
        c["width"] > 0 and c["left"] >= c["cardLeft"] - 1
        and c["right"] <= c["cardRight"] + 1 for c in controls), controls
    assert not errors, f"{nome}: erros de consola/JS: {errors}"


@pytest.mark.parametrize("nome", list(VIEWPORTS))
def test_eventos_mapa_perfis_chokepoints(page_factory, nome):
    viewport, touch = VIEWPORTS[nome]
    page, errors = page_factory(viewport, touch=touch)
    page.click('button[data-tab="eventos"]')
    page.wait_for_timeout(350)
    assert page.locator("#panel-eventos").is_visible()
    assert _canvas_painted(page, "#event-map") > 200
    status = page.locator("#event-map-status").inner_text()
    assert "sem localização" in status and "corroborados" in status
    eventos = page.locator("#event-list").inner_text()
    assert "Cuba" in eventos and "clusters independentes" in eventos
    perfis = page.locator("#country-profiles").inner_text()
    assert "Cuba" in perfis and "exposição PT insufficient" in perfis
    chokepoints = page.locator("#chokepoints").inner_text()
    assert "Estreito de Gibraltar" in chokepoints
    assert "sem baseline" in chokepoints
    page.select_option("#event-status", "corroborated")
    page.wait_for_timeout(150)
    assert "Cuba" in page.locator("#event-list").inner_text()
    assert _overflow_x(page) <= 1, f"{nome}/eventos: overflow horizontal"
    assert not errors, f"{nome}: erros de consola/JS: {errors}"

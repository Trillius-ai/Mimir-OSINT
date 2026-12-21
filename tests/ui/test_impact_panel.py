import pytest


@pytest.mark.ui
@pytest.mark.parametrize("width", [360, 1280])
def test_impact_panel(page_factory, width):
    page, _ = page_factory({"width": width, "height": 850})
    page.evaluate("""() => {
        document.querySelector('#impact-panel').open = true;
        renderImpact({as_of:new Date().toISOString(),hours:24,dossiers:20,with_candidates:3,
          disagreements:1,unassessed:20,hypotheses:2,sectors:{food:1},
          coverage:[30,60,360,1440].map(minutes=>({minutes,observed:2,pending:8,missing:10}))});
    }""")
    box = page.locator("#impact-body")
    assert box.locator(".impact-row").count() == 4
    assert "2 / 8 / 10" in box.text_content()
    assert box.evaluate("e => e.scrollWidth <= e.clientWidth + 1")
    page.evaluate("renderImpact(null)")
    assert box.locator(".impact-row").count() == 0

import pytest


@pytest.mark.ui
@pytest.mark.parametrize("width", [360, 1280])
def test_maturity_panel(page_factory, width):
    page, _ = page_factory({"width": width, "height": 850})
    page.evaluate("""() => {
        document.querySelector('#maturity-panel').open = true;
        renderMaturity({as_of:new Date().toISOString(),days:120,groups:12,
          levels:{insufficient:6,evaluating:3,preliminary:2,historically_consistent:1}});
    }""")
    box = page.locator("#maturity-body")
    assert box.locator(".m-count").all_text_contents() == ["6", "3", "2", "1"]
    assert box.evaluate("e => e.scrollWidth <= e.clientWidth + 1")
    page.evaluate("""renderMaturity({as_of:new Date(0).toISOString(),days:30,groups:0,
          levels:{insufficient:0,evaluating:0,preliminary:0,historically_consistent:0}})""")
    assert any(word in page.locator("#maturity-label").text_content() for word in ("stale", "desatualizado"))
    page.evaluate("renderMaturity(null)")
    assert box.locator(".m-level").count() == 0

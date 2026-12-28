import json
from urllib.parse import quote

import pytest

pytestmark = pytest.mark.ui


def test_notification_click_opens_escaped_detail_and_history(page_factory):
    page, errors = page_factory({"width": 390, "height": 844}, touch=True)
    root = page.url.split("#", 1)[0]
    payload = '<img src=x onerror="window.__alert_xss=1">Sismo M5.4'
    query = "&".join([
        "title=" + quote("Alerta OSINT"),
        "message=" + quote("• " + payload + "\n• VIX em 36"),
        "ts=" + quote("2026-12-28T22:49:19+00:00"),
    ])
    page.goto(root + "#alerta?" + query)

    inbox = page.locator("#alert-inbox")
    inbox.wait_for(state="visible")
    assert page.locator("#alert-title").inner_text() == "Alerta OSINT"
    assert payload in page.locator("#alert-message").inner_text()
    assert page.locator("#alert-inbox img").count() == 0
    assert page.evaluate("window.__alert_xss || 0") == 0
    assert "2026" in page.locator("#alert-time").inner_text()

    history = json.loads(page.evaluate(
        "localStorage.getItem('mimir-alert-history')"))
    assert len(history) == 1
    assert history[0]["message"].startswith("• <img")

    # Reabrir a homepage não perde o alerta: fica botão com contador.
    page.goto(root)
    page.wait_for_function(
        "() => document.getElementById('tindex').textContent.trim() === '54'")
    assert page.locator("#alert-open").is_visible()
    assert "1" in page.locator("#alert-open").inner_text()
    page.click("#alert-open")
    assert inbox.is_visible()
    assert payload in page.locator("#alert-message").inner_text()

    page.click("#alert-close")
    assert not inbox.is_visible()
    assert not errors, f"erros de consola/JS: {errors}"


def test_alert_hash_limits_and_invalid_timestamp(page_factory):
    page, errors = page_factory({"width": 390, "height": 844}, touch=True)
    result = page.evaluate("""() => {
      const long = parseAlertHash('#alerta?title=' + 't'.repeat(300)
        + '&message=' + 'm'.repeat(3000) + '&ts=not-a-date');
      const huge = parseAlertHash('#alerta?message=' + 'x'.repeat(9000));
      return {title: long.title.length, message: long.message.length,
              ts: long.ts, huge};
    }""")
    assert result == {"title": 160, "message": 2000, "ts": "", "huge": None}
    assert not errors, f"erros de consola/JS: {errors}"

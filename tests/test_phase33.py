from pathlib import Path

HTML = (Path(__file__).parents[1] / "osint_mundo/templates/index.html").read_text()


def test_alert_detail_hash_contract_is_bounded_and_text_only():
    assert "raw.startsWith('#alerta?')" in HTML
    assert "hash:8192,title:160,message:2000,timestamp:64,history:20" in HTML
    assert "new URLSearchParams(raw.slice('#alerta?'.length))" in HTML
    assert "document.getElementById('alert-title').textContent" in HTML
    assert "document.getElementById('alert-message').textContent" in HTML
    alert_js = HTML.split("function renderAlertInbox()", 1)[1].split(
        "function initAlertInbox()", 1)[0]
    assert "innerHTML" not in alert_js
    assert "replaceChildren" in alert_js


def test_alert_history_is_local_bounded_and_reopenable():
    assert "const ALERT_HISTORY_KEY='mimir-alert-history'" in HTML
    assert "rows.slice(0,ALERT_LIMITS.history)" in HTML
    assert 'id="alert-open"' in HTML
    assert "window.addEventListener('hashchange',initAlertInbox)" in HTML
    assert "history.replaceState" in HTML

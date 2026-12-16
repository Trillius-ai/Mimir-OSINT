"""Acesso HTTP às fontes públicas."""
import json
import urllib.request

from .config import USER_AGENT


def fetch(url, timeout=25):
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read().decode("utf-8", "replace")


def fetch_json(url, timeout=25):
    return json.loads(fetch(url, timeout))

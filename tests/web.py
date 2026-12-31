"""Helpers for web tests."""
import re


def csrf_of(html: str) -> str:
    m = re.search(r'name="csrf" value="([^"]+)"', html)
    assert m, "page has no CSRF token"
    return m.group(1)


def post(client, url: str, data: dict | None = None, page_url: str = "/"):
    """POST like the browser: with the CSRF token from a page the owner has open."""
    token = csrf_of(client.get(page_url).text)
    return client.post(url, data={"csrf": token, **(data or {})})

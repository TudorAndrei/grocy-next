"""Short-lived download links."""

import base64
import time

import pytest

from grocy.core import download_links
from grocy.core.config import get_settings

PATH = "/api/v2/products/1/grocycode?download=true"


def issue(client, headers, path=PATH):
    return client.post("/api/v2/download-links", headers=headers, json={"path": path})


def test_link_serves_exact_path_without_header(client, api_headers):
    response = issue(client, api_headers)
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["url"].startswith(PATH + "&download_token=")
    assert "dev-key" not in body["url"]
    assert body["expires_at"] <= time.time() + 61
    served = client.get(body["url"])
    assert served.status_code == 200, served.text


def test_expired_token_is_rejected(client, api_headers, monkeypatch):
    url = issue(client, api_headers).json()["url"]
    real = time.time()
    monkeypatch.setattr(download_links.time, "time", lambda: real + 61)
    assert client.get(url).status_code == 401


def test_changed_path_or_query_is_rejected(client, api_headers):
    token = issue(client, api_headers).json()["url"].rsplit("=", 1)[1]
    other = f"/api/v2/products/2/grocycode?download=true&download_token={token}"
    assert client.get(other).status_code == 401
    assert client.get(f"/api/v2/products/1/grocycode?download_token={token}").status_code == 401
    extra = f"{PATH}&best_fit_width=10&download_token={token}"
    assert client.get(extra).status_code == 401


def test_tampered_token_is_rejected(client, api_headers):
    url = issue(client, api_headers).json()["url"]
    assert client.get(url[:-1] + ("0" if url[-1] != "0" else "1")).status_code == 401


def test_token_does_not_authorize_other_methods(client, api_headers):
    name = base64.b64encode(b"manual.txt").decode()
    file_url = issue(client, api_headers, f"/api/files/userfiles/{name}").json()["url"]
    assert client.put(file_url, content=b"Overwrite").status_code == 401
    assert client.delete(file_url).status_code == 401
    url = issue(client, api_headers).json()["url"]
    query = url.split("?", 1)[1]
    assert client.post(f"/api/v2/download-links?{query}", json={"path": PATH}).status_code == 401


@pytest.mark.parametrize(
    "path",
    [
        "/api/stock",
        "/api/objects/api_keys",
        "/api/v2/products/1",
        "/api/v2/products/1/grocycode?x=1",
        "/api/files/userfiles/../x",
        "/api/files/userfiles/a/b",
        "/api/calendar/ical?secret=x",
        "https://example.com/api/calendar/ical",
    ],
)
def test_path_outside_allowlist_is_rejected(client, api_headers, path):
    assert issue(client, api_headers, path).status_code == 400


def test_signed_path_outside_allowlist_is_rejected(client):
    token, _ = download_links.issue(1, "/api/stock")
    assert client.get(f"/api/stock?download_token={token}").status_code == 401


def test_file_and_calendar_links(client, api_headers, tmp_path, monkeypatch):
    monkeypatch.setattr(get_settings(), "files_root", tmp_path / "files")
    name = base64.b64encode(b"manual.txt").decode()
    path = f"/api/files/userfiles/{name}"
    put = client.put(path, headers=api_headers, content=b"Manual")
    assert put.status_code == 204, put.text
    url = issue(client, api_headers, path).json()["url"]
    assert client.get(url).content == b"Manual"
    ical = issue(client, api_headers, "/api/calendar/ical").json()["url"]
    assert client.get(ical).status_code == 200


def test_unknown_signer_is_rejected(client):
    token, _ = download_links.issue(99999, PATH)
    assert client.get(f"{PATH}&download_token={token}").status_code == 401


def test_user_without_permission_cannot_get_a_link(client, user_headers, monkeypatch):
    headers = user_headers([])

    def deny(request, user_id=None):
        return "STOCK"

    monkeypatch.setattr("grocy.api.v2.download_links.request_permission", deny)
    assert issue(client, headers).status_code in {401, 403}


def test_header_auth_is_unaffected(client, api_headers):
    assert client.get(PATH, headers=api_headers).status_code == 200
    assert client.get(PATH).status_code == 401
    assert client.get(f"{PATH}&download_token=junk", headers=api_headers).status_code == 200

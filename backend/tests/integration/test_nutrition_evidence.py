import io
from collections.abc import Generator
from contextlib import contextmanager
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from PIL import Image
from sqlalchemy import event, text
from sqlalchemy.orm import Session

STOCK, MASTER_DATA_EDIT = 7, 30


@pytest.fixture(autouse=True)
def _files_root(client: TestClient, configure, tmp_path: Path) -> Path:
    root = tmp_path / "files"
    configure(files_root=root)
    return root


def _png() -> bytes:
    buffer = io.BytesIO()
    Image.new("RGB", (4, 4), "white").save(buffer, "PNG")
    return buffer.getvalue()


def _record(client: TestClient, headers: dict[str, str], product_id: int = 1) -> None:
    response = client.put(
        f"/api/v2/products/{product_id}/nutrition",
        headers=headers,
        json={
            "basis": {"quantity": "100", "unit": "g"},
            "nutrients": {"energy_kcal": "97"},
            "source": {"type": "manual"},
        },
    )
    assert response.status_code == 200, response.text


def _upload(client: TestClient, headers: dict[str, str], content: bytes = b"", **form: str):
    return client.post(
        "/api/v2/products/1/nutrition/evidence",
        headers=headers,
        files={"file": ("label.png", content or _png(), "image/png")},
        data=form,
    )


def test_upload_serve_list_and_delete_label_photo(
    client: TestClient, api_headers: dict[str, str], _files_root: Path
) -> None:
    _record(client, api_headers)
    uploaded = _upload(client, api_headers, source_type="packaging_label", notes="front of pack")
    assert uploaded.status_code == 201, uploaded.text
    evidence = uploaded.json()
    assert evidence["revision"] == 1
    assert evidence["current_revision"] is True
    assert evidence["notes"] == "front of pack"
    assert evidence["photo_path"].startswith("nutrition/")
    assert evidence["file_url"] == f"/api/v2/products/1/nutrition/evidence/{evidence['id']}/file"
    stored = _files_root / evidence["photo_path"]
    assert stored.is_file()

    served = client.get(evidence["file_url"], headers=api_headers)
    assert served.status_code == 200
    assert served.content == _png()
    assert served.headers["content-type"] == "image/png"
    assert served.headers["x-content-type-options"] == "nosniff"

    listed = client.get("/api/v2/products/1/nutrition/evidence", headers=api_headers).json()
    assert evidence["id"] in [row["id"] for row in listed]
    fetched = client.get(
        f"/api/v2/products/1/nutrition/evidence/{evidence['id']}", headers=api_headers
    )
    assert fetched.json() == evidence

    deleted = client.delete(
        f"/api/v2/products/1/nutrition/evidence/{evidence['id']}", headers=api_headers
    )
    assert deleted.status_code == 204
    assert not stored.exists()
    gone = client.get(evidence["file_url"], headers=api_headers)
    assert gone.status_code == 404


@contextmanager
def _evidence_commits_fail() -> Generator[None]:
    """Fail each commit that would change the number of evidence rows."""
    count = text("SELECT COUNT(*) FROM nutrition_evidence")
    counts: dict[Session, int] = {}

    def started(session: Session, _transaction, connection) -> None:
        counts.setdefault(session, connection.execute(count).scalar_one())

    def committing(session: Session) -> None:
        if session.execute(count).scalar_one() != counts.pop(session, None):
            raise RuntimeError("commit failed")

    event.listen(Session, "after_begin", started)
    event.listen(Session, "before_commit", committing)
    try:
        yield
    finally:
        event.remove(Session, "before_commit", committing)
        event.remove(Session, "after_begin", started)


def test_upload_whose_commit_fails_leaves_no_file(
    client: TestClient, api_headers: dict[str, str], _files_root: Path
) -> None:
    _record(client, api_headers)
    listed = client.get("/api/v2/products/1/nutrition/evidence", headers=api_headers).json()
    with _evidence_commits_fail(), pytest.raises(RuntimeError, match="commit failed"):
        _upload(client, api_headers)
    assert list((_files_root / "nutrition").iterdir()) == []
    assert client.get("/api/v2/products/1/nutrition/evidence", headers=api_headers).json() == listed


def test_delete_whose_commit_fails_keeps_the_file(
    client: TestClient, api_headers: dict[str, str], _files_root: Path
) -> None:
    _record(client, api_headers)
    evidence = _upload(client, api_headers).json()
    path = f"/api/v2/products/1/nutrition/evidence/{evidence['id']}"
    with _evidence_commits_fail(), pytest.raises(RuntimeError, match="commit failed"):
        client.delete(path, headers=api_headers)
    assert (_files_root / evidence["photo_path"]).is_file()
    assert client.get(path + "/file", headers=api_headers).status_code == 200


def test_product_delete_removes_its_evidence_files(
    client: TestClient, api_headers: dict[str, str], _files_root: Path
) -> None:
    created = client.post(
        "/api/objects/products",
        headers=api_headers,
        json={"name": "Labelled", "location_id": 1, "qu_id_stock": 1, "qu_id_purchase": 1},
    )
    product = int(created.json()["created_object_id"])
    _record(client, api_headers, product)
    uploaded = client.post(
        f"/api/v2/products/{product}/nutrition/evidence",
        headers=api_headers,
        files={"file": ("label.png", _png(), "image/png")},
    )
    stored = _files_root / uploaded.json()["photo_path"]
    assert stored.is_file()
    deleted = client.delete(f"/api/objects/products/{product}", headers=api_headers)
    assert deleted.status_code == 204, deleted.text
    assert not stored.exists()


def test_reference_shares_a_file_until_the_last_evidence_is_deleted(
    client: TestClient, api_headers: dict[str, str], _files_root: Path
) -> None:
    _record(client, api_headers)
    first = _upload(client, api_headers).json()
    second = client.post(
        "/api/v2/products/1/nutrition/evidence/reference",
        headers=api_headers,
        json={"photo_path": first["photo_path"], "notes": "same photo"},
    )
    assert second.status_code == 201, second.text
    assert second.json()["file_url"] is not None
    web = client.post(
        "/api/v2/products/1/nutrition/evidence/reference",
        headers=api_headers,
        json={"external_url": "https://example.com/label", "source_type": "external_database"},
    )
    assert web.status_code == 201
    assert web.json()["file_url"] is None
    assert client.get(web.json()["file_url"] or "/x", headers=api_headers).status_code == 404

    stored = _files_root / first["photo_path"]
    client.delete(f"/api/v2/products/1/nutrition/evidence/{first['id']}", headers=api_headers)
    assert stored.is_file()
    client.delete(
        f"/api/v2/products/1/nutrition/evidence/{second.json()['id']}", headers=api_headers
    )
    assert not stored.exists()


@pytest.mark.parametrize(
    "body",
    [
        {"photo_path": "nutrition/missing.png"},
        {"photo_path": "nutrition/../../etc/passwd"},
        {"photo_path": "productpictures/other.png"},
        {"external_url": "file:///etc/passwd"},
        {},
    ],
)
def test_reference_rejects_unsafe_or_missing_targets(
    client: TestClient, api_headers: dict[str, str], body: dict
) -> None:
    _record(client, api_headers)
    response = client.post(
        "/api/v2/products/1/nutrition/evidence/reference", headers=api_headers, json=body
    )
    assert response.status_code == 422, response.text


def test_upload_rejects_non_images_and_products_without_nutrition(
    client: TestClient, api_headers: dict[str, str], _files_root: Path
) -> None:
    assert _upload(client, api_headers).status_code == 404
    _record(client, api_headers)
    assert _upload(client, api_headers, content=b"not an image").status_code == 422
    assert _upload(client, api_headers, source_type="bogus").status_code == 422
    assert not (_files_root / "nutrition").exists()


def test_evidence_belongs_to_its_product(client: TestClient, api_headers: dict[str, str]) -> None:
    _record(client, api_headers, 1)
    _record(client, api_headers, 2)
    evidence = _upload(client, api_headers).json()
    path = f"/api/v2/products/2/nutrition/evidence/{evidence['id']}"
    assert client.get(path, headers=api_headers).status_code == 404
    assert client.get(path + "/file", headers=api_headers).status_code == 404
    assert client.delete(path, headers=api_headers).status_code == 404
    assert (
        client.get("/api/v2/products/999/nutrition/evidence", headers=api_headers).status_code
        == 404
    )


def test_evidence_routes_follow_nutrition_permissions(
    client: TestClient, api_headers: dict[str, str], user_headers
) -> None:
    _record(client, api_headers)
    evidence = _upload(client, api_headers).json()
    reader = user_headers([STOCK])
    base = "/api/v2/products/1/nutrition/evidence"
    assert client.get(base, headers=reader).status_code == 200
    assert client.get(f"{base}/{evidence['id']}/file", headers=reader).status_code == 200
    assert _upload(client, reader).status_code == 403
    reference = client.post(base + "/reference", headers=reader, json={"notes": "x"})
    assert reference.status_code == 403
    assert client.delete(f"{base}/{evidence['id']}", headers=reader).status_code == 403
    assert client.get(base).status_code == 401
    mcp = client.post(
        "/api/v2/mcp/call",
        headers=reader,
        json={
            "tool": "nutrition_attach_evidence",
            "arguments": {
                "product_id": 1,
                "source_type": "manual",
                "external_url": "https://x.test",
            },
        },
    )
    assert mcp.status_code == 403
    editor = user_headers([MASTER_DATA_EDIT])
    assert _upload(client, editor).status_code == 201


def test_mcp_and_http_evidence_share_one_ledger(
    client: TestClient, api_headers: dict[str, str]
) -> None:
    _record(client, api_headers)
    attached = client.post(
        "/api/v2/mcp/call",
        headers=api_headers,
        json={
            "tool": "nutrition_attach_evidence",
            "arguments": {
                "product_id": 1,
                "source_type": "packaging_label",
                "external_url": "https://example.com/pack",
            },
        },
    )
    assert attached.status_code == 200, attached.text
    assert attached.json()["attached"] is True
    listed = client.get("/api/v2/products/1/nutrition/evidence", headers=api_headers).json()
    assert attached.json()["evidence_id"] in [row["id"] for row in listed]
    no_record = client.post(
        "/api/v2/mcp/call",
        headers=api_headers,
        json={
            "tool": "nutrition_attach_evidence",
            "arguments": {
                "product_id": 2,
                "source_type": "manual",
                "external_url": "https://example.com/pack",
            },
        },
    )
    assert no_record.status_code == 404, no_record.text


@pytest.mark.parametrize(
    "reference",
    [
        {"external_url": "javascript:alert(1)"},
        {"photo_path": "nutrition/../../etc/passwd"},
        {"photo_path": "nutrition/missing.png"},
        {},
    ],
)
def test_mcp_evidence_checks_the_reference_like_http(
    client: TestClient, api_headers: dict[str, str], reference: dict[str, str]
) -> None:
    _record(client, api_headers)
    listed = client.get("/api/v2/products/1/nutrition/evidence", headers=api_headers).json()
    refused = client.post(
        "/api/v2/mcp/call",
        headers=api_headers,
        json={
            "tool": "nutrition_attach_evidence",
            "arguments": {"product_id": 1, "source_type": "packaging_label", **reference},
        },
    )
    assert refused.status_code == 422, refused.text
    assert client.get("/api/v2/products/1/nutrition/evidence", headers=api_headers).json() == listed


def test_proposal_evidence_lists_the_proposed_source(
    client: TestClient, api_headers: dict[str, str]
) -> None:
    with_photo = client.post(
        "/api/v2/nutrition/proposals",
        headers=api_headers,
        json={
            "product_id": 1,
            "basis": {"quantity": "100", "unit": "g"},
            "nutrients": {"energy_kcal": "10"},
            "source": {"type": "packaging_label", "photo_path": "nutrition/label.png"},
        },
    ).json()
    without = client.post(
        "/api/v2/nutrition/proposals",
        headers=api_headers,
        json={
            "product_id": 1,
            "basis": {"quantity": "100", "unit": "g"},
            "nutrients": {"energy_kcal": "10"},
        },
    ).json()
    listed = client.get(
        f"/api/v2/nutrition/proposals/{with_photo['id']}/evidence", headers=api_headers
    )
    assert [row["photo_path"] for row in listed.json()] == ["nutrition/label.png"]
    empty = client.get(f"/api/v2/nutrition/proposals/{without['id']}/evidence", headers=api_headers)
    assert empty.json() == []
    assert (
        client.get("/api/v2/nutrition/proposals/999/evidence", headers=api_headers).status_code
        == 404
    )

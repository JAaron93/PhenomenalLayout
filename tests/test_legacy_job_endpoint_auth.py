"""Access-control regression tests for legacy job status/download endpoints.

``GET /api/v1/status/{job_id}`` and ``GET /api/v1/download/{job_id}`` expose
per-user job metadata and translated output files. They must enforce the same
authentication and resource-ownership contract as ``/book/status`` and
``/book/download`` (CWE-862 / CWE-639).
"""

from __future__ import annotations

import uuid
from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from api.auth import UserRole, create_jwt_token
from tests.conftest import build_test_pdf


@pytest.fixture
def seeded_job(tmp_path: Path) -> Iterator[tuple[str, Path]]:
    """Seed one completed legacy job owned by ``bob`` and clean it up after."""
    import api.routes as routes_module

    output_path = tmp_path / "translated.pdf"
    output_path.write_bytes(build_test_pdf(["Translated page"]))
    job_id = f"legacy-{uuid.uuid4().hex[:12]}"
    routes_module.translation_jobs[job_id] = {
        "status": "completed",
        "progress": 100,
        "file_path": "uploads/source.pdf",
        "source_language": "de",
        "target_language": "en",
        "user_id": "bob",
        "output_file": str(output_path),
        "error": None,
        "processing_type": "advanced",
        "format_preservation": True,
    }
    try:
        yield job_id, output_path
    finally:
        routes_module.translation_jobs.remove_job(job_id)


@pytest.mark.parametrize("endpoint", ["status", "download"])
def test_legacy_job_endpoint_requires_authentication(
    test_client: TestClient, seeded_job: tuple[str, Path], endpoint: str
) -> None:
    """Unauthenticated callers cannot read job status or translated output."""
    job_id, _ = seeded_job
    response = test_client.get(f"/api/v1/{endpoint}/{job_id}")
    assert response.status_code == 401


@pytest.mark.parametrize("endpoint", ["status", "download"])
def test_legacy_job_endpoint_rejects_cross_user_access(
    test_client: TestClient, seeded_job: tuple[str, Path], endpoint: str
) -> None:
    """A read-only JWT holder cannot inspect or download another user's job."""
    job_id, _ = seeded_job
    alice_token = create_jwt_token("alice", role=UserRole.READ_ONLY)
    response = test_client.get(
        f"/api/v1/{endpoint}/{job_id}",
        headers={"Authorization": f"Bearer {alice_token}"},
    )
    assert response.status_code == 403


@pytest.mark.parametrize("endpoint", ["status", "download"])
def test_legacy_job_endpoint_allows_owner_and_admin(
    test_client: TestClient, seeded_job: tuple[str, Path], endpoint: str
) -> None:
    """Both the owning user and an admin may access the same job."""
    job_id, output_path = seeded_job
    bob_token = create_jwt_token("bob", role=UserRole.READ_ONLY)

    owner_response = test_client.get(
        f"/api/v1/{endpoint}/{job_id}",
        headers={"Authorization": f"Bearer {bob_token}"},
    )
    assert owner_response.status_code == 200
    if endpoint == "download":
        assert owner_response.content == output_path.read_bytes()

    admin_response = test_client.get(
        f"/api/v1/{endpoint}/{job_id}",
        headers={"X-API-Key": "test-admin-key"},
    )
    assert admin_response.status_code == 200

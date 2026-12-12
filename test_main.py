import io
import os
from urllib.parse import urlparse

import pytest
from fastapi.staticfiles import StaticFiles
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

import main
from auth import verify_token
from database import Base

# Isolated in-memory SQLite database for tests
SQLALCHEMY_TEST_DATABASE_URL = "sqlite://"
engine = create_engine(
    SQLALCHEMY_TEST_DATABASE_URL,
    connect_args={"check_same_thread": False},
    poolclass=StaticPool,
)
TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


def override_get_db():
    db = TestingSessionLocal()
    try:
        yield db
    finally:
        db.close()


def override_verify_token():
    return {"user": "admin"}


@pytest.fixture(autouse=True)
def setup_test_environment(tmp_path, monkeypatch):
    # Create fresh tables before each test
    Base.metadata.create_all(bind=engine)

    # Point UPLOAD_DIR and the /files StaticFiles mount to pytest's temp folder
    test_upload_dir = str(tmp_path)
    monkeypatch.setattr(main, "UPLOAD_DIR", test_upload_dir)
    for route in main.app.routes:
        if getattr(route, "name", None) == "files" and isinstance(
            route.app, StaticFiles
        ):
            route.app.directory = test_upload_dir
            route.app.all_directories = [test_upload_dir]

    main.app.dependency_overrides[main.get_db] = override_get_db
    main.app.dependency_overrides[verify_token] = override_verify_token

    yield

    main.app.dependency_overrides.clear()
    Base.metadata.drop_all(bind=engine)


@pytest.fixture
def client():
    return TestClient(main.app)


def make_dummy_image(
    filename: str = "sample.jpg", content: bytes = b"fake-image-bytes"
):
    return (filename, io.BytesIO(content), "image/jpeg")


def filename_from_url(image_url: str) -> str:
    return os.path.basename(urlparse(image_url).path)


# --- Authentication Tests ---


@pytest.mark.parametrize(
    "method,url",
    [
        ("post", "/blogs"),
        ("put", "/blogs/1"),
        ("patch", "/blogs/1"),
        ("delete", "/blogs/1"),
    ],
)
def test_protected_routes_reject_missing_token(client, method, url):
    main.app.dependency_overrides.pop(verify_token, None)
    response = getattr(client, method)(url)
    assert response.status_code in (401, 403)


def test_login_and_access_protected_route_with_real_token(client):
    main.app.dependency_overrides.pop(verify_token, None)

    # 1. Obtain a real token from /login
    login_res = client.post("/login")
    assert login_res.status_code == 200
    token = login_res.json()["access_token"]

    # 2. Reject an invalid token
    bad_res = client.post(
        "/blogs",
        headers={"Authorization": "Bearer invalid.token.value"},
        data={"title": "Test", "content": "Body"},
    )
    assert bad_res.status_code in (401, 403)

    # 3. Succeed with the real Bearer token
    ok_res = client.post(
        "/blogs",
        headers={"Authorization": f"Bearer {token}"},
        data={"title": "Authenticated Post", "content": "Verified with real JWT"},
    )
    assert ok_res.status_code == 200
    assert ok_res.json()["title"] == "Authenticated Post"


# --- POST Tests ---


def test_create_blog_with_image(client, tmp_path):
    response = client.post(
        "/blogs",
        data={"title": "FastAPI Testing", "content": "Testing file uploads"},
        files={"image": make_dummy_image("banner.jpg", b"hello-image")},
    )
    assert response.status_code == 200
    body = response.json()
    assert body["title"] == "FastAPI Testing"
    assert body["content"] == "Testing file uploads"
    assert body["image"] is not None

    # Verify prefixed file exists on disk and is served via /files
    saved_filename = filename_from_url(body["image"])
    assert saved_filename.endswith("_banner.jpg")
    assert (tmp_path / saved_filename).is_file()

    static_res = client.get(f"/files/{saved_filename}")
    assert static_res.status_code == 200
    assert static_res.content == b"hello-image"


def test_create_blog_without_image(client):
    response = client.post(
        "/blogs",
        data={"title": "Text Only Post", "content": "No cover image"},
    )
    assert response.status_code == 200
    body = response.json()
    assert body["title"] == "Text Only Post"
    assert body["image"] is None


def test_create_blog_missing_fields_returns_422(client):
    response = client.post("/blogs", data={"title": "Only Title"})
    assert response.status_code == 422


# --- GET Tests ---


def test_get_blogs_pagination_and_search(client):
    client.post("/blogs", data={"title": "Python Basics", "content": "Content 1"})
    client.post("/blogs", data={"title": "FastAPI Guide", "content": "Content 2"})
    client.post("/blogs", data={"title": "Python Advanced", "content": "Content 3"})

    # Test pagination
    res_page = client.get("/blogs?page=1&limit=2")
    assert res_page.status_code == 200
    page_data = res_page.json()
    assert page_data["total"] == 3
    assert len(page_data["data"]) == 2

    # Test search filter
    res_search = client.get("/blogs?search=python")
    assert res_search.status_code == 200
    search_data = res_search.json()
    assert search_data["total"] == 2


def test_get_single_blog_and_404(client):
    created = client.post(
        "/blogs", data={"title": "Single Post", "content": "Details"}
    ).json()

    res_ok = client.get(f"/blogs/{created['id']}")
    assert res_ok.status_code == 200
    assert res_ok.json()["title"] == "Single Post"

    res_missing = client.get("/blogs/9999")
    assert res_missing.status_code == 404


# --- PUT Tests ---


def test_put_blog_replaces_image_and_deletes_old_file(client, tmp_path):
    created = client.post(
        "/blogs",
        data={"title": "Original", "content": "Body 1"},
        files={"image": make_dummy_image("old.jpg")},
    ).json()
    old_filename = filename_from_url(created["image"])
    assert (tmp_path / old_filename).is_file()

    updated = client.put(
        f"/blogs/{created['id']}",
        data={"title": "Replaced", "content": "Body 2"},
        files={"image": make_dummy_image("new.jpg")},
    )
    assert updated.status_code == 200
    updated_body = updated.json()
    new_filename = filename_from_url(updated_body["image"])

    assert updated_body["title"] == "Replaced"
    assert not (tmp_path / old_filename).exists()
    assert (tmp_path / new_filename).is_file()


def test_put_blog_without_image_clears_existing_file(client, tmp_path):
    created = client.post(
        "/blogs",
        data={"title": "With Image", "content": "Body 1"},
        files={"image": make_dummy_image("clear_me.jpg")},
    ).json()
    old_filename = filename_from_url(created["image"])

    updated = client.put(
        f"/blogs/{created['id']}",
        data={"title": "Without Image", "content": "Body 2"},
    )
    assert updated.status_code == 200
    assert updated.json()["image"] is None
    assert not (tmp_path / old_filename).exists()


# --- PATCH Tests ---


def test_patch_blog_keeps_image_when_not_sent(client, tmp_path):
    created = client.post(
        "/blogs",
        data={"title": "Initial Title", "content": "Initial Content"},
        files={"image": make_dummy_image("keep.jpg")},
    ).json()
    kept_filename = filename_from_url(created["image"])

    patched = client.patch(
        f"/blogs/{created['id']}",
        data={"title": "Updated Title Only"},
    )
    assert patched.status_code == 200
    body = patched.json()
    assert body["title"] == "Updated Title Only"
    assert body["content"] == "Initial Content"
    assert body["image"] == created["image"]
    assert (tmp_path / kept_filename).is_file()


def test_patch_blog_replaces_image_and_cleans_up_old(client, tmp_path):
    created = client.post(
        "/blogs",
        data={"title": "Initial Title", "content": "Initial Content"},
        files={"image": make_dummy_image("v1.jpg")},
    ).json()
    v1_filename = filename_from_url(created["image"])

    patched = client.patch(
        f"/blogs/{created['id']}",
        files={"image": make_dummy_image("v2.jpg")},
    )
    assert patched.status_code == 200
    v2_filename = filename_from_url(patched.json()["image"])

    assert not (tmp_path / v1_filename).exists()
    assert (tmp_path / v2_filename).is_file()


# --- DELETE Tests ---


def test_delete_blog_removes_record_and_image_file(client, tmp_path):
    created = client.post(
        "/blogs",
        data={"title": "To Be Deleted", "content": "Goodbye"},
        files={"image": make_dummy_image("delete_me.jpg")},
    ).json()
    saved_filename = filename_from_url(created["image"])
    assert (tmp_path / saved_filename).is_file()

    delete_res = client.delete(f"/blogs/{created['id']}")
    assert delete_res.status_code == 200
    assert delete_res.json() == {"message": "Blog deleted successfully"}

    # Confirm DB record and disk file are both gone
    assert client.get(f"/blogs/{created['id']}").status_code == 404
    assert not (tmp_path / saved_filename).exists()

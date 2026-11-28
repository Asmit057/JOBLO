import hashlib
import io
import os
import zipfile
from pathlib import Path

from httpx import AsyncClient

from tests.conftest import API

PDF_BYTES = b"%PDF-1.4\n1 0 obj<<>>endobj\ntrailer<<>>\n%%EOF\n"


def make_docx(text: str = "Resume") -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("[Content_Types].xml", "<Types/>")
        zf.writestr("word/document.xml", f"<w:document><w:body>{text}</w:body></w:document>")
    return buf.getvalue()


async def upload(client: AsyncClient, headers: dict[str, str], content: bytes, name: str = "Asha CV.pdf",
                 **form: str):
    return await client.post(f"{API}/resumes", headers=headers, files={"file": (name, content)}, data=form)


async def test_original_resume_is_returned_byte_for_byte(client: AsyncClient, auth_headers: dict[str, str]) -> None:
    r = await upload(client, auth_headers, PDF_BYTES, label="Original")
    assert r.status_code == 201, r.text
    resume = r.json()
    assert resume["is_primary"] is True  # first upload becomes the SAME_RESUME file
    assert resume["sha256"] == hashlib.sha256(PDF_BYTES).hexdigest()
    assert resume["content_type"] == "application/pdf"

    d = await client.get(f"{API}/resumes/{resume['id']}/download", headers=auth_headers)
    assert d.status_code == 200
    assert d.content == PDF_BYTES
    assert d.headers["x-content-sha256"] == resume["sha256"]
    assert "Asha%20CV.pdf" in d.headers["content-disposition"]


async def test_file_is_encrypted_on_disk(client: AsyncClient, auth_headers: dict[str, str]) -> None:
    await upload(client, auth_headers, PDF_BYTES)
    stored = [p for p in Path(os.environ["STORAGE_DIR"]).rglob("*.pdf")]
    assert stored
    assert all(PDF_BYTES not in p.read_bytes() for p in stored)


async def test_docx_upload_supported(client: AsyncClient, auth_headers: dict[str, str]) -> None:
    r = await upload(client, auth_headers, make_docx(), name="cv.docx")
    assert r.status_code == 201, r.text
    assert r.json()["content_type"].endswith("wordprocessingml.document")


async def test_rejects_wrong_types_fakes_and_oversize(client: AsyncClient, auth_headers: dict[str, str]) -> None:
    assert (await upload(client, auth_headers, b"hello", name="cv.txt")).status_code == 415
    assert (await upload(client, auth_headers, b"not really a pdf", name="cv.pdf")).status_code == 415
    assert (await upload(client, auth_headers, PDF_BYTES, name="cv.docx")).status_code == 415
    assert (await upload(client, auth_headers, b"", name="cv.pdf")).status_code == 422
    big = PDF_BYTES + b"0" * (1024 * 1024 + 1)
    assert (await upload(client, auth_headers, big)).status_code == 413


async def test_duplicate_upload_rejected(client: AsyncClient, auth_headers: dict[str, str]) -> None:
    first = (await upload(client, auth_headers, PDF_BYTES)).json()
    r = await upload(client, auth_headers, PDF_BYTES, name="copy.pdf")
    assert r.status_code == 409
    assert r.json()["detail"]["resume_id"] == first["id"]


async def test_primary_switching_replace_and_delete(client: AsyncClient, auth_headers: dict[str, str]) -> None:
    a = (await upload(client, auth_headers, PDF_BYTES, name="a.pdf")).json()
    b = (await upload(client, auth_headers, make_docx("B"), name="b.docx", make_primary="true")).json()
    resumes = {r["id"]: r for r in (await client.get(f"{API}/resumes", headers=auth_headers)).json()}
    assert resumes[b["id"]]["is_primary"] and not resumes[a["id"]]["is_primary"]

    r = await client.patch(f"{API}/resumes/{a['id']}", headers=auth_headers, json={"is_primary": True})
    assert r.json()["is_primary"] is True
    assert not (await client.get(f"{API}/resumes/{b['id']}", headers=auth_headers)).json()["is_primary"]

    new_pdf = PDF_BYTES + b"% updated\n"
    r = await client.put(f"{API}/resumes/{a['id']}/file", headers=auth_headers,
                         files={"file": ("a-v2.pdf", new_pdf)})
    assert r.status_code == 200, r.text
    assert r.json()["id"] == a["id"] and r.json()["is_primary"] is True
    assert (await client.get(f"{API}/resumes/{a['id']}/download", headers=auth_headers)).content == new_pdf

    # Deleting the primary promotes the remaining resume.
    assert (await client.delete(f"{API}/resumes/{a['id']}", headers=auth_headers)).status_code == 204
    remaining = (await client.get(f"{API}/resumes", headers=auth_headers)).json()
    assert [r["id"] for r in remaining] == [b["id"]] and remaining[0]["is_primary"] is True


async def test_s3_storage_encrypts_before_upload() -> None:
    """S3 backend with a fake client: objects are encrypted client-side and decrypted on load."""
    import io

    from app.resumes.storage import S3EncryptedStorage

    class FakeS3:
        def __init__(self) -> None:
            self.objects: dict[str, bytes] = {}

        def put_object(self, Bucket, Key, Body, **kw):  # noqa: ANN001, N803
            assert kw.get("ServerSideEncryption") == "AES256"
            self.objects[f"{Bucket}/{Key}"] = Body

        def get_object(self, Bucket, Key):  # noqa: ANN001, N803
            return {"Body": io.BytesIO(self.objects[f"{Bucket}/{Key}"])}

        def delete_object(self, Bucket, Key):  # noqa: ANN001, N803
            self.objects.pop(f"{Bucket}/{Key}", None)

    fake = FakeS3()
    store = S3EncryptedStorage("bucket", "lojob/", client=fake)
    await store.save("u1/resumes/a.pdf", PDF_BYTES)
    stored = fake.objects["bucket/lojob/u1/resumes/a.pdf"]
    assert PDF_BYTES not in stored
    assert await store.load("u1/resumes/a.pdf") == PDF_BYTES
    await store.delete("u1/resumes/a.pdf")
    assert fake.objects == {}
    import pytest

    with pytest.raises(ValueError):
        await store.save("../escape", b"x")

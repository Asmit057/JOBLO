"""User A must never be able to see or change user B's data."""

from httpx import AsyncClient

from tests.conftest import API, register_and_login
from tests.test_resumes import PDF_BYTES


async def test_users_cannot_access_each_others_data(client: AsyncClient) -> None:
    alice = await register_and_login(client, email="alice@example.com", full_name="Alice")
    bob = await register_and_login(client, email="bob@example.com", full_name="Bob")

    skill = (await client.post(f"{API}/profile/skills", headers=alice, json={"name": "Go"})).json()
    resume = (await client.post(f"{API}/resumes", headers=alice, files={"file": ("a.pdf", PDF_BYTES)})).json()

    assert (await client.patch(f"{API}/profile/skills/{skill['id']}", headers=bob,
                               json={"name": "Hacked"})).status_code == 404
    assert (await client.delete(f"{API}/profile/skills/{skill['id']}", headers=bob)).status_code == 404
    assert (await client.get(f"{API}/profile/skills", headers=bob)).json() == []

    assert (await client.get(f"{API}/resumes/{resume['id']}", headers=bob)).status_code == 404
    assert (await client.get(f"{API}/resumes/{resume['id']}/download", headers=bob)).status_code == 404
    assert (await client.delete(f"{API}/resumes/{resume['id']}", headers=bob)).status_code == 404
    assert (await client.get(f"{API}/resumes", headers=bob)).json() == []

    await client.patch(f"{API}/settings", headers=bob, json={"minimum_match_score": 95})
    assert (await client.get(f"{API}/settings", headers=alice)).json()["minimum_match_score"] == 60
    assert (await client.get(f"{API}/profile", headers=bob)).json()["full_name"] == "Bob"

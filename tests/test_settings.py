from httpx import AsyncClient

from tests.conftest import API


async def test_initial_settings_match_spec(client: AsyncClient, auth_headers: dict[str, str]) -> None:
    s = (await client.get(f"{API}/settings", headers=auth_headers)).json()
    assert s["job_filtering_enabled"] is False
    assert s["minimum_match_score"] == 60
    assert s["daily_limit_enabled"] is True
    assert s["daily_application_limit"] == 15
    assert s["approval_mode"] == "AUTO"
    assert s["duplicate_prevention"] is True
    assert s["resume_mode"] == "JOB_SPECIFIC_RESUME"
    assert s["automation_paused"] is False
    assert sum(s["match_weights"].values()) == 100


async def test_filter_toggle_and_score_are_independent(client: AsyncClient, auth_headers: dict[str, str]) -> None:
    r = await client.patch(f"{API}/settings", headers=auth_headers, json={"minimum_match_score": 75})
    assert r.status_code == 200
    assert r.json()["minimum_match_score"] == 75 and r.json()["job_filtering_enabled"] is False

    r = await client.patch(f"{API}/settings", headers=auth_headers, json={"job_filtering_enabled": True})
    assert r.json()["job_filtering_enabled"] is True and r.json()["minimum_match_score"] == 75


async def test_invalid_settings_rejected(client: AsyncClient, auth_headers: dict[str, str]) -> None:
    for body in (
        {"minimum_match_score": 101},
        {"minimum_match_score": -1},
        {"daily_application_limit": 0},
        {"approval_mode": "YOLO"},
        {"resume_mode": None},
        {"search_interval_minutes": 5},
        {"match_weights": {"skills": 100}},
        {"match_weights": {"skills": 50, "experience": 20, "semantic": 20, "location": 10,
                           "employment_type": 5, "salary": 5}},
    ):
        r = await client.patch(f"{API}/settings", headers=auth_headers, json=body)
        assert r.status_code == 422, body


async def test_disable_daily_limit_keeps_value_and_switch_modes(
    client: AsyncClient, auth_headers: dict[str, str]
) -> None:
    r = await client.patch(f"{API}/settings", headers=auth_headers,
                           json={"daily_limit_enabled": False, "approval_mode": "HYBRID",
                                 "hybrid_auto_apply_min_score": 85, "resume_mode": "SAME_RESUME"})
    s = r.json()
    assert s["daily_limit_enabled"] is False and s["daily_application_limit"] == 15
    assert s["approval_mode"] == "HYBRID" and s["hybrid_auto_apply_min_score"] == 85
    assert s["resume_mode"] == "SAME_RESUME"


async def test_pause_resume_and_reset(client: AsyncClient, auth_headers: dict[str, str]) -> None:
    assert (await client.post(f"{API}/settings/automation/pause", headers=auth_headers)).json()[
        "automation_paused"] is True
    assert (await client.post(f"{API}/settings/automation/resume", headers=auth_headers)).json()[
        "automation_paused"] is False

    await client.patch(f"{API}/settings", headers=auth_headers, json={"minimum_match_score": 90})
    r = await client.post(f"{API}/settings/reset", headers=auth_headers)
    assert r.json()["minimum_match_score"] == 60


async def test_preferences_defaults_and_update(client: AsyncClient, auth_headers: dict[str, str]) -> None:
    p = (await client.get(f"{API}/preferences", headers=auth_headers)).json()
    assert p["markets"] == ["IN", "REMOTE"]
    assert p["employment_types"] == ["FULL_TIME"]

    r = await client.patch(f"{API}/preferences", headers=auth_headers, json={
        "desired_titles": ["Backend Engineer", "backend engineer", "Python Developer"],
        "preferred_locations": ["Bengaluru", "Pune"],
        "markets": ["in", "remote"],
        "remote_preference": "REMOTE",
        "min_salary": 1500000,
    })
    assert r.status_code == 200, r.text
    p = r.json()
    assert p["desired_titles"] == ["Backend Engineer", "Python Developer"]
    assert p["markets"] == ["IN", "REMOTE"]
    assert p["remote_preference"] == "REMOTE"

    assert (await client.patch(f"{API}/preferences", headers=auth_headers,
                               json={"markets": ["India"]})).status_code == 422
    assert (await client.patch(f"{API}/preferences", headers=auth_headers,
                               json={"markets": []})).status_code == 422

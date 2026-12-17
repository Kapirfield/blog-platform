"""Run explicitly against a live Uvicorn instance."""

import os
from uuid import uuid4

import httpx


def test_publish():
    suffix = uuid4().hex[:12]
    with httpx.Client(base_url=os.getenv("BASE_URL", "http://127.0.0.1:8000")) as c:
        credentials = dict(login="user" + suffix, password=uuid4().hex)
        c.post(
            "/auth/register",
            json=dict(**credentials, first_name="Анна", last_name="Котова"),
        ).raise_for_status()
        token = (
            c.post("/auth/login", json=credentials)
            .raise_for_status()
            .json()["access_token"]
        )
        auth = {"Authorization": "Bearer " + token}
        category = (
            c.post("/categories", headers=auth, json={"name": suffix})
            .raise_for_status()
            .json()
        )
        post = dict(
            title="Прогулка", content="Прекрасный день", category_id=category["id"]
        )
        draft = c.post("/articles", headers=auth, json=post).raise_for_status().json()
        url = f"/articles/{draft['id']}"
        assert c.get(url).status_code == 404
        c.put(url, headers=auth, json=dict(**post, published=True)).raise_for_status()
        assert c.get(url).json()["sentiment"] == "positive"
        comment = c.post(
            url + "/comments", headers=auth, json={"text": "Спасибо!"}
        ).json()
        c.patch(
            f"/comments/{comment['id']}/moderation",
            headers=auth,
            json={"approved": True},
        ).raise_for_status()
        assert c.get(url + "/comments").json()[0]["text"] == "Спасибо!"
        assert c.delete(url, headers=auth).status_code == 204
        assert c.get(url).status_code == 404

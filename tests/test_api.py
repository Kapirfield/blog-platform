import os
import tempfile
from pathlib import Path

import pytest
from fastapi.testclient import TestClient


@pytest.fixture(scope="module")
def c():
    with tempfile.TemporaryDirectory() as folder:
        os.environ["BLOG_DB"] = str(Path(folder) / "test.db")
        from app.main import app

        with TestClient(app) as client:
            yield client


def signup(c, name):
    data = dict(login=name, password="password123")
    user = c.post(
        "/auth/register", json=dict(**data, first_name="Иван", last_name="Иванов")
    )
    assert user.status_code == 201
    pair = c.post("/auth/login", json=data).json()
    return {"Authorization": "Bearer " + pair["access_token"]}, pair, user.json()["id"]


def test_auth(c):
    h, pair, _ = signup(c, "alice")
    data = dict(login="ALICE", password="password123")
    assert (
        c.post(
            "/auth/register", json=dict(**data, first_name="А", last_name="Б")
        ).status_code
        == 409
    )
    assert (
        c.post(
            "/auth/login", json=dict(login="alice", password="invalid00")
        ).status_code
        == 401
    )
    token = {"refresh_token": pair["refresh_token"]}
    new = c.post("/auth/refresh", json=token).json()
    assert c.post("/auth/refresh", json=token).status_code == 401
    change = dict(old_password=data["password"], new_password="new-password")
    assert c.put("/auth/password", headers=h, json=change).status_code == 204
    assert c.get("/me/articles", headers=h).status_code == 401
    assert (
        c.post(
            "/auth/refresh", json={"refresh_token": new["refresh_token"]}
        ).status_code
        == 401
    )
    assert c.post("/auth/login", json=data).status_code == 401
    data["password"] = change["new_password"]
    assert c.post("/auth/login", json=data).status_code == 200


@pytest.mark.parametrize(
    "path",
    [
        "/articles?limit=101",
        "/articles?offset=-1",
        "/articles/0",
        "/categories?limit=0",
        "/articles?category_id=abc",
        "/comments/-1",
    ],
)
def test_invalid(c, path):
    assert c.get(path).status_code == 422


def test_blog(c):
    a, _, uid = signup(c, "writer")
    b, _, bid = signup(c, "reader")
    assert c.get("/me/articles").status_code == 401
    topic = {"name": "Наука"}
    cat = c.post("/categories", headers=a, json=topic).json()["id"]
    assert c.post("/categories", headers=a, json=topic).status_code == 409
    assert c.get("/categories").json()[0]["id"] == cat
    data = dict(title="Отчет", content="Сегодня", category_id=cat)
    for invalid in [dict(title=" "), dict(content="x" * 50001), dict(author_id=bid)]:
        assert c.post("/articles", headers=a, json=data | invalid).status_code == 422
    assert (
        c.post("/articles", headers=a, json=data | dict(category_id=999)).status_code
        == 404
    )
    draft = c.post("/articles", headers=a, json=data).json()
    url = f"/articles/{draft['id']}"
    assert draft["sentiment"] == "neutral"
    assert c.get(url, headers=b).status_code == 404
    assert c.get(url, headers=a).json() == draft
    assert c.get("/articles").json() == []
    assert c.get("/me/articles?published=false", headers=a).json() == [draft]
    data.update(content="Ужасно! Наркотики", published=True)
    post = c.put(url, headers=a, json=data).json()
    assert (post["age"], post["sentiment"]) == (18, "negative")
    assert c.put(url, headers=b, json=data).status_code == 403
    assert c.delete(url, headers=b).status_code == 403
    assert c.get(f"/articles?category_id={cat}&author_id={uid}&limit=1").json() == [
        post
    ]
    assert c.get("/articles?offset=1").json() == []
    assert c.get("/articles", params={"q": "' OR 1=1 --"}).json() == []
    assert c.get(url).json()["views"] == 1
    for _ in range(2):
        assert c.put(url + "/like", headers=b).status_code == 204
    assert c.get(url + "/stats").json()["likes"] == 1
    assert c.delete(url + "/like", headers=b).status_code == 204
    thread = url + "/comments"
    assert c.post(thread, headers=b, json={"text": " "}).status_code == 422
    msg = c.post(thread, headers=b, json={"text": "тест"}).json()
    path = f"/comments/{msg['id']}"
    assert c.get(path).status_code == 404
    assert c.get(thread).json() == []
    assert c.get(thread + "?approved=false").status_code == 403
    assert c.get(thread + f"?approved=false&author_id={bid}", headers=a).json() == [msg]
    mod = path + "/moderation"
    assert c.patch(mod, headers=b, json={"approved": True}).status_code == 403
    assert c.patch(mod, headers=a, json={"approved": True}).status_code == 200
    assert c.get(path).json()["approved"]
    assert c.get(url + "/stats").json() == dict(comments=1, likes=0, views=1)
    assert c.put(path, headers=a, json={"text": "правка"}).status_code == 403
    assert not c.put(path, headers=b, json={"text": "правка"}).json()["approved"]
    assert c.get(thread).json() == []
    assert c.delete(path, headers=a).status_code == 204
    assert c.get(path, headers=b).status_code == 404
    assert c.delete(url, headers=a).status_code == 204
    assert c.get(url).status_code == 404


def test_limits(c):
    assert c.get(f"/articles/{2**63}").status_code == 422
    result = c.post("/auth/login", json={"login": "test", "password": "Xyz9!"})
    assert result.status_code == 422 and "Xyz9!" not in result.text


@pytest.mark.parametrize(
    "word,age", [("мир", 0), ("страх", 6), ("битва", 12), ("кровь", 16), ("пытки", 18)]
)
def test_age(word, age):
    from app.analysis import analyze

    assert analyze("Отлично", word)[1] == age

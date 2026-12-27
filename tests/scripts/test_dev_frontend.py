"""The local frontend server: its own /static, every other request passed on to the backend."""
import httpx
from fastapi import FastAPI, Request
from fastapi.responses import RedirectResponse, Response
from fastapi.testclient import TestClient

from scripts.dev_frontend import create_frontend


def _backend() -> FastAPI:
    api = FastAPI()

    @api.get("/go")
    def go():
        r = RedirectResponse("/there", status_code=303)
        r.set_cookie("a", "1")
        r.set_cookie("b", "2")
        return r

    @api.post("/echo")
    async def echo(request: Request):
        return Response(await request.body(), headers={"x-host": request.headers["host"], "x-q": request.url.query,
                                                       "x-cookie": request.headers.get("cookie", "")})
    return api


def _client() -> TestClient:
    return TestClient(create_frontend("http://backend", transport=httpx.ASGITransport(app=_backend())),
                      base_url="http://localhost:5173")


def test_static_files_are_served_by_the_frontend_itself():
    r = _client().get("/static/app.css")
    assert r.status_code == 200 and r.headers["cache-control"] == "no-cache" and "--tape" in r.text


def test_redirects_and_every_cookie_pass_through():
    r = _client().get("/go", follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == "/there"
    assert len(r.headers.get_list("set-cookie")) == 2


def test_body_query_host_and_cookie_reach_the_backend():
    r = _client().post("/echo?x=1", content=b"\x00audio", headers={"cookie": "vs_ws=abc"})
    assert r.content == b"\x00audio"
    assert r.headers["x-host"] == "localhost:5173" and r.headers["x-q"] == "x=1" and r.headers["x-cookie"] == "vs_ws=abc"


def test_backend_down_says_so():
    def refuse(request):
        raise httpx.ConnectError("refused")
    c = TestClient(create_frontend("http://backend", transport=httpx.MockTransport(refuse)))
    r = c.get("/")
    assert r.status_code == 502 and "http://backend" in r.text

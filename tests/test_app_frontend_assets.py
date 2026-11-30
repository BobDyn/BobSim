"""Missing frontend builds fail explicitly without disabling the API server."""
from typing import Any

import pytest

from app import server


@pytest.mark.parametrize("assets", [(), ("study.js",), ("study.js", "study.css")])
def test_homepage_requires_both_frontend_assets(tmp_path, monkeypatch, assets):
    monkeypatch.setattr(server, "STATIC_ROOT", tmp_path)
    monkeypatch.setattr(server, "sync_runtime", lambda: None)
    (tmp_path / "dist").mkdir()
    for name in assets:
        (tmp_path / "dist" / name).write_text("fixture")
    handler: Any = object.__new__(server.BobSimHandler)
    handler.path = "/"
    responses = []
    handler.send_error = lambda status, message: responses.append((int(status), message))
    handler._send_static = lambda path: responses.append((200, path.name))
    handler.do_GET()
    if len(assets) == 2:
        assert responses == [(200, "index.html")]
    else:
        assert responses == [(503, "Frontend assets are missing. Run make frontend-build, then reload.")]

"""MCP tool loading: a real stdio round-trip plus the fallback behaviour."""

from __future__ import annotations

import sys
from pathlib import Path

from nba_scout import stats_tools
from nba_scout.mcp_tools import _content_to_text, load_tools_from_connection

SERVER = str(Path(__file__).parent / "fixtures" / "tiny_mcp_server.py")


def test_content_to_text_collapses_blocks():
    assert (
        _content_to_text([{"type": "text", "text": "a"}, {"type": "text", "text": "b"}]) == "a\nb"
    )
    assert _content_to_text("plain") == "plain"


def test_loads_tools_over_stdio_and_calls_them_synchronously():
    tools = load_tools_from_connection(
        {"command": sys.executable, "args": [SERVER], "transport": "stdio"}
    )
    by_name = {t.name: t for t in tools}
    assert set(by_name) == {"add", "shout"}

    # sync invocation — what the ReAct agent does
    assert by_name["add"].invoke({"a": 2, "b": 3}) == "5"
    assert by_name["shout"].invoke({"text": "hi"}) == "HI"


def test_get_stats_tools_uses_local_tools_by_default(monkeypatch):
    monkeypatch.setattr(
        stats_tools, "get_settings", lambda: type("S", (), {"mcp_server_url": None})()
    )
    names = {t.name for t in stats_tools.get_stats_tools()}
    assert names == {"find_player", "player_career_stats", "stat_leaders", "league_standings"}


def test_get_stats_tools_prefers_mcp_when_configured(monkeypatch):
    sentinel = [object()]
    monkeypatch.setattr(
        stats_tools, "get_settings", lambda: type("S", (), {"mcp_server_url": "http://x/mcp"})()
    )
    stats_tools._mcp_tools.cache_clear()
    monkeypatch.setattr(stats_tools, "_mcp_tools", lambda url: tuple(sentinel))
    assert stats_tools.get_stats_tools() == sentinel


def test_get_stats_tools_falls_back_when_mcp_unreachable(monkeypatch):
    monkeypatch.setattr(
        stats_tools, "get_settings", lambda: type("S", (), {"mcp_server_url": "http://x/mcp"})()
    )

    def boom(url):
        raise ConnectionError("refused")

    monkeypatch.setattr(stats_tools, "_mcp_tools", boom)
    names = {t.name for t in stats_tools.get_stats_tools()}
    assert "find_player" in names  # local fallback

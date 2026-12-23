import io
import sys

from nba_scout.cli import _force_utf8_output


def test_force_utf8_output_survives_a_cp1252_stdout(monkeypatch):
    raw = io.BytesIO()
    fake = io.TextIOWrapper(raw, encoding="cp1252")
    monkeypatch.setattr(sys, "stdout", fake)
    _force_utf8_output()
    print("Luka Dončić")  # 'č' is not representable in cp1252
    fake.flush()
    assert raw.getvalue().decode("utf-8").strip() == "Luka Dončić"

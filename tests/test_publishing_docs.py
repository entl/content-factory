"""The setup order of docs/publishing.md is what keeps strangers out."""

from pathlib import Path

DOC = Path(__file__).resolve().parents[1] / "docs" / "publishing.md"


def test_postiz_is_protected_before_it_is_exposed_and_then_closed() -> None:
    text = DOC.read_text(encoding="utf-8")

    steps = (
        "add a self-hosted Access application",
        "cloudflared tunnel run",
        "Create your account in Postiz",
        "DISABLE_REGISTRATION=true",
        "Connect TikTok",
    )
    positions = [text.index(step) for step in steps]

    assert positions == sorted(positions)

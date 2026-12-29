"""Made-up settings and data with which the startup check passes."""

import json
from pathlib import Path

from fake_telegram import OWNER, TOKEN

VOICE_NAME = "teller"
# Of everything but the database, the data folder and Postiz.
SETTINGS = {
    "ELEVENLABS_API_KEY": "sk_DISTINCTIVE-fake-eleven-55102",
    "ELEVENLABS_MONTHLY_CREDITS": "100000",
    "VOICE_MAX_CREDITS_PER_TAKE": "1000",
    "SFX_MAX_CREDITS_PER_EPISODE": "10000",
    "TELEGRAM_BOT_TOKEN": TOKEN,
    "TELEGRAM_OWNER_ID": str(OWNER),
}
POSTIZ_API_KEY = "DISTINCTIVE-fake-postiz-key"


def ready_data_folder(data_dir: Path) -> Path:
    """A data folder with an invented content policy and voice list."""
    (data_dir / "policy").mkdir(parents=True, exist_ok=True)
    (data_dir / "policy" / "content.md").write_text("Be kind to foxes.", "utf-8")
    voices = {VOICE_NAME: {"id": "fakeVoice"}}
    (data_dir / "voices.json").write_text(json.dumps(voices), "utf-8")
    return data_dir

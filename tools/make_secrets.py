"""Makes one secret per hall and one passcode for you.

The secrets stay in local/secrets.json, which Git ignores. AWS only gets their hashes.
"""
import hashlib
import json
import secrets
from pathlib import Path

LOCAL = Path(__file__).resolve().parent.parent / "local"


def sha256(text):
    return hashlib.sha256(text.encode()).hexdigest()


def load_secrets():
    """Read the secrets, making them the first time."""
    path = LOCAL / "secrets.json"
    if not path.exists():
        LOCAL.mkdir(exist_ok=True)
        made = {"halls": {h: secrets.token_urlsafe(32) for h in "ABCD"}, "passcode": secrets.token_urlsafe(24)}
        path.write_text(json.dumps(made, indent=2))
        hashes = {"hall_hashes": {h: sha256(s) for h, s in made["halls"].items()},
                  "passcode_hash": sha256(made["passcode"])}
        (LOCAL / "hashes.tfvars.json").write_text(json.dumps(hashes, indent=2))
    return json.loads(path.read_text())


if __name__ == "__main__":
    load_secrets()
    print("Secrets are in the local folder. Never commit or share that folder.")

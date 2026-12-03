"""Initialize local gitignored user configuration (.user_config.toml)."""
from __future__ import annotations

import argparse
import getpass
import re
import subprocess
import sys

from src.scripts.config import ROOT, USER_CONFIG_PATH


def sanitize_username(raw: str) -> str:
    """Normalize a username to lowercase [a-z0-9_-] for safe filenames and DB keys."""
    cleaned = re.sub(r"[^a-z0-9_-]+", "_", raw.strip().lower()).strip("_")
    return cleaned or "unknown"


def detect_default_username() -> str:
    """Detect a sensible default username from git config or the OS user."""
    try:
        result = subprocess.run(
            ["git", "config", "user.name"],
            cwd=ROOT,
            capture_output=True,
            text=True,
            check=False,
        )
        if result.returncode == 0 and result.stdout.strip():
            return sanitize_username(result.stdout.strip())
    except OSError:
        pass
    return sanitize_username(getpass.getuser())


def write_user_config(username: str) -> str:
    """Write the sanitized username to .user_config.toml and return it."""
    sanitized = sanitize_username(username)
    USER_CONFIG_PATH.write_text(
        f'# Local user configuration (gitignored)\nusername = "{sanitized}"\n',
        encoding="utf-8",
    )
    return sanitized


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Initialize local .user_config.toml with your username."
    )
    parser.add_argument(
        "--username",
        type=str,
        default=None,
        help="Username to save (skips interactive prompt).",
    )
    parser.add_argument(
        "--non-interactive",
        action="store_true",
        help="Use detected default username without prompting.",
    )
    args = parser.parse_args(argv)

    default_name = detect_default_username()

    if args.username is not None:
        chosen = args.username
    elif args.non_interactive or not sys.stdin.isatty():
        chosen = default_name
    else:
        entered = input(f"Enter your username [{default_name}]: ").strip()
        chosen = entered or default_name

    saved = write_user_config(chosen)
    print(f"Saved username '{saved}' to {USER_CONFIG_PATH}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

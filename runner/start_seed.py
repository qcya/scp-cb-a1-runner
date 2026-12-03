"""Submit a one-use seed to the filming build before launching the executable."""
import argparse
import os
from pathlib import Path
import secrets
import tempfile
import time


def prepare(game_dir, seed, *, difficulty="safe"):
    if difficulty not in ("safe", "keter"):
        raise ValueError("Unsupported filming difficulty")
    if not seed.isascii() or not seed.isprintable() or not 1 <= len(seed) <= 15:
        raise ValueError("Use 1..15 printable ASCII seed characters")
    game_dir = Path(game_dir)
    if not (game_dir / "options.ini").is_file():
        raise ValueError(f"No options.ini in game directory {game_dir}")
    token = secrets.token_hex(16)
    contents = f"{seed}\r\n{token}\r\n{difficulty}\r\n".encode("ascii")
    target = game_dir / "CB-newrun.txt"
    with tempfile.NamedTemporaryFile(dir=game_dir, delete=False) as out:
        out.write(contents)
        temp = Path(out.name)
    try:
        try:
            os.replace(temp, target)
        except OSError:
            # Some compatibility runtimes report an error after finishing a rename.
            # Accept only this invocation's exact seed and unique token.
            if not target.is_file() or target.read_bytes() != contents:
                raise
    finally:
        temp.unlink(missing_ok=True)
    return token


def wait_for_start(game_dir, token, seed, timeout=900, process=None, *, difficulty="safe"):
    path = Path(game_dir) / "CB-newrun-status.tsv"
    stop = time.monotonic() + timeout
    while time.monotonic() < stop:
        if process is not None and process.poll() is not None:
            raise RuntimeError(f"The game exited during loading (exit code {process.returncode}).")
        try:
            parts = path.read_text(encoding="ascii").rstrip("\r\n").split("\t")
        except (OSError, UnicodeError):
            parts = []
        if len(parts) == 5 and parts[0] == token:
            if parts[1] != seed or parts[2] != "0" or parts[3].lower() != difficulty or parts[4] != "start":
                raise RuntimeError(f"Incorrect initial game state: {parts!r}")
            return {"seed": parts[1], "intro": False, "difficulty": parts[3], "room": parts[4]}
        time.sleep(0.05)
    raise TimeoutError("No matching new-game acknowledgement from the filming build.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("game_directory", type=Path)
    parser.add_argument("seed")
    parser.add_argument("--wait", metavar="SECONDS", type=float,
                        help="also wait for the game, launched separately, to acknowledge the start")
    args = parser.parse_args()
    token = prepare(args.game_directory, args.seed)
    print(token, flush=True)
    if args.wait:
        print(wait_for_start(args.game_directory, token, args.seed, args.wait))

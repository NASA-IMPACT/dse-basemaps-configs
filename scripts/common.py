import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


class Fail(Exception):
    pass


def rel(path):
    try:
        return str(path.relative_to(ROOT))
    except ValueError:
        return str(path)


def env(key):
    """Read key from the environment, falling back to the repo's .env file."""
    value = os.environ.get(key)
    path = ROOT / ".env"
    if not value and path.exists():
        for line in path.read_text().splitlines():
            k, _, v = line.partition("=")
            if k.strip() == key:
                value = v.strip().strip("'\"")
    return value or None


def load_json(path):
    try:
        return json.loads(path.read_text())
    except FileNotFoundError:
        raise Fail(f"{rel(path)} not found")
    except json.JSONDecodeError as e:
        raise Fail(f"{rel(path)} is not valid JSON: {e}")


def write_atomic(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    try:
        tmp.write_text(text, encoding="utf-8")
        tmp.replace(path)
    finally:
        tmp.unlink(missing_ok=True)


def step(tag, label, fn, *args):
    print(f"[{tag}] {label:<16}", end="", flush=True)
    try:
        result, message = fn(*args)
    except Fail as e:
        print(f"FAILED: {e}", file=sys.stderr)
        sys.exit(1)
    except Exception:
        print("FAILED (unexpected error, traceback below)", file=sys.stderr)
        raise
    print(f"done: {message}")
    return result

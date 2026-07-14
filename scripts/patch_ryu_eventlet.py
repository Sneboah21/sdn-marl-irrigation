#!/usr/bin/env python3
"""Patch installed Ryu so it works with modern Eventlet releases.

This script edits the installed ``ryu.app.wsgi`` module in-place and applies a
minimal compatibility patch to ``_AlreadyHandledResponse``.

Usage:
    python scripts/patch_ryu_eventlet.py
    python scripts/patch_ryu_eventlet.py --python /path/to/venv/bin/python
    python scripts/patch_ryu_eventlet.py --target /path/to/site-packages/ryu/app/wsgi.py
"""

from __future__ import annotations

import argparse
import subprocess
import sys
from pathlib import Path


OLD_SNIPPETS = [
    """class _AlreadyHandledResponse(Response):
    # XXX: Eventlet API should not be used directly.
    from eventlet.wsgi import ALREADY_HANDLED
    _ALREADY_HANDLED = ALREADY_HANDLED

    def __call__(self, environ, start_response):
        return self._ALREADY_HANDLED
""",
    """class _AlreadyHandledResponse(Response):
    # XXX: Eventlet API should not be used directly.
    try:
        from eventlet.wsgi import ALREADY_HANDLED as _ALREADY_HANDLED
    except ImportError:
        class _AlreadyHandledSentinel(object):
            def __iter__(self):
                return self

            def __next__(self):
                raise StopIteration

            next = __next__

        _ALREADY_HANDLED = _AlreadyHandledSentinel()

    def __call__(self, environ, start_response):
        return self._ALREADY_HANDLED
""",
]

NEW_SNIPPET = """class _AlreadyHandledResponse(Response):
    # XXX: Eventlet API should not be used directly.
    try:
        from eventlet.wsgi import ALREADY_HANDLED as _ALREADY_HANDLED
    except (ImportError, AttributeError):
        from eventlet import wsgi as _eventlet_wsgi

        _ALREADY_HANDLED = None
        _already_handled_cls = getattr(_eventlet_wsgi, '_AlreadyHandled', None)
        if _already_handled_cls is not None:
            _ALREADY_HANDLED = _already_handled_cls()
        else:
            _ALREADY_HANDLED = getattr(_eventlet_wsgi, 'ALREADY_HANDLED', None)

    def __call__(self, environ, start_response):
        if self._ALREADY_HANDLED is not None:
            return self._ALREADY_HANDLED

        from eventlet import wsgi as _eventlet_wsgi
        wsgi_local = getattr(_eventlet_wsgi, 'WSGI_LOCAL', None)
        if wsgi_local is not None:
            wsgi_local.already_handled = True
        return []
"""


def resolve_target(python_executable: str | None, explicit_target: str | None) -> Path:
    if explicit_target:
        return Path(explicit_target).expanduser().resolve()

    if python_executable:
        cmd = [
            python_executable,
            "-c",
            (
                "import importlib.util; "
                "spec = importlib.util.find_spec('ryu.app.wsgi'); "
                "print(spec.origin if spec else '')"
            ),
        ]
        result = subprocess.run(
            cmd,
            check=True,
            capture_output=True,
            text=True,
        )
        target = result.stdout.strip()
        if not target:
            raise RuntimeError("Could not locate ryu.app.wsgi with the requested Python interpreter.")
        return Path(target).resolve()

    try:
        import importlib.util

        spec = importlib.util.find_spec("ryu.app.wsgi")
    except ModuleNotFoundError as exc:
        raise RuntimeError(
            "Ryu is not importable in this Python environment. "
            "Pass --python /path/to/venv/bin/python or --target /path/to/ryu/app/wsgi.py."
        ) from exc

    if spec is None or spec.origin is None:
        raise RuntimeError("Could not locate ryu.app.wsgi in the current Python environment.")

    return Path(spec.origin).resolve()


def patch_file(target: Path, backup: bool) -> str:
    if not target.is_file():
        raise RuntimeError(f"Target file does not exist: {target}")

    original = target.read_text(encoding="utf-8")

    if NEW_SNIPPET in original:
        return "already-patched"

    updated = None
    for old_snippet in OLD_SNIPPETS:
        if old_snippet in original:
            updated = original.replace(old_snippet, NEW_SNIPPET, 1)
            break

    if updated is None:
        raise RuntimeError(
            f"Expected _AlreadyHandledResponse block not found in {target}. "
            "The installed Ryu version may differ from 4.34."
        )

    if backup:
        backup_path = target.with_suffix(target.suffix + ".bak")
        if not backup_path.exists():
            backup_path.write_text(original, encoding="utf-8")

    target.write_text(updated, encoding="utf-8")
    return "patched"


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--python",
        help="Python interpreter from the target virtual environment.",
    )
    parser.add_argument(
        "--target",
        help="Direct path to ryu/app/wsgi.py. Overrides --python.",
    )
    parser.add_argument(
        "--no-backup",
        action="store_true",
        help="Do not write a .bak copy next to the patched file.",
    )
    return parser


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()

    try:
        target = resolve_target(args.python, args.target)
        status = patch_file(target, backup=not args.no_backup)
    except Exception as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1

    if status == "already-patched":
        print(f"Already patched: {target}")
    else:
        print(f"Patched: {target}")
        if not args.no_backup:
            print(f"Backup:  {target}.bak")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())

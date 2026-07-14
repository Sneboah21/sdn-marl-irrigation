#!/usr/bin/env python3
"""Patch Ryu 4.34 for Eventlet versions that removed ALREADY_HANDLED."""

from __future__ import annotations

import argparse
import importlib.util
from pathlib import Path
import sys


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
    # https://github.com/benoitc/gunicorn/pull/2581
    from packaging import version
    import eventlet

    if version.parse(eventlet.__version__) >= version.parse("0.30.3"):
        import eventlet.wsgi
        _ALREADY_HANDLED = getattr(eventlet.wsgi, "ALREADY_HANDLED", None)
    else:
        from eventlet.wsgi import ALREADY_HANDLED
        _ALREADY_HANDLED = ALREADY_HANDLED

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


def locate_wsgi_file() -> Path:
    spec = importlib.util.find_spec("ryu")
    if spec is None or spec.origin is None:
        raise FileNotFoundError(
            "Could not locate the installed Ryu package. "
            "Activate the target virtualenv and install Ryu first."
        )

    target = Path(spec.origin).resolve().parent / "app" / "wsgi.py"
    if not target.is_file():
        raise FileNotFoundError(f"Could not find ryu/app/wsgi.py at {target}.")
    return target


def patch_text(text: str) -> tuple[str, bool]:
    if NEW_SNIPPET in text:
        return text, False

    for old_snippet in OLD_SNIPPETS:
        if old_snippet in text:
            return text.replace(old_snippet, NEW_SNIPPET, 1), True

    raise RuntimeError(
        "Expected _AlreadyHandledResponse block was not found in ryu/app/wsgi.py."
    )


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--file",
        type=Path,
        help="Patch this ryu/app/wsgi.py file instead of resolving it from the active interpreter.",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Report whether the patch would apply without modifying the file.",
    )
    args = parser.parse_args()

    try:
        target = args.file or locate_wsgi_file()
        original = target.read_text(encoding="utf-8")
        patched, changed = patch_text(original)
    except Exception as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1

    if args.dry_run:
        print(f"{target}: {'needs patch' if changed else 'already patched'}")
        return 0

    if not changed:
        print(f"{target}: already patched")
        return 0

    target.write_text(patched, encoding="utf-8")
    print(f"{target}: patched for modern Eventlet compatibility")
    return 0


if __name__ == "__main__":
    sys.exit(main())

from pathlib import Path


def get_network_state_path() -> Path:
    """Return the repo-local metrics file used by controller, exporter, and env."""
    return Path(__file__).resolve().parent / "network_state.json"

from __future__ import annotations

import os
from pathlib import Path

DEFAULT_ENV_FILENAMES = ('.env',)


def _parse_env_value(raw_value: str) -> str:
    value = raw_value.strip()
    if len(value) >= 2 and value[0] == value[-1] and value[0] in {'"', "'"}:
        return value[1:-1]
    return value


def load_local_env(*, env_paths: list[Path] | tuple[Path, ...] | None = None) -> Path | None:
    if env_paths is None:
        repo_root = Path(__file__).resolve().parents[2]
        backend_root = Path(__file__).resolve().parents[1]
        env_paths = [repo_root / name for name in DEFAULT_ENV_FILENAMES]
        env_paths.extend(backend_root / name for name in DEFAULT_ENV_FILENAMES)

    for path in env_paths:
        if not path.exists() or not path.is_file():
            continue
        for raw_line in path.read_text(encoding='utf-8').splitlines():
            line = raw_line.strip()
            if not line or line.startswith('#') or '=' not in line:
                continue
            key, value = line.split('=', 1)
            key = key.strip()
            if not key:
                continue
            if key.startswith('export '):
                key = key[7:].strip()
            if not key:
                continue
            os.environ.setdefault(key, _parse_env_value(value))
        return path
    return None

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from backend.app.config import load_local_env
from backend.app.main import create_app


def test_load_local_env_preserves_existing_environment(monkeypatch, tmp_path: Path) -> None:
    env_path = tmp_path / '.env'
    env_path.write_text('APP_HOST=0.0.0.0\nOPENAI_MODEL=gpt-4.1-mini\n', encoding='utf-8')
    monkeypatch.setenv('APP_HOST', '127.0.0.1')
    monkeypatch.delenv('OPENAI_MODEL', raising=False)

    loaded = load_local_env(env_paths=[env_path])

    assert loaded == env_path
    assert __import__('os').environ['APP_HOST'] == '127.0.0.1'
    assert __import__('os').environ['OPENAI_MODEL'] == 'gpt-4.1-mini'


def test_load_local_env_falls_back_to_backend_env_file(monkeypatch, tmp_path: Path) -> None:
    backend_dir = tmp_path / 'backend'
    backend_dir.mkdir()
    backend_env = backend_dir / '.env'
    backend_env.write_text('EMAIL_BRIEFING_ENABLED=false\nSMTP_HOST=smtp.gmail.com\n', encoding='utf-8')
    monkeypatch.delenv('EMAIL_BRIEFING_ENABLED', raising=False)
    monkeypatch.delenv('SMTP_HOST', raising=False)

    loaded = load_local_env(env_paths=[tmp_path / '.env', backend_env])

    assert loaded == backend_env
    assert __import__('os').environ['EMAIL_BRIEFING_ENABLED'] == 'false'
    assert __import__('os').environ['SMTP_HOST'] == 'smtp.gmail.com'


def test_backend_health_works_without_openai_key(monkeypatch) -> None:
    monkeypatch.delenv('OPENAI_API_KEY', raising=False)

    response = TestClient(create_app()).get('/health')

    assert response.status_code == 200
    assert response.json()['status'] == 'ok'

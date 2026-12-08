from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from backend.app import main as main_module


def test_serves_frontend_build_at_root_and_spa_routes(monkeypatch, tmp_path: Path) -> None:
    dist_dir = tmp_path / 'dist'
    assets_dir = dist_dir / 'assets'
    assets_dir.mkdir(parents=True)
    (dist_dir / 'index.html').write_text('<!doctype html><html><body><div id="root">SnowScout</div></body></html>', encoding='utf-8')
    (assets_dir / 'app.js').write_text('console.log("SnowScout")', encoding='utf-8')

    monkeypatch.setattr(main_module, 'FRONTEND_DIST_DIR', dist_dir)
    monkeypatch.setattr(main_module, 'FRONTEND_INDEX_FILE', dist_dir / 'index.html')

    client = TestClient(main_module.create_app())

    root_response = client.get('/')
    spa_response = client.get('/investigations/mount-washington')
    asset_response = client.get('/assets/app.js')

    assert root_response.status_code == 200
    assert 'SnowScout' in root_response.text
    assert spa_response.status_code == 200
    assert 'SnowScout' in spa_response.text
    assert asset_response.status_code == 200
    assert 'console.log("SnowScout")' in asset_response.text


def test_spa_fallback_does_not_intercept_api_or_missing_assets(monkeypatch, tmp_path: Path) -> None:
    dist_dir = tmp_path / 'dist'
    dist_dir.mkdir(parents=True)
    (dist_dir / 'index.html').write_text('<!doctype html><html><body>SnowScout</body></html>', encoding='utf-8')

    monkeypatch.setattr(main_module, 'FRONTEND_DIST_DIR', dist_dir)
    monkeypatch.setattr(main_module, 'FRONTEND_INDEX_FILE', dist_dir / 'index.html')

    client = TestClient(main_module.create_app())

    api_response = client.get('/api/not-a-route')
    missing_asset_response = client.get('/assets/missing.js')
    docs_response = client.get('/docs')

    assert api_response.status_code == 404
    assert api_response.json()['detail'] == 'Not Found'
    assert missing_asset_response.status_code == 404
    assert docs_response.status_code == 200
    assert 'Swagger UI' in docs_response.text

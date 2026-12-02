import pytest

from app.core.config import get_settings
from app.modules.file.repository import files
from app.modules.file.service import LIMIT
from tests.lead.conftest import login, make_staff


@pytest.fixture(autouse=True)
def storage(db_engine, tmp_path, monkeypatch):
    files.metadata.create_all(db_engine)
    monkeypatch.setenv('UPLOAD_DIR', str(tmp_path / 'uploads'))
    get_settings.cache_clear()


@pytest.mark.parametrize('name,data,status,code', [('a.txt', b'x', 415, 'UNSUPPORTED_FILE_TYPE'),
    ('a.pdf', b'x' * (LIMIT + 1), 413, 'FILE_TOO_LARGE')], ids=['extension', 'size'])
def test_upload_limits(client, employee, name, data, status, code):
    response = client.post('/api/v1/files', files={'file': (name, data)}, headers=login(client, employee))
    assert response.status_code == status and response.json()['code'] == code


def test_access_and_storage(client, db, employee, tmp_path):
    headers = login(client, employee)
    result = client.post('/api/v1/files', files={'file': ('简历.pdf', b'example')}, headers=headers)
    assert result.status_code == 201
    ref = result.json()
    assert ref['original_name'] == '简历.pdf' and ref['size'] == 7
    assert [p.name for p in (tmp_path/'uploads').iterdir()] == [ref['file_id'] + '.pdf']
    for user, expected in [(employee, 200), (make_staff(db), 403), (make_staff(db, role='manager'), 200),
                           (make_staff(db, role='manager', department='市场'), 403),
                           (make_staff(db, role='admin'), 200)]:
        response = client.get(ref['url'], headers=login(client, user))
        assert response.status_code == expected
        if expected == 200:
            assert response.content == b'example' and 'attachment' in response.headers['content-disposition']
    assert client.get(ref['url']).status_code == 401

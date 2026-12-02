import json
from secrets import token_hex
from zipfile import ZipFile

import httpx
import pytest

from app.core.config import get_settings
from app.core.errors import AppError
from app.modules.profile import extraction


@pytest.mark.parametrize('kind', ['text','pdf','docx'])
def test_dify_wire_protocol(kind, tmp_path, monkeypatch):
    monkeypatch.setenv('DIFY_BASE_URL', 'http://dify.test')
    monkeypatch.setenv('DIFY_APP_KEY_PROFILE', token_hex(24))
    get_settings.cache_clear()
    path = tmp_path / ('resume.' + kind)
    if kind == 'docx':
        with ZipFile(path, 'w') as archive:
            archive.writestr('word/document.xml', '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body><w:p><w:r><w:t>sample</w:t></w:r></w:p></w:body></w:document>')
    else:
        path.write_bytes(b'sample')
    seen = []

    def handle(req):
        seen.append(req.url.path)
        if req.url.path == '/v1/parameters':
            return httpx.Response(200, json={'user_input_form':[{'file':{'variable':'resume'}}]})
        if req.url.path == '/v1/files/upload':
            assert b'sample' in req.content
            return httpx.Response(201, json={'id':'file-id'})
        inputs = json.loads(req.content)['inputs']
        if kind in ('text', 'docx'):
            assert inputs['text'] == 'sample'
        else:
            assert inputs['resume'] == {'type':'document','transfer_method':'local_file','upload_file_id':'file-id'}
        assert json.loads(inputs['product_options']) == [
            {'product_line': 'P1', 'allowed_programs': ['应用软件开发']}
        ]
        return httpx.Response(200, json={'data':{
            'status':'succeeded',
            'outputs':{
                'extracted':'{"name":"test"}',
                'judgment':{
                    'judgments':[{
                        'product_line':'P1',
                        'score':88,
                        'confidence':0.9,
                        'recommended_programs':['应用软件开发'],
                    }]
                },
            },
        }})

    client = httpx.Client
    monkeypatch.setattr(extraction.httpx, 'Client', lambda **kw: client(transport=httpx.MockTransport(handle), **kw))
    product_options = [{'product_line': 'P1', 'allowed_programs': ['应用软件开发']}]
    result = (
        extraction.workflow(1, text='sample', product_options=product_options)
        if kind == 'text'
        else extraction.workflow(1, document=path, product_options=product_options)
    )
    assert result['fields']['customer_name'] == 'test'
    assert result['judgments']['judgments'][0]['score'] == 88
    assert seen[-1] == '/v1/workflows/run'
    if kind == 'docx':
        assert seen == ['/v1/workflows/run']
    get_settings.cache_clear()


def test_pdf_text_only_workflow_fails_before_upload(tmp_path, monkeypatch):
    monkeypatch.setenv('DIFY_BASE_URL', 'http://dify.test')
    monkeypatch.setenv('DIFY_APP_KEY_PROFILE', token_hex(24))
    get_settings.cache_clear()
    def handle(request):
        assert request.url.path == '/v1/parameters'
        return httpx.Response(200, json={'user_input_form': [{'paragraph': {'variable': 'text'}}]})

    client = httpx.Client
    monkeypatch.setattr(extraction.httpx, 'Client', lambda **kw: client(transport=httpx.MockTransport(handle), **kw))
    with pytest.raises(AppError) as exc:
        extraction.workflow(1, document=tmp_path / 'test.pdf')
    assert exc.value.code == 'EXTRACTION_UNAVAILABLE' and exc.value.http_status == 503
    get_settings.cache_clear()

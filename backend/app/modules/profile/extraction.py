import json
from zipfile import BadZipFile, ZipFile
from xml.etree import ElementTree
from xml.etree.ElementTree import ParseError

import httpx
from openpyxl import load_workbook
from openpyxl.utils.exceptions import InvalidFileException

from app.core.config import get_settings
from app.core.errors import AppError

ALIASES = {
    "customer_name": ("name", "姓名"), "contact_info": ("phone", "email", "联系方式", "手机号"),
    "gender": ("性别",), "age": ("年龄",), "education_level": ("education", "学历"),
    "intended_country": ("意向国家",), "intended_major": ("意向专业",),
    "language_score": ("语言成绩",), "budget": ("预算",), "remark": ("notes", "备注"),
}


def fields(data):
    if not isinstance(data, dict):
        raise ValueError("抽取结果必须为对象")
    result = {}
    for field, aliases in ALIASES.items():
        value = next((data[key] for key in (field, *aliases) if data.get(key) not in (None, "")), None)
        if isinstance(value, dict) or isinstance(value, bool):
            raise ValueError("抽取字段类型错误")
        if field in ("customer_name", "contact_info") and value is not None:
            if not isinstance(value, (str, int)):
                raise ValueError("姓名或联系方式类型错误")
            value = str(value).strip() or None
            if value and len(value) > (64 if field == "customer_name" else 128):
                raise ValueError("姓名或联系方式过长")
        result[field] = value
    return result


def json_value(value):
    if isinstance(value, str):
        return json.loads(value.strip().removeprefix('```json').removesuffix('```').strip())
    return value


def workflow(user_id, *, text=None, document=None, product_options=None):
    settings = get_settings()
    error = AppError("EXTRACTION_UNAVAILABLE", 503, "研判抽取工作流不可用或返回无效结果")
    if not settings.dify_base_url or not settings.dify_app_key_profile:
        raise error
    url = settings.dify_base_url.rstrip('/')
    if not url.endswith('/v1'):
        url += '/v1'
    if document is not None and document.suffix == '.docx':
        text = word_text(document)
        document = None
    try:
        with httpx.Client(base_url=url + '/', timeout=60,
                          headers={'Authorization': 'Bearer ' + settings.dify_app_key_profile}) as client:
            actor = str(user_id)
            if document is None:
                inputs = {'text': text}
            else:
                # Bind the deployed workflow's declared document variable before uploading.
                params = client.get('parameters', params={'user': actor}).raise_for_status().json()
                names = [f['file']['variable'] for f in params['user_input_form'] if 'file' in f]
                if len(names) != 1:
                    raise error
                with document.open('rb') as stream:
                    upload = client.post('files/upload', data={'user': actor},
                                         files={'file': (document.name, stream)})
                file_id = upload.raise_for_status().json()['id']
                inputs = {names[0]: {'type': 'document', 'transfer_method': 'local_file', 'upload_file_id': file_id}}
            inputs['product_options'] = json.dumps(
                product_options or [], ensure_ascii=False
            )
            response = client.post('workflows/run', json={'user': actor, 'response_mode': 'blocking', 'inputs': inputs})
            data = response.raise_for_status().json()['data']
            if data['status'] != 'succeeded':
                raise error
            extracted = data['outputs']['extracted']
            judgment = json_value(data['outputs'].get('judgment'))
            if not isinstance(judgment, (dict, list)):
                judgment = []
            return {
                "fields": fields(json_value(extracted)),
                "judgments": judgment,
            }
    except (httpx.HTTPError, KeyError, TypeError, ValueError) as exc:
        raise error from exc


def judge(user_id, extracted, product_options):
    result = workflow(
        user_id,
        text=json.dumps(extracted, ensure_ascii=False),
        product_options=product_options,
    )
    return result["judgments"]


def word_text(path):
    namespace = '{http://schemas.openxmlformats.org/wordprocessingml/2006/main}'
    try:
        with ZipFile(path) as archive:
            part = archive.getinfo('word/document.xml')
            if part.file_size > 8 * 1024 * 1024:
                raise ValueError('文档正文过大')
            root = ElementTree.fromstring(archive.read(part))
        text = '\n'.join(''.join(t.text or '' for t in paragraph.iter(namespace + 't'))
                          for paragraph in root.iter(namespace + 'p'))
        if not text.strip() or len(text) > 200000:
            raise ValueError('缺少可抽取的正文或正文过长')
        return text
    except (BadZipFile, KeyError, ParseError, OSError, ValueError) as exc:
        raise AppError('INVALID_REQUEST', 422, '无法解析 Word 正文') from exc


def spreadsheet(path, user_id, product_options=None):
    try:
        with ZipFile(path) as archive:
            if sum(entry.file_size for entry in archive.infolist()) > 40 * 1024 * 1024:
                raise ValueError("工作簿过大")
        book = load_workbook(path, read_only=True, data_only=True, keep_links=False)
        try:
            rows = []
            length = 0
            for sheet in book.worksheets:
                # Read actual populated rows, ignoring inflated worksheet dimension metadata.
                sheet.reset_dimensions()
                for row in sheet.iter_rows(values_only=True):
                    cells = [v.strip() if isinstance(v, str) else v for v in row]
                    if not any(v not in (None, '') for v in cells):
                        continue
                    length += sum(len(str(v)) + 1 for v in cells)
                    if length > 200000:
                        raise ValueError("工作簿文本过长")
                    rows.append(cells)
        finally:
            book.close()
    except (BadZipFile, InvalidFileException, KeyError, ParseError, ValueError, OSError) as exc:
        raise AppError("INVALID_REQUEST", 422, "无法解析工作簿") from exc
    if not rows:
        raise AppError("INVALID_REQUEST", 422, "工作簿为空")
    labels = {name for key, aliases in ALIASES.items() for name in (key, *aliases)}
    if len(rows) == 2 and len(rows[0]) > 1 and all(v in labels for v in rows[0]):
        return {"fields": fields(dict(zip(rows[0], rows[1]))), "judgments": []}
    if all(len(row) == 2 and row[0] in labels for row in rows):
        return {"fields": fields(dict(rows)), "judgments": []}
    return workflow(
        user_id,
        text='\n'.join(
            '\t'.join('' if value is None else str(value) for value in row)
            for row in rows
        ),
        product_options=product_options,
    )

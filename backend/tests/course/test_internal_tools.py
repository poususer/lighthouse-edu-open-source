import pytest

from app.modules.course.repository import insert_course
from tests.internal.conftest import service_headers

COURSES = "/api/v1/internal/ai/courses"
RECOMMEND = COURSES + "/recommend"


def add_course(db, **values):
    return insert_course(db, {"project_name": "课程", "status": 1, **values})


@pytest.mark.parametrize("method,path,body", [("GET", COURSES, None), ("POST", RECOMMEND, {"background": {}})])
def test_course_tools_require_service_token(client, method, path, body):
    assert client.request(method, path, json=body).status_code == 401


def test_course_list_filters_and_real_total(client, db, admin, service_headers):
    for _ in range(51):
        add_course(db, category="UK", project_name="London 项目")
    add_course(db, category="UK", project_name="Oxford 项目")
    add_course(db, category="US", project_name="London 项目")
    add_course(db, category="UK", project_name="London 项目", status=0)
    db.commit()
    for headers in (service_headers, {**service_headers, "X-Acting-User-Id": str(admin.id)}):
        response = client.get(COURSES, params={"category": "UK", "keyword": "London"}, headers=headers)
        assert response.status_code == 200
        page = response.json()
        assert (page["page"], page["page_size"], page["total"], len(page["items"])) == (1, 50, 51, 50)
        assert all(course["status"] == 1 for course in page["items"])


def test_empty_background_ties_limits_and_empty_candidates(client, db, service_headers):
    def recommend(**params):
        result = client.post(RECOMMEND, headers=service_headers, json={"background": {}, **params})
        assert result.status_code == 200
        return result.json()

    add_course(db, status=0)
    db.commit()
    assert recommend() == []
    ids = [add_course(db) for _ in range(12)]
    db.commit()
    assert [r["course"]["id"] for r in recommend()] == ids[:3]
    batch = recommend(limit=99)
    assert batch == recommend(limit=99)
    assert [r["course"]["id"] for r in batch] == ids[:10]
    assert all(r["score"] == 0 and r["reason"] == "暂无明显匹配点，按在架课程排序推荐" for r in batch)


@pytest.mark.parametrize("keys", [("意向国家", "意向专业", "学历", "预算"),
                                  ("intended_country", "intended_major", "education_level", "budget")])
def test_scoring_weights_and_price_boundaries(client, db, service_headers, keys):
    ids = [add_course(db, category="UK", project_name="DATA", target_audience="BSc", price=100,
                      tags=["ONE", "two", "three", "four"])]
    ids.extend(add_course(db, price=price) for price in (120, 120.01, None))
    db.commit()
    background = dict(zip(keys, ("uk", "data", "bsc", 100)))
    background["兴趣"] = ["one TWO", {"兴趣": "three four"}]
    payload = {"background": background, "limit": 10}
    response = client.post(RECOMMEND, headers=service_headers, json=payload)
    assert response.status_code == 200
    batch = response.json()
    assert batch == client.post(RECOMMEND, headers=service_headers, json=payload).json()
    assert [r["course"]["id"] for r in batch] == ids
    assert [r["score"] for r in batch] == [1, 1 / 13, 0, 0]
    assert all(word in batch[0]["reason"] for word in ("国家", "专业", "学历", "预算", "标签"))

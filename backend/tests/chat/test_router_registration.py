from app.main import app


def test_chat_routes_are_registered_on_app():
    paths = app.openapi()["paths"]

    assert "/api/v1/internal/ai/chat/init" in paths
    assert "/api/v1/internal/ai/chat/log" in paths
    assert "/api/v1/admin/chat/usage" in paths
    assert "/api/v1/admin/chat/limits/impact" in paths
    assert "/api/v1/admin/chat/limits/reset-all" in paths

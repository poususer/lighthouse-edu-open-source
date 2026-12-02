import pytest

from app.modules.notification import repository


@pytest.fixture(autouse=True)
def notification_schema(db_engine):
    repository.metadata.create_all(db_engine)

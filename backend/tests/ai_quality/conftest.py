import pytest

from app.modules.ai_answer_cache.models import metadata as cache_metadata
from app.modules.ai_action.models import metadata as action_metadata
from app.modules.ai_quality.models import metadata as quality_metadata
from app.modules.chat import repository as chat_repository


@pytest.fixture(autouse=True)
def quality_schema(db_engine):
    chat_repository.chat_session.create(db_engine, checkfirst=True)
    chat_repository.chat_message.create(db_engine, checkfirst=True)
    action_metadata.create_all(db_engine)
    quality_metadata.create_all(db_engine)
    cache_metadata.create_all(db_engine)

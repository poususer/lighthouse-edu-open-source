from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore", env_ignore_empty=True)

    db_dsn: str = ""
    migrations_dir: str = "/srv/migrations"
    migration_strategy: str = "auto"
    nl2sql_dsn: str = ""
    jwt_secret: str = ""
    ai_service_token: str = ""
    dify_base_url: str = ""
    dify_app_key_customer: str = ""
    dify_app_key_student: str = ""
    dify_app_key_employee: str = ""
    dify_app_key_profile: str = ""
    dify_app_key_material_template: str = ""
    dify_app_key_deadline_template: str = ""
    dify_app_key_query: str = ""
    dify_app_key_report: str = ""
    dify_app_key_contract: str = ""
    dify_app_key_draft: str = ""
    upload_dir: str = "uploads"
    bootstrap_admin_username: str = "admin"
    bootstrap_admin_password: str = ""
    bootstrap_admin_name: str = "系统管理员"
    seed_default_password: str = ""
    chat_window_max_turns: int = 6
    chat_visitor_daily_turns: int = 12
    chat_student_daily_turns: int = 30
    chat_staff_daily_turns: int = 60
    ai_answer_cache_ttl_seconds: int = 7 * 24 * 60 * 60
    web_origin: str = "http://localhost:13000"
    log_level: str = "INFO"


@lru_cache
def get_settings() -> Settings:
    return Settings()

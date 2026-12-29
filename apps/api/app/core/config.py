from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    env: str = "dev"
    api_base_url: str = "http://localhost:8000"
    frontend_origin: str = "http://localhost:5173"
    log_level: str = "INFO"
    sentry_dsn: str = ""
    sentry_traces_sample_rate: float = 0.0

    secret_key: str = "change-me-in-production"
    access_token_ttl: int = 900
    refresh_token_ttl: int = 2592000

    database_url: str = (
        "postgresql+asyncpg://myjobportal:myjobportal_dev@localhost:15432/myjobportal"
    )
    database_url_read: str | None = None  # read replica URL; defaults to database_url if not set
    # When set, writes route through PgBouncer instead of database_url.
    pgbouncer_dsn: str | None = None  # e.g. postgresql+psycopg://user:pass@pgbouncer:5432/db
    redis_url: str = "redis://localhost:6379/0"

    s3_endpoint: str = "http://localhost:9000"
    s3_bucket: str = "myjobportal"
    s3_region: str = "us-east-1"
    s3_access_key: str = "minioadmin"
    s3_secret_key: str = "minioadmin_dev"
    signed_url_ttl: int = 900

    arq_max_tries: int = 3
    worker_queues: str = "high,default,low,agent"
    worker_concurrency: int = 8
    agent_worker_concurrency: int = 2
    batch_max_items: int = 25
    batch_hard_cap: int = 50

    # Usage quotas and cost governance (F-GEN-08, F-BATCH-05, F-ADM-03).
    # Positive values are global defaults; an admin override can raise,
    # lower, or null (unlimited) them per user, and a default <= 0 disables.
    monthly_generation_limit: int = 200
    monthly_application_limit: int = 300
    daily_batch_limit: int = 50
    monthly_budget_usd: float = 50.0
    quota_warning_threshold: float = 0.8

    # Async memory export (F-MEM-04): days a finished export stays
    # downloadable; <= 0 means downloads never expire.
    memory_export_retention_days: int = 7

    # Data archive lifecycle (F-PHASE3-07): archived rows stay queryable for
    # this long before purge_archive removes them (default ~7 years).
    archive_retention_days: int = 2555

    # Break-glass user-memory access (F-ADM-07): default/max grant TTL.
    break_glass_ttl_minutes: int = 60
    break_glass_max_ttl_minutes: int = 1440

    feature_auto_apply: bool = False
    feature_browser_worker: bool = False
    browser_worker_timeout_seconds: int = 120
    feature_account_creation: bool = False
    feature_saved_search_alerts: bool = True
    feature_agent_memory: bool = True
    feature_new_sources: bool = False
    feature_prompt_variants: bool = False

    # Email / notifications (F-NOTIF-03/04). Defaults target local Mailpit.
    smtp_host: str = "localhost"
    smtp_port: int = 1025
    smtp_username: str = ""
    smtp_password: str = ""
    smtp_from: str = "MyJobPortal <noreply@myjobportal.local>"
    smtp_use_tls: bool = False
    smtp_use_ssl: bool = False
    notification_digest_hour_utc: int = 8

    # Secrets vault + portal session reuse (F-PORT-06 / F-PLAT-08).
    # local_dev is the only wired provider; aws_kms/vault providers fail closed.
    vault_provider: str = "local_dev"
    vault_key_id: str = "local-dev-v1"
    vault_local_key: str = ""
    vault_data_dir: str = ""
    portal_session_ttl_seconds: int = 3600

    # Billing webhook receiver (Phase 4): empty = fail closed (503).
    billing_webhook_secret: str = ""

    # RLS app-role cutover (F-MEM-05): when DATABASE_URL_APP is set the API
    # connects as the non-owner myjobportal_app role. RLS_FORCE must match
    # the FORCE ROW LEVEL SECURITY state applied by migration phase5_002;
    # enabling the DSN without FORCE is safe (policies still apply).
    database_url_app: str | None = None
    rls_force: bool = False

    # LLM gateway + embeddings (provider-agnostic; LLD §10). Empty keys keep
    # every LLM path off and the deterministic fallbacks in charge;
    # FEATURE_LLM_* are explicit kill switches over the keys-set default.
    llm_primary: str = "openai"
    llm_fallback: str = "anthropic"
    openai_api_key: str = ""
    anthropic_api_key: str = ""
    openai_base_url: str = "https://api.openai.com/v1"
    anthropic_base_url: str = "https://api.anthropic.com/v1"
    llm_chat_model: str = "gpt-4o-mini"
    llm_strong_model: str = "gpt-4o-mini"
    anthropic_chat_model: str = "claude-haiku-4-5"
    anthropic_strong_model: str = "claude-sonnet-4-5"
    llm_timeout_seconds: float = 30.0
    feature_llm_parse: bool = True
    feature_llm_rerank: bool = True
    feature_llm_agent: bool = True
    embedding_provider: str = "openai"
    embedding_model: str = "text-embedding-3-small"
    embedding_dim: int = 1536
    feature_embeddings: bool = True
    hybrid_recall_limit: int = 200
    hybrid_vector_weight: float = 0.35

    # Global de-identified preference aggregates (F-MEM-03 tail): opt-in via
    # the memory_learning consent; scalar dimensions only, k-anonymity
    # thresholded, blended into scoring capped at ±3 points.
    feature_global_preferences: bool = True
    global_preference_min_users: int = 5
    global_preference_cap_points: float = 3.0


@lru_cache
def get_settings() -> Settings:
    return Settings()

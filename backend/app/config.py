from pydantic_settings import BaseSettings, SettingsConfigDict
class Settings(BaseSettings):
    database_url: str
    sync_database_url: str
    redis_url: str
    rabbitmq_url: str
    jwt_secret: str
    jwt_refresh_secret: str
    cors_origins: str='http://localhost:5173'
    debug: bool=True
    allowed_hosts: str='parts.mobinatec.ir,localhost,127.0.0.1'
    access_minutes: int=30
    refresh_days: int=14
    model_config=SettingsConfigDict(env_file='.env', extra='ignore')
settings=Settings()

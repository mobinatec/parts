from pydantic_settings import BaseSettings, SettingsConfigDict

class Settings(BaseSettings):
    model_config=SettingsConfigDict(env_file=".env",extra="ignore")
    database_url:str
    integration_secret:str
    finance_admin_token:str
    allowed_origins:str="https://finance.partstator.ir,https://partstator.ir"
    service_name:str="Statour Finance"
    environment:str="production"

settings=Settings()

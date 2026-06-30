from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    LLM_PROVIDER: str ="openai"
    LLM_MODEL: str
    LLM_API_KEY: str
    LLM_MAX_TOKENS: int = 2000
    LLM_TEMPERATURE:int=0
    LLM_PRESENCE_MODEL: str = "gpt-5-mini"
    LLM_PRESENCE_ENABLED: bool = True
    MODEL_VERSION: str = "kpp-poc-0.1"
    DEBUG: bool = False

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )


RECENCY_THRESHOLDS: dict[str, int] = {
    "economic_buyer": 7,
    "champion": 5,
    "decision_maker": 10,
}

REQUIRED_ROLES: list[str] = ["economic_buyer", "champion", "decision_maker"]

settings = Settings()

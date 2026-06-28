from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    LLM_PROVIDER: str ="openai"
    LLM_MODEL: str
    LLM_API_KEY: str
    LLM_MAX_TOKENS: int = 1000
    LLM_TEMPERATURE:int=0
    MODEL_VERSION: str = "kpp-poc-0.1"
    DEBUG: bool = True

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

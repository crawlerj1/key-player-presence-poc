import io
from pathlib import Path
from typing import Any, Type

from agno.agent import Agent
from agno.media import Image as AgnoImage
from pydantic import BaseModel

from app.config import settings
from app.logger import logger

MODULE_FILE = Path(__file__).name


class BaseService:
    """
    Shared utilities available to all service classes.
    Currently provides: signed-URL image download.
    """
    @staticmethod
    async def agno_llm_caller(
        provider:      str,
        llm_model:     str,
        api_key:       str,
        system_prompt: str,
        user_prompt:   str,
        output_schema: Type[BaseModel],
        max_token:int | None = None,
        
    ) -> BaseModel | None:
        try:
            model = BaseService._build_agno_model(
                provider=provider,
                llm_model=llm_model,
                api_key=api_key,
                max_token=max_token
            )
            agent = Agent(
                model=model,
                instructions=system_prompt,
                markdown=False,
                debug_mode=settings.DEBUG,

            )
           
            result = await agent.arun(
                input=user_prompt,
 
                output_schema=output_schema,
            )

            if result.content is None:
                logger.info(
                    {
                        "msg":   "agno_llm_caller: empty response",
                        "data":  {
                            "provider": provider,
                            "model": llm_model,
                            "schema": output_schema.__name__,
                        },
                    }
                )
                return None

            logger.info(
                {
                    "msg":  "agno_llm_caller: success",
                    "data": {
                        "provider": provider,
                        "model": llm_model,
                        "schema": output_schema.__name__,
                    },
                }
            )

            return result.content

        except Exception as err:
            logger.error(
                {
                    "msg":  "agno_llm_caller: failed",
                    "err":  err if isinstance(err, Exception) else Exception(str(err)),
                    "code": "AGNO_LLM_CALLER_FAILED",
                    "data": {
                        "provider": provider,
                        "model": llm_model,
                        "schema": output_schema.__name__,
                    },
                }
            )
            return None

    @staticmethod
    def _build_agno_model(
        provider: str,
        llm_model: str,
        api_key: str,
        max_token:int| None=None
    ) -> Any:
        provider_name = provider.strip().lower()

        if provider_name == "anthropic":
            from agno.models.anthropic import Claude

            return Claude(id=llm_model, api_key=api_key, max_tokens=max_token,temperature=settings.LLM_TEMPERATURE)

        if provider_name == "openai":
            from agno.models.openai import OpenAIChat

            return OpenAIChat(id=llm_model, api_key=api_key, max_completion_tokens=max_token)

        if provider_name in {"google", "gemini"}:
            from agno.models.google import Gemini

            return Gemini(id=llm_model, api_key=api_key, max_tokens=max_token)

        raise ValueError(f"Unsupported LLM provider for AI stage: {provider}")

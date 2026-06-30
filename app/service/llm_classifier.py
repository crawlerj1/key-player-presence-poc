from datetime import datetime

from app.config import settings
from app.helpers.baseService import BaseService
from app.helpers.prompts import build_system_prompt, build_user_prompt
from app.logger import logger
from app.schema import EvidenceEntry, KeyPlayer, LLMClassificationResult


async def classify_contact(
    crm_context:str,
    contact_ref: str,
    transcript_segments: list[dict],
    email_bodies: list[dict],
    evaluation_date: datetime,
) -> KeyPlayer | None:
    """
    THE ONE LLM CALL in the entire pipeline.
    Calls BaseService.agno_llm_caller with LLMClassificationResult as output_schema.
    """
    try:
        logger.info(
            {
                "msg": "llm_classifier: starting",
                "data": {
                    "crm_context":crm_context,
                    "contact_ref": contact_ref,
                    "segment_count": len(transcript_segments),
                    "email_count": len(email_bodies),
                },
            }
        )

        system_prompt = build_system_prompt()
        user_prompt = build_user_prompt(crm_context,contact_ref, transcript_segments, email_bodies)

        result: LLMClassificationResult | None = await BaseService.agno_llm_caller(
            provider=settings.LLM_PROVIDER,
            llm_model=settings.LLM_MODEL,
            api_key=settings.LLM_API_KEY,
            system_prompt=system_prompt,
            user_prompt=user_prompt,
            output_schema=LLMClassificationResult,
            max_token=settings.LLM_MAX_TOKENS,
        )

        if result is None:
            logger.warning(
                {
                    "msg": "llm_classifier: no result",
                    "data": {"contact_ref": contact_ref},
                }
            )
            return None

        logger.info(
            {
                "msg": "llm_classifier: result",
                "data": {
                    "contact_ref": contact_ref,
                    "role": result.role,
                    "confidence": result.confidence,
                },
            }
        )

        if result.role == "unknown":
            return None

        if result.confidence < 0.30:
            return None


        evidence_pool = sorted(
            [
                ("transcript", seg["segment_ref"], seg["timestamp"], seg.get("text", ""))
                for seg in transcript_segments
            ]
            + [
                ("email", msg["message_ref"], msg["timestamp"], msg.get("body", ""))
                for msg in email_bodies
            ],
            key=lambda item: item[2],
        )

        def _best_match(phrase: str) -> tuple[str, str, datetime]:
            phrase_words = set(phrase.lower().split())
            best_item = None
            best_score = -1
            for source_system, event_ref, timestamp, text in evidence_pool:
                score = len(phrase_words & set(text.lower().split()))
                if score > best_score:
                    best_score = score
                    best_item = (source_system, event_ref, timestamp)
            return best_item

        evidence = [
            EvidenceEntry(
                source_system=match[0],
                event_ref=match[1],
                timestamp=match[2],
                summary=phrase,
            )
            for phrase in result.evidence_phrases
            for match in [_best_match(phrase)]
        ]

        return KeyPlayer(
            role=result.role,
            contact_ref=contact_ref,
            role_source="inferred",
            confidence=result.confidence,
            budget_authority_known=result.budget_authority_known,
            evidence=evidence,
        )

    except Exception as err:
        logger.error(
            {
                "msg": "llm_classifier: failed",
                "err": err,
                "code": "LLM_CLASSIFIER_FAILED",
                "data": {"contact_ref": contact_ref},
            }
        )
        return None

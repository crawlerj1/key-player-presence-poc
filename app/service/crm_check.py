from datetime import datetime

from app.logger import logger
from app.schema import EvidenceEntry, KeyPlayer, RoleEnum

_VALID_ROLES: set[str] = set(RoleEnum.__args__)


def run_crm_check(
    contacts: list[dict],
    evaluation_date: datetime,
) -> list[KeyPlayer]:
    """
    For every contact whose CRM role field is non-null and non-empty,
    return a KeyPlayer with role_source='crm'. Contacts with null role
    are passed downstream to the inference path.
    """
    try:
        key_players: list[KeyPlayer] = []

        for contact in contacts:
            contact_ref = contact["contact_ref"]
            raw_role = contact.get("role")

            if not raw_role:
                continue

            role = raw_role.strip().lower().replace(" ", "_")

            if role not in _VALID_ROLES:
                logger.warning(
                    {
                        "msg": "crm_check: unrecognised role value",
                        "data": {"contact_ref": contact_ref},
                    }
                )
                continue

            evidence = EvidenceEntry(
                source_system="crm",
                event_ref=f"crm-contact-{contact_ref}",
                timestamp=evaluation_date,
                summary=f"Contact is assigned the {role} role in the CRM.",
            )

            key_players.append(
                KeyPlayer(
                    role=role,
                    contact_ref=contact_ref,
                    role_source="crm",
                    confidence=0.98,
                    budget_authority_known=True,
                    evidence=[evidence],
                )
            )

            logger.info(
                {
                    "msg": "crm_check: role found",
                    "data": {"contact_ref": contact_ref, "role": role},
                }
            )

        return key_players

    except Exception as err:
        logger.error(
            {
                "msg": "crm_check: failed",
                "err": err,
                "code": "CRM_CHECK_FAILED",
            }
        )
        return []

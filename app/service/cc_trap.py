from app.logger import logger


def is_real_relationship(
    contact_ref: str,
    threads: list[dict],
) -> bool:
    """
    Returns True if the contact has a real relationship — i.e., at least
    one message in any thread was sent TO or FROM this contact (not only CC).
    A contact that only appears in CC is a CC-Trap.
    """
    try:
        for thread in threads:
            for message in thread["messages"]:
                if contact_ref == message["sender_ref"]:
                    logger.debug(
                        {
                            "msg": "cc_trap: relationship check",
                            "data": {"contact_ref": contact_ref, "real_relationship": True},
                        }
                    )
                    return True
                if contact_ref in message["to_refs"]:
                    logger.debug(
                        {
                            "msg": "cc_trap: relationship check",
                            "data": {"contact_ref": contact_ref, "real_relationship": True},
                        }
                    )
                    return True

        logger.debug(
            {
                "msg": "cc_trap: relationship check",
                "data": {"contact_ref": contact_ref, "real_relationship": False},
            }
        )
        return False

    except Exception as err:
        logger.error(
            {
                "msg": "cc_trap: failed",
                "err": err,
                "code": "CC_TRAP_FAILED",
                "data": {"contact_ref": contact_ref},
            }
        )
        return False

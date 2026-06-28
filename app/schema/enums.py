from typing import Literal

RoleEnum = Literal["economic_buyer", "champion", "decision_maker"]
RoleSourceEnum = Literal["crm", "inferred"]
StateEnum = Literal["present", "at_risk", "absent"]
AbsencePatternEnum = Literal[
    "absent_entirely", "invited_never_joins", "engagement_declining", "last_touch_decayed"
]
SourceSystemEnum = Literal["crm", "calendar", "email", "transcript"]

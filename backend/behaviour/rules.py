"""Fixed consequence rules for behaviour cards."""

CARD_YELLOW = "yellow"
CARD_RED = "red"
CARD_TYPES = ((CARD_YELLOW, "Yellow Card"), (CARD_RED, "Red Card"))

LEVEL_LABELS = {
    1: "Minor in-session",
    2: "Major in-session",
    3: "Community anti-social",
    4: "Justice contact",
}

LEVEL_DESCRIPTIONS = {
    1: "Low-level disruption, phone distraction or minor bad behaviour.",
    2: "Verbal aggression, minor equipment damage or a second yellow card today.",
    3: "Vandalism, community or school disturbance, or off-site anti-social behaviour.",
    4: "Police involvement, caution, arrest or court appearance.",
}

RESTRICTION_SESSION = "session_cooldown"
RESTRICTION_RESTORATIVE = "restorative_lock"
RESTRICTION_MAINTENANCE = "maintenance_pause"
RESTRICTION_LABELS = {
    RESTRICTION_SESSION: "Session cooldown",
    RESTRICTION_RESTORATIVE: "Restorative lock",
    RESTRICTION_MAINTENANCE: "Maintenance pause",
}
RESTRICTION_PRIORITY = {
    RESTRICTION_SESSION: 1,
    RESTRICTION_RESTORATIVE: 2,
    RESTRICTION_MAINTENANCE: 3,
}
RESTRICTION_MESSAGES = {
    RESTRICTION_SESSION: (
        "Your account is paused for today's session. It unlocks when the "
        "session ends."
    ),
    RESTRICTION_RESTORATIVE: (
        "You need to complete a 1-to-1 with a youth worker."
    ),
    RESTRICTION_MAINTENANCE: (
        "Your account is paused until you complete a 1-to-1 with a youth worker."
    ),
}
FROZEN_RESTRICTIONS = {RESTRICTION_MAINTENANCE}

# Level 1 is a warning. Levels 2-4 reset the streak and multiplier, reverse
# today's attendance award and apply a restriction.
LEVEL_RULES = {
    1: {
        "reset": False,
        "restriction": None,
        "required_restorative": False,
        "label": "Warning only",
    },
    2: {
        "reset": True,
        "restriction": RESTRICTION_SESSION,
        "required_restorative": False,
        "label": "Session cooldown",
    },
    3: {
        "reset": True,
        "restriction": RESTRICTION_RESTORATIVE,
        "required_restorative": True,
        "label": "Restorative lock",
    },
    4: {
        "reset": True,
        "restriction": RESTRICTION_MAINTENANCE,
        "required_restorative": True,
        "label": "Maintenance pause",
    },
}

SEED_CATEGORIES = [
    (1, "low_level_disruption", "Low-level disruption"),
    (1, "phone_distraction", "Phone distraction"),
    (1, "minor_behaviour", "Minor bad behaviour"),
    (2, "verbal_aggression", "Verbal aggression"),
    (2, "equipment_damage", "Minor equipment damage"),
    (2, "other_major", "Other major in-session incident"),
    (3, "vandalism", "Vandalism"),
    (3, "community_disturbance", "Community or school disturbance"),
    (3, "antisocial_offsite", "Off-site anti-social behaviour"),
    (3, "other_community", "Other community incident"),
    (4, "police_contact", "Police involvement"),
    (4, "caution", "Caution"),
    (4, "arrest", "Arrest"),
    (4, "court", "Court appearance"),
]

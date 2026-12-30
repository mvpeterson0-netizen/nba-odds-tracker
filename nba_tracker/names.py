"""Player-name cleanup, with no imports from the rest of the package so any module can use it."""

import re

# PropLine can tag a player's team onto the name ("Ace Buckner (CLEM)"); box scores and rosters never do.
TEAM_TAG = re.compile(r"\s*\([A-Z][A-Z&.'\- ]{1,7}\)\s*$")


def clean_player(n: str) -> str:
    return TEAM_TAG.sub("", str(n or ""))

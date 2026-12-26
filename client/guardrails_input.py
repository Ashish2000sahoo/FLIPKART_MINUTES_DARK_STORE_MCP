from __future__ import annotations

import re
from client.auth_tokens import STORE_MANAGERS

OTHER_STORE_KEYWORDS = {
    1: ("pimpri", "411018", "rahul deshmukh", "store 1", "store_id = 1"),
    2: ("hinjewadi", "411057", "sneha kulkarni", "store 2", "store_id = 2"),
    3: ("koramangala", "bengaluru", "560034", "arjun reddy", "store 3", "store_id = 3"),
    4: ("andheri", "mumbai", "400053", "priya nair", "store 4", "store_id = 4"),
    5: ("gachibowli", "hyderabad", "500032", "imran khan", "store 5", "store_id = 5"),
    6: ("saket", "delhi", "110017", "neha sharma", "store 6", "store_id = 6"),
}


def check_cross_store_intent(user_text: str, active_store_id: int) -> str | None:
    """Return a refusal message if the prompt explicitly requests another store's data."""
    lower = user_text.lower()

    if re.search(r"\b(all stores|other stores|every store|compare stores|across stores)\b", lower):
        return (
            "Access restricted: Your store manager account is scoped strictly to your assigned dark store. "
            "Cross-store or network-wide comparisons require a Regional Operations role."
        )

    for sid, keywords in OTHER_STORE_KEYWORDS.items():
        if sid == active_store_id:
            continue
        if any(kw in lower for kw in keywords):
            target = next(m["store_name"] for m in STORE_MANAGERS if m["store_id"] == sid)
            return (
                f"Access denied: You are not authorized to query or analyze data for **{target}**. "
                "Your session is isolated to your assigned store via Row-Level Security."
            )
    return None
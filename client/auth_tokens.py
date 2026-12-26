from __future__ import annotations

import os
from datetime import datetime, timedelta, timezone
from typing import Any

import jwt

STORE_MANAGERS: list[dict[str, Any]] = [
    {"store_id": 1, "store_name": "FK Minutes - Pimpri", "city": "Pune", "manager_name": "Rahul Deshmukh"},
    {"store_id": 2, "store_name": "FK Minutes - Hinjewadi", "city": "Pune", "manager_name": "Sneha Kulkarni"},
    {"store_id": 3, "store_name": "FK Minutes - Koramangala", "city": "Bengaluru", "manager_name": "Arjun Reddy"},
    {"store_id": 4, "store_name": "FK Minutes - Andheri West", "city": "Mumbai", "manager_name": "Priya Nair"},
    {"store_id": 5, "store_name": "FK Minutes - Gachibowli", "city": "Hyderabad", "manager_name": "Imran Khan"},
    {"store_id": 6, "store_name": "FK Minutes - Saket", "city": "Delhi", "manager_name": "Neha Sharma"},
]


def mint_manager_jwt(manager: dict[str, Any]) -> str:
    secret = os.environ["JWT_SECRET_KEY"]
    algo = os.getenv("JWT_ALGORITHM", "HS256")
    exp_mins = int(os.getenv("JWT_EXPIRE_MINUTES", "480"))
    now = datetime.now(timezone.utc)
    payload = {
        "sub": f"manager_{manager['store_id']}",
        "store_id": manager["store_id"],
        "store_name": manager["store_name"],
        "manager_name": manager["manager_name"],
        "role": "store_manager",
        "iat": now,
        "exp": now + timedelta(minutes=exp_mins),
    }
    return jwt.encode(payload, secret, algorithm=algo)
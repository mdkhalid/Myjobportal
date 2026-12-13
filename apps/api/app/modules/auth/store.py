from dataclasses import dataclass
from datetime import datetime, timezone


@dataclass
class UserRecord:
    id: str
    email: str
    password_hash: str
    full_name: str
    role: str = "user"
    email_verified_at: datetime | None = None
    created_at: datetime | None = None


@dataclass
class RefreshRecord:
    token: str
    user_id: str
    family_id: str
    expires_at: datetime
    revoked: bool = False


class InMemoryStore:
    """Phase 0 stand-in; replaced by Postgres repositories in Phase 1."""

    def __init__(self) -> None:
        self.users: dict[str, UserRecord] = {}
        self.users_by_email: dict[str, str] = {}
        self.refresh_tokens: dict[str, RefreshRecord] = {}
        self._next_id = 1

    def create_user(self, email: str, password_hash: str, full_name: str) -> UserRecord:
        user_id = f"user-{self._next_id}"
        self._next_id += 1
        user = UserRecord(
            id=user_id,
            email=email.lower(),
            password_hash=password_hash,
            full_name=full_name,
            created_at=datetime.now(timezone.utc),
        )
        self.users[user_id] = user
        self.users_by_email[email.lower()] = user_id
        return user

    def get_by_email(self, email: str) -> UserRecord | None:
        user_id = self.users_by_email.get(email.lower())
        return self.users.get(user_id) if user_id else None


store = InMemoryStore()

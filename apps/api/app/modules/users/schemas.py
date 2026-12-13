from typing import Any

from app.modules.auth.schemas import UserOut


class MeOut(UserOut):
    profile: dict[str, Any] | None = None

"""Native users/access page data, separate from compatibility mutation contracts."""

from typing import Any

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from grocy.compatibility.lessql import query_parameters
from grocy.compatibility.php import filter_int, loose_equals
from grocy.core.actor import Actor
from grocy.core.config import OPEN_MODES, get_settings
from grocy.core.errors import NotFoundError
from grocy.core.php_values import truthy
from grocy.domains.custom_data import service as custom_data


class UsersPresentation:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def _rows(
        self, sql: str, parameters: dict[str, Any] | None = None
    ) -> list[dict[str, Any]]:
        result = await self.session.execute(text(sql), parameters or {})
        return [dict(row) for row in result.mappings()]

    async def _user(self, user_id: str) -> dict[str, Any]:
        users = await self._rows("SELECT * FROM users_dto WHERE id=:id", {"id": user_id})
        if not users:
            raise NotFoundError("User not found")
        return users[0]

    @staticmethod
    def _flags() -> dict[str, bool]:
        settings = get_settings()
        # The application has no embedded-install mode. DISABLE_AUTH retains its PHP truthiness.
        hidden = truthy(settings.disable_auth)
        external = (
            settings.auth_mode in {"ldap", "reverse-proxy"}
            and settings.mode not in OPEN_MODES
            and not hidden
        )
        return {
            "externally_managed_authentication": external,
            "password_controls": not hidden and not external,
            "hidden_password": hidden,
        }

    async def overview(self, actor: Actor) -> dict[str, Any]:
        actor.require("USERS_READ")
        flags = self._flags()
        return {
            "users": await self._rows("SELECT * FROM users_dto ORDER BY username"),
            "fields": await custom_data.fields(self.session, "users"),
            "values": await custom_data.value_rows(self.session, "users"),
            "current_user_id": actor.user_id,
            "externally_managed_authentication": flags["externally_managed_authentication"],
            "show_permissions": not flags["hidden_password"],
        }

    async def form(self, actor: Actor, user_id: str | None) -> dict[str, Any]:
        actor.require(
            "USERS_CREATE"
            if user_id is None
            else "USERS_EDIT_SELF"
            if loose_equals(user_id, actor.user_id)
            else "USERS_EDIT"
        )
        user = None if user_id is None else await self._user(user_id)
        return {
            "user": user,
            "fields": await custom_data.fields(self.session, "users"),
            "values": {}
            if user is None
            else await custom_data.values(self.session, "users", user["id"]),
            "current_user_id": actor.user_id,
            **self._flags(),
        }

    async def permissions(self, actor: Actor, user_id: str) -> dict[str, Any]:
        actor.require("USERS_READ")
        return {
            "user": await self._user(user_id),
            "permissions": await self._rows(
                "SELECT * FROM uihelper_user_permissions WHERE user_id=:id", {"id": user_id}
            ),
            "current_user_id": actor.user_id,
        }

    async def keys(self, actor: Actor, query: bytes) -> dict[str, Any]:
        raw = query_parameters(query).get("key")
        accepted = filter_int(raw) if isinstance(raw, str) else None
        return {
            "keys": await self._rows(
                "SELECT * FROM api_keys" + ("" if actor.is_admin else " WHERE user_id=:id"),
                {"id": actor.user_id},
            ),
            "users": await self._rows("SELECT * FROM users_dto"),
            "selected_key_id": raw if accepted else -1,
        }

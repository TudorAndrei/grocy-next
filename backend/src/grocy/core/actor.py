from dataclasses import dataclass

from grocy.core.errors import GrocyError


class PermissionDenied(GrocyError):
    def __init__(self, permission: str) -> None:
        super().__init__("Permission denied", status_code=403, code="forbidden")
        self.permission = permission

    @property
    def grocy_message(self) -> str:
        """The text of Grocy's PermissionMissingException."""
        return f"Permission missing: {self.permission}"


@dataclass(frozen=True, slots=True)
class Actor:
    user_id: int
    username: str
    api_key: str | None = None
    is_admin: bool = True
    permissions: frozenset[str] = frozenset()

    def require(self, permission: str) -> None:
        """Pass for an empty permission, an administrator, or a granted permission."""
        if permission and not self.is_admin and permission not in self.permissions:
            raise PermissionDenied(permission)

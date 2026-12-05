"""The permission that each API request needs, as one ordered rule table."""

from collections.abc import Callable, Iterable
from dataclasses import dataclass

from starlette.requests import HTTPConnection

from grocy.compatibility.php import loose_equals, php_error
from grocy.core.actor import Actor
from grocy.core.errors import GrocyError
from grocy.core.request_context import api_path

_READ_METHODS = frozenset({"GET", "HEAD", "OPTIONS"})


@dataclass(frozen=True, slots=True)
class _Target:
    path: str
    action: str
    method: str
    user_id: int | None

    @property
    def write(self) -> bool:
        return self.method not in _READ_METHODS

    @property
    def legacy(self) -> bool:
        return not self.path.startswith("v2/")

    @property
    def entity(self) -> str:
        return self.path.split("/")[1]


def _json_400(message: str) -> GrocyError:
    return GrocyError(message, code=None)


def _json_403(message: str) -> GrocyError:
    return GrocyError(message, status_code=403, code=None)


@dataclass(frozen=True, slots=True)
class _Rule:
    """A rule matches when every condition that it sets is true. The first match wins."""

    permission: str
    prefixes: tuple[str, ...] = ()
    path: str | None = None
    contains: str | None = None
    actions: frozenset[str] | None = None
    entities: frozenset[str] | None = None
    methods: frozenset[str] | None = None
    write: bool | None = None
    legacy: bool | None = None
    when: Callable[[_Target], bool] | None = None
    # The upstream controller catches PermissionMissingException and answers with JSON.
    denied: Callable[[str], GrocyError] | None = None

    def matches(self, target: _Target) -> bool:
        return (
            (not self.prefixes or target.path.startswith(self.prefixes))
            and (self.path is None or target.path == self.path)
            and (self.contains is None or self.contains in target.path)
            and (self.actions is None or target.action in self.actions)
            and (
                self.entities is None
                or (target.path.startswith("objects/") and target.entity in self.entities)
            )
            and (self.methods is None or target.method in self.methods)
            and (self.write is None or target.write == self.write)
            and (self.legacy is None or target.legacy == self.legacy)
            and (self.when is None or self.when(target))
        )


def _rule(
    permission: str,
    *prefixes: str,
    path: str | None = None,
    contains: str | None = None,
    actions: Iterable[str] | None = None,
    entities: Iterable[str] | None = None,
    methods: Iterable[str] | None = None,
    write: bool | None = None,
    legacy: bool | None = None,
    when: Callable[[_Target], bool] | None = None,
    denied: Callable[[str], GrocyError] | None = None,
) -> _Rule:
    def values(items: Iterable[str] | None) -> frozenset[str] | None:
        return None if items is None else frozenset(items)

    return _Rule(
        permission,
        prefixes,
        path,
        contains,
        values(actions),
        values(entities),
        values(methods),
        write,
        legacy,
        when,
        denied,
    )


_SHOPPING_LISTS = ("shopping_list", "shopping_lists")
_OBJECT_GROUPS = {
    "RECIPES_MEALPLAN": ("meal_plan", "meal_plan_sections"),
    "RECIPES": ("recipes", "recipes_pos", "recipes_nestings"),
    "CHORES": ("chores", "chores_log"),
    "TASKS": ("tasks", "task_categories"),
    "BATTERIES": ("batteries", "battery_charge_cycles"),
    "EQUIPMENT": ("equipment",),
    "SHOPPINGLIST": _SHOPPING_LISTS,
}

_RULES: tuple[_Rule, ...] = (
    _rule("", "v2/mcp", "v2/files/", "v2/user/settings", "user/settings", "files/", "system"),
    _rule("", path="user"),
    _rule("ADMIN", "v2/api-keys"),
    _rule("ADMIN", "users", actions={"permissions"}, denied=_json_403),
    _rule("USERS_READ", "users", write=False),
    _rule("USERS_CREATE", "users", methods={"POST"}),
    _rule(
        "USERS_EDIT_SELF",
        "users",
        methods={"PUT"},
        when=lambda target: loose_equals(target.action, target.user_id),
    ),
    _rule("USERS_EDIT", "users"),
    # Grocy reads need no permission, except product lookups that can create products.
    _rule("MASTER_DATA_EDIT", contains="/external-lookup/", legacy=True),
    _rule("", legacy=True, write=False),
    _rule("", "recipes/", actions={"copy"}, legacy=True),
    _rule("", "chores/", actions={"calculate-next-assignments"}, legacy=True),
    _rule("MASTER_DATA_EDIT", "chores/", contains="/merge/", legacy=True),
    _rule(
        "CHORE_TRACK_EXECUTION",
        "chores/",
        actions={"execute"},
        write=True,
        denied=_json_400,
    ),
    _rule("CHORE_UNDO_EXECUTION", "chores/", actions={"undo"}, write=True, denied=_json_400),
    _rule("BATTERIES_TRACK_CHARGE_CYCLE", "batteries/", actions={"charge"}, write=True),
    _rule("BATTERIES_UNDO_CHARGE_CYCLE", "batteries/", actions={"undo"}, write=True),
    _rule("TASKS_MARK_COMPLETED", "tasks/", actions={"complete"}, write=True),
    _rule("TASKS_UNDO_EXECUTION", "tasks/", actions={"undo"}, write=True),
    _rule("STOCK_CONSUME", "recipes/", "v2/recipes/", actions={"consume"}, write=True),
    _rule(
        "SHOPPINGLIST_ITEMS_ADD",
        "recipes/",
        "v2/recipes/",
        actions={"add-not-fulfilled-products-to-shoppinglist"},
        write=True,
    ),
    _rule("SHOPPINGLIST_ITEMS_DELETE", "stock/shoppinglist", actions={"clear", "remove-product"}),
    _rule("SHOPPINGLIST_ITEMS_ADD", "stock/shoppinglist"),
    _rule("SHOPPINGLIST", "v2/shopping"),
    _rule("STOCK_EDIT", "stock", actions={"undo"}, write=True),
    _rule("STOCK_EDIT", "stock/entry/", write=True),
    _rule("STOCK_EDIT", "stock", contains="/merge/", write=True),
    _rule("STOCK_PURCHASE", "stock", actions={"add"}, write=True),
    _rule("STOCK_CONSUME", "stock", actions={"consume"}, write=True),
    _rule("STOCK_OPEN", "stock", actions={"open"}, write=True),
    _rule("STOCK_INVENTORY", "stock", actions={"inventory"}, write=True),
    _rule("STOCK_TRANSFER", "stock", actions={"transfer"}, write=True),
    _rule("STOCK", "stock"),
    _rule("MASTER_DATA_EDIT", "chores/", actions={"reschedule"}),
    _rule("STOCK", contains="nutrition", write=False),
    _rule("STOCK", contains="nutrition", actions={"proposals"}),
    _rule("MASTER_DATA_EDIT", contains="nutrition"),
    _rule("RECIPES_MEALPLAN", contains="meal-plan"),
    # Native DeleteObject allows API-key deletion. Add and Edit check master-data access
    # before they reject this NoEdit entity.
    _rule("", entities={"api_keys"}, methods={"DELETE"}),
    _rule("MASTER_DATA_EDIT", entities={"api_keys"}),
    _rule("", entities={"permission_hierarchy"}),
    _rule("SHOPPINGLIST_ITEMS_DELETE", entities=_SHOPPING_LISTS, methods={"DELETE"}),
    _rule("SHOPPINGLIST_ITEMS_ADD", entities=_SHOPPING_LISTS, write=True),
    _rule(
        "MASTER_DATA_EDIT",
        entities={"chores", "batteries", "tasks", "task_categories", "meal_plan_sections"},
        write=True,
    ),
    *(_rule(permission, entities=entities) for permission, entities in _OBJECT_GROUPS.items()),
    _rule("MASTER_DATA_EDIT", "objects/", write=True),
    _rule("STOCK", "objects/"),
    _rule("RECIPES", "recipes", "v2/recipes"),
    _rule("CHORES", "chores"),
    _rule("TASKS", "tasks"),
    _rule("BATTERIES", "batteries"),
    _rule("CALENDAR", "calendar"),
    _rule("MASTER_DATA_EDIT", write=True),
    _rule("STOCK"),
)


def _target(request: HTTPConnection, user_id: int | None) -> _Target:
    path = api_path(request).removeprefix("/api/")
    return _Target(path, path.rsplit("/", 1)[-1], request.scope["method"], user_id)


def _match(target: _Target) -> _Rule:
    return next(rule for rule in _RULES if rule.matches(target))


def request_permission(request: HTTPConnection, user_id: int | None = None) -> str:
    return _match(_target(request, user_id)).permission


def require_request_permission(request: HTTPConnection, actor: Actor) -> None:
    target = _target(request, actor.user_id)
    rule = _match(target)
    try:
        actor.require(rule.permission)
    except GrocyError:
        message = f"Permission missing: {rule.permission}"
        if rule.denied is not None:
            raise rule.denied(message) from None
        if target.legacy:
            raise php_error(message, status_code=403) from None
        raise

"""The permission that each legacy /api request needs, as one ordered rule table.

v2 routes state their own permission with api.auth.allowed().
"""

from collections.abc import Callable, Iterable
from dataclasses import dataclass

from starlette.requests import HTTPConnection

from grocy.compatibility.php import loose_equals, php_error
from grocy.core.actor import Actor, PermissionDenied
from grocy.core.errors import GrocyError
from grocy.core.request_context import api_path
from grocy.core.routing import API_PREFIX, READ_METHODS, is_next_api


@dataclass(frozen=True, slots=True)
class _Target:
    path: str
    action: str
    method: str
    user_id: int | None

    @property
    def write(self) -> bool:
        return self.method not in READ_METHODS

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
    _rule("", "user/settings", "files/", "system"),
    _rule("", path="user"),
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
    _rule("MASTER_DATA_EDIT", contains="/external-lookup/"),
    _rule("", write=False),
    _rule("", "recipes/", actions={"copy"}),
    _rule("", "chores/", actions={"calculate-next-assignments"}),
    _rule("MASTER_DATA_EDIT", "chores/", contains="/merge/"),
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
    _rule("STOCK_CONSUME", "recipes/", actions={"consume"}, write=True),
    _rule(
        "SHOPPINGLIST_ITEMS_ADD",
        "recipes/",
        actions={"add-not-fulfilled-products-to-shoppinglist"},
        write=True,
    ),
    _rule("SHOPPINGLIST_ITEMS_DELETE", "stock/shoppinglist", actions={"clear", "remove-product"}),
    _rule("SHOPPINGLIST_ITEMS_ADD", "stock/shoppinglist"),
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
    _rule("RECIPES", "recipes"),
    _rule("CHORES", "chores"),
    _rule("TASKS", "tasks"),
    _rule("BATTERIES", "batteries"),
    _rule("CALENDAR", "calendar"),
    _rule("MASTER_DATA_EDIT", write=True),
    _rule("STOCK"),
)


def _target(path: str, method: str, user_id: int | None) -> _Target:
    path = path.removeprefix(API_PREFIX)
    return _Target(path, path.rsplit("/", 1)[-1], method, user_id)


def _match(target: _Target) -> _Rule:
    return next(rule for rule in _RULES if rule.matches(target))


def require_request_permission(request: HTTPConnection, actor: Actor) -> None:
    path = api_path(request)
    if is_next_api(path):
        raise TypeError(f"{path} must state its permission with api.auth.allowed()")
    target = _target(path, request.scope["method"], actor.user_id)
    rule = _match(target)
    try:
        actor.require(rule.permission)
    except PermissionDenied as denied:
        if rule.denied is not None:
            raise rule.denied(denied.grocy_message) from None
        raise php_error(denied.grocy_message, status_code=403) from None

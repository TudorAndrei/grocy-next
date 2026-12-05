"""The permission that each API request needs."""

from fastapi import Request

from grocy.compatibility.php import loose_equals, php_error
from grocy.core.actor import Actor
from grocy.core.errors import GrocyError
from grocy.core.request_context import api_path


def require_request_permission(request: Request, actor: Actor) -> None:
    permission = request_permission(request, actor.user_id)
    try:
        actor.require(permission)
    except GrocyError:
        path = request.url.path.removeprefix("/api/")
        action = path.rsplit("/", 1)[-1]
        # These upstream controllers catch PermissionMissingException and return JSON.
        if path.startswith("chores/") and action in {"execute", "undo"}:
            raise GrocyError(f"Permission missing: {permission}", code=None) from None
        if path.startswith("users/") and action == "permissions":
            raise GrocyError(
                f"Permission missing: {permission}", status_code=403, code=None
            ) from None
        if not path.startswith("v2/"):
            raise php_error(f"Permission missing: {permission}", status_code=403) from None
        raise


def request_permission(request: Request, user_id: int | None = None) -> str:
    path = api_path(request).removeprefix("/api/")
    action = path.rsplit("/", 1)[-1]
    write = request.method not in {"GET", "HEAD", "OPTIONS"}
    if (
        path.startswith(
            ("v2/mcp", "v2/files/", "v2/user/settings", "user/settings", "files/", "system")
        )
        or path == "user"
    ):
        return ""
    if path.startswith("v2/api-keys"):
        return "ADMIN"
    if path.startswith("users"):
        if action == "permissions":
            return "ADMIN"
        if not write:
            return "USERS_READ"
        if request.method == "POST":
            return "USERS_CREATE"
        if request.method == "PUT" and loose_equals(action, user_id):
            return "USERS_EDIT_SELF"
        return "USERS_EDIT"
    if not path.startswith("v2/"):
        if "/external-lookup/" in path:
            return "MASTER_DATA_EDIT"
        if not write:
            return ""
        if (path.startswith("recipes/") and action == "copy") or (
            path.startswith("chores/") and action == "calculate-next-assignments"
        ):
            return ""
        if path.startswith("chores/") and "/merge/" in path:
            return "MASTER_DATA_EDIT"
    if write:
        actions = {
            ("chores", "execute"): "CHORE_TRACK_EXECUTION",
            ("chores", "undo"): "CHORE_UNDO_EXECUTION",
            ("batteries", "charge"): "BATTERIES_TRACK_CHARGE_CYCLE",
            ("batteries", "undo"): "BATTERIES_UNDO_CHARGE_CYCLE",
            ("tasks", "complete"): "TASKS_MARK_COMPLETED",
            ("tasks", "undo"): "TASKS_UNDO_EXECUTION",
        }
        if permission := actions.get((path.split("/")[0], action)):
            return permission
    if path.startswith(("recipes/", "v2/recipes/")) and write:
        if action == "consume":
            return "STOCK_CONSUME"
        if action == "add-not-fulfilled-products-to-shoppinglist":
            return "SHOPPINGLIST_ITEMS_ADD"
    if path.startswith("stock/shoppinglist"):
        return (
            "SHOPPINGLIST_ITEMS_DELETE"
            if action in {"clear", "remove-product"}
            else "SHOPPINGLIST_ITEMS_ADD"
        )
    if path.startswith("v2/shopping"):
        return "SHOPPINGLIST"
    if path.startswith("stock"):
        if "/external-lookup/" in path:
            return "MASTER_DATA_EDIT"
        if write and (action == "undo" or path.startswith("stock/entry/") or "/merge/" in path):
            return "STOCK_EDIT"
        actions = {
            "add": "PURCHASE",
            "consume": "CONSUME",
            "open": "OPEN",
            "inventory": "INVENTORY",
            "transfer": "TRANSFER",
        }
        return f"STOCK_{actions[action]}" if write and action in actions else "STOCK"
    if path.startswith("chores/") and action == "reschedule":
        return "MASTER_DATA_EDIT"
    if "nutrition" in path:
        return "STOCK" if not write or action == "proposals" else "MASTER_DATA_EDIT"
    if "meal-plan" in path:
        return "RECIPES_MEALPLAN"
    if path.startswith("objects/"):
        entity = path.split("/")[1]
        if entity == "api_keys":
            # Native DeleteObject explicitly allows API-key deletion; Add/Edit still
            # check master-data access before rejecting this NoEdit entity.
            return "" if request.method == "DELETE" else "MASTER_DATA_EDIT"
        if entity == "permission_hierarchy":
            return ""
        if write and entity in {"shopping_list", "shopping_lists"}:
            return (
                "SHOPPINGLIST_ITEMS_DELETE"
                if request.method == "DELETE"
                else "SHOPPINGLIST_ITEMS_ADD"
            )
        if write and entity in {
            "chores",
            "batteries",
            "tasks",
            "task_categories",
            "meal_plan_sections",
        }:
            return "MASTER_DATA_EDIT"
        groups = {
            "meal_plan": "RECIPES_MEALPLAN",
            "meal_plan_sections": "RECIPES_MEALPLAN",
            "recipes": "RECIPES",
            "recipes_pos": "RECIPES",
            "recipes_nestings": "RECIPES",
            "chores": "CHORES",
            "chores_log": "CHORES",
            "tasks": "TASKS",
            "task_categories": "TASKS",
            "batteries": "BATTERIES",
            "battery_charge_cycles": "BATTERIES",
            "equipment": "EQUIPMENT",
            "shopping_list": "SHOPPINGLIST",
            "shopping_lists": "SHOPPINGLIST",
        }
        return groups.get(entity, "MASTER_DATA_EDIT" if write else "STOCK")
    for prefix, permission in (
        ("recipes", "RECIPES"),
        ("v2/recipes", "RECIPES"),
        ("chores", "CHORES"),
        ("tasks", "TASKS"),
        ("batteries", "BATTERIES"),
        ("calendar", "CALENDAR"),
    ):
        if path.startswith(prefix):
            return permission
    return "MASTER_DATA_EDIT" if write else "STOCK"

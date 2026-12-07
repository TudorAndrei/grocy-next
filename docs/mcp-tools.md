# MCP tools

Adapters live in `backend/src/grocy/mcp/` and call shared domain services. There is no arbitrary SQL tool.

Tools do not accept a caller-supplied user ID. Each call runs as one stored user, and the tool checks that user's permissions before it runs.

## Transports

| Transport | How it chooses the user |
|---|---|
| stdio: `uv run grocy-mcp` | The stored key in `GROCY_MCP_API_KEY`. In development it can use the seeded `dev-key`. |
| Streamable HTTP: `/api/v2/mcp` | The key of each HTTP request. Send it in the `GROCY-API-KEY` header, or as `Authorization: Bearer <key>`. |
| Custom HTTP bridge: `POST /api/v2/mcp/call` | The key of each request, in the `GROCY-API-KEY` header. |

The streamable HTTP transport is the standard MCP transport from FastMCP. Point an MCP client at `https://<host>/api/v2/mcp` (the path works with and without a trailing slash) and send the key header. It is stateless: the server keeps no session between requests, and a request without a valid key gets `401` before any MCP message runs. The application mounts it, so it starts and stops with the application lifespan. Set `GROCY_MCP_ENABLED=false` to remove it. The custom bridge then also answers `503`.

The custom bridge stays for simple clients. `GET /api/v2/mcp/tools` lists the tool names. `POST /api/v2/mcp/call` takes a body such as:

```json
{ "tool": "products_search", "arguments": { "query": "yogurt" } }
```

## Catalog

Permissions are the Grocy permission names. A tool with two permissions needs both, as its v2 route does. A user with the `ADMIN` permission can use every tool.

| Tool | Write? | Permission | Purpose |
|---|---|---|---|
| `products_search` | No | `STOCK` | Search products by name or barcode. |
| `products_get` | No | `STOCK` | Get one product with its stock amount. |
| `inventory_list` | No | `STOCK` | List stock entries, filtered by product or location. |
| `inventory_purchase` | Yes | `STOCK_PURCHASE` | Add stock. |
| `inventory_consume` | Yes | `STOCK_CONSUME` | Remove stock, or mark it as spoiled. |
| `inventory_transfer` | Yes | `STOCK_TRANSFER` | Move stock between two locations. |
| `inventory_open` | Yes | `STOCK_OPEN` | Mark an amount as opened. |
| `inventory_set_amount` | Yes | `STOCK_INVENTORY` | Set the counted amount (an inventory correction). |
| `stock_undo` | Yes | `STOCK_EDIT` | Undo one booking (`booking_id`) or a transaction (`transaction_id`). Give exactly one. |
| `chores_list` | No | `CHORES` | List chores with next execution time and assignee. |
| `chore_execute` | Yes | `CHORE_TRACK_EXECUTION` | Track a chore execution. Defaults: now, the calling user. |
| `tasks_list` | No | `TASKS` | List tasks. |
| `task_complete` | Yes | `TASKS_MARK_COMPLETED` | Mark a task as completed. |
| `batteries_list` | No | `BATTERIES` | List batteries with last and next charge. |
| `battery_charge` | Yes | `BATTERIES_TRACK_CHARGE_CYCLE` | Track a charge cycle. |
| `meal_plan_get` | No | `RECIPES_MEALPLAN` | List entries from `start` to `end` (ISO dates, inclusive). |
| `meal_plan_add` | Yes | `RECIPES_MEALPLAN` | Add an entry of type `recipe`, `product`, or `note`. |
| `recipes_search` | No | `RECIPES` | Search recipes by name. |
| `recipe_fulfillment` | No | `RECIPES` | Report if stock covers a recipe, per ingredient. |
| `recipe_consume` | Yes | `STOCK_CONSUME` | Consume the stock a recipe needs. |
| `recipe_nutrition_totals` | No | `STOCK` and `RECIPES` | Nutrition totals of a recipe (see below). |
| `meal_plan_nutrition_totals` | No | `STOCK` and `RECIPES_MEALPLAN` | Nutrition totals of a date range (see below). |
| `shopping_lists_list` | No | `SHOPPINGLIST` | List shopping lists with id, name, and item count. |
| `shopping_list_get` | No | `SHOPPINGLIST` | Get a list with its items. |
| `shopping_list_add` | Yes | `SHOPPINGLIST` and `SHOPPINGLIST_ITEMS_ADD` | Add a product to a list. |
| `nutrition_get` | No | `STOCK` | Get the current nutrition record of a product. |
| `nutrition_proposals_list` | No | `STOCK` | List proposals. `status` defaults to `pending`; `null` lists all. |
| `nutrition_propose_update` | Yes (staged) | `STOCK` | Stage a nutrition change for review. |
| `nutrition_proposal_reject` | Yes | `MASTER_DATA_EDIT` | Reject a pending proposal, with an optional reason. |
| `nutrition_commit_update` | Yes | `MASTER_DATA_EDIT` | Approve a pending proposal. |
| `nutrition_upsert` | Yes | `MASTER_DATA_EDIT` | Write a nutrition record directly. |
| `nutrition_attach_evidence` | Yes | `MASTER_DATA_EDIT` | Attach an uploaded `nutrition/<file>` or an `http(s)` address to the current record. The checks are the same as `POST /api/v2/products/{id}/nutrition/evidence/reference`. |

### Shopping list default

`shopping_list_get` and `shopping_list_add` use shopping list `1` when you omit `shopping_list_id`. This is the default list of a new database. A household can delete or rename it, so call `shopping_lists_list` first and pass the id you mean.

### Nutrition fields and allergens

`nutrition_get`, `nutrition_propose_update` and `nutrition_upsert` use one payload shape. `nutrients` holds these optional values per basis. A missing value is `null`.

- Core: `energy_kj`, `energy_kcal`, `protein_g`, `carbohydrates_g`, `sugars_g`, `fat_g`, `saturated_fat_g`, `fiber_g`, `salt_g`.
- Fats and carbohydrates: `monounsaturated_fat_g`, `polyunsaturated_fat_g`, `trans_fat_g`, `cholesterol_mg`, `polyols_g`, `starch_g`, `added_sugars_g`. Also `sodium_mg`.
- Vitamins: `vitamin_a_ug`, `vitamin_d_ug`, `vitamin_e_mg`, `vitamin_k_ug`, `vitamin_c_mg`, `thiamin_mg`, `riboflavin_mg`, `niacin_mg`, `vitamin_b6_mg`, `folate_ug`, `vitamin_b12_ug`, `biotin_ug`, `pantothenic_acid_mg`.
- Minerals: `potassium_mg`, `chloride_mg`, `calcium_mg`, `phosphorus_mg`, `magnesium_mg`, `iron_mg`, `zinc_mg`, `copper_mg`, `manganese_mg`, `fluoride_mg`, `selenium_ug`, `chromium_ug`, `molybdenum_ug`, `iodine_ug`.

`allergens` is an object that maps an EU allergen to a status. The 14 allergens are `gluten`, `crustaceans`, `eggs`, `fish`, `peanuts`, `soybeans`, `milk`, `nuts`, `celery`, `mustard`, `sesame`, `sulphites`, `lupin`, and `molluscs`. The status is `contains`, `may_contain` (traces), or `free`. An allergen that is absent (or `null`) is unknown, which is not the same as `free`. Proposals, approvals, revisions and restores carry the allergens with the nutrients. A new record replaces the old allergens as a whole.

### Nutrition totals

`recipe_nutrition_totals` and `meal_plan_nutrition_totals` return the same data as `GET /api/v2/recipes/{id}/nutrition?servings=` and `GET /api/v2/meal-plan/nutrition?start=&end=`.

- Each ingredient amount converts to the basis unit of the product's nutrition record (per `g`, per `ml`, or per `serving`). The conversion uses the quantity-unit conversions, product-specific ones first. A `g` or `ml` basis needs a quantity unit named gram or millilitre. A `serving` basis reads one stock unit of the product as one serving.
- Nested recipes are included, scaled by the nesting servings.
- The result never counts missing data as zero. Each ingredient has a `status`: `ok`, `no_nutrition` (the product has no record), or `no_conversion` (the amount cannot convert to the basis unit). The result lists these product ids, and lists per nutrient the products that lack that value (`incomplete_nutrients`). `complete` is `true` only when every ingredient is `ok`. A nutrient total is `null` when no ingredient supplies it.
- Optional nutrients (not in the core list) are summed with the same rules. `incomplete_nutrients` names an optional nutrient only when some ingredient supplies it and others do not.
- `allergens` is the union over the ingredients, and it is not scaled. `contains` wins over `may_contain`. `free` holds only when every ingredient says `free`. An allergen that no ingredient marks present, and that at least one ingredient leaves unknown, is absent. `unknown_allergen_product_ids` lists ingredients with no allergen data, and `incomplete_allergens` lists per allergen the products that leave it unknown. Meal plan results and each day carry the same fields.
- Meal plan entries of type `note` add nothing and are marked `counted: false`.

Photo decoding and OCR are out of scope for this server. External assistants extract values and submit structured payloads.

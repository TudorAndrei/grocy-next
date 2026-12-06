# Grocy Next web client

The primary web client uses [Native Shell 0.8.1](https://nsh.dev/docs/web/), TSX signals,
and the NSH DOM/Wasm renderer. It has no React, npm runtime dependencies, or Vite.
The Python API remains an independent service.

The household overview, barcode workflows, batch processing and in-store shopping
take behavioral inspiration from [Grocy Android](https://github.com/patzly/grocy-android).
This is an independent NSH implementation; no Android source code or assets are copied.

`mise install` installs the pinned [NSH 0.8.1](https://nsh.dev/docs/installation/)
and puts `nsh` on your PATH. NSH downloads the web and Android runtimes the first
time a command needs them. Offline machines run `nsh component add web android` first.

Install the development-only lint and format tools from the repository root
using Node.js 20.19+ or 22.12+ (mise pins Node 24):

```sh
npm ci
nsh --version
nsh check frontend
nsh test frontend
nsh run frontend --target web --port 5173
nsh package frontend --target web -o frontend/dist
```

The last command writes a static website to `frontend/dist/Grocy Next/`. Serve the
whole directory, including its Wasm and ES modules, over HTTP(S). The web server
must serve `.wasm` as `application/wasm`. No Node server is needed in production.
The dev command prints its URL. Start the API separately with `mise run dev`.

At the connection screen, enter the API origin, optionally with its base path
(e.g. `https://example.com/grocy`), and an API key. The address must omit `/api`.
Only the address is persisted using NSH Storage; the API key lives in memory until
disconnect/reload. For the seeded demo, use `http://127.0.0.1:8000` and the development key
`dev-key`. The development-key button fills only the key, preserving your server URL. Production keys come from `grocy-cli init` or
an administrator. Serve both services over HTTPS for remote use.

## Containers

`docker compose up --build` builds the client with the pinned, checksum-verified
NSH toolchain and serves it through nginx at `http://localhost:8080`. Enter that
same origin as the server URL; nginx forwards `/api` to Python. With
`GROCY_BASE_PATH=/grocy`, enter `http://localhost:8080/grocy`. Static client files
are still served at `/`. The API remains directly available at port 8000 locally.
The NSH Linux release used by this Dockerfile requires an x86_64 build machine.

## Workflows

The client follows the task-first [design review](../docs/claude-client-design-review.md)
and [design specification](DESIGN.md). Desktop has a 224px navigation rail; phones
have four bottom destinations, with Overview, Batch and Settings in the header.
Editors open in side sheets with fixed submit controls.

- **Overview:** live overdue, due-soon, expired and below-minimum counts from the server's
  volatile stock lists (with a date-based fallback), shopping-list and recipe counts,
  links to household work, and Purchase, Consume, Open and Inventory shortcuts.
- **Stock:** compact rows, relative due dates, urgency grouping, all-product search
  (including out-of-stock products), status/location/group filters, name/due/quantity
  sorting, one-tap use and transaction undo. Overdue, expired, due-soon and
  below-minimum counts come from the server's volatile stock lists. Barcode entry
  opens a product or its purchase, consume, open or inventory editor. A code no
  product has offers an online lookup: review the result in the purchase form, or
  add the product at once; servers without a barcode plugin get a clear message.
  Product sheets contain opening, counts, moves, stock entries, price history,
  shopping, editing, product merging (with a confirmation naming both products)
  and nutrition history. The location filter opens a list of what is stored there.
- **Add purchase:** use an existing product or create one inline with its unit and
  location. Date shortcuts and a calendar replace typed dates. Leave the date blank
  for the product default; Add another supports unpacking several purchases.
- **Batch:** purchase, consume, open or count products one at a time using product
  selection or barcode lookup. Each confirmed booking saves immediately. Session
  history offers undo when the server returns a transaction; failed bookings retain
  the draft. Purchase supports dates and locations; consumption supports waste.
- **Shopping:** list-first checkboxes, checked items last, add-below-minimum,
  overdue and expired products, and one Put away action. Reduce a product's amount
  or clear checked items or the whole list, each after confirmation. Create, rename and delete lists; edit quantities and notes or
  remove individual items, with confirmation for deletion. Search matches products
  and notes. In-store mode enlarges checklist targets and reports collected items.
  Batch operations report individual failures and retain failed rows. Undo restores
  stock only; deleted shopping items are not recreated.
- **Meals:** previous/next week navigation, recipe search, meal scheduling into a
  chosen meal plan section (when the server has sections), ingredient review, cooking
  confirmation and shopping for missing ingredients. The recipe list shows whether
  stock covers each recipe (from the fulfillment report), and a recipe sheet can copy
  the recipe.
- **Chores:** one due-ordered list for tasks, recurring chores and batteries, with
  task creation, completion, undo, an optional completed-task view, and each chore's
  assigned user. Chore and battery rows open an options sheet. A chore sheet can skip
  the current turn, recalculate its assignment, track now or at the scheduled time, and
  merge the chore into another after confirmation. The header recalculates every
  chore's next assignment.
- **Reviews:** pending nutrition changes appear from Stock. Compare current and
  proposed nutrients before approving; product sheets hold revision history.
- **Journal:** stock bookings with product, type, period and date filters, and
  confirmed undo; a per-product summary; a spending report by product or product
  group over a date range; and chore and battery journals with undo. Desktop has a
  rail item; phones open it from Overview.
- **Settings:** four tabs.
  - **Records:** connection and secondary household records. Catalog creation,
    editing and confirmed deletion. Editors cover the Grocy 4.5.0 columns: product
    sheets are split into Basics, Units, Stock levels, Due dates, Stock behaviour and
    Labels; yes/no columns use checkboxes saved as 0 or 1; chore periods and
    assignment, due-date type, recipe type and label type use named choices; tasks use
    a date picker. Meal plan sections are listed with the meal records.
  - **Custom data:** custom entities, custom fields grouped by the record type they
    extend, and custom records with a control for each field type.
  - **Users and keys:** users, a permission editor that follows the permission
    hierarchy, and API keys. A new key shows once, with a copy action, and can
    expire on a chosen date (the default never expires).
  - **Preferences:** your own user settings. Due-soon days for stock, chores, batteries
    and tasks; the quick-use amount for products with none of their own; the shopping
    list for items added below minimum stock; and whether the chore row tracks at the
    scheduled time first, with Track now in its sheet. The stock overview, ruler, due
    labels and Overview counts follow the due-soon values. A reset deletes the stored
    values so the server defaults apply. The tab also shows the calendar subscription
    link (with a copy action) and opens the calendar download.
- **Languages:** after connecting, the client loads Grocy's translation catalog from
  `GET /api/v2/localization` for the saved `locale` user setting (or the server's choice
  when none is saved) and the locales the server offers. Preferences has a Language
  choice; saving writes the `locale` setting and reloads the catalog, and every
  visible label changes at once because `t()` reads a signal. `frontend/i18n.ts` has
  `t(msgid, ...args)` with `%s`, `%d` and `%1$s` placeholders, and `tn(singular, plural,
  n, ...args)` with the catalog's `Plural-Forms` rule (read without `eval`; English
  `n != 1` when the rule is missing). Text with no translation, and any load failure,
  stays English. Client wording that matches a Grocy msgid (Stock, Chores, Overdue,
  Purchase and others) translates at once; client-only wording falls back to English
  until the catalog has it. Product, location and list names, notes, custom captions,
  and the server's own error text are never translated. Dates the client formats
  itself (due dates, the week view, the date picker, spending totals) use the locale
  through `Intl` when the runtime has it, and the previous formatting when it does not.
  Record type nouns inserted into messages such as "Add location" are translated as
  separate msgids (`location`, `locations`). Not yet translated: the word order of
  messages assembled from several pieces (for example a quantity followed by a unit
  name), and the date picker's weekday initials outside the browser. Right-to-left
  layout is not applied.
- **Printing and pictures:** product, stock entry, recipe, chore and battery labels,
  and the thermal shopping list print. These actions show only when the server
  enables the label or thermal printer. Product and recipe sheets show, replace and
  remove a picture chosen with the system photo picker.
- **Grocycodes and files:** product, recipe, chore and battery sheets have Download
  Grocycode, and an equipment record's editor adds, opens, replaces and removes its
  instruction manual. NSH has no save dialog, so these open the server's file in the
  system browser. A browser cannot send the API key as a header, so the client asks the
  server for a link (`POST /api/v2/download-links`). The link carries a signed token
  that works only for that exact path, only for GET, and for 60 seconds. The API key
  never appears in the address. The calendar download uses the calendar sharing link,
  which carries only its own calendar secret.
- **Live refresh:** while the app is not in the background, the client reads the
  server's database change time every 30 seconds and reloads the data on screen when
  it moves. Its own changes do not trigger a reload. Disconnecting stops the polling.

This client does not provide full Grocy Android or Grocy API screen parity.
Barcode input supports manual entry and connected keyboard-style scanners. Batch
also has a camera Scan button. NSH 0.8.1 has no barcode or camera-preview API
(`nsh-extra` Camera takes one still photo), so the button runs the browser's
`BarcodeDetector` in an inline-HTML web view with `capabilities.webview.media`
`camera`. It works only where that web view has camera access and `BarcodeDetector`
(not yet verified on a device); otherwise, or if permission is denied, it explains
the failure and you type the code. `nsh.json` now declares `capabilities` (network,
web view, clipboard, picker, status bar), so any new capability needs an entry there.
The reusable `ScanButton` is in `scanner.tsx`. Batch and the Stock barcode strip use it
with the same fallback: if the camera cannot scan, a message says so and you type the
code. The Shopping add-item form picks a product by name and has no barcode entry, so it
has no Scan button.

Light, Dark and System appearances are in Settings. Dark follows the same Quiet
Precision palette, with the same saffron accent. The choice is saved in NSH Storage.
There is no dynamic (Material You) theme.

Shopping keeps its last loaded lists, products and units in NSH Storage and shows them
when the server is unreachable. A check or uncheck, a new item, an amount or note
change and a delete that cannot reach the server are queued (in `offline.ts`, through
`Api`), shown on the cached list at once, and replayed in order when the connection
returns; an indicator shows "Offline — N changes pending". An item made offline has a
temporary negative id; when its create replays, the real id replaces it in the changes
still waiting. If the server refuses a create, the later changes to that item are
dropped. A create whose reply was lost to a timeout may be sent twice. Put away (stock
purchase), list management and the bulk list actions still need a connection; Put away
says so when offline. A queued change the server later refuses is dropped and reported.
The cache holds household
data on the device unencrypted; the API key is never stored.

OpenFoodFacts: the server has a bundled `OpenFoodFactsBarcodeLookupPlugin` (set
`GROCY_STOCK_BARCODE_LOOKUP_PLUGIN`), but this client does not call the external
lookup yet. OpenBeautyFacts lookup does not exist.

Rich-text editing and adaptive or monthly recurrence settings are available through
the API but have no dedicated controls here. Chore weekdays and assigned users,
user pictures, and file or image values in custom records do have controls.

Grocy descriptions hold HTML. The client never inserts it as HTML and has no HTML
engine: `rich.tsx` reads a whitelist (p, br, b/strong, i/em, h1-h4, ul/ol/li) and
shows it as native text in recipe preparation and the product sheet. Other tags,
attributes, `script` and `style` content are dropped; escaped text such as `&lt;b&gt;`
shows literally. Editing stays plain text, with a formatted preview when the text has tags.

## Verification

Run these from the repository root:

```sh
npm run lint          # Oxlint: correctness and suspicious-code checks
npm run lint:fix      # apply safe fixes
npm run format        # Oxfmt: format frontend sources and tool configuration
npm run format:check  # read-only formatting check
mise run web:check    # lint, formatting check, and NSH type checking
mise run web:test     # NSH behavior tests
mise run web:build    # all frontend checks, then the production web package
```

Oxlint is pinned to 1.92.0 and Oxfmt to 0.77.0 in the root package lockfile. They
are development tools only. The linter understands NSH's `Each` global and does
not apply React rules to NSH components. Both tools exclude `frontend/generated`,
`.nsh`, and `dist`; generated API declarations retain their generator's format.
The hk hooks run lint before formatting on matching frontend files. `mise run
check` includes frontend checks, and `mise run fix` includes safe frontend fixes
and formatting alongside the Python tools.

`nsh test frontend` covers language loading, fallback, placeholders, plural rules and the Preferences language change, connection errors, credential lifetime, zero-stock search,
quick-use retry/undo, inline product creation, batch purchase failure recovery,
Settings editing/deletion, meal planning/cooking, household completion/undo, users,
permissions and API keys, custom data, journal undo and spending, label and thermal
printing, picture changes, user preferences, chore merge/skip/assignment,
recipe copy and fulfillment, meal plan sections, Grocycode and manual files, API key
expiry, the calendar link and live refresh. Run the same tests in a
browser with `nsh test frontend --target web --browser /path/to/chromium`.

`nsh check` generates `.nsh/types` and uses NSH's pinned TypeScript checker.
Build artifacts and declarations stay ignored. The container build also runs the
checker before packaging.

## Generated API types

The client includes `generated/server.d.ts`, generated from FastAPI's OpenAPI 3.1
document with pinned `openapi-typescript@7.13.0`. The `/api/v2` extension routes
have request and response models, so the screens call them through the typed
`api.v2(route, { method, params, search, body, signal })` helper in `api.ts`. Its
types come from the generated `paths`; the route, the path parameters and the
answer are checked at build time. The nutrition screen uses the `components`
schemas directly. They are type-only imports: NSH erases them from both the web
bundle and native QuickJS bytecode, and `v2` sends the same request as `request`.

After installing the backend dependencies and Node.js 22 or newer (with npm), run:

```sh
mise run web:types
mise run web:types:check
mise run web:check
```

Generation imports the Python app to describe its routes without starting the API
or opening the database. Node and the generator are development tools; the shipped
client still has no Node runtime or npm runtime dependencies. Normal client builds
use the checked-in declarations and do not run the generator. Do not hand-edit
generated declarations.

The compatibility routes (`/api/objects`, `/api/stock` and the other Grocy routes)
keep the pinned Grocy contract and are not part of these declarations' typed
surface, so those calls keep the generic `Row` type. Some v2 answers stay open
on purpose: user settings and configuration maps, values of user-defined fields,
database rows whose columns follow the Grocy schema (they list the fields the
client reads and allow others), and the result of `POST /api/v2/mcp/call`, which
each MCP tool defines. The v2 routes that stream files or return HTML, images or
no body have no JSON schema. The pinned Grocy specification also has references
that its runtime fills in; use the server's `/api/openapi/specification` for that
resolved compatibility document.

## Android development on a USB phone

A packaged NSH Android app rejects plain HTTP by default. The development
packager sets `android.usesCleartextTraffic` in a temporary copy of the client,
so the development APK permits HTTP to all servers. The release package built
from `frontend/nsh.json` is unchanged and permits HTTPS only. Do not use the
development APK on an untrusted network.

With a JDK, Python, and NSH on your PATH:

```sh
python scripts/package-android-dev.py
adb -s PHONE_SERIAL install -r 'frontend/.nsh/android/Grocy Next.apk'
adb -s PHONE_SERIAL reverse tcp:8000 tcp:8000
```

Start the Python API separately, then connect in the app using
`http://127.0.0.1:8000` and the seeded development key. USB reverse forwarding
makes the phone's loopback port reach the computer's API. Reapply it after
reconnecting the phone; it requires the USB connection and a running API.
For a remote installation, enter your HTTPS Grocy URL and its API key instead.

The script uses a development signing key under `frontend/.nsh/android/`; retain
that key to update the installed app without losing data. `--out` changes the
output directory; `--keystore` can reuse an existing Android debug key (alias
`androiddebugkey`, password `android`). It builds arm64, matching the connected
OnePlus. This is a development build, not a store-signed release.

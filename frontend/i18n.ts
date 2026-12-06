import { signal } from "nsh";
import type { Api, Row } from "./api";

/**
 * Localization. The server serves Grocy's gettext catalogs as JSON, keyed by the English
 * message id: `messages[context][msgid]` is a list of translations, one per plural form.
 * Text without a translation, and every failure to load one, shows the English id.
 */
export type Catalog = {
  "plural-forms"?: string | null;
  messages?: Record<string, Record<string, string[]>>;
};

const catalog = signal<Catalog | null>(null);
/** The locale of the loaded catalog (a Grocy folder name such as `de` or `pt_BR`). */
export const locale = signal("en");
/** Locale codes the server offers. */
export const languages = signal<string[]>([]);

const has = (o: object, k: string) => Object.prototype.hasOwnProperty.call(o, k);

type Rule = (n: number) => number;
const tokens = /\s*(\d+|n|&&|\|\||==|!=|<=|>=|[-+*/%<>!?:()])/y;

/** Compiles a gettext `plural=` expression without eval; null when it is not understood. */
export function pluralRule(forms?: string | null): Rule | null {
  const found = /plural\s*=\s*([^;]+)/.exec(forms ?? "");
  if (!found) return null;
  const source = found[1]!.trim();
  const list: string[] = [];
  tokens.lastIndex = 0;
  let end = 0;
  for (let m = tokens.exec(source); m; m = tokens.exec(source)) {
    list.push(m[1]!);
    end = tokens.lastIndex;
  }
  if (source.slice(end).trim()) return null;
  let at = 0;
  type Node = (n: number) => number;
  const peek = () => list[at];
  const take = () => list[at++];
  const binary = (next: () => Node, ops: string[]): Node => {
    let left = next();
    while (peek() !== undefined && ops.includes(peek()!)) {
      const op = take()!,
        l = left,
        r = next();
      left = (n) => {
        const a = l(n),
          b = r(n);
        switch (op) {
          case "||":
            return a || b ? 1 : 0;
          case "&&":
            return a && b ? 1 : 0;
          case "==":
            return a === b ? 1 : 0;
          case "!=":
            return a !== b ? 1 : 0;
          case "<":
            return a < b ? 1 : 0;
          case ">":
            return a > b ? 1 : 0;
          case "<=":
            return a <= b ? 1 : 0;
          case ">=":
            return a >= b ? 1 : 0;
          case "+":
            return a + b;
          case "-":
            return a - b;
          case "*":
            return a * b;
          case "/":
            return b ? Math.trunc(a / b) : 0;
          default:
            return b ? a % b : 0;
        }
      };
    }
    return left;
  };
  const primary = (): Node => {
    const token = take();
    if (token === "(") {
      const inner = ternary();
      if (take() !== ")") throw new Error("plural");
      return inner;
    }
    if (token === "!") {
      const inner = primary();
      return (n) => (inner(n) ? 0 : 1);
    }
    if (token === "n") return (n) => n;
    if (token !== undefined && /^\d+$/.test(token)) return () => Number(token);
    throw new Error("plural");
  };
  const multiplicative = () => binary(primary, ["*", "/", "%"]);
  const additive = () => binary(multiplicative, ["+", "-"]);
  const relational = () => binary(additive, ["<", ">", "<=", ">="]);
  const equality = () => binary(relational, ["==", "!="]);
  const and = () => binary(equality, ["&&"]);
  const or = () => binary(and, ["||"]);
  function ternary(): Node {
    const test = or();
    if (peek() !== "?") return test;
    take();
    const yes = ternary();
    if (take() !== ":") throw new Error("plural");
    const no = ternary();
    return (n) => (test(n) ? yes(n) : no(n));
  }
  try {
    const rule = ternary();
    if (at !== list.length) return null;
    return (n) => Math.max(0, Math.trunc(rule(Math.abs(n))));
  } catch {
    return null;
  }
}

let ruleFor: { forms: string | null | undefined; rule: Rule | null } | null = null;
function currentRule(): Rule | null {
  const forms = catalog()?.["plural-forms"];
  if (!ruleFor || ruleFor.forms !== forms) ruleFor = { forms, rule: pluralRule(forms) };
  return ruleFor.rule;
}

function entry(msgid: string): string[] | undefined {
  const messages = catalog()?.messages?.[""];
  if (!messages || !has(messages, msgid)) return undefined;
  const forms = messages[msgid];
  return Array.isArray(forms) ? forms : undefined;
}

/** Fills `%s`, `%d`, `%1$s`; `%%` is a percent sign. Missing arguments leave the placeholder. */
export function format(text: string, args: unknown[]): string {
  if (!args.length && !text.includes("%")) return text;
  let next = 0;
  return text.replace(
    /%(?:(\d+)\$)?([sd%])/g,
    (all, position: string | undefined, kind: string) => {
      if (kind === "%") return "%";
      const index = position ? Number(position) - 1 : next++;
      return index < args.length ? String(args[index]) : all;
    },
  );
}

/** Translates a message id, then fills its placeholders. English when nothing matches. */
export function t(msgid: string, ...args: unknown[]): string {
  const found = entry(msgid)?.[0];
  return format(found ? found : msgid, args);
}

/**
 * What a component shows. Components translate: they take a message id, a message id
 * with its arguments (`["Edit %s", name]`), or `raw(text)` for text that is never
 * translated, such as product names and the server's own messages.
 */
export type Msg = string | readonly [msgid: string, ...args: unknown[]] | { readonly raw: string };
export const raw = (text: string): Msg => ({ raw: text });
export function tr(msg: Msg): string {
  if (typeof msg === "string") return msg ? t(msg) : "";
  if ("raw" in msg) return msg.raw;
  return t(...msg);
}

/** Chooses singular or plural by the catalog's rule, then fills placeholders (`n` is NOT added). */
export function tn(singular: string, plural: string, n: number, ...args: unknown[]): string {
  const forms = entry(singular);
  const pick = currentRule();
  const form = forms && pick ? forms[pick(n)] : undefined;
  return format(form ? form : n === 1 ? singular : plural, args);
}

/** A BCP 47 tag for Intl and Date formatting, from a Grocy folder name (`pt_BR`, `he_IL`). */
export function dateLocale(): string | undefined {
  const code = locale();
  if (code === "en") return undefined;
  const tag = code.replace(/_/g, "-").replace(/@.*$/, "");
  try {
    return Intl.DateTimeFormat.supportedLocalesOf([tag]).length ? tag : undefined;
  } catch {
    return undefined;
  }
}
/** Dates the client formats itself follow the language; unsupported tags use the device default. */
export function formatDate(
  date: Date,
  options: Intl.DateTimeFormatOptions,
  fallback?: string,
): string {
  const tag = dateLocale() ?? fallback;
  try {
    return date.toLocaleDateString(tag, options);
  } catch {
    return date.toLocaleDateString(fallback, options);
  }
}

/** Installs a catalog; null returns every text to English. */
export function setCatalog(next: Catalog | null, code = "en") {
  catalog.set(next && typeof next === "object" ? next : null);
  locale.set(code);
}

/** A language's name: its own catalog's wording, then the code. */
export function languageName(code: string): string {
  const own = entry(code)?.[0];
  return own || code;
}

/**
 * Loads the catalog for `wanted` (a saved user setting) or the server's choice (the request's
 * language, then the server default). Any failure leaves English text.
 */
export async function loadLocalization(api: Api, wanted?: string, abort?: AbortSignal) {
  try {
    const query = wanted ? `?locale=${encodeURIComponent(wanted)}` : "";
    const found = await api.v2("/api/v2/localization", { search: query, signal: abort });
    if (abort?.aborted || !found || typeof found !== "object") return;
    if (Array.isArray(found.languages)) languages.set(found.languages.map(String));
    setCatalog(found.catalog ?? null, String(found.locale ?? wanted ?? "en"));
  } catch {
    // English stays in force; an unknown saved locale answers 404, so retry without it.
    if (wanted && !abort?.aborted) await loadLocalization(api, undefined, abort);
  }
}

/** Loads the catalog of the user's saved `locale` setting. */
export function loadForUser(api: Api, settings: Row, abort?: AbortSignal) {
  const saved = settings.locale;
  return loadLocalization(api, typeof saved === "string" && saved ? saved : undefined, abort);
}

import { Text, View } from "nsh";
import { tr, type Msg } from "./i18n";

/*
 * Read-only display of the HTML Grocy keeps in descriptions. There is no HTML
 * engine: a tiny tokenizer turns a whitelist of block tags (p, br, h1-h4, ul,
 * ol, li, and bold/italic wrappers) into native Text nodes. Every other tag is
 * dropped with its attributes, script and style bodies are dropped whole, and
 * the remaining text is only ever passed to Text, never parsed as markup.
 */

export type Block = {
  kind: "p" | "h" | "li";
  text: string;
  /** The whole block is bold or italic (h1-h4 are bold). */
  bold?: boolean;
  italic?: boolean;
  /** "1." for ordered items, a bullet for unordered ones. */
  marker?: string;
};

const entities: Record<string, string> = {
  amp: "&",
  lt: "<",
  gt: ">",
  quot: '"',
  apos: "'",
  nbsp: " ",
};
const decode = (text: string) =>
  text.replace(/&(#x[0-9a-f]+|#\d+|[a-z]+);/gi, (whole, name: string) => {
    if (name[0] === "#") {
      const code =
        name[1].toLowerCase() === "x" ? parseInt(name.slice(2), 16) : Number(name.slice(1));
      return Number.isInteger(code) && code > 31 && code < 0x110000
        ? String.fromCodePoint(code)
        : "";
    }
    return entities[name.toLowerCase()] ?? whole;
  });

const tag = /<(\/?)([a-zA-Z][a-zA-Z0-9]*)\b[^>]*>|<!--[\s\S]*?-->/g;

/** Whether a string holds any markup worth formatting. */
export const hasMarkup = (html: unknown) => /<[a-zA-Z][^>]*>/.test(String(html ?? ""));

export function blocks(html: unknown): Block[] {
  // Drop script and style elements with their contents before reading tags.
  const source = String(html ?? "").replace(/<(script|style)\b[^>]*>[\s\S]*?<\/\1\s*>/gi, "");
  const out: Block[] = [];
  const lists: { ordered: boolean; n: number }[] = [];
  let kind: Block["kind"] = "p",
    text = "",
    bold = 0,
    italic = 0,
    pieces = 0,
    boldPieces = 0,
    italicPieces = 0,
    marker: string | undefined;
  const flush = () => {
    const value = decode(text)
      .replace(/[ \t\r\n]+/g, " ")
      .trim();
    if (value)
      out.push({
        kind,
        text: value,
        bold: kind === "h" || (pieces > 0 && boldPieces === pieces) || undefined,
        italic: (pieces > 0 && italicPieces === pieces) || undefined,
        marker,
      });
    text = "";
    pieces = boldPieces = italicPieces = 0;
    kind = "p";
    marker = undefined;
  };
  const add = (chunk: string) => {
    if (!chunk.trim()) {
      text += " ";
      return;
    }
    text += chunk;
    pieces++;
    if (bold) boldPieces++;
    if (italic) italicPieces++;
  };
  let last = 0;
  for (const m of source.matchAll(tag)) {
    const index = m.index ?? 0;
    // A bare "<" in text is not a tag; it stays in the text.
    add(source.slice(last, index));
    last = index + m[0].length;
    if (!m[2]) continue;
    const name = m[2].toLowerCase(),
      closing = m[1] === "/";
    if (name === "br") {
      flush();
    } else if (name === "b" || name === "strong") {
      bold = Math.max(0, bold + (closing ? -1 : 1));
    } else if (name === "i" || name === "em") {
      italic = Math.max(0, italic + (closing ? -1 : 1));
    } else if (/^h[1-4]$/.test(name)) {
      flush();
      if (!closing) kind = "h";
    } else if (name === "p" || name === "div") {
      flush();
    } else if (name === "ul" || name === "ol") {
      flush();
      if (closing) lists.pop();
      else lists.push({ ordered: name === "ol", n: 0 });
    } else if (name === "li") {
      flush();
      if (!closing) {
        const list = lists[lists.length - 1] ?? { ordered: false, n: 0 };
        list.n++;
        kind = "li";
        marker = list.ordered ? `${list.n}.` : "•";
      }
    }
  }
  add(source.slice(last));
  flush();
  return out;
}

/** Formatted, read-only text from Grocy HTML. Plain text passes through as paragraphs. */
export function RichText(p: { html: unknown; label?: Msg }) {
  return (
    <View class="gap-2" accessibilityLabel={p.label ? tr(p.label) : undefined}>
      <Each of={blocks(p.html)}>
        {(b) =>
          b().kind === "li" ? (
            <View class="flex-row gap-2 pl-2">
              <Text class="text-sm text-muted-foreground">{b().marker}</Text>
              <Text
                class={`flex-1 min-w-0 text-sm leading-5 text-foreground ${b().bold ? "font-semibold" : ""} ${b().italic ? "italic" : ""}`}
              >
                {b().text}
              </Text>
            </View>
          ) : (
            <Text
              role={b().kind === "h" ? "header" : "text"}
              class={`text-sm leading-5 text-foreground ${b().bold ? "font-semibold" : ""} ${b().italic ? "italic" : ""}`}
            >
              {b().text}
            </Text>
          )
        }
      </Each>
    </View>
  );
}

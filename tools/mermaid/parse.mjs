// Parse Mermaid sources with the real Mermaid parser inside a jsdom window.
// Usage: node parse.mjs file1.mmd [file2.mmd ...]
// Exit code 1 if any file fails. Parsing checks syntax only; it does not render
// or prove that a diagram matches the prose. Review that by reading the article.
import { JSDOM } from "jsdom";
import fs from "fs";

const dom = new JSDOM("<!DOCTYPE html><body></body>");
globalThis.window = dom.window;
globalThis.document = dom.window.document;
globalThis.DOMParser = dom.window.DOMParser;
globalThis.Element = dom.window.Element;
globalThis.Option = dom.window.Option;

const { default: mermaid } = await import("mermaid");
mermaid.initialize({ startOnLoad: false });

const files = process.argv.slice(2);
let failed = 0;
for (const f of files) {
  const src = fs.readFileSync(f, "utf8");
  try {
    await mermaid.parse(src);
  } catch (e) {
    failed++;
    const msg = String(e?.message ?? e).split("\n").slice(0, 4).join(" | ");
    console.log(`FAIL ${f} :: ${msg}`);
  }
}
console.log(`${files.length - failed}/${files.length} Mermaid blocks parsed`);
process.exit(failed ? 1 : 0);

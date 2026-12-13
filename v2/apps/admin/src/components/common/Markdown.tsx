import React from "react";

// A small markdown renderer for what ADLC writes: headings, lists, bold, inline code, links
// and fenced code blocks (diffs coloured). It builds React elements, never HTML strings, so
// text from a ticket cannot inject markup. Anything it does not know is shown as plain text.

type Block =
  | { kind: "code"; lang: string; lines: string[] }
  | { kind: "heading"; level: number; text: string }
  | { kind: "list"; ordered: boolean; items: string[] }
  | { kind: "para"; text: string };

export function parseBlocks(source: string): Block[] {
  const lines = source.replace(/\r\n/g, "\n").split("\n");
  const blocks: Block[] = [];
  let i = 0;
  while (i < lines.length) {
    const line = lines[i];
    const fence = line.match(/^```\s*(\w*)/);
    if (fence) {
      const code: string[] = [];
      i += 1;
      while (i < lines.length && !lines[i].startsWith("```")) code.push(lines[i++]);
      i += 1; // the closing fence, if any
      blocks.push({ kind: "code", lang: fence[1], lines: code });
      continue;
    }
    const heading = line.match(/^(#{1,4})\s+(.*)$/);
    if (heading) {
      blocks.push({ kind: "heading", level: heading[1].length, text: heading[2] });
      i += 1;
      continue;
    }
    const item = (l: string) => l.match(/^\s*(?:[-*]|(\d+)\.)\s+(.*)$/);
    if (item(line)) {
      const ordered = Boolean(item(line)?.[1]);
      const items: string[] = [];
      while (i < lines.length && item(lines[i])) items.push(item(lines[i++])![2]);
      blocks.push({ kind: "list", ordered, items });
      continue;
    }
    if (!line.trim()) {
      i += 1;
      continue;
    }
    const para: string[] = [];
    while (i < lines.length && lines[i].trim() && !/^(```|#{1,4}\s|\s*(?:[-*]|\d+\.)\s)/.test(lines[i]))
      para.push(lines[i++]);
    blocks.push({ kind: "para", text: para.join("\n") });
  }
  return blocks;
}

function inline(text: string): React.ReactNode[] {
  const parts: React.ReactNode[] = [];
  const pattern = /(`[^`]+`|\*\*[^*]+\*\*|\[[^\]]+\]\((https?:\/\/[^)\s]+)\))/g;
  let last = 0;
  let match: RegExpExecArray | null;
  while ((match = pattern.exec(text))) {
    if (match.index > last) parts.push(text.slice(last, match.index));
    const token = match[0];
    const key = `${match.index}`;
    if (token.startsWith("`")) {
      parts.push(
        <code key={key} className="font-mono text-[11px] bg-[#EFEFEC] px-1 py-0.5 rounded">
          {token.slice(1, -1)}
        </code>
      );
    } else if (token.startsWith("**")) {
      parts.push(<strong key={key}>{token.slice(2, -2)}</strong>);
    } else {
      parts.push(
        <a key={key} href={match[2]} target="_blank" rel="noopener noreferrer" className="text-accent underline">
          {token.slice(1, token.indexOf("]"))}
        </a>
      );
    }
    last = match.index + token.length;
  }
  if (last < text.length) parts.push(text.slice(last));
  return parts;
}

function lineColour(lang: string, line: string): string {
  if (lang !== "diff") return "";
  if (line.startsWith("+") && !line.startsWith("+++")) return "bg-[#E9F7EE] text-[#1F6B3A]";
  if (line.startsWith("-") && !line.startsWith("---")) return "bg-[#FDECEC] text-[#9B2C2C]";
  if (line.startsWith("@@")) return "text-[#6B6B75]";
  return "";
}

export function Markdown({ source, className = "" }: { source: string; className?: string }) {
  return (
    <div className={`flex flex-col gap-2.5 text-xs leading-relaxed text-[#3A3A40] ${className}`}>
      {parseBlocks(source).map((block, n) => {
        if (block.kind === "code")
          return (
            <pre
              key={n}
              className="m-0 p-3 bg-[#F7F7F4] border border-[#EEEEEA] rounded-control font-mono text-[11px] overflow-x-auto"
            >
              {block.lines.map((line, j) => (
                <div key={j} className={lineColour(block.lang, line)}>
                  {line || " "}
                </div>
              ))}
            </pre>
          );
        if (block.kind === "heading") {
          const size = block.level === 1 ? "text-sm" : "text-[13px]";
          return (
            <p key={n} role="heading" aria-level={block.level} className={`m-0 font-semibold text-body ${size}`}>
              {inline(block.text)}
            </p>
          );
        }
        if (block.kind === "list") {
          const List = block.ordered ? "ol" : "ul";
          return (
            <List key={n} className={`m-0 pl-5 flex flex-col gap-1 ${block.ordered ? "list-decimal" : "list-disc"}`}>
              {block.items.map((text, j) => (
                <li key={j}>{inline(text)}</li>
              ))}
            </List>
          );
        }
        return (
          <p key={n} className="m-0 whitespace-pre-line">
            {inline(block.text)}
          </p>
        );
      })}
    </div>
  );
}

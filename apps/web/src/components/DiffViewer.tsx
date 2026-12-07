"use client";

import React, { useMemo, useState } from "react";
import { Check, Copy, FileCode2 } from "lucide-react";

interface DiffRow {
  type: "hunk" | "add" | "del" | "ctx";
  oldLine: number | null;
  newLine: number | null;
  text: string;
}

const PY_KEYWORDS = new Set([
  "def",
  "return",
  "if",
  "elif",
  "else",
  "try",
  "finally",
  "except",
  "raise",
  "import",
  "from",
  "in",
  "not",
  "and",
  "or",
  "del",
  "for",
  "while",
  "with",
  "as",
  "None",
  "True",
  "False",
]);

function renderHighlightedCode(text: string): React.ReactNode {
  const trimmed = text.trimStart();
  if (trimmed.startsWith("#")) {
    return <span className="text-zinc-500 italic">{text}</span>;
  }
  const tokens = text.split(/(\s+|[()[\]{}.,:=+*/"-]+)/g);
  return tokens.map((tok, i) => {
    if (PY_KEYWORDS.has(tok)) {
      return (
        <span key={i} className="text-blue-300">
          {tok}
        </span>
      );
    }
    if (
      (tok.startsWith('"') && tok.endsWith('"')) ||
      (tok.startsWith("'") && tok.endsWith("'"))
    ) {
      return (
        <span key={i} className="text-amber-200">
          {tok}
        </span>
      );
    }
    return <React.Fragment key={i}>{tok}</React.Fragment>;
  });
}

function parseUnifiedDiff(diff: string): DiffRow[] {
  const lines = diff.split("\n");
  const rows: DiffRow[] = [];
  let oldNum = 0;
  let newNum = 0;

  for (const line of lines) {
    if (line.startsWith("---") || line.startsWith("+++")) {
      continue;
    }
    const hunkMatch = /^@@ -(\d+)(?:,\d+)? \+(\d+)(?:,\d+)? @@/.exec(line);
    if (hunkMatch) {
      oldNum = parseInt(hunkMatch[1], 10);
      newNum = parseInt(hunkMatch[2], 10);
      rows.push({ type: "hunk", oldLine: null, newLine: null, text: line });
      continue;
    }
    if (line.startsWith("+")) {
      rows.push({ type: "add", oldLine: null, newLine: newNum, text: line.slice(1) });
      newNum += 1;
    } else if (line.startsWith("-")) {
      rows.push({ type: "del", oldLine: oldNum, newLine: null, text: line.slice(1) });
      oldNum += 1;
    } else if (line.length > 0 || rows.length > 0) {
      rows.push({
        type: "ctx",
        oldLine: oldNum || null,
        newLine: newNum || null,
        text: line.startsWith(" ") ? line.slice(1) : line,
      });
      if (oldNum) oldNum += 1;
      if (newNum) newNum += 1;
    }
  }
  return rows;
}

export function DiffViewer({
  diff,
  targetFile,
  summary,
  policyValidated,
}: {
  diff: string;
  targetFile: string;
  summary?: string;
  policyValidated?: boolean;
}) {
  const [copied, setCopied] = useState(false);
  const rows = useMemo(() => parseUnifiedDiff(diff), [diff]);

  async function handleCopy() {
    try {
      if (navigator.clipboard && window.isSecureContext) {
        await navigator.clipboard.writeText(diff);
      } else {
        const ta = document.createElement("textarea");
        ta.value = diff;
        ta.style.position = "fixed";
        ta.style.opacity = "0";
        document.body.appendChild(ta);
        ta.select();
        document.execCommand("copy");
        document.body.removeChild(ta);
      }
      setCopied(true);
      setTimeout(() => setCopied(false), 1800);
    } catch {
      // ignore
    }
  }

  return (
    <div className="space-y-2.5">
      {summary && <p className="text-sm text-zinc-300 leading-relaxed">{summary}</p>}
      <div className="rounded-xl border border-zinc-800 bg-[#0d1016] overflow-hidden">
        <div className="flex items-center justify-between px-3.5 py-2.5 border-b border-zinc-800 bg-zinc-900/70">
          <div className="flex items-center gap-2 text-xs font-mono text-zinc-200">
            <FileCode2 className="w-3.5 h-3.5 text-zinc-400" />
            <span>{targetFile}</span>
            {policyValidated && (
              <span className="px-1.5 py-0.5 rounded bg-emerald-500/15 text-emerald-400 text-[10px]">
                Policy Validated
              </span>
            )}
          </div>
          <button
            type="button"
            onClick={handleCopy}
            className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-md border border-zinc-700 bg-zinc-800/80 hover:bg-zinc-700 text-[11px] font-medium text-zinc-200 transition"
          >
            {copied ? (
              <>
                <Check className="w-3 h-3 text-emerald-400" />
                Copied
              </>
            ) : (
              <>
                <Copy className="w-3 h-3" />
                Copy diff
              </>
            )}
          </button>
        </div>

        <div className="overflow-x-auto text-xs font-mono leading-5">
          <table className="w-full border-collapse">
            <tbody>
              {rows.map((r, idx) => {
                if (r.type === "hunk") {
                  return (
                    <tr key={idx} className="bg-zinc-900/60 text-blue-400">
                      <td colSpan={2} className="w-16 px-2 py-0.5 text-right select-none text-zinc-600" />
                      <td className="px-3 py-0.5 whitespace-pre">{r.text}</td>
                    </tr>
                  );
                }
                const rowBg =
                  r.type === "add"
                    ? "bg-emerald-950/45 text-emerald-200"
                    : r.type === "del"
                      ? "bg-rose-950/45 text-rose-200"
                      : "text-zinc-300";
                const marker = r.type === "add" ? "+" : r.type === "del" ? "-" : " ";
                const markerColor =
                  r.type === "add"
                    ? "text-emerald-400"
                    : r.type === "del"
                      ? "text-rose-400"
                      : "text-zinc-600";

                return (
                  <tr key={idx} className={rowBg}>
                    <td className="w-9 px-2 py-0.5 text-right select-none text-zinc-600 border-r border-zinc-800/70">
                      {r.oldLine ?? ""}
                    </td>
                    <td className="w-9 px-2 py-0.5 text-right select-none text-zinc-600 border-r border-zinc-800/70">
                      {r.newLine ?? ""}
                    </td>
                    <td className="px-3 py-0.5 whitespace-pre">
                      <span className={`inline-block w-4 select-none ${markerColor}`}>{marker}</span>
                      {renderHighlightedCode(r.text)}
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
}

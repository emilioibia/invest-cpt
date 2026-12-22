"use client";

import React from "react";

/**
 * Safe, zero-XSS lightweight Markdown renderer for chat bubbles.
 * Supports **bold**, `inline code`, and line breaks using pure React elements
 * (never uses dangerouslySetInnerHTML).
 */
export function FormattedMessage({ content }: { content: string }) {
  const lines = content.split("\n");

  function renderInline(line: string, lineIdx: number): React.ReactNode[] {
    const tokenRegex = /(\*\*[^*]+\*\*|`[^`]+`)/g;
    const parts = line.split(tokenRegex);
    return parts.map((part, i) => {
      if (part.startsWith("**") && part.endsWith("**") && part.length > 4) {
        return <strong key={`${lineIdx}-b-${i}`}>{part.slice(2, -2)}</strong>;
      }
      if (part.startsWith("`") && part.endsWith("`") && part.length > 2) {
        return (
          <code key={`${lineIdx}-c-${i}`} className="msg-inline-code mono">
            {part.slice(1, -1)}
          </code>
        );
      }
      return <React.Fragment key={`${lineIdx}-t-${i}`}>{part}</React.Fragment>;
    });
  }

  return (
    <div className="msg-formatted">
      {lines.map((line, idx) => (
        <React.Fragment key={idx}>
          {renderInline(line, idx)}
          {idx < lines.length - 1 ? <br /> : null}
        </React.Fragment>
      ))}
    </div>
  );
}

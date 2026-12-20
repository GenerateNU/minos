"use client";

// CodeMirror 6 view for code materials, read only. Code is shown as text and
// never executed.

import { python } from "@codemirror/lang-python";
import { EditorState, type Extension } from "@codemirror/state";
import { EditorView, lineNumbers } from "@codemirror/view";
import { minimalSetup } from "codemirror";
import { useEffect, useRef } from "react";

type Props = {
  value: string;
  label: string;
  fontSize: number;
};

function languageFor(label: string): Extension[] {
  return label.endsWith(".py") ? [python()] : [];
}

function paperTheme(fontSize: number): Extension {
  return EditorView.theme({
    "&": { fontSize: `${fontSize}px`, backgroundColor: "#ebe4d6", color: "#1f1b16" },
    ".cm-content": { fontFamily: "var(--mono)", padding: "12px 0" },
    ".cm-gutters": {
      backgroundColor: "#ebe4d6",
      color: "#8a8174",
      border: "none",
      fontFamily: "var(--mono)",
    },
    "&.cm-focused": { outline: "2px solid #1f1b16" },
    ".cm-cursor": { borderLeftColor: "#1f1b16" },
  });
}

export function CodeView({ value, label, fontSize }: Props) {
  const host = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!host.current) return;
    const editor = new EditorView({
      parent: host.current,
      state: EditorState.create({
        doc: value,
        extensions: [
          minimalSetup,
          lineNumbers(),
          ...languageFor(label),
          paperTheme(fontSize),
          EditorState.readOnly.of(true),
          EditorView.editable.of(false),
          EditorView.lineWrapping,
        ],
      }),
    });
    return () => editor.destroy();
  }, [value, label, fontSize]);

  return <div ref={host} className="border border-rule" />;
}

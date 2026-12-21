"use client";

// CodeMirror 6 view for code materials. Code is only shown or edited as text,
// never executed.

import { python } from "@codemirror/lang-python";
import { Annotation, EditorState, type Extension } from "@codemirror/state";
import { EditorView, lineNumbers } from "@codemirror/view";
import { minimalSetup } from "codemirror";
import { useEffect, useRef } from "react";

type Props = {
  value: string;
  label: string;
  fontSize: number;
  editable?: boolean;
  onChange?: (text: string) => void;
};

// Marks text that came from the relay, so it is not sent back.
const remoteText = Annotation.define<boolean>();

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

export function CodeView({ value, label, fontSize, editable = false, onChange }: Props) {
  const host = useRef<HTMLDivElement>(null);
  const view = useRef<EditorView | null>(null);
  // Read the latest callback from the update listener without rebuilding the editor.
  const changed = useRef(onChange);
  useEffect(() => {
    changed.current = onChange;
  }, [onChange]);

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
          EditorState.readOnly.of(!editable),
          EditorView.editable.of(editable),
          EditorView.lineWrapping,
          EditorView.updateListener.of((update) => {
            // Only local typing reports a change; remote text arrives as a
            // transaction tagged "remote" below.
            const remote = update.transactions.some((t) => t.annotation(remoteText));
            if (update.docChanged && !remote) changed.current?.(update.state.doc.toString());
          }),
        ],
      }),
    });
    view.current = editor;
    return () => editor.destroy();
    // The editor is built once per label; text updates go through the effect below.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [label, fontSize, editable]);

  useEffect(() => {
    const editor = view.current;
    if (!editor || editor.state.doc.toString() === value) return;
    editor.dispatch({
      changes: { from: 0, to: editor.state.doc.length, insert: value },
      annotations: remoteText.of(true),
    });
  }, [value]);

  return <div ref={host} className="border border-rule" />;
}

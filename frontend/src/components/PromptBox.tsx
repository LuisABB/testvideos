import { useState } from "react";
import { copyPrompt } from "../lib/copyPrompt";

export default function PromptBox({
  text,
  title = "Prompt para rehacer el video",
  copyLabel = "Copiar prompt",
}: {
  text: string;
  title?: string;
  copyLabel?: string;
}) {
  const [state, setState] = useState<"idle" | "copied" | "failed">("idle");

  async function onCopy() {
    const copied = await copyPrompt(text);
    setState(copied ? "copied" : "failed");
  }

  if (!text.trim()) return null;

  return (
    <div className="prompt-box">
      <div className="row">
        <strong>{title}</strong>
        <button type="button" onClick={() => void onCopy()}>
          {state === "copied" ? "Copiado" : copyLabel}
        </button>
      </div>
      <pre>{text}</pre>
      {state === "failed" && <p>No se pudo copiar. Selecciona el texto y cópialo a mano.</p>}
    </div>
  );
}

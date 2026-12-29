import PromptBox from "./PromptBox";
import type { PromptCorrection as PromptCorrectionData } from "../types";

export default function PromptCorrection({
  original,
  correction,
}: {
  original?: string;
  correction?: PromptCorrectionData;
}) {
  if (!original?.trim() && !correction) return null;
  const prompt = correction?.prompt_corregido || "";
  const limit = correction?.char_limit || 4000;
  const count = prompt.length;
  const changes = correction?.cambios || [];

  return (
    <section className="card prompt-correction">
      <h2>Análisis del prompt y prompt corregido</h2>
      {original?.trim() && (
        <div className="original-prompt">
          <strong>Prompt con el que se generó el video</strong>
          <pre>{original}</pre>
        </div>
      )}
      {correction?.notice && <p className="notice">{correction.notice}</p>}
      {correction?.analisis && (
        <>
          <h3>Análisis</h3>
          <p>{correction.analisis}</p>
        </>
      )}
      {prompt && (
        <>
          <h3>Prompt corregido</h3>
          <p className="muted char-counter" aria-live="polite">
            {count} / {limit} caracteres
          </p>
          <PromptBox text={prompt} title="Prompt corregido" copyLabel="Copiar prompt corregido" />
        </>
      )}
      {changes.length > 0 && (
        <>
          <h3>Cambios vs. tu prompt</h3>
          <ul className="list">
            {changes.map((item) => (
              <li key={item}>{item}</li>
            ))}
          </ul>
        </>
      )}
    </section>
  );
}

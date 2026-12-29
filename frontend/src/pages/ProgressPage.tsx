import { useEffect, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { request } from "../api";
import type { Analysis } from "../types";

export default function ProgressPage() {
  const { id } = useParams();
  const [analysis, setAnalysis] = useState<Analysis | null>(null);

  useEffect(() => {
    if (!id) return;
    let stop = false;
    async function tick() {
      try {
        const current = await request<Analysis>(`/api/analyses/${id}`);
        if (!stop) setAnalysis(current);
        if (current.status === "running") window.setTimeout(tick, 700);
      } catch (reason) {
        if (!stop) setAnalysis({
          id: id || "",
          video_id: "",
          status: "error",
          progress: 1,
          stage: "Error",
          error: reason instanceof Error ? reason.message : "Error",
          created_at: "",
          finished_at: null,
          summary: null,
          report: null,
        });
      }
    }
    void tick();
    return () => {
      stop = true;
    };
  }, [id]);

  return (
    <>
      <h1>Análisis</h1>
      {!analysis && <p>Consultando el avance…</p>}
      {analysis && (
        <section className="card">
          <p>{Math.round(analysis.progress * 100)} % · {analysis.stage}</p>
          <div className="bar" aria-label="Avance">
            <span style={{ width: `${Math.round(analysis.progress * 100)}%` }} />
          </div>
          <p className="muted">El porcentaje corresponde a la etapa real, no a una simulación. Llega a 100 % solo al terminar.</p>
          {analysis.status === "error" && <p className="error">{analysis.error}</p>}
          {analysis.status === "done" && (
            <Link className="button" to={`/informe/${analysis.id}`}>Ver el informe</Link>
          )}
        </section>
      )}
    </>
  );
}

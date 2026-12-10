import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { request } from "../api";
import RiskBadge from "../components/RiskBadge";
import { findingLabel, formatTime } from "../lib/format";
import type { HistoryItem, Report } from "../types";

export default function Dashboard() {
  const [items, setItems] = useState<HistoryItem[]>([]);
  const [frequent, setFrequent] = useState<{ type: string; count: number }[]>([]);
  const [report, setReport] = useState<Report | null>(null);
  const [error, setError] = useState("");

  useEffect(() => {
    request<{ items: HistoryItem[]; frequent_risks: { type: string; count: number }[] }>("/api/history")
      .then(async (history) => {
        setItems(history.items);
        setFrequent(history.frequent_risks);
        const latest = history.items.find((item) => item.status === "done");
        if (!latest) return;
        const analysis = await request<{ report: Report }>(`/api/analyses/${latest.analysis_id}`);
        setReport(analysis.report);
      })
      .catch((reason: Error) => setError(reason.message));
  }, []);

  const latest = items.find((item) => item.status === "done");
  const pending = (report?.findings ?? []).filter((item) => item.severity !== "info");

  return (
    <>
      <h1>Comprobar el video antes de subirlo</h1>
      <p className="lede">
        Marco mide fotogramas fijos, texto, audio y diferencias con las fotos de tu reloj.
        Una sanción de −4 puntos en TikTok Shop por imágenes estáticas es el motivo del detector visual.
        El resultado no aprueba el video.
      </p>
      {error && <p className="error">{error}</p>}
      <div className="grid two">
        <section className="card">
          <h2>Último análisis</h2>
          {!latest && <p>Todavía no hay videos analizados. El panel no muestra ejemplos.</p>}
          {latest?.summary && (
            <>
              <div className="row">
                <RiskBadge category={latest.summary.category} />
                <strong>{latest.filename}</strong>
              </div>
              <p className="score">{latest.summary.global_risk_score.toFixed(0)}</p>
              <p className="muted">Riesgo estimado de 0 a 100. Confianza del detector: {latest.summary.detector_confidence}.</p>
              <p>{latest.summary.summary}</p>
              <Link className="button" to={`/informe/${latest.analysis_id}`}>Abrir informe</Link>
            </>
          )}
          <div className="actions">
            <Link className="button secondary" to="/video/nuevo">Cargar un video</Link>
          </div>
        </section>
        <section className="card">
          <h2>Riesgos más frecuentes</h2>
          {frequent.length === 0 && <p className="muted">Aparecerán cuando exista al menos un informe real.</p>}
          <ul className="list">
            {frequent.map((item) => (
              <li key={item.type}>{findingLabel(item.type)} · {item.count}</li>
            ))}
          </ul>
        </section>
      </div>
      <section className="card" style={{ marginTop: "1rem" }}>
        <h2>Acciones pendientes</h2>
        {pending.length === 0 && <p className="muted">No hay hallazgos abiertos en el último informe.</p>}
        {pending.map((finding) => (
          <div className="finding" key={finding.id}>
            <header>
              <strong>{finding.title}</strong>
              <span className={`badge ${finding.severity}`}>{finding.severity}</span>
            </header>
            <p className="muted">{formatTime(finding.start_s)} – {formatTime(finding.end_s)}</p>
            <p>{finding.recommendation}</p>
            {report && (
              <Link to={`/informe/${report.analysis_id}`}>Ver en el informe</Link>
            )}
          </div>
        ))}
      </section>
    </>
  );
}

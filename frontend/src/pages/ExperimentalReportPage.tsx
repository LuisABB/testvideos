import { useEffect, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { request } from "../api";
import { formatTime } from "../lib/format";

interface Reading {
  valor: number | null;
  estado: string;
  [key: string]: unknown;
}

interface ExperimentalReport {
  version_experimental: string;
  detector_produccion: string;
  case_id: string;
  archivo: string;
  identificacion: { modo_analisis?: string; duration_s?: number };
  resultado_tiktok: Record<string, unknown>;
  lecturas: {
    A_cumplimiento_visual: Reading;
    B_riesgo_tecnico: Reading;
    C_confianza_analisis: Reading;
    D_similitud_penalizados: Reading;
  };
  timeline: { findings: Array<{ type?: string; start_s?: number; end_s?: number; title?: string }> };
  fotogramas: Array<{ t: number; url: string }>;
  explicacion: string;
  recomendaciones_edicion: string[];
  prohibiciones?: string[];
}

function Metric({ label, reading }: { label: string; reading: Reading }) {
  return (
    <div className="metric">
      <span className="muted">{label}</span>
      <strong>{reading.valor === null || reading.valor === undefined ? reading.estado : reading.valor}</strong>
    </div>
  );
}

export default function ExperimentalReportPage() {
  const { id } = useParams();
  const [report, setReport] = useState<ExperimentalReport | null>(null);
  const [error, setError] = useState("");
  const [cases, setCases] = useState<Array<{ case_id: string; archivo: string }>>([]);

  useEffect(() => {
    request<{ casos_disponibles: Array<{ case_id: string; archivo: string }> }>("/api/experimental/marco21")
      .then((payload) => setCases(payload.casos_disponibles || []))
      .catch(() => setCases([]));
  }, []);

  useEffect(() => {
    if (!id) return;
    setError("");
    setReport(null);
    request<ExperimentalReport>(`/api/experimental/informe/${id}`)
      .then(setReport)
      .catch((err: Error) => setError(err.message || "No se pudo cargar el informe experimental."));
  }, [id]);

  if (!id) {
    return (
      <section className="card">
        <h1>Marco 2.1 experimental</h1>
        <p className="lede">
          Laboratorio de comparaciones y validación humana. Para subir y analizar un video nuevo usa la pestaña Video
          (flujo unificado 2.1.1-exp + motor 2.0.0).
        </p>
        <p className="muted">Elige un caso analizado. No sustituye el informe 2.0.0.</p>
        <ul className="list">
          {cases.map((item) => (
            <li key={item.case_id}>
              <Link to={`/experimental/informe/${item.case_id}`}>{item.archivo || item.case_id}</Link>
            </li>
          ))}
        </ul>
      </section>
    );
  }

  if (error) {
    return (
      <section className="card">
        <h1>Informe experimental</h1>
        <p>{error}</p>
        <Link to="/experimental/informe">Volver al listado</Link>
      </section>
    );
  }

  if (!report) {
    return <p className="muted">Cargando informe experimental…</p>;
  }

  const tiktok = report.resultado_tiktok || {};

  return (
    <div className="stack">
      <section className="card">
        <p className="muted">
          {report.version_experimental} · producción {report.detector_produccion}
        </p>
        <h1>{report.archivo}</h1>
        <p>
          ID {report.case_id}. Modo {report.identificacion?.modo_analisis || "—"}.
          {tiktok.resultado_tiktok_afirmado ? ` Resultado afirmado: ${String(tiktok.resultado_tiktok_afirmado)}.` : ""}
        </p>
        <div className="row metrics">
          <Metric label="A Cumplimiento visual" reading={report.lecturas.A_cumplimiento_visual} />
          <Metric label="B Riesgo técnico" reading={report.lecturas.B_riesgo_tecnico} />
          <Metric label="C Confianza" reading={report.lecturas.C_confianza_analisis} />
          <Metric label="D Similitud penalizados" reading={report.lecturas.D_similitud_penalizados} />
        </div>
        <p>{report.explicacion}</p>
        {(report.prohibiciones || []).map((line) => (
          <p key={line} className="muted">{line}</p>
        ))}
      </section>

      <section className="card">
        <h2>Timeline</h2>
        <ul className="list">
          {(report.timeline?.findings || []).map((item, index) => (
            <li key={`${item.start_s}-${index}`}>
              {formatTime(item.start_s || 0)}–{formatTime(item.end_s || 0)} · {item.title || item.type}
            </li>
          ))}
        </ul>
      </section>

      <section className="card">
        <h2>Fotogramas</h2>
        <div className="evidence">
          {report.fotogramas.map((frame) => (
            <figure key={frame.url}>
              <img src={frame.url} alt="" />
              <figcaption>{formatTime(frame.t)}</figcaption>
            </figure>
          ))}
        </div>
      </section>

      <section className="card">
        <h2>Recomendaciones de edición</h2>
        <ul className="list">
          {report.recomendaciones_edicion.map((tip) => (
            <li key={tip}>{tip}</li>
          ))}
        </ul>
        <Link to={`/informe/${id}`}>Ver informe 2.0.0 si existe</Link>
      </section>
    </div>
  );
}

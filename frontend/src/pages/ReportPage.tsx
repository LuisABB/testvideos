import { useEffect, useRef, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { request } from "../api";
import PromptBox from "../components/PromptBox";
import PromptCorrection from "../components/PromptCorrection";
import Timeline from "../components/Timeline";
import { formatTime, outcomeLabel, safetyVerdict } from "../lib/format";
import {
  claudeTechnicalNote,
  fixesFor,
  footerDisclaimer,
  mainReason,
  mexicoPolicies,
  plainExplanation,
  problemFindings,
  publishChecklist,
} from "../lib/reportView";
import type { Analysis, Report, VideoRecord } from "../types";

interface Comparison {
  before: { filename: string; category_label: string; global_risk_score: number };
  after: { filename: string; category_label: string; global_risk_score: number };
  delta_risk: number;
}

export default function ReportPage() {
  const { id } = useParams();
  const videoRef = useRef<HTMLVideoElement>(null);
  const [report, setReport] = useState<Report | null>(null);
  const [video, setVideo] = useState<VideoRecord | null>(null);
  const [comparison, setComparison] = useState<Comparison | null>(null);
  const [error, setError] = useState("");
  const [outcome, setOutcome] = useState("pendiente");
  const [note, setNote] = useState("");
  const [saved, setSaved] = useState("");

  useEffect(() => {
    if (!id) return;
    request<Analysis>(`/api/analyses/${id}`)
      .then(async (analysis) => {
        if (!analysis.report) throw new Error(analysis.error || "El informe todavía no está.");
        setReport(analysis.report);
        setOutcome(analysis.moderation_outcome || "pendiente");
        setNote(analysis.moderation_note || "");
        const loaded = await request<VideoRecord>(`/api/videos/${analysis.video_id}`);
        setVideo(loaded);
        if (!loaded.parent_id) return;
        const parent = await request<VideoRecord>(`/api/videos/${loaded.parent_id}`);
        const previous = parent.latest_analysis;
        if (previous?.status === "done" && previous.id !== analysis.id) {
          const diff = await request<Comparison>(`/api/analyses/${previous.id}/compare/${analysis.id}`);
          setComparison(diff);
        }
      })
      .catch((reason: Error) => setError(reason.message));
  }, [id]);

  async function saveOutcome(next: string, nextNote: string) {
    if (!id) return;
    setOutcome(next);
    setNote(nextNote);
    try {
      await request(`/api/analyses/${id}/moderation`, {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ outcome: next, note: nextNote }),
      });
      setSaved("Resultado guardado en este equipo. No se consultó a TikTok.");
    } catch (reason) {
      setSaved(reason instanceof Error ? reason.message : "No se pudo guardar el resultado.");
    }
  }

  function seek(seconds: number) {
    if (!videoRef.current) return;
    videoRef.current.currentTime = seconds;
    void videoRef.current.play();
  }

  if (error) return <p className="error">{error}</p>;
  if (!report || !video) return <p>Cargando el informe…</p>;

  const verdict = safetyVerdict(report.global_risk_score);
  const problems = problemFindings(report);
  const fixes = fixesFor(report);
  const checks = publishChecklist(report);
  const policies = mexicoPolicies(report);
  const claudeNote = claudeTechnicalNote(report);
  const visual = report.modules.visual;

  return (
    <>
      <section className={`safety-hero ${verdict.band}`} aria-label="Seguridad estimada">
        <p className="safety-kicker">Seguridad estimada</p>
        <p className="safety-score">{verdict.safety.toFixed(2)}</p>
        <p className="safety-label">{verdict.label}</p>
      </section>
      <p className="report-reason">{mainReason(report)}</p>
      <p className="muted">{report.filename}</p>

      <div className="stage" style={{ margin: "1rem 0" }}>
        <video ref={videoRef} src={video.file_url} controls playsInline />
      </div>

      {report.modules.product?.comparison && (report.modules.product.comparison.pairs?.length ?? 0) > 0 && (
        <section className="card">
          <h2>Coincidencia con el producto</h2>
          <p className="muted">{report.modules.product.status_detail}</p>
          {report.modules.product.comparison.origin_note
            && !(report.modules.product.status_detail || "").includes(report.modules.product.comparison.origin_note) && (
            <p>{report.modules.product.comparison.origin_note}</p>
          )}
          <p>{report.modules.product.comparison.caption || "Foto de referencia vs. Cuadro del video"}</p>
          <div className="compare-list">
            {report.modules.product.comparison.pairs?.map((pair) => (
              <article className={`compare-pair ${pair.mismatch ? "mismatch" : ""}`} key={`${pair.frame_url}-${pair.t}`}>
                <figure>
                  <img src={pair.reference_url} alt="Foto de referencia" />
                  <figcaption>Foto de referencia</figcaption>
                  {(pair.matching_reference_urls?.length ?? 0) > 0 && (
                    <div className="compare-extra">
                      {pair.matching_reference_urls?.map((url) => (
                        <img key={url} src={url} alt="Variante del grupo" />
                      ))}
                    </div>
                  )}
                </figure>
                <figure>
                  <img src={pair.frame_url} alt="Cuadro del video" />
                  <figcaption>Cuadro del video · {formatTime(pair.t)}</figcaption>
                </figure>
                {(pair.judges?.length ?? 0) > 0 && (
                  <div className="judge-notes">
                    <p className="muted">
                      {(pair.judges?.filter((judge) => judge.ran).length ?? 0) < 2
                        ? "En este cuadro no corrieron los dos jueces."
                        : pair.judges_agreed
                          ? "Los jueces coinciden en este cuadro."
                          : "Los jueces no coinciden en este cuadro."}
                    </p>
                    <ul className="list">
                      {pair.judges?.map((judge) => (
                        <li key={judge.id}>
                          <strong>{judge.label}</strong>
                          {": "}
                          {!judge.ran
                            ? (judge.detail || "No se ejecutó.")
                            : judge.flagged
                              ? (judge.reason || "Marcó un desajuste.")
                              : "No marcó este cuadro."}
                        </li>
                      ))}
                    </ul>
                  </div>
                )}
              </article>
            ))}
          </div>
        </section>
      )}

      <section className="card">
        <h2>Problemas encontrados</h2>
        {problems.length === 0 && <p>No hay problemas en los controles de este video.</p>}
        {problems.map((finding) => (
          <article className="finding" key={finding.id}>
            <header>
              <strong>{finding.title}</strong>
              <button type="button" className="secondary" onClick={() => seek(finding.start_s)}>
                {formatTime(finding.start_s)} – {formatTime(finding.end_s)}
              </button>
            </header>
            <p>{plainExplanation(finding)}</p>
            {finding.evidence.length > 0 && (
              <div className="evidence">
                {finding.evidence.map((shot) => (
                  <figure key={shot.url}>
                    <img src={shot.url} alt="" />
                    <figcaption>{shot.t === null ? "Referencia" : formatTime(shot.t)}</figcaption>
                  </figure>
                ))}
              </div>
            )}
          </article>
        ))}
      </section>

      <section className="card">
        <h2>Cómo corregirlo</h2>
        <PromptBox text={report.prompt_mejora || ""} />
        {fixes.length === 0 && <p>No hay una corrección concreta en este informe.</p>}
        <ul className="list">
          {fixes.map((item) => (
            <li key={item.text}>
              {item.text}
              {item.ranges.length > 0 && <span className="muted"> ({item.ranges.join(", ")})</span>}
            </li>
          ))}
        </ul>
      </section>

      <section className="card">
        <h2>Antes de publicar</h2>
        {checks.map((item) => (
          <p key={item.id}>
            <span className={`badge ${item.state}`}>{item.state.replaceAll("_", " ")}</span> {item.text}
          </p>
        ))}
        <label>
          Resultado de moderación, anotado por ti
          <select value={outcome} onChange={(event) => void saveOutcome(event.target.value, note)}>
            <option value="pendiente">{outcomeLabel("pendiente")}</option>
            <option value="sancionado">{outcomeLabel("sancionado")}</option>
            <option value="sin_sancion_conocida">{outcomeLabel("sin_sancion_conocida")}</option>
            <option value="aceptado">{outcomeLabel("aceptado")}</option>
          </select>
        </label>
        <label>
          Nota
          <input value={note} onChange={(event) => setNote(event.target.value)} onBlur={() => void saveOutcome(outcome, note)} />
        </label>
        {saved && <p className="formula">{saved}</p>}
        <div className="actions">
          <Link className="button" to={`/video/nuevo?parent=${video.id}`}>Subir la versión corregida</Link>
        </div>
      </section>

      <section className="card">
        <h2>Políticas de México que aplican</h2>
        {policies.length === 0 && <p className="muted">Ninguna ficha de México quedó ligada a un hallazgo de este video.</p>}
        {policies.map((rule) => (
          <article key={rule.id}>
            <strong>{rule.title}</strong>
            <p>{rule.summary}</p>
            {rule.source_url && <p><a href={rule.source_url}>{rule.source_url}</a></p>}
          </article>
        ))}
      </section>

      {comparison && (
        <section className="card">
          <h2>Comparación de versiones</h2>
          <p>{comparison.before.filename}: riesgo {comparison.before.global_risk_score}.</p>
          <p>{comparison.after.filename}: riesgo {comparison.after.global_risk_score}.</p>
          <p>Cambio del riesgo estimado: {comparison.delta_risk}.</p>
        </section>
      )}

      <PromptCorrection original={report.prompt_entrada} correction={report.prompt_correccion} />

      <details className="card tech-detail">
        <summary>Ver detalle técnico</summary>
        <p>Riesgo visual efectivo: {visual.risk_score ?? "—"}.</p>
        <p className="formula">{visual.score_formula}</p>
        <p>Confianza del detector: {report.detector_confidence}. {report.confidence_formula}</p>
        <p className="formula">{report.global_formula}</p>
        <ul className="list">
          {Object.entries(report.global_components).map(([key, part]) => (
            <li key={key}>{key}: riesgo {part.risk_score} × peso {part.normalized_weight} = {part.contribution}</li>
          ))}
        </ul>
        {report.metricas && (
          <ul className="list">
            <li>Cumplimiento visual: {report.metricas.cumplimiento_visual?.valor ?? "—"}</li>
            <li>
              Riesgo técnico: {report.metricas.riesgo_tecnico?.valor ?? "—"}
              {report.metricas.riesgo_tecnico?.nota ? `. ${report.metricas.riesgo_tecnico.nota}` : ""}
            </li>
            <li>Confianza del bloque unificado: {report.metricas.confianza?.valor ?? "—"}</li>
          </ul>
        )}
        {report.modules_status && report.modules_status.length > 0 && (
          <ul className="list">
            {report.modules_status.map((item) => (
              <li key={`${item.module}-${item.status}`}><strong>{item.module}</strong>: {item.status}. {item.detail}</li>
            ))}
          </ul>
        )}
        <Timeline duration={video.duration_s} segments={visual.segments ?? []} onSeek={seek} />
        {(["openai", "claude"] as const).map((provider) => {
          const segments = report.segmentos_ia?.[provider] ?? [];
          if (!segments.length) return null;
          return (
            <div key={provider}>
              <h3>{provider}</h3>
              <ul className="list">
                {segments.map((segment, index) => (
                  <li key={`${provider}-${index}`}>{segment.inicio ?? "?"}–{segment.fin ?? "?"} s · {segment.tipo_visual}</li>
                ))}
              </ul>
            </div>
          );
        })}
        {claudeNote && <p>{claudeNote}</p>}
      </details>

      <p className="report-footer">{footerDisclaimer(report.disclaimer)}</p>
    </>
  );
}

import { useEffect, useRef, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { request } from "../api";
import RiskBadge from "../components/RiskBadge";
import Timeline from "../components/Timeline";
import { formatTime, outcomeLabel, safetyVerdict } from "../lib/format";
import { loopReviewFinding, pendingChecks, recommendationFor } from "../lib/reportChecks";
import type { Analysis, Finding, ModuleBlock, Report, VideoRecord } from "../types";

interface Comparison {
  before: { filename: string; category_label: string; global_risk_score: number };
  after: { filename: string; category_label: string; global_risk_score: number };
  delta_risk: number;
  resolved_types: string[];
  remaining_types: string[];
  new_types: string[];
}

function FindingBlock({ finding, onSeek }: { finding: Finding; onSeek: (seconds: number) => void }) {
  return (
    <article className="finding">
      <header>
        <strong>{finding.title}</strong>
        <span className={`badge ${finding.severity}`}>{finding.severity}</span>
      </header>
      <p className="muted">{formatTime(finding.start_s)} – {formatTime(finding.end_s)}</p>
      <p>{finding.reason}</p>
      <p className="formula">
        {finding.metric_name} = {finding.metric_value}. {finding.metric_formula}
        <br />
        Gravedad técnica: {finding.technical_severity ?? "—"}
        {finding.technical_severity_basis ? `. ${finding.technical_severity_basis}` : ""}
        <br />
        Confianza del detector: {finding.confidence}. {finding.confidence_basis}
      </p>
      <p><strong>Corrección:</strong> {recommendationFor(finding)}</p>
      <button type="button" className="secondary" onClick={() => onSeek(finding.start_s)}>Reproducir desde aquí</button>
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
  );
}

function ModuleCard({ module, onSeek }: { module: ModuleBlock; onSeek: (seconds: number) => void }) {
  return (
    <section className="card">
      <div className="row">
        <h2>{module.title}</h2>
        <RiskBadge category={module.category} />
      </div>
      <p>{module.status_detail}</p>
      <p className="muted">
        Riesgo del módulo: {module.risk_score === null ? "no calculado" : module.risk_score}
        {module.confidence !== null && ` · Confianza: ${module.confidence}`}
      </p>
      <p className="formula">{module.score_formula}</p>
      {module.shots && module.shots.length > 0 && (
        <ul className="list">
          {module.shots.map((shot) => (
            <li key={`${shot.start_s}-${shot.end_s}`}>
              Plano {formatTime(shot.start_s)}–{formatTime(shot.end_s)} · {shot.duration_s.toFixed(2)} s
              · proporción quieta {(shot.static_ratio * 100).toFixed(0)}%
            </li>
          ))}
        </ul>
      )}
      {module.loop_observation && !module.findings.some((item) => item.type === "loop" || item.type === "loop_revision") && (
        <p className="formula">
          Bucle para revisar: {formatTime(module.loop_observation.start_s)}–{formatTime(module.loop_observation.end_s)}
          {" "}({module.loop_observation.duration_s} s, periodo {module.loop_observation.period_s} s).
          No afirma una infracción de TikTok y no cambia el riesgo calculado.
        </p>
      )}
      {module.notes.map((note) => <p key={note}>{note}</p>)}
      {module.model_comment && (
        <blockquote className="formula">Comentario del modelo, a partir de fotogramas sueltos: {module.model_comment}</blockquote>
      )}
      {module.findings.map((finding) => (
        <FindingBlock key={finding.id} finding={finding} onSeek={onSeek} />
      ))}
      {module.findings.length === 0 && <p className="muted">Sin hallazgos en este módulo.</p>}
    </section>
  );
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
      setSaved("Resultado guardado en este equipo. No se consultó a TikTok y el informe medido no se reescribió.");
    } catch (reason) {
      setSaved(reason instanceof Error ? reason.message : "No se pudo guardar el resultado.");
    }
  }

  function seek(seconds: number) {
    if (!videoRef.current) return;
    videoRef.current.currentTime = seconds;
    void videoRef.current.play();
    videoRef.current.scrollIntoView({ behavior: "smooth", block: "center" });
  }

  if (error) return <p className="error">{error}</p>;
  if (!report || !video) return <p>Cargando el informe…</p>;
  const audio = report.modules.audio;
  const fragments = audio.ocr_fragments ?? [];
  const loopReview = loopReviewFinding(report);
  const visibleFindings = loopReview
    ? [...report.findings, loopReview].sort((left, right) => left.start_s - right.start_s || left.end_s - right.end_s)
    : report.findings;
  const visualModule = loopReview
    ? { ...report.modules.visual, findings: [...report.modules.visual.findings, loopReview] }
    : report.modules.visual;
  const pending = pendingChecks(report, outcome);
  const verdict = safetyVerdict(report.global_risk_score);
  const rawPeak = report.modules.visual.technical_severity_peak_raw;
  const badgeCategory = verdict.band === "bajo" ? "sin_alertas_importantes" : verdict.band === "alto" ? "riesgo_alto" : "revisar";

  return (
    <>
      <section className={`safety-hero ${verdict.band}`} aria-label="Seguridad estimada">
        <p className="safety-kicker">Seguridad estimada</p>
        <p className="safety-score">{verdict.safety.toFixed(2)}</p>
        <p className="safety-label">{verdict.label}</p>
        <p className="disclaimer">{report.disclaimer}</p>
      </section>
      <h1>Informe</h1>
      <div className="row">
        <span className={`badge ${badgeCategory}`}>{verdict.label}</span>
        <span>{report.filename}</span>
      </div>

      <section className="card">
        <h2>1. Resumen ejecutivo</h2>
        {report.pipeline_version && (
          <p className="formula">
            Pipeline {report.pipeline_version} · motor técnico {report.detector_tecnico || report.detector_version || "2.0.0"}
            {report.analyzed_at ? ` · ${report.analyzed_at}` : ""}
            {report.models?.openai ? ` · OpenAI ${report.models.openai}` : ""}
            {report.models?.claude ? ` · Claude ${report.models.claude}` : ""}
          </p>
        )}
        <p><strong>Resultado de moderación:</strong> {outcomeLabel(outcome)}. No sale del cálculo del detector.</p>
        <p><strong>Riesgo visual:</strong> {report.modules.visual.risk_score ?? "—"}.</p>
        <p><strong>Gravedad que entra al riesgo:</strong> {report.visual_severity_peak ?? "—"}. No es una probabilidad de sanción.</p>
        {rawPeak != null && rawPeak !== report.visual_severity_peak && (
          <p>
            <strong>Gravedad de píxeles quietos (nota):</strong> {rawPeak}. No entra al riesgo porque el presentador se mueve dentro del plano.
          </p>
        )}
        <p><strong>Riesgo global estimado:</strong> {report.global_risk_score.toFixed(2)}.</p>
        <p><strong>Confianza de la medición:</strong> {report.detector_confidence}. Versión del detector: {report.detector_version ?? "anterior a 2.0.0"}.</p>
        <p>Estas lecturas se mantienen separadas. Ninguna aprueba el video ni predice una sanción de TikTok.</p>

        {report.metricas && (
          <>
            <h3>Métricas separadas (unificado)</h3>
            <p className="muted">{report.metricas.disclaimer}</p>
            <ul className="list">
              <li>
                Cumplimiento visual: {report.metricas.cumplimiento_visual?.valor ?? "—"}
                {report.metricas.cumplimiento_visual?.estado ? ` (${report.metricas.cumplimiento_visual.estado})` : ""}
              </li>
              <li>
                Riesgo técnico: {report.metricas.riesgo_tecnico?.valor ?? "—"}
                {report.metricas.riesgo_tecnico?.origen ? ` · ${report.metricas.riesgo_tecnico.origen}` : ""}
                {report.metricas.riesgo_tecnico?.nota ? `. ${report.metricas.riesgo_tecnico.nota}` : ""}
              </li>
              <li>Confianza: {report.metricas.confianza?.valor ?? "—"}</li>
              <li>
                Similitud con videos penalizados (patrón local): {report.metricas.similitud_penalizados?.valor ?? "—"}
                {report.metricas.similitud_penalizados?.n_referencia != null
                  ? ` · n_ref=${report.metricas.similitud_penalizados.n_referencia}`
                  : ""}
              </li>
            </ul>
          </>
        )}

        {report.modules_status && report.modules_status.length > 0 && (
          <>
            <h3>Módulos ejecutados / pendientes</h3>
            <ul className="list">
              {report.modules_status.map((item) => (
                <li key={`${item.module}-${item.status}`}>
                  <strong>{item.module}</strong>: {item.status}
                  {item.model ? ` (${item.model})` : ""} — {item.detail}
                </li>
              ))}
            </ul>
          </>
        )}
        <h3>Comprobaciones pendientes</h3>
        {pending.length === 0 && <p>No hay comprobaciones pendientes en los controles ejecutados.</p>}
        <ul className="list">
          {pending.map((item) => (
            <li key={item.id}><strong>{item.estado.replaceAll("_", " ")}.</strong> {item.texto}</li>
          ))}
        </ul>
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
          Nota de esa revisión
          <input value={note} onChange={(event) => setNote(event.target.value)} onBlur={() => void saveOutcome(outcome, note)} />
        </label>
        {saved && <p className="formula">{saved}</p>}
        <p>{report.summary}</p>
        <p className="formula">{report.global_formula}</p>
        <ul className="list">
          {Object.entries(report.global_components).map(([key, part]) => (
            <li key={key}>{key}: riesgo {part.risk_score} × peso {part.normalized_weight} = {part.contribution}</li>
          ))}
        </ul>
      </section>

      <div className="stage" style={{ margin: "1rem 0" }}>
        <video ref={videoRef} src={video.file_url} controls playsInline />
      </div>
      <Timeline duration={video.duration_s} segments={report.modules.visual.segments ?? []} onSeek={seek} />

      <div className="grid" style={{ marginTop: "1rem" }}>
        <ModuleCard module={{ ...visualModule, title: "2. Riesgo visual" }} onSeek={seek} />
        <ModuleCard module={{ ...report.modules.commercial, title: "3. Riesgo de contenido comercial" }} onSeek={seek} />
        <ModuleCard module={{ ...report.modules.product, title: "4. Riesgo de fidelidad del producto" }} onSeek={seek} />
        <ModuleCard module={{ ...report.modules.ai, title: "5. Riesgo de contenido generado por IA" }} onSeek={seek} />
      </div>

      <section className="card" style={{ marginTop: "1rem" }}>
        <h2>6. Audio y texto en pantalla</h2>
        <p>{audio.status_detail}</p>
        <p>{audio.has_audio ? "Hay pista de audio." : "No hay pista de audio. Eso no se marca como infracción automática."}</p>
        {audio.silence && (
          <p className="formula">
            Silencio acumulado: {audio.silence.silent_s} s.
            {audio.silence.mean_volume_db !== null && ` Volumen medio: ${audio.silence.mean_volume_db} dB. `}
            {audio.silence.formula}
          </p>
        )}
        {audio.transcript && <p className="muted">{audio.transcript.detail}</p>}
        {audio.transcript?.text && <p>{audio.transcript.text}</p>}
        {audio.music && <p className="muted">{audio.music.detail}</p>}
        <h3>Texto detectado</h3>
        {fragments.length === 0 && <p className="muted">No hay fragmentos de OCR en este informe.</p>}
        <ul className="list">
          {fragments.map((fragment) => (
            <li key={`${fragment.t}-${fragment.text}`}>
              <button type="button" className="secondary" onClick={() => seek(fragment.t)}>{formatTime(fragment.t)}</button>
              {" "}{fragment.text}
              {fragment.ocr_confidence !== undefined && <span className="muted"> · confianza OCR {fragment.ocr_confidence}</span>}
            </li>
          ))}
        </ul>
        {audio.findings.map((finding) => <FindingBlock key={finding.id} finding={finding} onSeek={seek} />)}
      </section>

      <section className="card">
        <h2>7. Línea de tiempo</h2>
        {visibleFindings.map((finding) => (
          <div className="finding" key={`line-${finding.id}`}>
            <button type="button" className="secondary" onClick={() => seek(finding.start_s)}>
              {formatTime(finding.start_s)} – {formatTime(finding.end_s)}
            </button>
            {" "}{finding.title}
          </div>
        ))}
      </section>

      <section className="card">
        <h2>8. Capturas</h2>
        <div className="evidence">
          {report.findings.flatMap((finding) => finding.evidence.map((shot) => (
            <figure key={`${finding.id}-${shot.url}`}>
              <img src={shot.url} alt={finding.title} />
              <figcaption>{finding.title} · {shot.t === null ? "referencia" : formatTime(shot.t)}</figcaption>
            </figure>
          )))}
        </div>
      </section>

      {(report.segmentos_ia?.openai?.length || report.segmentos_ia?.claude?.length) ? (
        <section className="card">
          <h2>Segmentos IA (2.1.1-exp)</h2>
          <p className="muted">
            Timestamps y tipo visual por proveedor. No son una infracción automática.
            {report.muestreo_ia?.reutilizado_batch === false && " Muestreo fresco de esta corrida."}
            {report.muestreo_ia?.n_frames != null && ` Frames: ${report.muestreo_ia.n_frames}.`}
          </p>
          {(["openai", "claude"] as const).map((provider) => {
            const segs = report.segmentos_ia?.[provider] || [];
            if (!segs.length) return null;
            return (
              <div key={provider}>
                <h3>{provider}</h3>
                <ul className="list">
                  {segs.map((seg, index) => (
                    <li key={`${provider}-${index}-${seg.inicio}-${seg.fin}`}>
                      <button
                        type="button"
                        className="secondary"
                        onClick={() => seg.inicio != null && seek(Number(seg.inicio))}
                      >
                        {seg.inicio ?? "?"}–{seg.fin ?? "?"} s
                      </button>
                      {" "}
                      <strong>{seg.tipo_visual}</strong>
                      {seg.descripcion ? ` — ${seg.descripcion}` : ""}
                      {seg.evidencia_visual ? (
                        <span className="muted"> · Evidencia: {seg.evidencia_visual}</span>
                      ) : null}
                    </li>
                  ))}
                </ul>
              </div>
            );
          })}
        </section>
      ) : null}

      {(report.contradicciones_modelos?.length || report.inconsistencias_modelo?.length) ? (
        <section className="card">
          <h2>Contradicciones y coherencia</h2>
          {report.contradicciones_modelos && report.contradicciones_modelos.length > 0 && (
            <>
              <h3>OpenAI vs Claude</h3>
              <ul className="list">
                {report.contradicciones_modelos.map((item) => (
                  <li key={`${item.campo}-${item.status}`}>
                    <strong>{item.campo}</strong>: OpenAI={String(item.openai)} · Claude={String(item.claude)} ({item.status})
                  </li>
                ))}
              </ul>
            </>
          )}
          {report.inconsistencias_modelo && report.inconsistencias_modelo.length > 0 && (
            <>
              <h3>Inconsistencias narrativa ↔ JSON</h3>
              <ul className="list">
                {report.inconsistencias_modelo.map((item, index) => (
                  <li key={`inc-${index}`}>
                    [{String(item.provider || "?")}] {String(item.codigo || "")}: {String(item.detalle || "")}
                    {item.inicio != null ? ` (${String(item.inicio)}–${String(item.fin)} s)` : ""}
                  </li>
                ))}
              </ul>
            </>
          )}
        </section>
      ) : null}

      <section className="card">
        <h2>9. Cómo corregirlo</h2>
        {report.recomendaciones && report.recomendaciones.length > 0 ? (
          <ul className="list">
            {report.recomendaciones.map((rec, index) => (
              <li key={`rec-${rec.codigo}-${index}`}>
                {rec.inicio != null ? (
                  <button type="button" className="secondary" onClick={() => seek(Number(rec.inicio))}>
                    {formatTime(Number(rec.inicio))}
                  </button>
                ) : null}
                {" "}{rec.texto}
                {rec.fuente ? <span className="muted"> · {rec.fuente}</span> : null}
              </li>
            ))}
          </ul>
        ) : (
          <ul className="list">
            {visibleFindings.filter((item) => item.severity !== "info").map((finding) => (
              <li key={`fix-${finding.id}`}>
                <button type="button" className="secondary" onClick={() => seek(finding.start_s)}>{formatTime(finding.start_s)}</button>
                {" "}{recommendationFor(finding)}
              </li>
            ))}
          </ul>
        )}
        <p className="muted">Las recomendaciones corrigen el video. No estiman la probabilidad de sanción de TikTok.</p>
        <div className="actions">
          <Link className="button" to={`/video/nuevo?parent=${video.id}`}>Subir la versión corregida</Link>
          <Link className="button secondary" to="/experimental/informe">Laboratorio 2.1 exp</Link>
        </div>
      </section>

      <section className="card">
        <h2>10. Lista antes de publicar</h2>
        {report.checklist.map((item) => (
          <p key={item.id}><span className={`badge ${item.state}`}>{item.state.replaceAll("_", " ")}</span> {item.text}</p>
        ))}
      </section>

      {comparison && (
        <section className="card">
          <h2>Comparación de versiones</h2>
          <p>{comparison.before.filename}: {comparison.before.category_label}, riesgo {comparison.before.global_risk_score}.</p>
          <p>{comparison.after.filename}: {comparison.after.category_label}, riesgo {comparison.after.global_risk_score}.</p>
          <p>Cambio del riesgo estimado: {comparison.delta_risk}.</p>
          <p>Tipos que ya no aparecen: {comparison.resolved_types.join(", ") || "ninguno"}.</p>
          <p>Tipos que siguen: {comparison.remaining_types.join(", ") || "ninguno"}.</p>
          <p>Tipos nuevos: {comparison.new_types.join(", ") || "ninguno"}.</p>
        </section>
      )}

      <section className="card">
        <h2>Políticas registradas</h2>
        <p className="muted">Ninguna queda marcada como cumplida. Si la fecha de consulta está vacía, hay que verificarla a mano.</p>
        {report.policies.map((rule) => (
          <article className="finding" key={rule.id}>
            <header>
              <strong>{rule.title}</strong>
              <span className="badge info">{rule.market}</span>
            </header>
            <p>{rule.summary}</p>
            <p className="muted">
              Consulta: {rule.consulted_at || "pendiente"}.
              Actualización conocida: {rule.known_updated_at || "no consta"}.
              Certeza: {rule.certainty}.
            </p>
            {rule.source_url && <p><a href={rule.source_url} target="_blank" rel="noreferrer">{rule.source_url}</a></p>}
            {rule.related_evidence.length > 0 && <p>Evidencia de este video: {rule.related_evidence.join(" · ")}</p>}
          </article>
        ))}
      </section>

      <section className="card">
        <h2>Limitaciones</h2>
        <ul className="list">
          {report.limitations.map((item) => <li key={item}>{item}</li>)}
        </ul>
      </section>
    </>
  );
}

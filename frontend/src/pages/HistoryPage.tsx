import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { request } from "../api";
import { outcomeLabel, safetyVerdict } from "../lib/format";
import type { HistoryItem } from "../types";

function HistorySafety({ risk }: { risk: number }) {
  const verdict = safetyVerdict(risk);
  const tone = verdict.band === "bajo" ? "sin_alertas_importantes" : verdict.band === "alto" ? "riesgo_alto" : "revisar";
  return (
    <div className={`history-safety ${verdict.band}`}>
      <span className="history-safety-score">{verdict.safety.toFixed(2)}</span>
      <span className={`badge ${tone}`}>{verdict.label}</span>
    </div>
  );
}

export default function HistoryPage() {
  const [items, setItems] = useState<HistoryItem[]>([]);
  const [note, setNote] = useState("");
  const [error, setError] = useState("");

  function load() {
    request<{ items: HistoryItem[]; calibration_note?: string }>("/api/history")
      .then((payload) => {
        setItems(payload.items);
        setNote(payload.calibration_note || "");
      })
      .catch((reason: Error) => setError(reason.message));
  }

  useEffect(load, []);

  async function remove(videoId: string) {
    await request(`/api/videos/${videoId}`, { method: "DELETE" });
    load();
  }

  return (
    <>
      <h1>Historial</h1>
      <p className="lede">Cada fila guarda la medición, la versión del detector y el resultado de moderación que anotas a mano.</p>
      {note && <p className="formula">{note}</p>}
      {error && <p className="error">{error}</p>}
      <div className="card">
        {items.length === 0 && <p>No hay análisis guardados.</p>}
        <table>
          <thead>
            <tr><th>Video</th><th>Medición</th><th>Moderación</th><th></th></tr>
          </thead>
          <tbody>
            {items.map((item) => (
              <tr key={item.analysis_id}>
                <td>
                  {item.filename}
                  <div className="muted">{new Date(item.created_at).toLocaleString()}</div>
                </td>
                <td>
                  {item.global_risk_score != null ? (
                    <HistorySafety risk={item.global_risk_score} />
                  ) : (
                    item.status
                  )}
                  {item.global_risk_score != null && (
                    <div className="muted">
                      Riesgo {item.global_risk_score} · detector {item.detector_version ?? "anterior"}
                    </div>
                  )}
                  {item.real_motion_s != null && (
                    <div className="muted">
                      Movimiento {item.real_motion_s} s · tramo quieto más largo {item.longest_low_variation_s ?? "—"} s
                    </div>
                  )}
                </td>
                <td>{outcomeLabel(item.moderation_outcome)}</td>
                <td className="row">
                  {item.status === "done" && <Link to={`/informe/${item.analysis_id}`}>Informe</Link>}
                  <Link to={`/video/${item.video_id}`}>Video</Link>
                  <button className="danger" type="button" onClick={() => void remove(item.video_id)}>Eliminar</button>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </>
  );
}

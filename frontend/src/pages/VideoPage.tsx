import { useEffect, useRef, useState } from "react";
import { Link, useNavigate, useParams, useSearchParams } from "react-router-dom";
import { postForm, request } from "../api";
import RiskBadge from "../components/RiskBadge";
import Timeline from "../components/Timeline";
import { formatDuration, formatTime } from "../lib/format";
import type { VideoRecord } from "../types";

export default function VideoPage() {
  const { id } = useParams();
  const [params] = useSearchParams();
  const navigate = useNavigate();
  const videoRef = useRef<HTMLVideoElement>(null);
  const [video, setVideo] = useState<VideoRecord | null>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [over, setOver] = useState(false);
  const parent = params.get("parent");

  useEffect(() => {
    if (!id) return;
    request<VideoRecord>(`/api/videos/${id}`)
      .then(setVideo)
      .catch((reason: Error) => setError(reason.message));
  }, [id]);

  async function upload(file: File) {
    setBusy(true);
    setError("");
    const body = new FormData();
    body.append("file", file);
    if (parent) body.append("parent_id", parent);
    try {
      const created = await postForm<VideoRecord>("/api/videos", body);
      navigate(`/video/${created.id}`);
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "No se pudo cargar el video.");
    } finally {
      setBusy(false);
    }
  }

  function seek(seconds: number) {
    if (!videoRef.current) return;
    videoRef.current.currentTime = seconds;
    void videoRef.current.play();
  }

  async function analyze() {
    if (!video) return;
    setBusy(true);
    try {
      const started = await request<{ analysis_id: string }>(`/api/videos/${video.id}/analyze`, { method: "POST" });
      navigate(`/analisis/${started.analysis_id}`);
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "No se pudo analizar.");
      setBusy(false);
    }
  }

  if (!id) {
    return (
      <>
        <h1>{parent ? "Versión corregida" : "Cargar video"}</h1>
        <p className="lede">
          MP4, MOV o WebM. El archivo original no se modifica. Si el códec no se puede leer, la carga se rechaza
          y no se inventa un resultado. Al analizar se ejecuta el flujo unificado (motor técnico 2.0.0 + IA
          segmentada 2.1.1-exp si está habilitada en Ajustes). Ningún score es probabilidad de sanción TikTok.
        </p>
        {error && <p className="error">{error}</p>}
        <div
          className={`drop ${over ? "over" : ""}`}
          onDragOver={(event) => {
            event.preventDefault();
            setOver(true);
          }}
          onDragLeave={() => setOver(false)}
          onDrop={(event) => {
            event.preventDefault();
            setOver(false);
            const file = event.dataTransfer.files[0];
            if (file) void upload(file);
          }}
        >
          <p>Arrastra el video aquí o elige un archivo.</p>
          <input
            type="file"
            accept="video/mp4,video/quicktime,video/webm,.mp4,.mov,.webm"
            disabled={busy}
            onChange={(event) => {
              const file = event.target.files?.[0];
              if (file) void upload(file);
            }}
          />
          {busy && <p>Subiendo y leyendo metadatos…</p>}
        </div>
      </>
    );
  }

  const segments = video?.latest_analysis?.report?.modules.visual.segments ?? [];
  return (
    <>
      <h1>{video?.filename ?? "Video"}</h1>
      {error && <p className="error">{error}</p>}
      {!video && !error && <p>Cargando…</p>}
      {video && (
        <div className="grid two">
          <section>
            <div className="stage">
              <video ref={videoRef} src={video.file_url} controls playsInline />
            </div>
            <Timeline duration={video.duration_s} segments={segments} onSeek={seek} />
            <div className="thumbs">
              {video.thumbnails.map((thumb) => (
                <button key={thumb.url} type="button" onClick={() => seek(thumb.t)}>
                  <img src={thumb.url} alt="" />
                  <small>{formatTime(thumb.t)}</small>
                </button>
              ))}
            </div>
          </section>
          <aside className="card">
            <div className="meta">
              <span>{formatDuration(video.duration_s)}</span>
              <span>{video.width}×{video.height}</span>
              <span>{video.aspect}</span>
              <span>{video.fps ? `${video.fps} fps` : "fps no disponible"}</span>
              <span>{video.has_audio ? `Audio ${video.audio_codec || ""}` : "Sin pista de audio"}</span>
              <span>{video.video_codec}</span>
            </div>
            {video.latest_analysis?.summary && (
              <p>
                <RiskBadge category={video.latest_analysis.summary.category} />
              </p>
            )}
            <div className="actions">
              <button type="button" disabled={busy} onClick={() => void analyze()}>Analizar</button>
              {video.latest_analysis?.status === "done" && (
                <Link className="button secondary" to={`/informe/${video.latest_analysis.id}`}>Ver informe</Link>
              )}
              <Link className="button secondary" to={`/video/nuevo?parent=${video.id}`}>Subir versión corregida</Link>
            </div>
            <p className="muted">
              Cada «Analizar» crea un análisis nuevo (no reutiliza corridas batch). La versión corregida se guarda
              aparte. El laboratorio «2.1 exp» sirve para validación humana y comparaciones, no para subir el video.
            </p>
          </aside>
        </div>
      )}
    </>
  );
}

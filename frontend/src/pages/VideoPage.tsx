import { useEffect, useRef, useState } from "react";
import { Link, useNavigate, useParams, useSearchParams } from "react-router-dom";
import { postForm, request } from "../api";
import RiskBadge from "../components/RiskBadge";
import Timeline from "../components/Timeline";
import { formatDuration, formatTime } from "../lib/format";
import type { ProductGallery, ReferencePhoto, VideoRecord } from "../types";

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
  const [productUrl, setProductUrl] = useState("");
  const [gallery, setGallery] = useState<ProductGallery | null>(null);
  const [uploadGallery, setUploadGallery] = useState<ProductGallery | null>(null);
  const [photos, setPhotos] = useState<ReferencePhoto[]>([]);
  const [uploadPhotos, setUploadPhotos] = useState<ReferencePhoto[]>([]);
  const [loadingPhotos, setLoadingPhotos] = useState(false);
  const [uploadingPhotos, setUploadingPhotos] = useState(false);
  const [generationPrompt, setGenerationPrompt] = useState("");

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

  async function loadProductPhotos(url = productUrl) {
    const trimmed = url.trim();
    if (!trimmed) {
      setGallery(null);
      setPhotos([]);
      return;
    }
    setLoadingPhotos(true);
    setError("");
    try {
      const payload = await request<ProductGallery>("/api/product-photos", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ url: trimmed }),
      });
      setGallery(payload);
      setPhotos(payload.photos.map((photo) => ({ ...photo, selected: true })));
    } catch (reason) {
      setGallery(null);
      setPhotos([]);
      setError(reason instanceof Error ? reason.message : "No se pudieron leer las fotos de la ficha.");
    } finally {
      setLoadingPhotos(false);
    }
  }

  function togglePhoto(id: string) {
    setPhotos((current) => current.map((photo) => (photo.id === id ? { ...photo, selected: !photo.selected } : photo)));
  }

  function toggleUploadPhoto(id: string) {
    setUploadPhotos((current) => current.map((photo) => (photo.id === id ? { ...photo, selected: !photo.selected } : photo)));
  }

  async function uploadReferencePhotos(fileList: FileList | null) {
    const files = Array.from(fileList ?? []).filter((file) => file.type.startsWith("image/") || /\.(jpe?g|png|webp|gif)$/i.test(file.name));
    if (files.length === 0) {
      setError("Elige una imagen JPG, PNG o WebP de los relojes.");
      return;
    }
    if (files.length > 1) {
      setError("Sube una sola imagen de referencia de los relojes.");
      return;
    }
    setUploadingPhotos(true);
    setError("");
    const body = new FormData();
    for (const file of files) body.append("files", file);
    try {
      const payload = await postForm<ProductGallery>("/api/product-uploads", body);
      setUploadGallery(payload);
      setUploadPhotos(payload.photos.map((photo) => ({ ...photo, selected: true })));
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "No se pudo subir la imagen de referencia.");
    } finally {
      setUploadingPhotos(false);
    }
  }

  async function analyze() {
    if (!video) return;
    setBusy(true);
    try {
      let activeGallery = gallery;
      let activePhotos = photos;
      if (productUrl.trim() && !activeGallery) {
        const payload = await request<ProductGallery>("/api/product-photos", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ url: productUrl.trim() }),
        });
        activeGallery = payload;
        activePhotos = payload.photos.map((photo) => ({ ...photo, selected: true }));
        setGallery(payload);
        setPhotos(activePhotos);
      }
      const selected = activePhotos.filter((photo) => photo.selected).map((photo) => photo.id);
      const uploadSelected = uploadPhotos.filter((photo) => photo.selected).map((photo) => photo.id);
      const init: RequestInit = { method: "POST" };
      const body: Record<string, unknown> = {};
      if (activeGallery && selected.length > 0) {
        body.gallery_id = activeGallery.gallery_id;
        body.product_url = activeGallery.product_url;
        body.selected_ids = selected;
      }
      if (uploadGallery && uploadSelected.length > 0) {
        body.upload_gallery_id = uploadGallery.gallery_id;
        body.upload_selected_ids = uploadSelected;
      }
      if (generationPrompt.trim()) {
        body.generation_prompt = generationPrompt.trim();
      }
      if (Object.keys(body).length > 0) {
        init.headers = { "Content-Type": "application/json" };
        init.body = JSON.stringify(body);
      }
      const started = await request<{ analysis_id: string }>(`/api/videos/${video.id}/analyze`, init);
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
          y no se inventa un resultado. El análisis es local. Ningún score es una aprobación ni una sanción de TikTok.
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
            <label>
              Link del producto (opcional)
              <input
                type="url"
                value={productUrl}
                placeholder="https://…"
                onChange={(event) => setProductUrl(event.target.value)}
                onBlur={() => {
                  if (productUrl.trim()) void loadProductPhotos();
                }}
                onPaste={(event) => {
                  const pasted = event.clipboardData.getData("text");
                  if (pasted.trim()) {
                    setProductUrl(pasted.trim());
                    void loadProductPhotos(pasted);
                  }
                }}
              />
            </label>
            <label>
              Imagen de referencia de los relojes (opcional)
              <input
                type="file"
                accept="image/jpeg,image/png,image/webp,image/gif,.jpg,.jpeg,.png,.webp"
                disabled={uploadingPhotos || busy}
                onChange={(event) => {
                  void uploadReferencePhotos(event.target.files);
                  event.target.value = "";
                }}
              />
            </label>
            <p className="muted">
              Sube una sola imagen, normalmente la fila con todas las variantes. Esa foto manda para el diseño y el tamaño de cada reloj. Si también pegas el enlace, los nombres de variante salen de la ficha.
            </p>
            <label>
              Prompt con el que se generó el video (opcional)
              <textarea
                value={generationPrompt}
                rows={6}
                placeholder="Pega el prompt de Dreamina, Seedance u otra herramienta."
                onChange={(event) => setGenerationPrompt(event.target.value)}
              />
            </label>
            <p className="muted">
              Si lo pegas, el informe lo guarda y lo usa para explicar las fallas y redactar un prompt corregido.
            </p>
            <div className="actions">
              <button type="button" className="secondary" disabled={loadingPhotos || !productUrl.trim()} onClick={() => void loadProductPhotos()}>
                {loadingPhotos ? "Leyendo fotos…" : "Cargar fotos"}
              </button>
            </div>
            {(photos.length > 0 || uploadPhotos.length > 0) && (
              <div className="ref-picker">
                <p className="muted">Fotos de referencia. Quita con un clic las que no correspondan.</p>
                {uploadPhotos.length > 0 && (
                  <p className="muted">Imagen de referencia de los relojes{uploadingPhotos ? "…" : ""}.</p>
                )}
                <div className="ref-grid">
                  {uploadPhotos.map((photo) => (
                    <label key={`upload-${photo.id}`} className={`ref-card ${photo.selected ? "on" : ""}`}>
                      <input
                        type="checkbox"
                        checked={photo.selected}
                        onChange={() => toggleUploadPhoto(photo.id)}
                      />
                      <img src={photo.preview_url} alt="Foto subida de la ficha" />
                    </label>
                  ))}
                  {photos.map((photo) => (
                    <label key={`url-${photo.id}`} className={`ref-card ${photo.selected ? "on" : ""}`}>
                      <input
                        type="checkbox"
                        checked={photo.selected}
                        onChange={() => togglePhoto(photo.id)}
                      />
                      <img
                        src={photo.preview_url}
                        alt={photo.label ? `Foto de la variante ${photo.label}` : "Foto de la galería del enlace"}
                      />
                      {photo.label ? <small>{photo.label}</small> : null}
                    </label>
                  ))}
                </div>
              </div>
            )}
            <div className="actions">
              <button type="button" disabled={busy} onClick={() => void analyze()}>Analizar</button>
              {video.latest_analysis?.status === "done" && (
                <Link className="button secondary" to={`/informe/${video.latest_analysis.id}`}>Ver informe</Link>
              )}
              <Link className="button secondary" to={`/video/nuevo?parent=${video.id}`}>Subir versión corregida</Link>
            </div>
            <p className="muted">
              Cada «Analizar» crea un análisis nuevo. La versión corregida se guarda aparte.
            </p>
          </aside>
        </div>
      )}
    </>
  );
}

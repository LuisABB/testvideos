import { useEffect, useState, type FormEvent } from "react";
import { request } from "../api";
import { DATASET_WARNING, DETECTOR_ALERT, FOLDER_LABEL, NO_PROBABILITY, PREDICTOR_STATUS, TIKTOK_OUTCOMES } from "../lib/datasetCopy";

interface MetricBlock {
  sensibilidad_false: number | null;
  especificidad_true: number | null;
  precision_alertas: number | null;
  falsos_positivos: number;
  falsos_negativos: number;
  intervalo_sensibilidad_95: [number, number] | null;
  intervalo_especificidad_95: [number, number] | null;
}

interface VideoRow {
  ruta_relativa: string;
  etiqueta: string;
  tramo_quieto_max_s: number | null;
  proporcion_movimiento: number | null;
  categoria_visual: string;
  riesgo_visual: number | null;
  gravedad_visual: number | null;
  confianza_detector: number | null;
  alerta_actual: boolean;
  alerta_sombra_oof: boolean | null;
}

interface AuditVideo {
  archivo: string;
  ruta_relativa: string;
  etiqueta_carpeta: string;
  duracion_s: string | number;
  resolucion: string;
  tramo_quieto_max_s: string | number;
  proporcion_baja_variacion: string | number;
  segmentos_estaticos_tiempos: string;
  cortes_n: string | number;
  cortes_s: string | number;
  cortes_tiempos: string;
  fotogramas_repetidos: string | number;
  bucle: string | number;
  bucle_intervalo: string;
  negro_s: string | number;
  cambios_centro: string | number;
  cambios_centro_tiempos: string;
  ocr: string;
  errores_texto: string | number;
  audio: string;
  transcripcion: string;
  riesgo_global: string | number;
  riesgo_visual: string | number;
  gravedad_visual: string | number;
  confianza_detector: string | number;
  alerta_marco: string;
  vid_contenedor: string;
  aigc_info: string;
  resultado_moderacion_registrado: string;
  hallazgos_medidos: string;
  limitaciones: string;
}

interface SignalIndex {
  tramo_quieto_max_s: string | number;
  segmentos_estaticos: string;
  cortes_n: string | number;
  cortes_tiempos: string;
  bucle_detectado: string;
  bucle_inicio_s: string;
  bucle_fin_s: string;
  bucle_duracion_s: string;
  bucle_periodo_s: string;
  fotogramas_repetidos: string | number;
  cambios_centro: string | number;
  ocr: string;
}

interface FinishedAnalysis {
  id_analisis: string;
  fecha: string | null;
  version_detector: string | null;
  tiene_informe: boolean;
}

interface RegistryRecord {
  archivo: string;
  id_video: string;
  hash_archivo: string;
  hash_actual?: string | null;
  archivo_modificado?: boolean | null;
  etiqueta_carpeta: string;
  fecha_analisis: string | null;
  version_detector?: string;
  version_medicion?: string;
  analisis?: FinishedAnalysis[];
  senales: SignalIndex;
  riesgo_heuristico: {
    riesgo_visual: string | number;
    gravedad_tecnica: string | number;
    riesgo_global_estimado: string | number;
    confianza: string | number;
    alerta_heuristica: string;
    es_probabilidad: boolean;
  };
  resultado_tiktok: string;
  motivo_tiktok: string | null;
  fecha_resultado: string | null;
  procedencia: string | null;
}

interface AcceptancePayload {
  nota: string;
  separacion?: string;
  estado_predictor: { estado: string; motivo: string; resultados_reales: number; desconocidos: number };
  registros: RegistryRecord[];
}

interface ModerationRecord {
  archivo: string;
  resultado_moderacion: string;
  procedencia: string;
  fecha_resultado: string | null;
  separacion?: string;
}

interface LoopRow {
  archivo: string;
  resultado_moderacion: string;
  procedencia_moderacion: string;
  fecha_resultado: string;
  riesgo_visual: string;
  gravedad_tecnica: string;
  riesgo_global_estimado: string;
  confianza: string;
  bucle_detectado: string;
  bucle_inicio_s: string;
  bucle_fin_s: string;
  bucle_duracion_s: string;
  bucle_periodo_s: string;
  entra_en_hallazgo: string;
  motivo_si_no_entra: string;
  alerta_produccion: string;
  senal_sombra: string;
}

interface AuditPayload {
  detector_version: string;
  nota_clase_positiva: string;
  videos: AuditVideo[];
}

interface Evaluation {
  nota_etiquetas: string;
  limitacion: string;
  procedimiento: string;
  produccion: string;
  detector_version: string;
  semilla: number;
  muestra_pequena: boolean;
  propuesta: { tramo_quieto_max_s: number | null; proporcion_baja_variacion: number | null; origen: string };
  actual: MetricBlock;
  sombra_oof: MetricBlock;
  videos: VideoRow[];
  comparacion?: {
    n_true: number;
    n_false: number;
    variables_que_separan: string[];
  };
}

function TikTokForm({
  record,
  onSaved,
}: {
  record: RegistryRecord;
  onSaved: (registro: RegistryRecord, estado: AcceptancePayload["estado_predictor"]) => void;
}) {
  const [resultado, setResultado] = useState(record.resultado_tiktok || "desconocido");
  const [procedencia, setProcedencia] = useState(record.procedencia ?? "");
  const [fecha, setFecha] = useState(record.fecha_resultado ?? "");
  const [motivo, setMotivo] = useState(record.motivo_tiktok ?? "");
  const [message, setMessage] = useState("");
  const [saving, setSaving] = useState(false);

  async function save(event: FormEvent) {
    event.preventDefault();
    setSaving(true);
    setMessage("");
    try {
      const response = await request<{ registro: RegistryRecord; estado_predictor: AcceptancePayload["estado_predictor"] }>(
        `/api/dataset/acceptance/${encodeURIComponent(record.archivo)}`,
        {
          method: "PUT",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            resultado_tiktok: resultado,
            procedencia: procedencia.trim() || null,
            fecha_resultado: fecha || null,
            motivo_tiktok: motivo.trim() || null,
          }),
        },
      );
      onSaved(response.registro, response.estado_predictor);
      setMessage("Resultado guardado. Las señales y el riesgo heurístico se conservan.");
    } catch (reason) {
      setMessage(reason instanceof Error ? reason.message : "No se pudo guardar.");
    } finally {
      setSaving(false);
    }
  }

  return (
    <form onSubmit={(event) => void save(event)}>
      <label>
        Resultado de TikTok
        <select value={resultado} onChange={(event) => setResultado(event.target.value)}>
          {TIKTOK_OUTCOMES.map((item) => (
            <option key={item.value} value={item.value}>{item.label}</option>
          ))}
        </select>
      </label>
      <label>
        Procedencia
        <input value={procedencia} onChange={(event) => setProcedencia(event.target.value)} placeholder="Quién comunicó el resultado" />
      </label>
      <label>
        Fecha del resultado, si se conoce
        <input type="date" value={fecha} onChange={(event) => setFecha(event.target.value)} />
      </label>
      <label>
        Motivo comunicado por TikTok
        <input value={motivo} onChange={(event) => setMotivo(event.target.value)} placeholder="Déjalo vacío si TikTok no lo comunicó" />
      </label>
      <button type="submit" disabled={saving}>{saving ? "Guardando…" : "Registrar resultado"}</button>
      {message && <p>{message}</p>}
    </form>
  );
}

function percent(value: number | null | undefined): string {
  if (value === null || value === undefined) return "—";
  return `${Math.round(value * 100)} %`;
}

function interval(value: [number, number] | null): string {
  if (!value) return "—";
  return `${Math.round(value[0] * 100)}–${Math.round(value[1] * 100)} %`;
}

export default function DatasetPage() {
  const [data, setData] = useState<Evaluation | null>(null);
  const [audit, setAudit] = useState<AuditPayload | null>(null);
  const [loops, setLoops] = useState<LoopRow[]>([]);
  const [moderation, setModeration] = useState<ModerationRecord | null>(null);
  const [acceptance, setAcceptance] = useState<AcceptancePayload | null>(null);
  const [selected, setSelected] = useState("");
  const [error, setError] = useState("");

  useEffect(() => {
    request<Evaluation>("/api/dataset/evaluation")
      .then(setData)
      .catch((reason: Error) => setError(reason.message));
    request<AuditPayload>("/api/dataset/audit")
      .then((payload) => {
        setAudit(payload);
        setSelected(payload.videos[0]?.ruta_relativa ?? "");
      })
      .catch(() => setAudit(null));
    request<{ videos: LoopRow[] }>("/api/dataset/loops")
      .then((payload) => setLoops(payload.videos))
      .catch(() => setLoops([]));
    request<ModerationRecord>("/api/dataset/moderation")
      .then(setModeration)
      .catch(() => setModeration(null));
    request<AcceptancePayload>("/api/dataset/acceptance")
      .then(setAcceptance)
      .catch(() => setAcceptance(null));
  }, []);

  function saveRegistry(registro: RegistryRecord, estado: AcceptancePayload["estado_predictor"]) {
    setAcceptance((current) => {
      if (!current) return current;
      return {
        ...current,
        estado_predictor: estado,
        registros: current.registros.map((row) => (row.archivo === registro.archivo ? registro : row)),
      };
    });
  }

  if (error) return <p className="error">{error}</p>;
  if (!data) return <p>Cargando la evaluación…</p>;
  const misses = data.videos.filter((row) => row.etiqueta === "FALSE" && !row.alerta_actual);
  const alarms = data.videos.filter((row) => row.etiqueta === "TRUE" && row.alerta_actual);

  return (
    <>
      <h1>TRUE / FALSE</h1>
      <p className="error">{DATASET_WARNING}</p>
      {acceptance && (
        <p className="formula">
          Predictor: {PREDICTOR_STATUS[acceptance.estado_predictor.estado] ?? acceptance.estado_predictor.estado}. {acceptance.estado_predictor.motivo} {NO_PROBABILITY}
        </p>
      )}
      <p className="lede">{data.nota_etiquetas}</p>
      <p>
        {FOLDER_LABEL} es el directorio del archivo. {DETECTOR_ALERT} es una medición local distinta. El MP4 no trae el nombre de la carpeta.
      </p>
      <p className="formula">{data.limitacion}</p>
      <p>{data.produccion}</p>
      <p className="muted">Detector {data.detector_version}. Semilla {data.semilla}. {data.muestra_pequena ? "La muestra es pequeña para una tasa estable." : ""}</p>

      <div className="grid two">
        <section className="card">
          <h2>Detector actual</h2>
          <p>Alerta visual si la categoría del módulo es revisar o riesgo alto. No incluye solo un error de texto.</p>
          <p>Sensibilidad, clase positiva carpeta FALSE: {percent(data.actual.sensibilidad_false)} (intervalo {interval(data.actual.intervalo_sensibilidad_95)})</p>
          <p>Especificidad, carpeta TRUE sin alerta: {percent(data.actual.especificidad_true)} (intervalo {interval(data.actual.intervalo_especificidad_95)})</p>
          <p>Precisión de las alertas: {percent(data.actual.precision_alertas)}. Falsos positivos: {data.actual.falsos_positivos}. Falsos negativos: {data.actual.falsos_negativos}.</p>
        </section>
        <section className="card">
          <h2>Regla sombra, fuera de cada grupo</h2>
          <p>
            Propuesta no aplicada: tramo quieto ≥ {data.propuesta.tramo_quieto_max_s ?? "—"} s o proporción de baja variación ≥ {data.propuesta.proporcion_baja_variacion ?? "—"}, o presentación de fotos.
          </p>
          <p>Sensibilidad, clase positiva carpeta FALSE: {percent(data.sombra_oof.sensibilidad_false)} (intervalo {interval(data.sombra_oof.intervalo_sensibilidad_95)})</p>
          <p>Especificidad, carpeta TRUE sin alerta: {percent(data.sombra_oof.especificidad_true)} (intervalo {interval(data.sombra_oof.intervalo_especificidad_95)})</p>
          <p>Precisión de las alertas: {percent(data.sombra_oof.precision_alertas)}. Falsos positivos: {data.sombra_oof.falsos_positivos}. Falsos negativos: {data.sombra_oof.falsos_negativos}.</p>
          <p className="muted">{data.propuesta.origen}</p>
        </section>
      </div>

      <section className="card" style={{ marginTop: "1rem" }}>
        <h2>Dónde no coinciden</h2>
        <p>FALSE sin alerta visual actual: {misses.length ? misses.map((row) => row.ruta_relativa.split("/").pop()).join(", ") : "ninguno"}.</p>
        <p>TRUE con alerta visual actual: {alarms.length ? alarms.map((row) => row.ruta_relativa.split("/").pop()).join(", ") : "ninguno"}.</p>
        {data.comparacion && (
          <p className="muted">
            {data.comparacion.n_true} TRUE y {data.comparacion.n_false} FALSE con métricas.
            Variables que más separan las medianas: {data.comparacion.variables_que_separan.join(", ") || "ninguna con separación clara"}.
          </p>
        )}
        <p className="formula">{data.procedimiento}</p>
      </section>

      {audit && (
        <section className="card">
          <h2>Un video</h2>
          <p>{audit.nota_clase_positiva}</p>
          <label>
            {FOLDER_LABEL}
            <select value={selected} onChange={(event) => setSelected(event.target.value)}>
              {audit.videos.map((row) => (
                <option key={row.ruta_relativa} value={row.ruta_relativa}>
                  {row.etiqueta_carpeta} · {row.archivo}
                </option>
              ))}
            </select>
          </label>
          {audit.videos.filter((row) => row.ruta_relativa === selected).map((row) => {
            const loop = loops.find((item) => item.archivo === row.archivo);
            const documented = moderation?.archivo === row.archivo ? moderation : null;
            const registry = acceptance?.registros.find((item) => item.archivo === row.archivo);
            return (
            <div key={row.ruta_relativa}>
              <p><strong>{FOLDER_LABEL}:</strong> {row.etiqueta_carpeta}. No es el resultado de TikTok.</p>
              {registry && (
                <>
                  <p>Identificador estable: {registry.id_video}. Hash del archivo: {registry.hash_archivo}.</p>
                  <p>
                    {registry.archivo_modificado === true
                      ? "El archivo actual no coincide con el hash guardado. Las métricas no se recalcularon."
                      : registry.archivo_modificado === false
                        ? "El hash guardado coincide con el archivo actual."
                        : "Todavía no se comparó el archivo con el hash guardado."}
                  </p>
                  <p>Medición del dataset: detector {registry.version_medicion ?? registry.version_detector ?? "no consta"}. Fecha del análisis terminado: {registry.fecha_analisis ?? "no consta"}.</p>
                  {(registry.analisis ?? []).map((analysis) => (
                    <p key={analysis.id_analisis}>
                      Informe {analysis.id_analisis}. Fecha: {analysis.fecha ?? "no consta"}. Versión del detector en el informe: {analysis.version_detector ?? "no consta"}.
                    </p>
                  ))}
                </>
              )}
              <h3>Señales detectadas</h3>
              <p>
                Tramo quieto máximo {registry?.senales.tramo_quieto_max_s ?? row.tramo_quieto_max_s} s.
                Segmentos estáticos: {registry?.senales.segmentos_estaticos || row.segmentos_estaticos_tiempos || "ninguno medido"}.
                Cortes: {registry?.senales.cortes_n ?? row.cortes_n}.
                Bucle: {registry?.senales.bucle_detectado ?? row.bucle}, {registry?.senales.bucle_inicio_s ?? "sin inicio"}–{registry?.senales.bucle_fin_s ?? "sin fin"} s,
                duración {registry?.senales.bucle_duracion_s ?? "No disponible"} s.
                Cambio de centro: {registry?.senales.cambios_centro ?? row.cambios_centro}.
              </p>
              <h3>Riesgo heurístico actual</h3>
              <p><strong>{DETECTOR_ALERT}:</strong> {registry?.riesgo_heuristico.alerta_heuristica ?? row.alerta_marco}.</p>
              <p><strong>Riesgo visual:</strong> {registry?.riesgo_heuristico.riesgo_visual ?? row.riesgo_visual}.</p>
              <p><strong>Gravedad técnica máxima:</strong> {registry?.riesgo_heuristico.gravedad_tecnica ?? row.gravedad_visual}. No es una probabilidad de sanción.</p>
              <p><strong>Riesgo global estimado:</strong> {registry?.riesgo_heuristico.riesgo_global_estimado ?? row.riesgo_global}.</p>
              <p><strong>Confianza de la medición:</strong> {registry?.riesgo_heuristico.confianza ?? row.confianza_detector}.</p>
              <h3>Resultado real de TikTok</h3>
              <p>
                {registry ? registry.resultado_tiktok : documented ? documented.resultado_moderacion : "desconocido"}.
                Procedencia: {registry?.procedencia ?? (documented ? documented.procedencia : "sin evidencia")}.
                Fecha: {registry?.fecha_resultado ?? "desconocida"}.
                Motivo comunicado: {registry?.motivo_tiktok ?? "no comunicado"}.
              </p>
              {registry && <TikTokForm key={registry.archivo} record={registry} onSaved={saveRegistry} />}
              <p>Duración de inventario {row.duracion_s} s. Resolución {row.resolucion}. Tramo quieto máximo {row.tramo_quieto_max_s} s. Proporción de baja variación {row.proporcion_baja_variacion}.</p>
              <p>Segmentos estáticos: {row.segmentos_estaticos_tiempos || "ninguno medido"}. Cortes: {row.cortes_n} ({row.cortes_s} s) {row.cortes_tiempos}.</p>
              <p>Fotogramas repetidos {row.fotogramas_repetidos}. Bucle {row.bucle}. Intervalo del bucle: {row.bucle_intervalo}. Negro {row.negro_s} s. Cambio de centro {row.cambios_centro} {row.cambios_centro_tiempos}.</p>
              <p>OCR: {row.ocr}. Errores de texto: {row.errores_texto}. Audio: {row.audio}. Transcripción: {row.transcripcion}.</p>
              <p>Contenedor: {row.vid_contenedor}. aigc_info: {row.aigc_info}. Registro de la auditoría anterior: {row.resultado_moderacion_registrado}.</p>
              <p>{row.hallazgos_medidos}</p>
              <p className="muted">{row.limitaciones}</p>
              {loop && (
                <p className="formula">
                  Señal sombra de bucle: {loop.senal_sombra}. Intervalo {loop.bucle_inicio_s}–{loop.bucle_fin_s} s.
                  Duración {loop.bucle_duracion_s} s. Periodo {loop.bucle_periodo_s} s.
                  {loop.motivo_si_no_entra ? ` ${loop.motivo_si_no_entra}` : ""}
                  {" "}No cambia la alerta de producción ({loop.alerta_produccion}).
                </p>
              )}
            </div>
            );
          })}
        </section>
      )}

      <section className="card">
        <h2>Videos</h2>
        <table>
          <thead>
            <tr>
              <th>Archivo</th>
              <th>{FOLDER_LABEL}</th>
              <th>Quieto máx.</th>
              <th>Movimiento</th>
              <th>Gravedad</th>
              <th>Confianza</th>
                <th>{DETECTOR_ALERT}</th>
              <th>Sombra</th>
            </tr>
          </thead>
          <tbody>
            {data.videos.map((row) => (
              <tr key={row.ruta_relativa}>
                <td>{row.ruta_relativa.split("/").pop()}</td>
                <td>{row.etiqueta}</td>
                <td>{row.tramo_quieto_max_s ?? "—"} s</td>
                <td>{row.proporcion_movimiento ?? "—"}</td>
                <td>{row.gravedad_visual ?? "—"}</td>
                <td>{row.confianza_detector ?? "—"}</td>
                <td>{row.alerta_actual ? row.categoria_visual : "sin alerta visual"}</td>
                <td>{row.alerta_sombra_oof === null ? "—" : row.alerta_sombra_oof ? "alerta" : "sin alerta"}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </section>
    </>
  );
}

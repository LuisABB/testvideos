import { useEffect, useState } from "react";
import { request } from "../api";
import type { SettingsPayload } from "../types";

const FIELDS: { key: string; label: string }[] = [
  { key: "sample_fps", label: "Fotogramas analizados por segundo" },
  { key: "min_finding_s", label: "Duración mínima de un hallazgo (s)" },
  { key: "high_hold_s", label: "Duración desde la que la categoría visual sube (s). No es una regla de sanción" },
  { key: "w_hold", label: "Peso del tramo más largo" },
  { key: "w_ratio", label: "Peso de la proporción quieta" },
  { key: "w_slideshow", label: "Peso de la presentación de fotos" },
];

export default function SettingsPage() {
  const [settings, setSettings] = useState<SettingsPayload | null>(null);
  const [message, setMessage] = useState("");
  const [error, setError] = useState("");

  useEffect(() => {
    request<SettingsPayload>("/api/settings")
      .then(setSettings)
      .catch((reason: Error) => setError(reason.message));
  }, []);

  async function save() {
    if (!settings) return;
    try {
      const updated = await request<{ thresholds: SettingsPayload["thresholds"] }>("/api/settings", {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(settings.thresholds),
      });
      setSettings({ ...settings, thresholds: updated.thresholds });
      setMessage("Umbrales guardados. El próximo análisis usará esta fórmula.");
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "No se pudo guardar.");
    }
  }

  async function wipe() {
    if (!window.confirm("Se borrarán los videos, las fotos y los informes de este equipo.")) return;
    await request("/api/data", { method: "DELETE" });
    setMessage("Datos locales eliminados.");
  }

  if (!settings) return <p>{error || "Cargando ajustes…"}</p>;

  return (
    <>
      <h1>Modelos y privacidad</h1>
      <p className="lede">{settings.privacy}</p>
      {error && <p className="error">{error}</p>}
      {message && <p className="formula">{message}</p>}
      <section className="card">
        <h2>Motores</h2>
        {Object.entries(settings.engines).map(([name, engine]) => (
          <p key={name}>
            <strong>{name}:</strong> {engine.available ? "disponible" : "no disponible"}. {engine.detail}
          </p>
        ))}
        <p>{settings.costs}</p>
      </section>
      <section className="card">
        <h2>Fórmula y umbrales</h2>
        <p className="muted">{settings.policy_note}</p>
        <p>
          Dos videos con resultado conocido no bastan para calibrar un predictor de sanciones.
          Cuando el historial tenga más casos anotados a mano, puedes cambiar estos umbrales.
          Guardar no reescribe los informes ya calculados ni el archivo original.
        </p>
        <div className="grid two">
          {FIELDS.map((field) => (
            <label key={field.key}>
              {field.label}
              <input
                type="number"
                step="0.1"
                value={Number(settings.thresholds[field.key] ?? 0)}
                onChange={(event) =>
                  setSettings({
                    ...settings,
                    thresholds: { ...settings.thresholds, [field.key]: Number(event.target.value) },
                  })
                }
              />
            </label>
          ))}
        </div>
        <label className="check">
          <input
            type="checkbox"
            checked={Boolean(settings.thresholds.allow_external_ai)}
            onChange={(event) =>
              setSettings({
                ...settings,
                thresholds: { ...settings.thresholds, allow_external_ai: event.target.checked },
              })
            }
          />
          Permitir enviar fotogramas al proveedor de visión configurado en el servidor
        </label>
        <label className="check">
          <input
            type="checkbox"
            checked={Boolean(settings.thresholds.allow_external_transcription)}
            onChange={(event) =>
              setSettings({
                ...settings,
                thresholds: { ...settings.thresholds, allow_external_transcription: event.target.checked },
              })
            }
          />
          Permitir enviar audio al proveedor de transcripción externo
        </label>
        <div className="actions">
          <button type="button" onClick={() => void save()}>Guardar</button>
        </div>
      </section>
      <section className="card">
        <h2>Borrar datos locales</h2>
        <button className="danger" type="button" onClick={() => void wipe()}>Eliminar videos e informes</button>
      </section>
    </>
  );
}

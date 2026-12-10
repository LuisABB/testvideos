import { useEffect, useState } from "react";
import { postForm, request } from "../api";
import type { ReferencePhoto } from "../types";

export default function ProductPage() {
  const [photos, setPhotos] = useState<ReferencePhoto[]>([]);
  const [label, setLabel] = useState("Reloj a la venta");
  const [error, setError] = useState("");

  function load() {
    request<{ references: ReferencePhoto[] }>("/api/references")
      .then((payload) => setPhotos(payload.references))
      .catch((reason: Error) => setError(reason.message));
  }

  useEffect(load, []);

  async function upload(file: File) {
    const body = new FormData();
    body.append("file", file);
    body.append("label", label);
    try {
      await postForm("/api/references", body);
      load();
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "No se pudo guardar la foto.");
    }
  }

  async function remove(id: string) {
    await request(`/api/references/${id}`, { method: "DELETE" });
    load();
  }

  return (
    <>
      <h1>Fotos reales del reloj</h1>
      <p className="lede">
        Estas imágenes se comparan con fotogramas del video. Una similitud alta de color no demuestra que sea el mismo reloj.
        Si no cargas fotos, el informe lo dice y no inventa una comparación.
      </p>
      {error && <p className="error">{error}</p>}
      <section className="card">
        <label>
          Nombre
          <input value={label} onChange={(event) => setLabel(event.target.value)} />
        </label>
        <div className="actions">
          <input
            type="file"
            accept="image/jpeg,image/png,image/webp"
            onChange={(event) => {
              const file = event.target.files?.[0];
              if (file) void upload(file);
            }}
          />
        </div>
      </section>
      <div className="grid three" style={{ marginTop: "1rem" }}>
        {photos.map((photo) => (
          <article className="card" key={photo.id}>
            <img src={photo.url} alt={photo.label} />
            <h2>{photo.label}</h2>
            <button className="danger" type="button" onClick={() => void remove(photo.id)}>Eliminar</button>
          </article>
        ))}
      </div>
    </>
  );
}

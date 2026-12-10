export const DATASET_WARNING =
  "Este dataset tiene pocos videos. Sus resultados no garantizan la predicción de futuras decisiones de moderación.";

export const FOLDER_LABEL = "Etiqueta de la carpeta";

export const DETECTOR_ALERT = "Alerta de Marco";

export const PREDICTOR_STATUS: Record<string, string> = {
  no_calibrado: "No calibrado",
  insuficientes_datos: "Insuficientes datos",
  validado: "Validado",
};

export const NO_PROBABILITY = "No hay una probabilidad de aceptación. El riesgo heurístico no se convierte en una.";

export const TIKTOK_OUTCOMES = [
  { value: "aceptado", label: "Aceptado" },
  { value: "rechazado", label: "Rechazado" },
  { value: "sancionado", label: "Sancionado" },
  { value: "pendiente", label: "Pendiente" },
  { value: "desconocido", label: "Desconocido" },
] as const;

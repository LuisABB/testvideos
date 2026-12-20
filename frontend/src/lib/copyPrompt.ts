export async function copyPrompt(
  text: string,
  deps?: {
    writeText?: (value: string) => Promise<void>;
    exec?: (value: string) => boolean;
  },
): Promise<boolean> {
  const writeText = deps?.writeText
    ?? (typeof navigator !== "undefined" ? navigator.clipboard?.writeText?.bind(navigator.clipboard) : undefined);
  if (writeText) {
    try {
      await writeText(text);
      return true;
    } catch {
      // El navegador puede negar el portapapeles. Sigue el respaldo.
    }
  }
  const exec = deps?.exec ?? copyWithTextarea;
  return exec(text);
}

function copyWithTextarea(text: string): boolean {
  if (typeof document === "undefined") return false;
  const area = document.createElement("textarea");
  area.value = text;
  area.setAttribute("readonly", "");
  area.style.position = "fixed";
  area.style.left = "-9999px";
  document.body.appendChild(area);
  area.select();
  let copied = false;
  try {
    copied = document.execCommand("copy");
  } catch {
    copied = false;
  }
  document.body.removeChild(area);
  return copied;
}

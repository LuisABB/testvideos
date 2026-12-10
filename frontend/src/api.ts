const token = import.meta.env.VITE_APP_TOKEN as string | undefined;

export class ApiError extends Error {}

export async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const headers = new Headers(init?.headers);
  if (token) headers.set("Authorization", `Bearer ${token}`);
  const response = await fetch(path, { ...init, headers });
  if (!response.ok) {
    let detail = "No se pudo completar la solicitud.";
    try {
      const payload = (await response.json()) as { detail?: string };
      if (typeof payload.detail === "string") detail = payload.detail;
    } catch {
      detail = response.statusText || detail;
    }
    throw new ApiError(detail);
  }
  return (await response.json()) as T;
}

export function postForm<T>(path: string, body: FormData): Promise<T> {
  return request<T>(path, { method: "POST", body });
}

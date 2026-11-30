const token = () => sessionStorage.getItem("seosled-session") || "";
export class ApiError extends Error {
  constructor(public status: number, detail: string) { super(detail); }
}
export async function api<T>(path: string, method = "GET", data?: unknown, signal?: AbortSignal): Promise<T> {
  const headers: Record<string, string> = { Authorization: "Bearer " + token() };
  const options: RequestInit = { method, headers, cache: "no-store", signal };
  if (data !== undefined) {
    headers["Content-Type"] = "application/json";
    options.body = data instanceof File ? data : JSON.stringify(data);
  }
  const response = await fetch("/api" + path, options);
  if (!response.ok) {
    let detail = "Ошибка " + response.status;
    try { const obj = await response.json(); detail = typeof obj.detail === "string" ? obj.detail : JSON.stringify(obj.detail); } catch {}
    throw new ApiError(response.status, detail);
  }
  return response.json() as Promise<T>;
}
export async function download(path: string, name: string) {
  const response = await fetch("/api" + path, { headers: { Authorization: "Bearer " + token() }, cache: "no-store" });
  if (!response.ok) throw new ApiError(response.status, "Не удалось получить файл");
  saveBlob(await response.blob(),name);
}
export function saveBlob(blob:Blob,name:string){
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = name;
  document.body.append(a); a.click(); a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}
export const requestId = () => crypto.randomUUID().replaceAll("-", "");

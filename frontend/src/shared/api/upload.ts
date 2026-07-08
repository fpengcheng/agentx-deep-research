import { apiBaseUrl } from "./client";
import { ApiClientError } from "./errors";

export type UploadProgress = {
  loaded: number;
  total: number;
};

export async function uploadFile<T = unknown>(opts: {
  url: string;
  file: File;
  fileFieldName?: string;
  extraFields?: Record<string, string>;
  onProgress?: (progress: UploadProgress) => void;
}): Promise<T> {
  const { url, file, fileFieldName = "file", extraFields, onProgress } = opts;

  const formData = new FormData();
  formData.append(fileFieldName, file);
  if (extraFields) {
    for (const [key, value] of Object.entries(extraFields)) {
      formData.append(key, value);
    }
  }

  const xhr = new XMLHttpRequest();
  const fullUrl = url.startsWith("http") ? url : `${apiBaseUrl}${url}`;

  return new Promise<T>((resolve, reject) => {
    xhr.open("POST", fullUrl);

    if (onProgress) {
      xhr.upload.addEventListener("progress", (e) => {
        if (e.lengthComputable) {
          onProgress({ loaded: e.loaded, total: e.total });
        }
      });
    }

    xhr.addEventListener("load", () => {
      if (xhr.status >= 200 && xhr.status < 300) {
        try {
          resolve(JSON.parse(xhr.responseText) as T);
        } catch {
          resolve(xhr.responseText as unknown as T);
        }
      } else {
        let detail: unknown = xhr.responseText;
        try {
          const parsed = JSON.parse(xhr.responseText);
          if (typeof parsed === "object" && parsed !== null) {
            detail = (parsed as Record<string, unknown>).detail ?? parsed;
          }
        } catch {
          // keep raw text
        }
        const message =
          typeof detail === "object" && detail !== null && "detail" in detail
            ? String((detail as { detail: unknown }).detail)
            : "Upload failed";
        reject(new ApiClientError(message, xhr.status, detail));
      }
    });

    xhr.addEventListener("error", () => {
      reject(new ApiClientError("Network error during upload"));
    });

    xhr.send(formData);
  });
}

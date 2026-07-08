export class ApiClientError extends Error {
  status?: number;
  detail?: unknown;

  constructor(message: string, status?: number, detail?: unknown) {
    super(message);
    this.name = "ApiClientError";
    this.status = status;
    this.detail = detail;
  }
}

export function raiseApiError(error: unknown, status?: number): never {
  const message =
    typeof error === "object" && error !== null && "detail" in error
      ? String((error as { detail?: unknown }).detail)
      : "API request failed";

  throw new ApiClientError(message, status, error);
}

import createClient from "openapi-fetch";
import type { paths } from "./schema";

const envBaseUrl = import.meta.env.VITE_API_BASE_URL as string | undefined;

export const apiBaseUrl = envBaseUrl && envBaseUrl.length > 0 ? envBaseUrl : "";

export const apiClient = createClient<paths>({
  baseUrl: apiBaseUrl,
});

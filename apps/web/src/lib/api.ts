export interface HealthResponse {
  status: "ok";
  service: string;
  version: string;
  environment: string;
  timestamp: string;
}

export interface Project {
  id: string;
  owner_id: string;
  name: string;
  description: string | null;
  created_at: string;
  updated_at: string;
  archived_at: string | null;
}

export interface ProjectListResponse {
  items: Project[];
  limit: number;
  offset: number;
  count: number;
}

export interface ProjectCreateInput {
  name: string;
  description?: string | null;
}

export interface ProjectUpdateInput {
  name?: string;
  description?: string | null;
  archived?: boolean;
}

export type SemanticDataType = "numeric" | "categorical" | "boolean" | "datetime" | "text";
export type SupportedFileType = "csv" | "xlsx";

export interface ColumnSchemaItem {
  name: string;
  safe_name: string;
  index: number;
  inferred_type: SemanticDataType;
  override_type: SemanticDataType | null;
  effective_type: SemanticDataType;
  null_count: number;
}

export interface DatasetSchemaPayload {
  memory_estimate_bytes: number;
  columns: ColumnSchemaItem[];
}

export interface Dataset {
  id: string;
  project_id: string;
  owner_id: string;
  name: string;
  storage_path: string;
  file_type: SupportedFileType;
  file_size_bytes: number;
  row_count: number | null;
  column_count: number | null;
  schema_json: DatasetSchemaPayload | null;
  status: "uploading" | "ready" | "failed";
  created_at: string;
}

export interface DatasetListResponse {
  items: Dataset[];
  limit: number;
  offset: number;
  count: number;
}

export interface DatasetPreviewResponse {
  dataset_id: string;
  name: string;
  file_type: SupportedFileType;
  row_count: number | null;
  column_count: number | null;
  offset: number;
  limit: number;
  columns: ColumnSchemaItem[];
  rows: Record<string, unknown>[];
}

interface ErrorEnvelopePayload {
  code?: string;
  message?: string;
  request_id?: string;
}

export class ApiError extends Error {
  status: number;
  code: string;
  requestId?: string;

  constructor(message: string, status: number, code = "API_ERROR", requestId?: string) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.code = code;
    this.requestId = requestId;
  }
}

export function getApiBaseUrl(): string {
  const configured = process.env.NEXT_PUBLIC_API_BASE_URL?.trim();
  if (configured && configured.length > 0) {
    return configured.replace(/\/+$/, "");
  }
  return "http://localhost:8000";
}

async function parseError(response: Response, fallbackMessage: string): Promise<ApiError> {
  try {
    const body = (await response.json()) as ErrorEnvelopePayload;
    return new ApiError(
      body.message ?? fallbackMessage,
      response.status,
      body.code ?? `HTTP_${response.status}`,
      body.request_id,
    );
  } catch {
    return new ApiError(fallbackMessage, response.status, `HTTP_${response.status}`);
  }
}

export async function fetchApiHealth(signal?: AbortSignal): Promise<HealthResponse> {
  const baseUrl = getApiBaseUrl();
  const response = await fetch(`${baseUrl}/api/v1/health`, {
    method: "GET",
    headers: { Accept: "application/json" },
    cache: "no-store",
    signal,
  });

  if (!response.ok) {
    throw new Error(`Health check failed with HTTP ${response.status}`);
  }

  return (await response.json()) as HealthResponse;
}

export async function listProjects(
  accessToken: string,
  options?: { includeArchived?: boolean; limit?: number; offset?: number; signal?: AbortSignal },
): Promise<ProjectListResponse> {
  const params = new URLSearchParams();
  if (options?.includeArchived) {
    params.set("include_archived", "true");
  }
  if (options?.limit !== undefined) {
    params.set("limit", String(options.limit));
  }
  if (options?.offset !== undefined) {
    params.set("offset", String(options.offset));
  }
  const query = params.toString();
  const url = `${getApiBaseUrl()}/api/v1/projects${query ? `?${query}` : ""}`;
  const response = await fetch(url, {
    method: "GET",
    headers: {
      Accept: "application/json",
      Authorization: `Bearer ${accessToken}`,
    },
    cache: "no-store",
    signal: options?.signal,
  });

  if (!response.ok) {
    throw await parseError(response, `Failed to load projects (HTTP ${response.status}).`);
  }

  return (await response.json()) as ProjectListResponse;
}

export async function createProject(
  accessToken: string,
  input: ProjectCreateInput,
): Promise<Project> {
  const response = await fetch(`${getApiBaseUrl()}/api/v1/projects`, {
    method: "POST",
    headers: {
      Accept: "application/json",
      "Content-Type": "application/json",
      Authorization: `Bearer ${accessToken}`,
    },
    body: JSON.stringify(input),
  });

  if (!response.ok) {
    throw await parseError(response, `Failed to create project (HTTP ${response.status}).`);
  }

  return (await response.json()) as Project;
}

export async function updateProject(
  accessToken: string,
  projectId: string,
  input: ProjectUpdateInput,
): Promise<Project> {
  const response = await fetch(`${getApiBaseUrl()}/api/v1/projects/${projectId}`, {
    method: "PATCH",
    headers: {
      Accept: "application/json",
      "Content-Type": "application/json",
      Authorization: `Bearer ${accessToken}`,
    },
    body: JSON.stringify(input),
  });

  if (!response.ok) {
    throw await parseError(response, `Failed to update project (HTTP ${response.status}).`);
  }

  return (await response.json()) as Project;
}

export async function getProject(
  accessToken: string,
  projectId: string,
  signal?: AbortSignal,
): Promise<Project> {
  const response = await fetch(`${getApiBaseUrl()}/api/v1/projects/${projectId}`, {
    method: "GET",
    headers: {
      Accept: "application/json",
      Authorization: `Bearer ${accessToken}`,
    },
    cache: "no-store",
    signal,
  });

  if (!response.ok) {
    throw await parseError(response, `Failed to load project (HTTP ${response.status}).`);
  }

  return (await response.json()) as Project;
}

export async function uploadDataset(
  accessToken: string,
  projectId: string,
  file: File,
): Promise<Dataset> {
  const formData = new FormData();
  formData.append("file", file);

  const response = await fetch(`${getApiBaseUrl()}/api/v1/projects/${projectId}/datasets`, {
    method: "POST",
    headers: {
      Accept: "application/json",
      Authorization: `Bearer ${accessToken}`,
    },
    body: formData,
  });

  if (!response.ok) {
    throw await parseError(response, `Failed to upload dataset (HTTP ${response.status}).`);
  }

  return (await response.json()) as Dataset;
}

export async function listProjectDatasets(
  accessToken: string,
  projectId: string,
  options?: { limit?: number; offset?: number; signal?: AbortSignal },
): Promise<DatasetListResponse> {
  const params = new URLSearchParams();
  if (options?.limit !== undefined) {
    params.set("limit", String(options.limit));
  }
  if (options?.offset !== undefined) {
    params.set("offset", String(options.offset));
  }
  const query = params.toString();
  const url = `${getApiBaseUrl()}/api/v1/projects/${projectId}/datasets${query ? `?${query}` : ""}`;
  const response = await fetch(url, {
    method: "GET",
    headers: {
      Accept: "application/json",
      Authorization: `Bearer ${accessToken}`,
    },
    cache: "no-store",
    signal: options?.signal,
  });

  if (!response.ok) {
    throw await parseError(response, `Failed to load project datasets (HTTP ${response.status}).`);
  }

  return (await response.json()) as DatasetListResponse;
}

export async function listDatasets(
  accessToken: string,
  options?: { projectId?: string; limit?: number; offset?: number; signal?: AbortSignal },
): Promise<DatasetListResponse> {
  const params = new URLSearchParams();
  if (options?.projectId) {
    params.set("project_id", options.projectId);
  }
  if (options?.limit !== undefined) {
    params.set("limit", String(options.limit));
  }
  if (options?.offset !== undefined) {
    params.set("offset", String(options.offset));
  }
  const query = params.toString();
  const url = `${getApiBaseUrl()}/api/v1/datasets${query ? `?${query}` : ""}`;
  const response = await fetch(url, {
    method: "GET",
    headers: {
      Accept: "application/json",
      Authorization: `Bearer ${accessToken}`,
    },
    cache: "no-store",
    signal: options?.signal,
  });

  if (!response.ok) {
    throw await parseError(response, `Failed to load datasets (HTTP ${response.status}).`);
  }

  return (await response.json()) as DatasetListResponse;
}

export async function getDataset(
  accessToken: string,
  datasetId: string,
  signal?: AbortSignal,
): Promise<Dataset> {
  const response = await fetch(`${getApiBaseUrl()}/api/v1/datasets/${datasetId}`, {
    method: "GET",
    headers: {
      Accept: "application/json",
      Authorization: `Bearer ${accessToken}`,
    },
    cache: "no-store",
    signal,
  });

  if (!response.ok) {
    throw await parseError(response, `Failed to load dataset (HTTP ${response.status}).`);
  }

  return (await response.json()) as Dataset;
}

export async function getDatasetPreview(
  accessToken: string,
  datasetId: string,
  options?: { limit?: number; offset?: number; signal?: AbortSignal },
): Promise<DatasetPreviewResponse> {
  const params = new URLSearchParams();
  if (options?.limit !== undefined) {
    params.set("limit", String(options.limit));
  }
  if (options?.offset !== undefined) {
    params.set("offset", String(options.offset));
  }
  const query = params.toString();
  const url = `${getApiBaseUrl()}/api/v1/datasets/${datasetId}/preview${query ? `?${query}` : ""}`;
  const response = await fetch(url, {
    method: "GET",
    headers: {
      Accept: "application/json",
      Authorization: `Bearer ${accessToken}`,
    },
    cache: "no-store",
    signal: options?.signal,
  });

  if (!response.ok) {
    throw await parseError(response, `Failed to load dataset preview (HTTP ${response.status}).`);
  }

  return (await response.json()) as DatasetPreviewResponse;
}

export async function updateDatasetSchema(
  accessToken: string,
  datasetId: string,
  overrides: Record<string, SemanticDataType | null>,
): Promise<Dataset> {
  const response = await fetch(`${getApiBaseUrl()}/api/v1/datasets/${datasetId}/schema`, {
    method: "PATCH",
    headers: {
      Accept: "application/json",
      "Content-Type": "application/json",
      Authorization: `Bearer ${accessToken}`,
    },
    body: JSON.stringify({ overrides }),
  });

  if (!response.ok) {
    throw await parseError(response, `Failed to update schema (HTTP ${response.status}).`);
  }

  return (await response.json()) as Dataset;
}

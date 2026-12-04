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

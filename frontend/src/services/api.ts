/**
 * Centralized, typed API client for Patient360.
 * Handles authentication header injection, centralized error parsing,
 * timeout/cancellation support, and structured responses across all clinical workflows.
 */

import {
  User,
  LoginResponse,
  DemoRolesResponse,
  Patient,
  PatientCreate,
  Document,
  DocumentChunk,
  IngestionResponse,
  RAGQueryResponse,
  RAGFeedbackRequest,
  PatientTimelineResponse,
  TimelineExtractResponse,
  AgentRunSnapshot,
  AgentApprovalResponse,
  ResearchStudy,
  StudyComparisonMatrix,
  DossierExportResponse,
  EvaluationRun,
  AutomatedEvaluationReport,
  CorpusTier,
  HealthResponse,
  VectorStatsResponse,
  VectorSearchResultItem,
  AuditLogItem,
} from '../types';

const meta = import.meta as unknown as { env?: { VITE_API_URL?: string; MODE?: string } };
const API_BASE_URL =
  meta.env?.VITE_API_URL ||
  (meta.env?.MODE === 'production' ? 'https://patient360-0uy1.onrender.com' : '');

export class ApiError extends Error {
  statusCode: number;
  code?: string;
  details?: unknown;

  constructor(message: string, statusCode: number = 500, code?: string, details?: unknown) {
    super(message);
    this.name = 'ApiError';
    this.statusCode = statusCode;
    this.code = code;
    this.details = details;
  }
}

interface RequestOptions extends Omit<RequestInit, 'headers'> {
  headers?: Record<string, string>;
  timeoutMs?: number;
  skipAuth?: boolean;
  emitAuthExpired?: boolean;
}

function buildHeaders(
  customHeaders?: Record<string, string>,
  isFormData: boolean = false,
  skipAuth: boolean = false
): Record<string, string> {
  const headers: Record<string, string> = {};
  if (!isFormData) {
    headers['Content-Type'] = 'application/json';
  }
  if (!skipAuth) {
    const token = localStorage.getItem('patient360_access_token');
    if (token) {
      headers.Authorization = `Bearer ${token}`;
    }
  }
  if (customHeaders) {
    Object.assign(headers, customHeaders);
  }
  return headers;
}

async function parseErrorResponse(response: Response): Promise<ApiError> {
  const status = response.status;
  let data: Record<string, unknown> = {};
  try {
    data = (await response.json()) as Record<string, unknown>;
  } catch {
    data = {};
  }

  let message = 'An unexpected server error occurred.';
  const errObj = data.error as { message?: string; code?: string } | undefined;
  if (errObj?.message) {
    message = errObj.message;
  } else if (typeof data.detail === 'string') {
    message = data.detail;
  } else if (
    data.detail &&
    typeof data.detail === 'object' &&
    'message' in (data.detail as Record<string, unknown>)
  ) {
    message = String((data.detail as Record<string, unknown>).message);
  } else if (Array.isArray(data.detail) && data.detail.length > 0) {
    message = (data.detail[0] as { msg?: string }).msg || JSON.stringify(data.detail);
  } else if (typeof data.message === 'string') {
    message = data.message;
  } else if (status === 401) {
    message = 'Authentication required or session expired.';
  } else if (status === 403) {
    message = 'Access denied. You lack required authorization for this patient record.';
  } else if (status === 404) {
    message = 'Requested clinical resource was not found.';
  }

  const code = errObj?.code || (typeof data.code === 'string' ? data.code : undefined);
  return new ApiError(message, status, code, data);
}

export async function apiRequest<T>(path: string, options: RequestOptions = {}): Promise<T> {
  const {
    timeoutMs = 30000,
    skipAuth = false,
    emitAuthExpired = true,
    headers: customHeaders,
    signal: externalSignal,
    body,
    ...rest
  } = options;

  const isFormData = typeof FormData !== 'undefined' && body instanceof FormData;
  const headers = buildHeaders(customHeaders, isFormData, skipAuth);

  const controller = new AbortController();
  const timeoutId = setTimeout(() => controller.abort(), timeoutMs);
  if (externalSignal) {
    if (externalSignal.aborted) {
      controller.abort();
    } else {
      externalSignal.addEventListener('abort', () => controller.abort(), { once: true });
    }
  }

  try {
    const response = await fetch(`${API_BASE_URL}${path}`, {
      ...rest,
      headers,
      body,
      signal: controller.signal,
    });

    if (!response.ok) {
      const apiErr = await parseErrorResponse(response);
      if (response.status === 401 && emitAuthExpired && typeof window !== 'undefined') {
        window.dispatchEvent(new CustomEvent('patient360:auth-expired'));
      }
      throw apiErr;
    }

    return (await response.json()) as T;
  } catch (err: unknown) {
    if (err instanceof ApiError) {
      throw err;
    }
    if (err instanceof DOMException && err.name === 'AbortError') {
      throw new ApiError('Request timed out or was cancelled.', 0, 'TIMEOUT_OR_ABORTED');
    }
    throw new ApiError(
      err instanceof Error
        ? err.message
        : 'Network error: Unable to reach the clinical API server. Please check your connection.',
      0,
      'NETWORK_ERROR'
    );
  } finally {
    clearTimeout(timeoutId);
  }
}

export async function apiBlob(path: string, options: RequestOptions = {}): Promise<Blob> {
  const {
    timeoutMs = 30000,
    skipAuth = false,
    emitAuthExpired = true,
    headers: customHeaders,
    ...rest
  } = options;

  const headers = buildHeaders(customHeaders, true, skipAuth);
  const controller = new AbortController();
  const timeoutId = setTimeout(() => controller.abort(), timeoutMs);

  try {
    const response = await fetch(`${API_BASE_URL}${path}`, {
      ...rest,
      headers,
      signal: controller.signal,
    });
    if (!response.ok) {
      const apiErr = await parseErrorResponse(response);
      if (response.status === 401 && emitAuthExpired && typeof window !== 'undefined') {
        window.dispatchEvent(new CustomEvent('patient360:auth-expired'));
      }
      throw apiErr;
    }
    return await response.blob();
  } catch (err: unknown) {
    if (err instanceof ApiError) throw err;
    throw new ApiError(
      err instanceof Error ? err.message : 'Failed to download binary resource.',
      0,
      'NETWORK_ERROR'
    );
  } finally {
    clearTimeout(timeoutId);
  }
}

export const api = {
  // --- Auth Services ---
  auth: {
    login(email: string, password: string): Promise<LoginResponse> {
      return apiRequest<LoginResponse>('/api/v1/auth/login', {
        method: 'POST',
        skipAuth: true,
        emitAuthExpired: false,
        body: JSON.stringify({ email, password }),
      });
    },
    getMe(options?: { timeoutMs?: number }): Promise<User> {
      return apiRequest<User>('/api/v1/auth/me', {
        timeoutMs: options?.timeoutMs ?? 4000,
        emitAuthExpired: false,
      });
    },
    logout(): Promise<{ status: string; message: string }> {
      return apiRequest<{ status: string; message: string }>('/api/v1/auth/logout', {
        method: 'POST',
        emitAuthExpired: false,
        body: JSON.stringify({}),
      });
    },
    refreshToken(refreshToken: string): Promise<LoginResponse> {
      return apiRequest<LoginResponse>('/api/v1/auth/refresh', {
        method: 'POST',
        skipAuth: true,
        emitAuthExpired: false,
        body: JSON.stringify({ refresh_token: refreshToken }),
      });
    },
    getDemoRoles(): Promise<DemoRolesResponse> {
      return apiRequest<DemoRolesResponse>('/api/v1/auth/demo-roles', {
        skipAuth: true,
        emitAuthExpired: false,
      });
    },
    demoLogin(roleKey: string): Promise<LoginResponse> {
      return apiRequest<LoginResponse>('/api/v1/auth/demo-login', {
        method: 'POST',
        skipAuth: true,
        emitAuthExpired: false,
        body: JSON.stringify({ role_key: roleKey }),
      });
    },
    requestOtp(
      email: string,
      fullName?: string,
      role?: string
    ): Promise<{ dev_otp?: string; message: string }> {
      return apiRequest<{ dev_otp?: string; message: string }>('/api/v1/auth/otp/request', {
        method: 'POST',
        skipAuth: true,
        emitAuthExpired: false,
        body: JSON.stringify({ email, full_name: fullName || null, role: role || 'reviewer' }),
      });
    },
    verifyOtp(email: string, otp: string, fullName?: string, role?: string): Promise<LoginResponse> {
      return apiRequest<LoginResponse>('/api/v1/auth/otp/verify', {
        method: 'POST',
        skipAuth: true,
        emitAuthExpired: false,
        body: JSON.stringify({ email, otp, full_name: fullName || null, role: role || 'reviewer' }),
      });
    },
  },

  // --- Patient Services ---
  patients: {
    list(params?: { search?: string; limit?: number; skip?: number }): Promise<Patient[]> {
      const query = new URLSearchParams();
      if (params?.search) query.append('search', params.search);
      if (params?.limit) query.append('limit', String(params.limit));
      if (params?.skip) query.append('skip', String(params.skip));
      const queryString = query.toString() ? `?${query.toString()}` : '';
      return apiRequest<Patient[]>(`/api/v1/patients${queryString}`);
    },
    get(id: string): Promise<Patient> {
      return apiRequest<Patient>(`/api/v1/patients/${id}`);
    },
    create(payload: PatientCreate): Promise<Patient> {
      return apiRequest<Patient>('/api/v1/patients', {
        method: 'POST',
        body: JSON.stringify(payload),
      });
    },
    delete(id: string): Promise<{ success: boolean; message: string }> {
      return apiRequest<{ success: boolean; message: string }>(`/api/v1/patients/${id}`, {
        method: 'DELETE',
      });
    },
  },

  // --- Document Ingestion & Storage ---
  documents: {
    list(patientId?: string): Promise<Document[]> {
      const query = patientId ? `?patient_id=${patientId}` : '';
      return apiRequest<Document[]>(`/api/v1/documents${query}`);
    },
    upload(formData: FormData): Promise<Document> {
      return apiRequest<Document>('/api/v1/documents/upload', {
        method: 'POST',
        body: formData,
        timeoutMs: 60000,
      });
    },
    ingest(docId: string): Promise<IngestionResponse> {
      return apiRequest<IngestionResponse>(`/api/v1/documents/${docId}/ingest`, {
        method: 'POST',
        timeoutMs: 120000,
      });
    },
    recover(docId: string): Promise<IngestionResponse> {
      return apiRequest<IngestionResponse>(`/api/v1/documents/${docId}/recover`, {
        method: 'POST',
        timeoutMs: 120000,
      });
    },
    delete(docId: string): Promise<{ status: string }> {
      return apiRequest<{ status: string }>(`/api/v1/documents/${docId}`, {
        method: 'DELETE',
      });
    },
    getChunks(docId: string): Promise<DocumentChunk[]> {
      return apiRequest<DocumentChunk[]>(`/api/v1/documents/${docId}/chunks`);
    },
    downloadBlob(docId: string): Promise<Blob> {
      return apiBlob(`/api/v1/documents/${docId}/download`, { timeoutMs: 60000 });
    },
    getDownloadUrl(docId: string): string {
      return `${API_BASE_URL}/api/v1/documents/${docId}/download`;
    },
    getVectorStats(): Promise<VectorStatsResponse> {
      return apiRequest<VectorStatsResponse>('/api/v1/vector/stats');
    },
    vectorSearch(payload: {
      query: string;
      patient_id: string;
      top_k?: number;
      doc_type?: string;
      score_threshold?: number;
    }): Promise<VectorSearchResultItem[]> {
      return apiRequest<VectorSearchResultItem[]>('/api/v1/vector/search', {
        method: 'POST',
        body: JSON.stringify(payload),
      });
    },
    hybridSearch(payload: {
      query: string;
      patient_id?: string;
      top_k?: number;
    }): Promise<VectorSearchResultItem[]> {
      return apiRequest<VectorSearchResultItem[]>('/api/v1/vector/hybrid-search', {
        method: 'POST',
        body: JSON.stringify(payload),
      });
    },
  },

  // --- Evidence-Grounded RAG ---
  rag: {
    query(queryText: string, patientId: string, topK: number = 5): Promise<RAGQueryResponse> {
      return apiRequest<RAGQueryResponse>('/api/v1/rag/query', {
        method: 'POST',
        timeoutMs: 60000,
        body: JSON.stringify({
          query: queryText,
          patient_id: patientId,
          top_k: topK,
        }),
      });
    },
    submitFeedback(payload: RAGFeedbackRequest): Promise<{ status: string }> {
      return apiRequest<{ status: string }>('/api/v1/rag/feedback', {
        method: 'POST',
        body: JSON.stringify(payload),
      });
    },
  },

  // --- Clinical Timeline & Contradiction Detection ---
  timeline: {
    getTimeline(
      patientId: string,
      params?: { order?: 'asc' | 'desc'; eventType?: string; startDate?: string; endDate?: string }
    ): Promise<PatientTimelineResponse> {
      const query = new URLSearchParams();
      if (params?.order) query.append('order', params.order);
      if (params?.eventType && params.eventType !== 'all') query.append('event_type', params.eventType);
      if (params?.startDate) query.append('start_date', params.startDate);
      if (params?.endDate) query.append('end_date', params.endDate);
      const queryString = query.toString() ? `?${query.toString()}` : '';
      return apiRequest<PatientTimelineResponse>(
        `/api/v1/timeline/patients/${patientId}${queryString}`
      );
    },
    extractEvents(patientId: string, documentIds?: string[]): Promise<TimelineExtractResponse> {
      return apiRequest<TimelineExtractResponse>(
        `/api/v1/timeline/patients/${patientId}/extract`,
        {
          method: 'POST',
          timeoutMs: 60000,
          body: JSON.stringify({ document_ids: documentIds }),
        }
      );
    },
  },

  // --- LangGraph Research Agent Workflows ---
  agents: {
    startRun(patientId: string, queryText: string, maxIterations: number = 5): Promise<AgentRunSnapshot> {
      return apiRequest<AgentRunSnapshot>('/api/v1/agents/runs', {
        method: 'POST',
        timeoutMs: 60000,
        body: JSON.stringify({
          patient_id: patientId,
          query: queryText,
          max_iterations: maxIterations,
        }),
      });
    },
    getRun(runId: string): Promise<AgentRunSnapshot> {
      return apiRequest<AgentRunSnapshot>(`/api/v1/agents/runs/${runId}`);
    },
    listRuns(patientId: string): Promise<AgentRunSnapshot[]> {
      return apiRequest<AgentRunSnapshot[]>(`/api/v1/agents/patients/${patientId}/runs`);
    },
    reviewRun(runId: string, approved: boolean, feedback?: string): Promise<AgentApprovalResponse> {
      return apiRequest<AgentApprovalResponse>(`/api/v1/agents/runs/${runId}/review`, {
        method: 'POST',
        body: JSON.stringify({
          approved,
          feedback: feedback || null,
        }),
      });
    },
  },

  // --- Biomedical Literature & PICO Research ---
  research: {
    listStudies(params?: { search?: string; studyDesign?: string }): Promise<ResearchStudy[]> {
      const query = new URLSearchParams();
      if (params?.search) query.append('search', params.search);
      if (params?.studyDesign && params.studyDesign !== 'all') {
        query.append('study_design', params.studyDesign);
      }
      const queryString = query.toString() ? `?${query.toString()}` : '';
      return apiRequest<ResearchStudy[]>(`/api/v1/research/studies${queryString}`);
    },
    compareStudies(studyIds: string[], comparisonTopic?: string): Promise<StudyComparisonMatrix> {
      return apiRequest<StudyComparisonMatrix>('/api/v1/research/compare', {
        method: 'POST',
        body: JSON.stringify({
          study_ids: studyIds,
          comparison_topic: comparisonTopic,
        }),
      });
    },
    exportStudies(
      studyIds: string[],
      comparisonTopic?: string,
      title?: string
    ): Promise<DossierExportResponse> {
      return apiRequest<DossierExportResponse>('/api/v1/research/export', {
        method: 'POST',
        body: JSON.stringify({
          study_ids: studyIds,
          comparison_topic: comparisonTopic,
          title: title || `Evidence Summary: ${comparisonTopic || 'Biomedical Synthesis'}`,
          format: 'json',
        }),
      });
    },
  },

  // --- RAG Evaluation Lab ---
  evaluation: {
    runBenchmark(payload: { name?: string; mode?: string; limit?: number }): Promise<EvaluationRun> {
      return apiRequest<EvaluationRun>('/api/v1/evaluation/runs', {
        method: 'POST',
        timeoutMs: 60000,
        body: JSON.stringify(payload),
      });
    },
    getHistory(limit: number = 15): Promise<EvaluationRun[]> {
      return apiRequest<EvaluationRun[]>(`/api/v1/evaluation/runs?limit=${limit}`);
    },
    getRun(runId: string): Promise<EvaluationRun> {
      return apiRequest<EvaluationRun>(`/api/v1/evaluation/runs/${runId}`);
    },
    getAutoReports(corpusTier?: CorpusTier, limit: number = 20): Promise<AutomatedEvaluationReport[]> {
      const params = new URLSearchParams({ limit: String(limit) });
      if (corpusTier) params.append('corpus_tier', corpusTier);
      return apiRequest<AutomatedEvaluationReport[]>(`/api/v1/evaluation/reports?${params.toString()}`);
    },
  },

  // --- System Diagnostics & Telemetry ---
  system: {
    getHealth(): Promise<HealthResponse> {
      return apiRequest<HealthResponse>('/api/v1/health', {
        skipAuth: true,
        emitAuthExpired: false,
      });
    },
  },

  // --- Security & Audit Trail ---
  audit: {
    listLogs(limit: number = 50, action?: string): Promise<AuditLogItem[]> {
      const query = new URLSearchParams();
      query.append('limit', String(limit));
      if (action) query.append('action', action);
      return apiRequest<AuditLogItem[]>(`/api/v1/auth/audit-logs?${query.toString()}`);
    },
  },
};

export default api;

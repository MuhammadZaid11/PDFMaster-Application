export interface HealthResponse {
  status: 'ok';
  service: string;
  version: string;
  environment: string;
  timestamp: string;
}

export interface ApiErrorDetail {
  code: string;
  message: string;
  request_id?: string | null;
  active_job_id?: string | null;
}

export interface ApiErrorEnvelope {
  error: ApiErrorDetail;
}

export type ReleaseTier = 'R1' | 'R2' | 'R3';

export interface FeaturePreview {
  title: string;
  description: string;
  tier: ReleaseTier;
  tierLabel: string;
}

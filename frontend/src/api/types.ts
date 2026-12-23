export type Severity = "INFO" | "WARNING" | "CRITICAL";
export type Assurance =
  | "UNVERIFIED"
  | "BACKUP_ONLY"
  | "PARTIAL_BACKUP"
  | "STRUCTURE_CHECKED"
  | "DATA_CHECKED"
  | "RESTORE_DRILL_PASSED"
  | "VERIFICATION_OVERDUE"
  | "VERIFICATION_FAILED";

export interface Repository {
  id: string;
  name: string;
  backend_type: string;
  location: string;
  sentinel_required: boolean;
  credential_type: string;
  credential_ref: string;
  restic_repo_id: string | null;
  is_initialized: boolean;
  availability_state: string;
  last_probe_at: string | null;
  last_error_code: string | null;
  last_error_message: string | null;
  total_bytes: number | null;
  used_bytes: number | null;
  free_bytes: number | null;
  inodes_total: number | null;
  inodes_free: number | null;
  snapshot_count: number | null;
  compression_ratio: number | null;
  created_at: string | null;
  updated_at: string | null;
}

export interface Job {
  id: string;
  name: string;
  description: string;
  repository_id: string;
  source_paths: string[];
  exclude_patterns: string[];
  include_patterns: string[];
  one_file_system: boolean;
  follow_symlinks: boolean;
  tags: string[];
  schedule_enabled: boolean;
  schedule_kind: string;
  schedule_expr: string | null;
  rpo_target_seconds: number | null;
  verification_interval_seconds: number | null;
  restore_drill_interval_seconds: number | null;
  retention_policy: Record<string, number | string>;
  enabled: boolean;
  last_run_id: string | null;
  last_full_success_at: string | null;
  last_verification_id: string | null;
  last_restore_drill_id: string | null;
  verification_state: Assurance;
  created_at: string | null;
  updated_at: string | null;
}

export interface Run {
  id: string;
  job_id: string;
  repository_id: string;
  trigger: string;
  status: string;
  exit_code: number | null;
  snapshot_id: string | null;
  snapshot_short_id: string | null;
  files_new: number | null;
  files_changed: number | null;
  files_unmodified: number | null;
  data_added_bytes: number | null;
  total_files_processed: number | null;
  total_bytes_processed: number | null;
  duration_seconds: number | null;
  started_at: string | null;
  ended_at: string | null;
  error_code: string | null;
  error_message: string | null;
}

export interface Snapshot {
  id: string;
  short_id: string;
  time: string;
  hostname: string;
  paths: string[];
  tags: string[];
  parent: string | null;
  program_version: string;
  assurance: Assurance;
  job_id: string | null;
  run_id: string | null;
  last_verified_at: string | null;
  size_bytes: number | null;
}

export interface LsEntry {
  path: string;
  name: string;
  type: string;
  size: number;
  mode: string;
  mtime: string;
}

export interface Finding {
  id: string;
  rule_id: string;
  fingerprint: string;
  severity: Severity;
  status: string;
  title: string;
  explanation: string;
  evidence: Record<string, unknown>;
  affected_type: string;
  affected_id: string | null;
  recommended_action: string;
  detected_at: string;
  last_seen_at: string;
  acknowledged_at: string | null;
  resolved_at: string | null;
}

export interface Overview {
  readiness: {
    posture: "HEALTHY" | "WARNING" | "CRITICAL" | "UNKNOWN";
    jobs_total: number;
    jobs_enabled: number;
    jobs_verified_recoverable: number;
    jobs_partial: number;
    jobs_never_backed_up: number;
    critical_findings: number;
    warning_findings: number;
    note: string;
  };
  assurance_breakdown: Record<string, number>;
  alerts: Finding[];
  recent_runs: Array<{
    id: string;
    job_id: string;
    status: string;
    trigger: string;
    started_at: string | null;
    ended_at: string | null;
    snapshot_short_id: string | null;
    files_processed: number | null;
    bytes_processed: number | null;
    duration_seconds: number | null;
  }>;
  jobs: Array<{
    id: string;
    name: string;
    enabled: boolean;
    repository_id: string;
    last_full_success_at: string | null;
    verification_state: Assurance;
    schedule: { kind: string; enabled: boolean; expr: string | null; sync_status: string };
  }>;
  repositories: Array<{
    id: string;
    name: string;
    availability_state: string;
    snapshot_count: number | null;
    location: string;
  }>;
  storage: StorageRepo[];
  rpo_rto: unknown;
  generated_at: string;
}

export interface StorageRepo {
  repository_id: string;
  name: string;
  location: string;
  available: boolean;
  sentinel_present: boolean | null;
  sentinel_required: boolean;
  mount_point: string | null;
  detail: string;
  capacity: {
    available: boolean;
    total_bytes?: number;
    used_bytes?: number;
    free_bytes?: number;
    free_pct?: number | null;
    inodes_total?: number;
    inodes_free?: number;
    inodes_free_pct?: number | null;
  };
  snapshot_count: number | null;
  compression_ratio: number | null;
}

export interface RpoMetric {
  value: number | null;
  target: number | null;
  status: string;
  data_source: string;
  sample_count: number;
  methodology_note: string;
  [key: string]: unknown;
}

export interface Verification {
  id: string;
  repository_id: string;
  job_id: string | null;
  snapshot_id: string | null;
  mode: string;
  subset_spec: string | null;
  status: string;
  exit_code: number | null;
  errors_found_count: number | null;
  broken_packs: string[];
  suggest_repair_index: boolean;
  duration_seconds: number | null;
  started_at: string | null;
  ended_at: string | null;
  details: Record<string, unknown>;
  error_message: string | null;
}

export interface Drill {
  id: string;
  repository_id: string;
  job_id: string | null;
  snapshot_id: string;
  comparison_mode: string;
  status: string;
  files_checked: number | null;
  mismatches_count: number | null;
  bytes_verified: number | null;
  duration_seconds: number | null;
  temp_dir_cleaned: boolean;
  findings: Record<string, unknown>;
  started_at: string | null;
  ended_at: string | null;
}

export interface RestoreOperation {
  id: string;
  repository_id: string;
  job_id: string | null;
  snapshot_id: string;
  subpath: string | null;
  target_path: string;
  overwrite_mode: string;
  delete_extraneous: boolean;
  verify_after_restore: boolean;
  conflicts_detected_count: number | null;
  files_restored: number | null;
  files_skipped: number | null;
  bytes_restored: number | null;
  duration_seconds: number | null;
  status: string;
  verification_passed: boolean | null;
  exit_code: number | null;
  started_at: string | null;
  ended_at: string | null;
  error_message: string | null;
}

export interface RestorePreview {
  operation_id: string;
  preview_token: string;
  expires_at: string;
  conflict_count: number;
  conflict_sample: Array<{ path: string; type: string; size: number }>;
  entries_matched: number;
  bytes_required: number;
  free_bytes: number | null;
  target_path: string;
  overwrite: string;
  delete: boolean;
  needs_typed_confirmation: boolean;
  warnings: string[];
}

export interface RetentionPreview {
  operation_id: string;
  preview_token: string;
  expires_at: string;
  policy: Record<string, number | string>;
  kept_count: number;
  removed_count: number;
  removed_snapshot_ids: string[];
  prune_requested: boolean;
  outcome: string;
  exit_code: number;
  zero_keep_blocked: boolean;
}

export interface RetentionOperation {
  id: string;
  repository_id: string;
  job_id: string | null;
  policy: Record<string, number | string>;
  mode: string;
  prune_requested: boolean;
  snapshots_kept_count: number | null;
  snapshots_removed_count: number | null;
  removed_snapshot_ids: string[];
  reclaimed_bytes: number | null;
  status: string;
  exit_code: number | null;
  started_at: string | null;
  ended_at: string | null;
  error_message: string | null;
}

export interface Schedule {
  job_id: string;
  job_name: string;
  schedule_kind: string;
  schedule_expr: string | null;
  schedule_enabled: boolean;
  backend: string;
  unit_name: string;
  service_name: string;
  installed: boolean;
  active: boolean;
  enabled: boolean;
  next_run_at: string | null;
  last_triggered_at: string | null;
  expected_prev_run_at: string | null;
  missed_run: boolean;
  sync_status: string;
  last_synced_at: string | null;
  error_message: string | null;
}

export interface DoctorResult {
  status: string;
  failures: number;
  warnings: number;
  checks: Array<{ id: string; status: string; detail: string; hint: string }>;
  version?: string;
}

export interface Capabilities {
  version: string;
  restic: {
    version: string;
    version_tuple: number[];
    has_exit_code_10: boolean;
    has_prune_json: boolean;
    advisories: string[];
  };
  backends: Array<{ type: string; label: string; status: string; detail: string }>;
  smtp_enabled: boolean;
  bind: { host: string; port: number; loopback_only: boolean };
}

export interface AuditEvent {
  id: string;
  actor: string;
  action: string;
  resource_type: string;
  resource_id: string | null;
  outcome: string;
  request_id: string | null;
  metadata: Record<string, unknown>;
  created_at: string;
}

export interface Notification {
  id: string;
  severity: Severity;
  title: string;
  message: string;
  read_at: string | null;
  delivery_status: string;
  created_at: string;
}

export interface SettingsPayload {
  stored: Record<string, unknown>;
  effective: Record<string, unknown>;
  editable_prefixes: string[];
  secrets_note: string;
}

export interface IntelligencePayload {
  system_rpo: RpoMetric;
  system_rto: RpoMetric;
  jobs: Array<{ job_id: string; job_name: string; rpo: RpoMetric; rto: RpoMetric }>;
  repositories: number;
}

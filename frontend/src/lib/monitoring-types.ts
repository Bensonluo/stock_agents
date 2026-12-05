// Wire types of the monitoring endpoints (/api/monitoring/...). Moved verbatim out
// of `./utils`, which re-exports them, so every import site keeps working. These
// counters are in-process: an entry appears once it records its first call, and
// everything resets when the backend restarts.

import type { ProviderBackoffRow } from './provider-backoff'

// Per-provider outcome counters for the data chain's fallback seams.
// In-process state: providers appear only after their first recorded call,
// and every counter resets when the backend process restarts.
export interface ProviderHealthStats {
  total_calls: number
  ok: number
  fail: number
  fallback: number
  last_ok_at: string | null
  last_error: string | null
  last_error_at: string | null
}

export interface DataSourceHealthResponse {
  providers: Record<string, ProviderHealthStats>
  generated_at: string
  // Every leg the provider back-off holds, or has skipped attempts for. Absent from
  // a backend that predates the provider back-off.
  backoff?: Record<string, ProviderBackoffRow>
}

// System-wide agent monitor overview (GET /api/monitoring/health — the
// monitor's get_system_overview). In-process counters: agents appear as they
// register executions, and everything resets when the backend restarts.
export interface SystemHealth {
  timestamp: string
  total_agents: number
  total_executions: number
  total_successful: number
  total_failed: number
  total_timeout: number
  overall_success_rate: number
  avg_health_score: number
  agents_health: Record<string, number>
  unhealthy_agents: string[]
  recent_events: MonitorEvent[]
  active_alerts: MonitorAlert[]
}

export interface MonitorEvent {
  event_type: string
  agent: string
  timestamp: string
  data?: Record<string, unknown>
}

export interface MonitorAlert {
  alert_id: string
  severity: 'low' | 'medium' | 'high' | 'critical'
  type: string
  agent: string
  message: string
  timestamp: string
  metadata?: Record<string, unknown>
}

// Per-agent circuit breaker state (GET /api/monitoring/circuit-breakers —
// registry.get_all_stats). failure_rate is a 0-1 fraction.
export interface CircuitBreakerStats {
  name: string
  state: 'CLOSED' | 'OPEN' | 'HALF_OPEN'
  total_calls: number
  successful_calls: number
  failed_calls: number
  failure_rate: number
  last_failure_time: string | null
  last_state_change: string | null
  opened_count: number
  config: { failure_threshold: number; success_threshold: number; timeout: number }
}

export interface CircuitBreakersResponse {
  [agentName: string]: CircuitBreakerStats
}

// Retry manager statistics (GET /api/monitoring/retry/stats). success_rate /
// avg_delay are absent when the retry history is empty (flat-zero shape).
export interface RetryStatsResponse {
  total_retries: number
  successful_retries: number
  failed_retries: number
  success_rate?: number
  avg_attempts: number
  total_delay: number
  avg_delay?: number
}

// Per-operation timeout statistics (GET /api/monitoring/timeout/stats).
// timeout_rate is a 0-1 fraction.
export interface TimeoutStatsResponse {
  [operation: string]: {
    total_calls: number
    completed_calls: number
    timeout_calls: number
    error_calls: number
    avg_execution_time: number
    max_execution_time: number
    timeout_rate: number
  }
}

export interface EventsResponse {
  events: Array<{
    timestamp: string
    agent_name: string
    event_type: string
    data?: any
  }>
}

export interface AlertsResponse {
  alerts: Array<{
    id: string
    severity: 'low' | 'medium' | 'high' | 'critical'
    agent_name: string
    message: string
    timestamp: string
    resolved: boolean
  }>
}

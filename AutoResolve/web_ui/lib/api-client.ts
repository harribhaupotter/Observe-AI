// API client for interacting with the Oncall Agent core_api

import {
  Incident,
  DashboardMetrics,
  AIAgentConfig,
  AnalyticsData,
  APIResponse,
  AIAction
} from './types';

// Use relative URL in production (nginx proxies /api to core_api)
// In development, use NEXT_PUBLIC_API_URL or fallback to localhost
const API_BASE_URL = typeof window !== 'undefined' && window.location.hostname !== 'localhost'
  ? ''  // Use relative path in production (nginx handles /api proxy)
  : (process.env.NEXT_PUBLIC_API_URL || 'http://localhost:8000');

// Auth removed - handled by Authentik reverse proxy

class APIClient {
  private baseURL: string;

  constructor() {
    this.baseURL = API_BASE_URL;
  }

  private async request<T>(
    endpoint: string,
    options: RequestInit = {}
  ): Promise<APIResponse<T>> {
    try {
      const headers: Record<string, string> = {
        'Content-Type': 'application/json',
        ...(options.headers as Record<string, string> || {}),
      };

      // Ensure endpoint has trailing slash to avoid 307 redirects
      const normalizedEndpoint = endpoint.endsWith('/') || endpoint.includes('?')
        ? endpoint
        : `${endpoint}/`;

      const response = await fetch(`${this.baseURL}${normalizedEndpoint}`, {
        ...options,
        headers,
      });

      const contentType = response.headers.get('content-type');
      let data;

      // Always try JSON parsing first regardless of Content-Type header
      const text = await response.text();
      try {
        data = JSON.parse(text);
      } catch {
        // Body is not JSON — only log if unexpected (not a redirect or empty)
        if (text && text.trim().length > 0) {
          console.warn('Non-JSON response received:', {
            status: response.status,
            contentType,
            content: text.substring(0, 200),
          });
        }
        throw new Error(`Expected JSON response but got ${contentType || 'unknown content type'}: ${response.status}`);
      }

      if (!response.ok) {
        console.error(`API Error ${response.status}:`, data);
        throw new Error(data.detail || data.error?.message || 'API request failed');
      }

      return {
        status: 'success',
        data: data,
      };
    } catch (error) {
      return {
        status: 'error',
        error: {
          message: error instanceof Error ? error.message : 'Unknown error',
        },
      };
    }
  }

  // Convenience methods
  async get<T = any>(endpoint: string, options?: RequestInit): Promise<APIResponse<T>> {
    return this.request<T>(endpoint, { ...options, method: 'GET' });
  }

  async post<T = any>(endpoint: string, data?: any, options?: RequestInit): Promise<APIResponse<T>> {
    return this.request<T>(endpoint, {
      ...options,
      method: 'POST',
      body: data ? JSON.stringify(data) : undefined,
    });
  }

  async put<T = any>(endpoint: string, data?: any, options?: RequestInit): Promise<APIResponse<T>> {
    return this.request<T>(endpoint, {
      ...options,
      method: 'PUT',
      body: data ? JSON.stringify(data) : undefined,
    });
  }

  async delete<T = any>(endpoint: string, options?: RequestInit): Promise<APIResponse<T>> {
    return this.request<T>(endpoint, { ...options, method: 'DELETE' });
  }

  // Dashboard endpoints
  async getDashboardMetrics(): Promise<APIResponse<DashboardMetrics>> {
    return this.request<DashboardMetrics>('/api/v1/dashboard/metrics');
  }

  async getDashboardStats(): Promise<APIResponse<any>> {
    return this.request<any>('/api/v1/dashboard/stats');
  }

  async getActivityFeed(limit: number = 10): Promise<APIResponse<any>> {
    return this.request<any>(`/api/v1/dashboard/activity?limit=${limit}`);
  }

  // Incident endpoints
  async getIncidents(params?: {
    status?: string;
    severity?: string;
    limit?: number;
    offset?: number;
  }): Promise<APIResponse<{ incidents: Incident[]; total: number }>> {
    const queryParams = new URLSearchParams(params as any).toString();
    return this.request<{ incidents: Incident[]; total: number }>(`/api/v1/incidents${queryParams ? `?${queryParams}` : ''}`);
  }

  async getIncident(id: string): Promise<APIResponse<Incident>> {
    return this.request<Incident>(`/api/v1/incidents/${id}`);
  }

  async acknowledgeIncident(id: string, user: string = 'user'): Promise<APIResponse<Incident>> {
    return this.request<Incident>(`/api/v1/incidents/${id}/acknowledge?user=${encodeURIComponent(user)}`, {
      method: 'POST',
    });
  }

  async resolveIncident(id: string, resolution: string = 'Resolved by user', user: string = 'user'): Promise<APIResponse<Incident>> {
    return this.request<Incident>(`/api/v1/incidents/${id}/resolve?resolution=${encodeURIComponent(resolution)}&user=${encodeURIComponent(user)}`, {
      method: 'POST',
    });
  }

  async triggerMockIncident(type: string): Promise<APIResponse<Incident>> {
    return this.request<Incident>('/api/v1/incidents', {
      method: 'POST',
      body: JSON.stringify({ 
        title: `Mock ${type} incident`,
        description: `This is a mock ${type} incident for testing`,
        severity: type.includes('critical') ? 'critical' : 'high',
        service_name: 'test-service',
        alert_source: 'manual'
      }),
    });
  }

  async getIncidentTimeline(id: string): Promise<APIResponse<any[]>> {
    return this.request<any[]>(`/api/v1/incidents/${id}/timeline`);
  }

  async executeIncidentAction(
    eventId: string,
    actionId: string
  ): Promise<APIResponse<any>> {
    return this.request<any>(`/api/v1/incidents/${eventId}/actions/${actionId}/execute`, {
      method: 'POST',
    });
  }

  // AI Agent endpoints
  async getAIConfig(): Promise<APIResponse<AIAgentConfig>> {
    return this.request<AIAgentConfig>('/api/v1/agent/config');
  }

  async updateAIConfig(config: Partial<AIAgentConfig>): Promise<APIResponse<AIAgentConfig>> {
    return this.request<AIAgentConfig>('/api/v1/agent/config', {
      method: 'PUT',
      body: JSON.stringify(config),
    });
  }

  async getAgentStatus(): Promise<APIResponse<any>> {
    return this.request<any>('/api/v1/agent/status');
  }

  async triggerAnalysis(eventId: string): Promise<APIResponse<any>> {
    return this.request<any>(`/api/v1/agent/analyze/${eventId}`, {
      method: 'POST',
    });
  }

  async executeAIAction(
    eventId: string,
    actionId: string,
    approved: boolean
  ): Promise<APIResponse<AIAction>> {
    return this.request<AIAction>(`/api/v1/incidents/${eventId}/actions/${actionId}/execute`, {
      method: 'POST',
      body: JSON.stringify({ approved }),
    });
  }

  async rollbackAction(
    eventId: string,
    actionId: string
  ): Promise<APIResponse<AIAction>> {
    return this.request<AIAction>(`/api/v1/incidents/${eventId}/actions/${actionId}/rollback`, {
      method: 'POST',
    });
  }

  async emergencyStop(): Promise<APIResponse<void>> {
    return this.request<void>('/api/v1/agent/emergency-stop', {
      method: 'POST',
    });
  }

  // AI Agent Toggle endpoints
  async getAIAgentToggle(): Promise<APIResponse<{ ai_agent_enabled: boolean; message: string }>> {
    return this.request<{ ai_agent_enabled: boolean; message: string }>('/api/v1/agent/toggle');
  }

  async setAIAgentToggle(enabled: boolean): Promise<APIResponse<{ success: boolean; ai_agent_enabled: boolean; message: string }>> {
    return this.request<{ success: boolean; ai_agent_enabled: boolean; message: string }>(`/api/v1/agent/toggle?enabled=${enabled}`, {
      method: 'POST',
    });
  }

  // Safety and Risk Management endpoints
  async getSafetyConfig(): Promise<APIResponse<any>> {
    return this.request<any>('/api/v1/agent/safety-config');
  }

  async updateSafetyConfig(config: any): Promise<APIResponse<any>> {
    return this.request<any>('/api/v1/agent/safety-config', {
      method: 'PUT',
      body: JSON.stringify(config),
    });
  }

  async executeDryRun(actionPlan: any[]): Promise<APIResponse<any[]>> {
    return this.request<any[]>('/api/v1/agent/dry-run', {
      method: 'POST',
      body: JSON.stringify(actionPlan),
    });
  }

  async calculateConfidence(incidentData: any): Promise<APIResponse<any>> {
    return this.request<any>('/api/v1/agent/confidence-score', {
      method: 'POST',
      body: JSON.stringify(incidentData),
    });
  }

  async assessRisk(actionType: string, actionDetails: any = {}): Promise<APIResponse<any>> {
    return this.request<any>('/api/v1/agent/risk-assessment', {
      method: 'POST',
      body: JSON.stringify({ action_type: actionType, action_details: actionDetails }),
    });
  }

  async getPendingApprovals(): Promise<APIResponse<any[]>> {
    return this.request<any[]>('/api/v1/agent/approvals/pending');
  }

  async approveAction(approvalId: string, comments: string = ''): Promise<APIResponse<any>> {
    return this.request<any>(`/api/v1/agent/approvals/${approvalId}/approve`, {
      method: 'POST',
      body: JSON.stringify({ comments }),
    });
  }

  async rejectAction(approvalId: string, comments: string = ''): Promise<APIResponse<any>> {
    return this.request<any>(`/api/v1/agent/approvals/${approvalId}/reject`, {
      method: 'POST',
      body: JSON.stringify({ comments }),
    });
  }

  async getActionHistory(): Promise<APIResponse<any[]>> {
    return this.request<any[]>('/api/v1/agent/action-history');
  }

  async rollbackAgentAction(actionId: string): Promise<APIResponse<any>> {
    return this.request<any>(`/api/v1/agent/rollback/${actionId}`, {
      method: 'POST',
    });
  }

  async rollbackLastAction(): Promise<APIResponse<any>> {
    return this.request<any>('/api/v1/agent/rollback-last', {
      method: 'POST',
    });
  }

  async getConfidenceHistory(): Promise<APIResponse<any[]>> {
    return this.request<any[]>('/api/v1/agent/confidence-history');
  }

  async getAISettings(): Promise<APIResponse<any>> {
    return this.request<any>('/api/v1/settings/ai');
  }

  async updateAISettings(settings: any): Promise<APIResponse<any>> {
    return this.request<any>('/api/v1/settings/ai', {
      method: 'PUT',
      body: JSON.stringify(settings),
    });
  }

  async getAlertSettings(): Promise<APIResponse<any>> {
    return this.request<any>('/api/v1/settings/alerts');
  }

  async updateAlertSettings(settings: any): Promise<APIResponse<any>> {
    return this.request<any>('/api/v1/settings/alerts', {
      method: 'PUT',
      body: JSON.stringify(settings),
    });
  }

  async getSecuritySettings(): Promise<APIResponse<any>> {
    return this.request<any>('/api/v1/settings/security');
  }

  async updateSecuritySettings(settings: any): Promise<APIResponse<any>> {
    return this.request<any>('/api/v1/settings/security', {
      method: 'PUT',
      body: JSON.stringify(settings),
    });
  }

  async getAPIKeySettings(): Promise<APIResponse<any>> {
    return this.request<any>('/api/v1/settings/api-keys');
  }

  async updateAPIKeySettings(settings: any): Promise<APIResponse<any>> {
    return this.request<any>('/api/v1/settings/api-keys', {
      method: 'PUT',
      body: JSON.stringify(settings),
    });
  }

  // Analytics endpoints
  async getAnalytics(params?: {
    start_date?: string;
    end_date?: string;
    granularity?: 'hour' | 'day' | 'week' | 'month';
  }): Promise<APIResponse<AnalyticsData>> {
    const queryParams = new URLSearchParams(params as any).toString();
    return this.request<AnalyticsData>(`/api/v1/analytics${queryParams ? `?${queryParams}` : ''}`);
  }

  async getServiceHealth(service?: string): Promise<APIResponse<any>> {
    const endpoint = service ? `/api/v1/analytics/services/${service}` : '/api/v1/analytics/services';
    return this.request<any>(endpoint);
  }

  async getPatterns(): Promise<APIResponse<any>> {
    return this.request<any>('/api/v1/analytics/patterns');
  }

  async exportReport(format: 'csv' | 'pdf', params?: {
    start_date?: string;
    end_date?: string;
  }): Promise<Blob> {
    const queryParams = new URLSearchParams(params as any).toString();
    const response = await fetch(
      `${this.baseURL}/api/v1/analytics/export?format=${format}${queryParams ? `&${queryParams}` : ''}`,
      {
        headers: {
          'Content-Type': 'application/json',
        },
      }
    );

    if (!response.ok) {
      throw new Error('Export failed');
    }

    return response.blob();
  }

  // Security endpoints
  async getAuditLogs(params?: {
    start_date?: string;
    end_date?: string;
    user_id?: string;
    action_type?: string;
    limit?: number;
    offset?: number;
  }): Promise<APIResponse<any>> {
    const queryParams = new URLSearchParams(params as any).toString();
    return this.request<any>(`/api/v1/security/audit${queryParams ? `?${queryParams}` : ''}`);
  }

  async getPermissions(): Promise<APIResponse<any>> {
    return this.request<any>('/api/v1/security/permissions');
  }

  async updatePermissions(userId: string, permissions: string[]): Promise<APIResponse<any>> {
    return this.request<any>(`/api/v1/security/permissions/${userId}`, {
      method: 'PUT',
      body: JSON.stringify({ permissions }),
    });
  }

  async rotateAPIKey(keyId: string): Promise<APIResponse<any>> {
    return this.request<any>(`/api/v1/security/api-keys/${keyId}/rotate`, {
      method: 'POST',
    });
  }

  // Monitoring endpoints
  async getLogs(params?: {
    level?: string;
    source?: string;
    search?: string;
    limit?: number;
  }): Promise<APIResponse<any>> {
    const queryParams = new URLSearchParams(params as any).toString();
    return this.request<any>(`/api/v1/monitoring/logs${queryParams ? `?${queryParams}` : ''}`);
  }

  async getMetrics(): Promise<APIResponse<any>> {
    return this.request<any>('/api/v1/monitoring/metrics');
  }

  async getAlerts(): Promise<APIResponse<any>> {
    return this.request<any>('/api/v1/monitoring/alerts');
  }

  // Settings endpoints
  async getSettings(): Promise<APIResponse<any>> {
    return this.request<any>('/api/v1/settings');
  }

  async updateSettings(settings: any): Promise<APIResponse<any>> {
    return this.request<any>('/api/v1/settings', {
      method: 'PUT',
      body: JSON.stringify(settings),
    });
  }

  async getNotificationPreferences(): Promise<APIResponse<any>> {
    return this.request<any>('/api/v1/settings/notifications');
  }

  async updateNotificationPreferences(preferences: any): Promise<APIResponse<any>> {
    return this.request<any>('/api/v1/settings/notifications', {
      method: 'PUT',
      body: JSON.stringify(preferences),
    });
  }

  // Health check
  async healthCheck(): Promise<APIResponse<{ status: string; checks: Record<string, any> }>> {
    return this.request<{ status: string; checks: Record<string, any> }>('/health');
  }

}

// Export singleton instance
export const apiClient = new APIClient();

// Export hooks for React Query
export const queryKeys = {
  dashboard: ['dashboard', 'metrics'],
  dashboardStats: ['dashboard', 'stats'],
  activityFeed: ['dashboard', 'activity'],
  incidents: (params?: any) => ['incidents', params],
  incident: (id: string) => ['incident', id],
  incidentTimeline: (id: string) => ['incident', id, 'timeline'],
  aiConfig: ['ai-agent', 'config'],
  aiAgentToggle: ['ai-agent', 'toggle'],
  agentStatus: ['ai-agent', 'status'],
  safetyConfig: ['ai-agent', 'safety-config'],
  pendingApprovals: ['ai-agent', 'approvals', 'pending'],
  actionHistory: ['ai-agent', 'action-history'],
  confidenceHistory: ['ai-agent', 'confidence-history'],
  analytics: (params?: any) => ['analytics', params],
  serviceHealth: (service?: string) => ['analytics', 'services', service],
  patterns: ['analytics', 'patterns'],
  auditLogs: (params?: any) => ['security', 'audit', params],
  permissions: ['security', 'permissions'],
  logs: (params?: any) => ['monitoring', 'logs', params],
  metrics: ['monitoring', 'metrics'],
  alerts: ['monitoring', 'alerts'],
  settings: ['settings'],
  notifications: ['settings', 'notifications'],
} as const;
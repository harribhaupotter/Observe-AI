import { NextRequest, NextResponse } from 'next/server';

// Public endpoint for dashboard metrics - fetches from core_api API
export async function GET(request: NextRequest) {
  try {
    // For server-side fetch, use the internal Docker service name
    const core_apiUrl = process.env.NEXT_INTERNAL_API_URL || 'http://core_api:8000';

    // Fetch metrics from the backend's legacy compatibility endpoint
    const response = await fetch(`${core_apiUrl}/api/v1/dashboard/metrics`, {
      headers: { 'Content-Type': 'application/json' },
      cache: 'no-store',
    });

    if (!response.ok) {
      throw new Error(`Failed to fetch metrics from core_api: ${response.status}`);
    }

    const data = await response.json();
    return NextResponse.json(data);
  } catch (error) {
    console.error('Error fetching dashboard metrics:', error);
    // Return empty metrics instead of hardcoded numbers to indicate an error state
    return NextResponse.json({
      activeIncidents: 0,
      resolvedToday: 0,
      resolvedTodayChange: 0,
      avgResponseTime: '0 min',
      healthScore: 0,
      aiAgentStatus: 'offline',
    });
  }
}
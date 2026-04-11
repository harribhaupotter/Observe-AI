import { NextRequest, NextResponse } from 'next/server';

// Public endpoint for recent AI actions - fetches from core_api API
export async function GET(request: NextRequest) {
  try {
    const { searchParams } = new URL(request.url);
    const limit = parseInt(searchParams.get('limit') || '10');
    // For server-side fetch, use the internal Docker service name
    const core_apiUrl = process.env.NEXT_INTERNAL_API_URL || 'http://core_api:8000';

    const response = await fetch(`${core_apiUrl}/api/v1/dashboard/ai-actions?limit=${limit}`, {
      headers: { 'Content-Type': 'application/json' },
      cache: 'no-store',
    });

    if (!response.ok) {
      throw new Error(`Failed to fetch AI actions from core_api: ${response.status}`);
    }

    const data = await response.json();
    return NextResponse.json(data);
  } catch (error) {
    console.error('Error fetching recent AI actions:', error);
    return NextResponse.json([]);
  }
}
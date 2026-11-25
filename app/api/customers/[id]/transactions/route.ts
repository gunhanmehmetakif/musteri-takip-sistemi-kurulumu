import { authenticatedPythonProxy } from '@/lib/python-service'

export const runtime = 'nodejs'

type RouteContext = { params: Promise<{ id: string }> }

export async function GET(request: Request, { params }: RouteContext) {
  const { id } = await params
  return authenticatedPythonProxy(request, `/api/v1/customers/${encodeURIComponent(id)}/transactions`)
}

export async function POST(request: Request, { params }: RouteContext) {
  const { id } = await params
  return authenticatedPythonProxy(request, `/api/v1/customers/${encodeURIComponent(id)}/transactions`)
}

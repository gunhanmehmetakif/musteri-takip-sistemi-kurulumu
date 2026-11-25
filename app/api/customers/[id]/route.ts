import { authenticatedPythonProxy } from '@/lib/python-service'

export const runtime = 'nodejs'

type RouteContext = { params: Promise<{ id: string }> }

export async function PATCH(request: Request, { params }: RouteContext) {
  const { id } = await params
  return authenticatedPythonProxy(request, `/api/v1/customers/${encodeURIComponent(id)}`)
}

export async function DELETE(request: Request, { params }: RouteContext) {
  const { id } = await params
  return authenticatedPythonProxy(request, `/api/v1/customers/${encodeURIComponent(id)}`)
}

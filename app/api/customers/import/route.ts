import { authenticatedPythonProxy } from '@/lib/python-service'

export const runtime = 'nodejs'

export async function POST(request: Request) {
  return authenticatedPythonProxy(request, '/api/v1/customers/import')
}

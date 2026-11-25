import { authenticatedPythonProxy } from '@/lib/python-service'

export const runtime = 'nodejs'

const orderStatuses = new Set(['order_received', 'preparing', 'shipped', 'delivered'])

type RouteContext = { params: Promise<{ orderId: string }> }

export async function PATCH(request: Request, context: RouteContext) {
  const { orderId } = await context.params
  return authenticatedPythonProxy(request, `/api/v1/orders/${encodeURIComponent(orderId)}`)
}

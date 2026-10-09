import { headers } from 'next/headers'
import { ensureDatabaseSchema, getSessionUserId, jsonError, pool } from '@/lib/db'
import { orderSelect, serializeOrder, UUID_PATTERN } from '../route'

export const runtime = 'nodejs'

const orderStatuses = new Set(['order_received', 'preparing', 'shipped', 'delivered'])

type RouteContext = { params: Promise<{ orderId: string }> }

export async function PATCH(request: Request, context: RouteContext) {
  await ensureDatabaseSchema()
  const userId = await getSessionUserId(await headers())
  if (!userId) return jsonError('Oturum açmanız gerekiyor.', 401)

  const { orderId } = await context.params
  if (!UUID_PATTERN.test(orderId)) return jsonError('Geçersiz sipariş numarası.', 400)

  let input: unknown
  try {
    input = await request.json()
  } catch {
    return jsonError('Geçerli bir sipariş güncellemesi gönderin.', 400)
  }
  if (!input || typeof input !== 'object' || Array.isArray(input)) return jsonError('Geçersiz sipariş bilgisi.', 400)

  const body = input as Record<string, unknown>
  if (typeof body.status !== 'string' || !orderStatuses.has(body.status)) {
    return jsonError('Geçerli bir sipariş durumu seçin.', 400)
  }
  if (body.deliveryCode !== undefined && typeof body.deliveryCode !== 'string') {
    return jsonError('Teslimat kodu metin biçiminde olmalıdır.', 400)
  }
  const deliveryCode = typeof body.deliveryCode === 'string' ? body.deliveryCode.trim() : null
  if (deliveryCode !== null && deliveryCode.length > 80) return jsonError('Teslimat kodu 80 karakteri aşamaz.', 400)

  const updated = await pool.query(
    `UPDATE orders AS o
     SET status = $3, delivery_code = COALESCE($4, o.delivery_code), updated_at = now()
     WHERE o.id = $1 AND o.user_id = $2
       AND EXISTS (SELECT 1 FROM customers c WHERE c.id = o.customer_id AND c.user_id = o.user_id)
     RETURNING o.id`,
    [orderId, userId, body.status, deliveryCode],
  )
  if (!updated.rowCount) return jsonError('Sipariş bulunamadı.', 404)

  const result = await pool.query(`${orderSelect} WHERE o.id = $1 AND o.user_id = $2`, [orderId, userId])
  if (!result.rows[0]) return jsonError('Sipariş bulunamadı.', 404)
  return Response.json({ order: serializeOrder(result.rows[0]) })
}

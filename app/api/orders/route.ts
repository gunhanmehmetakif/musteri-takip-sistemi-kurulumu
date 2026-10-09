import { headers } from 'next/headers'
import { ensureDatabaseSchema, getSessionUserId, jsonError, pool } from '@/lib/db'

export const runtime = 'nodejs'

const uuidPattern = /^[0-9a-f]{8}-[0-9a-f]{4}-[1-8][0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/i
const statuses = ['order_received', 'preparing', 'shipped', 'delivered'] as const
const orderColumns = `o.id, o.customer_id AS "customerId", c.name AS "customerName", c.phone AS "customerPhone",
  o.item_name AS "itemName", o.amount::float8 AS amount, o.delivery_code AS "deliveryCode",
  o.status, o.created_at AS "createdAt"`

export async function GET() {
  await ensureDatabaseSchema()
  const userId = await getSessionUserId(await headers())
  if (!userId) return jsonError('Oturum açmanız gerekiyor.', 401)

  const result = await pool.query(
    `SELECT ${orderColumns} FROM orders o
     INNER JOIN customers c ON c.id = o.customer_id AND c.user_id = o.user_id
     WHERE o.user_id = $1 ORDER BY o.created_at DESC`,
    [userId],
  )
  return Response.json({ orders: result.rows })
}

export async function POST(request: Request) {
  await ensureDatabaseSchema()
  const userId = await getSessionUserId(await headers())
  if (!userId) return jsonError('Oturum açmanız gerekiyor.', 401)

  let input: unknown
  try {
    input = await request.json()
  } catch {
    return jsonError('Geçerli sipariş bilgileri gönderin.', 400)
  }

  if (!input || typeof input !== 'object' || Array.isArray(input)) return jsonError('Geçersiz sipariş bilgileri.', 400)
  const data = input as Record<string, unknown>
  const customerId = typeof data.customerId === 'string' ? data.customerId : ''
  const itemName = typeof data.itemName === 'string' ? data.itemName.trim() : ''
  const deliveryCode = typeof data.deliveryCode === 'string' ? data.deliveryCode.trim() : ''
  const amount = Number(data.amount)

  if (!uuidPattern.test(customerId)) return jsonError('Bir müşteri seçin.', 400)
  if (!itemName || itemName.length > 200) return jsonError('Ürün adı zorunludur ve 200 karakteri aşamaz.', 400)
  if (!Number.isFinite(amount) || amount < 0 || amount > 1_000_000_000) return jsonError('Sipariş tutarı 0 ile 1.000.000.000 arasında olmalıdır.', 400)
  if (deliveryCode.length > 80 || /[\u0000-\u001f]/.test(deliveryCode)) return jsonError('Teslimat kodu 80 karakterden kısa olmalıdır.', 400)

  const result = await pool.query(
    `INSERT INTO orders (user_id, customer_id, item_name, amount, delivery_code)
     SELECT $1, c.id, $3, $4, $5 FROM customers c WHERE c.id = $2 AND c.user_id = $1
     RETURNING id`,
    [userId, customerId, itemName, amount, deliveryCode || '*****'],
  )
  if (!result.rows[0]) return jsonError('Seçilen müşteri bulunamadı.', 404)

  const order = await pool.query(
    `SELECT ${orderColumns} FROM orders o
     INNER JOIN customers c ON c.id = o.customer_id AND c.user_id = o.user_id
     WHERE o.id = $1 AND o.user_id = $2`,
    [result.rows[0].id, userId],
  )
  return Response.json({ order: order.rows[0] }, { status: 201 })
}

export async function PATCH(request: Request) {
  await ensureDatabaseSchema()
  const userId = await getSessionUserId(await headers())
  if (!userId) return jsonError('Oturum açmanız gerekiyor.', 401)

  let input: unknown
  try {
    input = await request.json()
  } catch {
    return jsonError('Geçerli sipariş bilgileri gönderin.', 400)
  }
  if (!input || typeof input !== 'object' || Array.isArray(input)) return jsonError('Geçersiz sipariş bilgileri.', 400)
  const data = input as Record<string, unknown>
  const orderId = typeof data.orderId === 'string' ? data.orderId : ''
  const status = typeof data.status === 'string' ? data.status : ''

  if (!uuidPattern.test(orderId)) return jsonError('Geçerli bir sipariş seçin.', 400)
  if (!statuses.includes(status as (typeof statuses)[number])) return jsonError('Geçerli bir sipariş durumu seçin.', 400)

  const result = await pool.query(
    `UPDATE orders SET status = $3, updated_at = now()
     WHERE id = $1 AND user_id = $2
     RETURNING id`,
    [orderId, userId, status],
  )
  if (!result.rows[0]) return jsonError('Sipariş bulunamadı.', 404)

  const order = await pool.query(
    `SELECT ${orderColumns} FROM orders o
     INNER JOIN customers c ON c.id = o.customer_id AND c.user_id = o.user_id
     WHERE o.id = $1 AND o.user_id = $2`,
    [orderId, userId],
  )
  return Response.json({ order: order.rows[0] })
}

export async function DELETE(request: Request) {
  await ensureDatabaseSchema()
  const userId = await getSessionUserId(await headers())
  if (!userId) return jsonError('Oturum açmanız gerekiyor.', 401)

  let input: unknown
  try {
    input = await request.json()
  } catch {
    return jsonError('Geçerli bir sipariş seçin.', 400)
  }
  if (!input || typeof input !== 'object' || Array.isArray(input)) return jsonError('Geçersiz sipariş bilgileri.', 400)
  const orderId = (input as Record<string, unknown>).orderId
  if (typeof orderId !== 'string' || !uuidPattern.test(orderId)) return jsonError('Geçerli bir sipariş seçin.', 400)

  const result = await pool.query('DELETE FROM orders WHERE id = $1 AND user_id = $2 RETURNING id', [orderId, userId])
  if (!result.rowCount) return jsonError('Sipariş bulunamadı.', 404)
  return Response.json({ success: true })
}

export type OrderStatus = (typeof statuses)[number]

export function orderStatusLabel(status: OrderStatus) {
  const labels: Record<OrderStatus, string> = {
    order_received: 'Sipariş alındı',
    preparing: 'Hazırlanıyor',
    shipped: 'Kargoya verildi',
    delivered: 'Teslim edildi',
  }
  return labels[status]
}

export function orderStatusMessage(status: OrderStatus, customerName: string, deliveryCode: string) {
  const name = customerName.trim()
  const code = deliveryCode.trim() || '*****'
  const templates: Record<OrderStatus, string> = {
    order_received: `Sayın ${name}, siparişiniz alınmıştır.`,
    preparing: `Sayın ${name}, siparişiniz hazırlanmaktadır.`,
    shipped: `Sayın ${name}, siparişiniz kargoya verilmiştir. ${code} kodu ile gün içinde teslim alabilirsiniz.`,
    delivered: `Sayın ${name}, siparişiniz teslim edilmiştir. Mutlu günlerde kullanın.`,
  }
  return templates[status]
}

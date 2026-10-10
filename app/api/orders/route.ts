import { headers } from 'next/headers'
import { formatOrderDate } from '@/lib/date'
import { ensureDatabaseSchema, getSessionUserId, jsonError, pool } from '@/lib/db'

export const runtime = 'nodejs'

const orderSelect = `SELECT o.id, o.customer_id AS "customerId", c.name AS "customerName", c.phone AS "customerPhone", o.item_name AS "itemName", o.amount, o.delivery_code AS "deliveryCode", o.status, o.created_at AS "createdAt", o.updated_at AS "updatedAt" FROM orders o JOIN customers c ON c.id = o.customer_id AND c.user_id = o.user_id`
const UUID_PATTERN = /^[0-9a-f]{8}-[0-9a-f]{4}-[1-8][0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/i

function serializeOrder(row: Record<string, unknown>) {
  return {
    ...row,
    amount: Number(row.amount),
    createdAt: new Date(row.createdAt as string | Date).toISOString(),
    updatedAt: new Date(row.updatedAt as string | Date).toISOString(),
    formattedCreatedAt: formatOrderDate(row.createdAt as string | Date),
  }
}

export async function GET() {
  await ensureDatabaseSchema()
  const userId = await getSessionUserId(await headers())
  if (!userId) return jsonError('Oturum açmanız gerekiyor.', 401)

  const result = await pool.query(`${orderSelect} WHERE o.user_id = $1 ORDER BY o.created_at DESC`, [userId])
  return Response.json({ orders: result.rows.map(serializeOrder) })
}

export async function POST(request: Request) {
  await ensureDatabaseSchema()
  const userId = await getSessionUserId(await headers())
  if (!userId) return jsonError('Oturum açmanız gerekiyor.', 401)

  let input: unknown
  try {
    input = await request.json()
  } catch {
    return jsonError('Geçerli bir sipariş isteği gönderin.', 400)
  }
  if (!input || typeof input !== 'object' || Array.isArray(input)) return jsonError('Geçersiz sipariş bilgisi.', 400)

  const body = input as Record<string, unknown>
  const customerId = typeof body.customerId === 'string' ? body.customerId : ''
  const itemName = typeof body.itemName === 'string' ? body.itemName.trim() : ''
  const amount = Number(body.amount)
  const deliveryCode = typeof body.deliveryCode === 'string' ? body.deliveryCode.trim() : ''

  if (!UUID_PATTERN.test(customerId)) return jsonError('Lütfen geçerli bir müşteri seçin.', 400)
  if (!itemName || itemName.length > 200) return jsonError('Sipariş açıklaması zorunludur ve 200 karakteri aşamaz.', 400)
  if (!Number.isFinite(amount) || amount < 0 || amount > 9_999_999_999.99) return jsonError('Sipariş tutarı geçerli olmalıdır.', 400)
  if (deliveryCode.length > 80) return jsonError('Teslimat kodu 80 karakteri aşamaz.', 400)

  const inserted = await pool.query(
    `INSERT INTO orders (user_id, customer_id, item_name, amount, delivery_code)
     SELECT $1, c.id, $3, $4, $5 FROM customers c WHERE c.id = $2 AND c.user_id = $1
     RETURNING id`,
    [userId, customerId, itemName, amount, deliveryCode || '*****'],
  )
  if (!inserted.rowCount) return jsonError('Seçilen müşteri bulunamadı.', 404)

  const result = await pool.query(`${orderSelect} WHERE o.id = $1 AND o.user_id = $2`, [inserted.rows[0].id, userId])
  return Response.json({ order: serializeOrder(result.rows[0]) }, { status: 201 })
}

export { orderSelect, serializeOrder }
export { UUID_PATTERN }

import { headers } from 'next/headers'
import { ensureDatabaseSchema, getSessionUserId, insertCustomer, jsonError, normalizeCustomer, pool } from '@/lib/db'

export const runtime = 'nodejs'

export async function GET() {
  await ensureDatabaseSchema()
  const userId = await getSessionUserId(await headers())
  if (!userId) return jsonError('Oturum açmanız gerekiyor.', 401)

  const result = await pool.query(
    `SELECT id, name, email, phone, company, total_purchase, created_at
     FROM customers WHERE user_id = $1 ORDER BY total_purchase DESC, created_at DESC`,
    [userId],
  )
  return Response.json({ customers: result.rows })
}

export async function POST(request: Request) {
  await ensureDatabaseSchema()
  const userId = await getSessionUserId(await headers())
  if (!userId) return jsonError('Oturum açmanız gerekiyor.', 401)

  try {
    const customerInput = normalizeCustomer(await request.json())
    const customer = await insertCustomer(userId, customerInput)
    if (!customer) return jsonError('Bu e-posta adresi listenizde zaten kayıtlı.', 409)
    return Response.json({ customer }, { status: 201 })
  } catch (error) {
    return jsonError(error instanceof Error ? error.message : 'Müşteri eklenemedi.', 400)
  }
}

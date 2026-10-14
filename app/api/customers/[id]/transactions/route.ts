import { headers } from 'next/headers'
import {
  ensureDatabaseSchema,
  getSessionUserId,
  jsonError,
  mapTransaction,
  pool,
  recordCustomerTransaction,
} from '@/lib/db'

export const runtime = 'nodejs'

const UUID_PATTERN = /^[0-9a-f]{8}-[0-9a-f]{4}-[1-8][0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/i

export async function GET(_request: Request, { params }: { params: Promise<{ id: string }> }) {
  await ensureDatabaseSchema()
  const userId = await getSessionUserId(await headers())
  if (!userId) return jsonError('Oturum açmanız gerekiyor.', 401)

  const { id } = await params
  if (!UUID_PATTERN.test(id)) return jsonError('Geçersiz müşteri kaydı.', 400)

  const result = await pool.query(
    `SELECT id, customer_id, type, item_name, amount, note, created_at
     FROM customer_transactions
     WHERE user_id = $1 AND customer_id = $2
     ORDER BY created_at DESC
     LIMIT 100`,
    [userId, id],
  )

  return Response.json({ transactions: result.rows.map(mapTransaction) })
}

export async function POST(request: Request, { params }: { params: Promise<{ id: string }> }) {
  await ensureDatabaseSchema()
  const userId = await getSessionUserId(await headers())
  if (!userId) return jsonError('Oturum açmanız gerekiyor.', 401)

  const { id } = await params
  if (!UUID_PATTERN.test(id)) return jsonError('Geçersiz müşteri kaydı.', 400)

  try {
    const body = (await request.json()) as Record<string, unknown>
    const type = typeof body.type === 'string' ? body.type : ''
    const itemName = typeof body.itemName === 'string' ? body.itemName.trim() : ''
    const amount = Number(body.amount ?? 0)
    const note = typeof body.note === 'string' ? body.note.trim() : ''

    if (!['purchase', 'return', 'exchange'].includes(type)) {
      return jsonError('İşlem türü "purchase" (Alışveriş), "return" (İade) veya "exchange" (Değişim) olmalıdır.', 400)
    }
    if (!itemName || itemName.length > 200) {
      return jsonError('Ürün veya işlem açıklaması 1 ile 200 karakter arasında olmalıdır.', 400)
    }
    if (!Number.isFinite(amount) || amount < 0 || amount > 1_000_000_000) {
      return jsonError('Tutar 0 ile 1.000.000.000 arasında geçerli bir sayı olmalıdır.', 400)
    }
    if (note.length > 500) {
      return jsonError('Not 500 karakteri aşamaz.', 400)
    }

    const result = await recordCustomerTransaction(userId, id, {
      type: type as 'purchase' | 'return' | 'exchange',
      itemName,
      amount,
      note,
    })

    return Response.json(result, { status: 201 })
  } catch (error) {
    return jsonError(error instanceof Error ? error.message : 'İşlem kaydedilemedi.', 400)
  }
}

import { headers } from 'next/headers'
import { ensureDatabaseSchema, getSessionUserId, jsonError, pool } from '@/lib/db'

export const runtime = 'nodejs'

export async function DELETE(_request: Request, { params }: { params: Promise<{ id: string }> }) {
  await ensureDatabaseSchema()
  const userId = await getSessionUserId(await headers())
  if (!userId) return jsonError('Oturum açmanız gerekiyor.', 401)

  const { id } = await params
  if (!/^[0-9a-f]{8}-[0-9a-f]{4}-[1-8][0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/i.test(id)) {
    return jsonError('Geçersiz müşteri kaydı.', 400)
  }

  const result = await pool.query('DELETE FROM customers WHERE id = $1 AND user_id = $2', [id, userId])
  if (!result.rowCount) return jsonError('Müşteri bulunamadı.', 404)
  return Response.json({ deleted: true })
}

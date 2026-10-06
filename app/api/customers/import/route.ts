import { headers } from 'next/headers'
import { ensureDatabaseSchema, getSessionUserId, insertCustomer, jsonError, normalizeCustomer } from '@/lib/db'

export const runtime = 'nodejs'

export async function POST(request: Request) {
  await ensureDatabaseSchema()
  const userId = await getSessionUserId(await headers())
  if (!userId) return jsonError('Oturum açmanız gerekiyor.', 401)

  try {
    const body = await request.json()
    if (!body || !Array.isArray(body.customers) || body.customers.length === 0) {
      return jsonError('Aktarılacak müşteri listesi boş.', 400)
    }
    if (body.customers.length > 500) return jsonError('Tek seferde en fazla 500 müşteri aktarabilirsiniz.', 400)

    const normalized = body.customers.map(normalizeCustomer)
    const importedCustomers = []
    for (const customer of normalized) {
      const inserted = await insertCustomer(userId, customer)
      if (inserted) importedCustomers.push(inserted)
    }

    return Response.json({
      customers: importedCustomers,
      imported: importedCustomers.length,
      skipped: normalized.length - importedCustomers.length,
    })
  } catch (error) {
    return jsonError(error instanceof Error ? error.message : 'CSV aktarımı tamamlanamadı.', 400)
  }
}

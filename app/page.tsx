import { headers } from 'next/headers'
import { CustomerDashboard, CustomerLogin } from '@/components/customer-dashboard'
import { auth } from '@/lib/auth'
import { ensureDatabaseSchema, mapCustomer, pool } from '@/lib/db'

export const dynamic = 'force-dynamic'

export default async function HomePage() {
  await ensureDatabaseSchema()
  const session = await auth.api.getSession({ headers: await headers() })
  if (!session?.user) return <CustomerLogin />

  const result = await pool.query(
    `SELECT id, name, email, phone, company, total_purchase, created_at
     FROM customers WHERE user_id = $1 ORDER BY total_purchase DESC, created_at DESC`,
    [session.user.id],
  )

  return (
    <CustomerDashboard
      user={{ name: session.user.name, email: session.user.email }}
      initialCustomers={result.rows.map(mapCustomer)}
    />
  )
}

export const metadata = {
  title: 'Müşteriler | Müşteri360',
  description: 'Müşterilerinizi, iletişim bilgilerini ve alışveriş tutarlarını yönetin.',
}

import { headers } from 'next/headers'
import { CustomerDashboard, CustomerLogin } from '@/components/customer-dashboard'
import { getAuth } from '@/lib/auth'

export const dynamic = 'force-dynamic'

export default async function HomePage() {
  const auth = await getAuth()
  const session = await auth.api.getSession({ headers: await headers() })
  if (!session?.user) return <CustomerLogin />

  return (
    <CustomerDashboard
      user={{ name: session.user.name, email: session.user.email }}
      initialCustomers={[]}
    />
  )
}

export const metadata = {
  title: 'Müşteriler | Müşteri360',
  description: 'Müşterilerinizi, iletişim bilgilerini ve alışveriş tutarlarını yönetin.',
}

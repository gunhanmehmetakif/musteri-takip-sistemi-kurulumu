import { headers } from 'next/headers'
import { redirect } from 'next/navigation'
import { OrdersManagement } from '@/components/orders-management'
import { getAuth } from '@/lib/auth'

export const dynamic = 'force-dynamic'

export default async function OrdersPage() {
  const auth = await getAuth()
  const session = await auth.api.getSession({ headers: await headers() })
  if (!session?.user) redirect('/')

  return (
    <OrdersManagement
      user={{ name: session.user.name, email: session.user.email }}
      customers={[]}
      initialOrders={[]}
    />
  )
}

export const metadata = {
  title: 'Siparişler | Müşteri360',
  description: 'Sipariş durumlarını yönetin ve demo durum bildirimlerini kaydedin.',
}

import { headers } from 'next/headers'
import { redirect } from 'next/navigation'
import { OrdersManagement, type Customer, type Order } from '@/components/orders-management'
import { getAuth } from '@/lib/auth'
import { formatOrderDate } from '@/lib/date'
import { ensureDatabaseSchema, pool } from '@/lib/db'

export const dynamic = 'force-dynamic'

export default async function OrdersPage() {
  const auth = await getAuth()
  const session = await auth.api.getSession({ headers: await headers() })
  if (!session?.user) redirect('/')

  await ensureDatabaseSchema()
  const [customerResult, orderResult] = await Promise.all([
    pool.query<{ id: string; name: string; phone: string | null }>(
      'SELECT id, name, phone FROM customers WHERE user_id = $1 ORDER BY name ASC',
      [session.user.id],
    ),
    pool.query<{
      id: string
      customerId: string
      customerName: string
      customerPhone: string | null
      itemName: string
      amount: string | number
      deliveryCode: string
      status: Order['status']
      createdAt: Date | string
      updatedAt: Date | string
    }>(
      `SELECT o.id, o.customer_id AS "customerId", c.name AS "customerName", c.phone AS "customerPhone",
        o.item_name AS "itemName", o.amount, o.delivery_code AS "deliveryCode", o.status,
        o.created_at AS "createdAt", o.updated_at AS "updatedAt"
       FROM orders o
       JOIN customers c ON c.id = o.customer_id AND c.user_id = o.user_id
       WHERE o.user_id = $1
       ORDER BY o.created_at DESC`,
      [session.user.id],
    ),
  ])

  const customers: Customer[] = customerResult.rows
  const initialOrders: Order[] = orderResult.rows.map((row) => ({
    ...row,
    amount: Number(row.amount),
    createdAt: new Date(row.createdAt).toISOString(),
    updatedAt: new Date(row.updatedAt).toISOString(),
    formattedCreatedAt: formatOrderDate(row.createdAt),
  }))

  return (
    <OrdersManagement
      user={{ name: session.user.name, email: session.user.email }}
      customers={customers}
      initialOrders={initialOrders}
    />
  )
}

export const metadata = {
  title: 'Siparişler | Müşteri360',
  description: 'Sipariş durumlarını yönetin ve müşterilere otomatik SMS metinleri hazırlayın.',
}

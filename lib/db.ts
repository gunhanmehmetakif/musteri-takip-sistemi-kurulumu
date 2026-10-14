import { Pool } from 'pg'

const connectionString = process.env.DATABASE_URL
if (!connectionString) throw new Error('DATABASE_URL is not configured.')

const globalForPool = globalThis as typeof globalThis & { crmPool?: Pool; crmSchemaReady?: Promise<void> }
export const pool = globalForPool.crmPool ?? new Pool({ connectionString, max: 5, idleTimeoutMillis: 30_000, connectionTimeoutMillis: 10_000 })
if (process.env.NODE_ENV !== 'production') globalForPool.crmPool = pool

export async function ensureDatabaseSchema() {
  if (!globalForPool.crmSchemaReady) {
    globalForPool.crmSchemaReady = (async () => {
      const client = await pool.connect()
      try {
        await client.query('BEGIN')
        await client.query(`
          CREATE TABLE IF NOT EXISTS "user" (
            id text PRIMARY KEY,
            name text NOT NULL,
            email text NOT NULL UNIQUE,
            "emailVerified" boolean NOT NULL DEFAULT false,
            image text,
            "createdAt" timestamptz NOT NULL DEFAULT now(),
            "updatedAt" timestamptz NOT NULL DEFAULT now()
          );
          CREATE TABLE IF NOT EXISTS "session" (
            id text PRIMARY KEY,
            "expiresAt" timestamptz NOT NULL,
            token text NOT NULL UNIQUE,
            "createdAt" timestamptz NOT NULL DEFAULT now(),
            "updatedAt" timestamptz NOT NULL DEFAULT now(),
            "ipAddress" text,
            "userAgent" text,
            "userId" text NOT NULL REFERENCES "user"(id) ON DELETE CASCADE
          );
          CREATE INDEX IF NOT EXISTS session_user_id_idx ON "session"("userId");
          CREATE TABLE IF NOT EXISTS "account" (
            id text PRIMARY KEY,
            "accountId" text NOT NULL,
            "providerId" text NOT NULL,
            "userId" text NOT NULL REFERENCES "user"(id) ON DELETE CASCADE,
            "accessToken" text,
            "refreshToken" text,
            "idToken" text,
            "accessTokenExpiresAt" timestamptz,
            "refreshTokenExpiresAt" timestamptz,
            scope text,
            password text,
            "createdAt" timestamptz NOT NULL DEFAULT now(),
            "updatedAt" timestamptz NOT NULL DEFAULT now()
          );
          CREATE INDEX IF NOT EXISTS account_user_id_idx ON "account"("userId");
          CREATE TABLE IF NOT EXISTS verification (
            id text PRIMARY KEY,
            identifier text NOT NULL,
            value text NOT NULL,
            "expiresAt" timestamptz NOT NULL,
            "createdAt" timestamptz DEFAULT now(),
            "updatedAt" timestamptz DEFAULT now()
          );
          CREATE INDEX IF NOT EXISTS verification_identifier_idx ON verification(identifier);
          CREATE TABLE IF NOT EXISTS customers (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            user_id text NOT NULL REFERENCES "user"(id) ON DELETE CASCADE,
            name varchar(120) NOT NULL,
            email varchar(254),
            phone varchar(40),
            company varchar(160),
            total_purchase numeric(12, 2) NOT NULL DEFAULT 0 CHECK (total_purchase >= 0),
            created_at timestamptz NOT NULL DEFAULT now()
          );
          CREATE UNIQUE INDEX IF NOT EXISTS customers_user_email_unique ON customers(user_id, lower(email)) WHERE email IS NOT NULL AND email <> '';
          CREATE INDEX IF NOT EXISTS customers_user_purchase_idx ON customers(user_id, total_purchase DESC);
          CREATE INDEX IF NOT EXISTS customers_user_created_idx ON customers(user_id, created_at DESC);
          CREATE TABLE IF NOT EXISTS orders (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            user_id text NOT NULL REFERENCES "user"(id) ON DELETE CASCADE,
            customer_id uuid NOT NULL REFERENCES customers(id) ON DELETE CASCADE,
            item_name varchar(200) NOT NULL,
            amount numeric(12, 2) NOT NULL CHECK (amount >= 0),
            delivery_code varchar(80) NOT NULL DEFAULT '*****',
            status varchar(32) NOT NULL DEFAULT 'order_received' CHECK (status IN ('order_received', 'preparing', 'shipped', 'delivered')),
            created_at timestamptz NOT NULL DEFAULT now(),
            updated_at timestamptz NOT NULL DEFAULT now()
          );
          CREATE INDEX IF NOT EXISTS orders_user_created_idx ON orders(user_id, created_at DESC);
          CREATE TABLE IF NOT EXISTS customer_transactions (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            user_id text NOT NULL REFERENCES "user"(id) ON DELETE CASCADE,
            customer_id uuid NOT NULL REFERENCES customers(id) ON DELETE CASCADE,
            type varchar(20) NOT NULL CHECK (type IN ('purchase', 'return', 'exchange')),
            item_name varchar(200) NOT NULL,
            amount numeric(12, 2) NOT NULL DEFAULT 0,
            note text,
            created_at timestamptz NOT NULL DEFAULT now()
          );
          CREATE INDEX IF NOT EXISTS customer_transactions_user_cust_idx ON customer_transactions(user_id, customer_id, created_at DESC);
        `)
        await client.query('COMMIT')
      } catch (error) {
        await client.query('ROLLBACK')
        globalForPool.crmSchemaReady = undefined
        throw error
      } finally {
        client.release()
      }
    })()
  }
  return globalForPool.crmSchemaReady
}

export type CustomerRecord = {
  id: string
  name: string
  email: string | null
  phone: string | null
  company: string | null
  totalPurchase: number
  createdAt: string
}

export type CustomerTransactionRecord = {
  id: string
  customerId: string
  type: 'purchase' | 'return' | 'exchange'
  itemName: string
  amount: number
  note: string | null
  createdAt: string
}

export function mapCustomer(row: { id: string; name: string; email: string | null; phone: string | null; company: string | null; total_purchase: string | number; created_at: Date | string }): CustomerRecord {
  return {
    id: row.id,
    name: row.name,
    email: row.email,
    phone: row.phone,
    company: row.company,
    totalPurchase: Number(row.total_purchase),
    createdAt: new Date(row.created_at).toISOString(),
  }
}

export function mapTransaction(row: {
  id: string
  customer_id: string
  type: string
  item_name: string
  amount: string | number
  note: string | null
  created_at: Date | string
}): CustomerTransactionRecord {
  return {
    id: row.id,
    customerId: row.customer_id,
    type: row.type as CustomerTransactionRecord['type'],
    itemName: row.item_name,
    amount: Number(row.amount),
    note: row.note,
    createdAt: new Date(row.created_at).toISOString(),
  }
}

export async function getSessionUserId(requestHeaders: Headers) {
  const { getAuth } = await import('@/lib/auth')
  const auth = await getAuth()
  const session = await auth.api.getSession({ headers: requestHeaders })
  return session?.user.id ?? null
}

export function normalizeCustomer(input: unknown) {
  if (!input || typeof input !== 'object' || Array.isArray(input)) throw new Error('Geçersiz müşteri bilgisi.')
  const data = input as Record<string, unknown>
  const name = typeof data.name === 'string' ? data.name.trim() : ''
  const email = typeof data.email === 'string' ? data.email.trim().toLocaleLowerCase('tr-TR') : ''
  const phone = typeof data.phone === 'string' ? data.phone.trim() : ''
  const company = typeof data.company === 'string' ? data.company.trim() : ''
  const totalPurchase = Number(data.totalPurchase ?? 0)
  if (!name || name.length > 120) throw new Error('Ad soyad zorunludur ve 120 karakteri aşamaz.')
  if (email.length > 254 || (email && !/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(email))) throw new Error('Geçerli bir e-posta adresi girin.')
  if (phone.length > 40 || company.length > 160) throw new Error('Telefon veya şirket bilgisi çok uzun.')
  if (!Number.isFinite(totalPurchase) || totalPurchase < 0 || totalPurchase > 1_000_000_000) throw new Error('Alışveriş tutarı 0 ile 1.000.000.000 arasında olmalıdır.')
  return { name, email: email || null, phone: phone || null, company: company || null, totalPurchase }
}

export async function insertCustomer(userId: string, customer: ReturnType<typeof normalizeCustomer>) {
  const result = await pool.query(
    `INSERT INTO customers (user_id, name, email, phone, company, total_purchase)
     VALUES ($1, $2, $3, $4, $5, $6)
     ON CONFLICT (user_id, lower(email)) WHERE email IS NOT NULL AND email <> '' DO NOTHING
     RETURNING id, name, email, phone, company, total_purchase, created_at`,
    [userId, customer.name, customer.email, customer.phone, customer.company, customer.totalPurchase],
  )
  return result.rows[0] ? mapCustomer(result.rows[0]) : null
}

export async function updateCustomer(
  userId: string,
  id: string,
  customer: ReturnType<typeof normalizeCustomer>,
) {
  if (customer.email) {
    const existing = await pool.query(
      `SELECT id FROM customers WHERE user_id = $1 AND lower(email) = lower($2) AND id <> $3`,
      [userId, customer.email, id],
    )
    if (existing.rows.length > 0) {
      throw new Error('Bu e-posta adresi başka bir müşterinizde zaten kayıtlı.')
    }
  }
  const result = await pool.query(
    `UPDATE customers
     SET name = $1, email = $2, phone = $3, company = $4, total_purchase = $5
     WHERE id = $6 AND user_id = $7
     RETURNING id, name, email, phone, company, total_purchase, created_at`,
    [customer.name, customer.email, customer.phone, customer.company, customer.totalPurchase, id, userId],
  )
  return result.rows[0] ? mapCustomer(result.rows[0]) : null
}

export async function recordCustomerTransaction(
  userId: string,
  customerId: string,
  input: {
    type: 'purchase' | 'return' | 'exchange'
    itemName: string
    amount: number
    note?: string
  },
) {
  const client = await pool.connect()
  try {
    await client.query('BEGIN')

    const customerCheck = await client.query(
      `SELECT id, total_purchase FROM customers WHERE id = $1 AND user_id = $2 FOR UPDATE`,
      [customerId, userId],
    )
    if (customerCheck.rows.length === 0) {
      throw new Error('Müşteri bulunamadı.')
    }

    const currentTotal = Number(customerCheck.rows[0].total_purchase)
    let newTotal = currentTotal
    if (input.type === 'purchase') {
      newTotal = currentTotal + input.amount
    } else if (input.type === 'return') {
      newTotal = Math.max(0, currentTotal - input.amount)
    } else if (input.type === 'exchange') {
      newTotal = Math.max(0, currentTotal + input.amount)
    }

    const txResult = await client.query(
      `INSERT INTO customer_transactions (user_id, customer_id, type, item_name, amount, note)
       VALUES ($1, $2, $3, $4, $5, $6)
       RETURNING id, customer_id, type, item_name, amount, note, created_at`,
      [userId, customerId, input.type, input.itemName, input.amount, input.note || null],
    )

    const updatedCustomerResult = await client.query(
      `UPDATE customers
       SET total_purchase = $1
       WHERE id = $2 AND user_id = $3
       RETURNING id, name, email, phone, company, total_purchase, created_at`,
      [newTotal, customerId, userId],
    )

    await client.query('COMMIT')
    return {
      transaction: mapTransaction(txResult.rows[0]),
      customer: mapCustomer(updatedCustomerResult.rows[0]),
    }
  } catch (error) {
    await client.query('ROLLBACK')
    throw error
  } finally {
    client.release()
  }
}

export function errorResponseMessage(error: unknown) {
  return error instanceof Error ? error.message : 'İşlem tamamlanamadı.'
}

export function isDuplicateEmailError(error: unknown) {
  return Boolean(error && typeof error === 'object' && 'code' in error && (error as { code?: string }).code === '23505')
}

export function isMissingSessionError(error: unknown) {
  return Boolean(error && typeof error === 'object' && 'status' in error && (error as { status?: number }).status === 401)
}

export function jsonError(message: string, status: number) {
  return Response.json({ error: message }, { status })
}

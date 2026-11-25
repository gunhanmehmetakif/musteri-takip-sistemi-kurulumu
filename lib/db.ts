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

export async function getSessionUserId(requestHeaders: Headers) {
  const { getAuth } = await import('@/lib/auth')
  const auth = await getAuth()
  const session = await auth.api.getSession({ headers: requestHeaders })
  return session?.user.id ?? null
}

export function jsonError(message: string, status: number) {
  return Response.json({ error: message }, { status })
}

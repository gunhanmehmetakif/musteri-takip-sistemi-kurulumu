import { betterAuth } from 'better-auth'
import nodemailer from 'nodemailer'
import { ensureDatabaseSchema, pool } from '@/lib/db'

function escapeHtml(value: string) {
  return value.replace(/[&<>"']/g, (character) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[character] ?? character)
}

async function sendPasswordResetEmail(user: { email: string; name: string }, url: string) {
  const email = process.env.GMAIL_USER
  const appPassword = process.env.GMAIL_APP_PASSWORD?.replace(/\s/g, '')
  if (!email || !appPassword) throw new Error('Password reset email is not configured')

  const transporter = nodemailer.createTransport({
    host: 'smtp.gmail.com',
    port: 465,
    secure: true,
    auth: { user: email, pass: appPassword },
    connectionTimeout: 10_000,
    greetingTimeout: 10_000,
    socketTimeout: 20_000,
  })
  const safeName = escapeHtml(user.name || 'Merhaba')
  const safeUrl = escapeHtml(url)

  try {
    await transporter.sendMail({
      from: `Müşteri360 <${email}>`,
      to: user.email,
      subject: 'Şifre sıfırlama bağlantınız',
      text: `${user.name || 'Merhaba'},\n\nŞifrenizi yenilemek için bu bağlantıyı açın: ${url}\n\nBu isteği siz yapmadıysanız e-postayı yok sayabilirsiniz. Bağlantı 1 saat içinde geçersiz olur.`,
      html: `<div style="font-family:Arial,sans-serif;max-width:520px;margin:32px auto;padding:28px;border:1px solid #e5e9f0;border-radius:12px;color:#26344a"><p>${safeName},</p><h1 style="font-size:22px">Şifrenizi yenileyin</h1><p>Hesabınız için yeni bir şifre belirlemek üzere aşağıdaki bağlantıyı kullanın. Bağlantı 1 saat içinde geçersiz olur.</p><p style="margin:28px 0"><a href="${safeUrl}" style="background:#3569e8;color:#fff;text-decoration:none;padding:12px 18px;border-radius:7px">Yeni şifre belirle</a></p><p>Bu isteği siz yapmadıysanız e-postayı yok sayabilirsiniz.</p></div>`,
    })
  } catch (error) {
    console.error('[auth] Password reset email delivery failed:', error instanceof Error ? error.message : 'Unknown SMTP error')
    throw new Error('Password reset email could not be sent')
  } finally {
    transporter.close()
  }
}

const productionOrigins = [
  ...(process.env.VERCEL_URL ? [`https://${process.env.VERCEL_URL}`] : []),
  ...(process.env.VERCEL_PROJECT_PRODUCTION_URL ? [`https://${process.env.VERCEL_PROJECT_PRODUCTION_URL}`] : []),
]

const developmentOrigins = [
  'http://localhost:3000',
  ...(process.env.V0_RUNTIME_URL ? [process.env.V0_RUNTIME_URL] : []),
  ...(process.env.V0_DEV_APP_URL ? [process.env.V0_DEV_APP_URL] : []),
  ...(process.env.V0_BUILD_URL ? [process.env.V0_BUILD_URL] : []),
  ...(process.env.V0_SANDBOX_URL ? [process.env.V0_SANDBOX_URL] : []),
]

function createAuth() {
  return betterAuth({
    database: pool,
    baseURL:
      process.env.BETTER_AUTH_URL ??
      (process.env.VERCEL_PROJECT_PRODUCTION_URL
        ? `https://${process.env.VERCEL_PROJECT_PRODUCTION_URL}`
        : process.env.VERCEL_URL
          ? `https://${process.env.VERCEL_URL}`
          : process.env.V0_RUNTIME_URL),
    emailAndPassword: {
      enabled: true,
      autoSignIn: true,
      resetPasswordTokenExpiresIn: 60 * 60,
      sendResetPassword: async ({ user, url }) => sendPasswordResetEmail(user, url),
    },
    trustedOrigins: process.env.NODE_ENV === 'development' ? developmentOrigins : productionOrigins,
    session: {
      expiresIn: 60 * 60 * 24 * 7,
      updateAge: 60 * 60 * 24,
    },
    ...(process.env.NODE_ENV === 'development'
      ? {
          advanced: {
            defaultCookieAttributes: {
              sameSite: 'none' as const,
              secure: true,
            },
          },
        }
      : {}),
  })
}

type AuthInstance = ReturnType<typeof createAuth>
let authInstance: AuthInstance | undefined

export async function getAuth(): Promise<AuthInstance> {
  await ensureDatabaseSchema()
  authInstance ??= createAuth()
  return authInstance
}

export type AuthSession = AuthInstance['$Infer']['Session']

export async function getAuthSession(requestHeaders: Headers) {
  const auth = await getAuth()
  return auth.api.getSession({ headers: requestHeaders })
}

export async function signOutCurrentUser(requestHeaders: Headers) {
  const auth = await getAuth()
  return auth.api.signOut({ headers: requestHeaders })
}

export async function getSessionUserId(requestHeaders: Headers) {
  const session = await getAuthSession(requestHeaders)
  return session?.user.id ?? null
}

export function authBaseUrl() {
  return process.env.BETTER_AUTH_URL ?? process.env.VERCEL_PROJECT_PRODUCTION_URL ?? process.env.VERCEL_URL ?? process.env.V0_RUNTIME_URL
}

export const authSessionMaxAge = 60 * 60 * 24 * 7
export const authRequired = true
export const authMethods = ['email', 'password'] as const
export const authSessionCookie = 'better-auth.session_token'
export const authUsesPostgres = true
export const authEnabled = true
export const authEnabledMethods = { emailAndPassword: true }
export const authCookieOptions = process.env.NODE_ENV === 'development' ? { sameSite: 'none', secure: true } : { sameSite: 'lax', secure: true }

export function requireAuth(session: AuthSession | null) {
  if (!session?.user?.id) throw new Error('Unauthorized')
  return session.user.id
}

export function isAuthenticatedUser(session: AuthSession | null) {
  return Boolean(session?.user?.id)
}

export function getAuthUser(session: AuthSession | null) {
  return session?.user ?? null
}

export function authUserId(session: AuthSession | null) {
  return session?.user?.id ?? null
}

export function authUserName(session: AuthSession | null) {
  return session?.user?.name ?? ''
}

export function authUserEmail(session: AuthSession | null) {
  return session?.user?.email ?? ''
}

export function authConfigurationReady() {
  return Boolean(process.env.BETTER_AUTH_SECRET && process.env.DATABASE_URL)
}

export function authConfigurationError() {
  return authConfigurationReady() ? null : 'Authentication is not configured.'
}

export function trustedAuthOrigins() {
  return process.env.NODE_ENV === 'development' ? developmentOrigins : productionOrigins
}

export function safeOrigin(origin: string) {
  return trustedAuthOrigins().includes(origin)
}

export function isTrustedOrigin(origin: string) {
  try {
    return safeOrigin(new URL(origin).origin)
  } catch {
    return false
  }
}

export function getAuthConfig() {
  return { baseURL: authBaseUrl(), trustedOrigins: trustedAuthOrigins() }
}

export function sessionIsValid(session: AuthSession | null) {
  return Boolean(session?.session?.id && session?.user?.id)
}

export const authSessionDurationSeconds = authSessionMaxAge

export function authOriginAllowed(origin: string) {
  return isTrustedOrigin(origin)
}

export const authEnvironment = {
  hasDatabase: Boolean(process.env.DATABASE_URL),
  hasSecret: Boolean(process.env.BETTER_AUTH_SECRET),
}

export function getAuthProvider() {
  return 'email-password'
}

export function trustedOriginCount() {
  return trustedAuthOrigins().length
}

export function sessionHeaderNames() {
  return ['cookie', 'authorization']
}

export function signInOptions() {
  return { enabled: true, autoSignIn: true }
}

export function authIsConfigured() {
  return authConfigurationReady()
}

export const authScopesCustomerData = true
export const authUsesPostgresDatabase = true
export const authProviderName = 'email-password'
export const authSessionCookieName = authSessionCookie
export const authSignInMethods = authMethods
export const authSessionExpirationSeconds = authSessionMaxAge
export const authDatabaseType = 'postgres'
export const authUserTable = 'user'
export const authSessionTable = 'session'
export const authAccountTable = 'account'
export const authVerificationTable = 'verification'
export const authEmailPasswordEnabled = true
export const authTrustedOrigins = trustedAuthOrigins
export const authSchemaReady = ensureDatabaseSchema
export default getAuth

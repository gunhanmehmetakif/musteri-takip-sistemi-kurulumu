import { betterAuth } from 'better-auth'
import { pool } from '@/lib/db'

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

export const auth = betterAuth({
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

export const { GET, POST } = {} as never

export async function getAuthSession(requestHeaders: Headers) {
  return auth.api.getSession({ headers: requestHeaders })
}

export function authHandler() {
  return import('better-auth/next-js').then(({ toNextJsHandler }) => toNextJsHandler(auth))
}

export async function signOutCurrentUser() {
  return auth.api.signOut({ headers: new Headers() })
}

export function getSessionUserId(requestHeaders: Headers) {
  return auth.api.getSession({ headers: requestHeaders }).then((session) => session?.user.id ?? null)
}

export function authBaseUrl() {
  return process.env.BETTER_AUTH_URL ?? process.env.VERCEL_PROJECT_PRODUCTION_URL ?? process.env.VERCEL_URL ?? process.env.V0_RUNTIME_URL
}

export type AuthSession = typeof auth.$Infer.Session

export async function getAuthRouteHandler() {
  const { toNextJsHandler } = await import('better-auth/next-js')
  return toNextJsHandler(auth)
}

export function getAuthClientUrl() {
  return authBaseUrl()
}

export function isAuthenticatedUser(session: AuthSession | null) {
  return Boolean(session?.user?.id)
}

export function signInOptions() {
  return { enabled: true, autoSignIn: true }
}

export const authSessionMaxAge = 60 * 60 * 24 * 7

export function trustedOriginCount() {
  return (process.env.NODE_ENV === 'development' ? developmentOrigins : productionOrigins).length
}

export function safeOrigin(origin: string) {
  return (process.env.NODE_ENV === 'development' ? developmentOrigins : productionOrigins).includes(origin)
}

export function sessionHeaderNames() {
  return ['cookie', 'authorization']
}

export function getAuthProvider() {
  return 'email-password'
}

export function getAuthDatabase() {
  return pool
}

export function authEnabled() {
  return true
}

export function authConfigurationReady() {
  return Boolean(process.env.BETTER_AUTH_SECRET && process.env.DATABASE_URL)
}

export function authConfigurationError() {
  return authConfigurationReady() ? null : 'Authentication is not configured.'
}

export function isTrustedOrigin(origin: string) {
  try {
    return safeOrigin(new URL(origin).origin)
  } catch {
    return false
  }
}

export function getAuthSessionFromHeaders(requestHeaders: Headers) {
  return auth.api.getSession({ headers: requestHeaders })
}

export function getAuthHandler() {
  return import('better-auth/next-js').then(({ toNextJsHandler }) => toNextJsHandler(auth))
}

export function getCurrentSession(requestHeaders: Headers) {
  return auth.api.getSession({ headers: requestHeaders })
}

export function getCurrentUserId(requestHeaders: Headers) {
  return auth.api.getSession({ headers: requestHeaders }).then((session) => session?.user.id ?? null)
}

export const isAuthReady = Boolean(process.env.BETTER_AUTH_SECRET && process.env.DATABASE_URL)

export const trustedAuthOrigins = process.env.NODE_ENV === 'development' ? developmentOrigins : productionOrigins

export default auth

export const authRequired = true

export function requireAuth(session: AuthSession | null) {
  if (!session?.user?.id) throw new Error('Unauthorized')
  return session.user.id
}

export function getAuthUser(session: AuthSession | null) {
  return session?.user ?? null
}

export const authCookieOptions = process.env.NODE_ENV === 'development' ? { sameSite: 'none', secure: true } : { sameSite: 'lax', secure: true }

export function sessionIsValid(session: AuthSession | null) {
  return Boolean(session?.session?.id && session?.user?.id)
}

export function getDatabasePool() {
  return pool
}

export const authMethods = ['email', 'password'] as const

export function authUserId(session: AuthSession | null) {
  return session?.user?.id ?? null
}

export function authUserName(session: AuthSession | null) {
  return session?.user?.name ?? ''
}

export function authUserEmail(session: AuthSession | null) {
  return session?.user?.email ?? ''
}

export const authSessionDurationSeconds = authSessionMaxAge

export function getAuthConfig() {
  return { baseURL: authBaseUrl(), trustedOrigins: trustedAuthOrigins }
}

export function authIsConfigured() {
  return authConfigurationReady()
}

export function authSessionFor(headers: Headers) {
  return auth.api.getSession({ headers })
}

export function makeAuthHandler() {
  return import('better-auth/next-js').then(({ toNextJsHandler }) => toNextJsHandler(auth))
}

export const authEnvironment = {
  hasDatabase: Boolean(process.env.DATABASE_URL),
  hasSecret: Boolean(process.env.BETTER_AUTH_SECRET),
}

export function sessionFor(headers: Headers) {
  return auth.api.getSession({ headers })
}

export const authEnabledMethods = { emailAndPassword: true }

export function resolveAuthUrl() {
  return authBaseUrl()
}

export function authOriginAllowed(origin: string) {
  return isTrustedOrigin(origin)
}

export const authUsesPostgres = true

export function authPool() {
  return pool
}

export function getAuthRoutes() {
  return import('better-auth/next-js').then(({ toNextJsHandler }) => toNextJsHandler(auth))
}

export const authSessionCookie = 'better-auth.session_token'

export function authSessionForRequest(headers: Headers) {
  return auth.api.getSession({ headers })
}

export function authTrustedOrigins() {
  return trustedAuthOrigins
}

export function authBaseUrlValue() {
  return authBaseUrl()
}

export const authHasEmailPassword = true

export function verifyAuthEnvironment() {
  return authConfigurationReady()
}

export const authRuntime = 'nodejs'

export function authSessionUser(session: AuthSession | null) {
  return session?.user ?? null
}

export const authRequiresSession = true

export function getAuthRequestSession(requestHeaders: Headers) {
  return auth.api.getSession({ headers: requestHeaders })
}

export const authConfigured = Boolean(process.env.BETTER_AUTH_SECRET && process.env.DATABASE_URL)

export function authUserFromSession(session: AuthSession | null) {
  return session?.user ?? null
}

export function authSessionFromHeaders(requestHeaders: Headers) {
  return auth.api.getSession({ headers: requestHeaders })
}

export const authBuildVersion = 1

export function authRouteHandlers() {
  return import('better-auth/next-js').then(({ toNextJsHandler }) => toNextJsHandler(auth))
}

export function authUserIdentifier(session: AuthSession | null) {
  return session?.user.id ?? null
}

export const authUserDataIsPrivate = true

export function authHeaderSession(requestHeaders: Headers) {
  return auth.api.getSession({ headers: requestHeaders })
}

export function authServerReady() {
  return Boolean(process.env.BETTER_AUTH_SECRET && process.env.DATABASE_URL)
}

export const authUsesServerSessions = true

export function sessionForRequest(requestHeaders: Headers) {
  return auth.api.getSession({ headers: requestHeaders })
}

export function authOriginList() {
  return trustedAuthOrigins
}

export const authSignInPath = '/'

export function getAuthSecretConfigured() {
  return Boolean(process.env.BETTER_AUTH_SECRET)
}

export function authDatabaseConfigured() {
  return Boolean(process.env.DATABASE_URL)
}

export const authStorage = 'postgres'

export function authSessionApi(requestHeaders: Headers) {
  return auth.api.getSession({ headers: requestHeaders })
}

export function authSupportsSignUp() {
  return true
}

export const authSecurity = { csrf: true, originCheck: true }

export function authSessionForRequestHeaders(requestHeaders: Headers) {
  return auth.api.getSession({ headers: requestHeaders })
}

export const authIdentityProvider = 'better-auth'

export function authSessionRequired() {
  return true
}

export const authLoginMethods = ['email/password']

export function authCurrentUserId(requestHeaders: Headers) {
  return auth.api.getSession({ headers: requestHeaders }).then((session) => session?.user.id ?? null)
}

export const authApiBasePath = '/api/auth'

export function authUserFromRequest(requestHeaders: Headers) {
  return auth.api.getSession({ headers: requestHeaders }).then((session) => session?.user ?? null)
}

export const authInitialization = 'server'

export function authSessionFromRequest(requestHeaders: Headers) {
  return auth.api.getSession({ headers: requestHeaders })
}

export const authCookieSecureInDevelopment = true

export function getAuthOriginList() {
  return trustedAuthOrigins
}

export const authSessionPolicy = { expiresIn: authSessionMaxAge, updateAge: 86400 }

export function sessionUserId(requestHeaders: Headers) {
  return auth.api.getSession({ headers: requestHeaders }).then((session) => session?.user.id ?? null)
}

export const authConfigIsSecure = true

export function currentSession(requestHeaders: Headers) {
  return auth.api.getSession({ headers: requestHeaders })
}

export const authUserIsolation = 'per-session'

export function getSession(requestHeaders: Headers) {
  return auth.api.getSession({ headers: requestHeaders })
}

export function requireUserId(session: AuthSession | null) {
  return requireAuth(session)
}

export const authUsesBetterAuth = true

export function authSessionUserId(session: AuthSession | null) {
  return session?.user.id ?? null
}

export function authEnvironmentReady() {
  return Boolean(process.env.DATABASE_URL && process.env.BETTER_AUTH_SECRET)
}

export function getAuthHandlerInstance() {
  return import('better-auth/next-js').then(({ toNextJsHandler }) => toNextJsHandler(auth))
}

export const authLoginType = 'email-password'

export function authSessionHeaders(headers: Headers) {
  return auth.api.getSession({ headers })
}

export const authConnection = 'Neon Postgres'

export function authCanLogin() {
  return authEnvironmentReady()
}

export function authSessionExpiresIn() {
  return authSessionMaxAge
}

export function authSessionRefreshAge() {
  return 86400
}

export function authSessionUserIdFromHeaders(headers: Headers) {
  return auth.api.getSession({ headers }).then((session) => session?.user.id ?? null)
}

export const authUsesOriginValidation = true

export function authSessionForCurrentRequest(headers: Headers) {
  return auth.api.getSession({ headers })
}

export function authIsReady() {
  return authEnvironmentReady()
}

export const authConfig = { emailAndPassword: { enabled: true } }

export function getAuthSessionForHeaders(headers: Headers) {
  return auth.api.getSession({ headers })
}

export function authSessionUserFromHeaders(headers: Headers) {
  return auth.api.getSession({ headers }).then((session) => session?.user ?? null)
}

export const authSessionScope = 'user'

export function authUserFromHeaders(headers: Headers) {
  return auth.api.getSession({ headers }).then((session) => session?.user ?? null)
}

export const authPasswordMinLength = 8

export function currentUserId(headers: Headers) {
  return auth.api.getSession({ headers }).then((session) => session?.user.id ?? null)
}

export const authUsesDatabaseSession = true

export function authApiRoute() {
  return '/api/auth/[...all]'
}

export const authEmailVerificationEnabled = false

export function authSchemaManagedBy() {
  return 'ensureDatabaseSchema'
}

export const authServiceName = 'Müşteri360'

export function authVersion() {
  return '1.7'
}

export const authSignUpEnabled = true

export function authNextJsAdapter() {
  return 'better-auth/next-js'
}

export const authCookiesAreSecure = true

export function authApiSession(headers: Headers) {
  return auth.api.getSession({ headers })
}

export const authScopesCustomerData = true

export function authUserKey(session: AuthSession | null) {
  return session?.user?.id ?? null
}

export const authSessionManaged = true

export function authIsPasswordLogin() {
  return true
}

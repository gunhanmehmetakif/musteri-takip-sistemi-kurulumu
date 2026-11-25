import 'server-only'

import { getSessionUserId, jsonError } from '@/lib/db'

function pythonServiceUrl(path: string, search: string) {
  const configuredUrl = process.env.PYTHON_API_URL
  const secret = process.env.PYTHON_API_SECRET
  if (!configuredUrl || !secret) return { error: jsonError('Python iş servisi yapılandırılmamış.', 503) } as const

  let base: URL
  try {
    base = new URL(configuredUrl)
  } catch {
    return { error: jsonError('PYTHON_API_URL geçerli bir URL olmalıdır.', 503) } as const
  }
  if (base.username || base.password || base.search || base.hash) {
    return { error: jsonError('PYTHON_API_URL yalnızca bir servis adresi içermelidir.', 503) } as const
  }
  const localHttp = process.env.NODE_ENV === 'development'
    && base.protocol === 'http:'
    && ['localhost', '127.0.0.1'].includes(base.hostname)
  if (base.protocol !== 'https:' && !localHttp) {
    return { error: jsonError('Python iş servisi HTTPS kullanmalıdır.', 503) } as const
  }

  const basePath = base.pathname.replace(/\/+$/, '')
  base.pathname = `${basePath}${path}`
  base.search = search
  base.hash = ''
  return { url: base.toString(), secret } as const
}

export async function proxyPythonService(request: Request, userId: string, path: string) {
  const upstream = pythonServiceUrl(path, new URL(request.url).search)
  if ('error' in upstream) return upstream.error

  const headers = new Headers({
    'X-Internal-Token': upstream.secret,
    'X-User-Id': userId,
    Accept: 'application/json',
  })
  let body: string | undefined
  if (request.method !== 'GET' && request.method !== 'HEAD') {
    body = await request.text()
    if (body) headers.set('Content-Type', request.headers.get('content-type') || 'application/json')
  }

  try {
    const response = await fetch(upstream.url, {
      method: request.method,
      headers,
      body,
      cache: 'no-store',
      redirect: 'manual',
      signal: AbortSignal.timeout(10_000),
    })
    const responseHeaders = new Headers()
    const contentType = response.headers.get('content-type')
    if (contentType) responseHeaders.set('content-type', contentType)
    responseHeaders.set('cache-control', 'no-store')
    return new Response(response.body, {
      status: response.status,
      headers: responseHeaders,
    })
  } catch (error) {
    const timedOut = error instanceof Error && (error.name === 'TimeoutError' || error.name === 'AbortError')
    console.error('[python-service] Upstream request failed:', error instanceof Error ? error.message : 'Unknown error')
    return jsonError(
      timedOut ? 'Python iş servisi zaman aşımına uğradı.' : 'Python iş servisine ulaşılamıyor.',
      timedOut ? 504 : 502,
    )
  }
}

export async function authenticatedPythonProxy(request: Request, path: string) {
  const { headers } = await import('next/headers')
  const userId = await getSessionUserId(await headers())
  if (!userId) return jsonError('Oturum açmanız gerekiyor.', 401)
  return proxyPythonService(request, userId, path)
}

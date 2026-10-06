import { toNextJsHandler } from 'better-auth/next-js'
import { getAuth } from '@/lib/auth'

export const runtime = 'nodejs'

async function getHandler() {
  const auth = await getAuth()
  return toNextJsHandler(auth)
}

export async function GET(request: Request) {
  const handler = await getHandler()
  return handler.GET(request)
}

export async function POST(request: Request) {
  const handler = await getHandler()
  return handler.POST(request)
}

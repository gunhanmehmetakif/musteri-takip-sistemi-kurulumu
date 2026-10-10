import { getToken } from '@vercel/connect'
import { headers } from 'next/headers'
import { ensureDatabaseSchema, getSessionUserId, jsonError, pool } from '@/lib/db'

export const runtime = 'nodejs'

const connector = 'netgsm/netgsm-sms'
const maxRecipients = 500

function normalizeTurkishMobile(phone: string) {
  let digits = phone.replace(/\D/g, '')
  if (digits.startsWith('0090')) digits = digits.slice(4)
  else if (digits.startsWith('90') && digits.length === 12) digits = digits.slice(2)
  if (digits.startsWith('0') && digits.length === 11) digits = digits.slice(1)
  return /^5\d{9}$/.test(digits) ? digits : null
}

function netgsmAuthorization(token: string) {
  const credential = token.trim()
  if (credential.startsWith('Basic ')) return credential
  if (credential.includes(':')) return `Basic ${Buffer.from(credential, 'utf8').toString('base64')}`

  const decoded = Buffer.from(credential, 'base64').toString('utf8')
  const isEncodedCredentials = decoded.includes(':') && Buffer.from(decoded, 'utf8').toString('base64').replace(/=+$/, '') === credential.replace(/=+$/, '')
  return isEncodedCredentials ? `Basic ${credential}` : null
}

export async function POST(request: Request) {
  await ensureDatabaseSchema()
  const userId = await getSessionUserId(await headers())
  if (!userId) return jsonError('Oturum açmanız gerekiyor.', 401)

  let input: unknown
  try {
    input = await request.json()
  } catch {
    return jsonError('Geçerli bir SMS isteği gönderin.', 400)
  }

  if (!input || typeof input !== 'object' || Array.isArray(input)) return jsonError('Geçersiz SMS isteği.', 400)
  const body = input as Record<string, unknown>
  const customerIds = Array.isArray(body.customerIds) ? [...new Set(body.customerIds)] : []
  const message = typeof body.message === 'string' ? body.message.trim() : ''
  const isSimulation = body.isSimulation === true || body.simulation === true
  const rawSender = typeof body.sender === 'string' ? body.sender.trim() : ''
  const sender = rawSender || (isSimulation ? 'MUSTERI360' : '')

  if (body.consentConfirmed !== true) return jsonError('SMS göndermeden önce alıcı izinlerini doğrulayın.', 400)
  if (customerIds.length === 0 || customerIds.length > maxRecipients || customerIds.some((id) => typeof id !== 'string' || !/^[0-9a-f]{8}-[0-9a-f]{4}-[1-8][0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/i.test(id))) {
    return jsonError(`1 ile ${maxRecipients} arasında geçerli müşteri seçin.`, 400)
  }
  if (!message || Array.from(message).length > 1000 || /[\u0000-\u0008\u000B\u000C\u000E-\u001F]/.test(message)) {
    return jsonError('Mesaj 1 ile 1000 karakter arasında olmalı ve geçerli karakterler içermelidir.', 400)
  }
  if (sender.length < 3 || sender.length > 11 || !/^[\p{L}\p{N} ]+$/u.test(sender)) {
    return jsonError('Netgsm hesabınızda onaylı, 3–11 karakterlik geçerli bir gönderici başlığı girin (veya test modunu seçin).', 400)
  }

  const result = await pool.query(
    `SELECT id, phone FROM customers WHERE user_id = $1 AND id = ANY($2::uuid[])`,
    [userId, customerIds],
  )
  if (result.rows.length !== customerIds.length) return jsonError('Seçilen müşteriler bulunamadı.', 404)

  const messages = result.rows.map((row: { id: string; phone: string | null }) => ({
    id: row.id,
    no: row.phone ? normalizeTurkishMobile(row.phone) : null,
  }))
  if (messages.some((recipient) => !recipient.no)) {
    return jsonError('Seçilen müşterilerden birinin telefonu geçersiz. Türkiye cep numaralarını 05xx xxx xx xx biçiminde kontrol edin.', 400)
  }

  if (isSimulation) {
    return Response.json({
      sent: messages.length,
      simulation: true,
      jobId: `TEST-${Math.floor(100000 + Math.random() * 900000)}`,
      sender,
      message: 'Test modunda SMS gönderimi simüle edildi.',
    })
  }

  try {
    const token = await getToken(connector, { subject: { type: 'app' } })
    const authorization = netgsmAuthorization(token)
    if (!authorization) {
      return jsonError('Netgsm Connect kimlik bilgisi hatalı veya eksik. Henüz Netgsm aboneliğiniz yoksa SMS ekranında "Test / Simülasyon Modu" seçeneğiyle sistemi test edebilirsiniz.', 502)
    }

    const response = await fetch('https://api.netgsm.com.tr/sms/rest/v2/send', {
      method: 'POST',
      headers: {
        Authorization: authorization,
        'Content-Type': 'application/json',
        Accept: 'application/json',
      },
      body: JSON.stringify({
        msgheader: sender,
        encoding: 'TR',
        messages: messages.map(({ no }) => ({ no, msg: message })),
      }),
      signal: AbortSignal.timeout(20_000),
    })
    const responseText = await response.text()
    let providerResult: { code?: string | number; jobid?: string | number; description?: string; message?: string }
    try {
      providerResult = JSON.parse(responseText)
    } catch {
      providerResult = {}
    }

    const providerCode = providerResult.code == null ? responseText.trim().match(/^\d{2}/)?.[0] : String(providerResult.code)
    if (!response.ok || providerCode !== '00') {
      const errorDescriptions: Record<string, string> = {
        '30': 'Netgsm kullanıcı kodu/parolası geçersiz veya API erişimi kapalı. Connect kimlik bilgisinin `kullanıcıKodu:parola` olduğundan emin olun.',
        '40': 'Gönderici başlığı Netgsm hesabında onaylı değil. Onaylı başlığı girin.',
        '70': 'Netgsm isteği reddetti. Telefon numarası ve SMS parametrelerini kontrol edin.',
      }
      const details = providerResult.description || providerResult.message
      const codeMessage = providerCode ? errorDescriptions[providerCode] : undefined
      return jsonError(codeMessage || (details ? `Netgsm SMS isteğini kabul etmedi: ${details}` : 'Netgsm SMS isteğini kabul etmedi. Hesap, gönderici başlığı ve bağlantı ayarlarını kontrol edin.'), 502)
    }

    return Response.json({ sent: messages.length, jobId: providerResult.jobid ?? null })
  } catch (error) {
    if (error instanceof Error && error.name === 'TimeoutError') {
      return jsonError('Netgsm yanıtı zaman aşımına uğradı. Çift gönderimi önlemek için isteği otomatik tekrarlamadık; Netgsm gönderim durumunu kontrol edin.', 504)
    }
    if (error instanceof Error && error.name === 'NoValidTokenError') {
      return jsonError('Netgsm için Vercel Connect geçerli bir kimlik bilgisi bulamadı. Connect bağlantısını ve Netgsm kullanıcı kodu/parolasını kontrol edin.', 502)
    }
    return jsonError('SMS servisine bağlanılamadı. Vercel Connect bağlantısını ve Netgsm API erişim ayarlarını kontrol edin.', 502)
  }
}

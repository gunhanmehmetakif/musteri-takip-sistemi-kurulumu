/**
 * Helper to normalize Turkish phone numbers and generate native SMS & WhatsApp URLs
 */

export function cleanTurkishPhone(phone: string | null | undefined): string {
  if (!phone) return ''
  // Strip all non-digits
  let digits = phone.replace(/\D/g, '')
  if (digits.startsWith('90')) {
    digits = digits.slice(2)
  }
  if (digits.startsWith('0')) {
    digits = digits.slice(1)
  }
  return digits
}

export function formatInternationalPhone(phone: string | null | undefined): string {
  const digits = cleanTurkishPhone(phone)
  if (!digits) return ''
  return `90${digits}`
}

export function createSmsUri(phone: string | null | undefined, message: string): string {
  const digits = cleanTurkishPhone(phone)
  if (!digits) return '#'
  const targetNumber = `0${digits}`
  // standard sms scheme: sms:05xxxxxxxxx?body=...
  return `sms:${targetNumber}?body=${encodeURIComponent(message)}`
}

export function createWhatsAppUri(phone: string | null | undefined, message: string): string {
  const intlNumber = formatInternationalPhone(phone)
  if (!intlNumber) return '#'
  return `https://wa.me/${intlNumber}?text=${encodeURIComponent(message)}`
}

import type { Metadata } from 'next'
import PasswordResetForm from '@/components/password-reset-form'

export const metadata: Metadata = {
  title: 'Şifre Sıfırlama | Müşteri360',
  description: 'Müşteri360 hesabınız için yeni bir şifre belirleyin.',
  robots: { index: false, follow: false },
}

type ResetPasswordPageProps = {
  searchParams: Promise<{ token?: string | string[] }>
}

export default async function ResetPasswordPage({ searchParams }: ResetPasswordPageProps) {
  const params = await searchParams
  const token = Array.isArray(params.token) ? params.token[0] : params.token

  return <PasswordResetForm token={token} invalid={!token} />
}

export const dynamic = 'force-dynamic'
export const revalidate = 0

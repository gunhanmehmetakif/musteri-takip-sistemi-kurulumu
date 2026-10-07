'use client'

import { useState } from 'react'
import { useRouter } from 'next/navigation'
import { ArrowUpRight, BriefcaseBusiness, Check, Users } from 'lucide-react'
import { authClient } from '@/lib/auth-client'

type PasswordResetFormProps = {
  token?: string
  invalid?: boolean
}

export function PasswordResetForm({ token, invalid = false }: PasswordResetFormProps) {
  const router = useRouter()
  const [password, setPassword] = useState('')
  const [confirmPassword, setConfirmPassword] = useState('')
  const [error, setError] = useState('')
  const [complete, setComplete] = useState(false)
  const [busy, setBusy] = useState(false)

  async function submit(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault()
    setError('')

    if (!token || invalid) {
      setError('Bu sıfırlama bağlantısı geçersiz veya süresi dolmuş. Giriş ekranından yeni bir bağlantı isteyin.')
      return
    }
    if (password !== confirmPassword) {
      setError('Girdiğiniz şifreler eşleşmiyor.')
      return
    }

    setBusy(true)
    try {
      const result = await authClient.resetPassword({ newPassword: password, token })
      if (result.error) {
        setError('Şifre güncellenemedi. Bağlantı geçersiz veya süresi dolmuş olabilir; yeni bir bağlantı isteyin.')
        setBusy(false)
        return
      }
      setComplete(true)
    } catch {
      setError('İşlem tamamlanamadı. Lütfen yeni bir sıfırlama bağlantısı isteyin.')
      setBusy(false)
    }
  }

  return <main className="auth-page"><section className="auth-card"><a className="brand auth-brand" href="/"><span className="brand-mark"><BriefcaseBusiness /></span><span>Müşteri<span className="brand-light">360</span></span></a><div className="auth-intro"><span className="eyebrow"><span className="eyebrow-line" /> HESAP GÜVENLİĞİ</span><h1>{complete ? 'Şifreniz güncellendi' : 'Yeni şifre belirleyin'}</h1><p>{complete ? 'Hesabınıza yeni şifrenizle giriş yapabilirsiniz.' : 'Güvenliğiniz için en az 8 karakter kullanın.'}</p></div>{complete ? <><div className="auth-notice" role="status">Şifreniz başarıyla değiştirildi.</div><button className="primary-button auth-submit" onClick={() => router.push('/')}>Giriş ekranına dön<ArrowUpRight /></button></> : <form onSubmit={submit}>{!token || invalid ? <p className="auth-error" role="alert">Bu sıfırlama bağlantısı geçersiz veya süresi dolmuş. Yeni bağlantı için giriş ekranını kullanın.</p> : <><label>Yeni şifre<input type="password" required minLength={8} autoComplete="new-password" value={password} onChange={(event) => setPassword(event.target.value)} placeholder="En az 8 karakter" /></label><label>Yeni şifreyi tekrar girin<input type="password" required minLength={8} autoComplete="new-password" value={confirmPassword} onChange={(event) => setConfirmPassword(event.target.value)} placeholder="Şifrenizi tekrar girin" /></label>{error && <p className="auth-error" role="alert">{error}</p>}<button className="primary-button auth-submit" disabled={busy}>{busy ? 'Lütfen bekleyin…' : 'Şifremi güncelle'}<ArrowUpRight /></button></>}</form>}<p className="auth-switch"><a href="/">Giriş ekranına dön</a></p><div className="auth-security"><span><Check /></span> Müşteri verileriniz hesabınıza özel olarak saklanır.</div></section><div className="auth-aside"><div className="aside-orb orb-one"/><div className="aside-orb orb-two"/><span className="aside-mark"><Users /></span><p>İyi ilişkiler,<br /><strong>iyi işlerin başlangıcı.</strong></p><span className="aside-caption">Tüm müşteri ilişkileriniz, tek bir yerde.</span></div></main>
}

export default PasswordResetForm

const passwordResetFormExport = PasswordResetForm
void passwordResetFormExport

import type React from 'react'

void React

export type { PasswordResetFormProps }

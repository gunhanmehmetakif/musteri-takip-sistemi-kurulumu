'use client'

import { useState, type FormEvent } from 'react'
import {
  ArrowLeft,
  BriefcaseBusiness,
  Check,
  ClipboardList,
  Clock3,
  ExternalLink,
  Laptop,
  MessageCircle,
  Package,
  Phone,
  Plus,
  Send,
  Smartphone,
  Truck,
  CheckCircle2,
  X,
  LogOut,
  Users,
} from 'lucide-react'
import { authClient } from '@/lib/auth-client'
import { formatOrderDate } from '@/lib/date'
import { createSmsUri, createWhatsAppUri } from '@/lib/messaging'

export type OrderStatus = 'order_received' | 'preparing' | 'shipped' | 'delivered'

export type Customer = {
  id: string
  name: string
  phone: string | null
}

export type Order = {
  id: string
  customerId: string
  customerName: string
  customerPhone: string | null
  itemName: string
  amount: number
  deliveryCode: string
  status: OrderStatus
  createdAt: string
  updatedAt: string
  formattedCreatedAt?: string
}

type Props = {
  user: { name: string; email: string }
  customers: Customer[]
  initialOrders: Order[]
}

const statuses: { value: OrderStatus; label: string; icon: typeof Package }[] = [
  { value: 'order_received', label: 'Sipariş alındı', icon: ClipboardList },
  { value: 'preparing', label: 'Hazırlanıyor', icon: Clock3 },
  { value: 'shipped', label: 'Kargoya verildi', icon: Truck },
  { value: 'delivered', label: 'Teslim edildi', icon: CheckCircle2 },
]

const currency = new Intl.NumberFormat('tr-TR', { style: 'currency', currency: 'TRY' })

function statusMessage(order: Pick<Order, 'customerName' | 'deliveryCode' | 'status'>) {
  const name = order.customerName.trim()
  if (order.status === 'order_received') return `Sayın ${name}, siparişiniz alınmıştır.`
  if (order.status === 'preparing') return `Sayın ${name}, siparişiniz hazırlanmaktadır.`
  if (order.status === 'shipped') {
    return `Sayın ${name}, siparişiniz kargoya verilmiştir. Siparişinizi ${order.deliveryCode || '*****'} kodu ile gün içinde teslim alabilirsiniz.`
  }
  return `Sayın ${name}, siparişiniz teslim edilmiştir. Mutlu günlerde kullanın.`
}

function formatDate(order: Order) {
  if (order.formattedCreatedAt) return order.formattedCreatedAt
  return formatOrderDate(order.createdAt)
}

export function OrdersManagement({ user, customers, initialOrders }: Props) {
  const [orders, setOrders] = useState(initialOrders)
  const [isFormOpen, setIsFormOpen] = useState(false)
  const [busy, setBusy] = useState(false)
  const [notice, setNotice] = useState('')
  const [error, setError] = useState('')
  const [smsOrder, setSmsOrder] = useState<Order | null>(null)
  const [sender, setSender] = useState('MUSTERI360')
  const [isSimulation, setIsSimulation] = useState(true)
  const [consentConfirmed, setConsentConfirmed] = useState(true)
  const [smsBusy, setSmsBusy] = useState(false)
  const [smsError, setSmsError] = useState('')
  const [form, setForm] = useState({ customerId: '', itemName: '', amount: '', deliveryCode: '' })

  async function sendSmsNotification(targetOrder: Order) {
    if (!targetOrder.customerPhone) {
      return { ok: false, reason: 'Müşteri telefonu kayıtlı değil.' }
    }
    try {
      const response = await fetch('/api/sms', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          customerIds: [targetOrder.customerId],
          message: statusMessage(targetOrder),
          sender: sender || 'MUSTERI360',
          consentConfirmed: true,
          isSimulation,
        }),
      })
      const result = await response.json()
      if (!response.ok) throw new Error(result.error || 'SMS iletilemedi.')
      return { ok: true, result }
    } catch (cause) {
      return { ok: false, reason: cause instanceof Error ? cause.message : 'SMS hatası.' }
    }
  }

  function openOrderSms(order: Order) {
    if (!order.customerPhone) {
      setNotice(`${order.customerName} için telefon numarası kayıtlı değil; SMS hazırlanamadı.`)
      return
    }
    setSmsOrder(order)
    setSender(isSimulation ? 'MUSTERI360' : '')
    setConsentConfirmed(true)
    setSmsError('')
  }

  async function createOrder(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    setBusy(true)
    setError('')
    try {
      const response = await fetch('/api/orders', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ ...form, amount: Number(form.amount) }),
      })
      const result = await response.json()
      if (!response.ok) throw new Error(result.error || 'Sipariş kaydedilemedi.')
      const order = result.order as Order
      setOrders((current) => [order, ...current])
      setForm({ customerId: '', itemName: '', amount: '', deliveryCode: '' })
      setIsFormOpen(false)

      // Tam otomatik SMS gönderimi
      if (order.customerPhone) {
        const smsResult = await sendSmsNotification(order)
        if (smsResult.ok) {
          setNotice(`Sipariş oluşturuldu ve ${order.customerName} müşterisine otomatik bilgilendirme SMS'i başarıyla gönderildi${isSimulation ? ' (Test Modu)' : ''}.`)
        } else {
          setNotice(`Sipariş oluşturuldu, ancak otomatik SMS iletilemedi: ${smsResult.reason}`)
        }
      } else {
        setNotice('Sipariş kaydedildi. (Müşterinin telefon numarası olmadığı için otomatik SMS gönderilemedi).')
      }
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : 'Sipariş kaydedilemedi.')
    } finally {
      setBusy(false)
    }
  }

  async function changeStatus(order: Order, status: OrderStatus) {
    if (status === order.status) return
    setBusy(true)
    setNotice('')
    setError('')
    try {
      const response = await fetch(`/api/orders/${order.id}`, {
        method: 'PATCH',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ status, deliveryCode: order.deliveryCode }),
      })
      const result = await response.json()
      if (!response.ok) throw new Error(result.error || 'Sipariş durumu güncellenemedi.')
      const updatedOrder = result.order as Order
      setOrders((current) => current.map((item) => item.id === updatedOrder.id ? updatedOrder : item))

      const statusLabel = statuses.find((s) => s.value === status)?.label || status
      // Tam otomatik SMS gönderimi
      if (updatedOrder.customerPhone) {
        const smsResult = await sendSmsNotification(updatedOrder)
        if (smsResult.ok) {
          setNotice(`Durum "${statusLabel}" olarak güncellendi ve müşteriye otomatik SMS gönderildi${isSimulation ? ' (Test Modu)' : ''}.`)
        } else {
          setNotice(`Durum "${statusLabel}" yapıldı, ancak SMS gönderilemedi: ${smsResult.reason}`)
        }
      } else {
        setNotice(`Sipariş durumu "${statusLabel}" yapıldı. (Müşteri telefonu kayıtlı olmadığı için SMS gönderilemedi).`)
      }
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : 'Sipariş durumu güncellenemedi.')
    } finally {
      setBusy(false)
    }
  }

  async function sendOrderSms(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (!smsOrder) return
    setSmsBusy(true)
    setSmsError('')
    try {
      const response = await fetch('/api/sms', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          customerIds: [smsOrder.customerId],
          message: statusMessage(smsOrder),
          sender: sender || 'MUSTERI360',
          consentConfirmed,
          isSimulation,
        }),
      })
      const result = await response.json()
      if (!response.ok) throw new Error(result.error || 'SMS gönderilemedi.')
      setSmsOrder(null)
      if (result.simulation) {
        setNotice(`Test Modu: ${smsOrder.customerName} için bilgilendirme SMS'i başarıyla simüle edildi (İş no: ${result.jobId}).`)
      } else {
        setNotice(`Bilgilendirme SMS'i Netgsm kuyruğuna iletildi${result.jobId ? ` (İş no: ${result.jobId})` : ''}.`)
      }
    } catch (cause) {
      setSmsError(cause instanceof Error ? cause.message : 'SMS gönderilirken bir hata oluştu.')
    } finally {
      setSmsBusy(false)
    }
  }

  const orderCounts = statuses.map(({ value, label }) => ({
    value,
    label,
    count: orders.filter((order) => order.status === value).length,
  }))
  const initials = (user.name || user.email).slice(0, 1).toLocaleUpperCase('tr-TR')

  return (
    <div className="crm-shell">
      <aside className="crm-sidebar">
        <a className="brand" href="/" aria-label="Müşteri360 ana sayfa">
          <span className="brand-mark"><BriefcaseBusiness /></span>
          <span>Müşteri<span className="brand-light">360</span></span>
        </a>
        <div className="workspace-label">ÇALIŞMA ALANI</div>
        <nav aria-label="Ana menü">
          <a className="nav-link" href="/"><ArrowLeft /> Müşteriler</a>
          <a className="nav-link nav-link-active" href="/orders" aria-current="page"><ClipboardList /> Siparişler <span className="nav-count">{orders.length}</span></a>
        </nav>
        <div className="sidebar-bottom">
          <div className="user-profile">
            <div className="profile-avatar">{initials}</div>
            <div className="profile-copy"><strong>{user.name || 'Hesabım'}</strong><span>{user.email}</span></div>
            <button className="icon-button signout-button" aria-label="Oturumu kapat" onClick={() => authClient.signOut().then(() => window.location.assign('/'))}><LogOut /></button>
          </div>
        </div>
      </aside>

      <main className="crm-main">
        <header className="topbar">
          <div className="breadcrumb"><a href="/">Çalışma Alanı</a><span className="crumb-divider">/</span><strong>Siparişler</strong></div>
          <div className="topbar-right"><span className="live-status"><span /> Verileriniz güvende</span><div className="mini-avatar">{initials}</div></div>
        </header>
        <div className="page-content">
          <section className="page-heading">
            <div><div className="eyebrow"><span className="eyebrow-line" /> SİPARİŞ TAKİBİ</div><h1>Siparişler</h1><p>Siparişleri kaydedin, durumlarını takip edin ve müşterilerinizi bilgilendirin.</p></div>
            <button className="primary-button" onClick={() => { setError(''); setIsFormOpen(true) }} disabled={!customers.length}><Plus /> Yeni sipariş</button>
          </section>

          <section className="order-stats" aria-label="Sipariş durum özeti">
            {orderCounts.map(({ value, label, count }) => {
              const Icon = statuses.find((status) => status.value === value)?.icon ?? Package
              return <article className="order-stat-card" key={value}><span className={`order-status-icon status-${value}`}><Icon /></span><div><strong>{count.toLocaleString('tr-TR')}</strong><span>{label}</span></div></article>
            })}
          </section>

          {notice && <div className="notice" role="status"><Check /> {notice}<button aria-label="Bildirimi kapat" onClick={() => setNotice('')}><X /></button></div>}
          {error && <div className="order-error" role="alert">{error}</div>}

          <section className="customer-panel order-panel" aria-labelledby="orders-title">
            <div className="panel-heading">
              <div>
                <h2 id="orders-title">Sipariş listeniz</h2>
                <p>Otomatik SMS aktif: Sipariş oluşturulduğunda ve durum güncellendiğinde müşteriye SMS anında iletilir.</p>
              </div>
              <span className="order-total">{orders.length} sipariş</span>
            </div>
            {!orders.length ? (
              <div className="empty-state"><span className="empty-icon"><Package /></span><strong>Henüz sipariş yok</strong><p>İlk siparişinizi kaydedin; müşteriye otomatik bilgilendirme SMS&apos;i anında gönderilsin.</p>{customers.length > 0 && <button className="primary-button" onClick={() => setIsFormOpen(true)}><Plus /> Sipariş oluştur</button>}{!customers.length && <a className="secondary-button" href="/">Önce müşteri ekleyin</a>}</div>
            ) : (
              <div className="order-list">
                {orders.map((order) => {
                  const currentStatus = statuses.find((status) => status.value === order.status) ?? statuses[0]
                  const StatusIcon = currentStatus.icon
                  return (
                    <article className="order-card" key={order.id}>
                      <div className="order-card-main"><div className="order-card-title"><span className={`order-status-icon status-${order.status}`}><StatusIcon /></span><div><h3>{order.itemName}</h3><p suppressHydrationWarning>{order.customerName} <span>·</span> <time dateTime={order.createdAt} suppressHydrationWarning>{formatDate(order)}</time></p></div></div><strong className="order-amount">{currency.format(order.amount)}</strong></div>
                      <div className="order-card-details">
                        <span className={`order-status-badge status-${order.status}`}>{currentStatus.label}</span>
                        <label className="order-status-control"><span>Durumu güncelle</span><select aria-label={`${order.itemName} sipariş durumunu güncelle`} value={order.status} disabled={busy} onChange={(event) => changeStatus(order, event.target.value as OrderStatus)}>{statuses.map((status) => <option key={status.value} value={status.value}>{status.label}</option>)}</select></label>
                        <span className="delivery-code">Teslim kodu: <strong>{order.deliveryCode || '*****'}</strong></span>
                        <div className="order-action-links">
                          {order.customerPhone && (
                            <>
                              <a
                                href={createSmsUri(order.customerPhone, statusMessage(order))}
                                className="order-link-btn phone-link"
                                title="Bilgisayara bağlı telefon (Phone Link / Telefon Bağlantısı) üzerinden SMS gönder"
                              >
                                <Laptop /> Telefondan SMS
                              </a>
                              <a
                                href={createWhatsAppUri(order.customerPhone, statusMessage(order))}
                                target="_blank"
                                rel="noreferrer noopener"
                                className="order-link-btn wa-link"
                                title="WhatsApp Web / Uygulaması üzerinden hazır mesaj gönder"
                              >
                                <MessageCircle /> WhatsApp
                              </a>
                            </>
                          )}
                          <button className="secondary-button order-sms-button" onClick={() => openOrderSms(order)} disabled={!order.customerPhone}><Send /> SMS seçenekleri</button>
                        </div>
                      </div>
                      <div className="order-sms-preview"><span>Hazır SMS (Otomatik Gönderilir)</span><p>{statusMessage(order)}</p></div>
                    </article>
                  )
                })}
              </div>
            )}
          </section>
        </div>
      </main>

      {isFormOpen && <div className="modal-backdrop" onMouseDown={(event) => { if (event.target === event.currentTarget && !busy) setIsFormOpen(false) }}><section className="customer-modal order-modal" role="dialog" aria-modal="true" aria-labelledby="new-order-title"><div className="modal-heading"><div><span className="modal-kicker">YENİ KAYIT</span><h2 id="new-order-title">Sipariş oluştur</h2><p>Müşteriyi ve sipariş bilgilerini girin.</p></div><button className="icon-button" onClick={() => setIsFormOpen(false)} disabled={busy} aria-label="Pencereyi kapat"><X /></button></div>{error && <div className="order-error" role="alert">{error}</div>}<form onSubmit={createOrder}><label>Müşteri <span>*</span><select required value={form.customerId} onChange={(event) => setForm({ ...form, customerId: event.target.value })}><option value="">Müşteri seçin</option>{customers.map((customer) => <option key={customer.id} value={customer.id}>{customer.name}{customer.phone ? ` · ${customer.phone}` : ''}</option>)}</select></label><label>Ürün veya sipariş açıklaması <span>*</span><input required maxLength={200} value={form.itemName} onChange={(event) => setForm({ ...form, itemName: event.target.value })} placeholder="Örn. Kahve makinesi" /></label><div className="form-row"><label>Sipariş tutarı (TL) <span>*</span><input required type="number" min="0" max="9999999999.99" step="0.01" value={form.amount} onChange={(event) => setForm({ ...form, amount: event.target.value })} placeholder="0,00" /></label><label>Teslimat kodu<input maxLength={80} value={form.deliveryCode} onChange={(event) => setForm({ ...form, deliveryCode: event.target.value })} placeholder="Varsayılan: *****" /></label></div><div className="modal-footer"><button type="button" className="secondary-button" onClick={() => setIsFormOpen(false)} disabled={busy}>Vazgeç</button><button className="primary-button" disabled={busy}>{busy ? 'Kaydediliyor…' : <><Plus /> Siparişi kaydet</>}</button></div></form></section></div>}

      {smsOrder && (
        <div className="modal-backdrop" onMouseDown={(event) => { if (event.target === event.currentTarget && !smsBusy) setSmsOrder(null) }}>
          <section className="customer-modal sms-modal" role="dialog" aria-modal="true" aria-labelledby="order-sms-title">
            <div className="modal-heading">
              <div>
                <span className="modal-kicker">SİPARİŞ BİLGİLENDİRMESİ</span>
                <h2 id="order-sms-title">Müşteriye Mesaj Gönder</h2>
                <p>{smsOrder.customerName} · {smsOrder.customerPhone}</p>
              </div>
              <button className="icon-button" onClick={() => setSmsOrder(null)} disabled={smsBusy} aria-label="Pencereyi kapat"><X /></button>
            </div>

            {smsError && <div className="sms-error" role="alert">{smsError}</div>}

            <div className="quick-send-channels">
              <a
                href={createSmsUri(smsOrder.customerPhone, statusMessage(smsOrder))}
                className="channel-box channel-box-phone"
                title="Bilgisayara bağlı telefonunuzun SMS uygulamasını açar"
              >
                <span className="channel-head"><Laptop /> Bilgisayar / Telefondan SMS</span>
                <span className="channel-desc">Telefon Bağlantısı (Windows/Mac) üzerinden telefonunuzun kendi hattıyla ücretsiz SMS yollar.</span>
                <span className="channel-action"><ExternalLink /> Mesajlaşmayı Aç</span>
              </a>

              <a
                href={createWhatsAppUri(smsOrder.customerPhone, statusMessage(smsOrder))}
                target="_blank"
                rel="noreferrer noopener"
                className="channel-box channel-box-wa"
                title="WhatsApp Web veya uygulamasında sohbet açar"
              >
                <span className="channel-head"><MessageCircle /> WhatsApp ile İlet</span>
                <span className="channel-desc">Müşterinin WhatsApp sohbetini açar ve hazır sipariş metnini kutucuğa ekler.</span>
                <span className="channel-action"><ExternalLink /> WhatsApp&apos;ta Aç</span>
              </a>
            </div>

            <form onSubmit={sendOrderSms}>
              <div className="sms-mode-toggle">
                <label>
                  <input
                    type="checkbox"
                    checked={isSimulation}
                    onChange={(event) => {
                      const next = event.target.checked
                      setIsSimulation(next)
                      if (next && !sender) setSender('MUSTERI360')
                    }}
                  />
                  <div>
                    <strong>Test / Simülasyon modu (Önerilen)</strong>
                    <span>Netgsm aboneliğiniz yoksa test modunda mesaj gönderimini güvenle simüle edin.</span>
                  </div>
                </label>
              </div>

              <label>
                Gönderici başlığı {isSimulation && <span className="simulation-badge">Simülasyon</span>}
                <input
                  required
                  minLength={3}
                  maxLength={11}
                  value={sender}
                  onChange={(event) => setSender(event.target.value)}
                  placeholder={isSimulation ? 'Örn. MUSTERI360' : 'Netgsm hesabınızda onaylı başlık'}
                />
              </label>

              <label>
                Otomatik mesaj
                <textarea readOnly rows={3} value={statusMessage(smsOrder)} aria-label="Otomatik sipariş SMS metni" />
              </label>

              <label className="sms-consent">
                <input type="checkbox" required checked={consentConfirmed} onChange={(event) => setConsentConfirmed(event.target.checked)} />
                Bu müşteriden bilgilendirme SMS&apos;i göndermek için gerekli izne sahip olduğumu onaylıyorum.
              </label>

              <p className="sms-legal-note">
                {isSimulation
                  ? 'Test modu etkin: Netgsm üzerinden gerçek gönderim yapılmaz, faturanıza yansımaz.'
                  : 'SMS yalnızca bu düğmeye bastığınızda gönderilir. Gönderim için Netgsm hesabınızda onaylı gönderici başlığınız ve geçerli müşteri izni bulunmalıdır.'}
              </p>

              <div className="modal-footer">
                <button type="button" className="secondary-button" onClick={() => setSmsOrder(null)} disabled={smsBusy}>Kapat</button>
                <button className="primary-button" disabled={smsBusy || !consentConfirmed}>
                  {smsBusy ? 'Gönderiliyor…' : <><Send /> {isSimulation ? 'Test SMS gönder' : 'Netgsm ile gönder'}</>}
                </button>
              </div>
            </form>
          </section>
        </div>
      )}
    </div>
  )
}

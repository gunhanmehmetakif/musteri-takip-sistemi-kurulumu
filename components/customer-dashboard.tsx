'use client'

import { useMemo, useRef, useState } from 'react'
import Papa from 'papaparse'
import {
  ArrowDownWideNarrow,
  ArrowLeftRight,
  ArrowUpDown,
  ArrowUpRight,
  AtSign,
  BriefcaseBusiness,
  Check,
  ChevronDown,
  ClipboardList,
  CircleDollarSign,
  CloudUpload,
  Download,
  History,
  LayoutDashboard,
  LogOut,
  Mail,
  MoreHorizontal,
  Pencil,
  Phone,
  Plus,
  RotateCcw,
  Search,
  Send,
  ShoppingBag,
  SlidersHorizontal,
  Sparkles,
  Trash2,
  Users,
  X,
  ExternalLink,
  Laptop,
  MessageCircle,
} from 'lucide-react'
import { authClient } from '@/lib/auth-client'
import { formatCustomerDate, formatTransactionDate } from '@/lib/date'
import { createSmsUri, createWhatsAppUri } from '@/lib/messaging'

export type Customer = {
  id: string
  name: string
  email: string | null
  phone: string | null
  company: string | null
  totalPurchase: number
  createdAt: string
}

export type CustomerTransaction = {
  id: string
  customerId: string
  type: 'purchase' | 'return' | 'exchange'
  itemName: string
  amount: number
  note: string | null
  createdAt: string
}

type CustomerInput = Omit<Customer, 'id' | 'createdAt'>
type Props = { user: { name: string; email: string }; initialCustomers: Customer[] }

const currency = new Intl.NumberFormat('tr-TR', { maximumFractionDigits: 0 })

export function CustomerDashboard({ user, initialCustomers }: Props) {
  const [customers, setCustomers] = useState(initialCustomers)
  const [search, setSearch] = useState('')
  const [sortBy, setSortBy] = useState<'purchase' | 'name' | 'recent'>('purchase')
  const [filter, setFilter] = useState<'all' | 'vip' | 'recent'>('all')
  const [isFormOpen, setIsFormOpen] = useState(false)
  const [isSmsOpen, setIsSmsOpen] = useState(false)
  const [smsCustomerIds, setSmsCustomerIds] = useState<string[]>([])
  const [smsMessage, setSmsMessage] = useState('')
  const [smsSender, setSmsSender] = useState('')
  const [smsBusy, setSmsBusy] = useState(false)
  const [smsConsentConfirmed, setSmsConsentConfirmed] = useState(true)
  const [smsSimulation, setSmsSimulation] = useState(true)
  const [smsError, setSmsError] = useState('')
  const [notice, setNotice] = useState('')
  const [busy, setBusy] = useState(false)
  const [form, setForm] = useState<CustomerInput>({ name: '', email: '', phone: '', company: '', totalPurchase: 0 })

  // Müşteri Düzenleme Durumu
  const [editingCustomer, setEditingCustomer] = useState<Customer | null>(null)
  const [editForm, setEditForm] = useState<CustomerInput>({ name: '', email: '', phone: '', company: '', totalPurchase: 0 })
  const [editError, setEditError] = useState('')

  // Alışveriş / İade / Değişim Durumu
  const [txCustomer, setTxCustomer] = useState<Customer | null>(null)
  const [txType, setTxType] = useState<'purchase' | 'return' | 'exchange'>('purchase')
  const [txForm, setTxForm] = useState({ itemName: '', amount: '', note: '' })
  const [txHistory, setTxHistory] = useState<CustomerTransaction[]>([])
  const [txLoadingHistory, setTxLoadingHistory] = useState(false)
  const [txError, setTxError] = useState('')

  const smsRecipients = customers.filter((customer) => customer.phone?.trim())
  const selectedSmsCount = smsCustomerIds.length
  const smsCharacterCount = Array.from(smsMessage).length

  function openSmsComposer(customerId?: string) {
    setSmsCustomerIds(customerId ? [customerId] : [])
    setSmsMessage('')
    setSmsSender(smsSimulation ? 'MUSTERI360' : '')
    setSmsConsentConfirmed(true)
    setSmsError('')
    setIsSmsOpen(true)
  }

  async function sendSms(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault()
    setSmsBusy(true)
    setSmsError('')
    try {
      const response = await fetch('/api/sms', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          customerIds: smsCustomerIds,
          message: smsMessage,
          sender: smsSender || 'MUSTERI360',
          consentConfirmed: smsConsentConfirmed,
          isSimulation: smsSimulation,
        }),
      })
      const result = await response.json()
      if (!response.ok) throw new Error(result.error || 'SMS gönderilemedi.')
      setIsSmsOpen(false)
      if (result.simulation) {
        setNotice(`Test Modu: ${result.sent} müşteriye SMS gönderimi başarıyla simüle edildi (İş no: ${result.jobId}).`)
      } else {
        setNotice(`${result.sent} müşteriye SMS gönderim isteği Netgsm kuyruğuna iletildi${result.jobId ? ` (İş no: ${result.jobId})` : ''}.`)
      }
    } catch (error) {
      setSmsError(error instanceof Error ? error.message : 'SMS gönderilirken bir hata oluştu.')
    } finally {
      setSmsBusy(false)
    }
  }
  const fileInput = useRef<HTMLInputElement>(null)

  const totalRevenue = customers.reduce((sum, customer) => sum + Number(customer.totalPurchase), 0)
  const vipCount = customers.filter((customer) => customer.totalPurchase >= 10000).length
  const filteredCustomers = useMemo(() => {
    const query = search.trim().toLocaleLowerCase('tr-TR')
    return customers
      .filter((customer) => {
        const matchesSearch = !query || [customer.name, customer.email, customer.phone, customer.company].some((value) => value?.toLocaleLowerCase('tr-TR').includes(query))
        const matchesFilter = filter === 'all' || (filter === 'vip' ? customer.totalPurchase >= 10000 : Date.now() - new Date(customer.createdAt).getTime() < 30 * 24 * 60 * 60 * 1000)
        return matchesSearch && matchesFilter
      })
      .sort((a, b) => sortBy === 'purchase' ? b.totalPurchase - a.totalPurchase : sortBy === 'name' ? a.name.localeCompare(b.name, 'tr') : new Date(b.createdAt).getTime() - new Date(a.createdAt).getTime())
  }, [customers, filter, search, sortBy])

  async function addCustomer(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault()
    setBusy(true)
    try {
      const response = await fetch('/api/customers', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(form) })
      const result = await response.json()
      if (!response.ok) throw new Error(result.error || 'Müşteri eklenemedi.')
      setCustomers((current) => [result.customer, ...current])
      setForm({ name: '', email: '', phone: '', company: '', totalPurchase: 0 })
      setIsFormOpen(false)
      setNotice('Müşteri listenize eklendi.')
    } catch (error) { setNotice(error instanceof Error ? error.message : 'Bir hata oluştu.') }
    finally { setBusy(false) }
  }

  async function deleteCustomer(customer: Customer) {
    if (!window.confirm(`${customer.name} müşterisini silmek istediğinize emin misiniz?`)) return
    const response = await fetch(`/api/customers/${customer.id}`, { method: 'DELETE' })
    if (response.ok) {
      setCustomers((current) => current.filter((item) => item.id !== customer.id))
      setNotice('Müşteri silindi.')
    } else setNotice('Müşteri silinemedi. Lütfen tekrar deneyin.')
  }

  function openEditCustomer(customer: Customer) {
    setEditingCustomer(customer)
    setEditForm({
      name: customer.name,
      email: customer.email || '',
      phone: customer.phone || '',
      company: customer.company || '',
      totalPurchase: customer.totalPurchase,
    })
    setEditError('')
  }

  async function handleUpdateCustomer(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (!editingCustomer) return
    setBusy(true)
    setEditError('')
    try {
      const response = await fetch(`/api/customers/${editingCustomer.id}`, {
        method: 'PATCH',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(editForm),
      })
      const result = await response.json()
      if (!response.ok) throw new Error(result.error || 'Müşteri güncellenemedi.')
      setCustomers((current) => current.map((item) => (item.id === editingCustomer.id ? result.customer : item)))
      setEditingCustomer(null)
      setNotice(`${result.customer.name} müşterisinin iletişim ve kayıt bilgileri başarıyla güncellendi.`)
    } catch (error) {
      setEditError(error instanceof Error ? error.message : 'Güncelleme sırasında bir hata oluştu.')
    } finally {
      setBusy(false)
    }
  }

  async function openTransactionModal(customer: Customer) {
    setTxCustomer(customer)
    setTxType('purchase')
    setTxForm({ itemName: '', amount: '', note: '' })
    setTxError('')
    setTxLoadingHistory(true)
    try {
      const res = await fetch(`/api/customers/${customer.id}/transactions`)
      const data = await res.json()
      if (res.ok && Array.isArray(data.transactions)) {
        setTxHistory(data.transactions)
      } else {
        setTxHistory([])
      }
    } catch {
      setTxHistory([])
    } finally {
      setTxLoadingHistory(false)
    }
  }

  async function handleSaveTransaction(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (!txCustomer) return
    setBusy(true)
    setTxError('')
    try {
      const response = await fetch(`/api/customers/${txCustomer.id}/transactions`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          type: txType,
          itemName: txForm.itemName,
          amount: Number(txForm.amount || 0),
          note: txForm.note,
        }),
      })
      const result = await response.json()
      if (!response.ok) throw new Error(result.error || 'İşlem kaydedilemedi.')

      setCustomers((current) => current.map((item) => (item.id === txCustomer.id ? result.customer : item)))
      setTxCustomer(result.customer)
      setTxHistory((current) => [result.transaction, ...current])
      setTxForm({ itemName: '', amount: '', note: '' })

      const label = txType === 'purchase' ? 'Alışveriş' : txType === 'return' ? 'Ürün İadesi' : 'Ürün Değişimi'
      setNotice(`${result.customer.name} için ${label} işlemi kaydedildi ve hesap bakiyesi güncellendi.`)
    } catch (error) {
      setTxError(error instanceof Error ? error.message : 'İşlem sırasında bir hata oluştu.')
    } finally {
      setBusy(false)
    }
  }

  function importCsv(file?: File) {
    if (!file) return
    Papa.parse<Record<string, string>>(file, {
      header: true,
      skipEmptyLines: true,
      complete: async ({ data, errors }) => {
        if (errors.length) { setNotice('CSV dosyası okunamadı. Başlık satırını kontrol edin.'); return }
        const normalize = (value: string) => value.trim().toLocaleLowerCase('tr-TR').replaceAll('ı', 'i').replaceAll('ş', 's').replaceAll('ğ', 'g').replaceAll('ü', 'u').replaceAll('ö', 'o').replaceAll('ç', 'c').replaceAll(/[ _-]/g, '')
        const rows = data.map((row) => {
          const values = Object.fromEntries(Object.entries(row).map(([key, value]) => [normalize(key), value]))
          return {
            name: values.adsoyad || values.ad || values.name || values.fullname || '',
            email: values.eposta || values.email || '',
            phone: values.telefon || values.phone || values.telefonnumarasi || '',
            company: values.sirket || values.company || values.firma || '',
            totalPurchase: Number((values.toplamalisveris || values.alisveris || values.totalpurchase || values.purchase || '0').replace(',', '.')) || 0,
          }
        }).filter((row) => row.name)
        if (!rows.length) { setNotice('Aktarılacak müşteri bulunamadı. Ad ve E-posta gibi sütun başlıklarını kontrol edin.'); return }
        setBusy(true)
        try {
          const response = await fetch('/api/customers/import', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ customers: rows }) })
          const result = await response.json()
          if (!response.ok) throw new Error(result.error || 'Aktarım tamamlanamadı.')
          setCustomers((current) => [...result.customers, ...current])
          setNotice(`${result.imported} müşteri aktarıldı${result.skipped ? `, ${result.skipped} kayıt atlandı` : ''}.`)
        } catch (error) { setNotice(error instanceof Error ? error.message : 'Aktarım sırasında hata oluştu.') }
        finally { setBusy(false); if (fileInput.current) fileInput.current.value = '' }
      },
    })
  }

  function downloadTemplate() {
    const csv = 'Ad Soyad,E-posta,Telefon,Şirket,Toplam Alışveriş\nÖrnek Müşteri,ornek@email.com,05551234567,Örnek Şirket,12500'
    const url = URL.createObjectURL(new Blob([csv], { type: 'text/csv;charset=utf-8' }))
    const link = document.createElement('a'); link.href = url; link.download = 'musteri-sablonu.csv'; link.click(); URL.revokeObjectURL(url)
  }

  return (
    <div className="crm-shell">
      <aside className="crm-sidebar">
        <a className="brand" href="#dashboard" aria-label="Müşteri360 ana sayfa"><span className="brand-mark"><BriefcaseBusiness /></span><span>Müşteri<span className="brand-light">360</span></span></a>
        <div className="workspace-label">ÇALIŞMA ALANI</div>
        <nav aria-label="Ana menü"><a className="nav-link nav-link-active" href="#dashboard"><LayoutDashboard /> Genel Bakış</a><a className="nav-link" href="#customers"><Users /> Müşteriler <span className="nav-count">{customers.length}</span></a><a className="nav-link" href="/orders"><ClipboardList /> Siparişler</a></nav>
        <div className="sidebar-bottom"><div className="help-card"><span className="help-icon"><Sparkles /></span><strong>İşinizi büyütün</strong><p>Müşteri listenizi güncel tutun, fırsatları kaçırmayın.</p></div><div className="user-profile"><div className="profile-avatar">{(user.name || user.email).slice(0, 1).toLocaleUpperCase('tr-TR')}</div><div className="profile-copy"><strong>{user.name || 'Hesabım'}</strong><span>{user.email}</span></div><button className="icon-button signout-button" aria-label="Oturumu kapat" onClick={() => authClient.signOut().then(() => window.location.reload())}><LogOut /></button></div></div>
      </aside>

      <main className="crm-main" id="dashboard">
        <header className="topbar"><div className="breadcrumb"><span>Çalışma Alanı</span><span className="crumb-divider">/</span><strong>Müşteri yönetimi</strong></div><div className="topbar-right"><span className="live-status"><span /> Verileriniz güvende</span><div className="mini-avatar">{(user.name || user.email).slice(0, 1).toLocaleUpperCase('tr-TR')}</div></div></header>
        <div className="page-content">
          <section className="page-heading"><div><div className="eyebrow"><span className="eyebrow-line" /> MÜŞTERİ İLİŞKİLERİ</div><h1>Müşteriler</h1><p>Müşteri ilişkilerinizi tek bir yerden yönetin.</p></div><button className="primary-button" onClick={() => setIsFormOpen(true)}><Plus /> Yeni müşteri ekle</button></section>
          <section className="stats-grid" aria-label="Müşteri özetleri">
            <article className="stat-card"><div className="stat-top"><span className="stat-label">Toplam müşteri</span><span className="stat-icon stat-icon-blue"><Users /></span></div><strong className="stat-value">{customers.length.toLocaleString('tr-TR')}</strong><span className="stat-caption">Kayıtlı müşteri profili</span></article>
            <article className="stat-card"><div className="stat-top"><span className="stat-label">Toplam alışveriş</span><span className="stat-icon stat-icon-green"><CircleDollarSign /></span></div><strong className="stat-value">{currency.format(totalRevenue)} TL</strong><span className="stat-caption">Tüm müşterilerinizin toplamı</span></article>
            <article className="stat-card"><div className="stat-top"><span className="stat-label">VIP müşteriler</span><span className="stat-icon stat-icon-violet"><Sparkles /></span></div><strong className="stat-value">{vipCount.toLocaleString('tr-TR')}</strong><span className="stat-caption">10.000 TL ve üzeri alışveriş</span></article>
          </section>

          <section className="sms-callout" aria-labelledby="sms-callout-title">
            <span className="sms-callout-icon"><Send aria-hidden="true" /></span>
            <div className="sms-callout-copy">
              <strong id="sms-callout-title">Müşterilerinize Mesaj Gönderin</strong>
              <p>Bilgisayara bağlı telefonunuz (Phone Link), WhatsApp veya Netgsm üzerinden doğrudan müşterilerinizle iletişime geçin.</p>
            </div>
            <div className="sms-callout-count">
              <strong>{smsRecipients.length.toLocaleString('tr-TR')}</strong>
              <span>telefonu kayıtlı müşteri</span>
            </div>
            <button className="primary-button sms-callout-button" onClick={() => openSmsComposer()} disabled={!smsRecipients.length}>
              <Send /> Mesaj gönder
            </button>
          </section>

          <section className="customer-panel" id="customers">
            <div className="panel-heading"><div><h2>Müşteri listeniz</h2><p>Tüm müşteri bilgileri ve alışveriş geçmişi özeti</p></div><div className="panel-actions"><button className="secondary-button template-button" onClick={downloadTemplate}><Download /> Şablon</button><button className="secondary-button" onClick={() => fileInput.current?.click()} disabled={busy}><CloudUpload /> CSV aktar</button><input ref={fileInput} type="file" accept=".csv,text/csv" className="sr-only" aria-label="CSV müşteri dosyası seç" onChange={(event) => importCsv(event.target.files?.[0])} /><button className="secondary-button sms-open-button" onClick={() => openSmsComposer()} disabled={!smsRecipients.length}><Send /> SMS gönder</button><button className="primary-button panel-add" onClick={() => setIsFormOpen(true)}><Plus /> Ekle</button></div></div>
            <div className="toolbar"><label className="search-box"><Search /><input value={search} onChange={(event) => setSearch(event.target.value)} placeholder="İsim, e-posta veya telefon ara..." aria-label="Müşteri ara" />{search && <button onClick={() => setSearch('')} aria-label="Aramayı temizle"><X /></button>}</label><div className="toolbar-controls"><div className="filter-control"><SlidersHorizontal /><select aria-label="Müşteri filtresi" value={filter} onChange={(event) => setFilter(event.target.value as typeof filter)}><option value="all">Tüm müşteriler</option><option value="vip">VIP müşteriler</option><option value="recent">Yeni eklenenler</option></select><ChevronDown /></div><div className="filter-control sort-control"><ArrowUpDown /><select aria-label="Sıralama ölçütü" value={sortBy} onChange={(event) => setSortBy(event.target.value as typeof sortBy)}><option value="purchase">Alışveriş tutarı</option><option value="recent">En yeni</option><option value="name">İsim (A–Z)</option></select><ChevronDown /></div></div></div>
            {notice && <div className="notice" role="status"><Check /> {notice}<button aria-label="Bildirimi kapat" onClick={() => setNotice('')}><X /></button></div>}
            <div className="table-wrap"><table><thead><tr><th>MÜŞTERİ</th><th>İLETİŞİM BİLGİLERİ</th><th>ŞİRKET</th><th>TOPLAM ALIŞVERİŞ</th><th>KAYIT TARİHİ</th><th>İŞLEMLER</th></tr></thead><tbody>
              {filteredCustomers.map((customer, index) => <tr key={customer.id}><td><div className="customer-cell"><div className={`customer-avatar avatar-${index % 5}`}>{customer.name.split(/\s+/).map((part) => part[0]).slice(0, 2).join('').toLocaleUpperCase('tr-TR')}</div><div className="customer-name"><strong>{customer.name}</strong>{customer.totalPurchase >= 10000 && <span className="vip-badge"><Sparkles /> VIP</span>}</div></div></td><td><div className="contact-cell">{customer.email && <a href={`mailto:${customer.email}`}><Mail />{customer.email}</a>}                  {customer.phone && (
                    <div className="contact-phone">
                      <span className="contact-phone-number"><Phone />{customer.phone}</span>
                      <button type="button" className="contact-sms-button" onClick={() => openSmsComposer(customer.id)} aria-label={`${customer.name} müşterisine SMS gönder`}><Send /> SMS</button>
                      <a
                        className="contact-wa-button"
                        href={createWhatsAppUri(customer.phone, `Merhaba ${customer.name}, `)}
                        target="_blank"
                        rel="noreferrer noopener"
                        title="WhatsApp sohbeti aç"
                        aria-label={`${customer.name} müşterisine WhatsApp mesajı gönder`}
                      >
                        <MessageCircle /> WA
                      </a>
                      <a className="contact-call-button" href={`tel:${customer.phone}`} aria-label={`${customer.name} müşterisini ara`}>Ara</a>
                    </div>
                  )}{!customer.email && !customer.phone && <span className="muted">Bilgi eklenmemiş</span>}</div></td><td><span className="company-label">{customer.company || '—'}</span></td><td><strong className="purchase-value">{currency.format(customer.totalPurchase)} TL</strong></td><td><span className="date-label" suppressHydrationWarning>{formatCustomerDate(customer.createdAt)}</span></td><td><div className="row-actions"><button type="button" className="row-action-btn edit-btn" onClick={() => openEditCustomer(customer)} title="Telefon, e-posta ve müşteri bilgilerini düzenle"><Pencil /> Düzenle</button><button type="button" className="row-action-btn tx-btn" onClick={() => openTransactionModal(customer)} title="Alışveriş, iade veya değişim işlemi kaydet"><ArrowLeftRight /> İşlem Yap</button><button className="icon-button row-menu" aria-label={`${customer.name} müşterisini sil`} onClick={() => deleteCustomer(customer)} title="Müşteriyi sil"><Trash2 /></button></div></td></tr>)}
              {filteredCustomers.length === 0 && <tr><td colSpan={6}><div className="empty-state"><span className="empty-icon"><Users /></span><strong>{customers.length ? 'Eşleşen müşteri bulunamadı' : 'İlk müşterinizi ekleyin'}</strong><p>{customers.length ? 'Arama veya filtre ölçütlerinizi değiştirebilirsiniz.' : 'Manuel olarak ekleyin veya CSV dosyanızdan içe aktarın.'}</p>{!customers.length && <button className="primary-button" onClick={() => setIsFormOpen(true)}><Plus /> Müşteri ekle</button>}</div></td></tr>}
            </tbody></table></div>
            <footer className="table-footer"><span><strong>{filteredCustomers.length}</strong> müşteri gösteriliyor</span><span>Sıralama: <strong>{sortBy === 'purchase' ? 'Alışveriş tutarı' : sortBy === 'name' ? 'İsim' : 'En yeni'}</strong></span></footer>
          </section>
          <p className="import-hint"><Sparkles /> CSV aktarımı için <button onClick={downloadTemplate}>örnek şablonu indirin</button>; mevcut e-posta adresleri yeniden eklenmez.</p>
        </div>
      </main>

      {isFormOpen && <div className="modal-backdrop" onMouseDown={(event) => { if (event.target === event.currentTarget) setIsFormOpen(false) }}><section className="customer-modal" role="dialog" aria-modal="true" aria-labelledby="modal-title"><div className="modal-heading"><div><span className="modal-kicker">YENİ KAYIT</span><h2 id="modal-title">Müşteri ekle</h2><p>Müşteri iletişim ve alışveriş bilgilerini girin.</p></div><button className="icon-button" onClick={() => setIsFormOpen(false)} aria-label="Pencereyi kapat"><X /></button></div><form onSubmit={addCustomer}><label>Ad soyad <span>*</span><input required maxLength={120} autoFocus value={form.name} onChange={(event) => setForm({ ...form, name: event.target.value })} placeholder="Örn. Deniz Yılmaz" /></label><div className="form-row"><label>E-posta<input type="email" maxLength={254} value={form.email || ''} onChange={(event) => setForm({ ...form, email: event.target.value })} placeholder="deniz@ornek.com" /></label><label>Telefon<input type="tel" maxLength={40} value={form.phone || ''} onChange={(event) => setForm({ ...form, phone: event.target.value })} placeholder="05xx xxx xx xx" /></label></div><label>Şirket<input maxLength={160} value={form.company || ''} onChange={(event) => setForm({ ...form, company: event.target.value })} placeholder="Şirket adı (isteğe bağlı)" /></label><label>Toplam alışveriş tutarı <div className="amount-input"><span>TL</span><input type="number" min="0" max="1000000000" step="0.01" value={form.totalPurchase} onChange={(event) => setForm({ ...form, totalPurchase: Number(event.target.value) })} /></div></label><div className="modal-footer"><button type="button" className="secondary-button" onClick={() => setIsFormOpen(false)}>Vazgeç</button><button className="primary-button" disabled={busy}>{busy ? 'Kaydediliyor…' : <><Plus /> Müşteriyi kaydet</>}</button></div></form></section></div>}

      {isSmsOpen && (
        <div className="modal-backdrop" onMouseDown={(event) => { if (event.target === event.currentTarget && !smsBusy) setIsSmsOpen(false) }}>
          <section className="customer-modal sms-modal" role="dialog" aria-modal="true" aria-labelledby="sms-modal-title">
            <div className="modal-heading">
              <div>
                <span className="modal-kicker">MÜŞTERİ BİLGİLENDİRMESİ</span>
                <h2 id="sms-modal-title">SMS gönder</h2>
                <p>Telefon numarası kayıtlı müşterileri seçip bilgilendirme mesajınızı yazın.</p>
              </div>
              <button className="icon-button" onClick={() => setIsSmsOpen(false)} disabled={smsBusy} aria-label="Pencereyi kapat"><X /></button>
            </div>
            {smsError && <div className="sms-error" role="alert">{smsError}</div>}

            {selectedSmsCount === 1 && (
              <div className="quick-send-channels">
                {(() => {
                  const targetCustomer = customers.find((c) => c.id === smsCustomerIds[0])
                  if (!targetCustomer || !targetCustomer.phone) return null
                  const msg = smsMessage.trim() || `Sayın ${targetCustomer.name}, `
                  return (
                    <>
                      <a
                        href={createSmsUri(targetCustomer.phone, msg)}
                        className="channel-box channel-box-phone"
                        title="Bilgisayara bağlı telefonunuzun SMS uygulamasını açar"
                      >
                        <span className="channel-head"><Laptop /> Bilgisayar / Telefondan SMS</span>
                        <span className="channel-desc">Telefon Bağlantısı üzerinden hattınızdaki ücretsiz SMS paketiyle gönderir.</span>
                        <span className="channel-action"><ExternalLink /> Mesajlaşmayı Aç</span>
                      </a>
                      <a
                        href={createWhatsAppUri(targetCustomer.phone, msg)}
                        target="_blank"
                        rel="noreferrer noopener"
                        className="channel-box channel-box-wa"
                        title="WhatsApp Web veya uygulamasında sohbet açar"
                      >
                        <span className="channel-head"><MessageCircle /> WhatsApp ile İlet</span>
                        <span className="channel-desc">Müşterinin WhatsApp sohbetine mesajı hazır olarak doldurur.</span>
                        <span className="channel-action"><ExternalLink /> WhatsApp&apos;ta Aç</span>
                      </a>
                    </>
                  )
                })()}
              </div>
            )}

            <form onSubmit={sendSms}>
              <div className="sms-mode-toggle">
                <label>
                  <input
                    type="checkbox"
                    checked={smsSimulation}
                    onChange={(event) => {
                      const next = event.target.checked
                      setSmsSimulation(next)
                      if (next && !smsSender) setSmsSender('MUSTERI360')
                    }}
                  />
                  <div>
                    <strong>Test / Simülasyon modu (Önerilen)</strong>
                    <span>Netgsm aboneliğiniz yoksa test modunda mesaj gönderimini güvenle simüle edin.</span>
                  </div>
                </label>
              </div>
              <label>
                Gönderici başlığı {smsSimulation && <span className="simulation-badge">Simülasyon</span>}
                <input
                  required
                  minLength={3}
                  maxLength={11}
                  value={smsSender}
                  onChange={(event) => setSmsSender(event.target.value)}
                  placeholder={smsSimulation ? 'Örn. MUSTERI360' : 'Netgsm hesabınızda onaylı başlık'}
                />
              </label>
              <label>
                Mesajınız
                <textarea
                  required
                  maxLength={1000}
                  rows={4}
                  value={smsMessage}
                  onChange={(event) => setSmsMessage(event.target.value)}
                  placeholder="Müşterilerinize iletmek istediğiniz bilgilendirme mesajı"
                />
                <span className="sms-character-count">{smsCharacterCount}/1000 karakter</span>
              </label>
              <div className="sms-recipients-heading">
                <strong>Alıcılar <span>({selectedSmsCount} seçili)</span></strong>
                <button
                  type="button"
                  className="text-button"
                  onClick={() => setSmsCustomerIds(selectedSmsCount === Math.min(smsRecipients.length, 500) ? [] : smsRecipients.slice(0, 500).map((customer) => customer.id))}
                >
                  {selectedSmsCount === Math.min(smsRecipients.length, 500) ? 'Seçimi kaldır' : 'İlk 500 kişiyi seç'}
                </button>
              </div>
              <div className="sms-recipient-list" aria-label="SMS alıcıları">
                {smsRecipients.map((customer) => {
                  const checked = smsCustomerIds.includes(customer.id)
                  return (
                    <label key={customer.id} className="sms-recipient">
                      <input
                        type="checkbox"
                        checked={checked}
                        disabled={!checked && selectedSmsCount >= 500}
                        onChange={() => setSmsCustomerIds((current) => checked ? current.filter((id) => id !== customer.id) : [...current, customer.id])}
                      />
                      <span>
                        <strong>{customer.name}</strong>
                        <small>{customer.phone}</small>
                      </span>
                    </label>
                  )
                })}
              </div>
              <label className="sms-consent">
                <input type="checkbox" required checked={smsConsentConfirmed} onChange={(event) => setSmsConsentConfirmed(event.target.checked)} />
                <span>Seçtiğim müşterilerin bu bilgilendirme mesajını alması için gerekli izinlere sahip olduğumu doğruluyorum.</span>
              </label>
              <p className="sms-legal-note">
                {smsSimulation
                  ? 'Test modu etkin: Netgsm üzerinden gerçek gönderim yapılmaz, faturanıza yansımaz.'
                  : 'Yalnızca bu bilgilendirmeyi alması uygun müşterilere gönderin. Toplu ticari iletiler için gerekli izinleri ve İYS yükümlülüklerini ayrıca kontrol edin.'}
              </p>
              <div className="modal-footer">
                <button type="button" className="secondary-button" onClick={() => setIsSmsOpen(false)} disabled={smsBusy}>Vazgeç</button>
                <button className="primary-button" disabled={smsBusy || !selectedSmsCount || !smsMessage.trim() || smsCharacterCount > 1000 || !smsConsentConfirmed}>
                  {smsBusy ? 'Gönderiliyor…' : <><Send /> {smsSimulation ? `Test SMS gönder (${selectedSmsCount})` : `${selectedSmsCount} kişiye gönder`}</>}
                </button>
              </div>
            </form>
          </section>
        </div>
      )}

      {editingCustomer && (
        <div className="modal-backdrop" onMouseDown={(event) => { if (event.target === event.currentTarget && !busy) setEditingCustomer(null) }}>
          <section className="customer-modal" role="dialog" aria-modal="true" aria-labelledby="edit-modal-title">
            <div className="modal-heading">
              <div>
                <span className="modal-kicker">MÜŞTERİ BİLGİLERİ</span>
                <h2 id="edit-modal-title">Bilgileri Düzenle</h2>
                <p>{editingCustomer.name} müşterisine ait telefon, e-posta ve diğer bilgileri güncelleyin.</p>
              </div>
              <button className="icon-button" onClick={() => setEditingCustomer(null)} disabled={busy} aria-label="Pencereyi kapat"><X /></button>
            </div>
            {editError && <div className="sms-error" role="alert">{editError}</div>}
            <form onSubmit={handleUpdateCustomer}>
              <label>
                Ad soyad <span>*</span>
                <input
                  required
                  maxLength={120}
                  value={editForm.name}
                  onChange={(event) => setEditForm({ ...editForm, name: event.target.value })}
                  placeholder="Örn. Deniz Yılmaz"
                />
              </label>
              <div className="form-row">
                <label>
                  E-posta
                  <input
                    type="email"
                    maxLength={254}
                    value={editForm.email || ''}
                    onChange={(event) => setEditForm({ ...editForm, email: event.target.value })}
                    placeholder="deniz@ornek.com"
                  />
                </label>
                <label>
                  Telefon (SMS ve İletişim için)
                  <input
                    type="tel"
                    maxLength={40}
                    value={editForm.phone || ''}
                    onChange={(event) => setEditForm({ ...editForm, phone: event.target.value })}
                    placeholder="05xx xxx xx xx"
                  />
                </label>
              </div>
              <label>
                Şirket / Unvan
                <input
                  maxLength={160}
                  value={editForm.company || ''}
                  onChange={(event) => setEditForm({ ...editForm, company: event.target.value })}
                  placeholder="Şirket adı (isteğe bağlı)"
                />
              </label>
              <label>
                Toplam alışveriş tutarı
                <div className="amount-input">
                  <span>TL</span>
                  <input
                    type="number"
                    min="0"
                    max="1000000000"
                    step="0.01"
                    value={editForm.totalPurchase}
                    onChange={(event) => setEditForm({ ...editForm, totalPurchase: Number(event.target.value) })}
                  />
                </div>
              </label>
              <div className="modal-footer">
                <button type="button" className="secondary-button" onClick={() => setEditingCustomer(null)} disabled={busy}>Vazgeç</button>
                <button className="primary-button" disabled={busy}>
                  {busy ? 'Güncelleniyor…' : <><Check /> Değişiklikleri kaydet</>}
                </button>
              </div>
            </form>
          </section>
        </div>
      )}

      {txCustomer && (
        <div className="modal-backdrop" onMouseDown={(event) => { if (event.target === event.currentTarget && !busy) setTxCustomer(null) }}>
          <section className="customer-modal tx-modal" role="dialog" aria-modal="true" aria-labelledby="tx-modal-title">
            <div className="modal-heading">
              <div>
                <span className="modal-kicker">MÜŞTERİ İŞLEMLERİ</span>
                <h2 id="tx-modal-title">{txCustomer.name}</h2>
                <p>Alışveriş (satış), ürün iadesi veya değişim kaydı ekleyin.</p>
              </div>
              <button className="icon-button" onClick={() => setTxCustomer(null)} disabled={busy} aria-label="Pencereyi kapat"><X /></button>
            </div>

            <div className="customer-meta-banner">
              <div>Toplam Alışveriş: <strong>{currency.format(txCustomer.totalPurchase)} TL</strong></div>
              <div>Telefon: <strong>{txCustomer.phone || 'Kayıtlı değil'}</strong></div>
              <div>E-posta: <strong>{txCustomer.email || 'Kayıtlı değil'}</strong></div>
            </div>

            <div className="tx-tabs" role="tablist" aria-label="İşlem türü">
              <button
                type="button"
                role="tab"
                aria-selected={txType === 'purchase'}
                className={`tx-tab ${txType === 'purchase' ? 'active-purchase' : ''}`}
                onClick={() => setTxType('purchase')}
              >
                <ShoppingBag /> Yeni Alışveriş
              </button>
              <button
                type="button"
                role="tab"
                aria-selected={txType === 'return'}
                className={`tx-tab ${txType === 'return' ? 'active-return' : ''}`}
                onClick={() => setTxType('return')}
              >
                <RotateCcw /> Ürün İadesi
              </button>
              <button
                type="button"
                role="tab"
                aria-selected={txType === 'exchange'}
                className={`tx-tab ${txType === 'exchange' ? 'active-exchange' : ''}`}
                onClick={() => setTxType('exchange')}
              >
                <ArrowLeftRight /> Ürün Değişimi
              </button>
            </div>

            {txType === 'purchase' && (
              <div className="tx-type-hint hint-purchase">
                <strong>Alışveriş (Satış):</strong> Girilen tutar müşterinin toplam alışveriş bakiyesine otomatik eklenir.
              </div>
            )}
            {txType === 'return' && (
              <div className="tx-type-hint hint-return">
                <strong>Ürün İadesi:</strong> Girilen iade tutarı müşterinin toplam alışveriş bakiyesinden otomatik düşülür.
              </div>
            )}
            {txType === 'exchange' && (
              <div className="tx-type-hint hint-exchange">
                <strong>Ürün Değişimi:</strong> Ürün değişimi kaydedilir; fiyat farkı varsa bakiyeye otomatik yansıtılır.
              </div>
            )}

            {txError && <div className="sms-error" role="alert">{txError}</div>}

            <form onSubmit={handleSaveTransaction}>
              <label>
                {txType === 'purchase' ? 'Satılan Ürün veya Hizmet' : txType === 'return' ? 'İade Edilen Ürün' : 'Değiştirilen Ürünler (Eski & Yeni)'} <span>*</span>
                <input
                  required
                  maxLength={200}
                  value={txForm.itemName}
                  onChange={(event) => setTxForm({ ...txForm, itemName: event.target.value })}
                  placeholder={
                    txType === 'purchase'
                      ? 'Örn. Deri Mont, Web Tasarım Hizmeti...'
                      : txType === 'return'
                      ? 'Örn. L Beden Mavi Gömlek'
                      : 'Örn. 42 Numara Ayakkabı yerine 43 Numara'
                  }
                />
              </label>

              <div className="form-row">
                <label>
                  {txType === 'purchase' ? 'Alışveriş Tutarı' : txType === 'return' ? 'İade Tutarı' : 'Fiyat Farkı Tutarı (Varsa)'}
                  <div className="amount-input">
                    <span>TL</span>
                    <input
                      type="number"
                      min="0"
                      max="1000000000"
                      step="0.01"
                      required
                      value={txForm.amount}
                      onChange={(event) => setTxForm({ ...txForm, amount: event.target.value })}
                      placeholder="0.00"
                    />
                  </div>
                </label>
                <label>
                  {txType === 'purchase' ? 'Fatura / Sipariş Notu' : txType === 'return' ? 'İade Nedeni' : 'Değişim Notu'}
                  <input
                    maxLength={500}
                    value={txForm.note}
                    onChange={(event) => setTxForm({ ...txForm, note: event.target.value })}
                    placeholder={
                      txType === 'purchase'
                        ? 'Örn. Fatura no: #2041'
                        : txType === 'return'
                        ? 'Örn. Beden uymadı, iade alındı'
                        : 'Örn. Renk / beden değişimi'
                    }
                  />
                </label>
              </div>

              <div className="modal-footer">
                <button type="button" className="secondary-button" onClick={() => setTxCustomer(null)} disabled={busy}>Kapat</button>
                <button className="primary-button" disabled={busy || !txForm.itemName.trim()}>
                  {busy ? 'Kaydediliyor…' : <><Check /> İşlemi kaydet</>}
                </button>
              </div>
            </form>

            <div className="tx-history-box">
              <div className="tx-history-heading">
                <strong>İşlem Geçmişi</strong>
                <span>{txLoadingHistory ? 'Yükleniyor…' : `${txHistory.length} işlem`}</span>
              </div>
              {txHistory.length === 0 ? (
                <div className="tx-history-empty">
                  {txLoadingHistory ? 'İşlemler yükleniyor...' : 'Bu müşteriye ait henüz kayıtlı bir alışveriş, iade veya değişim bulunmuyor.'}
                </div>
              ) : (
                <div className="tx-history-list">
                  {txHistory.map((tx) => (
                    <div key={tx.id} className="tx-history-item">
                      <div className="tx-history-item-left">
                        <span className={`tx-badge tx-badge-${tx.type}`}>
                          {tx.type === 'purchase' ? 'Alışveriş' : tx.type === 'return' ? 'İade' : 'Değişim'}
                        </span>
                        <div className="tx-item-desc">
                          <strong>{tx.itemName}</strong>
                          {tx.note && <small>{tx.note}</small>}
                        </div>
                      </div>
                      <div className="tx-history-item-right">
                        <span
                          className={`tx-amount ${
                            tx.type === 'purchase'
                              ? 'tx-amount-plus'
                              : tx.type === 'return'
                              ? 'tx-amount-minus'
                              : 'tx-amount-neutral'
                          }`}
                        >
                          {tx.type === 'purchase' ? '+' : tx.type === 'return' ? '-' : '±'}
                          {currency.format(tx.amount)} TL
                        </span>
                        <span className="tx-date" suppressHydrationWarning>{formatTransactionDate(tx.createdAt)}</span>
                      </div>
                    </div>
                  ))}
                </div>
              )}
            </div>
          </section>
        </div>
      )}
    </div>
  )
}

export function CustomerLogin() {
  const [mode, setMode] = useState<'signin' | 'signup' | 'forgot'>('signin')
  const [name, setName] = useState('')
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')
  const [busy, setBusy] = useState(false)
  async function submit(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault()
    setBusy(true)
    setError('')
    setNotice('')

    try {
      if (mode === 'forgot') {
        const result = await authClient.requestPasswordReset({ email, redirectTo: `${window.location.origin}/reset-password` })
        if (result.error) throw new Error('Reset request failed')
        setNotice('E-posta adresiniz sistemimizde kayıtlıysa şifre sıfırlama bağlantısı gönderildi. Gelen kutunuzu kontrol edin.')
        setBusy(false)
        return
      }

      const result = mode === 'signup'
        ? await authClient.signUp.email({ name, email, password })
        : await authClient.signIn.email({ email, password })
      if (result.error) {
        setError(mode === 'signup' ? 'Hesap oluşturulamadı. E-posta adresi zaten kayıtlı olabilir; giriş yapmayı veya şifrenizi sıfırlamayı deneyin.' : 'Giriş yapılamadı. E-posta ve şifrenizi kontrol edin veya şifrenizi sıfırlayın.')
        setBusy(false)
        return
      }
      window.location.reload()
    } catch {
      setError(mode === 'forgot' ? 'Şifre sıfırlama isteği gönderilemedi. Lütfen biraz sonra tekrar deneyin.' : 'İşlem tamamlanamadı. Bilgilerinizi kontrol edip tekrar deneyin.')
      setBusy(false)
    }
  }
  const isSignup = mode === 'signup'
  const isForgot = mode === 'forgot'
  return <main className="auth-page"><section className="auth-card"><a className="brand auth-brand" href="#"><span className="brand-mark"><BriefcaseBusiness /></span><span>Müşteri<span className="brand-light">360</span></span></a><div className="auth-intro"><span className="eyebrow"><span className="eyebrow-line" /> MÜŞTERİ İLİŞKİLERİ</span><h1>{isSignup ? 'Hesabınızı oluşturun' : isForgot ? 'Şifrenizi yenileyin' : 'Tekrar hoş geldiniz'}</h1><p>{isForgot ? 'E-posta adresinize güvenli bir sıfırlama bağlantısı gönderelim.' : 'Müşteri listenizi düzenleyin, ilişkilerinizi büyütün.'}</p></div><form onSubmit={submit}>{isSignup && <label>Ad soyad<input required autoComplete="name" value={name} onChange={(event) => setName(event.target.value)} placeholder="Adınız Soyadınız" /></label>}<label>E-posta<input type="email" required autoComplete="email" value={email} onChange={(event) => setEmail(event.target.value)} placeholder="siz@ornek.com" /></label>{!isForgot && <label>Şifre<input type="password" required minLength={8} autoComplete={isSignup ? 'new-password' : 'current-password'} value={password} onChange={(event) => setPassword(event.target.value)} placeholder="En az 8 karakter" /></label>}{error && <p className="auth-error" role="alert">{error}</p>}{notice && <p className="auth-notice" role="status">{notice}</p>}<button className="primary-button auth-submit" disabled={busy}>{busy ? 'Lütfen bekleyin…' : isForgot ? 'Sıfırlama bağlantısı gönder' : isSignup ? 'Ücretsiz hesap oluştur' : 'Giriş yap'}{!isForgot && <ArrowUpRight />}</button></form>{!isForgot && mode === 'signin' && <button className="auth-forgot" type="button" onClick={() => { setMode('forgot'); setError(''); setNotice('') }}>Şifremi unuttum</button>}<p className="auth-switch">{isSignup ? 'Zaten hesabınız var mı?' : isForgot ? 'Giriş ekranına dönmek ister misiniz?' : 'İlk kez mi buradasınız?'} <button onClick={() => { setMode(isSignup || isForgot ? 'signin' : 'signup'); setError(''); setNotice('') }}>{isSignup || isForgot ? 'Giriş yapın' : 'Hesap oluşturun'}</button></p><div className="auth-security"><span><Check /></span> Müşteri verileriniz hesabınıza özel olarak saklanır.</div></section><div className="auth-aside"><div className="aside-orb orb-one"/><div className="aside-orb orb-two"/><span className="aside-mark"><Users /></span><p>İyi ilişkiler,<br /><strong>iyi işlerin başlangıcı.</strong></p><span className="aside-caption">Tüm müşteri ilişkileriniz, tek bir yerde.</span></div></main>
}
  /*
  return <main className="auth-page"><section className="auth-card"><a className="brand auth-brand" href="#"><span className="brand-mark"><BriefcaseBusiness /></span><span>Müşteri<span className="brand-light">360</span></span></a><div className="auth-intro"><span className="eyebrow"><span className="eyebrow-line" /> MÜŞTERİ İLİŞKİLERİ</span><h1>{mode === 'signup' ? 'Hesabınızı oluşturun' : 'Tekrar hoş geldiniz'}</h1><p>Müşteri listenizi düzenleyin, ilişkilerinizi büyütün.</p></div><form onSubmit={submit}>{mode === 'signup' && <label>Ad soyad<input required autoComplete="name" value={name} onChange={(event) => setName(event.target.value)} placeholder="Adınız Soyadınız" /></label>}<label>E-posta<input type="email" required autoComplete="email" value={email} onChange={(event) => setEmail(event.target.value)} placeholder="siz@ornek.com" /></label><label>Şifre<input type="password" required minLength={8} autoComplete={mode === 'signup' ? 'new-password' : 'current-password'} value={password} onChange={(event) => setPassword(event.target.value)} placeholder="En az 8 karakter" /></label>{error && <p className="auth-error" role="alert">{error}</p>}<button className="primary-button auth-submit" disabled={busy}>{busy ? 'Lütfen bekleyin…' : mode === 'signup' ? 'Ücretsiz hesap oluştur' : 'Giriş yap'}<ArrowUpRight /></button></form><p className="auth-switch">{mode === 'signup' ? 'Zaten hesabınız var mı?' : 'İlk kez mi buradasınız?'} <button onClick={() => { setMode(mode === 'signin' ? 'signup' : 'signin'); setError('') }}>{mode === 'signup' ? 'Giriş yapın' : 'Hesap oluşturun'}</button></p><div className="auth-security"><span><Check /></span> Müşteri verileriniz hesabınıza özel olarak saklanır.</div></section><div className="auth-aside"><div className="aside-orb orb-one"/><div className="aside-orb orb-two"/><span className="aside-mark"><Users /></span><p>İyi ilişkiler,<br /><strong>iyi işlerin başlangıcı.</strong></p><span className="aside-caption">Tüm müşteri ilişkileriniz, tek bir yerde.</span><div className="aside-dots"><span/><span/><span/></div></div></main>
*/

export function SignOutButton() { return <button onClick={() => authClient.signOut().then(() => window.location.reload())}><LogOut /> Çık��ş yap</button> }

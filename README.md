<div align="center">

<h1>Müşteri360</h1>

<p><strong>Müşteri, sipariş ve teslimat takibi — tek bir çalışma alanında.</strong></p>

<p>
  <a href="https://musteri-takip-sistemi-kurulumu.vercel.app/"><img alt="Canlı uygulamayı aç" src="https://img.shields.io/badge/Canl%C4%B1%20Uygulama-A%C3%A7-3569e8?style=for-the-badge"></a>
  <img alt="Next.js 16" src="https://img.shields.io/badge/Next.js-16-111827?style=for-the-badge&logo=next.js&logoColor=white">
  <img alt="FastAPI ve Python" src="https://img.shields.io/badge/FastAPI-Python-009688?style=for-the-badge&logo=fastapi&logoColor=white">
  <img alt="PostgreSQL" src="https://img.shields.io/badge/Veritaban%C4%B1-PostgreSQL-4169E1?style=for-the-badge&logo=postgresql&logoColor=white">
</p>

<p><a href="#ozellikler">Özellikler</a> · <a href="#mimari">Mimari</a> · <a href="#yerel-kurulum">Yerel kurulum</a> · <a href="#dagitim">Dağıtım</a></p>

</div>

---

Müşteri360; müşteri kayıtlarını, alışveriş geçmişini, siparişleri ve teslimat durumlarını yönetmek için geliştirilmiş Türkçe bir CRM uygulamasıdır. PostgreSQL'deki mevcut verileri kullanır; kullanıcıya ait CRM kayıtlarını oturum açmış kullanıcı kapsamında tutar.

> **Mesajlaşma davranışı:** SMS ve WhatsApp bağlantıları kullanıcının kendi mesaj uygulamasını açar. Demo bildirimleri yalnızca uygulamada kayıt oluşturur; gerçek SMS veya WhatsApp gönderilmez.

<a id="ozellikler"></a>
## ✨ Özellikler

| Alan | Neler yapabilirsiniz? |
| --- | --- |
| **Müşteriler** | Müşteri ekleme, düzenleme, arama, filtreleme, sıralama ve CSV'den içe aktarma |
| **Müşteri geçmişi** | Alışveriş, iade ve değişim kayıtlarını görüntüleme ve yönetme |
| **Siparişler** | Sipariş oluşturma, durum güncelleme ve isteğe bağlı tahmini teslim süresi belirleme |
| **Teslimat** | Tahmini teslim tarihini izleme ve gecikmeler için yinelenmeyen demo uyarıları oluşturma |
| **Raporlar** | Aylık sipariş hacmi, sipariş durumları, müşteri segmentleri ve öne çıkan müşterileri inceleme |
| **Hesap güvenliği** | E-posta/parola ile kayıt ve giriş, parola sıfırlama, CSRF ve oturum koruması |

<a id="mimari"></a>
## 🧭 Mimari

```mermaid
flowchart LR
    U["Kullanıcı tarayıcısı"] -->|"HTTPS"| V["Vercel · Next.js<br/>Genel adres ve ters proxy"]
    V -->|"İstek yönlendirme"| P["Render · FastAPI<br/>Arayüz, oturum ve iş mantığı"]
    P -->|"Kullanıcı kapsamlı sorgular"| DB[("PostgreSQL<br/>Mevcut CRM ve hesap verileri")]
    C["Vercel Cron<br/>Her gün 05:00 UTC"] -->|"Gecikme kontrolü"| V
```

- **Next.js / Vercel:** Genel uygulama adresini sunar, istekleri Python servisine yönlendirir ve günlük gecikme kontrolünü tetikler.
- **FastAPI / Render:** Arayüzü, kimlik doğrulamayı, müşteri/sipariş işlemlerini ve raporları sunar.
- **PostgreSQL:** Hesap, müşteri, işlem, sipariş ve bildirim verilerinin kaynağıdır. SQLite kullanılmaz.

Mevcut Better Auth hesapları ve CRM verileri aynı PostgreSQL veritabanında korunur. Python servisi Better Auth uyumlu parola karmalarını doğrular; mevcut Next.js oturumları taşınmadığından geçişten sonra kullanıcıların yeniden giriş yapması gerekir. Veritabanı güncellemeleri `python_service/migrations/` altındaki sıralı, idempotent SQL dosyalarıyla uygulanır.

## 🧰 Teknoloji yığını

| Katman | Teknoloji |
| --- | --- |
| Web giriş noktası | Next.js 16, Vercel |
| Uygulama ve API | Python 3.11+, FastAPI, Jinja2 |
| Veritabanı | PostgreSQL, Psycopg 3 |
| Oturum ve parola | PostgreSQL oturumları, Better Auth uyumlu scrypt |
| Zamanlanmış görev | Vercel Cron |

<a id="yerel-kurulum"></a>
## 🚀 Yerel kurulum

### Gereksinimler

- Node.js ve pnpm
- Python 3.11 veya üzeri
- Uygulamaya erişebilen bir PostgreSQL veritabanı

Depoyu klonlayın:

```bash
git clone https://github.com/ndonmez0922-gif/musteri-takip-sistemi-kurulumu.git
cd musteri-takip-sistemi-kurulumu
```

### 1. Python servisini başlatın

İlk terminalde:

```powershell
cd python_service
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
$env:DATABASE_URL = "postgresql://KULLANICI:SIFRE@HOST:5432/VERITABANI"
$env:APP_BASE_URL = "http://localhost:3000"
$env:COOKIE_SECURE = "false"
uvicorn main:app --host 127.0.0.1 --port 8000
```

macOS/Linux'ta sanal ortamı `source .venv/bin/activate` ile etkinleştirin ve ortam değişkenlerini `export DEGISKEN="değer"` biçiminde tanımlayın.

### 2. Next.js proxy'sini başlatın

Depo kökünde ikinci bir terminal açın:

```powershell
$env:PYTHON_API_URL = "http://127.0.0.1:8000"
pnpm install
pnpm dev
```

macOS/Linux'ta:

```bash
export PYTHON_API_URL="http://127.0.0.1:8000"
pnpm install
pnpm dev
```

Uygulamayı [`http://localhost:3000`](http://localhost:3000) adresinde açın. Python servisinin hazır olduğunu `http://127.0.0.1:8000/health` adresinde `{"ok":true}` yanıtını görerek doğrulayabilirsiniz.

> Yerel geliştirmede `DATABASE_URL` için gerçek erişim bilgilerinizi kullanın; bu değerleri kaynak koduna veya Git'e eklemeyin.

<a id="dagitim"></a>
## ☁️ Dağıtım

Python servisi ve Next.js uygulaması ayrı ortamlarda çalışır. Dağıtımdan önce üretim veritabanının yedeğini alın.

### Python servisi

Render gibi bir Python web servisinde GitHub deposunun `main` dalını bağlayın:

| Ayar | Değer |
| --- | --- |
| Root directory | `python_service` |
| Build command | `pip install -r requirements.txt` |
| Start command | `uvicorn main:app --host 0.0.0.0 --port $PORT` |
| Health check path | `/health` |

### Vercel

Vercel proje ayarlarında aşağıdaki ortam değişkenlerini tanımlayın. Gizli değerleri `NEXT_PUBLIC_` değişkenlerine koymayın.

| Değişken | Ortam | Açıklama |
| --- | --- | --- |
| `PYTHON_API_URL` | Vercel | Python servisinin HTTPS taban adresi; `/health` veya sondaki `/` olmadan |
| `CRON_SECRET` | Vercel ve Python | Vercel Cron isteğini doğrulamak için her iki tarafta aynı güçlü gizli değer |
| `DATABASE_URL` | Python | Mevcut PostgreSQL bağlantı adresi |
| `APP_BASE_URL` | Python | Herkese açık uygulama adresi; CSRF origin ve parola sıfırlama kontrollerinde kullanılır |
| `COOKIE_SECURE` | Python | Üretimde `true` olmalı |
| `GMAIL_USER`, `GMAIL_APP_PASSWORD` | Python, isteğe bağlı | Parola sıfırlama e-postaları için Gmail SMTP kimlik bilgileri |
| `SMTP_HOST`, `SMTP_PORT` | Python, isteğe bağlı | SMTP ayarları; varsayılan sunucu `smtp.gmail.com:465` |
| `PYTHON_API_SECRET` | Python, gerekiyorsa | Eski dahili API proxy akışları için sunucu tarafı ortak sır |

`CRON_SECRET` üretmek için:

```bash
python -c "import secrets; print(secrets.token_urlsafe(48))"
```

Python servisi başlangıçta veritabanı migration'larını uygular. `000_auth_schema.sql` mevcut hesapları silmez veya değiştirmez. Günlük teslimat kontrolü `05:00 UTC` saatinde çalışır. Render'ın ücretsiz servisi boşta kaldığında uykuya geçebilir; ilk isteğin yanıtı bu nedenle gecikebilir.

Daha ayrıntılı ortam değişkenleri ve güvenlik notları için [Python servis dağıtım kılavuzuna](docs/python-backend.md) bakın.

## 🧪 Testler

Python servis testlerini çalıştırmak için:

```powershell
cd python_service
pip install -r requirements.txt
python -m unittest
```

## 🔐 Güvenlik ve veri

- Parolalar düz metin olarak saklanmaz; oturum çerezleri `HttpOnly` ve `SameSite=Lax` olarak ayarlanır.
- CSRF ve origin kontrolleri tarayıcıdan gelen yazma isteklerini korur.
- Müşteri, işlem, sipariş ve rapor sorguları oturum açmış kullanıcının kimliğiyle sınırlandırılır.
- Veritabanı ve e-posta sırlarını yalnızca sunucu ortam değişkenlerinde tutun; Git'e eklemeyin.
- Demo bildirimleri gerçek SMS/WhatsApp gönderimi yapmaz.

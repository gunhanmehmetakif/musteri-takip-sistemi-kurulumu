# Müşteri360

Müşteri360, müşteri kayıtlarını, alışveriş geçmişini ve siparişleri tek yerden takip etmek için geliştirilmiş bir web uygulamasıdır. Kullanıcı arayüzü, kimlik doğrulama ve iş mantığı Python/FastAPI ile; PostgreSQL veritabanı üzerinde çalışır. Next.js/Vercel, uygulamanın herkese açık adresini ve Python servisine ters proxy'yi sağlar.

**Canlı uygulama:** [musteri-takip-sistemi-kurulumu.vercel.app](https://musteri-takip-sistemi-kurulumu.vercel.app/)

## Özellikler

- E-posta ve parola ile hesap oluşturma ve giriş yapma
- Müşteri ekleme, düzenleme, arama ve silme
- CSV ile müşteri aktarma
- Müşteri alışveriş, iade ve değişim geçmişini görüntüleme
- Sipariş oluşturma ve sipariş durumunu takip etme
- Sipariş için tahmini teslimat süresi belirleme ve teslimat tarihini gösterme
- Durum ve tahmini teslimat tarihine göre hazır sipariş mesajları; gecikmede özür ve 1-3 iş günü teslimat şablonu
- Sipariş durum değişikliğinde demo bildirim kaydı oluşturma
- Aylık sipariş raporları ve müşteri gruplarına göre analiz
- Geciken siparişleri günlük kontrol etme ve demo bildirim kaydı tutma
- SMS ve WhatsApp bağlantılarını kullanıcının cihazında açma

> **Mesajlaşma notu:** Demo bildirimleri gerçek SMS göndermez. SMS veya WhatsApp bağlantıları kullanıcının kendi mesaj uygulamasını açar; gönderimi kullanıcı başlatır.

## Mimari

- **Python/FastAPI:** Sunucu tarafında HTML arayüzü, giriş/kayıt/şifre sıfırlama, müşteri ve sipariş işlemleri, raporlar
- **Next.js/Vercel:** Genel uygulama adresi, Python servisine ters proxy ve günlük cron tetikleyicisi
- **PostgreSQL:** Mevcut Better Auth hesapları, müşteri/sipariş verileri ve Python oturumları

Mevcut hesaplar, parolalar ve kullanıcı kimlikleri veritabanında korunur. Python, Better Auth uyumlu parola karmalarını doğrular; geçişten sonra kullanıcıların yeniden giriş yapması gerekir. Python servisi, başlangıçta `python_service/migrations/` altındaki idempotent SQL geçişlerini sırayla çalıştırır.

## Gereksinimler

- Node.js ve pnpm (Vercel/Next.js proxy'sini yerel çalıştırmak için)
- Python 3.11 veya üzeri
- PostgreSQL veritabanı

## Yerel geliştirme

Önce depoyu klonlayıp bağımlılıkları yükleyin:

```bash
git clone https://github.com/ndonmez0922-gif/musteri-takip-sistemi-kurulumu.git
cd musteri-takip-sistemi-kurulumu
pnpm install
```

Python servisine ve Next.js proxy'sine aynı PostgreSQL URL'sini yalnızca Python servisi için tanımlayın. Gerçek sırları kaynak dosyalara veya Git'e eklemeyin.

### Next.js

Proje kökünde `.env.local` dosyası oluşturun:

```dotenv
PYTHON_API_URL=http://127.0.0.1:8000
```

Next.js uygulamasını çalıştırın:

```bash
pnpm dev
```

Uygulama `http://localhost:3000` adresinde kullanılabilir.

### Python API

İkinci bir terminalde Python servisini çalıştırın:

```bash
cd python_service
python -m venv .venv
```

Windows PowerShell'de sanal ortamı etkinleştirip paketleri yükleyin:

```powershell
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
$env:DATABASE_URL = "postgresql://..."
$env:APP_BASE_URL = "http://localhost:3000"
$env:COOKIE_SECURE = "false"
uvicorn main:app --host 127.0.0.1 --port 8000
```

macOS/Linux'ta:

```bash
source .venv/bin/activate
pip install -r requirements.txt
export DATABASE_URL="postgresql://..."
export APP_BASE_URL="http://localhost:3000"
export COOKIE_SECURE="false"
uvicorn main:app --host 127.0.0.1 --port 8000
```

Servisin çalıştığını `http://127.0.0.1:8000/health` adresini açarak doğrulayabilirsiniz. Başarılı yanıt `{"ok":true}` olur. Uygulama ekranlarını `http://localhost:3000` adresinde açın.

## Dağıtım

Web uygulaması Vercel'de, Python uygulaması ayrı bir Python web servisi sağlayıcısında çalıştırılır. PostgreSQL bağlantı bilgisi Python servisinde tutulur.

### Python API servisi

Servis sağlayıcısında GitHub deposunun `main` dalını seçin ve aşağıdaki ayarları kullanın:

- **Root Directory:** `python_service`
- **Build Command:** `pip install -r requirements.txt`
- **Start Command:** `uvicorn main:app --host 0.0.0.0 --port $PORT`
- **Environment Variables:** `DATABASE_URL`, `APP_BASE_URL`, `COOKIE_SECURE` ve `CRON_SECRET`; parola sıfırlama e-postaları için `GMAIL_USER` ve `GMAIL_APP_PASSWORD`

Render kullanıyorsanız ücretsiz servis kullanılabilir; ancak boşta kaldığında uykuya geçer ve ilk isteğin yanıtı gecikebilir. Servis başladıktan sonra `/health` adresini açarak kontrol edin.

### Vercel

Vercel projesinin **Settings → Environment Variables** bölümünde aşağıdakileri tanımlayın:

| Değişken | Değer |
| --- | --- |
| `PYTHON_API_URL` | Python servisine ait HTTPS adresi; sonuna `/health` eklemeyin |
| `CRON_SECRET` | Günlük gecikme kontrolü isteğini doğrulamak için Python servisiyle aynı, ayrı gizli değer |

Güçlü bir `CRON_SECRET` üretmek için PowerShell veya terminalde:

```bash
python -c "import secrets; print(secrets.token_urlsafe(48))"
```

Üretilen aynı `CRON_SECRET` değerini Python servisine ve Vercel'e ekleyin. `DATABASE_URL`, Gmail kimlik bilgileri ve diğer gizli değerleri tarayıcıya açmayın; `NEXT_PUBLIC_` öneki kullanmayın. Vercel'deki `PYTHON_API_URL` Python servisinin HTTPS adresini göstermelidir. Değişkenleri kaydettikten sonra Vercel projesini yeniden dağıtın. Gecikme kontrolü her gün 05:00 UTC'de çalışır; gecikme mesajları demo kaydıdır ve gerçek SMS gönderilmez.

Üretim veritabanına ilk dağıtımdan önce yedek alın. `000_auth_schema.sql` mevcut Better Auth tablolarını silmez veya hesap verilerini değiştirmez; eksik tabloları ve Python oturum tablolarını oluşturur.

Daha ayrıntılı Python servisi dağıtım ve ortam değişkeni yönergeleri için [`docs/python-backend.md`](docs/python-backend.md) dosyasına bakın.

## Testler

Python API testleri:

```bash
cd python_service
pip install -r requirements.txt
python -m unittest
```

# Müşteri360

Müşteri360, müşteri kayıtlarını, alışveriş geçmişini ve siparişleri tek yerden takip etmek için geliştirilmiş bir web uygulamasıdır. Arayüz Next.js ile, müşteri ve sipariş iş API'si Python/FastAPI ile çalışır. Giriş ve oturum yönetimi Better Auth tarafından yapılır; tüm uygulama verileri PostgreSQL'de tutulur.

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
- SMS ve WhatsApp bağlantılarını kullanıcının cihazında açma

> **Mesajlaşma notu:** Demo bildirimleri gerçek SMS göndermez. SMS veya WhatsApp bağlantıları kullanıcının kendi mesaj uygulamasını açar; gönderimi kullanıcı başlatır.

## Mimari

- **Next.js:** Web arayüzü, Better Auth girişi ve oturum denetimi
- **Python/FastAPI:** Müşteri, işlem, sipariş ve demo bildirim API'si
- **PostgreSQL:** Better Auth ve müşteri/sipariş verilerinin ortak veritabanı

İş API'si ayrı bir Python servisi olarak barındırılır. Tarayıcı API isteklerini Next.js'e gönderir; Next.js oturumu doğrulayıp kullanıcı kimliğini ve sunucu tarafındaki ortak gizli anahtarı Python servisine iletir. Kullanıcı kimliği istemci isteğinden alınmaz. Python servisi, başlangıçta `python_service/migrations/` altındaki idempotent SQL geçişini çalıştırır.

## Gereksinimler

- Node.js ve pnpm
- Python 3.11 veya üzeri
- PostgreSQL veritabanı

## Yerel geliştirme

Önce depoyu klonlayıp bağımlılıkları yükleyin:

```bash
git clone https://github.com/ndonmez0922-gif/musteri-takip-sistemi-kurulumu.git
cd musteri-takip-sistemi-kurulumu
pnpm install
```

Uygulama ve Python API için aynı PostgreSQL veritabanını ve aynı `PYTHON_API_SECRET` değerini kullanın. Gerçek sırları kaynak dosyalara veya Git'e eklemeyin.

### Next.js

Proje kökünde `.env.local` dosyası oluşturun:

```dotenv
DATABASE_URL=postgresql://...
BETTER_AUTH_SECRET=your-better-auth-secret
PYTHON_API_URL=http://127.0.0.1:8000
PYTHON_API_SECRET=your-local-shared-secret
```

Next.js uygulamasını çalıştırın:

```bash
pnpm dev
```

Uygulama `http://localhost:3000` adresinde kullanılabilir.

### Python API

İkinci bir terminal açın:

```bash
cd python_service
python -m venv .venv
```

Windows PowerShell'de sanal ortamı etkinleştirip paketleri yükleyin:

```powershell
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
$env:DATABASE_URL = "postgresql://..."
$env:PYTHON_API_SECRET = "your-local-shared-secret"
uvicorn main:app --host 127.0.0.1 --port 8000
```

macOS/Linux'ta:

```bash
source .venv/bin/activate
pip install -r requirements.txt
export DATABASE_URL="postgresql://..."
export PYTHON_API_SECRET="your-local-shared-secret"
uvicorn main:app --host 127.0.0.1 --port 8000
```

API'nin çalıştığını `http://127.0.0.1:8000/health` adresini açarak doğrulayabilirsiniz. Başarılı yanıt `{"ok":true}` olur.

## Dağıtım

Web uygulaması Vercel'de, Python API'si ayrı bir Python web servisi sağlayıcısında çalıştırılabilir. İki servis de mevcut PostgreSQL veritabanına bağlanmalıdır.

### Python API servisi

Servis sağlayıcısında GitHub deposunun `main` dalını seçin ve aşağıdaki ayarları kullanın:

- **Root Directory:** `python_service`
- **Build Command:** `pip install -r requirements.txt`
- **Start Command:** `uvicorn main:app --host 0.0.0.0 --port $PORT`
- **Environment Variables:** `DATABASE_URL` ve `PYTHON_API_SECRET`

Render kullanıyorsanız ücretsiz servis kullanılabilir; ancak boşta kaldığında uykuya geçer ve ilk isteğin yanıtı gecikebilir. Servis başladıktan sonra `/health` adresini açarak kontrol edin.

### Vercel

Vercel projesinin **Settings → Environment Variables** bölümünde aşağıdakileri tanımlayın:

| Değişken | Değer |
| --- | --- |
| `DATABASE_URL` | Better Auth'ın kullandığı PostgreSQL bağlantı adresi |
| `BETTER_AUTH_SECRET` | Better Auth için güçlü, gizli değer |
| `PYTHON_API_URL` | Python servisine ait HTTPS adresi; sonuna `/health` eklemeyin |
| `PYTHON_API_SECRET` | Python servisinde tanımlanan değerle aynı ortak gizli anahtar |

`PYTHON_API_SECRET` için rastgele bir değer üretmek üzere PowerShell veya terminalde şu komutu çalıştırabilirsiniz:

```bash
python -c "import secrets; print(secrets.token_urlsafe(48))"
```

Komutun ürettiği değeri hem Python servisine hem Vercel'e girin. `DATABASE_URL` ve `BETTER_AUTH_SECRET` gibi değerleri tarayıcıya açmayın; `NEXT_PUBLIC_` öneki kullanmayın. Değişkenleri kaydettikten sonra Vercel projesini yeniden dağıtın.

Üretim veritabanına ilk dağıtımdan önce yedek alın. Better Auth tabloları oluşturulmadan Python API geçişi başlatılmamalıdır.

Daha ayrıntılı Python servisi dağıtım ve ortam değişkeni yönergeleri için [`docs/python-backend.md`](docs/python-backend.md) dosyasına bakın.

## Testler

Python API testleri:

```bash
cd python_service
pip install -r requirements.txt
python -m unittest
```

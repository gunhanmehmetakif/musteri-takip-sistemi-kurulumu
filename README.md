<div align="center">

<h1>Müşteri360</h1>

<p><strong>Müşteri, sipariş ve teslimat takibi — tek bir çalışma alanında.</strong></p>

<p>
  <a href="https://musteri-takip-sistemi-kurulumu.vercel.app/"><img alt="Canlı uygulamayı aç" src="https://img.shields.io/badge/Canl%C4%B1%20Uygulama-A%C3%A7-3569e8?style=for-the-badge"></a>
  <img alt="Vercel" src="https://img.shields.io/badge/Vercel-Python-111827?style=for-the-badge&logo=vercel&logoColor=white">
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
    U["Kullanıcı tarayıcısı"] -->|"HTTPS"| V["Vercel · FastAPI<br/>Arayüz, oturum ve iş mantığı"]
    V -->|"Kullanıcı kapsamlı sorgular"| DB[("PostgreSQL · Neon<br/>CRM ve hesap verileri")]
    C["Vercel Cron<br/>Her gün 05:00 UTC"] -->|"Gecikme kontrolü"| V
```

- **FastAPI / Vercel:** Arayüzü, kimlik doğrulamayı, müşteri/sipariş işlemlerini, raporları ve günlük gecikme kontrolünü tek bir Vercel Python fonksiyonu olarak sunar. Ayrı bir sunucu (Render vb.) ya da Next.js ara katmanı gerekmez.
- **PostgreSQL:** Hesap, müşteri, işlem, sipariş ve bildirim verilerinin kaynağıdır. Neon'un havuzlu (`-pooler`) bağlantı adresi önerilir.

Kod yapısı (`python_service/`):

| Klasör / dosya | Görev |
| --- | --- |
| `main.py` | Uygulamayı kurar, router'ları bağlar |
| `config.py`, `db.py`, `security.py`, `validation.py`, `templating.py` | Ayarlar, veritabanı, oturum/CSRF/parola, doğrulama, şablon yardımcıları |
| `services/` | İş mantığı (müşteri, sipariş, rapor, mesaj, gecikme uyarısı) |
| `routers/` | HTML sayfaları, form uçları ve JSON API |
| `migrate.py`, `migrations/` | Veritabanı şemasını kuran/güncelleyen komut ve sıralı, idempotent SQL dosyaları |

Kök dizindeki `index.py`, Vercel'in FastAPI giriş noktasıdır. Better Auth döneminden kalan hesaplar aynı veritabanında korunur; Python servisi Better Auth uyumlu parola karmalarını doğrular.

## 🧰 Teknoloji yığını

| Katman | Teknoloji |
| --- | --- |
| Barındırma | Vercel (Python fonksiyonu) |
| Uygulama ve API | Python 3.12+, FastAPI, Jinja2 |
| Veritabanı | PostgreSQL (Neon), Psycopg 3 |
| Oturum ve parola | PostgreSQL oturumları, Better Auth uyumlu scrypt |
| Zamanlanmış görev | Vercel Cron |

<a id="yerel-kurulum"></a>
## 🚀 Yerel kurulum

### Gereksinimler

- Python 3.12 veya üzeri
- Erişilebilen bir PostgreSQL veritabanı (yerelde örneğin `docker run -d -p 5432:5432 -e POSTGRES_PASSWORD=... postgres:17`)

```powershell
git clone https://github.com/ndonmez0922-gif/musteri-takip-sistemi-kurulumu.git
cd musteri-takip-sistemi-kurulumu
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
$env:DATABASE_URL = "postgresql://KULLANICI:SIFRE@HOST:5432/VERITABANI"
$env:APP_BASE_URL = "http://127.0.0.1:8000"
$env:COOKIE_SECURE = "false"
python python_service/migrate.py
uvicorn index:app --host 127.0.0.1 --port 8000
```

macOS/Linux'ta sanal ortamı `source .venv/bin/activate` ile etkinleştirin ve değişkenleri `export DEGISKEN="değer"` biçiminde tanımlayın.

Uygulamayı [`http://127.0.0.1:8000`](http://127.0.0.1:8000) adresinde açın (`APP_BASE_URL` ile aynı adres olmalı; CSRF kontrolü buna bakar). `/health` adresi `{"ok":true}` döner.

> `DATABASE_URL` gibi erişim bilgilerini kaynak koduna veya Git'e eklemeyin.

<a id="dagitim"></a>
## ☁️ Dağıtım (Vercel)

1. Üretim veritabanının yedeğini alın.
2. Vercel'de depoyu içe aktarın. Framework ayarı **Other / otomatik** kalabilir; Vercel kökteki `index.py` içindeki FastAPI `app` nesnesini ve `requirements.txt`'yi kendisi bulur. `vercel.json` içindeki build komutu her yayında `python_service/migrate.py`'yi çalıştırır.
3. Veritabanını bağlayın (Vercel **Storage → Neon → Connect Project**) ya da `DATABASE_URL`'i elle girin.
4. Ortam değişkenlerini tanımlayın:

| Değişken | Gerekli | Açıklama |
| --- | --- | --- |
| `DATABASE_URL` | Evet | PostgreSQL bağlantı adresi (Neon bağlantısı bunu kendisi ekler) |
| `APP_BASE_URL` | Evet | Herkese açık adres, ör. `https://proje.vercel.app`; CSRF origin ve parola sıfırlama bağlantıları için. Birden fazla adres virgülle ayrılabilir |
| `COOKIE_SECURE` | Evet | `true` |
| `CRON_SECRET` | Evet | Güçlü rastgele değer; Vercel Cron bunu `Authorization` başlığında kendisi gönderir |
| `GMAIL_USER`, `GMAIL_APP_PASSWORD` | İsteğe bağlı | Parola sıfırlama e-postaları için Gmail SMTP bilgileri |
| `SMTP_HOST`, `SMTP_PORT` | İsteğe bağlı | Varsayılan `smtp.gmail.com:465` |
| `PYTHON_API_SECRET` | Gerekiyorsa | Eski dahili API (`X-Internal-Token`) için ortak sır |

`CRON_SECRET` üretmek için: `python -c "import secrets; print(secrets.token_urlsafe(48))"`

5. Yayınlayın. Veritabanı şeması build sırasında kendiliğinden kurulur/güncellenir (`vercel.json` → `buildCommand`); uygulama açılışında migration çalışmaz. Migration başarısız olursa yayın da durur, bozuk sürüm canlıya çıkmaz. Gerekirse elle de çalıştırılabilir:

```powershell
$env:DATABASE_URL = "..."
python python_service/migrate.py
```

Komut idempotenttir; mevcut hesapları ve verileri silmez. Günlük teslimat kontrolü Vercel Cron ile `05:00–05:59 UTC` arasında çalışır (ücretsiz planda günde bir kez) ve süresi dolmuş oturumları da temizler.

Daha ayrıntılı notlar için [Python servis kılavuzuna](docs/python-backend.md) bakın.

## 🧪 Testler

Python servis testlerini çalıştırmak için:

```powershell
pip install -r requirements.txt
cd python_service
python -m unittest
```

## 🔐 Güvenlik ve veri

- Parolalar düz metin olarak saklanmaz; oturum çerezleri `HttpOnly` ve `SameSite=Lax` olarak ayarlanır.
- CSRF ve origin kontrolleri tarayıcıdan gelen yazma isteklerini korur.
- Müşteri, işlem, sipariş ve rapor sorguları oturum açmış kullanıcının kimliğiyle sınırlandırılır.
- Veritabanı ve e-posta sırlarını yalnızca sunucu ortam değişkenlerinde tutun; Git'e eklemeyin.
- Demo bildirimleri gerçek SMS/WhatsApp gönderimi yapmaz.

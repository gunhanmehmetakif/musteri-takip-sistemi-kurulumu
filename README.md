Müşteri Takip Sistemi (Müşteri360)

Müşterilerin alışveriş sıklığını, verdiği siparişleri ve cirosunu tek yerden görmek için geliştirilmiş basit bir müşteri takip (CRM) uygulaması.

Canlı sürüm: https://musteri-takip-sistemi-kurulumu.vercel.app/

Projenin amacı

İşletmeler için şu soruların cevabını kolaylaştırmak:

Hangi müşteri ne kadar sipariş verdi?
Toplam sipariş sayısı ve ciro ne kadar?
Bekleyen gönderiler hangileri?
Bir müşteriyle en son ne konuşuldu?

Her müşteri için siparişler, tutarlar ve iletişim notları kaydedilir; özet panelinde toplam müşteri, sipariş, gelir ve bekleyen gönderi sayısı görülür.

Özellikler
Müşteri ekleme (ad, telefon, e-posta, adres); aynı telefon veya e-posta ile tekrar kayıt engellenir
Müşteri arama ve sıralama
Sipariş kaydı (tutar, durum, takip numarası, not)
İletişim notu kaydı
SMS bilgilendirme kaydı (gerçek SMS gönderilmez, kayıt sms_logs tablosuna yazılır)
Özet panel: toplam müşteri, sipariş, gelir, bekleyen gönderi
Müşteri detayı: siparişler, iletişim kayıtları ve SMS kayıtları
Yayındaki sürümde e-posta ve şifre ile giriş; müşteri verileri hesaba özel saklanır
Kullanılan teknolojiler
Katman	Teknoloji
Arayüz	HTML, CSS, JavaScript
Sunucu (seçenek 1)	Node.js, Express
Sunucu (seçenek 2)	Python, Flask
Veritabanı	SQLite
Yayın	Vercel

Aynı API iki farklı sunucuyla sunulabilir. İkisi aynı anda değil, biri ya da diğeri çalıştırılır.

Proje yapısı
text
musteri-takip-sistemi/
├── server.js            # Node.js / Express sunucusu
├── server.py            # Python / Flask sunucusu
├── package.json
├── requirements.txt     # Flask
├── data/                # SQLite veritabanı (customer_tracker.db)
└── public/
    ├── index.html       # Sayfa yapısı ve formlar
    ├── app.js           # Tarayıcı tarafı etkileşimler (fetch ile API çağrıları)
    └── styles.css       # Görünüm
Kurulum ve çalıştırma
Node.js sunucusu
bash
npm install
npm start

Varsayılan adres: http://localhost:3000 (PORT ortam değişkeniyle değiştirilebilir).

Python (Flask) sunucusu
powershell
py -m pip install -r requirements.txt
py server.py

sqlite3 modülü Python ile birlikte geldiği için ayrıca kurulmaz. Sunucu başlayınca terminalde yazan adresi tarayıcıda aç.

Veritabanı dosyası ilk çalıştırmada data/customer_tracker.db olarak oluşturulur.

API adresleri
Yöntem	Adres	Görevi
GET	/api/health	Sunucu ve veritabanı çalışıyor mu
GET	/api/summary	Toplam müşteri, sipariş, gelir, bekleyen gönderi ve en iyi beş müşteri
GET	/api/customers	Müşteri listesi (arama ve sıralama ile)
GET	/api/customers/:id	Müşteri detayı, siparişler, iletişim ve SMS kayıtları
POST	/api/customers	Yeni müşteri ekler
POST	/api/orders	Müşteri için sipariş kaydeder
POST	/api/communications	İletişim notu kaydeder
POST	/api/sms/send	SMS kaydı oluşturur (gerçek gönderim yok)

GET veri okumak, POST yeni kayıt göndermek için kullanılır.

Veritabanı tabloları
Tablo	İçeriği
customers	Ad, telefon, e-posta, adres, kayıt tarihi (telefon ve e-posta benzersiz)
orders	Müşteri, tutar, durum, takip numarası, not
communications	Müşteriyle yapılan görüşme ve iletişim notları
sms_logs	SMS mesajı, durumu, gönderim zamanı
Güvenlik notları
Gelen veriler hem tarayıcıda (HTML kontrolleri) hem sunucuda doğrulanır.
SQL sorgularında ? parametreleri kullanılır; kullanıcı girdisi sorguya doğrudan eklenmez.
Sıralamada yalnızca izin verilen alanlar kabul edilir.
Bilinen sınırlar
SMS özelliği örnek niteliğindedir; gerçek bir SMS sağlayıcısına bağlı değildir.
Temel olarak kayıt oluşturma ve okuma vardır; güncelleme ve silme uç noktaları yoktur.
/api/summary en iyi beş müşteriyi hesaplar, ancak arayüz şu an yalnızca dört özet kartını gösterir.
Geliştirme önerileri
Müşteri başına sipariş sıklığını gösteren bir rapor (sipariş tarihleri kaydedilirse)
En iyi müşteriler listesini arayüzde gösterme
Müşteri ve sipariş güncelleme/silme
Arayüzde innerHTML yerine güvenli DOM yöntemleri kullanma
SQLite'ta PRAGMA foreign_keys = ON ile yabancı anahtar denetimi
Gerçek SMS sağlayıcısı entegrasyonu

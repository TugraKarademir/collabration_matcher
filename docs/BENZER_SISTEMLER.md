# Benzer sistemlerin incelenmesi (tersine mühendislik notları)

Bu belge, Türkiye'de ve AB'de akademik işbirliği / uzman bulma amacıyla kullanılan
platformların **işlevsel olarak** incelenmesini ve bu projeye hangi fikirlerin
aktarıldığını özetler. (Kaynak kodlarına erişim yoktur; inceleme herkese açık
duyurular, kullanım kılavuzları ve arayüz akışları üzerinden yapılmıştır.)

## İncelenen örnekler

| Platform | Ne yapıyor | Bu projeye aktarılan fikir |
|---|---|---|
| **Akademik Küme Platformu** (Selçuk Üniv., e-ardek.selcuk.edu.tr, 2026) | Akademisyenlerin uzmanlık alanlarına göre birbirleriyle eşleşmesi; diğer üniversitelere de açıldı. | Profilde “uzmanlık alanlarım” alanı ve panelde **uzmanlığa uygun ilan önerileri**. |
| **EU Funding & Tenders Portal – Partner Search** | Araştırmacı “expertise request / offer” ilanı yayınlar; anahtar kelimeyle kısmi eşleşmeli arama; profil üzerinden iletişim. | İlan = *uzmanlık talebi*; **anahtar kelime** alanı ve tam/kısmi metin araması; ilanda doğrudan iletişim düğmesi. |
| **Hacettepe Research Portal** (Elsevier Pure) | Araştırma çıktıları ve uzman profillerinin görünürlüğü. | İlan sahibinde **akademik profil bağlantısı** (YÖK Akademik / Scholar / ORCID). |
| **Selçuk dijital veri izleme (YÖKSİS tabanlı)** | Akademisyen, makale, bildiri, proje ve patentte birlikte arama. | Çalışma türleri: makale, proje, bildiri, kitap, patent, sanayi işbirliği, etkinlik. Tür ve birim filtresi. |
| **İTÜ SANALTTO / TTO platformları** | Üniversite–sanayi işbirliği ilanları, süreli çağrılar. | **Süreli yayın** (30 gün) + **arşiv**; “Üniversite-Sanayi” türü; kurum dışı başvuru seçeneği. |
| **Uzman öneri sistemi** (DergiPark’ta yayımlanan akademik çalışma) | Yayın ve ortak yazarlık verisiyle anahtar kelime puanlı uzman önerisi. | Gelecek sürüm önerisi: YÖKSİS/ORCID’den yayın çekip otomatik uzmanlık etiketi. |

## Çıkarılan ortak örüntüler → uygulamadaki karşılıkları

1. **Herkese açık vitrin + girişli yönetim paneli** → `/` ve `/arsiv/` girişsiz; `/panel/` kurumsal giriş.
2. **Talebin yapılandırılması** (ne aranıyor, ne bekleniyor, hedef çağrı/dergi, son tarih) → İlan formu alanları.
3. **Yaşam döngüsü**: Taslak → Yayında → (Uzman bulundu | Süresi doldu | Kaldırıldı).
4. **Görünürlük süresi** → `ILAN_YAYIN_SURESI_GUN=30`, saatlik zamanlayıcı + sorgu düzeyinde süre kontrolü.
5. **Başarı hikâyesi** → “Uzman bulundu” notu arşiv sayfasında görünür (platformun işe yaradığını gösterir).
6. **KVKK** → telefon numarası yalnızca ilan sahibi isterse gösterilir; aydınlatma metni sayfası.

## Gelecek sürüm önerileri
- Uygulama içi “İlgileniyorum” formu (e-posta adresi gizli kalır, mesaj ilan sahibine iletilir).
- Süre uzatma (bitime 3 gün kala e-posta hatırlatması zaten var: `ilanlari_sonlandir --hatirlat`).
- YÖKSİS / ORCID entegrasyonu ile profil alanlarının otomatik doldurulması.
- Yönetici için istatistik sayfası (fakülte bazında ilan / eşleşme sayıları).

## Kaynaklar
- Akademik Küme Platformu daveti: https://sbe.erciyes.edu.tr/EditorUpload/Files/akademik-kume-platformu-daveti.pdf
- Anadolu Üniv. duyurusu: https://anadolu.edu.tr/kurum-disi-duyurular/akademik-kume-platformu-1785137569
- EU F&T Portal – Find partners: https://webgate.ec.europa.eu/funding-tenders-opportunities/display/IT/Find+partners
- Hacettepe Research Portal: https://gazete.hacettepe.edu.tr/en/news_detail/hacettepe_research_portal_is_now_available-864
- Selçuk dijital veri izleme: https://dijital.selcuk.edu.tr/
- İTÜ SANALTTO: https://haber.itu.edu.tr/en/newsdetail/2024/04/19/itu-sanaltto-breathes-new-life-into-the-university-industry-collaboration-ecosystem
- Uzman öneri sistemi çalışması: https://dergipark.org.tr/tr/pub/tdfd/article/1397626

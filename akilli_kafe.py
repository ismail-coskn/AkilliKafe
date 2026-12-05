#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
============================
 AKILLI KAFE SİSTEMİ  
============================
 Katmanlar:
   1) Veri Katmanı      : DatabaseManager, RAGManager
   2) Yapay Zeka        : LLMClient (Ollama), OkumaAraclari (salt okunur)
   3) İş Mantığı        : İndirim, Ödeme, Sipariş, Rezervasyon, Fatura/Tedarik
   4) İnsan Katmanı     : OnayYoneticisi (yönetici onay kuyruğu)
   5) Workflow          : Stok kontrol, talep tahmini, günlük rapor
   6) Ajan Katmanı      : CafeAgent (sohbetle sipariş/rezervasyon)
   7) Arayüz            : Müşteri ve personel menüleri

 Yapay zeka:   pip install ollama  +  ollama pull llama3.1   (isteğe bağlı)
==========================================================================
"""

import json
import os
import random
import re
import sqlite3
import string
import shutil
import hashlib
import hmac
from getpass import getpass
from datetime import datetime, timedelta

try:
    import ollama
except ImportError:
    ollama = None


# ======================
# GENEL AYARLAR
#=======================
DB_ADI = os.environ.get("KAFE_DB", "kafe1.db")
KURAL_DOSYASI = "kafe_kurallari.txt"
LLM_MODEL = "llama3.1"

SIPARIS_LIMIT = 1000.0          # Bu tutar ve üzeri sipariş yönetici onayına düşer
FATURA_LIMIT = 5000.0           # Bu tutar ve üzeri fatura yönetici onayına düşer
REZERVASYON_KISI_LIMIT = 6      # Bu kişi sayısı ve üzeri yönetici onayı gerekir
SAATLIK_MASA_UCRETI = 300.0
KRITIK_STOK = 50
SADAKAT_ESIGI = 10
MASA_SAYISI = 20              # 10 kahveye 1 bedava

KAHVELER = {"Espresso", "Latte", "Cappuccino", "Americano", "Mocha",
            "Ice Latte", "Ice Mocha", "Ice Americano"}
TATLILAR = {"Cheesecake", "Brownie", "Tiramisu", "Kurabiyeler",
            "Pasta Dilimleri", "Kruvasan"}

ODEME_YONTEMLERI = {"1": "Nakit", "2": "Kredi Kartı", "3": "Mobil Ödeme"}


# ===============================
# YARDIMCI FONKSİYONLAR
# ===============================
def simdi_str():
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def para(x):
    return f"{float(x):.2f} TL"


def rastgele_no(uzunluk=10):
    return "".join(random.choices(string.digits, k=uzunluk))


def sifre_hashle(parola, salt=None):
    """Personel parolasını PBKDF2-SHA256 ile güvenli biçimde saklar."""
    salt = salt or os.urandom(16).hex()
    ozet = hashlib.pbkdf2_hmac("sha256", parola.encode("utf-8"),
                               bytes.fromhex(salt), 260000).hex()
    return f"pbkdf2_sha256$260000${salt}${ozet}"


def sifre_dogrula(kayitli, girilen):
    """Hash'li parolaları doğrular; eski düz metin kayıtları da geçiş için destekler."""
    if kayitli.startswith("pbkdf2_sha256$"):
        try:
            _, iterasyon, salt, beklenen = kayitli.split("$", 3)
            hesaplanan = hashlib.pbkdf2_hmac(
                "sha256", girilen.encode("utf-8"), bytes.fromhex(salt), int(iterasyon)
            ).hex()
            return hmac.compare_digest(hesaplanan, beklenen)
        except (ValueError, TypeError):
            return False
    return hmac.compare_digest(kayitli, girilen)


def personel_dogrula(db, kullanici_adi, parola, rol=None):
    """Personeli doğrular ve başarılı eski düz metin girişini otomatik hash'e taşır."""
    kayit = db.fetch_one("SELECT * FROM personel WHERE kullanici_adi = ?", (kullanici_adi,))
    if not kayit or (rol and kayit["rol"] != rol):
        return None
    if not sifre_dogrula(kayit["sifre"], parola):
        return None
    if not kayit["sifre"].startswith("pbkdf2_sha256$"):
        db.execute_query("UPDATE personel SET sifre = ? WHERE id = ?",
                         (sifre_hashle(parola), kayit["id"]))
        kayit = db.fetch_one("SELECT * FROM personel WHERE id = ?", (kayit["id"],))
    return kayit


def girdi(soru):
    return input(soru).strip()


def iptal_mi(c):
    return c.lower() in ("q", "iptal")


def metin_iste(soru):
    while True:
        c = girdi(f"{soru} ")
        if iptal_mi(c):
            return None
        if c:
            return c
        print("Boş bırakılamaz. (iptal için: iptal)")


def sayi_iste(soru, tam=False, alt=None, ust=None):
    while True:
        c = girdi(f"{soru} ")
        if iptal_mi(c):
            return None
        try:
            d = int(c) if tam else float(c.replace(",", "."))
        except ValueError:
            print("Geçerli bir sayı gir. (iptal için: iptal)")
            continue
        if alt is not None and d < alt:
            print(f"En az {alt} olmalı.")
            continue
        if ust is not None and d > ust:
            print(f"En fazla {ust} olmalı.")
            continue
        return d


def evet_hayir(soru):
    while True:
        c = girdi(f"{soru} (e/h): ").lower()
        if c in ("e", "evet"):
            return True
        if c in ("h", "hayır", "hayir"):
            return False
        print("Lütfen e veya h yaz.")


def tarih_normalize(tarih):
    """GG.AA.YYYY / YYYY-MM-DD / bugün / yarın -> YYYY-MM-DD (anlaşılmazsa None)."""
    if not tarih:
        return datetime.now().strftime("%Y-%m-%d")
    t = str(tarih).strip().lower()
    if t in ("bugün", "bugun"):
        return datetime.now().strftime("%Y-%m-%d")
    if t in ("yarın", "yarin"):
        return (datetime.now() + timedelta(days=1)).strftime("%Y-%m-%d")
    for fmt in ("%d.%m.%Y", "%d/%m/%Y", "%Y-%m-%d", "%d-%m-%Y"):
        try:
            return datetime.strptime(t, fmt).strftime("%Y-%m-%d")
        except ValueError:
            continue
    return None


def dakika(saat):
    s = datetime.strptime(saat.strip(), "%H:%M")
    return s.hour * 60 + s.minute


def tarih_iste(soru):
    while True:
        c = girdi(f"{soru} ")
        if iptal_mi(c):
            return None
        gun = tarih_normalize(c)
        if gun:
            return gun
        print("Tarih anlaşılmadı. Örnek: 20.11.2026 (bugün / yarın da yazabilirsin)")


def saat_iste(soru):
    while True:
        c = girdi(f"{soru} ")
        if iptal_mi(c):
            return None
        try:
            dakika(c)
            return datetime.strptime(c, "%H:%M").strftime("%H:%M")
        except ValueError:
            print("Saat anlaşılmadı. Örnek: 08:00 veya 10:30")


def kategori_bul(ad):
    if ad in KAHVELER:
        return "kahve"
    if ad in TATLILAR:
        return "tatli"
    return "icecek"


# =================================
# 1) VERİ KATMANI: VERİTABANI
# =================================
class DatabaseManager:
    """SQLite bağlantısı, tablolar, örnek veriler ve temel sorgu fonksiyonları."""

    def __init__(self, db_name=DB_ADI):
        self.db_name = db_name
        self.connection = sqlite3.connect(db_name)
        self.connection.row_factory = sqlite3.Row
        self.cursor = self.connection.cursor()
        self._create_tables()
        self._migrate()
        self._seed_initial_data()

    # ---- bağlantılar ----
    def get_read_only_connection(self):
        """Yapay zeka için SADECE OKUMA yetkili bağlantı."""
        conn = sqlite3.connect(f"file:{self.db_name}?mode=ro", uri=True)
        conn.row_factory = sqlite3.Row
        return conn

    # ---- tablolar ----
    def _create_tables(self):
        c = self.cursor
        c.execute("""CREATE TABLE IF NOT EXISTS urunler (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            ad TEXT NOT NULL UNIQUE,
            fiyat REAL NOT NULL,
            stok INTEGER NOT NULL DEFAULT 0)""")
        c.execute("""CREATE TABLE IF NOT EXISTS musteriler (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            ad TEXT NOT NULL,
            soyad TEXT NOT NULL,
            telefon TEXT,
            sadakat_puani INTEGER NOT NULL DEFAULT 0,
            kayit_tarihi TEXT NOT NULL)""")
        c.execute("""CREATE TABLE IF NOT EXISTS personel (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            kullanici_adi TEXT NOT NULL UNIQUE,
            sifre TEXT NOT NULL,
            rol TEXT NOT NULL DEFAULT 'personel',
            ad TEXT NOT NULL,
            soyad TEXT NOT NULL)""")
        c.execute("""CREATE TABLE IF NOT EXISTS siparisler (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            urun_id INTEGER,
            adet INTEGER NOT NULL,
            toplam_tutar REAL NOT NULL,
            tarih TEXT NOT NULL,
            musteri_id INTEGER,
            personel_id INTEGER,
            odeme_yontemi TEXT,
            siparis_no TEXT,
            FOREIGN KEY (urun_id) REFERENCES urunler(id),
            FOREIGN KEY (musteri_id) REFERENCES musteriler(id),
            FOREIGN KEY (personel_id) REFERENCES personel(id))""")
        c.execute("""CREATE TABLE IF NOT EXISTS rezervasyonlar (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            musteri_adi TEXT NOT NULL,
            masa_no INTEGER NOT NULL,
            kisi_sayisi INTEGER NOT NULL,
            tarih_saat TEXT NOT NULL,
            musteri_id INTEGER,
            personel_id INTEGER,
            ucret REAL NOT NULL DEFAULT 0,
            odeme_yontemi TEXT,
            FOREIGN KEY (musteri_id) REFERENCES musteriler(id),
            FOREIGN KEY (personel_id) REFERENCES personel(id))""")
        c.execute("""CREATE TABLE IF NOT EXISTS faturalar (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            musteri_adi TEXT NOT NULL,
            tutar REAL NOT NULL,
            aciklama TEXT,
            tarih TEXT NOT NULL,
            personel_id INTEGER,
            FOREIGN KEY (personel_id) REFERENCES personel(id))""")
        c.execute("""CREATE TABLE IF NOT EXISTS gider_pusulasi (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            aciklama TEXT NOT NULL,
            tutar REAL NOT NULL,
            tarih TEXT NOT NULL)""")
        c.execute("""CREATE TABLE IF NOT EXISTS onay_kuyrugu (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            islem_tipi TEXT NOT NULL,
            detaylar_json TEXT NOT NULL,
            tarih TEXT NOT NULL)""")
        c.execute("""CREATE TABLE IF NOT EXISTS masalar (
            masa_no INTEGER PRIMARY KEY, kapasite INTEGER NOT NULL)""")
        c.execute("""CREATE TABLE IF NOT EXISTS islem_log (
            id INTEGER PRIMARY KEY AUTOINCREMENT, kullanici TEXT, islem TEXT, detay TEXT, tarih TEXT)""")
        c.execute("""CREATE TABLE IF NOT EXISTS kasa_kapanis (
            id INTEGER PRIMARY KEY AUTOINCREMENT, tarih TEXT, nakit REAL, kart REAL, mobil REAL,
            sayilan REAL, beklenen REAL, fark REAL, personel TEXT)""")
        for no in range(1, MASA_SAYISI + 1):
            c.execute("INSERT OR IGNORE INTO masalar (masa_no, kapasite) VALUES (?, ?)",
                      (no, 2 if no <= 10 else (4 if no <= 17 else 6)))
        self.connection.commit()

    def _kolon_ekle(self, tablo, kolon, tanim):
        mevcut = [k["name"] for k in self.fetch_all(f"PRAGMA table_info({tablo})")]
        if kolon not in mevcut:
            self.execute_query(f"ALTER TABLE {tablo} ADD COLUMN {kolon} {tanim}")

    def _migrate(self):
        """Eski sürümden kalan veritabanlarına yeni sütunları ekler."""
        self._kolon_ekle("siparisler", "odeme_yontemi", "TEXT")
        self._kolon_ekle("siparisler", "siparis_no", "TEXT")
        self._kolon_ekle("rezervasyonlar", "ucret", "REAL NOT NULL DEFAULT 0")
        self._kolon_ekle("rezervasyonlar", "odeme_yontemi", "TEXT")
        for tablo, kolon, tanim in [
            ("urunler", "maliyet", "REAL NOT NULL DEFAULT 0"),
            ("urunler", "alerjenler", "TEXT DEFAULT ''"),
            ("musteriler", "dogum_tarihi", "TEXT"),
            ("musteriler", "telefon", "TEXT"),
            ("siparisler", "onaylayan", "TEXT"),
            ("siparisler", "servis_tipi", "TEXT DEFAULT 'Paket'"),
            ("siparisler", "masa_no", "INTEGER"),
            ("rezervasyonlar", "onaylayan", "TEXT"),
            ("faturalar", "onaylayan", "TEXT")]:
            self._kolon_ekle(tablo, kolon, tanim)
        # Eski personel kaydını yeni adla güncelle.
        self.execute_query("UPDATE personel SET kullanici_adi='ahmet', ad='Ahmet', soyad='Yılmaz' WHERE kullanici_adi='murat'")
        # Önceki sürümlerde düz metin tutulan parolaları veri kaybı olmadan hash'e dönüştür.
        for personel in self.fetch_all("SELECT id, sifre FROM personel"):
            if not personel["sifre"].startswith("pbkdf2_sha256$"):
                self.execute_query("UPDATE personel SET sifre=? WHERE id=?",
                                   (sifre_hashle(personel["sifre"]), personel["id"]))

    def _seed_initial_data(self):
        if self.fetch_one("SELECT COUNT(*) AS n FROM urunler")["n"] == 0:
            urunler = [
                ("Espresso", 85.0, 100), ("Latte", 110.0, 80),
                ("Cappuccino", 90.0, 75), ("Americano", 80.0, 90),
                ("Cheesecake", 210.0, 30), ("Brownie", 185.0, 40),
                ("Tiramisu", 170.0, 40), ("Kurabiyeler", 90.0, 35),
                ("Pasta Dilimleri", 140.0, 30), ("Kruvasan", 120.0, 50),
                ("Su", 30.0, 200), ("Çay", 50.0, 150),
                ("Mocha", 110.0, 80), ("Ice Latte", 150.0, 60),
                ("Ice Mocha", 140.0, 70), ("Ice Americano", 120.0, 85),
                ("Limonata", 90.0, 60),
            ]
            self.cursor.executemany(
                "INSERT INTO urunler (ad, fiyat, stok) VALUES (?, ?, ?)", urunler)
            self.connection.commit()
            print("[DB] Örnek ürünler eklendi.")
        if self.fetch_one("SELECT COUNT(*) AS n FROM personel")["n"] == 0:
            personel = [
                ("ismail", sifre_hashle("1903"), "yonetici", "İsmail", "Cuşkun"),
                ("ahmet", sifre_hashle("2222"), "personel", "Ahmet", "Yılmaz"),
            ]
            self.cursor.executemany(
                "INSERT INTO personel (kullanici_adi, sifre, rol, ad, soyad) "
                "VALUES (?, ?, ?, ?, ?)", personel)
            self.connection.commit()
            print("[DB] Personel hesapları eklendi.")

    # ---- sorgu yardımcıları ----
    def execute_query(self, query, params=None):
        try:
            self.cursor.execute(query, params or ())
            self.connection.commit()
            return self.cursor.fetchall()
        except sqlite3.IntegrityError as e:
            print(f"[Hata] Veri bütünlüğü hatası: {e}")
            return []
        except Exception as e:
            print(f"[Hata] Sorgu hatası: {e}")
            return []

    def fetch_all(self, query, params=None):
        self.cursor.execute(query, params or ())
        return self.cursor.fetchall()

    def fetch_one(self, query, params=None):
        self.cursor.execute(query, params or ())
        return self.cursor.fetchone()

    def close(self):
        if self.connection:
            self.connection.close()


# ========================
# 1b) VERİ KATMANI: RAG 
# ========================
class RAGManager:
    """Yapay zekaya bağlam olarak verilecek kural dosyasını yönetir."""

    VARSAYILAN_KURALLAR = """AKILLI KAFE SİSTEM BİLGİLERİ VE KURALLARI

[PERSONALİTE VE DAVRANIŞ]
- Sen AkıllıKafe'nin samimi, yardımsever ve bilgili dijital baristasısın.
- Müşterilere her zaman nazik, güleryüzlü (emoji kullanarak) ve Türkçe cevap ver.
- Sadece kafe ile ilgili konularda konuş, gereksiz ve alakasız konulardan kaçın.

[GENEL BİLGİLER]
- Kafe Adı: AkıllıKafe
- Adres: Örnek Mahallesi, Kahve Sokak No:1
- Telefon: 0212 123 45 67
- Wifi Şifresi: kahve1234
- Çalışma Saatleri: Hafta içi 08:00 - 22:00, Hafta sonu 09:00 - 23:00.
- İade Politikası: Ürün teslim edildikten sonra iade kabul edilmez.
- Evcil hayvanlar kabul edilmez (rehber köpekler hariç).
- Sigara içmek yasaktır. Dışarıdan yiyecek ve içecek getirilemez.

[ALERJEN BİLGİLERİ]
- Espresso, Americano, Ice Americano, Çay, Su: Alerjen içermez.
- Latte, Cappuccino, Mocha, Ice Latte, Ice Mocha: Süt (laktoz) içerir.
- Cheesecake: Laktoz, gluten, yumurta içerir.
- Brownie: Gluten, yumurta, fındık içerir.
- Tiramisu: Laktoz, gluten, yumurta, alkol (kahve likörü) içerir.
- Kurabiyeler: Gluten, yumurta, tereyağı içerir.
- Pasta Dilimleri: Gluten, yumurta, laktoz içerir.
- Kruvasan: Gluten, laktoz, yumurta içerir.

[REZERVASYON KURALLARI]
- Masa ücreti: Saatlik 300 TL.
- Minimum rezervasyon süresi: 1 saat.
- 6 kişi ve üzeri gruplar için yönetici onayı gereklidir.
- Rezervasyon iptali: En az 2 saat öncesinden yapılmalıdır.

[İNDİRİMLER VE KAMPANYALAR]
- Öğrenci indirimi: %15 (geçerli öğrenci kimliği ile).
- Sadakat Kartı: 10 kahve alana 1 kahve bedava (Sistem otomatik takip eder).
- Çarşamba Günü: Tüm tatlılarda %20 indirim.
- Hafta içi 14:00-17:00 arası tüm kahvelerde %15 indirim.
- Doğum günü indirimi: Doğum gününde tüm siparişlerde %50 indirim.
- İndirimler birleşmez; üründe geçerli en yüksek indirim uygulanır.

[ÖDEME VE FATURA KURALLARI]
- Nakit, kredi kartı ve mobil ödeme kabul edilir.
- 1000 TL üzeri siparişler için yönetici onayı gereklidir.
- 5000 TL üzeri faturalar için yönetici onayı gereklidir.
- E-Fatura otomatik olarak gönderilir.
"""

    def __init__(self, file_path=KURAL_DOSYASI):
        self.file_path = file_path
        if not os.path.exists(self.file_path):
            with open(self.file_path, "w", encoding="utf-8") as f:
                f.write(self.VARSAYILAN_KURALLAR)
            print(f"[RAG] Kural dosyası oluşturuldu: {self.file_path}")

    def load_context(self):
        """
        Dosyayı okur. GÜVENLİK: [PERSONEL ...] bölümü ve kullanıcı adı/şifre
        içeren satırlar yapay zekaya (dolayısıyla müşteriye) asla gönderilmez.
        """
        try:
            with open(self.file_path, "r", encoding="utf-8") as f:
                satirlar = f.read().splitlines()
        except Exception as e:
            return f"Dosya okuma hatası: {e}"

        temiz, atla = [], False
        for s in satirlar:
            if s.strip().startswith("["):
                atla = s.strip().upper().startswith("[PERSONEL")
            if atla or "kullanici_adi" in s.lower():
                continue
            temiz.append(s)
        return "\n".join(temiz)


# =================================
# 3a) İŞ MANTIĞI: İNDİRİMLER
# =================================
class IndirimHesaplayici:
    """İndirimler birleşmez; ürün için geçerli EN YÜKSEK indirim uygulanır."""

    @staticmethod
    def en_iyi(kategori, ogrenci, dogum_gunu, simdi):
        adaylar = [(0, "")]
        if dogum_gunu:
            adaylar.append((50, "Doğum günü %50"))
        if ogrenci:
            adaylar.append((15, "Öğrenci %15"))
        if kategori == "tatli" and simdi.weekday() == 2:
            adaylar.append((20, "Çarşamba tatlı %20"))
        if kategori == "kahve" and simdi.weekday() < 5 and 14 <= simdi.hour < 17:
            adaylar.append((15, "Hafta içi 14-17 kahve %15"))
        return max(adaylar, key=lambda x: x[0])


# =========================
# 3b) İŞ MANTIĞI: ÖDEME
# =========================
class OdemeSistemi:
    """Ödeme yöntemi seçtirir ve (simüle edilmiş) ödemeyi alır."""

    @staticmethod
    def yontem_sec():
        print("\n💳 Ödeme yöntemi seçin:")
        for no, ad in ODEME_YONTEMLERI.items():
            print(f"  {no}) {ad}")
        print("  q) İptal")
        while True:
            c = girdi("Seçim: ")
            if iptal_mi(c):
                return None
            if c in ODEME_YONTEMLERI:
                return ODEME_YONTEMLERI[c]
            print("Geçersiz seçim, 1-3 arası bir numara gir.")

    @staticmethod
    def odeme_al(tutar, yontem=None):
        """
        Başarılıysa {'yontem', 'dekont', 'detay'} döner, iptal edilirse None.
        """
        if tutar <= 0:
            return {"yontem": "Ücretsiz", "dekont": "-", "detay": "Ödeme gerekmiyor."}

        yontem = yontem or OdemeSistemi.yontem_sec()
        if yontem is None:
            return None

        if yontem == "Nakit":
            while True:
                verilen = sayi_iste(f"Müşteriden alınan nakit (TL) [Tutar: {para(tutar)}]:",
                                    alt=0.01)
                if verilen is None:
                    return None
                if verilen + 1e-9 < tutar:
                    print(f"❌ Yetersiz tutar, {para(tutar - verilen)} eksik.")
                    continue
                ustu = round(verilen - tutar, 2)
                detay = f"Alınan: {para(verilen)} | Para üstü: {para(ustu)}"
                if ustu > 0:
                    print(f"💵 PARA ÜSTÜ VERİN: {para(ustu)}")
                else:
                    print("💵 Para üstü yok. Tam tutar alındı.")
                break

        elif yontem == "Kredi Kartı":
            while True:
                son4 = metin_iste("Kartın son 4 hanesi:")
                if son4 is None:
                    return None
                if son4.isdigit() and len(son4) == 4:
                    break
                print("Tam olarak 4 rakam girin.")
            print("📡 Banka onayı bekleniyor...")
            detay = f"Kart: **** **** **** {son4} | Onay kodu: {rastgele_no(6)}"

        else:  # Mobil Ödeme
            while True:
                tel = metin_iste("Mobil ödeme telefon numarası (05XXXXXXXXX):")
                if tel is None:
                    return None
                tel = tel.replace(" ", "")
                if tel.isdigit() and len(tel) in (10, 11):
                    break
                print("Geçerli bir telefon numarası girin.")
            print("📱 Telefona onay isteği gönderildi...")
            detay = f"Telefon: {tel[:3]}****{tel[-2:]} | Onay kodu: {rastgele_no(6)}"

        dekont = rastgele_no(10)
        if yontem == "Nakit":
            print(f"✅ Nakit: {para(tutar)} tahsil edildi. Dekont No: {dekont}")
        elif yontem == "Kredi Kartı":
            print(f"✅ POS: {para(tutar)} ödeme alındı. Dekont No: {dekont}")
        else:
            print(f"✅ Mobil ödeme: {para(tutar)} tahsil edildi. Dekont No: {dekont}")
        return {"yontem": yontem, "dekont": dekont, "detay": detay}


# =====================================
# 4) İNSAN KATMANI: ONAY KUYRUĞU
# =====================================
class OnayYoneticisi:
    """Limitleri aşan işlemler burada bekler; yönetici onaylar veya reddeder."""

    def __init__(self, db, servisler=None):
        self.db = db
        self.servisler = servisler  # {'siparis':..., 'rezervasyon':..., 'fatura':..., 'tedarik':...}

    def onay_ekle(self, islem_tipi, detaylar, aninda=False):
        self.db.execute_query(
            "INSERT INTO onay_kuyrugu (islem_tipi, detaylar_json, tarih) VALUES (?, ?, ?)",
            (islem_tipi, json.dumps(detaylar, ensure_ascii=False), simdi_str()))
        if aninda:
            print("\n🔐 Yönetici onayı gerekiyor. İşlem müşteri/personel önünde onaylanmalıdır.")
            for deneme in range(3):
                kullanici = girdi("Yönetici kullanıcı adı: ")
                parola = getpass("Yönetici şifresi: ")
                yonetici = personel_dogrula(self.db, kullanici, parola, "yonetici")
                if yonetici:
                    self.onaylayan = f"{yonetici['ad']} {yonetici['soyad']}"
                    sonuc = self.onay_ver(str(len(self.kayitlar())))
                    return sonuc
                print(f"❌ Hatalı yönetici bilgisi ({deneme + 1}/3).")
            return "🔒 Üç yanlış deneme yapıldı. İşlem güvenlik nedeniyle onay kuyruğuna alındı."
        return f"⚠️ {islem_tipi.upper()} işlemi yönetici onayına sunuldu."

    def kayitlar(self):
        return self.db.fetch_all("SELECT * FROM onay_kuyrugu ORDER BY id ASC")

    def kuyrugu_goster(self):
        kayitlar = self.kayitlar()
        if not kayitlar:
            return "\n📭 Onay bekleyen işlem yok."
        m = f"\n📬 {len(kayitlar)} adet onay bekleyen işlem var:\n"
        for i, k in enumerate(kayitlar, 1):
            d = json.loads(k["detaylar_json"])
            t = k["tarih"]
            tip = k["islem_tipi"]
            if tip == "siparis":
                kalemler = ", ".join(f"{x['adet']}x {x['ad']}" for x in d["kalemler"])
                m += (f"{i}) [SİPARİŞ] {kalemler} - {para(d['toplam'])} "
                      f"({d.get('odeme_yontemi', '?')}) ({t})\n")
            elif tip == "rezervasyon":
                m += (f"{i}) [REZERVASYON] {d['musteri_adi']} - {d['kisi_sayisi']} kişi - "
                      f"Masa {d['masa_no']} - {d['tarih']} {d['baslangic']}-{d['bitis']} "
                      f"- {para(d['ucret'])} ({t})\n")
            elif tip == "fatura":
                m += f"{i}) [FATURA] {d['musteri_adi']} - {para(d['tutar'])} ({t})\n"
            elif tip == "tedarik":
                m += (f"{i}) [TEDARİK] {d['urun']} - {d['adet']} adet - "
                      f"{para(d['toplam_maliyet'])} ({t})\n")
        return m

    def _kayit_al(self, index):
        kayitlar = self.kayitlar()
        try:
            idx = int(index) - 1
        except (ValueError, TypeError):
            return None
        if idx < 0 or idx >= len(kayitlar):
            return None
        return kayitlar[idx]

    def onay_ver(self, index):
        k = self._kayit_al(index)
        if not k:
            return "❌ Geçersiz işlem numarası."
        d = json.loads(k["detaylar_json"])
        tip = k["islem_tipi"]
        try:
            if tip == "siparis":
                sonuc = self.servisler["siparis"].siparis_isle(
                    d["kalemler"], d.get("odeme_yontemi", "Kasada ödenecek"),
                    d.get("musteri_id"), d.get("personel_id"), getattr(self, "onaylayan", None))
                if not sonuc["basarili"]:
                    return f"❌ {sonuc['mesaj']} (İşlem kuyrukta bekletiliyor.)"
                mid = d.get("musteri_id")
                if mid:
                    kazanilan = int(d.get("kazanilan_puan", sum(int(x.get("adet", 0)) for x in d.get("kalemler", []))))
                    kullanilan = int(d.get("kullanilan_puan", 0))
                    self.db.execute_query("UPDATE musteriler SET sadakat_puani = MAX(0, sadakat_puani - ?) + ? WHERE id = ?",
                                          (kullanilan, kazanilan, mid))
                msg = f"✅ Sipariş işlendi. No: {sonuc['siparis_no']}"
            elif tip == "rezervasyon":
                self.servisler["rezervasyon"].kaydi_yaz(d, d.get("odeme_yontemi"), getattr(self, "onaylayan", None))
                msg = f"✅ Rezervasyon kaydedildi ({d['kisi_sayisi']} kişi, {para(d['ucret'])})."
            elif tip == "fatura":
                msg = "✅ " + self.servisler["fatura"].fatura_yaz(
                    d["musteri_adi"], d["tutar"], d.get("aciklama", ""), d.get("personel_id"), getattr(self, "onaylayan", None))
            elif tip == "tedarik":
                msg = "✅ " + self.servisler["tedarik"].tedarik_uygula(d)
            else:
                return "❌ Bilinmeyen işlem tipi."
            self.db.execute_query("DELETE FROM onay_kuyrugu WHERE id = ?", (k["id"],))
            ad = getattr(self, "onaylayan", "Yönetici")
            self.db.execute_query("INSERT INTO islem_log(kullanici,islem,detay,tarih) VALUES(?,?,?,?)",
                                  (ad, "İşlem onaylandı", f"{tip} #{k['id']}", simdi_str()))
            return "✅ YÖNETİCİ ONAYI: " + msg.lstrip("✅ ") + f" | Onaylayan: {ad}"
        except Exception as e:
            return f"❌ Onay işlenirken hata oluştu: {e}"

    def onay_red(self, index):
        k = self._kayit_al(index)
        if not k:
            return "❌ Geçersiz işlem numarası."
        self.db.execute_query("DELETE FROM onay_kuyrugu WHERE id = ?", (k["id"],))
        ad = getattr(self, "onaylayan", "Yönetici")
        self.db.execute_query("INSERT INTO islem_log(kullanici,islem,detay,tarih) VALUES(?,?,?,?)",
                              (ad, "İşlem reddedildi", f"{k['islem_tipi']} #{k['id']}", simdi_str()))
        return f"❌ İŞLEM REDDEDİLDİ: {k['islem_tipi']} işlemi iptal edildi. Reddeden: {ad}"

    def menu(self):
        """Yönetici onay ekranı; parola gizli ve en fazla üç deneme."""
        from getpass import getpass
        dogrulandi = False
        for deneme in range(3):
            kullanici = girdi("Yönetici kullanıcı adı: ")
            parola = getpass("Yönetici şifresi: ")
            yonetici = personel_dogrula(self.db, kullanici, parola, "yonetici")
            if yonetici:
                dogrulandi = True
                self.onaylayan = f"{yonetici['ad']} {yonetici['soyad']}"
                break
            print(f"❌ Hatalı yönetici bilgisi ({deneme + 1}/3).")
        if not dogrulandi:
            print("🔒 Üç yanlış deneme. Onay ekranı kilitlendi; işlemler kuyrukta kaldı.")
            return
        while True:
            print("\n===== YÖNETİCİ ONAY SİSTEMİ =====")
            mesaj = self.kuyrugu_goster()
            print(mesaj)
            if "Onay bekleyen işlem yok" in mesaj:
                return
            print("[A] Onayla  [C] Reddet  [0] Geri")
            s = girdi("Seçimin: ").upper()
            if s == "0":
                return
            elif s == "A":
                no = girdi("Onaylanacak işlem numarası: ")
                if no:
                    print(self.onay_ver(no))
            elif s == "C":
                no = girdi("Reddedilecek işlem numarası: ")
                if no:
                    print(self.onay_red(no))
            else:
                print("Geçersiz seçim.")


# ==========================================================
# 3c) İŞ MANTIĞI: SİPARİŞ (Sepet + indirim + ödeme + onay)
# ==========================================================
class SiparisServisi:
    def __init__(self, db, onay):
        self.db = db
        self.onay = onay

    # ---- ürün / sepet ----
    def urunleri_getir(self):
        return self.db.fetch_all("SELECT id, ad, fiyat, stok FROM urunler ORDER BY id")

    def menuyu_goster(self, musteri_modu=False):
        gruplar = {"kahve": [], "tatli": [], "icecek": []}
        for u in self.urunleri_getir():
            gruplar[kategori_bul(u["ad"])].append(u)
        basliklar = {"kahve": "☕ KAHVELER", "tatli": "🍰 TATLILAR", "icecek": "🥤 İÇECEKLER"}
        print("\n================ MENÜ ================")
        for g, liste in gruplar.items():
            print(f"\n{basliklar[g]}")
            for u in liste:
                if musteri_modu:
                    durum = "Mevcut" if u["stok"] > 0 else "Mevcut Değil"
                else:
                    durum = f"Stok: {u['stok']}" if u["stok"] > 0 else "TÜKENDİ"
                print(f"  [{u['id']:>2}] {u['ad']:<18} {para(u['fiyat']):>10}   ({durum})")
        print("======================================")

    def sepete_ekle(self, sepet, urun_id, adet):
        urun = self.db.fetch_one("SELECT * FROM urunler WHERE id = ?", (urun_id,))
        if not urun:
            return False, "❌ Ürün bulunamadı."
        if adet < 1:
            return False, "❌ Adet en az 1 olmalı."
        mevcut = next((k for k in sepet if k["urun_id"] == urun["id"]), None)
        sepetteki = mevcut["adet"] if mevcut else 0
        if sepetteki + adet > urun["stok"]:
            return False, (f"❌ Yetersiz stok. {urun['ad']} için stokta {urun['stok']} adet var "
                           f"(sepetinizde {sepetteki}).")
        if mevcut:
            mevcut["adet"] += adet
        else:
            sepet.append({"urun_id": urun["id"], "ad": urun["ad"], "fiyat": urun["fiyat"],
                          "adet": adet, "kategori": kategori_bul(urun["ad"])})
        return True, f"✅ Sepete eklendi: {adet} x {urun['ad']}"

    def urun_bul_ad(self, ad):
        """Serbest metinle ürün bulur (LLM çıktısı için)."""
        ad = str(ad).strip().lower()
        for u in self.urunleri_getir():
            if u["ad"].lower() == ad:
                return u["id"]
        for u in self.urunleri_getir():
            if ad in u["ad"].lower():
                return u["id"]
        return None

    @staticmethod
    def sepeti_goster(sepet):
        if not sepet:
            print("🛒 Sepetiniz boş.")
            return
        print("\n🛒 SEPET")
        toplam = 0.0
        for i, k in enumerate(sepet, 1):
            t = k["fiyat"] * k["adet"]
            toplam += t
            print(f"  {i}) {k['adet']} x {k['ad']:<16} {para(t):>10}")
        print(f"  Ara toplam: {para(toplam)}")

    # ---- hesaplama ----
    def hesapla(self, sepet, sadakat_puani=0, ogrenci=False, dogum=False, simdi=None):
        simdi = simdi or datetime.now()
        satirlar = []
        for k in sepet:
            brut = k["fiyat"] * k["adet"]
            yuzde, acik = IndirimHesaplayici.en_iyi(k["kategori"], ogrenci, dogum, simdi)
            net = round(brut * (1 - yuzde / 100), 2)
            satirlar.append({**k, "brut": brut, "yuzde": yuzde, "aciklama": acik,
                             "net": net, "birim_net": net / k["adet"], "bedava": 0})

        # Sadakat: her 10 puan = 1 bedava kahve (sepetteki en ucuz kahveler bedava)
        kahve_adedi = sum(s["adet"] for s in satirlar if s["kategori"] == "kahve")
        hak = min(sadakat_puani // SADAKAT_ESIGI, kahve_adedi)
        kalan, bedava_tutar = hak, 0.0
        for s in sorted((x for x in satirlar if x["kategori"] == "kahve"),
                        key=lambda x: x["birim_net"]):
            if kalan <= 0:
                break
            n = min(kalan, s["adet"])
            dus = round(s["birim_net"] * n, 2)
            s["net"] = round(s["net"] - dus, 2)
            s["bedava"] = n
            bedava_tutar += dus
            kalan -= n

        return {
            "satirlar": satirlar,
            "ara_toplam": round(sum(s["brut"] for s in satirlar), 2),
            "toplam": round(sum(s["net"] for s in satirlar), 2),
            "bedava_adet": hak,
            "bedava_tutar": round(bedava_tutar, 2),
            "kahve_adedi": kahve_adedi,
        }

    @staticmethod
    def ozet_yazdir(h):
        print("\n🧾 SİPARİŞ ÖZETİ")
        for s in h["satirlar"]:
            ek = f"  ← {s['aciklama']}" if s["yuzde"] else ""
            bd = f"  ← {s['bedava']} adet SADAKAT BEDAVA 🎁" if s["bedava"] else ""
            print(f"  {s['adet']} x {s['ad']:<16} {para(s['brut']):>10} -> {para(s['net']):>10}{ek}{bd}")
        print(f"  Ara toplam : {para(h['ara_toplam'])}")
        print(f"  İndirimler : -{para(h['ara_toplam'] - h['toplam'])}")
        print(f"  ÖDENECEK   : {para(h['toplam'])}")

    # ---- kayıt ----
    def siparis_isle(self, kalemler, odeme_yontemi, musteri_id=None, personel_id=None, onaylayan=None):
        """Stok kontrolü yapar, siparişi yazar, stok düşer. kalemler: net_tutar içerir."""
        for k in kalemler:
            u = self.db.fetch_one("SELECT stok, ad FROM urunler WHERE id = ?", (k["urun_id"],))
            if not u or u["stok"] < k["adet"]:
                return {"basarili": False, "mesaj": f"{k['ad']} için yeterli stok yok."}
        siparis_no = "S" + datetime.now().strftime("%y%m%d%H%M%S") + rastgele_no(2)
        for k in kalemler:
            self.db.execute_query(
                "INSERT INTO siparisler (urun_id, adet, toplam_tutar, tarih, musteri_id, "
                "personel_id, odeme_yontemi, siparis_no, onaylayan) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (k["urun_id"], k["adet"], k["net_tutar"], simdi_str(), musteri_id,
                 personel_id, odeme_yontemi, siparis_no, onaylayan))
            self.db.execute_query("UPDATE urunler SET stok = stok - ? WHERE id = ?",
                                  (k["adet"], k["urun_id"]))
            kalan = self.db.fetch_one("SELECT stok FROM urunler WHERE id = ?", (k["urun_id"],))
            if kalan and kalan["stok"] < KRITIK_STOK:
                self.db.execute_query(
                    "INSERT INTO islem_log(kullanici,islem,detay,tarih) VALUES(?,?,?,?)",
                    (f"Personel #{personel_id}" if personel_id else "Sistem",
                     "Kritik stok uyarısı", f"{k['ad']}: {kalan['stok']} adet kaldı", simdi_str()))
                if personel_id:
                    print(f"⚠️ KRİTİK STOK: {k['ad']} ürününden {kalan['stok']} adet kaldı!")
        self.db.execute_query(
            "INSERT INTO islem_log(kullanici,islem,detay,tarih) VALUES(?,?,?,?)",
            (f"Personel #{personel_id}" if personel_id else
             (f"Müşteri #{musteri_id}" if musteri_id else "Sistem"),
             "Sipariş oluşturuldu", f"{siparis_no}: " + ", ".join(
                 f"{x['adet']}x {x['ad']}" for x in kalemler), simdi_str()))
        return {"basarili": True, "siparis_no": siparis_no, "mesaj": "Sipariş kaydedildi."}

    def fis_yazdir(self, siparis_no, h, odeme, musteri_ad=None):
        print("\n" + "=" * 42)
        print("          ☕ AKILLIKAFE - FİŞ")
        print("=" * 42)
        print(f"Sipariş No : {siparis_no}")
        print(f"Tarih      : {simdi_str()}")
        if musteri_ad:
            print(f"Müşteri    : {musteri_ad}")
        print("-" * 42)
        for s in h["satirlar"]:
            print(f"{s['adet']} x {s['ad']:<18}{para(s['net']):>16}")
        print("-" * 42)
        print(f"{'TOPLAM':<24}{para(h['toplam']):>16}")
        print(f"Ödeme      : {odeme['yontem']}")
        if odeme.get("detay"):
            print(f"             {odeme['detay']}")
        print("=" * 42)
        print("Afiyet olsun! 💛")

    # ---- ödemeye geçiş (ana akış) ----
    def odemeye_gec(self, sepet, musteri=None, personel_id=None):
        """Sepeti hesaplar, ödeme yöntemi seçtirir, siparişi tamamlar. Metin döner."""
        if not sepet:
            return "🛒 Sepet boş, önce ürün ekleyin."

        musteri_id = musteri["id"] if musteri else None
        puan = musteri["sadakat_puani"] if musteri else 0

        self.sepeti_goster(sepet)
        ogrenci = False
        if personel_id:
            ogrenci = evet_hayir("\n🎓 Öğrenci kimliği gösterildi ve personel tarafından doğrulandı mı?")
        dogum = False
        dogum_tarihi = musteri["dogum_tarihi"] if musteri and "dogum_tarihi" in musteri.keys() else None
        if dogum_tarihi:
            try:
                dt = datetime.strptime(dogum_tarihi, "%Y-%m-%d")
                dogum = (dt.month, dt.day) == (datetime.now().month, datetime.now().day)
            except ValueError:
                pass
        h = self.hesapla(sepet, puan, ogrenci, dogum)
        self.ozet_yazdir(h)
        if h["bedava_adet"]:
            print(f"🎁 Sadakat kartı: {h['bedava_adet']} kahve bedava uygulandı "
                  f"({h['bedava_adet'] * SADAKAT_ESIGI} puan kullanılacak).")

        if not evet_hayir("\nSiparişi onaylıyor musunuz?"):
            return "↩️ Sipariş vazgeçildi (sepet korundu)."

        kalemler = [{"urun_id": s["urun_id"], "ad": s["ad"], "adet": s["adet"],
                     "birim_fiyat": s["fiyat"], "net_tutar": s["net"]} for s in h["satirlar"]]

        # Limit aşımı: ödeme yöntemi seçilir, işlem yönetici onayına gider
        if h["toplam"] >= SIPARIS_LIMIT:
            print(f"\n⚠️ {para(h['toplam'])} tutarındaki sipariş yönetici onayı gerektirir.")
            yontem = OdemeSistemi.yontem_sec()
            if yontem is None:
                return "↩️ İşlem iptal edildi."
            onay_sonuc = self.onay.onay_ekle("siparis", {
                "kalemler": kalemler, "toplam": h["toplam"], "odeme_yontemi": yontem,
                "musteri_id": musteri_id, "personel_id": personel_id,
                "kullanilan_puan": h["bedava_adet"] * SADAKAT_ESIGI,
                "kazanilan_puan": sum(x["adet"] for x in kalemler)}, aninda=True)
            sepet.clear()
            return onay_sonuc if onay_sonuc else ("⏳ Siparişiniz yönetici onayına gönderildi. "
                    f"Onaylandığında kasada {yontem} ile ödeme alınacaktır.")

        # Normal akış: önce ödeme, sonra kayıt
        for k in kalemler:  # son stok kontrolü
            u = self.db.fetch_one("SELECT stok FROM urunler WHERE id = ?", (k["urun_id"],))
            if u["stok"] < k["adet"]:
                return f"❌ {k['ad']} stoğu bu arada tükendi. Sepeti güncelleyin."

        odeme = OdemeSistemi.odeme_al(h["toplam"])
        if odeme is None:
            return "↩️ Ödeme iptal edildi, sipariş kaydedilmedi (sepet korundu)."

        sonuc = self.siparis_isle(kalemler, odeme["yontem"], musteri_id, personel_id)
        if not sonuc["basarili"]:
            return f"❌ {sonuc['mesaj']}"

        # Sadakat puanı güncelle: kullanılan puan düş, ödenen kahveleri ekle
        if musteri:
            kazanilan_puan = sum(x["adet"] for x in kalemler)
            yeni = puan - h["bedava_adet"] * SADAKAT_ESIGI + kazanilan_puan
            self.db.execute_query("UPDATE musteriler SET sadakat_puani = ? WHERE id = ?",
                                  (yeni, musteri_id))
            musteri_ad = f"{musteri['ad']} {musteri['soyad']}"
            print(f"⭐ Sadakat puanınız: {yeni}")
        else:
            musteri_ad = None

        self.fis_yazdir(sonuc["siparis_no"], h, odeme, musteri_ad)
        sepet.clear()
        return "✅ Sipariş tamamlandı."

    # ---- etkileşimli sipariş ekranı ----
    def siparis_menusu(self, musteri=None, personel_id=None, baslangic_sepeti=None):
        sepet = list(baslangic_sepeti or [])
        while True:
            self.menuyu_goster(musteri_modu=(musteri is not None))
            self.sepeti_goster(sepet)
            print("\nKomutlar:  [ürün no] ekle | s: sepet | sil: ürün çıkar | o: ÖDEMEYE GEÇ | q: çık")
            c = girdi("Seçim: ").lower()
            if c in ("q", "iptal"):
                if sepet and not evet_hayir("Sepetiniz dolu, çıkarsanız silinecek. Emin misiniz?"):
                    continue
                return
            if c == "s":
                continue
            if c == "sil":
                if not sepet:
                    print("Sepet zaten boş.")
                    continue
                n = sayi_iste("Çıkarılacak sepet satır no:", tam=True, alt=1, ust=len(sepet))
                if n:
                    print(f"🗑️ {sepet.pop(n - 1)['ad']} sepetten çıkarıldı.")
                continue
            if c == "o":
                print(self.odemeye_gec(sepet, musteri, personel_id))
                if not sepet:
                    if not evet_hayir("Yeni bir sipariş vermek ister misiniz?"):
                        return
                continue
            if c.isdigit():
                adet = sayi_iste("Kaç adet?", tam=True, alt=1)
                if adet:
                    print(self.sepete_ekle(sepet, int(c), adet)[1])
                continue
            print("Anlaşılmadı.")


# =================================
# 3d) İŞ MANTIĞI: REZERVASYON
# =================================
class RezervasyonServisi:
    def __init__(self, db, onay):
        self.db = db
        self.onay = onay

    def musaitlik(self, masa_no, tarih, baslangic, bitis, saatlik=SAATLIK_MASA_UCRETI):
        masa_bilgi = self.db.fetch_one("SELECT kapasite FROM masalar WHERE masa_no = ?", (int(masa_no),))
        if not masa_bilgi:
            return {"musait": False, "ucret": 0.0, "mesaj": f"Geçersiz masa. Masalar 1-{MASA_SAYISI} arasındadır."}
        gun = tarih_normalize(tarih)
        if gun is None:
            return {"musait": False, "ucret": 0.0, "mesaj": "Tarih anlaşılmadı (örn: 20.11.2026)."}
        try:
            bas, bit = dakika(baslangic), dakika(bitis)
        except ValueError:
            return {"musait": False, "ucret": 0.0, "mesaj": "Saat anlaşılmadı (örn: 08:00)."}
        if bit <= bas:
            return {"musait": False, "ucret": 0.0, "mesaj": "Bitiş saati başlangıçtan sonra olmalı."}
        if getattr(self, "_kisi_sayisi", 0) and self._kisi_sayisi > masa_bilgi["kapasite"]:
            return {"musait": False, "ucret": 0.0, "mesaj": f"Bu masa en fazla {masa_bilgi['kapasite']} kişiliktir."}
        if bit - bas < 60:
            return {"musait": False, "ucret": 0.0, "mesaj": "Minimum rezervasyon süresi 1 saattir."}

        # Çalışma saatleri
        gun_dt = datetime.strptime(gun, "%Y-%m-%d")
        acilis, kapanis = (8 * 60, 22 * 60) if gun_dt.weekday() < 5 else (9 * 60, 23 * 60)
        if bas < acilis or bit > kapanis:
            return {"musait": False, "ucret": 0.0,
                    "mesaj": (f"Çalışma saatleri dışında. Bu gün "
                              f"{acilis // 60:02d}:00 - {kapanis // 60:02d}:00 açığız.")}
        if gun_dt + timedelta(minutes=bas) < datetime.now():
            return {"musait": False, "ucret": 0.0, "mesaj": "Geçmiş bir zamana rezervasyon yapılamaz."}

        sure = (bit - bas) / 60.0
        ucret = round(sure * saatlik, 2)

        cakisan = None
        for k in self.db.fetch_all(
                "SELECT tarih_saat FROM rezervasyonlar WHERE masa_no = ? AND tarih_saat LIKE ?",
                (int(masa_no), f"{gun}%")):
            try:
                kb, ke = k["tarih_saat"].split(" ")[1].split("-")
                if bas < dakika(ke) and dakika(kb) < bit:
                    cakisan = f"{kb}-{ke}"
                    break
            except (IndexError, ValueError):
                continue

        toplam_dakika = bit - bas
        saat, dakika_kalan = divmod(toplam_dakika, 60)
        sure_parcalari = []
        if saat:
            sure_parcalari.append(f"{saat} saat")
        if dakika_kalan:
            sure_parcalari.append(f"{dakika_kalan} dakika")
        sure_yazi = " ".join(sure_parcalari)
        if cakisan:
            return {"musait": False, "ucret": ucret, "mesaj":
                    f"❌ Masa {masa_no}, {gun} tarihinde {cakisan} aralığında dolu."}
        return {"musait": True, "ucret": ucret, "tarih": gun, "mesaj":
                f"✅ Masa {masa_no} müsait ({gun} {baslangic}-{bitis}). "
                f"Süre: {sure_yazi} x {saatlik:.2f} TL = {ucret:.2f} TL masa ücreti."}

    def kaydi_yaz(self, d, odeme_yontemi, onaylayan=None):
        self.db.execute_query(
            "INSERT INTO rezervasyonlar (musteri_adi, masa_no, kisi_sayisi, tarih_saat, "
            "musteri_id, personel_id, ucret, odeme_yontemi, onaylayan) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (d["musteri_adi"], int(d["masa_no"]), int(d["kisi_sayisi"]),
             f"{d['tarih']} {d['baslangic']}-{d['bitis']}",
             d.get("musteri_id"), d.get("personel_id"), d["ucret"], odeme_yontemi, onaylayan))
        self.db.execute_query(
            "INSERT INTO islem_log(kullanici,islem,detay,tarih) VALUES(?,?,?,?)",
            (f"Personel #{d.get('personel_id')}" if d.get('personel_id') else
             (f"Müşteri #{d.get('musteri_id')}" if d.get('musteri_id') else d['musteri_adi']),
             "Rezervasyon oluşturuldu",
             f"Masa {d['masa_no']} | {d['tarih']} {d['baslangic']}-{d['bitis']}", simdi_str()))

    def rezervasyon_kaydet(self, musteri_adi, masa_no, kisi_sayisi, tarih, baslangic, bitis,
                           musteri_id=None, personel_id=None):
        self._kisi_sayisi = int(kisi_sayisi)
        bilgi = self.musaitlik(masa_no, tarih, baslangic, bitis)
        self._kisi_sayisi = 0
        if not bilgi["musait"]:
            return bilgi["mesaj"]
        print(bilgi["mesaj"])

        d = {"musteri_adi": musteri_adi, "masa_no": int(masa_no), "kisi_sayisi": int(kisi_sayisi),
             "tarih": bilgi["tarih"], "baslangic": baslangic, "bitis": bitis,
             "ucret": bilgi["ucret"], "musteri_id": musteri_id, "personel_id": personel_id}

        if not evet_hayir("Rezervasyonu onaylıyor musunuz?"):
            return "↩️ Rezervasyon vazgeçildi."

        if int(kisi_sayisi) >= REZERVASYON_KISI_LIMIT:
            d["odeme_yontemi"] = "Masada ödenecek"
            return self.onay.onay_ekle("rezervasyon", d, aninda=True)

        odeme = OdemeSistemi.odeme_al(d["ucret"])
        if odeme is None:
            return "↩️ Ödeme iptal edildi, rezervasyon yapılmadı."
        self.kaydi_yaz(d, odeme["yontem"])
        return (f"✅ Rezervasyon {musteri_adi} adına kaydedildi: Masa {masa_no}, "
                f"{d['tarih']} {baslangic}-{bitis}. Ödeme: {odeme['yontem']}.")

    def rezervasyonlarim(self, musteri_id=None):
        """Müşteri: kendi gelecek rezervasyonları. Personel (musteri_id=None): hepsi."""
        if musteri_id:
            satirlar = self.db.fetch_all(
                "SELECT * FROM rezervasyonlar WHERE musteri_id = ? ORDER BY tarih_saat", (musteri_id,))
        else:
            satirlar = self.db.fetch_all("SELECT * FROM rezervasyonlar ORDER BY tarih_saat")
        sonuc = []
        for r in satirlar:
            try:
                gun, aralik = r["tarih_saat"].split(" ")
                bas = datetime.strptime(f"{gun} {aralik.split('-')[0]}", "%Y-%m-%d %H:%M")
            except (ValueError, IndexError):
                continue
            if bas >= datetime.now():
                sonuc.append((r, bas))
        return sonuc

    def iptal_menusu(self, musteri_id=None):
        liste = self.rezervasyonlarim(musteri_id)
        if not liste:
            print("📭 Gelecekte rezervasyon bulunamadı.")
            return
        print("\n📅 GELECEK REZERVASYONLAR")
        for i, (r, _) in enumerate(liste, 1):
            print(f"  {i}) {r['musteri_adi']} - Masa {r['masa_no']} - {r['kisi_sayisi']} kişi - "
                  f"{r['tarih_saat']} - {para(r['ucret'])}")
        n = sayi_iste("İptal edilecek numara (vazgeç: iptal):", tam=True, alt=1, ust=len(liste))
        if n is None:
            return
        r, bas = liste[n - 1]
        if bas - datetime.now() < timedelta(hours=2):
            print("❌ Rezervasyon iptali en az 2 saat öncesinden yapılmalıdır.")
            return
        if evet_hayir("Rezervasyon iptal edilsin mi?"):
            self.db.execute_query("DELETE FROM rezervasyonlar WHERE id = ?", (r["id"],))
            self.db.execute_query(
                "INSERT INTO islem_log(kullanici,islem,detay,tarih) VALUES(?,?,?,?)",
                (f"Müşteri #{musteri_id}" if musteri_id else "Personel",
                 "Rezervasyon iptal edildi", f"Rezervasyon #{r['id']} - Masa {r['masa_no']}", simdi_str()))
            print(f"✅ Rezervasyon iptal edildi. {para(r['ucret'])} tutarı "
                  f"({r['odeme_yontemi'] or 'ödeme yöntemi'}) iade edilmek üzere kaydedildi.")

    def rezervasyon_menusu(self, kullanici, tip):
        tarih = tarih_iste("Tarih (örn 20.11.2026, bugün, yarın):")
        if tarih is None:
            return
        masa = sayi_iste("Masa no:", tam=True, alt=1)
        if masa is None:
            return
        bas = saat_iste("Başlangıç saati (örn 18:00):")
        if bas is None:
            return
        bit = saat_iste("Bitiş saati (örn 20:00):")
        if bit is None:
            return
        bilgi = self.musaitlik(masa, tarih, bas, bit)
        if not bilgi["musait"]:
            print(bilgi["mesaj"])
            return
        if tip == "musteri":
            ad = f"{kullanici['ad']} {kullanici['soyad']}"
        else:
            ad = metin_iste("Müşteri ad soyad:")
            if ad is None:
                return
        kisi = sayi_iste("Kişi sayısı:", tam=True, alt=1)
        if kisi is None:
            return
        print(self.rezervasyon_kaydet(
            ad, masa, kisi, tarih, bas, bit,
            kullanici["id"] if tip == "musteri" else None,
            kullanici["id"] if tip == "personel" else None))


# =======================================
# 3e) İŞ MANTIĞI: FATURA + TEDARİK
# =======================================
class FaturaServisi:
    def __init__(self, db, onay):
        self.db = db
        self.onay = onay

    def fatura_yaz(self, musteri_adi, tutar, aciklama="", personel_id=None, onaylayan=None):
        self.db.execute_query(
            "INSERT INTO faturalar (musteri_adi, tutar, aciklama, tarih, personel_id, onaylayan) "
            "VALUES (?, ?, ?, ?, ?, ?)", (musteri_adi, tutar, aciklama, simdi_str(), personel_id, onaylayan))
        return (f"E-Fatura: {musteri_adi} için {para(tutar)} fatura GİB'e iletildi. "
                f"No: {rastgele_no()}")

    def fatura_kaydet(self, musteri_adi, tutar, aciklama="", personel_id=None):
        if tutar >= FATURA_LIMIT:
            return self.onay.onay_ekle("fatura", {"musteri_adi": musteri_adi, "tutar": tutar,
                                           "aciklama": aciklama, "personel_id": personel_id}, aninda=True)
        return "✅ " + self.fatura_yaz(musteri_adi, tutar, aciklama, personel_id)

    def menu(self, personel_id):
        ad = metin_iste("Fatura kesilecek kişi/kurum:")
        if ad is None:
            return
        tutar = sayi_iste("Fatura tutarı (TL):", alt=0.01)
        if tutar is None:
            return
        aciklama = girdi("Açıklama (boş bırakabilirsin): ")
        print(self.fatura_kaydet(ad, tutar, aciklama, personel_id))


class TedarikServisi:
    def __init__(self, db, onay):
        self.db = db
        self.onay = onay

    def tedarik_talebi(self, urun_adi, adet, birim_maliyet, urun_id=None):
        """Tedarik alış maliyeti satış fiyatından düşük olmalı."""
        if adet < 1 or birim_maliyet <= 0:
            return "❌ Adet ve birim alış maliyeti sıfırdan büyük olmalı."
        urun = self.db.fetch_one(
            "SELECT id, ad, fiyat FROM urunler WHERE id = ?", (urun_id,)) if urun_id else None
        if not urun:
            urun = self.db.fetch_one(
                "SELECT id, ad, fiyat FROM urunler WHERE lower(ad) = lower(?)", (urun_adi,))
        if not urun:
            return "❌ Bu ürün ürün listesinde bulunamadı. Önce ürün yönetiminden ekleyin."
        if birim_maliyet >= urun["fiyat"]:
            return (f"❌ Alış fiyatı ({para(birim_maliyet)}) satış fiyatından "
                    f"({para(urun['fiyat'])}) düşük olmalı.")
        toplam_maliyet = round(adet * birim_maliyet, 2)
        self.onay.onay_ekle("tedarik", {
            "urun": urun["ad"], "urun_id": urun["id"], "adet": adet,
            "birim_maliyet": birim_maliyet, "toplam_maliyet": toplam_maliyet})
        return (f"⚠️ {adet} adet {urun['ad']} için birim alış {para(birim_maliyet)}, "
                f"birim satış {para(urun['fiyat'])}; toplam {para(toplam_maliyet)}. "
                "Tedarik siparişi yönetici onayına gönderildi.")

    def tedarik_uygula(self, d):
        """Onaylanan tedarik: alış maliyetini kaydeder, gider yazar ve stoğu artırır."""
        adet = int(d["adet"])
        birim_maliyet = float(d.get("birim_maliyet", d["toplam_maliyet"] / adet))
        self.db.execute_query(
            "INSERT INTO gider_pusulasi (aciklama, tutar, tarih) VALUES (?, ?, ?)",
            (f"Tedarik: {d['urun']} x{adet} (birim alış: {para(birim_maliyet)})",
             d["toplam_maliyet"], simdi_str()))
        uid = d.get("urun_id") or (self.db.fetch_one(
            "SELECT id FROM urunler WHERE ad = ?", (d["urun"],)) or {"id": None})["id"]
        if uid:
            self.db.execute_query(
                "UPDATE urunler SET stok = stok + ?, maliyet = ? WHERE id = ?",
                (adet, birim_maliyet, uid))
        return (f"Tedarikçi: {adet} adet {d['urun']} alındı. "
                f"Birim alış: {para(birim_maliyet)}. Satış fiyatı değiştirilmedi. "
                f"(No: {rastgele_no()}). Stok güncellendi.")

    def menu(self):
        urun = metin_iste("Sipariş edilecek ürün adı:")
        if urun is None:
            return
        u = self.db.fetch_one(
            "SELECT id, ad, fiyat, maliyet FROM urunler WHERE lower(ad) = lower(?)", (urun,))
        if not u:
            print("❌ Ürün bulunamadı. Önce ürün yönetiminden ekleyin.")
            return
        print(f"Satış fiyatı: {para(u['fiyat'])}")
        if u["maliyet"] and u["maliyet"] > 0:
            print(f"Son kayıtlı alış maliyeti: {para(u['maliyet'])}")
        adet = sayi_iste("Adet:", tam=True, alt=1)
        if adet is None:
            return
        birim = sayi_iste("Tedarikçiden birim alış fiyatı (TL):", alt=0.01,
                          ust=round(u["fiyat"] - 0.01, 2))
        if birim is None:
            return
        print(self.tedarik_talebi(u["ad"], adet, birim, u["id"]))


# =========================
# 5) WORKFLOW KATMANI
# =========================
class WorkflowManager:
    def __init__(self, db, onay, kritik_stok=KRITIK_STOK):
        self.db = db
        self.onay = onay
        self.kritik_stok = kritik_stok

    def _bekleyen_tedarik_idleri(self):
        idler = set()
        for k in self.onay.kayitlar():
            if k["islem_tipi"] == "tedarik":
                uid = json.loads(k["detaylar_json"]).get("urun_id")
                if uid:
                    idler.add(uid)
        return idler

    def stok_kontrol_ve_tedarik(self):
        kritik = self.db.fetch_all("SELECT id, ad, fiyat, maliyet, stok FROM urunler WHERE stok < ?",
                                   (self.kritik_stok,))
        bekleyen = self._bekleyen_tedarik_idleri()
        r = "\n--- OTOMATİK STOK KONTROL RAPORU ---\n"
        if not kritik:
            r += f"✅ Tüm ürünlerin stoğu {self.kritik_stok} seviyesinin üzerinde.\n"
        else:
            r += f"⚠️ {len(kritik)} ürün kritik seviyede:\n"
            for u in kritik:
                r += f"🔴 {u['ad']}: Sadece {u['stok']} adet kaldı!\n"
                if u["id"] in bekleyen:
                    r += "   -> Zaten onay bekleyen bir tedarik talebi var, atlandı.\n"
                    continue
                eksik = self.kritik_stok - u["stok"] + 20
                maliyet = u["maliyet"] if 0 < u["maliyet"] < u["fiyat"] else round(u["fiyat"] * 0.4, 2)
                self.onay.onay_ekle("tedarik", {"urun": u["ad"], "urun_id": u["id"], "adet": eksik,
                                                "birim_maliyet": maliyet,
                                                "toplam_maliyet": round(eksik * maliyet, 2)})
                r += (f"   -> {eksik} adet tedarik talebi onaya gönderildi "
                      f"(birim alış: {para(maliyet)}).\n")
        return r + "------------------------------------\n"

    def _gun_ozeti(self, gun):
        s = self.db.fetch_one("SELECT COUNT(DISTINCT siparis_no) AS adet, SUM(toplam_tutar) AS tutar "
                              "FROM siparisler WHERE tarih LIKE ?", (f"{gun}%",))
        r = self.db.fetch_one("SELECT COUNT(*) AS adet, SUM(ucret) AS tutar "
                              "FROM rezervasyonlar WHERE tarih_saat LIKE ?", (f"{gun}%",))
        return s, r

    def talep_tahmini(self, tarih=None):
        gun = tarih_normalize(tarih) if tarih else datetime.now().strftime("%Y-%m-%d")
        if gun is None:
            return "Tarih anlaşılmadı."
        bas = (datetime.strptime(gun, "%Y-%m-%d") - timedelta(days=6)).strftime("%Y-%m-%d")
        satirlar = self.db.fetch_all(
            "SELECT substr(tarih,1,10) AS gun, SUM(toplam_tutar) AS tutar, "
            "COUNT(DISTINCT siparis_no) AS adet FROM siparisler "
            "WHERE substr(tarih,1,10) BETWEEN ? AND ? GROUP BY gun", (bas, gun))
        n = len(satirlar)
        ort_ciro = sum(x["tutar"] or 0 for x in satirlar) / n if n else 0.0
        ort_adet = sum(x["adet"] or 0 for x in satirlar) / n if n else 0.0
        en_cok = self.db.fetch_all(
            "SELECT u.ad, SUM(s.adet) AS t FROM siparisler s JOIN urunler u ON s.urun_id = u.id "
            "WHERE substr(s.tarih,1,10) BETWEEN ? AND ? GROUP BY u.id ORDER BY t DESC LIMIT 3",
            (bas, gun))
        r = f"\n--- 📊 TALEP TAHMİN RAPORU (son 7 gün: {bas} → {gun}) ---\n"
        if not n:
            return r + "Tahmin için yeterli satış verisi yok.\n------------------------------------\n"
        r += f"📅 Veri bulunan gün sayısı: {n}\n"
        r += f"🔮 Yarın için tahmini sipariş: {round(ort_adet)}\n"
        r += f"🔮 Yarın için tahmini ciro   : {para(ort_ciro)}\n"
        if en_cok:
            r += "🔥 Hazırlık önerisi (en çok satanlar): " + \
                 ", ".join(f"{x['ad']} ({x['t']})" for x in en_cok) + "\n"
        return r + "------------------------------------\n"

    def gunluk_rapor(self, tarih=None):
        gun = tarih_normalize(tarih) if tarih else datetime.now().strftime("%Y-%m-%d")
        if gun is None:
            return "Tarih anlaşılmadı."
        s, r = self._gun_ozeti(gun)
        fatura = self.db.fetch_one("SELECT SUM(tutar) AS t FROM faturalar WHERE tarih LIKE ?", (f"{gun}%",))
        gider = self.db.fetch_one("SELECT SUM(tutar) AS t FROM gider_pusulasi WHERE tarih LIKE ?", (f"{gun}%",))
        odemeler = self.db.fetch_all(
            "SELECT COALESCE(odeme_yontemi,'?') AS y, SUM(toplam_tutar) AS t FROM siparisler "
            "WHERE tarih LIKE ? GROUP BY y", (f"{gun}%",))
        satis, masa = (s["tutar"] or 0.0), (r["tutar"] or 0.0)
        ciro, gid = satis + masa, (gider["t"] or 0.0)
        m = f"\n--- 📋 GÜNLÜK RAPOR ({gun}) ---\n"
        m += f"💰 Toplam Ciro: {para(ciro)}\n   - Satış: {para(satis)}\n   - Masa ücreti: {para(masa)}\n"
        m += f"🧾 Sipariş Sayısı: {s['adet'] or 0}\n🪑 Rezervasyon Sayısı: {r['adet'] or 0}\n"
        if odemeler:
            m += "💳 Ödeme yöntemlerine göre satış:\n"
            for o in odemeler:
                m += f"   - {o['y']}: {para(o['t'] or 0)}\n"
        m += f"📄 Kesilen Fatura Toplamı: {para(fatura['t'] or 0)}\n"
        m += f"🧮 Toplam Gider: {para(gid)}\n📈 Net Kâr: {para(ciro - gid)}\n"
        return m + "------------------------------------\n"

    def gunluk_kasa_ozeti(self, tarih=None):
        """Günlük sipariş ve rezervasyon tahsilatlarını ödeme yöntemine göre özetler."""
        gun = tarih_normalize(tarih) if tarih else datetime.now().strftime("%Y-%m-%d")
        if gun is None:
            return "Tarih anlaşılmadı."
        siparisler = self.db.fetch_all(
            "SELECT COALESCE(odeme_yontemi, 'Belirtilmemiş') AS yontem, "
            "SUM(toplam_tutar) AS tutar, COUNT(DISTINCT siparis_no) AS adet "
            "FROM siparisler WHERE tarih LIKE ? GROUP BY yontem", (f"{gun}%",))
        rezervasyonlar = self.db.fetch_all(
            "SELECT COALESCE(odeme_yontemi, 'Belirtilmemiş') AS yontem, "
            "SUM(ucret) AS tutar, COUNT(*) AS adet FROM rezervasyonlar "
            "WHERE tarih_saat LIKE ? GROUP BY yontem", (f"{gun}%",))
        iptal = self.db.fetch_one(
            "SELECT COUNT(*) AS adet FROM islem_log WHERE tarih LIKE ? AND islem='Rezervasyon iptal edildi'",
            (f"{gun}%",))
        toplamlar = {}
        for satir in siparisler:
            toplamlar[satir["yontem"]] = toplamlar.get(satir["yontem"], 0.0) + (satir["tutar"] or 0.0)
        for satir in rezervasyonlar:
            toplamlar[satir["yontem"]] = toplamlar.get(satir["yontem"], 0.0) + (satir["tutar"] or 0.0)
        bekleyen_masada = toplamlar.get("Masada ödenecek", 0.0)
        toplam_tahsilat = sum(tutar for yontem, tutar in toplamlar.items()
                              if yontem != "Masada ödenecek")
        siparis_adedi = sum(x["adet"] or 0 for x in siparisler)
        rezervasyon_adedi = sum(x["adet"] or 0 for x in rezervasyonlar)
        satirlar = [f"\n--- GÜNLÜK KASA ÖZETİ ({gun}) ---"]
        satirlar.append("Ödeme yöntemine göre tahsilat (sipariş + rezervasyon):")
        for yontem in ("Nakit", "Kredi Kartı", "Mobil Ödeme", "Masada ödenecek", "Ücretsiz", "Belirtilmemiş"):
            if yontem in toplamlar:
                satirlar.append(f"  - {yontem}: {para(toplamlar[yontem])}")
        for yontem, tutar in toplamlar.items():
            if yontem not in ("Nakit", "Kredi Kartı", "Mobil Ödeme", "Masada ödenecek", "Ücretsiz", "Belirtilmemiş"):
                satirlar.append(f"  - {yontem}: {para(tutar)}")
        satirlar.extend([
            f"Toplam tahsilat: {para(toplam_tahsilat)}",
            f"Masada ödenecek bekleyen rezervasyon: {para(bekleyen_masada)}",
            f"Sipariş sayısı: {siparis_adedi}",
            f"Rezervasyon sayısı: {rezervasyon_adedi}",
            f"İptal edilen rezervasyon sayısı: {iptal['adet'] or 0}",
            "Not: İptal edilen sipariş özelliği mevcut olmadığı için sipariş iptal adedi hesaplanmaz.",
            "------------------------------------"])
        return "\n".join(satirlar)

    def surec_koordinasyonu(self, tarih=None):
        print("\n🔄 SÜREÇ KOORDİNASYONU BAŞLADI...")
        print(self.stok_kontrol_ve_tedarik())
        print(self.talep_tahmini(tarih))
        print(self.gunluk_rapor(tarih))
        print("🔄 SÜREÇ KOORDİNASYONU TAMAMLANDI.")

    def en_cok_satan(self, limit=5, tarih=None):
        gun = tarih_normalize(tarih) if tarih else None
        sql = ("SELECT u.ad, SUM(s.adet) AS adet, SUM(s.toplam_tutar) AS tutar "
               "FROM siparisler s JOIN urunler u ON s.urun_id = u.id ")
        p = []
        if gun:
            sql += "WHERE s.tarih LIKE ? "
            p.append(f"{gun}%")
        sql += "GROUP BY u.id ORDER BY adet DESC LIMIT ?"
        p.append(int(limit or 5))
        rows = self.db.fetch_all(sql, tuple(p))
        baslik = f"{gun} günü en çok satanlar:" if gun else "Tüm zamanların en çok satanları:"
        if not rows:
            return baslik + "\nHenüz satış kaydı yok."
        return baslik + "\n" + "\n".join(
            f"{i}. {x['ad']} → {x['adet']} adet / {para(x['tutar'])}" for i, x in enumerate(rows, 1))

    def stok_durumu(self, kritik=KRITIK_STOK):
        rows = self.db.fetch_all("SELECT ad, stok FROM urunler ORDER BY stok ASC")
        liste = "\n".join(f"{'🔴' if x['stok'] < kritik else '🟢'} {x['ad']}: {x['stok']} adet" for x in rows)
        n = sum(1 for x in rows if x["stok"] < kritik)
        return f"Stok durumu (kritik eşik: {kritik}):\n{liste}\nKritik seviyede {n} ürün var."


# ==========================
# 2) YAPAY ZEKA KATMANI
# ==========================
class OkumaAraclari:
    """LLM'in kullanabileceği SALT OKUNUR araçlar (yazma yetkisi yok)."""

    def __init__(self, db, rezervasyon):
        self.db = db
        self.rez = rezervasyon

    def _ro(self, sql, params=()):
        conn = self.db.get_read_only_connection()
        try:
            return conn.execute(sql, params).fetchall()
        finally:
            conn.close()

    def gunluk_ciro_getir(self, tarih=None):
        gun = tarih_normalize(tarih)
        if gun is None:
            return "Tarih anlaşılmadı."
        s = self._ro("SELECT COUNT(*) AS a, SUM(toplam_tutar) AS t FROM siparisler WHERE tarih LIKE ?",
                     (f"{gun}%",))[0]
        r = self._ro("SELECT COUNT(*) AS a, SUM(ucret) AS t FROM rezervasyonlar WHERE tarih_saat LIKE ?",
                     (f"{gun}%",))[0]
        sat, masa = s["t"] or 0.0, r["t"] or 0.0
        return (f"{gun} cirosu: Satış {para(sat)} ({s['a']} kayıt), Masa ücreti {para(masa)} "
                f"({r['a']} rezervasyon), TOPLAM {para(sat + masa)}")

    def en_cok_satan_urunler(self, limit=5, tarih=None):
        gun = tarih_normalize(tarih) if tarih else None
        sql = ("SELECT u.ad, SUM(s.adet) AS a FROM siparisler s JOIN urunler u ON s.urun_id = u.id ")
        p = []
        if gun:
            sql += "WHERE s.tarih LIKE ? "
            p.append(f"{gun}%")
        sql += "GROUP BY u.id ORDER BY a DESC LIMIT ?"
        p.append(int(limit or 5))
        rows = self._ro(sql, tuple(p))
        if not rows:
            return "Henüz satış kaydı yok."
        return "\n".join(f"{i}. {x['ad']}: {x['a']} adet" for i, x in enumerate(rows, 1))

    def stok_durumu_sorgula(self, kritik_seviye=KRITIK_STOK):
        rows = self._ro("SELECT ad, stok FROM urunler ORDER BY stok ASC")
        k = int(kritik_seviye or KRITIK_STOK)
        return "\n".join(f"{x['ad']}: {x['stok']}{' (KRİTİK)' if x['stok'] < k else ''}" for x in rows)

    def masa_musaitlik_ve_ucret(self, masa_no, tarih, baslangic, bitis):
        return self.rez.musaitlik(masa_no, tarih, baslangic, bitis)["mesaj"]

    def fonksiyonlar(self, yonetici=False):
        """Yapay zekâ araçlarını oturum rolüne göre sınırlar."""
        f = {"masa_musaitlik_ve_ucret": self.masa_musaitlik_ve_ucret}
        if yonetici:
            f.update({"gunluk_ciro_getir": self.gunluk_ciro_getir,
                      "en_cok_satan_urunler": self.en_cok_satan_urunler,
                      "stok_durumu_sorgula": self.stok_durumu_sorgula})
        return f


class LLMClient:
    """Yerel Yapay Zeka (Ollama) istemcisi: sohbet geçmişi + salt okunur araçlar."""

    MAX_GECMIS = 20

    ARAC_TANIMLARI = {
        "gunluk_ciro_getir": {
            "description": "Belirtilen günün (varsayılan bugün) cirosunu hesaplar.",
            "properties": {"tarih": {"type": "string", "description": "GG.AA.YYYY. Boşsa bugün."}},
            "required": []},
        "en_cok_satan_urunler": {
            "description": "En çok satılan ürünleri listeler.",
            "properties": {"limit": {"type": "integer"}, "tarih": {"type": "string"}},
            "required": []},
        "stok_durumu_sorgula": {
            "description": "Stoktaki ürünleri ve kritik seviyedekileri okur.",
            "properties": {"kritik_seviye": {"type": "integer"}},
            "required": []},
        "masa_musaitlik_ve_ucret": {
            "description": "Masanın müsait olup olmadığını ve ücretini hesaplar. Kayıt YAPMAZ.",
            "properties": {"masa_no": {"type": "integer"}, "tarih": {"type": "string"},
                           "baslangic": {"type": "string", "description": "HH:MM"},
                           "bitis": {"type": "string", "description": "HH:MM"}},
            "required": ["masa_no", "tarih", "baslangic", "bitis"]},
    }

    def __init__(self, model_name=LLM_MODEL):
        self.model_name = model_name
        self.system_prompt = ""
        self.gecmis = []

    def _araclar(self, fonksiyonlar):
        return [{"type": "function", "function": {
            "name": ad, "description": self.ARAC_TANIMLARI[ad]["description"],
            "parameters": {"type": "object",
                           "properties": self.ARAC_TANIMLARI[ad]["properties"],
                           "required": self.ARAC_TANIMLARI[ad]["required"]}}}
            for ad in fonksiyonlar if ad in self.ARAC_TANIMLARI]

    def _ekle(self, mesaj):
        self.gecmis.append(mesaj)
        if len(self.gecmis) > self.MAX_GECMIS:
            self.gecmis = self.gecmis[-self.MAX_GECMIS:]

    def _mesajlar(self):
        return [{"role": "system", "content": self.system_prompt}] + self.gecmis

    def ask_with_tools(self, prompt, fonksiyonlar):
        if ollama is None:
            return "🤖 Yapay zeka kütüphanesi kurulu değil (pip install ollama)."
        self._ekle({"role": "user", "content": prompt})
        try:
            resp = ollama.chat(model=self.model_name, messages=self._mesajlar(),
                               tools=self._araclar(fonksiyonlar))
            msg = resp["message"]
            calls = msg.get("tool_calls") or []
            if not calls:
                cevap = (msg.get("content") or "").strip()
                self._ekle({"role": "assistant", "content": cevap})
                return cevap

            self._ekle({"role": "assistant", "content": msg.get("content") or "",
                        "tool_calls": calls})
            for c in calls:
                ad = c["function"]["name"]
                args = c["function"].get("arguments", {}) or {}
                if ad in fonksiyonlar:
                    try:
                        sonuc = fonksiyonlar[ad](**args)
                    except Exception as e:
                        sonuc = f"Hata: {e}"
                else:
                    sonuc = "Bu araç için yetkiniz yok."
                self._ekle({"role": "tool", "content": str(sonuc)})

            final = ollama.chat(model=self.model_name, messages=self._mesajlar())
            cevap = final["message"]["content"].strip()
            self._ekle({"role": "assistant", "content": cevap})
            return cevap
        except Exception as e:
            self.gecmis.pop()  # başarısız kullanıcı mesajını geri al
            return f"🤖 Şu an yapay zekaya ulaşamıyorum, birazdan tekrar dener misin? (Detay: {e})"


# =====================
# 6) AJAN KATMANI
# =====================
class CafeAgent:
    """Doğal dildeki isteği anlar; soruya cevap verir, işlemi ilgili servise yönlendirir."""

    PERSONEL_ISLEMLERI = {"fatura_kes", "stok_kontrol", "gunluk_rapor", "en_cok_satan",
                          "talep_tahmini", "tedarik_talebi"}

    def __init__(self, sistem):
        self.s = sistem
        self.llm = LLMClient()
        self.okuma = OkumaAraclari(sistem.db, sistem.rezervasyon)
        self.baslatildi = False

    def _sistem_promptu(self):
        s = self.s
        tip = s.kullanici_tipi
        yonetici = tip == "personel" and s.kullanici["rol"] == "yonetici"
        kullanici = f"{s.kullanici['ad']} {s.kullanici['soyad']}"

        # Müşteri ve normal personel promptuna stok adedi veya yönetim verisi eklenmez.
        if yonetici:
            urunler = "\n".join(
                f"ID:{u['id']}, Ad:{u['ad']}, Fiyat:{u['fiyat']} TL, Stok:{u['stok']}"
                for u in s.siparis.urunleri_getir())
            rol_aciklama = ("YÖNETİCİ MODU: POS siparişi, rezervasyon, günlük ciro, satış raporu, en çok satanlar, stok durumu, talep tahmini, otomatik stok kontrolü, fatura ve tedarik işlemlerinde yardımcı ol. Yönetim işlemlerinde sistemin onay kurallarına uy.")
            konu = "Yönetici: satış ve ciro analizi, en çok satan ürünler, stok, talep tahmini, tedarik, fatura ve workflow süreçleri."
        else:
            urunler = "\n".join(
                f"ID:{u['id']}, Ad:{u['ad']}, Fiyat:{u['fiyat']} TL"
                for u in s.siparis.urunleri_getir())
            if tip == "musteri":
                rol_aciklama = ("MÜŞTERİ MODU: Yalnızca bu müşterinin menü, fiyat, ürün bilgisi, alerjen, kampanya, sadakat puanı, sipariş ve kendi rezervasyonları hakkında yardımcı ol. Stok miktarını, stok durumunu, başka müşterilerin verilerini veya yönetim verilerini açıklama. Müşteri stok miktarını sorarsa bu bilginin müşteri ekranında paylaşılmadığını söyle.")
                konu = "Müşteri: menüden ürün seçimi, ürün önerisi, fiyat karşılaştırması, alerjen bilgisi, kampanya, sadakat puanı, sipariş ve rezervasyon."
            else:
                rol_aciklama = ("PERSONEL MODU: POS siparişi, rezervasyon takvimi ve iptali ile ürün/hizmet bilgileri konusunda yardımcı ol. Stok miktarı, satış raporu, ciro, fatura, tedarik ve yönetim işlemlerine erişme.")
                konu = "Personel: sipariş alma, rezervasyon oluşturma/iptal ve ürün/hizmet bilgileri."

        kurallar = s.rag.load_context()
        puan = s.kullanici["sadakat_puani"] if tip == "musteri" else None
        return f"""Sen AkıllıKafe'nin samimi, pratik ve yardımsever dijital asistanısın. Türkçe konuş.
Şu an konuştuğun kişi: {kullanici} ({tip}). Bugünün tarihi: {datetime.now().strftime('%d.%m.%Y')}.
{rol_aciklama}
{f'Müşterinin mevcut sadakat puanı: {puan}. Sipariş tamamlanınca puan kazanacağını ve puan kullanım kuralını açıkla.' if puan is not None else ''}

KAFE KURALLARI:
{kurallar}

ÜRÜN MENÜSÜ:
{urunler}

YARDIMCI OLACAĞIN KONULAR:
- {konu}
- Veri tabanında bulunmayan fiyat, içerik, alerjen veya işlem sonucunu uydurma; bilinmiyorsa açıkça söyle.

KURALLAR:
1. Genel soruları doğal dilde, kısa ama faydalı cevapla. JSON kullanma.
2. Sipariş veya rezervasyon gibi işlem yapılacaksa gerekli bilgiler tamamlandıktan sonra yalnızca tek JSON nesnesi döndür.
3. Eksik bilgi varsa JSON üretme; kullanıcıya yalnızca eksik bilgiyi sor.
4. Ödeme yöntemini sen sorma; sistem sipariş sırasında ayrıca soracak.
5. Müşteriye başka müşterilerin bilgilerini, stok miktarlarını veya yönetim verilerini gösterme.
6. Personel/yönetici yetkilerini aşan işlem teklif etme.
7. Emoji kullan; gerektiğinde adım adım yönlendir.

JSON İŞLEM FORMATLARI:
- Sipariş: {{"islem": "siparis_ver", "kalemler": [{{"urun_id": 2, "adet": 2}}]}}
- Rezervasyon: {{"islem": "rezervasyon_al", "masa_no": 3, "kisi_sayisi": 4, "tarih": "20.11.2026", "baslangic": "19:00", "bitis": "21:00"}}
- Fatura (yalnızca yönetici): {{"islem": "fatura_kes", "musteri_adi": "Mehmet", "tutar": 450, "aciklama": "Yemek"}}
- Stok kontrolü (yalnızca yönetici): {{"islem": "stok_kontrol"}}
- Günlük rapor (yalnızca yönetici): {{"islem": "gunluk_rapor"}}
- En çok satanlar (yalnızca yönetici): {{"islem": "en_cok_satan", "limit": 5}}
- Talep tahmini (yalnızca yönetici): {{"islem": "talep_tahmini"}}
- Tedarik talebi (yalnızca yönetici): {{"islem": "tedarik_talebi", "urun_adi": "Latte", "adet": 20, "birim_maliyet": 45}}
"""


    @staticmethod
    def _json_cikar(metin):
        t = metin.replace("```json", "").replace("```", "").strip()
        try:
            return json.loads(t)
        except json.JSONDecodeError:
            m = re.search(r"\{.*\}", t, re.S)
            if m:
                try:
                    return json.loads(m.group(0))
                except json.JSONDecodeError:
                    return None
        return None

    def mesaj_isle(self, mesaj):
        print("🧠 Ajan düşünüyor...")
        if not self.s.kullanici or self.s.kullanici_tipi not in ("musteri", "personel"):
            return "🔒 Önce giriş yapmalısınız."

        tip = self.s.kullanici_tipi
        rol = self.s.kullanici["rol"] if tip == "personel" else None
        oturum = (tip, self.s.kullanici["id"], rol)
        # Farklı kullanıcı/rol önceki sohbet geçmişini devralamaz.
        if getattr(self, "_oturum", None) != oturum:
            self.llm.gecmis = []
            self._oturum = oturum

        # Sadakat puanı ve menü bilgileri güncel kalsın.
        self.llm.system_prompt = self._sistem_promptu()
        self.baslatildi = True
        yonetici = tip == "personel" and rol == "yonetici"
        cevap = self.llm.ask_with_tools(mesaj, self.okuma.fonksiyonlar(yonetici=yonetici))
        islem = self._json_cikar(cevap) if cevap.lstrip().startswith(("{", "`")) else None
        if isinstance(islem, dict) and "islem" in islem:
            return self._islem_yurut(islem)
        return f"🤖 {cevap}"


    def _islem_yurut(self, d):
        s = self.s
        islem = d.get("islem")
        if not s.kullanici or s.kullanici_tipi not in ("musteri", "personel"):
            return "🔒 Bu işlem için giriş yapmalısınız."

        personel = s.kullanici_tipi == "personel"
        yonetici = personel and s.kullanici["rol"] == "yonetici"
        # Yönetim işlemleri hem arayüzde hem backend ajanında rol bazında korunur.
        if islem in self.PERSONEL_ISLEMLERI and not yonetici:
            return "🔒 Bu işlem yalnızca yönetici içindir."
        if s.kullanici_tipi == "musteri" and islem not in {"siparis_ver", "rezervasyon_al"}:
            return "🔒 Müşteri hesabı bu işlemi gerçekleştiremez."

        musteri = s.kullanici if s.kullanici_tipi == "musteri" else None
        pid = s.kullanici["id"] if personel else None
        mid = s.kullanici["id"] if musteri else None

        try:
            if islem == "siparis_ver":
                kalemler = d.get("kalemler") or [{"urun_id": d.get("urun_id"), "adet": d.get("adet", 1)}]
                sepet, mesajlar = [], []
                for k in kalemler:
                    uid = k.get("urun_id") or s.siparis.urun_bul_ad(k.get("urun_ad", ""))
                    adet = int(k.get("adet", 1))
                    if not uid or adet < 1 or adet > 50:
                        mesajlar.append("Geçersiz ürün veya adet (1-50 arası olmalı).")
                        continue
                    ok, msg = s.siparis.sepete_ekle(sepet, int(uid), adet)
                    mesajlar.append(msg)
                if not sepet:
                    return "🤖 İstenen ürünler sepete eklenemedi. Ürünleri ve adetleri kontrol edin."
                return s.siparis.odemeye_gec(sepet, musteri, pid)

            if islem == "rezervasyon_al":
                ad = d.get("musteri_adi") or f"{s.kullanici['ad']} {s.kullanici['soyad']}"
                # Müşteri, kendi hesabından başka bir isim adına kayıt açamaz.
                if musteri:
                    ad = f"{musteri['ad']} {musteri['soyad']}"
                return s.rezervasyon.rezervasyon_kaydet(
                    ad, d["masa_no"], d["kisi_sayisi"], d["tarih"], d["baslangic"], d["bitis"],
                    mid, pid)
            if islem == "fatura_kes":
                return s.fatura.fatura_kaydet(d["musteri_adi"], float(d["tutar"]),
                                              d.get("aciklama", ""), pid)
            if islem == "stok_kontrol":
                return s.workflow.stok_kontrol_ve_tedarik()
            if islem == "gunluk_rapor":
                return s.workflow.gunluk_rapor(d.get("tarih"))
            if islem == "en_cok_satan":
                return s.workflow.en_cok_satan(d.get("limit", 5), d.get("tarih"))
            if islem == "talep_tahmini":
                return s.workflow.talep_tahmini(d.get("tarih"))
            if islem == "tedarik_talebi":
                urun_adi = str(d.get("urun_adi", "")).strip()
                adet = int(d.get("adet", 0))
                birim = float(d.get("birim_maliyet", -1))
                if not urun_adi or adet < 1 or birim < 0:
                    return "Tedarik talebi için ürün adı, pozitif adet ve sıfırdan küçük olmayan birim maliyet gerekli."
                urun = s.db.fetch_one("SELECT id, ad FROM urunler WHERE lower(ad)=lower(?)", (urun_adi,))
                return s.tedarik.tedarik_talebi(urun["ad"] if urun else urun_adi, adet, birim,
                                                urun["id"] if urun else None)
        except (KeyError, TypeError, ValueError) as e:
            return f"🤖 İşlem için bilgiler eksik veya hatalı görünüyor ({e}). Tekrar dener misin?"
        return "🤖 İşlem anlaşılmadı."


    def sohbet(self):
        print("\n☕ Dijital barista ile sohbet (çıkmak için: q)")
        if ollama is None:
            print("ℹ️ 'ollama' kurulu değil, sohbet çalışmaz. (pip install ollama)")
        while True:
            m = girdi("\n👤 Siz: ")
            if m.lower() in ("q", "çıkış", "exit"):
                return
            if m:
                print(f"\n{self.mesaj_isle(m)}")


# ==================================
# 7) UYGULAMA: GİRİŞ + MENÜLER
# ==================================
class KafeSistemi:
    """Tüm servisleri birbirine bağlar ve menüleri yönetir."""

    def __init__(self, db_adi=DB_ADI):
        self.db = DatabaseManager(db_adi)
        self.rag = RAGManager(KURAL_DOSYASI)
        self.onay = OnayYoneticisi(self.db)
        self.siparis = SiparisServisi(self.db, self.onay)
        self.rezervasyon = RezervasyonServisi(self.db, self.onay)
        self.fatura = FaturaServisi(self.db, self.onay)
        self.tedarik = TedarikServisi(self.db, self.onay)
        self.onay.servisler = {"siparis": self.siparis, "rezervasyon": self.rezervasyon,
                               "fatura": self.fatura, "tedarik": self.tedarik}
        self.workflow = WorkflowManager(self.db, self.onay)
        self.ajan = CafeAgent(self)
        self.kullanici = None
        self.kullanici_tipi = None

    # ---- giriş ----
    def giris_yap(self):
        while True:
            print("\n===== AKILLI KAFE SİSTEMİNE HOŞ GELDİNİZ =====")
            print("1) Müşteri olarak giriş yap")
            print("2) Personel olarak giriş yap")
            print("0) Çıkış")
            s = girdi("Seçimin: ")
            if s == "0":
                return False
            if s == "1":
                ad, soyad = girdi("Adınız: "), girdi("Soyadınız: ")
                telefon = girdi("Telefon (05XXXXXXXXX): ").replace(" ", "")
                if not ad or not soyad or not telefon.isdigit() or len(telefon) not in (10, 11):
                    print("❌ Ad ve soyad gerekli.")
                    continue
                m = self.db.fetch_one(
                    "SELECT * FROM musteriler WHERE telefon = ?", (telefon,))
                if not m:
                    self.db.execute_query(
                        "INSERT INTO musteriler (ad, soyad, telefon, kayit_tarihi) VALUES (?, ?, ?, ?)",
                        (ad, soyad, telefon, simdi_str()))
                    dogum = girdi("Doğum tarihi (GG.AA.YYYY, yoksa boş): ")
                    if dogum:
                        norm = tarih_normalize(dogum)
                        if norm:
                            self.db.execute_query("UPDATE musteriler SET dogum_tarihi=? WHERE telefon=?", (norm, telefon))
                    m = self.db.fetch_one(
                        "SELECT * FROM musteriler WHERE ad = ? AND soyad = ? ORDER BY id DESC",
                        (ad, soyad))
                    print(f"✅ Yeni müşteri kaydedildi: {ad} {soyad}")
                else:
                    print(f"✅ Hoş geldin tekrar {m['ad']} {m['soyad']}! ⭐ Sadakat puanın: {m['sadakat_puani']}")
                self.kullanici, self.kullanici_tipi = m, "musteri"
                return True
            if s == "2":
                k, sifre = girdi("Kullanıcı adı: "), getpass("Şifre: ")
                p = personel_dogrula(self.db, k, sifre)
                if p:
                    print(f"✅ Hoş geldin {p['ad']} {p['soyad']} ({p['rol']})")
                    self.kullanici, self.kullanici_tipi = p, "personel"
                    kritik = self.db.fetch_one("SELECT COUNT(*) n FROM urunler WHERE stok < ?", (KRITIK_STOK,))["n"]
                    if kritik: print(f"⚠️ Açılış uyarısı: {kritik} ürün kritik stok seviyesinde!")
                    self.log_yaz("Giriş yaptı", p["kullanici_adi"])
                    return True
                print("❌ Hatalı kullanıcı adı veya şifre.")
                continue
            print("❌ Geçersiz seçim.")

    def _yenile_musteri(self):
        if self.kullanici_tipi == "musteri":
            self.kullanici = self.db.fetch_one("SELECT * FROM musteriler WHERE id = ?",
                                               (self.kullanici["id"],))

    # ---- müşteri menüsü ----
    def musteri_menusu(self):
        while True:
            self._yenile_musteri()
            print(f"\n===== MÜŞTERİ MENÜSÜ  (⭐ {self.kullanici['sadakat_puani']} puan) =====")
            print(" 1) Menüyü gör / SİPARİŞ VER")
            print(" 2) Masa rezervasyonu yap")
            print(" 3) Rezervasyonlarım / İptal")
            print(" 4) Dijital barista ile sohbet (yapay zeka)")
            print(" 5) Siparişlerim / Tekrar sipariş")
            print(" 0) Çıkış")
            s = girdi("İşlem seç: ")
            if s == "0":
                return
            elif s == "1":
                self.siparis.siparis_menusu(self.kullanici)
            elif s == "2":
                self.rezervasyon.rezervasyon_menusu(self.kullanici, "musteri")
            elif s == "3":
                self.rezervasyon.iptal_menusu(self.kullanici["id"])
            elif s == "4":
                self.ajan.sohbet()
            elif s == "5":
                rows = self.db.fetch_all(
                    "SELECT siparis_no, MAX(tarih) AS tarih FROM siparisler "
                    "WHERE musteri_id=? GROUP BY siparis_no ORDER BY tarih DESC LIMIT 10",
                    (self.kullanici['id'],))
                for i, r in enumerate(rows, 1):
                    kalemler = self.db.fetch_all(
                        "SELECT u.ad, s.adet FROM siparisler s JOIN urunler u ON u.id=s.urun_id "
                        "WHERE s.siparis_no=? ORDER BY s.id", (r['siparis_no'],))
                    icerik = ", ".join(f"{x['adet']}x {x['ad']}" for x in kalemler) or "Ürün bilgisi yok"
                    print(f"{i}) {r['siparis_no']} - {r['tarih']} | İçerik: {icerik}")
                if rows and evet_hayir("Listeden bir önceki siparişi tekrar sepete eklemek ister misiniz?"):
                    secim = sayi_iste("Tekrarlanacak sipariş numarası:", tam=True, alt=1, ust=len(rows))
                    secilen = rows[secim - 1] if secim else None
                    last = (self.db.fetch_all("SELECT urun_id,adet FROM siparisler WHERE siparis_no=?", (secilen['siparis_no'],))
                            if secilen else [])
                    sepet=[]
                    for x in last:
                        _, ekleme_mesaji = self.siparis.sepete_ekle(sepet, x['urun_id'], x['adet'])
                        print(ekleme_mesaji)
                    if sepet:
                        print("🛒 Önceki siparişiniz sepete eklendi. İsterseniz ürünleri değiştirebilirsiniz.")
                        self.siparis.siparis_menusu(self.kullanici, baslangic_sepeti=sepet)
                    else:
                        print("⚠️ Önceki sipariş ürünleri sepete eklenemedi; ürünler kaldırılmış veya stokta olmayabilir.")
            else:
                print("Geçersiz seçim.")

    # ---- personel menüsü ----
    def _tarih_sec(self):
        if evet_hayir("Bugün için mi?"):
            return None
        return girdi("Tarih (örn 20.11.2026): ")

    def personel_menusu(self):
        yonetici = self.kullanici["rol"] == "yonetici"
        pid = self.kullanici["id"]
        while True:
            bekleyen = len(self.onay.kayitlar())
            print("\n===== YÖNETİCİ MENÜSÜ =====" if yonetici else "\n===== PERSONEL MENÜSÜ =====")
            print("1) Kasadan müşteri siparişi al")
            print("2) Rezervasyon takvimini yönet")
            print("3) Rezervasyon iptali / yönetimi")
            if yonetici:
                print("4) Workflow ve yönetim işlemleri")
                print(f"5) Onay kuyruğu ({bekleyen} bekleyen)")
                print("6) Yapay zeka asistanı")
                print("7) Ürün yönetimi")
                print("8) Gün sonu kasa kapanışı")
            else:
                print("4) Yapay zeka asistanı")
            print("0) Çıkış")
            secim = girdi("İşlem seç: ")
            if secim == "0":
                return
            elif secim == "1":
                self.siparis.siparis_menusu(None, pid)
            elif secim == "2":
                self.rezervasyon.rezervasyon_menusu(self.kullanici, "personel")
            elif secim == "3":
                self.rezervasyon.iptal_menusu(None)
            elif yonetici and secim == "4":
                self.workflow_menusu()
            elif yonetici and secim == "5":
                self.onay.menu()
            elif secim == ("6" if yonetici else "4"):
                self.ajan.sohbet()
            elif yonetici and secim == "7":
                self.urun_yonetimi()
            elif yonetici and secim == "8":
                self.kasa_kapanisi()
            else:
                print("Geçersiz seçim.")

    def log_yaz(self, islem, detay=""):
        ad = f"{self.kullanici['ad']} {self.kullanici['soyad']}" if self.kullanici else "Sistem"
        self.db.execute_query("INSERT INTO islem_log (kullanici,islem,detay,tarih) VALUES (?,?,?,?)",
                              (ad, islem, str(detay), simdi_str()))

    def urun_yonetimi(self):
        while True:
            print("\n--- ÜRÜN YÖNETİMİ ---\n1) Ürün ekle  2) Fiyat değiştir  3) Stok gir  4) Ürünleri listele  0) Geri")
            sec = girdi("Seçim: ")
            if sec == "0": return
            if sec == "4":
                for u in self.siparis.urunleri_getir(): print(f"{u['id']} - {u['ad']} | {para(u['fiyat'])} | stok {u['stok']}")
                continue
            if sec == "1":
                ad = metin_iste("Ürün adı:"); fiyat = sayi_iste("Satış fiyatı:", alt=0.01); stok = sayi_iste("Başlangıç stoku:", tam=True, alt=0)
                maliyet = sayi_iste("Birim maliyet:", alt=0)
                if ad and fiyat is not None and stok is not None and maliyet is not None:
                    self.db.execute_query("INSERT INTO urunler(ad,fiyat,stok,maliyet) VALUES(?,?,?,?)", (ad,fiyat,stok,maliyet)); self.log_yaz("Ürün eklendi",ad)
            elif sec in ("2","3"):
                uid = sayi_iste("Ürün ID:",tam=True,alt=1)
                u = self.db.fetch_one("SELECT * FROM urunler WHERE id=?",(uid,)) if uid else None
                if not u: print("Ürün bulunamadı."); continue
                if sec == "2":
                    v=sayi_iste("Yeni satış fiyatı:",alt=0.01)
                    if v is not None: self.db.execute_query("UPDATE urunler SET fiyat=? WHERE id=?",(v,uid)); self.log_yaz("Fiyat değişti",f"{u['ad']}: {v}")
                else:
                    v=sayi_iste("Yeni stok miktarı:",tam=True,alt=0)
                    if v is not None: self.db.execute_query("UPDATE urunler SET stok=? WHERE id=?",(v,uid)); self.log_yaz("Stok değişti",f"{u['ad']}: {v}")

    def kasa_kapanisi(self):
        gun=datetime.now().strftime("%Y-%m-%d")
        rows=self.db.fetch_all("SELECT odeme_yontemi,SUM(toplam_tutar) t FROM siparisler WHERE tarih LIKE ? GROUP BY odeme_yontemi",(gun+"%",))
        toplam={"Nakit":0.0,"Kredi Kartı":0.0,"Mobil Ödeme":0.0}
        for r in rows:
            if r["odeme_yontemi"] in toplam: toplam[r["odeme_yontemi"]]=r["t"] or 0.0
        print("\nGünlük POS toplamları:")
        for k,v in toplam.items(): print(f"{k}: {para(v)}")
        sayilan=sayi_iste("Kasada sayılan nakit + POS toplamı:",alt=0)
        if sayilan is None:return
        beklenen=sum(toplam.values()); fark=round(sayilan-beklenen,2)
        self.db.execute_query("INSERT INTO kasa_kapanis(tarih,nakit,kart,mobil,sayilan,beklenen,fark,personel) VALUES(?,?,?,?,?,?,?,?)",
          (simdi_str(),toplam['Nakit'],toplam['Kredi Kartı'],toplam['Mobil Ödeme'],sayilan,beklenen,fark,self.kullanici['kullanici_adi']))
        print(f"Beklenen: {para(beklenen)} | Sayılan: {para(sayilan)} | Fark: {para(fark)}")
        if fark: print("⚠️ Kasa farkı var!")
        self.log_yaz("Kasa kapanışı",f"Fark: {fark}")

    def workflow_menusu(self):
        while True:
            print("\n--- WORKFLOW / YÖNETİM MERKEZİ ---")
            print("1) Stok durumu ve kritik stok kontrolü")
            print("2) Otomatik stok kontrolü + tedarik talebi")
            print("3) Manuel tedarikçi siparişi")
            print("4) Talep tahmini")
            print("5) Günlük ciro ve rapor")
            print("6) En çok satan ürünler")
            print("7) E-Fatura")
            print("8) Tüm süreçleri çalıştır")
            print("9) Günlük kasa özeti")
            print("0) Geri")
            sec = girdi("Seçim: ")
            if sec == "0":
                return
            elif sec == "1":
                esik = sayi_iste("Kritik stok eşiği:", tam=True, alt=0)
                if esik is not None: print(self.workflow.stok_durumu(esik))
            elif sec == "2":
                print(self.workflow.stok_kontrol_ve_tedarik())
            elif sec == "3":
                self.tedarik.menu()
            elif sec == "4":
                print(self.workflow.talep_tahmini(self._tarih_sec()))
            elif sec == "5":
                print(self.workflow.gunluk_rapor(self._tarih_sec()))
            elif sec == "6":
                adet = sayi_iste("Kaç ürün listelensin?", tam=True, alt=1)
                if adet: print(self.workflow.en_cok_satan(adet, self._tarih_sec()))
            elif sec == "7":
                self.fatura.menu(self.kullanici["id"])
            elif sec == "8":
                self.workflow.surec_koordinasyonu(self._tarih_sec())
            elif sec == "9":
                print(self.workflow.gunluk_kasa_ozeti(self._tarih_sec()))
            else:
                print("Geçersiz seçim.")

    def calistir(self):
        try:
            if not self.giris_yap():
                return
            if self.kullanici_tipi == "musteri":
                self.musteri_menusu()
            else:
                self.personel_menusu()
            print("Görüşürüz! 👋")
        except (KeyboardInterrupt, EOFError):
            print("\nGörüşürüz! 👋")
        finally:
            try:
                self.db.connection.commit()
                if self.db.connection:
                    yedek = f"kafe_yedek_{datetime.now().strftime('%Y%m%d_%H%M%S')}.db"
                    with sqlite3.connect(yedek) as yedek_conn:
                        self.db.connection.backup(yedek_conn)
                    print(f"💾 Veritabanı yedeği alındı: {yedek}")
                self.db.close()
            except Exception as e:
                print(f"Yedekleme uyarısı: {e}")
                try:
                    self.db.close()
                except Exception:
                    pass


if __name__ == "__main__":
    KafeSistemi().calistir()

# -*- coding: utf-8 -*-
"""
AKILLI KAFE - CustomTkinter Masaüstü Arayüzü
akilli_kafe.py ile birlikte çalışır. İki dosya aynı klasörde bulunmalıdır.
"""
import customtkinter as ctk
from tkinter import messagebox
from datetime import datetime, timedelta
import json
import traceback
import os
from PIL import Image

import akilli_kafe as core


# -------------------- GÖRSEL AYARLAR --------------------
ctk.set_appearance_mode("dark")
ctk.set_default_color_theme("blue")

BG = "#0B1220"
SIDEBAR = "#101B2D"
PANEL = "#162338"
PANEL_2 = "#1C2D45"
BORDER = "#263A55"
TEXT = "#F4F7FB"
MUTED = "#9AAAC0"
ACCENT = "#25C6A5"
ACCENT_HOVER = "#18A98C"
GOLD = "#F4B860"
RED = "#EF6B73"
BLUE = "#6EA8FE"


def tl(value):
    return f"{float(value or 0):,.2f} TL".replace(",", "X").replace(".", ",").replace("X", ".")


def today():
    return datetime.now().strftime("%Y-%m-%d")


class AkilliKafeApp(ctk.CTk):
    def __init__(self):
        super().__init__()
        self.title("AkıllıKafe | Yönetim ve Sipariş Platformu")
        self.geometry("1520x940")
        self.minsize(1180, 760)
        self.configure(fg_color=BG)

        self.system = core.KafeSistemi()
        self.user = None
        self.user_type = None
        self.cart = []
        self.active_page = None
        self.photo_cache = {}
        self.asset_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), "assets", "menu")

        self.grid_columnconfigure(1, weight=1)
        self.grid_rowconfigure(0, weight=1)

        self.sidebar = ctk.CTkFrame(self, width=245, corner_radius=0, fg_color=SIDEBAR)
        self.sidebar.grid(row=0, column=0, sticky="nsew")
        self.sidebar.grid_propagate(False)

        self.main = ctk.CTkFrame(self, fg_color=BG, corner_radius=0)
        self.main.grid(row=0, column=1, sticky="nsew")
        self.main.grid_rowconfigure(1, weight=1)
        self.main.grid_columnconfigure(0, weight=1)

        self.build_login()

    # -------------------- ORTAK ARAYÜZ --------------------
    def clear_main(self):
        for w in self.main.winfo_children():
            w.destroy()

    def clear_sidebar(self):
        for w in self.sidebar.winfo_children():
            w.destroy()

    def header(self, title, subtitle=""):
        top = ctk.CTkFrame(self.main, fg_color="transparent")
        top.grid(row=0, column=0, sticky="ew", padx=30, pady=(25, 12))
        top.grid_columnconfigure(0, weight=1)
        ctk.CTkLabel(top, text=title, text_color=TEXT,
                     font=ctk.CTkFont(size=27, weight="bold")).grid(row=0, column=0, sticky="w")
        if subtitle:
            ctk.CTkLabel(top, text=subtitle, text_color=MUTED,
                         font=ctk.CTkFont(size=12)).grid(row=1, column=0, sticky="w", pady=(5, 0))
        if self.user:
            name = f"{self.user['ad']} {self.user['soyad']}"
            ctk.CTkLabel(top, text=name, text_color=ACCENT,
                         font=ctk.CTkFont(size=13, weight="bold")).grid(row=0, column=1, rowspan=2, padx=10)

    def content(self):
        frame = ctk.CTkScrollableFrame(self.main, fg_color="transparent",
                                       scrollbar_button_color=BORDER)
        frame.grid(row=1, column=0, sticky="nsew", padx=24, pady=(0, 24))
        return frame

    def card(self, parent, title=None, subtitle=None):
        box = ctk.CTkFrame(parent, fg_color=PANEL, corner_radius=18,
                           border_width=1, border_color=BORDER)
        if title:
            ctk.CTkLabel(box, text=title, text_color=TEXT,
                         font=ctk.CTkFont(size=16, weight="bold")).pack(anchor="w", padx=18, pady=(16, 2))
        if subtitle:
            ctk.CTkLabel(box, text=subtitle, text_color=MUTED,
                         font=ctk.CTkFont(size=11)).pack(anchor="w", padx=18, pady=(0, 10))
        return box

    def button(self, parent, text, command, color=ACCENT, hover=ACCENT_HOVER,
               text_color="#06131A", height=40, **kwargs):
        return ctk.CTkButton(parent, text=text, command=command, height=height,
                             corner_radius=10, fg_color=color, hover_color=hover,
                             text_color=text_color, font=ctk.CTkFont(size=12, weight="bold"),
                             **kwargs)

    def entry(self, parent, placeholder="", **kwargs):
        return ctk.CTkEntry(parent, placeholder_text=placeholder, height=42,
                            corner_radius=10, fg_color="#0F1A2B",
                            border_color=BORDER, text_color=TEXT, **kwargs)

    def notice(self, title, message):
        messagebox.showinfo(title, str(message))

    def error(self, message):
        messagebox.showerror("İşlem gerçekleştirilemedi", str(message))

    def run_safe(self, func):
        try:
            func()
        except Exception as exc:
            traceback.print_exc()
            self.error(f"{exc}\n\nAyrıntı terminale yazdırıldı.")

    def menu_photo(self, product_name, size=(170, 118)):
        """Ürün adına uygun yerel menü fotoğrafını yükler; fotoğraf yoksa zarif ikon gösterir."""
        name = product_name.lower()
        rules = [
    (("ana ekran",), "ana_ekran"),
    
    (("espresso",), "espresso"),

    (("ice latte",), "ice_latte"),
    (("latte",), "latte"),

    (("cappuccino",), "cappuccino"),

    (("ice americano",), "ice_americano"),
    (("americano",), "americano"),

    (("ice mocha",), "ice_mocha"),
    (("mocha",), "mocha"),

    (("brownie",), "brownie"),
    (("cheesecake",), "cheesecake"),
    (("tiramisu",), "tiramisu"),
    (("kruvasan", "croissant"), "kruvasan"),
    (("kurabiye",), "kurabiye"),
    (("pasta",), "pasta"),

    (("çay", "cay"), "cay"),
    (("limonata",), "limonata"),
    (("su", "sular", "water"), "su"),
]
        file_key = None
        for keys, key in rules:
            if any(k in name for k in keys):
                file_key = key
                break

        if file_key is None:
            return None
        path = os.path.join(self.asset_dir, file_key + ".jpg")
        cache_key = (path, size)
        if cache_key not in self.photo_cache and os.path.exists(path):
            try:
                image = Image.open(path).convert("RGB")
                self.photo_cache[cache_key] = ctk.CTkImage(light_image=image, dark_image=image, size=size)
            except Exception:
                return None
        return self.photo_cache.get(cache_key)

    def photo_label(self, parent, product_name, size=(170, 118)):
        photo = self.menu_photo(product_name, size)
        if photo:
            return ctk.CTkLabel(parent, text="", image=photo, corner_radius=12)
        return ctk.CTkLabel(parent, text="☕", text_color=GOLD, fg_color=PANEL_2,
                            corner_radius=12, font=ctk.CTkFont(size=42))

    # -------------------- GİRİŞ --------------------
    def build_login(self):
        self.clear_sidebar()
        self.clear_main()
        self.sidebar.grid_remove()
        self.main.grid_configure(column=0)
        self.grid_columnconfigure(0, weight=1)
        self.grid_columnconfigure(1, weight=0)

        wrap = ctk.CTkFrame(self.main, fg_color="#090F18", corner_radius=0)
        wrap.pack(expand=True, fill="both", padx=0, pady=0)
        wrap.grid_columnconfigure(0, weight=11)
        wrap.grid_columnconfigure(1, weight=9)
        wrap.grid_rowconfigure(0, weight=1)

        # Sol tarafta fotoğraflı, markaya özel karşılama alanı.
        visual = ctk.CTkFrame(wrap, fg_color="#1C1712", corner_radius=0)
        visual.grid(row=0, column=0, sticky="nsew", padx=(22, 10), pady=22)
        visual.grid_rowconfigure(0, weight=1)
        visual.grid_columnconfigure(0, weight=1)
        hero_photo = self.menu_photo("ana ekran", (760, 850))
        if hero_photo:
            photo_bg = ctk.CTkLabel(visual, text="", image=hero_photo)
            photo_bg.place(relx=0, rely=0, relwidth=1, relheight=1)
        shade = ctk.CTkFrame(visual, fg_color="#17120D", corner_radius=18)
        shade.place(relx=0.055, rely=0.60, relwidth=0.89, relheight=0.34)
        ctk.CTkLabel(shade, text="✦  HER YUDUMDA ÖZEL BİR AN", text_color="#F2C27B",
                     font=ctk.CTkFont(size=11, weight="bold")).pack(anchor="w", padx=25, pady=(24, 8))
        ctk.CTkLabel(shade, text="AKILLIKAFE", text_color="#FFFFFF",
                     font=ctk.CTkFont(size=38, weight="bold")).pack(anchor="w", padx=24)
        ctk.CTkLabel(shade, text="Kahveni seç. Anın tadını çıkar.\nSiparişten yönetime, her şey tek yerde.",
                     text_color="#F1E8DC", justify="left",
                     font=ctk.CTkFont(size=15)).pack(anchor="w", padx=26, pady=(8, 18))
        ctk.CTkLabel(visual, text="COFFEE  •  DESSERT  •  GOOD MOOD", text_color="#FFF4E5",
                     fg_color="#241B14", corner_radius=20,
                     font=ctk.CTkFont(size=10, weight="bold")).place(relx=0.06, rely=0.035)

        # Sağ tarafta ferah giriş kartı.
        panel = ctk.CTkFrame(wrap, fg_color="#111C2B", corner_radius=24,
                             border_width=1, border_color="#2C4056")
        panel.grid(row=0, column=1, sticky="nsew", padx=(10, 22), pady=22)
        inner = ctk.CTkFrame(panel, fg_color="transparent")
        inner.pack(fill="both", expand=True, padx=34, pady=34)
        ctk.CTkLabel(inner, text="Merhaba, hoş geldin 👋", text_color=TEXT,
                     font=ctk.CTkFont(size=29, weight="bold")).pack(anchor="w", pady=(25, 7))
        ctk.CTkLabel(inner, text="AkıllıKafe deneyimine devam etmek için\ngiriş türünü seç.",
                     text_color="#A8B7C9", justify="left",
                     font=ctk.CTkFont(size=13)).pack(anchor="w", pady=(0, 24))
        tabs = ctk.CTkTabview(inner, fg_color="#1A2A3D", corner_radius=16,
                             segmented_button_selected_color="#D99B52",
                             segmented_button_selected_hover_color="#C7863C",
                             segmented_button_unselected_color="#263A50",
                             segmented_button_unselected_hover_color="#344B63",
                             text_color="#FFFFFF")
        tabs.pack(fill="both", expand=True)
        customer = tabs.add("Müşteri")
        staff = tabs.add("Personel / Yönetici")
        ctk.CTkLabel(customer, text="Müşteri bilgileri", text_color="#F1C58C",
                     font=ctk.CTkFont(size=14, weight="bold")).pack(anchor="w", padx=18, pady=(23, 4))
        self.login_name = self.entry(customer, "Adınız")
        self.login_name.pack(fill="x", padx=18, pady=(12, 8))
        self.login_surname = self.entry(customer, "Soyadınız")
        self.login_surname.pack(fill="x", padx=18, pady=8)
        self.login_phone = self.entry(customer, "Telefon (05XXXXXXXXX)")
        self.login_phone.pack(fill="x", padx=18, pady=8)
        self.login_birth = self.entry(customer, "Doğum tarihi (GG.AA.YYYY) - isteğe bağlı")
        self.login_birth.pack(fill="x", padx=18, pady=8)
        self.button(customer, "☕  MENÜYE GİRİŞ YAP", self.customer_login,
                    color="#D99B52", hover="#C7863C", text_color="#20150C", height=48
                    ).pack(fill="x", padx=18, pady=(18, 22))
        ctk.CTkLabel(staff, text="Yetkili personel girişi", text_color="#F1C58C",
                     font=ctk.CTkFont(size=14, weight="bold")).pack(anchor="w", padx=18, pady=(32, 8))
        self.staff_username = self.entry(staff, "Kullanıcı adı")
        self.staff_username.pack(fill="x", padx=18, pady=10)
        self.staff_password = self.entry(staff, "Şifre", show="●")
        self.staff_password.pack(fill="x", padx=18, pady=10)
        self.button(staff, "GÜVENLİ GİRİŞ YAP  →", self.staff_login,
                    color="#D99B52", hover="#C7863C", text_color="#20150C", height=48
                    ).pack(fill="x", padx=18, pady=20)
        ctk.CTkLabel(staff, text="Erişim ve ekranlar, hesabın rolüne göre açılır.",
                     text_color=MUTED, font=ctk.CTkFont(size=10)).pack(pady=4)
        ctk.CTkLabel(inner, text="GÜVENLİ • HIZLI • KOLAY KULLANIM", text_color="#7F94AA",
                     font=ctk.CTkFont(size=9, weight="bold")).pack(anchor="center", pady=(18, 0))

    def customer_login(self):
        ad = self.login_name.get().strip()
        soyad = self.login_surname.get().strip()
        telefon = self.login_phone.get().replace(" ", "").strip()
        if not ad or not soyad or not telefon.isdigit() or len(telefon) not in (10, 11):
            return self.error("Ad, soyad ve geçerli telefon numarası girin.")

        row = self.system.db.fetch_one("SELECT * FROM musteriler WHERE telefon = ?", (telefon,))
        if not row:
            self.system.db.execute_query(
                "INSERT INTO musteriler (ad, soyad, telefon, kayit_tarihi) VALUES (?, ?, ?, ?)",
                (ad, soyad, telefon, core.simdi_str()))
            birth = self.login_birth.get().strip()
            if birth:
                normalized = core.tarih_normalize(birth)
                if not normalized:
                    return self.error("Doğum tarihi GG.AA.YYYY biçiminde olmalı.")
                self.system.db.execute_query("UPDATE musteriler SET dogum_tarihi=? WHERE telefon=?",
                                             (normalized, telefon))
            row = self.system.db.fetch_one("SELECT * FROM musteriler WHERE telefon = ?", (telefon,))
        self.user, self.user_type = row, "musteri"
        self.system.kullanici, self.system.kullanici_tipi = row, "musteri"
        self.build_workspace()

    def staff_login(self):
        username = self.staff_username.get().strip()
        password = self.staff_password.get()
        person = core.personel_dogrula(self.system.db, username, password)
        if not person:
            return self.error("Kullanıcı adı veya şifre hatalı.")
        self.user, self.user_type = person, "personel"
        self.system.kullanici, self.system.kullanici_tipi = person, "personel"
        self.system.log_yaz("Giriş yaptı", person["kullanici_adi"])
        self.build_workspace()

    # -------------------- ANA PANEL / NAVİGASYON --------------------
    @property
    def is_manager(self):
        return self.user_type == "personel" and self.user["rol"] == "yonetici"

    def build_workspace(self):
        self.sidebar.grid()
        self.main.grid_configure(column=1)
        self.grid_columnconfigure(0, weight=0)
        self.grid_columnconfigure(1, weight=1)
        self.clear_sidebar()
        self.make_sidebar()
        self.show_dashboard()

    def make_sidebar(self):
        is_customer = self.user_type == "musteri"
        role = "YÖNETİCİ" if self.is_manager else ("PERSONEL" if self.user_type == "personel" else "MÜŞTERİ")
        brand_color = "#D99B52" if is_customer else ACCENT
        ctk.CTkLabel(self.sidebar, text="☕  AKILLIKAFE", text_color=TEXT,
                     font=ctk.CTkFont(size=21, weight="bold")).pack(anchor="w", padx=22, pady=(28, 4))
        ctk.CTkLabel(self.sidebar, text="COFFEE • DESSERT • GOOD MOOD" if is_customer else "SMART CAFE MANAGEMENT",
                     text_color=brand_color, font=ctk.CTkFont(size=9, weight="bold")).pack(anchor="w", padx=24, pady=(0, 26))
        ctk.CTkLabel(self.sidebar, text=f"{self.user['ad']} {self.user['soyad']}\n{role}",
                     text_color=MUTED, justify="left",
                     font=ctk.CTkFont(size=12, weight="bold")).pack(anchor="w", padx=22, pady=(0, 20))

        if is_customer:
            nav = [
                ("⌂", "Ana Sayfa", self.show_dashboard),
                ("☕", "Menü & Sipariş", self.show_orders),
                ("▦", "Rezervasyonlarım", self.show_reservations),
                ("◷", "Siparişlerim", self.show_history),
                ("✦", "Dijital Barista", self.show_chat),
            ]
        elif self.is_manager:
            nav = [
                ("⌂", "Genel Bakış", self.show_dashboard),
                ("☕", "POS / Sipariş", self.show_orders),
                ("▦", "Rezervasyonlar", self.show_reservations),
                ("◷", "Sipariş Geçmişi", self.show_history),
                ("✦", "Yapay Zeka Barista", self.show_chat),
                ("▤", "Ürün & Stok", self.show_inventory),
                ("▣", "Günlük Rapor", self.show_reports),
                ("✓", "Onay Merkezi", self.show_approvals),
                ("₺", "Fatura / Tedarik", self.show_finance),
                ("⚙", "Kasa Kapanışı", self.show_cash),
            ]
        else:
            nav = [
                ("⌂", "Personel Paneli", self.show_dashboard),
                ("☕", "POS / Sipariş", self.show_orders),
                ("▦", "Rezervasyonlar", self.show_reservations),
                ("✦", "Yapay Zeka Barista", self.show_chat),
            ]

        for icon, label, command in nav:
            b = ctk.CTkButton(self.sidebar, text=f"{icon}    {label}", command=lambda c=command: self.run_safe(c),
                              anchor="w", height=43, corner_radius=10,
                              fg_color="transparent", hover_color=PANEL_2,
                              text_color=TEXT, font=ctk.CTkFont(size=12))
            b.pack(fill="x", padx=13, pady=3)

        ctk.CTkFrame(self.sidebar, fg_color=BORDER, height=1).pack(fill="x", padx=18, pady=(22, 12))
        self.button(self.sidebar, "ÇIKIŞ YAP", self.logout, color="#34465E",
                    hover="#435A77", text_color=TEXT).pack(fill="x", padx=16, pady=8, side="bottom")


    def page(self, title, subtitle=""):
        self.clear_main()
        self.header(title, subtitle)
        self.active_page = self.content()
        return self.active_page

    def logout(self):
        self.user = None
        self.user_type = None
        self.cart = []
        self.system.kullanici = None
        self.system.kullanici_tipi = None
        self.system.ajan.llm.gecmis = []
        self.system.ajan._oturum = None
        self.system.ajan.baslatildi = False
        self.build_login()

    # -------------------- GENEL BAKIŞ --------------------
    def show_dashboard(self):
        if self.user_type == "musteri":
            return self.show_customer_dashboard()
        if not self.is_manager:
            return self.show_staff_dashboard()

        p = self.page("Yönetici Genel Bakış", "AkıllıKafe operasyonlarının yönetim özeti.")
        db = self.system.db
        products = db.fetch_one("SELECT COUNT(*) n FROM urunler")["n"]
        low = db.fetch_one("SELECT COUNT(*) n FROM urunler WHERE stok < ?", (core.KRITIK_STOK,))["n"]
        pending = db.fetch_one("SELECT COUNT(*) n FROM onay_kuyrugu")["n"]
        sales = db.fetch_one("SELECT COALESCE(SUM(toplam_tutar),0) t FROM siparisler WHERE tarih LIKE ?",
                             (today() + "%",))["t"]
        stats = ctk.CTkFrame(p, fg_color="transparent")
        stats.pack(fill="x", pady=(0, 18))
        for i in range(4):
            stats.grid_columnconfigure(i, weight=1)
        values = [
            ("BUGÜNKÜ SATIŞ", tl(sales), "Sipariş cirosu", ACCENT),
            ("ÜRÜN SAYISI", str(products), "Menüdeki ürünler", BLUE),
            ("KRİTİK STOK", str(low), "Kontrol gerektiren ürün", RED if low else ACCENT),
            ("ONAY BEKLEYEN", str(pending), "Yönetici işlem kuyruğu", GOLD),
        ]
        for i, (label, value, desc, color) in enumerate(values):
            c = self.card(stats)
            c.grid(row=0, column=i, sticky="nsew", padx=6)
            ctk.CTkLabel(c, text=label, text_color=MUTED,
                         font=ctk.CTkFont(size=10, weight="bold")).pack(anchor="w", padx=16, pady=(16, 7))
            ctk.CTkLabel(c, text=value, text_color=color,
                         font=ctk.CTkFont(size=23, weight="bold")).pack(anchor="w", padx=16)
            ctk.CTkLabel(c, text=desc, text_color=MUTED,
                         font=ctk.CTkFont(size=10)).pack(anchor="w", padx=16, pady=(3, 16))

        lower = ctk.CTkFrame(p, fg_color="transparent")
        lower.pack(fill="both", expand=True)
        lower.grid_columnconfigure(0, weight=1)
        lower.grid_columnconfigure(1, weight=1)
        quick = self.card(lower, "Yönetim Kısayolları", "Sık kullanılan yönetim ekranları")
        quick.grid(row=0, column=0, sticky="nsew", padx=(0, 8), pady=5)
        self.button(quick, "☕  POS / Sipariş", self.show_orders).pack(fill="x", padx=16, pady=(12, 6))
        self.button(quick, "▦  Rezervasyonlar", self.show_reservations, color=BLUE, hover="#568FE0").pack(fill="x", padx=16, pady=6)
        self.button(quick, "✓  Onay Merkezi", self.show_approvals, color=GOLD, hover="#D89C42").pack(fill="x", padx=16, pady=(6, 16))
        recent = self.card(lower, "Son Siparişler", "Sisteme kaydedilen son işlemler")
        recent.grid(row=0, column=1, sticky="nsew", padx=(8, 0), pady=5)
        rows = db.fetch_all("""SELECT siparis_no, MAX(tarih) tarih, SUM(toplam_tutar) toplam
                               FROM siparisler GROUP BY siparis_no ORDER BY MAX(tarih) DESC LIMIT 6""")
        if not rows:
            ctk.CTkLabel(recent, text="Henüz sipariş kaydı bulunmuyor.", text_color=MUTED).pack(padx=16, pady=28)
        for r in rows:
            line = ctk.CTkFrame(recent, fg_color=PANEL_2, corner_radius=9)
            line.pack(fill="x", padx=13, pady=4)
            ctk.CTkLabel(line, text=r["siparis_no"] or "Sipariş", text_color=TEXT,
                         font=ctk.CTkFont(size=11, weight="bold")).pack(side="left", padx=10, pady=9)
            ctk.CTkLabel(line, text=tl(r["toplam"]), text_color=ACCENT,
                         font=ctk.CTkFont(size=11, weight="bold")).pack(side="right", padx=10)

    def show_customer_dashboard(self):
        p = self.page("Hoş Geldin, " + self.user["ad"] + " ☕", "Bugün kendine güzel bir kahve molası ver.")
        hero = ctk.CTkFrame(p, fg_color="#241B14", corner_radius=22, border_width=1, border_color="#59432F")
        hero.pack(fill="x", pady=(0, 16))
        hero.grid_columnconfigure(0, weight=1)
        ctk.CTkLabel(hero, text="AKILLIKAFE", text_color="#F2C27B",
                     font=ctk.CTkFont(size=13, weight="bold")).grid(row=0, column=0, sticky="w", padx=24, pady=(22, 4))
        ctk.CTkLabel(hero, text="Kahven hazır olduğunda güzel şeyler başlar.", text_color="#FFFFFF",
                     font=ctk.CTkFont(size=23, weight="bold")).grid(row=1, column=0, sticky="w", padx=24, pady=(0, 7))
        ctk.CTkLabel(hero, text="Menümüzü keşfet, favorini seç ve siparişini kolayca oluştur.", text_color="#E5D7C8",
                     font=ctk.CTkFont(size=12)).grid(row=2, column=0, sticky="w", padx=24, pady=(0, 20))
        points = int(self.user["sadakat_puani"] or 0)
        loyalty = self.card(p, "⭐ Sadakat Kartın", "Her siparişinde puan biriktir.")
        loyalty.pack(fill="x", pady=(0, 16))
        ctk.CTkLabel(loyalty, text=str(points), text_color=GOLD,
                     font=ctk.CTkFont(size=34, weight="bold")).pack(anchor="w", padx=20, pady=(8, 0))
        ctk.CTkLabel(loyalty, text=f"Bir sonraki ücretsiz kahve için {max(0, core.SADAKAT_ESIGI - (points % core.SADAKAT_ESIGI))} puanlık ilerleme kaldı.",
                     text_color=MUTED, font=ctk.CTkFont(size=11)).pack(anchor="w", padx=20, pady=(0, 15))
        actions = ctk.CTkFrame(p, fg_color="transparent")
        actions.pack(fill="x")
        for i in range(3):
            actions.grid_columnconfigure(i, weight=1)
        cards = [
            ("☕", "Menüyü Keşfet", "İçecek ve tatlılarımızı incele.", self.show_orders, "#D99B52"),
            ("▦", "Masa Ayırt", "Kendine güzel bir yer seç.", self.show_reservations, BLUE),
            ("✦", "Dijital Barista", "Sorularını asistanımıza sor.", self.show_chat, ACCENT),
        ]
        for i, (ico, title, desc, command, color) in enumerate(cards):
            box = self.card(actions)
            box.grid(row=0, column=i, sticky="nsew", padx=5)
            ctk.CTkLabel(box, text=ico, text_color=color, font=ctk.CTkFont(size=30)).pack(anchor="w", padx=16, pady=(15, 3))
            ctk.CTkLabel(box, text=title, text_color=TEXT, font=ctk.CTkFont(size=14, weight="bold")).pack(anchor="w", padx=16)
            ctk.CTkLabel(box, text=desc, text_color=MUTED, font=ctk.CTkFont(size=10)).pack(anchor="w", padx=16, pady=(4, 12))
            self.button(box, "AÇ  →", command, color=color,
                        hover="#C7863C" if color == "#D99B52" else ACCENT_HOVER,
                        text_color="#20150C" if color == "#D99B52" else "#06131A").pack(fill="x", padx=12, pady=(0, 14))

        recent = self.card(p, "Son Siparişlerim", "Yalnızca hesabına ait siparişler")
        recent.pack(fill="x", pady=(16, 0))
        rows = self.system.db.fetch_all(
            "SELECT siparis_no, MAX(tarih) tarih, SUM(toplam_tutar) toplam FROM siparisler WHERE musteri_id=? GROUP BY siparis_no ORDER BY tarih DESC LIMIT 3",
            (self.user["id"],))
        if not rows:
            ctk.CTkLabel(recent, text="Henüz siparişin bulunmuyor. İlk siparişini menüden oluşturabilirsin.",
                         text_color=MUTED).pack(anchor="w", padx=18, pady=18)
        for r in rows:
            ctk.CTkLabel(recent, text=f"{r['siparis_no'] or 'Sipariş'}  •  {r['tarih']}  •  {tl(r['toplam'])}",
                         text_color=TEXT, font=ctk.CTkFont(size=11)).pack(anchor="w", padx=18, pady=7)

    def show_staff_dashboard(self):
        p = self.page("Personel Paneli", "Sipariş ve rezervasyon işlemlerine hızlı erişim.")
        ctk.CTkLabel(p, text=f"Merhaba {self.user['ad']}, kolay gelsin.", text_color=TEXT,
                     font=ctk.CTkFont(size=23, weight="bold")).pack(anchor="w", pady=(8, 18))
        actions = ctk.CTkFrame(p, fg_color="transparent")
        actions.pack(fill="x")
        for i in range(3):
            actions.grid_columnconfigure(i, weight=1)
        for i, (title, desc, command, color) in enumerate([
            ("POS / Sipariş", "Müşteri siparişi oluştur", self.show_orders, ACCENT),
            ("Rezervasyonlar", "Masa takvimini yönet", self.show_reservations, BLUE),
            ("Dijital Barista", "Kafe asistanını kullan", self.show_chat, GOLD),
        ]):
            box = self.card(actions)
            box.grid(row=0, column=i, sticky="nsew", padx=5)
            ctk.CTkLabel(box, text=title, text_color=TEXT, font=ctk.CTkFont(size=15, weight="bold")).pack(anchor="w", padx=16, pady=(18, 5))
            ctk.CTkLabel(box, text=desc, text_color=MUTED, font=ctk.CTkFont(size=10)).pack(anchor="w", padx=16, pady=(0, 12))
            self.button(box, "AÇ  →", command, color=color).pack(fill="x", padx=12, pady=(0, 14))


    # -------------------- SİPARİŞ / MENÜ --------------------
    def show_orders(self):
        p = self.page("Sipariş ve Menü", "Ürünleri inceleyin, sepete ekleyin ve siparişi tamamlayın.")
        top = ctk.CTkFrame(p, fg_color="transparent")
        top.pack(fill="x")
        top.grid_columnconfigure(0, weight=1)
        self.order_search = self.entry(top, "Ürün ara...")
        self.order_search.grid(row=0, column=0, sticky="ew", padx=(0, 10))
        self.button(top, "Ara", self.refresh_products, width=90).grid(row=0, column=1)
        body = ctk.CTkFrame(p, fg_color="transparent")
        body.pack(fill="both", expand=True, pady=14)
        body.grid_columnconfigure(0, weight=3)
        body.grid_columnconfigure(1, weight=2)
        # Ana sayfanın zaten kendi kaydırma alanı var. Burada ikinci bir
        # CTkScrollableFrame kullanmak iç içe Canvas/kaydırma alanı oluşturup
        # hızlı kaydırmada kartların üst üste binmiş gibi görünmesine yol açabiliyor.
        # Normal frame kullanınca tüm menü ana sayfanın tek kaydırma alanıyla hareket eder.
        self.product_area = ctk.CTkFrame(body, fg_color="transparent", corner_radius=0)
        self.product_area.grid(row=0, column=0, sticky="new", padx=(0, 10))
        self.cart_area = self.card(body, "Sepetim", "Seçtiğiniz ürünler")
        self.cart_area.grid(row=0, column=1, sticky="nsew")
        self.refresh_products()
        self.refresh_cart()

    def refresh_products(self):
        if not hasattr(self, "product_area") or not self.product_area.winfo_exists():
            return
        for w in self.product_area.winfo_children():
            w.destroy()
        term = self.order_search.get().strip().lower() if hasattr(self, "order_search") else ""
        rows = self.system.siparis.urunleri_getir()
        groups = {"kahve": ("KAHVELER", "☕", "Günün favori kahveleri"),
                  "tatli": ("TATLILAR", "🍰", "Kahvenin yanına küçük mutluluklar"),
                  "icecek": ("SOĞUK & SICAK İÇECEKLER", "🥤", "Serinleten ve ferahlatan seçenekler")}
        for category, (label, icon, desc) in groups.items():
            filtered = [u for u in rows if core.kategori_bul(u["ad"]) == category and term in u["ad"].lower()]
            if not filtered:
                continue
            section = ctk.CTkFrame(self.product_area, fg_color="transparent")
            section.pack(fill="x", pady=(10, 14))
            ctk.CTkLabel(section, text=f"{icon}  {label}", text_color="#F0C18A",
                         font=ctk.CTkFont(size=17, weight="bold")).pack(anchor="w", pady=(2, 2))
            ctk.CTkLabel(section, text=desc, text_color=MUTED,
                         font=ctk.CTkFont(size=10)).pack(anchor="w", pady=(0, 10))
            grid = ctk.CTkFrame(section, fg_color="transparent")
            grid.pack(fill="x")
            for col in range(3):
                grid.grid_columnconfigure(col, weight=1, uniform=f"{category}_cards")
            for index, u in enumerate(filtered):
                r, col = divmod(index, 3)
                card = ctk.CTkFrame(grid, fg_color="#172638", corner_radius=16,
                                    border_width=1, border_color="#2B4058", width=190, height=255)
                card.grid(row=r, column=col, sticky="nsew", padx=5, pady=5)
                card.grid_propagate(False)
                photo = self.photo_label(card, u["ad"], (168, 112))
                photo.pack(fill="x", padx=9, pady=(9, 7))
                ctk.CTkLabel(card, text=u["ad"], text_color=TEXT,
                             font=ctk.CTkFont(size=13, weight="bold"),
                             anchor="w").pack(fill="x", padx=11, pady=(1, 2))
                if self.user_type == "personel":
                    ctk.CTkLabel(card, text=f"Stok: {u['stok']}",
                                 text_color=RED if int(u["stok"]) <= core.KRITIK_STOK else MUTED,
                                 font=ctk.CTkFont(size=9)).pack(anchor="w", padx=11)
                bottom = ctk.CTkFrame(card, fg_color="transparent")
                bottom.pack(side="bottom", fill="x", padx=9, pady=9)
                ctk.CTkLabel(bottom, text=tl(u["fiyat"]), text_color="#F2C27B",
                             font=ctk.CTkFont(size=13, weight="bold")).pack(side="left", padx=(2, 0))
                self.button(bottom, "+ Ekle", lambda item=u: self.add_to_cart(item),
                            color="#D99B52", hover="#C7863C", text_color="#20150C",
                            width=76, height=30, state="normal" if u["stok"] > 0 else "disabled").pack(side="right")

    def add_to_cart(self, product):
        dialog = ctk.CTkInputDialog(text=f"{product['ad']} kaç adet eklensin?", title="Sepete Ekle")
        raw = dialog.get_input()
        if raw is None:
            return
        try:
            qty = int(raw)
            ok, msg = self.system.siparis.sepete_ekle(self.cart, product["id"], qty)
            if not ok:
                if self.user_type == "musteri" and "stok" in msg.lower():
                    return self.error("Bu ürün şu anda istediğiniz adet için siparişe uygun değil.")
                return self.error(msg)
            self.refresh_cart()
        except ValueError:
            self.error("Adet tam sayı olmalıdır.")

    def refresh_cart(self):
        if not hasattr(self, "cart_area") or not self.cart_area.winfo_exists():
            return
        for w in self.cart_area.winfo_children():
            w.destroy()
        total = sum(x["fiyat"] * x["adet"] for x in self.cart)
        if not self.cart:
            ctk.CTkLabel(self.cart_area, text="Sepetiniz şu an boş.", text_color=MUTED).pack(pady=25)
        for item in self.cart:
            line = ctk.CTkFrame(self.cart_area, fg_color=PANEL_2, corner_radius=9)
            line.pack(fill="x", padx=12, pady=4)
            ctk.CTkLabel(line, text=f"{item['adet']} × {item['ad']}", text_color=TEXT,
                         font=ctk.CTkFont(size=11)).pack(side="left", padx=10, pady=10)
            ctk.CTkLabel(line, text=tl(item["fiyat"] * item["adet"]), text_color=GOLD,
                         font=ctk.CTkFont(size=10, weight="bold")).pack(side="right", padx=8)
            self.button(line, "×", lambda i=item: self.remove_cart_item(i),
                        color="#65343D", hover="#85424D", text_color=TEXT, width=30, height=28).pack(side="right", padx=4)
        ctk.CTkLabel(self.cart_area, text=f"ARA TOPLAM   {tl(total)}", text_color=TEXT,
                     font=ctk.CTkFont(size=16, weight="bold")).pack(anchor="e", padx=16, pady=(18, 8))
        if self.user_type == "personel":
            self.student_var = ctk.BooleanVar(value=False)
            ctk.CTkCheckBox(self.cart_area, text="Öğrenci kimliği personelce doğrulandı",
                            variable=self.student_var, text_color=MUTED,
                            fg_color=ACCENT, hover_color=ACCENT_HOVER).pack(anchor="w", padx=14, pady=5)
        self.pay_method = ctk.CTkOptionMenu(self.cart_area, values=["Nakit", "Kredi Kartı", "Mobil Ödeme"],
                                           fg_color=PANEL_2, button_color=ACCENT,
                                           button_hover_color=ACCENT_HOVER)
        self.pay_method.pack(fill="x", padx=14, pady=8)
        self.button(self.cart_area, "SİPARİŞİ TAMAMLA", self.complete_order).pack(fill="x", padx=14, pady=(8, 8))
        self.button(self.cart_area, "Sepeti Temizle", self.clear_cart, color="#34465E",
                    hover="#435A77", text_color=TEXT).pack(fill="x", padx=14, pady=(0, 16))

    def remove_cart_item(self, item):
        self.cart.remove(item)
        self.refresh_cart()

    def clear_cart(self):
        self.cart.clear()
        self.refresh_cart()

    def complete_order(self):
        if not self.cart:
            return self.error("Sepet boş.")
        customer = self.user if self.user_type == "musteri" else None
        student = bool(getattr(self, "student_var", None).get()) if self.user_type == "personel" else False
        birthday = False
        if customer and customer["dogum_tarihi"]:
            try:
                birth = datetime.strptime(customer["dogum_tarihi"], "%Y-%m-%d")
                birthday = (birth.month, birth.day) == (datetime.now().month, datetime.now().day)
            except Exception:
                pass
        loyalty = customer["sadakat_puani"] if customer else 0
        calc = self.system.siparis.hesapla(self.cart, loyalty, student, birthday)
        details = "\n".join(f"{x['adet']} × {x['ad']}  |  {tl(x['net'])}" for x in calc["satirlar"])
        details += f"\n\nAra toplam: {tl(calc['ara_toplam'])}"
        details += f"\nİndirim: {tl(calc['ara_toplam'] - calc['toplam'])}"
        details += f"\nÖDENECEK: {tl(calc['toplam'])}"
        if calc["bedava_adet"]:
            details += f"\nSadakat hediyesi: {calc['bedava_adet']} kahve"
        if not messagebox.askyesno("Sipariş Onayı", details + "\n\nSiparişi onaylıyor musunuz?"):
            return

        payment = self.pay_method.get()
        items = [{"urun_id": x["urun_id"], "ad": x["ad"], "adet": x["adet"],
                  "birim_fiyat": x["fiyat"], "net_tutar": x["net"]} for x in calc["satirlar"]]
        customer_id = customer["id"] if customer else None
        staff_id = self.user["id"] if self.user_type == "personel" else None

        if calc["toplam"] >= core.SIPARIS_LIMIT:
            result = self.system.onay.onay_ekle("siparis", {
                "kalemler": items, "toplam": calc["toplam"], "odeme_yontemi": payment,
                "musteri_id": customer_id, "personel_id": staff_id,
                "kullanilan_puan": calc["bedava_adet"] * core.SADAKAT_ESIGI,
                "kazanilan_puan": sum(x["adet"] for x in items)}, aninda=False)
            self.cart.clear()
            self.refresh_cart()
            return self.notice("Yönetici Onayı", result)

        result = self.system.siparis.siparis_isle(items, payment, customer_id, staff_id)
        if not result["basarili"]:
            return self.error(result["mesaj"])
        if customer:
            new_points = loyalty - calc["bedava_adet"] * core.SADAKAT_ESIGI + sum(x["adet"] for x in items)
            self.system.db.execute_query("UPDATE musteriler SET sadakat_puani=? WHERE id=?",
                                         (new_points, customer_id))
            self.user = self.system.db.fetch_one("SELECT * FROM musteriler WHERE id=?", (customer_id,))
            self.system.kullanici = self.user
        self.cart.clear()
        self.refresh_cart()
        self.notice("Sipariş Tamamlandı",
                    f"Sipariş başarıyla kaydedildi.\nSipariş No: {result['siparis_no']}\nTutar: {tl(calc['toplam'])}\nÖdeme: {payment}")
        self.show_dashboard()

    # -------------------- REZERVASYON --------------------
    def show_reservations(self):
        p = self.page("Rezervasyon Yönetimi", "Masa uygunluğunu kontrol edin, rezervasyon oluşturun veya iptal edin.")
        form = self.card(p, "Yeni Rezervasyon", "Çalışma saatleri, masa kapasitesi ve çakışma kontrolleri uygulanır.")
        form.pack(fill="x", pady=(0, 14))
        grid = ctk.CTkFrame(form, fg_color="transparent")
        grid.pack(fill="x", padx=15, pady=8)
        for i in range(4):
            grid.grid_columnconfigure(i, weight=1)
        self.res_date = self.entry(grid, "Tarih: YYYY-AA-GG")
        self.res_date.insert(0, (datetime.now() + timedelta(days=1)).strftime("%Y-%m-%d"))
        self.res_date.grid(row=0, column=0, padx=5, pady=6, sticky="ew")
        self.res_table = self.entry(grid, "Masa no")
        self.res_table.grid(row=0, column=1, padx=5, pady=6, sticky="ew")
        self.res_start = self.entry(grid, "Başlangıç (18:00)")
        self.res_start.grid(row=0, column=2, padx=5, pady=6, sticky="ew")
        self.res_end = self.entry(grid, "Bitiş (20:00)")
        self.res_end.grid(row=0, column=3, padx=5, pady=6, sticky="ew")
        self.res_people = self.entry(grid, "Kişi sayısı")
        self.res_people.grid(row=1, column=0, padx=5, pady=6, sticky="ew")
        self.res_name = self.entry(grid, "Müşteri ad soyad (personel için)")
        if self.user_type == "personel":
            self.res_name.grid(row=1, column=1, columnspan=2, padx=5, pady=6, sticky="ew")
        self.res_payment = ctk.CTkOptionMenu(grid, values=["Nakit", "Kredi Kartı", "Mobil Ödeme"],
                                             fg_color=PANEL_2, button_color=ACCENT)
        self.res_payment.grid(row=1, column=3, padx=5, pady=6, sticky="ew")
        self.button(form, "UYGUNLUĞU KONTROL ET", self.check_reservation,
                    color=BLUE, hover="#568FE0").pack(anchor="e", padx=20, pady=(4, 8))
        self.button(form, "REZERVASYONU OLUŞTUR", self.create_reservation).pack(anchor="e", padx=20, pady=(0, 16))

        listing = self.card(p, "Mevcut Rezervasyonlar")
        listing.pack(fill="both", expand=True)
        rows = (self.system.rezervasyon.rezervasyonlarim(self.user["id"])
                if self.user_type == "musteri" else self.system.rezervasyon.rezervasyonlarim())
        for r, _ in rows:
            row = ctk.CTkFrame(listing, fg_color=PANEL_2, corner_radius=9)
            row.pack(fill="x", padx=12, pady=4)
            info = f"{r['musteri_adi']}  •  Masa {r['masa_no']}  •  {r['kisi_sayisi']} kişi  •  {r['tarih_saat']}  •  {tl(r['ucret'])}"
            ctk.CTkLabel(row, text=info, text_color=TEXT,
                         font=ctk.CTkFont(size=11)).pack(side="left", padx=12, pady=11)
            self.button(row, "İptal", lambda rid=r["id"], start=r["tarih_saat"]: self.cancel_reservation(rid, start),
                        color="#65343D", hover="#85424D", text_color=TEXT, width=70, height=30).pack(side="right", padx=8)

    def reservation_values(self):
        date = core.tarih_normalize(self.res_date.get())
        table = int(self.res_table.get())
        start, end = self.res_start.get().strip(), self.res_end.get().strip()
        people = int(self.res_people.get())
        if not date or people < 1:
            raise ValueError("Tarih veya kişi sayısı geçersiz.")
        core.dakika(start)
        core.dakika(end)
        return date, table, start, end, people

    def check_reservation(self):
        try:
            date, table, start, end, people = self.reservation_values()
            self.system.rezervasyon._kisi_sayisi = people
            info = self.system.rezervasyon.musaitlik(table, date, start, end)
            self.system.rezervasyon._kisi_sayisi = 0
            self.notice("Masa Uygunluğu", info["mesaj"] + (f"\nTahmini ücret: {tl(info['ucret'])}" if info["musait"] else ""))
        except Exception as e:
            self.error(e)

    def create_reservation(self):
        try:
            date, table, start, end, people = self.reservation_values()
            self.system.rezervasyon._kisi_sayisi = people
            info = self.system.rezervasyon.musaitlik(table, date, start, end)
            self.system.rezervasyon._kisi_sayisi = 0
            if not info["musait"]:
                return self.error(info["mesaj"])
            if self.user_type == "musteri":
                customer_name = f"{self.user['ad']} {self.user['soyad']}"
                customer_id, staff_id = self.user["id"], None
            else:
                customer_name = self.res_name.get().strip()
                if not customer_name:
                    return self.error("Müşteri ad soyad girin.")
                customer_id, staff_id = None, self.user["id"]
            d = {"musteri_adi": customer_name, "masa_no": table, "kisi_sayisi": people,
                 "tarih": date, "baslangic": start, "bitis": end, "ucret": info["ucret"],
                 "musteri_id": customer_id, "personel_id": staff_id}
            if not messagebox.askyesno("Rezervasyon Onayı",
                                       f"{customer_name}\nMasa: {table} | Kişi: {people}\n"
                                       f"{date} {start}-{end}\nÜcret: {tl(info['ucret'])}\n\nOnaylıyor musunuz?"):
                return
            payment = self.res_payment.get()
            if people >= core.REZERVASYON_KISI_LIMIT:
                d["odeme_yontemi"] = "Masada ödenecek"
                result = self.system.onay.onay_ekle("rezervasyon", d, aninda=False)
            else:
                self.system.rezervasyon.kaydi_yaz(d, payment)
                result = "Rezervasyon kaydedildi."
            self.notice("Rezervasyon", result)
            self.show_reservations()
        except Exception as e:
            self.error(e)

    def cancel_reservation(self, rid, start_text):
        try:
            date_part, time_part = start_text.split(" ")
            start = datetime.strptime(f"{date_part} {time_part.split('-')[0]}", "%Y-%m-%d %H:%M")
            if start - datetime.now() < timedelta(hours=2):
                return self.error("Rezervasyon iptali en az 2 saat öncesinden yapılmalıdır.")
            if messagebox.askyesno("Rezervasyon İptali", "Bu rezervasyonu iptal etmek istiyor musunuz?"):
                self.system.db.execute_query("DELETE FROM rezervasyonlar WHERE id=?", (rid,))
                self.system.db.execute_query(
                    "INSERT INTO islem_log(kullanici,islem,detay,tarih) VALUES(?,?,?,?)",
                    (f"{self.user['ad']} {self.user['soyad']}", "Rezervasyon iptal edildi",
                     f"Rezervasyon #{rid}", core.simdi_str()))
                self.show_reservations()
        except Exception as e:
            self.error(e)

    # -------------------- GEÇMİŞ --------------------
    def show_history(self):
        if self.user_type == "personel" and not self.is_manager:
            return self.error("Sipariş geçmişi yalnızca müşterinin kendi hesabına ve yöneticilere açıktır.")
        p = self.page("Siparişlerim" if self.user_type == "musteri" else "Sipariş Geçmişi",
                      "Yalnızca hesabınıza ait sipariş kayıtları." if self.user_type == "musteri" else "Sisteme kaydedilen sipariş kayıtları.")
        if self.user_type == "musteri":
            rows = self.system.db.fetch_all(
                """SELECT siparis_no, MAX(tarih) tarih, SUM(toplam_tutar) toplam
                   FROM siparisler WHERE musteri_id=? GROUP BY siparis_no ORDER BY tarih DESC""",
                (self.user["id"],))
        else:
            rows = self.system.db.fetch_all(
                """SELECT siparis_no, MAX(tarih) tarih, SUM(toplam_tutar) toplam
                   FROM siparisler GROUP BY siparis_no ORDER BY tarih DESC LIMIT 100""")
        box = self.card(p, "Sipariş Kayıtları")
        box.pack(fill="both", expand=True)
        if not rows:
            ctk.CTkLabel(box, text="Henüz sipariş bulunmuyor.", text_color=MUTED).pack(pady=30)
        for r in rows:
            row = ctk.CTkFrame(box, fg_color=PANEL_2, corner_radius=9)
            row.pack(fill="x", padx=12, pady=4)
            ctk.CTkLabel(row, text=f"{r['siparis_no'] or 'Sipariş'}   •   {r['tarih']}",
                         text_color=TEXT).pack(side="left", padx=12, pady=10)
            ctk.CTkLabel(row, text=tl(r["toplam"]), text_color=ACCENT,
                         font=ctk.CTkFont(size=12, weight="bold")).pack(side="right", padx=14)

    # -------------------- STOK / ÜRÜN --------------------
    def show_inventory(self):
        if not self.is_manager:
            return self.error("Ürün ve stok yönetimi yalnızca yöneticilere açıktır.")
        p = self.page("Ürün ve Stok Yönetimi", "Ürün ekleyin, fiyatları ve stok miktarlarını yönetin.")
        form = self.card(p, "Yeni Ürün Ekle")
        form.pack(fill="x", pady=(0, 15))
        row = ctk.CTkFrame(form, fg_color="transparent")
        row.pack(fill="x", padx=12, pady=12)
        for i in range(4):
            row.grid_columnconfigure(i, weight=1)
        self.inv_name = self.entry(row, "Ürün adı")
        self.inv_price = self.entry(row, "Satış fiyatı")
        self.inv_stock = self.entry(row, "Başlangıç stoku")
        self.inv_cost = self.entry(row, "Birim maliyet")
        for i, w in enumerate((self.inv_name, self.inv_price, self.inv_stock, self.inv_cost)):
            w.grid(row=0, column=i, padx=5, sticky="ew")
        self.button(form, "ÜRÜN EKLE", self.add_product).pack(anchor="e", padx=17, pady=(0, 13))
        self.inventory_list = self.card(p, "Mevcut Ürünler")
        self.inventory_list.pack(fill="both", expand=True)
        self.refresh_inventory()

    def refresh_inventory(self):
        if not hasattr(self, "inventory_list") or not self.inventory_list.winfo_exists():
            return
        for w in self.inventory_list.winfo_children():
            if isinstance(w, ctk.CTkFrame):
                w.destroy()
        rows = self.system.db.fetch_all("SELECT * FROM urunler ORDER BY ad")
        for u in rows:
            line = ctk.CTkFrame(self.inventory_list, fg_color=PANEL_2, corner_radius=9)
            line.pack(fill="x", padx=12, pady=4)
            ctk.CTkLabel(line, text=f"{u['ad']}   •   {tl(u['fiyat'])}   •   Stok: {u['stok']}",
                         text_color=TEXT).pack(side="left", padx=12, pady=10)
            self.button(line, "Stok", lambda x=u: self.change_stock(x),
                        color=BLUE, hover="#568FE0", width=65, height=30).pack(side="right", padx=5)
            self.button(line, "Fiyat", lambda x=u: self.change_price(x),
                        color="#34465E", hover="#435A77", text_color=TEXT, width=65, height=30).pack(side="right", padx=5)

    def add_product(self):
        try:
            name = self.inv_name.get().strip()
            price = float(self.inv_price.get().replace(",", "."))
            stock = int(self.inv_stock.get())
            cost = float(self.inv_cost.get().replace(",", ".") or 0)
            if not name or price <= 0 or stock < 0 or cost < 0:
                raise ValueError("Ürün bilgileri geçersiz.")
            self.system.db.execute_query(
                "INSERT INTO urunler(ad,fiyat,stok,maliyet) VALUES(?,?,?,?)",
                (name, price, stock, cost))
            self.system.log_yaz("Ürün eklendi", name)
            self.notice("Ürün", "Ürün eklendi.")
            self.show_inventory()
        except Exception as e:
            self.error(e)

    def change_stock(self, product):
        dialog = ctk.CTkInputDialog(text=f"{product['ad']} için yeni stok miktarı:", title="Stok Güncelle")
        raw = dialog.get_input()
        if raw is None:
            return
        try:
            qty = int(raw)
            if qty < 0:
                raise ValueError("Stok negatif olamaz.")
            self.system.db.execute_query("UPDATE urunler SET stok=? WHERE id=?", (qty, product["id"]))
            self.system.log_yaz("Stok değişti", f"{product['ad']}: {qty}")
            self.show_inventory()
        except Exception as e:
            self.error(e)

    def change_price(self, product):
        dialog = ctk.CTkInputDialog(text=f"{product['ad']} için yeni satış fiyatı:", title="Fiyat Güncelle")
        raw = dialog.get_input()
        if raw is None:
            return
        try:
            price = float(raw.replace(",", "."))
            if price <= 0:
                raise ValueError("Fiyat sıfırdan büyük olmalı.")
            self.system.db.execute_query("UPDATE urunler SET fiyat=? WHERE id=?", (price, product["id"]))
            self.system.log_yaz("Fiyat değişti", f"{product['ad']}: {price}")
            self.show_inventory()
        except Exception as e:
            self.error(e)

    # -------------------- RAPORLAR --------------------
    def show_reports(self):
        if not self.is_manager:
            return self.error("Raporlama alanı yalnızca yöneticilere açıktır.")
        p = self.page("Raporlama ve İş Akışı", "Satış, stok, talep tahmini ve operasyon raporları.")
        actions = self.card(p, "Rapor İşlemleri")
        actions.pack(fill="x", pady=(0, 14))
        row = ctk.CTkFrame(actions, fg_color="transparent")
        row.pack(fill="x", padx=14, pady=12)
        self.report_date = self.entry(row, "Tarih (GG.AA.YYYY) - boş: bugün")
        self.report_date.pack(side="left", fill="x", expand=True, padx=(0, 8))
        self.button(row, "Günlük Rapor", lambda: self.display_report(self.system.workflow.gunluk_rapor(self.report_date.get() or None))).pack(side="left", padx=4)
        self.button(row, "Talep Tahmini", lambda: self.display_report(self.system.workflow.talep_tahmini(self.report_date.get() or None)),
                    color=BLUE, hover="#568FE0").pack(side="left", padx=4)
        self.button(row, "En Çok Satan", lambda: self.display_report(self.system.workflow.en_cok_satan(10, self.report_date.get() or None)),
                    color=GOLD, hover="#D89C42").pack(side="left", padx=4)
        self.button(actions, "OTOMATİK STOK KONTROLÜ + TEDARİK TALEBİ",
                    lambda: self.display_report(self.system.workflow.stok_kontrol_ve_tedarik()),
                    color="#34465E", hover="#435A77", text_color=TEXT).pack(fill="x", padx=14, pady=(0, 14))
        self.report_box = ctk.CTkTextbox(p, fg_color=PANEL, text_color=TEXT,
                                         corner_radius=14, border_width=1, border_color=BORDER,
                                         font=ctk.CTkFont(family="Consolas", size=12))
        self.report_box.pack(fill="both", expand=True)
        self.report_box.insert("1.0", "Rapor oluşturmak için yukarıdaki işlemlerden birini seçin.")

    def display_report(self, report):
        self.report_box.delete("1.0", "end")
        self.report_box.insert("1.0", str(report))

    # -------------------- ONAY MERKEZİ --------------------
    def show_approvals(self):
        if not self.is_manager:
            return self.error("Bu alan yalnızca yöneticilere açıktır.")
        p = self.page("Yönetici Onay Merkezi", "Limit aşan sipariş, rezervasyon, fatura ve tedarik işlemleri.")
        rows = self.system.onay.kayitlar()
        box = self.card(p, f"Bekleyen İşlemler  •  {len(rows)}")
        box.pack(fill="both", expand=True)
        if not rows:
            ctk.CTkLabel(box, text="Onay bekleyen işlem bulunmuyor.", text_color=MUTED).pack(pady=30)
        for index, item in enumerate(rows, 1):
            data = json.loads(item["detaylar_json"])
            kind = item["islem_tipi"].upper()
            summary = f"{kind}  •  {item['tarih']}"
            if kind == "SIPARIS":
                summary += f"  •  {tl(data.get('toplam', 0))}"
            elif kind == "REZERVASYON":
                summary += f"  •  {data.get('musteri_adi')}  •  {data.get('kisi_sayisi')} kişi"
            elif kind == "FATURA":
                summary += f"  •  {data.get('musteri_adi')}  •  {tl(data.get('tutar', 0))}"
            elif kind == "TEDARIK":
                summary += f"  •  {data.get('urun')}  •  {data.get('adet')} adet"
            line = ctk.CTkFrame(box, fg_color=PANEL_2, corner_radius=10)
            line.pack(fill="x", padx=12, pady=5)
            ctk.CTkLabel(line, text=summary, text_color=TEXT,
                         font=ctk.CTkFont(size=11, weight="bold")).pack(side="left", padx=12, pady=13)
            self.button(line, "Reddet", lambda i=index: self.resolve_approval(i, False),
                        color="#65343D", hover="#85424D", text_color=TEXT, width=76).pack(side="right", padx=6, pady=7)
            self.button(line, "Onayla", lambda i=index: self.resolve_approval(i, True),
                        width=76).pack(side="right", padx=3, pady=7)

    def resolve_approval(self, index, approve):
        self.system.onay.onaylayan = f"{self.user['ad']} {self.user['soyad']}"
        result = self.system.onay.onay_ver(str(index)) if approve else self.system.onay.onay_red(str(index))
        self.notice("Onay İşlemi", result)
        self.show_approvals()

    # -------------------- FATURA / TEDARİK --------------------
    def show_finance(self):
        if not self.is_manager:
            return self.error("Bu alan yalnızca yöneticilere açıktır.")
        p = self.page("Fatura ve Tedarik", "Fatura oluşturun ve tedarik taleplerini yönetici onayına gönderin.")
        grid = ctk.CTkFrame(p, fg_color="transparent")
        grid.pack(fill="x")
        grid.grid_columnconfigure(0, weight=1)
        grid.grid_columnconfigure(1, weight=1)
        invoice = self.card(grid, "E-Fatura")
        invoice.grid(row=0, column=0, sticky="nsew", padx=(0, 8))
        self.invoice_name = self.entry(invoice, "Müşteri / kurum adı")
        self.invoice_name.pack(fill="x", padx=14, pady=(12, 7))
        self.invoice_amount = self.entry(invoice, "Tutar (TL)")
        self.invoice_amount.pack(fill="x", padx=14, pady=7)
        self.invoice_desc = self.entry(invoice, "Açıklama")
        self.invoice_desc.pack(fill="x", padx=14, pady=7)
        self.button(invoice, "FATURA OLUŞTUR", self.create_invoice).pack(fill="x", padx=14, pady=14)

        supply = self.card(grid, "Tedarik Talebi")
        supply.grid(row=0, column=1, sticky="nsew", padx=(8, 0))
        products = self.system.db.fetch_all("SELECT ad FROM urunler ORDER BY ad")
        names = [x["ad"] for x in products] or ["Ürün yok"]
        self.supply_product = ctk.CTkOptionMenu(supply, values=names, fg_color=PANEL_2, button_color=ACCENT)
        self.supply_product.pack(fill="x", padx=14, pady=(12, 7))
        self.supply_qty = self.entry(supply, "Talep adedi")
        self.supply_qty.pack(fill="x", padx=14, pady=7)
        self.supply_cost = self.entry(supply, "Birim alış maliyeti (TL)")
        self.supply_cost.pack(fill="x", padx=14, pady=7)
        self.button(supply, "TEDARİK TALEBİ GÖNDER", self.create_supply,
                    color=BLUE, hover="#568FE0").pack(fill="x", padx=14, pady=14)

    def create_invoice(self):
        try:
            name = self.invoice_name.get().strip()
            amount = float(self.invoice_amount.get().replace(",", "."))
            desc = self.invoice_desc.get().strip()
            if not name or amount <= 0:
                raise ValueError("Müşteri adı ve pozitif tutar gerekli.")
            if amount >= core.FATURA_LIMIT:
                result = self.system.onay.onay_ekle("fatura", {
                    "musteri_adi": name, "tutar": amount, "aciklama": desc,
                    "personel_id": self.user["id"]}, aninda=False)
            else:
                result = self.system.fatura.fatura_yaz(name, amount, desc, self.user["id"])
            self.notice("Fatura", result)
            self.show_finance()
        except Exception as e:
            self.error(e)

    def create_supply(self):
        try:
            name = self.supply_product.get()
            qty = int(self.supply_qty.get())
            cost = float(self.supply_cost.get().replace(",", "."))
            result = self.system.tedarik.tedarik_talebi(name, qty, cost)
            self.notice("Tedarik Talebi", result)
            self.show_finance()
        except Exception as e:
            self.error(e)

    # -------------------- KASA --------------------
    def show_cash(self):
        if not self.is_manager:
            return self.error("Bu alan yalnızca yöneticilere açıktır.")
        p = self.page("Kasa Kapanışı", "Günlük ödeme kanallarını karşılaştırın ve kasa sayımını kaydedin.")
        rows = self.system.db.fetch_all(
            "SELECT odeme_yontemi,SUM(toplam_tutar) t FROM siparisler WHERE tarih LIKE ? GROUP BY odeme_yontemi",
            (today() + "%",))
        totals = {"Nakit": 0.0, "Kredi Kartı": 0.0, "Mobil Ödeme": 0.0}
        for r in rows:
            if r["odeme_yontemi"] in totals:
                totals[r["odeme_yontemi"]] = r["t"] or 0.0
        box = self.card(p, "Bugünkü Ödeme Dağılımı")
        box.pack(fill="x", pady=(0, 15))
        for name, value in totals.items():
            ctk.CTkLabel(box, text=f"{name}:   {tl(value)}", text_color=TEXT,
                         font=ctk.CTkFont(size=15, weight="bold")).pack(anchor="w", padx=18, pady=8)
        expected = sum(totals.values())
        ctk.CTkLabel(box, text=f"Beklenen toplam: {tl(expected)}", text_color=ACCENT,
                     font=ctk.CTkFont(size=19, weight="bold")).pack(anchor="w", padx=18, pady=(10, 18))
        self.cash_counted = self.entry(p, "Sayım sonucu (TL)")
        self.cash_counted.pack(fill="x", pady=8)
        self.button(p, "KASA KAPANIŞINI KAYDET", lambda: self.save_cash(totals, expected)).pack(anchor="e", pady=8)

    def save_cash(self, totals, expected):
        try:
            counted = float(self.cash_counted.get().replace(",", "."))
            diff = round(counted - expected, 2)
            self.system.db.execute_query(
                """INSERT INTO kasa_kapanis(tarih,nakit,kart,mobil,sayilan,beklenen,fark,personel)
                   VALUES(?,?,?,?,?,?,?,?)""",
                (core.simdi_str(), totals["Nakit"], totals["Kredi Kartı"], totals["Mobil Ödeme"],
                 counted, expected, diff, self.user["kullanici_adi"]))
            self.system.log_yaz("Kasa kapanışı", f"Fark: {diff}")
            self.notice("Kasa Kapanışı", f"Beklenen: {tl(expected)}\nSayılan: {tl(counted)}\nFark: {tl(diff)}")
            self.show_cash()
        except Exception as e:
            self.error(e)

    # -------------------- YAPAY ZEKA --------------------
    def show_chat(self):
        p = self.page("Dijital Barista", "Kafe hakkında sorular sorun. Yapay zeka bağlantısı için Ollama'nın çalışıyor olması gerekir.")
        chat = self.card(p, "AkıllıKafe Asistanı")
        chat.pack(fill="both", expand=True)
        self.chat_output = ctk.CTkTextbox(chat, fg_color="#0D1726", text_color=TEXT,
                                          corner_radius=12, font=ctk.CTkFont(size=12))
        self.chat_output.pack(fill="both", expand=True, padx=14, pady=14)
        self.chat_output.insert("end", "☕ Merhaba! Ben AkıllıKafe dijital baristasıyım.\nKafe menüsü, alerjenler, rezervasyon ve işlemler hakkında soru sorabilirsiniz.\n\n")
        bottom = ctk.CTkFrame(chat, fg_color="transparent")
        bottom.pack(fill="x", padx=14, pady=(0, 14))
        self.chat_input = self.entry(bottom, "Mesajınızı yazın...")
        self.chat_input.pack(side="left", fill="x", expand=True, padx=(0, 8))
        self.button(bottom, "GÖNDER", self.send_chat, width=100).pack(side="right")
        self.chat_input.bind("<Return>", lambda event: self.send_chat())

    def send_chat(self):
        message = self.chat_input.get().strip()
        if not message:
            return
        self.chat_input.delete(0, "end")
        self.chat_output.insert("end", f"\nSiz: {message}\n")
        self.chat_output.see("end")
        try:
            answer = self.system.ajan.mesaj_isle(message)
        except Exception as e:
            answer = f"Yapay zeka bağlantı hatası: {e}"
        self.chat_output.insert("end", f"AkıllıKafe: {answer}\n")
        self.chat_output.see("end")


if __name__ == "__main__":
    app = AkilliKafeApp()
    app.mainloop()

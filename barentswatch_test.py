"""
BarentsWatch AIS - bağlantı ve kapsam testi
-------------------------------------------
Üç modu var:
  anlik    : Denizdeki tüm gemilerin son konumunu tek seferde çeker (ilk deneme bu)
  akis     : Canlı akışa bağlanır, belirtilen süre boyunca mesajları kaydeder
  endpoint : API'nin sunduğu adresleri listeler (bir şey çalışmazsa bunu kullan)

Kurulum:
  pip install requests

Kimlik bilgileri (koda YAZMA, GitHub'a yükleme):
  Betik çalışınca client ID ve secret'ı sana sorar. Secret yazarken ekranda görünmez.
  İstersen önceden ortam değişkeni olarak da verebilirsin (aynı PowerShell penceresinde):
    $env:BW_CLIENT_ID='client-id-buraya'
    $env:BW_CLIENT_SECRET='secret-buraya'

Kullanım:
  python barentswatch_test.py anlik
  python barentswatch_test.py akis --dakika 5
  python barentswatch_test.py endpoint
"""

import argparse
import getpass
import json
import os
import sys
import time
from collections import Counter, defaultdict
from datetime import datetime, timezone

import requests

TOKEN_URL = "https://id.barentswatch.no/connect/token"
LIVE_BASE = "https://live.ais.barentswatch.no"
ANLIK_URL = LIVE_BASE + "/v1/latest/combined"
AKIS_URL = LIVE_BASE + "/live/v1/combined"
OPENAPI_ADAYLARI = [
    LIVE_BASE + "/swagger/v1/swagger.json",
    LIVE_BASE + "/openapi/v1.json",
    LIVE_BASE + "/swagger.json",
]

ENLEM_MIN, ENLEM_MAX = 56, 82
BOYLAM_MIN, BOYLAM_MAX = -6, 40
HUCRE = 2


# ---------------------------------------------------------------- yardımcılar

def token_al():
    cid = os.environ.get("BW_CLIENT_ID")
    secret = os.environ.get("BW_CLIENT_SECRET")
    if not cid:
        cid = input("Client ID: ").strip()
    if not secret:
        # getpass yazılanı ekranda göstermez; yazarken hiçbir şey görünmemesi normal
        secret = getpass.getpass("Client secret (yazarken görünmez, yazıp Enter'a bas): ").strip()
    if not cid or not secret:
        sys.exit("Client ID ve secret girilmedi.")
    yanit = requests.post(
        TOKEN_URL,
        data={"client_id": cid, "client_secret": secret,
              "scope": "ais", "grant_type": "client_credentials"},
        headers={"Content-Type": "application/x-www-form-urlencoded"},
        timeout=30,
    )
    if yanit.status_code != 200:
        hata_goster("Token alınamadı", yanit)
        sys.exit(1)
    print("Token alındı.")
    return yanit.json()["access_token"]


def hata_goster(baslik, yanit):
    print(f"\n{baslik}: HTTP {yanit.status_code}")
    print("Sunucunun cevabı (ilk 500 karakter):")
    print(yanit.text[:500])


def alan(kayit, *adlar):
    """Farklı adlandırmalara karşı esnek alan okuma (latitude/lat gibi)."""
    for ad in adlar:
        if ad in kayit and kayit[ad] is not None:
            return kayit[ad]
    return None


def gecerli_konum(enlem, boylam):
    return (isinstance(enlem, (int, float)) and isinstance(boylam, (int, float))
            and -90 <= enlem <= 90 and -180 <= boylam <= 180
            and not (enlem == 0 and boylam == 0))


def ozet_cikar(kayitlar, sure_sn=None):
    gemiler = set()
    hucre = defaultdict(set)
    tipler = Counter()
    gecersiz = 0
    for k in kayitlar:
        mmsi = alan(k, "mmsi", "MMSI")
        if mmsi:
            gemiler.add(mmsi)
        tipler[alan(k, "shipType", "ship_type", "type") or "bilinmiyor"] += 1
        enlem = alan(k, "latitude", "lat")
        boylam = alan(k, "longitude", "lon")
        if gecerli_konum(enlem, boylam):
            hucre[(int(enlem // HUCRE * HUCRE), int(boylam // HUCRE * HUCRE))].add(mmsi)
        else:
            gecersiz += 1

    print("\n========== KAPSAM RAPORU ==========")
    if sure_sn:
        print(f"Süre               : {sure_sn / 60:.1f} dk")
        print(f"Toplam mesaj       : {len(kayitlar)}  ({len(kayitlar) / max(sure_sn, 1):.1f} mesaj/sn)")
    else:
        print(f"Toplam kayıt       : {len(kayitlar)}")
    print(f"Farklı gemi (MMSI) : {len(gemiler)}")
    print(f"Geçersiz konum     : {gecersiz}")
    print("\nEn sık gemi tipi kodları:")
    for tip, adet in tipler.most_common(8):
        print(f"  {str(tip):>12}  {adet}")

    print(f"\nKapsam haritası (her hücre {HUCRE}°x{HUCRE}°, sayı = gemi, '.' = veri yok)")
    boylamlar = range(BOYLAM_MIN, BOYLAM_MAX, HUCRE)
    print("       " + "".join(f"{b:>5d}" for b in boylamlar))
    for enlem in range(ENLEM_MAX - HUCRE, ENLEM_MIN - 1, -HUCRE):
        satir = "".join(
            f"{len(hucre[(enlem, b)]):>5d}" if hucre.get((enlem, b)) else "    ."
            for b in boylamlar)
        print(f"{enlem:>4d}N  {satir}")
    print("\nİpucu: Oslo ~59N 10E, Bergen ~60N 5E, Tromsø ~69N 18E, Barents Denizi 70N+ 20-40E")

    if kayitlar:
        print("\nÖrnek kayıt (alan adlarını görmek için):")
        print(json.dumps(kayitlar[0], ensure_ascii=False, indent=2)[:1200])


# ---------------------------------------------------------------- modlar

def anlik(cikti):
    token = token_al()
    print(f"Son konumlar çekiliyor: {ANLIK_URL}")
    yanit = requests.get(ANLIK_URL, headers={"Authorization": f"bearer {token}"}, timeout=120)
    if yanit.status_code != 200:
        hata_goster("Veri alınamadı", yanit)
        print("\n'python barentswatch_test.py endpoint' ile doğru adresleri bulalım.")
        return
    veri = yanit.json()
    kayitlar = veri if isinstance(veri, list) else veri.get("features") or veri.get("data") or []
    # GeoJSON gelirse özellikleri düz kayda çevir
    if kayitlar and "properties" in kayitlar[0]:
        duz = []
        for f in kayitlar:
            k = dict(f.get("properties", {}))
            koor = (f.get("geometry") or {}).get("coordinates") or [None, None]
            k.setdefault("longitude", koor[0])
            k.setdefault("latitude", koor[1])
            duz.append(k)
        kayitlar = duz
    with open(cikti, "w", encoding="utf-8") as f:
        for k in kayitlar:
            f.write(json.dumps(k, ensure_ascii=False) + "\n")
    print(f"{len(kayitlar)} kayıt '{cikti}' dosyasına yazıldı.")
    ozet_cikar(kayitlar)


def akis(dakika, cikti):
    token = token_al()
    sure_sn = int(dakika * 60)
    print(f"Canlı akışa bağlanılıyor: {AKIS_URL}  ({dakika} dk)")
    kayitlar = []
    baslangic = time.monotonic()
    with requests.get(AKIS_URL, headers={"Authorization": f"bearer {token}"},
                      stream=True, timeout=60) as yanit:
        if yanit.status_code != 200:
            hata_goster("Akışa bağlanılamadı", yanit)
            print("\n'python barentswatch_test.py endpoint' ile doğru adresleri bulalım.")
            return
        print("Bağlandı, veri bekleniyor...\n")
        with open(cikti, "a", encoding="utf-8") as f:
            for satir in yanit.iter_lines(decode_unicode=True):
                if time.monotonic() - baslangic > sure_sn:
                    break
                if not satir:
                    continue
                if satir.startswith("data:"):  # SSE biçimi gelirse
                    satir = satir[5:].strip()
                try:
                    k = json.loads(satir)
                except json.JSONDecodeError:
                    continue
                k["_alinma_zamani"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
                kayitlar.append(k)
                f.write(json.dumps(k, ensure_ascii=False) + "\n")
                if len(kayitlar) % 500 == 0:
                    print(f"  {len(kayitlar)} mesaj alındı")
    ozet_cikar(kayitlar, time.monotonic() - baslangic)


def endpoint_listele():
    for url in OPENAPI_ADAYLARI:
        try:
            yanit = requests.get(url, timeout=30)
        except requests.RequestException as e:
            print(f"{url} -> bağlantı hatası: {e}")
            continue
        if yanit.status_code == 200 and yanit.text.lstrip().startswith("{"):
            spec = yanit.json()
            print(f"API tanımı bulundu: {url}\n")
            for yol, metotlar in spec.get("paths", {}).items():
                for metot, detay in metotlar.items():
                    print(f"  {metot.upper():6s} {yol}   {detay.get('summary', '')}")
            return
        print(f"{url} -> HTTP {yanit.status_code}")
    print("\nAPI tanımı bulunamadı. Tarayıcıda https://live.ais.barentswatch.no/index.html "
          "sayfasını açıp listelenen adresleri kopyala.")


def main():
    p = argparse.ArgumentParser(description="BarentsWatch AIS bağlantı testi")
    p.add_argument("mod", choices=["anlik", "akis", "endpoint"])
    p.add_argument("--dakika", type=float, default=5)
    p.add_argument("--cikti", default=None)
    a = p.parse_args()
    try:
        if a.mod == "anlik":
            anlik(a.cikti or "anlik_konumlar.jsonl")
        elif a.mod == "akis":
            akis(a.dakika, a.cikti or "canli_akis.jsonl")
        else:
            endpoint_listele()
    except requests.RequestException as e:
        print(f"\nBağlantı sorunu: {e}")
    except KeyboardInterrupt:
        print("\nDurduruldu.")


if __name__ == "__main__":
    main()

"""
Norveç açık AIS akışı - canlı kapsam testi
------------------------------------------
Norveç Kıyı İdaresi'nin (Kystverket) kayıt gerektirmeyen açık AIS akışına
bağlanır, mesajları çözer ve belirli bir süre sonunda rapor verir:
  - toplam mesaj, farklı gemi (MMSI) sayısı, saniyedeki mesaj hızı
  - mesaj tipleri (konum raporu, gemi bilgisi vb.)
  - geçersiz konum sayısı (veri kalitesi için ilk ipucu)
  - kapsam haritası (2°x2° ızgara)
  - çözülmüş mesajları sonraki adımlar için JSONL dosyasına kaydeder

Kurulum ve kullanım:
  pip install pyais
  python canli_test.py --dakika 5

Kaynak: Kystverket açık AIS verisi (153.44.253.27:5631)
"""

import argparse
import json
import socket
import time
from collections import Counter, defaultdict
from datetime import datetime, timezone

from pyais import decode

HOST, PORT = "153.44.253.27", 5631

# Konum içeren mesaj tipleri: 1-3 A sınıfı, 18-19 B sınıfı, 27 uzun menzil
KONUM_TIPLERI = {1, 2, 3, 18, 19, 27}
TIP_ADLARI = {
    1: "Konum (A sınıfı)", 2: "Konum (A sınıfı)", 3: "Konum (A sınıfı)",
    4: "Kıyı istasyonu", 5: "Gemi bilgisi (A)", 18: "Konum (B sınıfı)",
    19: "Konum (B sınıfı, genişletilmiş)", 21: "Seyir yardımcısı (şamandıra vb.)",
    24: "Gemi bilgisi (B)", 27: "Konum (uzun menzil)",
}

# Harita sınırları (Norveç ve çevresi)
ENLEM_MIN, ENLEM_MAX = 56, 82
BOYLAM_MIN, BOYLAM_MAX = -6, 40
HUCRE = 2  # derece


def satirlari_oku(sock):
    """Soketten gelen veriyi satır satır döndürür."""
    tampon = b""
    while True:
        parca = sock.recv(4096)
        if not parca:
            return
        tampon += parca
        while b"\n" in tampon:
            satir, tampon = tampon.split(b"\n", 1)
            yield satir.decode("ascii", errors="ignore").strip()


def etiket_ayir(satir):
    """'\\c:1702064530*hh\\!BSVDM,...' biçimindeki etiket bloğunu ayırır.
    Dönüş: (nmea_cümlesi, unix_zaman_damgası veya None)"""
    zaman = None
    if satir.startswith("\\"):
        _, etiket, nmea = satir.split("\\", 2)
        etiket = etiket.split("*")[0]
        for alan in etiket.split(","):
            if alan.startswith("c:"):
                try:
                    zaman = int(alan[2:])
                    if zaman > 10**11:  # milisaniye ise saniyeye çevir
                        zaman //= 1000
                except ValueError:
                    pass
        return nmea, zaman
    return satir, zaman


def gecerli_konum(enlem, boylam):
    # AIS'te 91 enlem / 181 boylam "konum yok" anlamına gelir
    return (
        enlem is not None and boylam is not None
        and -90 <= enlem <= 90 and -180 <= boylam <= 180
        and not (enlem == 0 and boylam == 0)
    )


def calistir(sure_sn, cikti_dosyasi):
    tipler = Counter()
    gemiler = set()
    hucre_gemileri = defaultdict(set)
    gecersiz_konum = 0
    cozulemeyen = 0
    mesaj_sayisi = 0
    parcalar = {}  # çok parçalı mesajlar: sıra no -> parça listesi

    print(f"{HOST}:{PORT} adresine bağlanılıyor... {sure_sn // 60} dakika dinlenecek.")
    baslangic = time.monotonic()
    with socket.create_connection((HOST, PORT), timeout=30) as sock, \
            open(cikti_dosyasi, "a", encoding="utf-8") as f:
        print("Bağlandı, veri bekleniyor...\n")
        for satir in satirlari_oku(sock):
            if time.monotonic() - baslangic > sure_sn:
                break
            if "VDM" not in satir and "VDO" not in satir:
                continue

            nmea, zaman = etiket_ayir(satir)
            alanlar = nmea.split(",")
            if len(alanlar) < 7:
                continue

            # Çok parçalı mesajları birleştir (ör. gemi bilgisi 2 parça gelir)
            try:
                toplam, sira = int(alanlar[1]), int(alanlar[2])
            except ValueError:
                continue
            if toplam > 1:
                anahtar = alanlar[3] or "_"
                parcalar.setdefault(anahtar, []).append(nmea)
                if sira < toplam:
                    continue
                cumleler = parcalar.pop(anahtar)
            else:
                cumleler = [nmea]

            try:
                mesaj = decode(*cumleler)
                veri = mesaj.asdict()
            except Exception:
                cozulemeyen += 1
                continue

            mesaj_sayisi += 1
            tip = veri.get("msg_type")
            tipler[tip] += 1
            mmsi = veri.get("mmsi")
            if mmsi:
                gemiler.add(mmsi)

            if tip in KONUM_TIPLERI:
                enlem, boylam = veri.get("lat"), veri.get("lon")
                if gecerli_konum(enlem, boylam):
                    h = (int(enlem // HUCRE * HUCRE), int(boylam // HUCRE * HUCRE))
                    hucre_gemileri[h].add(mmsi)
                else:
                    gecersiz_konum += 1

            kayit = {
                "alinma_zamani": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                "kaynak_zamani": zaman,
                **veri,
            }
            f.write(json.dumps(kayit, ensure_ascii=False, default=str) + "\n")

            if mesaj_sayisi % 1000 == 0:
                gecen = time.monotonic() - baslangic
                print(f"  {mesaj_sayisi} mesaj, {len(gemiler)} farklı gemi, "
                      f"{mesaj_sayisi / gecen:.0f} mesaj/sn")

    rapor(time.monotonic() - baslangic, mesaj_sayisi, gemiler, tipler,
          hucre_gemileri, gecersiz_konum, cozulemeyen)


def rapor(sure, mesaj_sayisi, gemiler, tipler, hucre_gemileri, gecersiz_konum, cozulemeyen):
    print("\n========== KAPSAM RAPORU ==========")
    print(f"Süre               : {sure / 60:.1f} dk")
    print(f"Toplam mesaj       : {mesaj_sayisi}  ({mesaj_sayisi / max(sure, 1):.0f} mesaj/sn)")
    print(f"Farklı gemi (MMSI) : {len(gemiler)}")
    print(f"Geçersiz konum     : {gecersiz_konum}")
    print(f"Çözülemeyen mesaj  : {cozulemeyen}")
    print("\nMesaj tipleri:")
    for tip, adet in tipler.most_common(10):
        print(f"  {str(tip):>3}  {TIP_ADLARI.get(tip, 'Diğer'):34s} {adet}")

    print(f"\nKapsam haritası (her hücre {HUCRE}°x{HUCRE}°, sayı = görülen gemi, '.' = veri yok)")
    boylamlar = range(BOYLAM_MIN, BOYLAM_MAX, HUCRE)
    print("       " + "".join(f"{b:>5d}" for b in boylamlar))
    for enlem in range(ENLEM_MAX - HUCRE, ENLEM_MIN - 1, -HUCRE):
        satir = "".join(
            f"{len(hucre_gemileri[(enlem, b)]):>5d}" if hucre_gemileri.get((enlem, b)) else "    ."
            for b in boylamlar
        )
        print(f"{enlem:>4d}N  {satir}")
    print("\nİpucu: Oslo ~59N 10E, Bergen ~60N 5E, Tromsø ~69N 18E, Barents Denizi 70N+ 20-40E")


def main():
    parser = argparse.ArgumentParser(description="Norveç açık AIS akışı kapsam testi")
    parser.add_argument("--dakika", type=float, default=5, help="dinleme süresi (dakika)")
    parser.add_argument("--cikti", default="ham_ais.jsonl", help="çözülmüş veri dosyası")
    args = parser.parse_args()
    try:
        calistir(int(args.dakika * 60), args.cikti)
    except KeyboardInterrupt:
        print("\nDurduruldu.")
    except (socket.timeout, ConnectionError, OSError) as e:
        print(f"\nBağlantı sorunu: {e}\nİnternet bağlantını ya da güvenlik duvarını kontrol et.")


if __name__ == "__main__":
    main()

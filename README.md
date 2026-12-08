# Karanlık Gemi

Canlı AIS (gemi konum) verisini toplayıp yapay zekâ ile şüpheli gemi davranışlarını tespit eden bir deniz durum farkındalığı sistemi.

> 🚧 Geliştirme aşamasında

## Problem

Gemiler kimliklerini ve konumlarını AIS sistemiyle yayınlar. Ancak bazı gemiler sinyali kapatır, sahte konum yayınlar ya da kimliğini gizler (yaptırım ihlali, kaçakçılık, yasa dışı balıkçılık). Bir bölgedeki yüzlerce gemiyi bir operatörün tek tek izlemesi mümkün değildir.

## Hedef

- Canlı gemi verisini sürekli toplamak ve saklamak
- Geçmiş veriden "normal" gemi davranışını öğrenen bir model eğitmek
- Normalden sapan gemileri (sinyal kesilmesi, imkânsız konum sıçraması, beyan edilen tip ile davranış uyuşmazlığı vb.) otomatik işaretlemek
- Operatöre açıklamalı uyarılar ve doğal dilde sorgulanabilen bir asistan sunmak

## Veri kaynağı

Norveç Kıyı İdaresi açık AIS verisi, [BarentsWatch](https://www.barentswatch.no/) API'si üzerinden (canlı ve geçmiş veri). Sistem veri kaynağından bağımsız tasarlanmaktadır; ileride Karadeniz verisi eklenmesi hedeflenmektedir.

## Kurulum

```bash
pip install -r requirements.txt
python barentswatch_test.py anlik
```

BarentsWatch'ta bir **AIS** API client oluşturulması gerekir. Client ID ve secret betik çalışırken sorulur; koda veya repoya eklenmez.

## Yol haritası

- [x] BarentsWatch bağlantısı ve kapsam testi
- [ ] Canlı akış toplama
- [ ] PostgreSQL + PostGIS depolama
- [ ] Kural tabanlı tespitler
- [ ] Anomali tespit modeli
- [ ] Gemi tipi doğrulama modeli
- [ ] Dil modeli tabanlı analist asistanı
- [ ] Harita paneli

---
Veri: Contains data from the Norwegian Coastal Administration (Kystverket), via BarentsWatch.

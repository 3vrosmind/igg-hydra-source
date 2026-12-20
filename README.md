# IGG-Games · Hydra kaynağı

[Hydra JSON](https://raw.githubusercontent.com/3vrosmind/igg-hydra-source/main/hydra.json) · [Otomatik tarama geçmişi](https://github.com/3vrosmind/igg-hydra-source/actions/workflows/catalog.yml)

Hydra'da **Ayarlar → İndirme Kaynakları → Kaynak ekle** bölümüne aşağıdaki adresi yapıştırın. Doğrulamadan sonra içe aktarın.

```text
https://raw.githubusercontent.com/3vrosmind/igg-hydra-source/main/hydra.json
```

## Kapsam

Katalog aşamalı büyür. Tarayıcı IGG-Games'in sayfalı listesini okur ve oyun yazısındaki PCGamesTorrents bağlantısını izler. Yayın boyutunu ve magnet bağlantısını o sürümün sayfasından alır. HTML belgelerini işler, oyun dosyalarını indirmez ve uzaktaki JavaScript kodunu çalıştırmaz. Yalnızca desteklenen, geçerli BTIH kimliği olan magnet bağlantılarını yayımlar. Ara sayfalar, eksik boyutlar, çelişen sürümler ve tek başına dosya barındırma bağlantıları atlanır. Kayıtlar tüm siteyi veya tüm aynaları kapsamaz.

- `hydra.json` dosyasında başlık (varsa sürümüyle), IGG gönderisinin UTC yayın zamanı, indirme boyutu ve magnet URI'si bulunur. Aynı torrent bir kez listelenir.
- `catalog.json` her gönderinin adresini, değişiklik zamanını, ayrıştırılabilen sürümünü, varsa oyunun özgün çıkış tarihi metnini, sonraki sayfa numarasını ve yeniden denenecek kayıtları tutar. İçe aktarmak için yukarıdaki Hydra adresini kullanın.
- Kaynak, dosya içeriğinin güvenliğini, eş bulunacağını veya her oyunun Hydra'da eşleşeceğini garanti etmez. Yalnızca kullanma hakkınız olan içeriklere erişin.

## Güncelleme

GitHub Actions her saat 23. dakikada (UTC) çalışacak şekilde ayarlıdır. İlk üç sayfayı yeniden kontrol eder ve arşivde en çok 12 sayfa ilerler. Sona geldiğinde tekrar başlar. Her çalıştırma en fazla 160 gönderi işler. İlk sayfalarda değişmeyen kayıtlar tekrar istenmez. Kısmi hatalarda eski kayıtlar korunur. Tam başarısızlıkta veya boş çıktıda yeni sürüm gönderilmez. GitHub zamanlamayı geciktirebilir.

**Actions → Update Hydra source → Run workflow** aynı taramayı elle başlatır. Kod değişiklikleri kısa bir canlı kontrol başlatır. İş akışı yalnızca kendi deposunda iki JSON dosyasını günceller. Ek anahtar gerekmez.

## Yerel test ve tarama

Python 3.12 ile proje dizininde çalıştırın.

```sh
python -m pip install -r requirements.txt
python -m unittest -v
python catalog.py --check
python catalog.py --recent 3 --pages 12 --limit 160
```

`--check` ağ erişimi olmadan yayımlanan kaynağı denetler ve katalogdan yeniden üretilen listeyle karşılaştırır. `--pages 0` geçmiş sayfa taramasını kapatır. Katalog durumunu korumak için iki JSON dosyasını birlikte saklayın.

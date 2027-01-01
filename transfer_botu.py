import os
import json
import time
import hashlib
import feedparser
import requests
from bs4 import BeautifulSoup
from groq import Groq

# API Anahtarları (GitHub Secrets üzerinden gelir)import os
import json
import time
import hashlib
import feedparser
import requests
from bs4 import BeautifulSoup
from groq import Groq

# API Anahtarları (GitHub Secrets üzerinden gelir)
X_OAUTH2_TOKEN = os.environ.get("X_OAUTH2_TOKEN")
GROQ_API_KEY = os.environ.get("GROQ_API_KEY")

STATE_FILE = "sent_transfers.json"
MAX_TWEETS_PER_RUN = 5  # Aynı saatte 5 bomba transfer gelirse hepsini yakalar
SLEEP_SECONDS = 60      # Spam filtresine takılmamak için iki tweet arası bekleme süresi
TEMP_IMAGE = "temp_transfer.jpg"

RSS_FEEDS = [
    "https://www.ntvspor.net/rss/kategori/futbol",
    "https://www.sporx.com/rss/futbol.xml",
    "https://feeds.bbci.co.uk/sport/football/rss.xml",
    "https://www.skysports.com/rss/12040",
]

TRANSFER_KEYWORDS = [
    "transfer", "imza", "anlaştı", "anlaşma", "kiralık", "kiraladı",
    "bonservis", "sözleşme", "resmi", "açıkladı", "kadrosuna kattı",
    "vedalaştı", "ayrıldı", "teklif", "here we go", "signs", "signed",
    "deal", "loan", "bid", "agree", "joins", "move to"
]

BAD_IMAGE_WORDS = ["logo", "icon", "avatar", "placeholder", "default", "banner", ".svg", ".gif", "1x1"]

def load_sent():
    if os.path.exists(STATE_FILE):
        with open(STATE_FILE, "r", encoding="utf-8") as f:
            try:
                return json.load(f)
            except json.JSONDecodeError:
                return []
    return []

def save_sent(sent_list):
    with open(STATE_FILE, "w", encoding="utf-8") as f:
        json.dump(sent_list[-500:], f, ensure_ascii=False, indent=2)

def make_hash(text):
    return hashlib.md5(text.strip().lower().encode("utf-8")).hexdigest()

def is_transfer_news(title, summary):
    combined = f"{title} {summary}".lower()
    return any(kw in combined for kw in TRANSFER_KEYWORDS)

def is_valid_image_url(url):
    if not url or not url.startswith("http"):
        return False
    lower_url = url.lower()
    return not any(bad in lower_url for bad in BAD_IMAGE_WORDS)

def extract_image_url(entry):
    if "media_content" in entry and len(entry.media_content) > 0:
        url = entry.media_content[0].get("url", "")
        if is_valid_image_url(url):
            return url

    if "media_thumbnail" in entry and len(entry.media_thumbnail) > 0:
        url = entry.media_thumbnail[0].get("url", "")
        if is_valid_image_url(url):
            return url

    if "enclosures" in entry and len(entry.enclosures) > 0:
        url = entry.enclosures[0].get("href", "")
        if is_valid_image_url(url):
            return url

    link = entry.get("link", "")
    if link:
        try:
            headers = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"}
            res = requests.get(link, headers=headers, timeout=10)
            if res.status_code == 200:
                soup = BeautifulSoup(res.text, "html.parser")
                og_img = soup.find("meta", property="og:image")
                if og_img and og_img.get("content"):
                    url = og_img["content"]
                    if is_valid_image_url(url):
                        return url
                tw_img = soup.find("meta", attrs={"name": "twitter:image"})
                if tw_img and tw_img.get("content"):
                    url = tw_img["content"]
                    if is_valid_image_url(url):
                        return url
        except Exception as e:
            print(f"Sayfadan görsel çekilemedi ({link}): {e}")

    return None

def download_image(url):
    try:
        headers = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"}
        res = requests.get(url, headers=headers, timeout=10)
        if res.status_code == 200 and "image" in res.headers.get("Content-Type", ""):
            if len(res.content) < 15000:
                print("Görsel çok küçük, atlanıyor.")
                return None
            with open(TEMP_IMAGE, "wb") as f:
                f.write(res.content)
            return TEMP_IMAGE
    except Exception as e:
        print(f"Görsel indirilemedi: {e}")
    return None

def generate_tweet(title, summary):
    client = Groq(api_key=GROQ_API_KEY)

    try:
        available_models = [m.id for m in client.models.list().data]
        preferred = [
            "llama-3.1-8b-instant",
            "llama-3.3-70b-versatile",
            "openai/gpt-oss-20b",
            "mixtral-8x7b-32768",
            "gemma2-9b-it",
        ]
        selected_model = next((m for m in preferred if m in available_models), None)
        if not selected_model:
            text_models = [
                m for m in available_models
                if "whisper" not in m.lower() and "guard" not in m.lower()
            ]
            selected_model = text_models[0] if text_models else available_models[0]
        print(f"Kullanılan Groq modeli: {selected_model}")
    except Exception as e:
        print(f"Model listesi alınamadı, varsayılan deneniyor: {e}")
        selected_model = "openai/gpt-oss-20b"

    prompt = f"""Sen X'te (Twitter) futbol transfer haberleri paylaşan 'Gasteci Halit' adında samimi, sıcakkanlı, esprili ve güvenilir bir spor gazetecisisin.

Aşağıdaki haberi oku ve takipçilerine kendi ağzından aktar.
Kurallar:
- KESİNLİKLE link (URL) koyma.
- En fazla 250 karakter olsun (280 karakter sınırını asla aşma).
- Samimi, mahalle gastecisi tadında ama bilgiyi net veren bir üslup kullan.
- 1-2 adet uygun emoji ve en sonda 2-3 tane alakalı hashtag ekle.
- Haberde İngilizce geçiyorsa Türkçeye çevirerek yaz.
- Sadece atılacak tweet metnini döndür, tırnak işareti veya açıklama ekleme.

Haber Başlığı: {title}
Özet: {summary}"""

    response = client.chat.completions.create(
        model=selected_model,
        messages=[{"role": "user", "content": prompt}],
        temperature=0.7,
        max_tokens=1500,
    )
    tweet = response.choices[0].message.content.strip()
    if len(tweet) > 280:
        tweet = tweet[:277] + "..."
    return tweet

def post_to_x(tweet_text, image_path=None):
    if not tweet_text or not tweet_text.strip():
        print("Tweet metni boş üretildiği için atlanıyor.")
        return

    headers = {"Authorization": f"Bearer {X_OAUTH2_TOKEN}"}
    media_ids = None

    if image_path and os.path.exists(image_path):
        try:
            with open(image_path, "rb") as f:
                files = {"media": f}
                data = {"media_category": "tweet_image"}
                upload_res = requests.post(
                    "https://api.x.com/2/media/upload",
                    headers=headers,
                    files=files,
                    data=data,
                    timeout=20,
                )
            if upload_res.status_code in (200, 201, 202):
                media_id = upload_res.json().get("data", {}).get("id")
                if media_id:
                    media_ids = [media_id]
                    print("Fotoğraf X'e başarıyla yüklendi (OAuth 2.0).")
            else:
                print(f"Fotoğraf yükleme hatası (düz metin atılacak): {upload_res.status_code} {upload_res.text}")
        except Exception as e:
            print(f"Fotoğraf yükleme hatası (düz metin atılacak): {e}")

    payload = {"text": tweet_text}
    if media_ids:
        payload["media"] = {"media_ids": media_ids}

    res = requests.post(
        "https://api.x.com/2/tweets",
        headers={**headers, "Content-Type": "application/json"},
        json=payload,
        timeout=20,
    )
    if res.status_code in (200, 201):
        tweet_id = res.json().get("data", {}).get("id")
        print(f"Tweet paylaşıldı! ID: {tweet_id}")
    else:
        raise Exception(f"Tweet atılamadı: {res.status_code} - {res.text}")

def main():
    if not X_OAUTH2_TOKEN or not GROQ_API_KEY:
        print("Hata: X_OAUTH2_TOKEN veya GROQ_API_KEY eksik!")
        return

    sent_hashes = load_sent()
    tweets_posted = 0

    for url in RSS_FEEDS:
        if tweets_posted >= MAX_TWEETS_PER_RUN:
            break
        try:
            feed = feedparser.parse(url)
            for entry in feed.entries[:10]:
                if tweets_posted >= MAX_TWEETS_PER_RUN:
                    break

                title = entry.get("title", "")
                summary = entry.get("summary", "")
                news_id = make_hash(title)

                if news_id in sent_hashes:
                    continue

                if is_transfer_news(title, summary):
                    print(f"Yeni transfer haberi bulundu: {title}")

                    image_url = extract_image_url(entry)
                    image_path = download_image(image_url) if image_url else None

                    tweet_text = generate_tweet(title, summary)
                    print(f"Üretilen tweet:\n{tweet_text}\n")

                    if not tweet_text or not tweet_text.strip():
                        print("Tweet metni boş geldi, bir sonraki habere geçiliyor.")
                        continue

                    post_to_x(tweet_text, image_path)

                    if image_path and os.path.exists(image_path):
                        os.remove(image_path)

                    sent_hashes.append(news_id)
                    save_sent(sent_hashes)
                    tweets_posted += 1

                    if tweets_posted < MAX_TWEETS_PER_RUN:
                        print(f"Spam olmaması için {SLEEP_SECONDS} saniye bekleniyor...")
                        time.sleep(SLEEP_SECONDS)

        except Exception as e:
            print(f"RSS okuma hatası ({url}): {e}")

    if tweets_posted == 0:
        print("Paylaşılacak yeni transfer haberi bulunamadı.")
    else:
        print(f"Toplam {tweets_posted} transfer haberi paylaşıldı.")

if __name__ == "__main__":
    main()

X_OAUTH2_TOKEN = os.environ.get("X_OAUTH2_TOKEN")
GROQ_API_KEY = os.environ.get("GROQ_API_KEY")

STATE_FILE = "sent_transfers.json"
MAX_TWEETS_PER_RUN = 5  # Aynı saatte 5 bomba transfer gelirse hepsini yakalar
SLEEP_SECONDS = 60      # Spam filtresine takılmamak için iki tweet arası bekleme süresi
TEMP_IMAGE = "temp_transfer.jpg"

RSS_FEEDS = [
    "https://www.ntvspor.net/rss/kategori/futbol",
    "https://www.sporx.com/rss/futbol.xml",
    "https://feeds.bbci.co.uk/sport/football/rss.xml",
    "https://www.skysports.com/rss/12040",
]

TRANSFER_KEYWORDS = [
    "transfer", "imza", "anlaştı", "anlaşma", "kiralık", "kiraladı",
    "bonservis", "sözleşme", "resmi", "açıkladı", "kadrosuna kattı",
    "vedalaştı", "ayrıldı", "teklif", "here we go", "signs", "signed",
    "deal", "loan", "bid", "agree", "joins", "move to"
]

BAD_IMAGE_WORDS = ["logo", "icon", "avatar", "placeholder", "default", "banner", ".svg", ".gif", "1x1"]

def load_sent():
    if os.path.exists(STATE_FILE):
        with open(STATE_FILE, "r", encoding="utf-8") as f:
            try:
                return json.load(f)
            except json.JSONDecodeError:
                return []
    return []

def save_sent(sent_list):
    with open(STATE_FILE, "w", encoding="utf-8") as f:
        json.dump(sent_list[-500:], f, ensure_ascii=False, indent=2)

def make_hash(text):
    return hashlib.md5(text.strip().lower().encode("utf-8")).hexdigest()

def is_transfer_news(title, summary):
    combined = f"{title} {summary}".lower()
    return any(kw in combined for kw in TRANSFER_KEYWORDS)

def is_valid_image_url(url):
    if not url or not url.startswith("http"):
        return False
    lower_url = url.lower()
    return not any(bad in lower_url for bad in BAD_IMAGE_WORDS)

def extract_image_url(entry):
    if "media_content" in entry and len(entry.media_content) > 0:
        url = entry.media_content[0].get("url", "")
        if is_valid_image_url(url):
            return url

    if "media_thumbnail" in entry and len(entry.media_thumbnail) > 0:
        url = entry.media_thumbnail[0].get("url", "")
        if is_valid_image_url(url):
            return url

    if "enclosures" in entry and len(entry.enclosures) > 0:
        url = entry.enclosures[0].get("href", "")
        if is_valid_image_url(url):
            return url

    link = entry.get("link", "")
    if link:
        try:
            headers = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"}
            res = requests.get(link, headers=headers, timeout=10)
            if res.status_code == 200:
                soup = BeautifulSoup(res.text, "html.parser")
                og_img = soup.find("meta", property="og:image")
                if og_img and og_img.get("content"):
                    url = og_img["content"]
                    if is_valid_image_url(url):
                        return url
                tw_img = soup.find("meta", attrs={"name": "twitter:image"})
                if tw_img and tw_img.get("content"):
                    url = tw_img["content"]
                    if is_valid_image_url(url):
                        return url
        except Exception as e:
            print(f"Sayfadan görsel çekilemedi ({link}): {e}")

    return None

def download_image(url):
    try:
        headers = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"}
        res = requests.get(url, headers=headers, timeout=10)
        if res.status_code == 200 and "image" in res.headers.get("Content-Type", ""):
            if len(res.content) < 15000:
                print("Görsel çok küçük, atlanıyor.")
                return None
            with open(TEMP_IMAGE, "wb") as f:
                f.write(res.content)
            return TEMP_IMAGE
    except Exception as e:
        print(f"Görsel indirilemedi: {e}")
    return None

def generate_tweet(title, summary):
    client = Groq(api_key=GROQ_API_KEY)

    try:
        available_models = [m.id for m in client.models.list().data]
        preferred = [
            "llama-3.1-8b-instant",
            "llama-3.3-70b-versatile",
            "openai/gpt-oss-20b",
            "mixtral-8x7b-32768",
            "gemma2-9b-it",
        ]
        selected_model = next((m for m in preferred if m in available_models), None)
        if not selected_model:
            text_models = [
                m for m in available_models
                if "whisper" not in m.lower() and "guard" not in m.lower()
            ]
            selected_model = text_models[0] if text_models else available_models[0]
        print(f"Kullanılan Groq modeli: {selected_model}")
    except Exception as e:
        print(f"Model listesi alınamadı, varsayılan deneniyor: {e}")
        selected_model = "openai/gpt-oss-20b"

    prompt = f"""Sen X'te (Twitter) futbol transfer haberleri paylaşan 'Gasteci Halit' adında samimi, sıcakkanlı, esprili ve güvenilir bir spor gazetecisisin.

Aşağıdaki haberi oku ve takipçilerine kendi ağzından aktar.
Kurallar:
- KESİNLİKLE link (URL) koyma.
- En fazla 250 karakter olsun (280 karakter sınırını asla aşma).
- Samimi, mahalle gastecisi tadında ama bilgiyi net veren bir üslup kullan.
- 1-2 adet uygun emoji ve en sonda 2-3 tane alakalı hashtag ekle.
- Haberde İngilizce geçiyorsa Türkçeye çevirerek yaz.
- Sadece atılacak tweet metnini döndür, tırnak işareti veya açıklama ekleme.

Haber Başlığı: {title}
Özet: {summary}"""

    response = client.chat.completions.create(
        model=selected_model,
        messages=[{"role": "user", "content": prompt}],
        temperature=0.7,
        max_tokens=1500,
    )
    tweet = response.choices[0].message.content.strip()
    if len(tweet) > 280:
        tweet = tweet[:277] + "..."
    return tweet

def post_to_x(tweet_text, image_path=None):
    headers = {"Authorization": f"Bearer {X_OAUTH2_TOKEN}"}
    media_ids = None

    if image_path and os.path.exists(image_path):
        try:
            with open(image_path, "rb") as f:
                files = {"media": f}
                data = {"media_category": "tweet_image"}
                upload_res = requests.post(
                    "https://api.x.com/2/media/upload",
                    headers=headers,
                    files=files,
                    data=data,
                    timeout=20,
                )
            if upload_res.status_code in (200, 201, 202):
                media_id = upload_res.json().get("data", {}).get("id")
                if media_id:
                    media_ids = [media_id]
                    print("Fotoğraf X'e başarıyla yüklendi (OAuth 2.0).")
            else:
                print(f"Fotoğraf yükleme hatası (düz metin atılacak): {upload_res.status_code} {upload_res.text}")
        except Exception as e:
            print(f"Fotoğraf yükleme hatası (düz metin atılacak): {e}")

    payload = {"text": tweet_text}
    if media_ids:
        payload["media"] = {"media_ids": media_ids}

    res = requests.post(
        "https://api.x.com/2/tweets",
        headers={**headers, "Content-Type": "application/json"},
        json=payload,
        timeout=20,
    )
    if res.status_code in (200, 201):
        tweet_id = res.json().get("data", {}).get("id")
        print(f"Tweet paylaşıldı! ID: {tweet_id}")
    else:
        raise Exception(f"Tweet atılamadı: {res.status_code} - {res.text}")

def main():
    if not X_OAUTH2_TOKEN or not GROQ_API_KEY:
        print("Hata: X_OAUTH2_TOKEN veya GROQ_API_KEY eksik!")
        return

    sent_hashes = load_sent()
    tweets_posted = 0

    for url in RSS_FEEDS:
        if tweets_posted >= MAX_TWEETS_PER_RUN:
            break
        try:
            feed = feedparser.parse(url)
            for entry in feed.entries[:10]:
                if tweets_posted >= MAX_TWEETS_PER_RUN:
                    break

                title = entry.get("title", "")
                summary = entry.get("summary", "")
                news_id = make_hash(title)

                if news_id in sent_hashes:
                    continue

                if is_transfer_news(title, summary):
                    print(f"Yeni transfer haberi bulundu: {title}")

                    image_url = extract_image_url(entry)
                    image_path = download_image(image_url) if image_url else None

                    tweet_text = generate_tweet(title, summary)
                    print(f"Üretilen tweet:\n{tweet_text}\n")

                    post_to_x(tweet_text, image_path)

                    if image_path and os.path.exists(image_path):
                        os.remove(image_path)

                    sent_hashes.append(news_id)
                    save_sent(sent_hashes)
                    tweets_posted += 1

                    if tweets_posted < MAX_TWEETS_PER_RUN:
                        print(f"Spam olmaması için {SLEEP_SECONDS} saniye bekleniyor...")
                        time.sleep(SLEEP_SECONDS)

        except Exception as e:
            print(f"RSS okuma hatası ({url}): {e}")

    if tweets_posted == 0:
        print("Paylaşılacak yeni transfer haberi bulunamadı.")
    else:
        print(f"Toplam {tweets_posted} transfer haberi paylaşıldı.")

if __name__ == "__main__":
    main()

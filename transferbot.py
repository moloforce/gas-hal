import os
import json
import hashlib
import feedparser
import tweepy
from groq import Groq

# API Anahtarları (GitHub Secrets üzerinden gelir)
X_API_KEY = os.environ.get("X_API_KEY")
X_API_SECRET = os.environ.get("X_API_SECRET")
X_ACCESS_TOKEN = os.environ.get("X_ACCESS_TOKEN")
X_ACCESS_TOKEN_SECRET = os.environ.get("X_ACCESS_TOKEN_SECRET")
GROQ_API_KEY = os.environ.get("GROQ_API_KEY")

STATE_FILE = "sent_transfers.json"
MAX_TWEETS_PER_RUN = 1  # Kredi tasarrufu ve spam olmaması için her çalışmada en fazla 1 tweet

# Ücretsiz ve güvenilir futbol / transfer RSS kaynakları
RSS_FEEDS = [
    "https://www.ntvspor.net/rss/kategori/futbol",
    "https://www.sporx.com/rss/futbol.xml",
    "https://feeds.bbci.co.uk/sport/football/rss.xml",
    "https://www.skysports.com/rss/12040",  # Sky Sports Transfer Centre
]

# Transfer haberi olduğunu anlamak için anahtar kelimeler
TRANSFER_KEYWORDS = [
    "transfer", "imza", "anlaştı", "anlaşma", "kiralık", "kiraladı",
    "bonservis", "sözleşme", "resmi", "açıkladı", "kadrosuna kattı",
    "vedalaştı", "ayrıldı", "teklif", "here we go", "signs", "signed",
    "deal", "loan", "bid", "agree", "joins", "move to"
]

def load_sent():
    if os.path.exists(STATE_FILE):
        with open(STATE_FILE, "r", encoding="utf-8") as f:
            try:
                return json.load(f)
            except json.JSONDecodeError:
                return []
    return []

def save_sent(sent_list):
    # Dosya çok büyümesin diye son 500 haberi tut
    with open(STATE_FILE, "w", encoding="utf-8") as f:
        json.dump(sent_list[-500:], f, ensure_ascii=False, indent=2)

def make_hash(text):
    return hashlib.md5(text.strip().lower().encode("utf-8")).hexdigest()

def is_transfer_news(title, summary):
    combined = f"{title} {summary}".lower()
    return any(kw in combined for kw in TRANSFER_KEYWORDS)

def generate_tweet(title, summary):
    client = Groq(api_key=GROQ_API_KEY)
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
        model="llama-3.1-8b-instant",
        messages=[{"role": "user", "content": prompt}],
        temperature=0.7,
        max_tokens=150,
    )
    tweet = response.choices[0].message.content.strip()
    # Güvenlik önlemi: 280 karakteri geçerse kırp
    if len(tweet) > 280:
        tweet = tweet[:277] + "..."
    return tweet

def post_to_x(tweet_text):
    client = tweepy.Client(
        consumer_key=X_API_KEY,
        consumer_secret=X_API_SECRET,
        access_token=X_ACCESS_TOKEN,
        access_token_secret=X_ACCESS_TOKEN_SECRET,
    )
    response = client.create_tweet(text=tweet_text)
    print(f"Tweet paylaşıldı! ID: {response.data['id']}")

def main():
    if not all([X_API_KEY, X_API_SECRET, X_ACCESS_TOKEN, X_ACCESS_TOKEN_SECRET, GROQ_API_KEY]):
        print("Hata: API anahtarlarından biri veya birkaçı eksik!")
        return

    sent_hashes = load_sent()
    tweets_posted = 0

    for url in RSS_FEEDS:
        if tweets_posted >= MAX_TWEETS_PER_RUN:
            break
        try:
            feed = feedparser.parse(url)
            for entry in feed.entries[:10]:
                title = entry.get("title", "")
                summary = entry.get("summary", "")
                news_id = make_hash(title)

                if news_id in sent_hashes:
                    continue

                if is_transfer_news(title, summary):
                    print(f"Yeni transfer haberi bulundu: {title}")
                    tweet_text = generate_tweet(title, summary)
                    print(f"Üretilen tweet:\n{tweet_text}\n")

                    post_to_x(tweet_text)
                    sent_hashes.append(news_id)
                    save_sent(sent_hashes)
                    tweets_posted += 1
                    break
        except Exception as e:
            print(f"RSS okuma hatası ({url}): {e}")

    if tweets_posted == 0:
        print("Paylaşılacak yeni transfer haberi bulunamadı.")

if __name__ == "__main__":
    main()

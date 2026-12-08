"""Feed catalog.

Two kinds of feeds:
  1. CURATED  - direct RSS/Atom feeds from publishers (about 300).
  2. GENERATED - Google News search feeds, one per (category query x region).
     20 categories x 10 queries x 10 regions = 2,000 feeds, plus 10 regional
     top-headline feeds.

When a user picks a category + region, only that slice is fetched
(curated feeds for the category + 10 Google News feeds for the region),
so a request stays at roughly 20-50 feeds and finishes fast on Vercel.
"""
from urllib.parse import quote_plus

# code: (label, hl, gl, ceid)
REGIONS = {
    "IN": ("India", "en-IN", "IN", "IN:en"),
    "US": ("United States", "en-US", "US", "US:en"),
    "GB": ("United Kingdom", "en-GB", "GB", "GB:en"),
    "AU": ("Australia", "en-AU", "AU", "AU:en"),
    "CA": ("Canada", "en-CA", "CA", "CA:en"),
    "SG": ("Singapore", "en-SG", "SG", "SG:en"),
    "IE": ("Ireland", "en-IE", "IE", "IE:en"),
    "NZ": ("New Zealand", "en-NZ", "NZ", "NZ:en"),
    "ZA": ("South Africa", "en-ZA", "ZA", "ZA:en"),
    "MY": ("Malaysia", "en-MY", "MY", "MY:en"),
}
PUBLISHERS_ONLY = "PUB"   # region option: curated publisher feeds only


CATEGORIES = {
"Top Stories": {
    "curated": [
        "https://feeds.bbci.co.uk/news/rss.xml",
        "https://rss.nytimes.com/services/xml/rss/nyt/HomePage.xml",
        "https://www.theguardian.com/international/rss",
        "https://feeds.npr.org/1001/rss.xml",
        "https://www.aljazeera.com/xml/rss/all.xml",
        "https://feeds.skynews.com/feeds/rss/home.xml",
        "https://www.axios.com/feeds/feed.rss",
        "https://abcnews.go.com/abcnews/topstories",
        "https://www.cbsnews.com/latest/rss/main",
        "https://timesofindia.indiatimes.com/rssfeedstopstories.cms",
        "https://www.thehindu.com/news/feeder/default.rss",
        "https://indianexpress.com/feed/",
    ],
    "queries": ["breaking news", "top headlines", "government announcement", "election",
                "supreme court ruling", "economy outlook", "major accident", "protest",
                "policy change", "international summit"],
},
"World": {
    "curated": [
        "https://feeds.bbci.co.uk/news/world/rss.xml",
        "https://rss.nytimes.com/services/xml/rss/nyt/World.xml",
        "https://www.theguardian.com/world/rss",
        "https://www.france24.com/en/rss",
        "https://rss.dw.com/rdf/rss-en-all",
        "https://feeds.skynews.com/feeds/rss/world.xml",
        "https://www.cbc.ca/webfeed/rss/rss-world",
        "https://www.scmp.com/rss/91/feed",
        "https://www.japantimes.co.jp/feed/",
        "https://www.euronews.com/rss",
        "https://news.un.org/feed/subscribe/en/news/all/rss.xml",
        "https://foreignpolicy.com/feed/",
        "https://www.aljazeera.com/xml/rss/all.xml",
    ],
    "queries": ["world news", "united nations", "diplomacy", "ceasefire", "sanctions",
                "middle east", "europe politics", "china foreign policy", "africa news",
                "humanitarian crisis"],
},
"India": {
    "curated": [
        "https://feeds.bbci.co.uk/news/world/asia/india/rss.xml",
        "https://www.thehindu.com/news/national/feeder/default.rss",
        "https://www.thehindu.com/news/cities/mumbai/feeder/default.rss",
        "https://timesofindia.indiatimes.com/rssfeedstopstories.cms",
        "https://www.hindustantimes.com/feeds/rss/india-news/rssfeed.xml",
        "https://feeds.feedburner.com/ndtvnews-top-stories",
        "https://www.news18.com/rss/india.xml",
        "https://scroll.in/feed",
        "https://theprint.in/feed/",
        "https://thewire.in/feed",
        "https://www.livemint.com/rss/news",
        "https://www.indiatoday.in/rss/home",
        "https://zeenews.india.com/rss/india-national-news.xml",
        "https://www.firstpost.com/commonfeeds/v1/mfp/rss/india.xml",
        "https://indianexpress.com/section/india/feed/",
    ],
    "queries": ["India news", "Lok Sabha", "RBI policy", "Mumbai", "Maharashtra",
                "Delhi", "Bengaluru", "Indian railways", "ISRO", "India monsoon"],
},
"Business & Markets": {
    "curated": [
        "https://feeds.bbci.co.uk/news/business/rss.xml",
        "https://www.cnbc.com/id/100003114/device/rss/rss.html",
        "https://www.cnbc.com/id/10001147/device/rss/rss.html",
        "https://feeds.a.dj.com/rss/RSSMarketsMain.xml",
        "https://feeds.content.dowjones.io/public/rss/mw_topstories",
        "https://www.economist.com/finance-and-economics/rss.xml",
        "https://fortune.com/feed/",
        "https://www.businessinsider.com/rss",
        "https://rss.nytimes.com/services/xml/rss/nyt/Business.xml",
        "https://www.theguardian.com/business/rss",
        "https://feeds.bloomberg.com/markets/news.rss",
        "https://www.forbes.com/business/feed/",
        "https://economictimes.indiatimes.com/rssfeedstopstories.cms",
        "https://www.livemint.com/rss/markets",
        "https://www.moneycontrol.com/rss/latestnews.xml",
        "https://www.moneycontrol.com/rss/business.xml",
        "https://www.business-standard.com/rss/home_page_top_stories.rss",
        "https://www.financialexpress.com/feed/",
        "https://www.thehindubusinessline.com/feeder/default.rss",
    ],
    "queries": ["stock market", "Sensex Nifty", "Federal Reserve", "inflation data",
                "IPO", "earnings results", "mergers acquisitions", "crude oil price",
                "rupee dollar", "startup funding"],
},
"Technology": {
    "curated": [
        "https://feeds.bbci.co.uk/news/technology/rss.xml",
        "https://feeds.arstechnica.com/arstechnica/index",
        "https://techcrunch.com/feed/",
        "https://www.theverge.com/rss/index.xml",
        "https://www.wired.com/feed/rss",
        "https://www.engadget.com/rss.xml",
        "https://www.zdnet.com/news/rss.xml",
        "https://www.technologyreview.com/feed/",
        "https://venturebeat.com/feed/",
        "https://www.theregister.com/headlines.atom",
        "https://www.techradar.com/rss",
        "https://gizmodo.com/rss",
        "https://9to5mac.com/feed/",
        "https://9to5google.com/feed/",
        "https://www.androidauthority.com/feed/",
        "https://www.tomshardware.com/feeds/all",
        "https://spectrum.ieee.org/feeds/feed.rss",
        "https://news.ycombinator.com/rss",
        "https://www.cnet.com/rss/news/",
        "https://www.macrumors.com/macrumors.xml",
        "https://www.xda-developers.com/feed/",
        "https://www.digitaltrends.com/feed/",
        "https://www.gadgets360.com/rss/news",
        "https://www.theguardian.com/technology/rss",
        "https://rss.nytimes.com/services/xml/rss/nyt/Technology.xml",
        "https://feeds.skynews.com/feeds/rss/technology.xml",
        "https://www.cnbc.com/id/19854910/device/rss/rss.html",
        "https://www.thehindu.com/sci-tech/technology/feeder/default.rss",
    ],
    "queries": ["technology news", "smartphone launch", "semiconductor", "Apple",
                "Google", "Microsoft", "cloud computing", "5G network",
                "big tech regulation", "consumer electronics"],
},
"Artificial Intelligence": {
    "curated": [
        "https://openai.com/news/rss.xml",
        "https://blog.google/technology/ai/rss/",
        "https://deepmind.google/blog/rss.xml",
        "https://huggingface.co/blog/feed.xml",
        "https://aws.amazon.com/blogs/machine-learning/feed/",
        "https://blogs.nvidia.com/feed/",
        "https://www.marktechpost.com/feed/",
        "https://bair.berkeley.edu/blog/feed.xml",
        "https://research.google/blog/rss/",
        "https://www.microsoft.com/en-us/research/feed/",
        "https://www.wired.com/feed/tag/ai/latest/rss",
        "https://techcrunch.com/category/artificial-intelligence/feed/",
        "https://venturebeat.com/category/ai/feed/",
        "https://www.theverge.com/rss/ai-artificial-intelligence/index.xml",
        "https://www.theguardian.com/technology/artificialintelligenceai/rss",
        "https://www.artificialintelligence-news.com/feed/",
        "https://www.unite.ai/feed/",
        "https://syncedreview.com/feed/",
        "https://simonwillison.net/atom/everything/",
        "https://machinelearningmastery.com/feed/",
        "https://export.arxiv.org/rss/cs.AI",
        "https://export.arxiv.org/rss/cs.CL",
        "https://export.arxiv.org/rss/cs.LG",
    ],
    "queries": ["artificial intelligence", "generative AI", "large language model",
                "AI regulation", "AI chips", "AI agents", "OpenAI", "Anthropic",
                "Google Gemini", "AI startup funding"],
},
"Data & Analytics": {
    "curated": [
        "https://medium.com/feed/snowflake",
        "https://www.databricks.com/feed",
        "https://www.confluent.io/rss.xml",
        "https://www.kdnuggets.com/feed",
        "https://towardsdatascience.com/feed",
        "https://www.dataengineeringweekly.com/feed",
        "https://seattledataguy.substack.com/feed",
        "https://www.startdataengineering.com/index.xml",
        "https://aws.amazon.com/blogs/big-data/feed/",
        "https://cloudblog.withgoogle.com/products/data-analytics/rss/",
        "https://www.infoq.com/feed/",
    ],
    "queries": ["Snowflake data cloud", "Databricks", "data engineering", "Informatica",
                "data warehouse", "ETL pipeline", "Apache Iceberg", "dbt analytics",
                "data governance", "business intelligence"],
},
"Security": {
    "curated": [
        "https://feeds.feedburner.com/TheHackersNews",
        "https://www.bleepingcomputer.com/feed/",
        "https://krebsonsecurity.com/feed/",
        "https://www.darkreading.com/rss.xml",
        "https://www.securityweek.com/feed/",
        "https://www.schneier.com/feed/atom/",
        "https://www.csoonline.com/feed/",
        "https://www.infosecurity-magazine.com/rss/news/",
        "https://therecord.media/feed",
        "https://www.helpnetsecurity.com/feed/",
        "https://www.cisa.gov/cybersecurity-advisories/all.xml",
        "https://grahamcluley.com/feed/",
        "https://securityaffairs.com/feed",
        "https://www.welivesecurity.com/en/rss/feed/",
        "https://cybernews.com/feed/",
    ],
    "queries": ["cyberattack", "ransomware", "data breach", "zero-day vulnerability",
                "phishing scam", "CERT-In advisory", "malware", "cybersecurity policy",
                "identity theft", "cloud security"],
},
"Science": {
    "curated": [
        "https://feeds.bbci.co.uk/news/science_and_environment/rss.xml",
        "https://www.sciencedaily.com/rss/all.xml",
        "https://www.nature.com/nature.rss",
        "https://www.science.org/rss/news_current.xml",
        "https://www.newscientist.com/feed/home/",
        "https://phys.org/rss-feed/",
        "https://www.livescience.com/feeds/all",
        "https://www.scientificamerican.com/platform/syndication/rss/",
        "https://www.quantamagazine.org/feed/",
        "https://www.theguardian.com/science/rss",
        "https://rss.nytimes.com/services/xml/rss/nyt/Science.xml",
        "https://www.sciencenews.org/feed",
        "https://www.popsci.com/feed/",
        "https://www.smithsonianmag.com/rss/science-nature/",
        "https://theconversation.com/global/articles.atom",
        "https://newatlas.com/index.rss",
        "https://www.thehindu.com/sci-tech/science/feeder/default.rss",
    ],
    "queries": ["scientific discovery", "physics research", "biology study",
                "chemistry breakthrough", "quantum computing", "genetics research",
                "archaeology discovery", "neuroscience", "materials science",
                "research paper published"],
},
"Space": {
    "curated": [
        "https://www.nasa.gov/feed/",
        "https://www.space.com/feeds/all",
        "https://spacenews.com/feed/",
        "https://www.esa.int/rssfeed/Our_Activities/Space_News",
        "https://spaceflightnow.com/feed/",
        "https://www.planetary.org/rss/articles",
        "https://skyandtelescope.org/feed/",
        "https://www.universetoday.com/feed/",
        "https://www.nasaspaceflight.com/feed/",
    ],
    "queries": ["NASA", "ISRO mission", "SpaceX launch", "Mars", "moon mission",
                "satellite launch", "James Webb telescope", "asteroid", "space station",
                "Gaganyaan"],
},
"Health": {
    "curated": [
        "https://feeds.bbci.co.uk/news/health/rss.xml",
        "https://www.statnews.com/feed/",
        "https://www.fiercehealthcare.com/rss/xml",
        "https://www.fiercepharma.com/rss/xml",
        "https://www.healthcaredive.com/feeds/news/",
        "https://kffhealthnews.org/feed/",
        "https://www.who.int/rss-feeds/news-english.xml",
        "https://www.medicalnewstoday.com/rss",
        "https://www.medpagetoday.com/rss/headlines.xml",
        "https://www.theguardian.com/society/health/rss",
        "https://rss.nytimes.com/services/xml/rss/nyt/Health.xml",
        "https://www.thelancet.com/rssfeed/lancet_current.xml",
    ],
    "queries": ["health news", "medical research", "drug approval", "public health",
                "vaccine", "mental health", "hospital", "health insurance",
                "disease outbreak", "nutrition study"],
},
"Climate & Energy": {
    "curated": [
        "https://www.theguardian.com/environment/rss",
        "https://www.carbonbrief.org/feed/",
        "https://insideclimatenews.org/feed/",
        "https://grist.org/feed/",
        "https://electrek.co/feed/",
        "https://cleantechnica.com/feed/",
        "https://www.climatechangenews.com/feed/",
    ],
    "queries": ["climate change", "renewable energy", "solar power", "wind energy",
                "electric grid", "carbon emissions", "heatwave", "battery storage",
                "green hydrogen", "COP climate talks"],
},
"Oil, Gas & Drilling": {
    "curated": [
        "https://www.rigzone.com/news/rss/rigzone_latest.aspx",
        "https://oilprice.com/rss/main",
        "https://www.offshore-technology.com/feed/",
        "https://www.naturalgasintel.com/feed/",
    ],
    "queries": ["oil drilling", "rig count", "offshore drilling", "OPEC",
                "natural gas prices", "well completion", "shale oil",
                "ONGC", "LNG", "oilfield services"],
},
"Developer & Startups": {
    "curated": [
        "https://github.blog/feed/",
        "https://stackoverflow.blog/feed/",
        "https://dev.to/feed",
        "https://engineering.fb.com/feed/",
        "https://yourstory.com/feed",
        "https://inc42.com/feed/",
        "https://thenewstack.io/feed/",
        "https://martinfowler.com/feed.atom",
        "https://netflixtechblog.com/feed",
        "https://blog.cloudflare.com/rss/",
        "https://aws.amazon.com/blogs/aws/feed/",
        "https://devblogs.microsoft.com/feed/",
        "https://lobste.rs/rss",
        "https://entrackr.com/feed/",
        "https://techcrunch.com/category/startups/feed/",
    ],
    "queries": ["software developer", "open source release", "programming language",
                "Python release", "Kubernetes", "startup India", "venture capital",
                "unicorn startup", "developer tools", "tech layoffs"],
},
"Crypto & Fintech": {
    "curated": [
        "https://www.coindesk.com/arc/outboundfeeds/rss/",
        "https://cointelegraph.com/rss",
        "https://decrypt.co/feed",
        "https://www.theblock.co/rss.xml",
        "https://www.finextra.com/rss/headlines.aspx",
        "https://techcrunch.com/category/fintech/feed/",
    ],
    "queries": ["bitcoin", "cryptocurrency regulation", "UPI payments", "fintech",
                "digital rupee", "stablecoin", "ethereum", "neobank",
                "payments industry", "SEBI crypto"],
},
"HR & Work": {
    "curated": [
        "https://www.hrdive.com/feeds/news/",
        "https://www.hrexecutive.com/feed/",
        "https://joshbersin.com/feed/",
        "https://feeds.hbr.org/harvardbusiness",
        "https://www.peoplematters.in/rss",
    ],
    "queries": ["hiring trends", "layoffs", "remote work", "workplace policy",
                "employee benefits", "labour law", "return to office", "salary hike",
                "future of work", "skills training"],
},
"US Politics & Government": {
    "curated": [
        "https://www.cms.gov/newsroom/rss-feeds",
        "https://www.hhs.gov/rss/news.xml",
        "https://www.federalregister.gov/documents/search.rss?conditions%5Bagencies%5D%5B%5D=centers-for-medicare-medicaid-services",
        "https://www.state.gov/rss-feed/collected-department-releases/feed/",
        "https://www.fda.gov/about-fda/contact-fda/stay-informed/rss-feeds/press-releases/rss.xml",
        "http://rss.cnn.com/rss/cnn_topstories.rss",
        "http://rss.cnn.com/rss/cnn_us.rss",
        "https://feeds.nbcnews.com/nbcnews/public/news",
        "https://feeds.nbcnews.com/nbcnews/public/politics",
        "https://www.pbs.org/newshour/feeds/rss/headlines",
        "https://feeds.washingtonpost.com/rss/national",
        "https://rss.politico.com/politics-news.xml",
        "https://thehill.com/feed/",
        "https://www.scotusblog.com/feed/",
    ],
    "queries": ["White House", "US Congress", "Senate vote", "federal agency",
                "Medicare", "US Supreme Court", "US trade policy", "immigration policy",
                "federal budget", "state governor"],
},
"UK": {
    "curated": [
        "https://feeds.bbci.co.uk/news/uk/rss.xml",
        "https://feeds.skynews.com/feeds/rss/uk.xml",
        "https://www.theguardian.com/uk/rss",
        "https://www.theguardian.com/politics/rss",
        "https://www.independent.co.uk/news/uk/rss",
        "https://www.telegraph.co.uk/rss.xml",
    ],
    "queries": ["UK government", "Westminster", "NHS", "Bank of England",
                "UK economy", "London", "Scotland", "UK election", "UK immigration",
                "UK energy bills"],
},
"Sports": {
    "curated": [
        "https://feeds.bbci.co.uk/sport/rss.xml",
        "https://www.espn.com/espn/rss/news",
        "https://www.espncricinfo.com/rss/content/story/feeds/0.xml",
        "https://www.skysports.com/rss/12040",
        "https://www.theguardian.com/sport/rss",
    ],
    "queries": ["cricket", "IPL", "football", "Premier League", "tennis",
                "Formula 1", "Olympics", "badminton", "chess", "hockey India"],
},
"Entertainment & Culture": {
    "curated": [
        "https://variety.com/feed/",
        "https://www.hollywoodreporter.com/feed/",
        "https://deadline.com/feed/",
        "https://www.rollingstone.com/feed/",
        "https://feeds.bbci.co.uk/news/entertainment_and_arts/rss.xml",
        "https://www.theguardian.com/culture/rss",
        "https://pitchfork.com/rss/news/",
        "https://www.polygon.com/rss/index.xml",
        "https://www.gamespot.com/feeds/mashup/",
        "https://www.pcgamer.com/rss/",
    ],
    "queries": ["box office", "Bollywood", "streaming series", "music release",
                "film festival", "video games", "book award", "OTT release",
                "concert tour", "art exhibition"],
},
}


def window_token(hours):
    """Google News 'when:' operator."""
    if hours <= 24:
        return "1d"
    return f"{min(7, -(-hours // 24))}d"


def gnews_search(q, region="IN", hours=24):
    _, hl, gl, ceid = REGIONS.get(region, REGIONS["IN"])
    q = f"{q} when:{window_token(hours)}"
    return f"https://news.google.com/rss/search?q={quote_plus(q)}&hl={hl}&gl={gl}&ceid={ceid}"


def gnews_top(region="IN"):
    _, hl, gl, ceid = REGIONS.get(region, REGIONS["IN"])
    return f"https://news.google.com/rss?hl={hl}&gl={gl}&ceid={ceid}"


def feeds_for(category, region="IN", hours=24, query=None):
    """URLs to fetch for one category + region (+ optional free-text search)."""
    cat = CATEGORIES.get(category) or CATEGORIES["Top Stories"]
    urls = list(cat["curated"])
    if region in REGIONS:
        urls += [gnews_search(q, region, hours) for q in cat["queries"]]
        if category == "Top Stories":
            urls.append(gnews_top(region))
    if query:
        urls.append(gnews_search(query, region if region in REGIONS else "IN", hours))
    return list(dict.fromkeys(urls))


def all_feed_urls():
    """Every feed in the catalog (used for counts and health checks)."""
    urls = []
    for name, cat in CATEGORIES.items():
        urls += cat["curated"]
        for region in REGIONS:
            urls += [gnews_search(q, region, 24) for q in cat["queries"]]
    urls += [gnews_top(r) for r in REGIONS]
    return list(dict.fromkeys(urls))


def catalog():
    cats = []
    for name, cat in CATEGORIES.items():
        cats.append({"name": name,
                     "curated": len(cat["curated"]),
                     "generated": len(cat["queries"]) * len(REGIONS)})
    regions = [{"code": c, "label": v[0]} for c, v in REGIONS.items()]
    regions.append({"code": PUBLISHERS_ONLY, "label": "Publishers only (no Google News)"})
    return {"categories": cats, "regions": regions, "total_feeds": len(all_feed_urls())}

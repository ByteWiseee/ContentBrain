from fastapi import FastAPI, Request, Form, Depends, HTTPException
from fastapi.responses import HTMLResponse, RedirectResponse, JSONResponse
from fastapi.templating import Jinja2Templates
from fastapi.staticfiles import StaticFiles
from googleapiclient.discovery import build
import httpx
import os
import uuid
from dotenv import load_dotenv

load_dotenv()

app = FastAPI()
app.mount("/static", StaticFiles(directory="static"), name="static")
templates = Jinja2Templates(directory="templates")

# متغیرهای سراسری
SESSION = {}
GROQ_API_KEY = os.getenv("GROQ_API_KEY")
YOUTUBE_API_KEY = os.getenv("YOUTUBE_API_KEY")
youtube = build("youtube", "v3", developerKey=YOUTUBE_API_KEY)

# ====================== لاگین ======================
@app.get("/", response_class=HTMLResponse)
async def login_page(request: Request):
    return templates.TemplateResponse("login.html", {"request": request})

@app.post("/", response_class=RedirectResponse)
async def login(password: str = Form(...)):
    if password == "amirali1404":
        session_id = str(uuid.uuid4())
        SESSION[session_id] = True
        resp = RedirectResponse("/dashboard", status_code=302)
        resp.set_cookie(key="session", value=session_id, httponly=True, max_age=86400)
        return resp
    raise HTTPException(status_code=401, detail="رمز اشتباه!")

# دو نوع احراز هویت: یکی برای GET (ریدایرکت) و یکی برای POST (فقط خطا)
def auth_get(request: Request):
    sid = request.cookies.get("session")
    if not sid or sid not in SESSION:
        raise HTTPException(status_code=302, headers={"Location": "/"})
    return True

def auth_post(request: Request):
    sid = request.cookies.get("session")
    if not sid or sid not in SESSION:
        raise HTTPException(status_code=401, detail="جلسه منقضی شده. دوباره وارد شو.")
    return True

@app.get("/logout")
async def logout():
    resp = RedirectResponse("/")
    resp.delete_cookie("session")
    return resp

# ====================== صفحات اصلی ======================
@app.get("/dashboard", response_class=HTMLResponse)
async def dashboard(request: Request, _: bool = Depends(auth_get)):
    return templates.TemplateResponse("dashboard.html", {"request": request})

@app.get("/compare", response_class=HTMLResponse)
async def compare_page(request: Request, _: bool = Depends(auth_get)):
    return templates.TemplateResponse("compare.html", {"request": request})

@app.get("/rivals", response_class=HTMLResponse)
async def rivals_page(request: Request, _: bool = Depends(auth_get)):
    return templates.TemplateResponse("rivals.html", {"request": request})

@app.get("/tags", response_class=HTMLResponse)
async def tags_page(request: Request, _: bool = Depends(auth_get)):
    return templates.TemplateResponse("tags.html", {"request": request})

# ====================== توابع کمکی یوتیوب ======================
async def get_channel_id(channel_input: str):
    if "youtube.com" in channel_input or "youtu.be" in channel_input:
        if "@" in channel_input:
            handle = channel_input.split("@")[-1].split("?")[0]
            search = youtube.search().list(part="snippet", q=handle, type="channel", maxResults=1).execute()
            return search["items"][0]["id"]["channelId"] if search.get("items") else None
        try:
            return channel_input.split("channel/")[1].split("?")[0]
        except:
            pass
    search = youtube.search().list(part="snippet", q=channel_input, type="channel", maxResults=1).execute()
    return search["items"][0]["id"]["channelId"] if search.get("items") else None

async def get_full_channel_stats(channel_id: str):
    try:
        resp = youtube.channels().list(part="snippet,statistics", id=channel_id).execute()
        if not resp.get("items"): return None
        item = resp["items"][0]
        stats = item["statistics"]
        sn = item["snippet"]
        thumb = (
            sn["thumbnails"].get("high", {}).get("url") or
            sn["thumbnails"].get("medium", {}).get("url") or
            sn["thumbnails"]["default"]["url"]
        )

        # آخرین 10 ویدیو برای میانگین
        vids = youtube.search().list(channelId=channel_id, order="date", maxResults=10, type="video", part="id").execute()
        ids = [v["id"]["videoId"] for v in vids.get("items", [])]
        avg_view = avg_like = 0
        if ids:
            vstats = youtube.videos().list(part="statistics", id=",".join(ids)).execute().get("items", [])
            views = sum(int(v["statistics"].get("viewCount", 0)) for v in vstats)
            likes = sum(int(v["statistics"].get("likeCount", 0)) for v in vstats)
            count = len(vstats)
            avg_view = views // count if count else 0
            avg_like = likes // count if count else 0

        return {
            "title": sn["title"],
            "thumb": thumb,
            "subs": int(stats.get("subscriberCount", 0)),
            "views": int(stats.get("viewCount", 0)),
            "videos": int(stats.get("videoCount", 0)),
            "avg_view": avg_view,
            "avg_like": avg_like
        }
    except Exception as e:
        print(f"Error in get_full_channel_stats: {e}")
        return None

# ====================== تحلیل کانال ======================
@app.post("/analyze")
async def analyze(channel_input: str = Form(...), _: bool = Depends(auth_post)):
    cid = await get_channel_id(channel_input)
    if not cid:
        return JSONResponse({"reply": "کانال پیدا نشد! اسم یا لینک دقیق‌تر بزن."})

    stats = await get_full_channel_stats(cid)
    if not stats:
        return JSONResponse({"reply": "داده‌های کانال در دسترس نیست."})

    async with httpx.AsyncClient() as client:
        res = await client.post(
            "https://api.groq.com/openai/v1/chat/completions",
            headers={"Authorization": f"Bearer {GROQ_API_KEY}"},
            json={
                "model": "llama-3.3-70b-versatile",
                "messages": [
                    {"role": "system", "content": "تو یک تحلیل‌گر حرفه‌ای یوتیوب ایرانی هستی. فارسی روان و جذاب حرف بزن."},
                    {"role": "user", "content": f"کانال: {stats['title']}\nساب: {stats['subs']:,}\nکل بازدید: {stats['views']:,}\nتعداد ویدیو: {stats['videos']}\nتحلیل کامل + ۱۰ ایده وایرال + استراتژی رشد بده"}
                ],
                "temperature": 0.8,
                "max_tokens": 1800
            }
        )
        reply = res.json()["choices"][0]["message"]["content"]

    return JSONResponse({"reply": reply, "stats": stats})

# ====================== مقایسه دو کانال ======================
@app.post("/compare_full")
async def compare_full(ch1: str = Form(...), ch2: str = Form(...), _: bool = Depends(auth_post)):
    c1 = await get_full_channel_stats(await get_channel_id(ch1))
    c2 = await get_full_channel_stats(await get_channel_id(ch2))
    if not c1 or not c2:
        return JSONResponse({"error": "یکی از کانال‌ها پیدا نشد!"})

    factors = [
        ("سابسکرایبر", c1["subs"], c2["subs"]),
        ("کل بازدید", c1["views"], c2["views"]),
        ("تعداد ویدیو", c1["videos"], c2["videos"]),
        ("میانگین ویو", c1["avg_view"], c2["avg_view"]),
        ("میانگین لایک", c1["avg_like"], c2["avg_like"]),
    ]
    c1_wins = sum(1 for _, a, b in factors if a > b)
    c2_wins = len(factors) - c1_wins
    winner = c1["title"] if c1_wins >= c2_wins else c2["title"]

    return JSONResponse({
        "c1": c1, "c2": c2, "factors": factors,
        "c1_wins": c1_wins, "c2_wins": c2_wins, "winner": winner
    })

# ====================== ۱۰ ویدیو وایرال ======================
@app.post("/topvideos")
async def topvideos(channel_input: str = Form(...), _: bool = Depends(auth_post)):
    cid = await get_channel_id(channel_input)
    if not cid: return JSONResponse({"error": "کانال پیدا نشد"})
    videos = youtube.search().list(channelId=cid, order="viewCount", maxResults=10, type="video", part="snippet").execute()
    result = []
    for item in videos.get("items", []):
        vid = item["id"]["videoId"]
        stats = youtube.videos().list(part="statistics", id=vid).execute()["items"][0]["statistics"]
        sn = item["snippet"]
        result.append({
            "title": sn["title"],
            "thumb": sn["thumbnails"]["high"]["url"],
            "views": int(stats.get("viewCount", 0)),
            "likes": int(stats.get("likeCount", 0)),
            "url": f"https://youtube.com/watch?v={vid}"
        })
    return JSONResponse({"videos": result})

# ====================== صفحه رقبا (GET) ======================
@app.get("/rivals", response_class=HTMLResponse)
async def rivals_page_get(request: Request, _: bool = Depends(auth_get)):
    return templates.TemplateResponse("rivals.html", {"request": request})

# ====================== تحلیل رقبا (POST) ======================
@app.post("/rivals")
async def get_rivals(request: Request, _: bool = Depends(auth_post)):
    form = await request.form()
    channel_input = form.get("channel_input", "").strip()

    if not channel_input:
        return JSONResponse({"error": "لطفاً نام یا لینک کانال رو وارد کن!"}, status_code=400)

    main_id = await get_channel_id(channel_input)
    if not main_id:
        return JSONResponse({"error": "کانال پیدا نشد! اسم یا لینک دقیق‌تر بزن."}, status_code=404)

    main = await get_full_channel_stats(main_id)
    if not main:
        return JSONResponse({"error": "داده‌های کانال در دسترس نیست."}, status_code=404)

    # جستجوی رقبا
    search_query = f"{main['title']} یوتیوب فارسی"  # بهتر از "similar channels iran"
    search = youtube.search().list(
        part="snippet",
        q=search_query,
        type="channel",
        maxResults=30
    ).execute()

    rivals = []
    for item in search.get("items", []):
        cid = item["id"]["channelId"]
        if cid == main_id:
            continue
        stats = await get_full_channel_stats(cid)
        if stats and 0.1 * main["subs"] <= stats["subs"] <= 10 * main["subs"]:
            rivals.append(stats)
            if len(rivals) >= 6:  # تا ۶ تا رقیب قوی‌تر
                break

    if not rivals:
        return JSONResponse({"error": "رقیب مناسبی پیدا نشد. کانالت خیلی خاصه داداش! 😎"}, status_code=404)

    # برنده کیه؟
    all_channels = [main] + rivals
    winner = max(all_channels, key=lambda x: x["subs"])

    return JSONResponse({
        "main": main,
        "rivals": rivals,
        "winner": winner["title"]
    })
# ====================== تگ ژنراتور ======================
@app.post("/tags")
async def generate_tags(request: Request, _: bool = Depends(auth_post)):
    form = await request.form()
    video_title = form.get("video_title")
    if video_title:
        video_title = video_title.strip()
    if not video_title:
        return JSONResponse({"error": "عنوان ویدیو رو وارد کن"}, status_code=400)

    async with httpx.AsyncClient() as client:
        try:
            res = await client.post(
                "https://api.groq.com/openai/v1/chat/completions",
                headers={"Authorization": f"Bearer {GROQ_API_KEY}"},
                json={
                    "model": "llama-3.3-70b-versatile",
                    "messages": [
                        {"role": "system", "content": "تو فقط و فقط ۳۰ تگ یوتیوب بهینه و واقعی می‌سازی. پاسخ تو فقط یک خط است و فقط تگ‌ها با کاما جدا شده‌اند. هیچ توضیح، شماره، خط جدید، نقطه، علامت یا کلمه اضافه‌ای نمی‌نویسی. مثال خروجی: پایتون,آموزش پایتون,برنامه نویسی,کدنویسی با پایتون,..."},
                        {"role": "user", "content": f"عنوان ویدیو: {video_title}"}
                    ],
                    "temperature": 0.8,
                    "max_tokens": 300
                },
                timeout=30.0
            )
            res.raise_for_status()
            raw_text = res.json()["choices"][0]["message"]["content"].strip()

            import re
            clean_text = re.sub(r'^[^,]*:', '', raw_text)  # حذف چیزایی مثل "تگ‌ها:"
            clean_text = re.sub(r'[^\wآ-ی\s#,،]', '', clean_text)  # فقط حروف و کاما
            clean_text = re.sub(r'\s+', ' ', clean_text)  # فاصله‌های اضافی

            tags = [tag.strip() for tag in clean_text.split(",") if tag.strip()]
            tags = tags[:30]  # حداکثر ۳۰ تا

            if len(tags) == 0:
                tags = ["تست", "یوتیوب", "وایرال", "ترند", "آموزش"]  # fallback

            return JSONResponse({"tags": tags})

        except Exception as e:
            print("خطا در تولید تگ:", e)
            return JSONResponse({"tags": ["یوتیوب", "وایرال", "ترند", "محتوا", "رشد کانال"]})
# ====================== ویدیو اسکریپت ژنراتور ======================
@app.get("/script", response_class=HTMLResponse)
async def script_page(request: Request, _: bool = Depends(auth_get)):
    return templates.TemplateResponse("script.html", {"request": request})

@app.post("/generate_script")
async def generate_script(request: Request, _: bool = Depends(auth_post)):
    form = await request.form()
    topic = form.get("topic", "").strip()
    
    if not topic:
        return JSONResponse({"error": "موضوع ویدیو رو وارد کن!"}, status_code=400)

    prompt = f"""
    تو یک یوتیوبر حرفه‌ای فارسی‌زبان هستی که ویدیوهای ۱۰ دقیقه‌ای وایرال می‌سازی.
    موضوع ویدیو: {topic}

    دقیقاً یک اسکریپت کامل ۱۰ دقیقه‌ای بنویس (حدود ۱۳۰۰-۱۵۰۰ کلمه) به زبان فارسی محاوره‌ای جذاب، با این ساختار:

    ۱. هوک اول ۱۵-۲۰ ثانیه (جذاب، شوکه‌کننده، سوال قوی یا آمار عجیب)
    ۲. مقدمه کوتاه (چرا این موضوع مهمه)
    ۳. بدنه اصلی (۳-۵ نکته طلایی با توضیح و مثال واقعی)
    ۴. ۵ جای دقیق برای میم یا ترنزیشن خنده‌دار (بنویس: [میم/ترنزیشن: توضیح کوتاه])
    ۵. نتیجه‌گیری + CTA قوی (مثلاً: اگه این ویدیو به دردت خورد حتماً لایک کن و سابسکرایب، کامنت بذار کدوم نکته بیشتر بهت چسبید و...)

    فقط خود اسکریپت رو بنویس، هیچ توضیح اضافه‌ای نده. از ایموجی‌های 🔥😱😂 هم استفاده کن.
    """

    try:
        async with httpx.AsyncClient() as client:
            res = await client.post(
                "https://api.groq.com/openai/v1/chat/completions",
                headers={"Authorization": f"Bearer {GROQ_API_KEY}"},
                json={
                    "model": "llama-3.3-70b-versatile",
                    "messages": [{"role": "user", "content": prompt}],
                    "temperature": 0.9,
                    "max_tokens": 2000
                },
                timeout=60.0
            )
            res.raise_for_status()
            script = res.json()["choices"][0]["message"]["content"].strip()

            return JSONResponse({"script": script})

    except Exception as e:
        print("خطا در ژنراتور اسکریپت:", e)
        return JSONResponse({"error": "مغز وایرال الان خوابش برده، بعداً امتحان کن 😴"})
# ====================== تحلیل کامنت‌ها ======================
@app.get("/comments", response_class=HTMLResponse)
async def comments_page(request: Request, _: bool = Depends(auth_get)):
    return templates.TemplateResponse("comments.html", {"request": request})

@app.post("/analyze_comments")
async def analyze_comments(request: Request, _: bool = Depends(auth_post)):
    form = await request.form()
    video_url = form.get("video_url", "").strip()
    
    import re
    video_id = None
    patterns = [
        r"(?:v=|\/)([0-9A-Za-z_-]{11}).*",
        r"(?:embed\/)([0-9A-Za-z_-]{11})",
        r"(?:shorts\/)([0-9A-Za-z_-]{11})"
    ]
    for p in patterns:
        match = re.search(p, video_url)
        if match:
            video_id = match.group(1)
            break
    if not video_id:
        return JSONResponse({"error": "لینک ویدیو درست نیست!"})

    # گرفتن کامنت‌ها
    try:
        comments = []
        next_page = ""
        while len(comments) < 300:  # حداکثر ۳۰۰ کامنت
            req = youtube.commentThreads().list(
                part="snippet",
                videoId=video_id,
                maxResults=100,
                pageToken=next_page or None,
                textFormat="plainText"
            )
            resp = req.execute()
            for item in resp.get("items", []):
                comment = item["snippet"]["topLevelComment"]["snippet"]["textDisplay"]
                comments.append(comment)
            next_page = resp.get("nextPageToken")
            if not next_page:
                break

        if not comments:
            return JSONResponse({"error": "کامنت پیدا نشد یا کامنت‌ها خاموشه!"})

        # تحلیل با Groq
        comments_text = "\n".join(comments[:200])  # فقط ۲۰۰ تا برای سرعت
        prompt = f"""
        این کامنت‌های یک ویدیو یوتیوب فارسی هستن:
        {comments_text}

        تحلیل دقیق کن:
        ۱. درصد کامنت‌های مثبت، منفی، خنثی
        ۲. ۱۰ کلمه یا عبارت پرتکرار (به جز کلمات بی‌معنی مثل و، که، این)
        ۳. ۳ پیشنهاد حرفه‌ای برای جواب دادن به کامنت‌های منفی (با لحن دوستانه)

        فقط جواب رو به صورت JSON بده، بدون توضیح اضافه:
        {{
            "positive": 65,
            "negative": 15,
            "neutral": 20,
            "top_words": ["عالی", "دوباره بساز", "خندیدم", ...],
            "negative_replies": ["ممنون از فیدبکت، دفعه بعد بهتر می‌شه!", ...]
        }}
        """

        async with httpx.AsyncClient() as client:
            res = await client.post(
                "https://api.groq.com/openai/v1/chat/completions",
                headers={"Authorization": f"Bearer {GROQ_API_KEY}"},
                json={
                    "model": "llama-3.3-70b-versatile",
                    "messages": [{"role": "user", "content": prompt}],
                    "temperature": 0.7,
                    "max_tokens": 800
                }
            )
            raw = res.json()["choices"][0]["message"]["content"].strip()
            import json
            try:
                analysis = json.loads(raw)
            except:
                # اگه JSON خراب بود
                analysis = {"positive": 50, "negative": 30, "neutral": 20, "top_words": ["خوب", "بد", "عالی"], "negative_replies": ["ممنون از نظرت"]}

            return JSONResponse({
                "total_comments": len(comments),
                "analysis": analysis
            })

    except Exception as e:
        print("خطا در تحلیل کامنت:", e)
        return JSONResponse({"error": "مشکلی پیش اومد. ویدیو کامنت فعال داره؟"})
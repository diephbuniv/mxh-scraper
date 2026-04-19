from fastapi import FastAPI
from pydantic import BaseModel
import asyncio
import random
import time
from datetime import datetime
import logging
from typing import List, Dict, Set
import hashlib

import yt_dlp
from facebook_scraper import get_posts

app = FastAPI(title="MXH Smart Collector - Đại học Hòa Bình v3")

class CollectRequest(BaseModel):
    keywords: List[str]

logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')

# Bộ nhớ cache để lọc trùng trong phiên chạy
seen_posts: Set[str] = set()

def get_unique_key(platform: str, post_id: str, link: str) -> str:
    """Tạo key duy nhất để lọc trùng"""
    key = f"{platform}:{post_id}:{link}"
    return hashlib.md5(key.encode()).hexdigest()

def calculate_interaction(likes=0, comments=0, shares=0, views=0):
    return int((likes * 1.0 + comments * 2.0 + shares * 3.0 + views * 0.1) // 10)

def detect_sentiment(text: str) -> str:
    if not text:
        return "Trung tính"
    t = text.lower()
    if any(w in t for w in ["tốt", "hay", "xuất sắc", "tuyệt vời", "thành công", "chất lượng cao"]):
        return "Tích cực"
    if any(w in t for w in ["xấu", "kém", "thất vọng", "tệ", "buồn", "khó khăn"]):
        return "Tiêu cực"
    return "Trung tính"

async def scrape_youtube(keyword: str, max_results: int = 10):
    posts = []
    try:
        ydl_opts = {
            'quiet': True,
            'no_warnings': True,
            'extract_flat': True,
            'ignoreerrors': True,
            'playlistend': max_results * 2,   # lấy dư để lọc
            'sleep_interval': 1
        }
        logging.info(f"[YouTube] Đang tìm kiếm: {keyword} (max {max_results})")

        with yt_dlp.YoutubeDL(ydl_opts) as ydl:
            result = ydl.extract_info(f"ytsearch{max_results*2}:{keyword}", download=False)
            entries = result.get('entries', []) if result else []

            for entry in entries:
                if not entry or not entry.get('id'):
                    continue

                link = f"https://youtube.com/watch?v={entry.get('id')}"
                unique_key = get_unique_key("YouTube", entry.get('id'), link)
                if unique_key in seen_posts:
                    continue
                seen_posts.add(unique_key)

                title = entry.get('title', '') or 'Không có tiêu đề'

                posts.append({
                    'Nền tảng': 'YouTube',
                    'ID Bài viết': entry.get('id'),
                    'Thời gian đăng': datetime.fromtimestamp(entry.get('timestamp', time.time())),
                    'Nội dung': title[:700],
                    'Tác giả': entry.get('uploader', 'Unknown'),
                    'Link Profile': f"https://youtube.com/channel/{entry.get('channel_id','')}",
                    'Số follower': 0,
                    'Link bài viết': link,
                    'Loại nội dung': 'Video',
                    'Lượt thích': int(entry.get('like_count') or 0),
                    'Lượt comment': int(entry.get('comment_count') or 0),
                    'Lượt chia sẻ': 0,
                    'Lượt xem': int(entry.get('view_count') or 0),
                    'Cảm xúc chính': detect_sentiment(title),
                    'Từ khoá chính': keyword,
                    'Đối tượng': 'Sinh viên, phụ huynh',
                    'Ngành liên quan': 'Giáo dục',
                    'Năm học': '2025-2026',
                    'Điểm tương tác': calculate_interaction(
                        int(entry.get('like_count') or 0),
                        int(entry.get('comment_count') or 0),
                        0,
                        int(entry.get('view_count') or 0)
                    ),
                    'Ghi chú': 'YouTube - yt-dlp (tối ưu)'
                })
    except Exception as e:
        logging.error(f"[YouTube] Lỗi {keyword}: {e}")
    return posts

async def scrape_facebook(keyword: str, max_posts: int = 6):
    posts = []
    try:
        logging.info(f"[Facebook] Đang scrape public: {keyword}")
        count = 0
        for post in get_posts(keywords=keyword, pages=2, timeout=25):
            if count >= max_posts:
                break
            link = post.get('post_url') or ''
            if not link:
                continue

            unique_key = get_unique_key("Facebook", str(post.get('post_id','')), link)
            if unique_key in seen_posts:
                continue
            seen_posts.add(unique_key)

            text = str(post.get('text', ''))[:600]

            posts.append({
                'Nền tảng': 'Facebook',
                'ID Bài viết': str(post.get('post_id', '')),
                'Thời gian đăng': post.get('time'),
                'Nội dung': text,
                'Tác giả': str(post.get('username', 'Unknown')),
                'Link Profile': f"https://facebook.com/{post.get('user_id','')}",
                'Số follower': 0,
                'Link bài viết': link,
                'Loại nội dung': 'Post',
                'Lượt thích': int(post.get('likes') or 0),
                'Lượt comment': int(post.get('comments') or 0),
                'Lượt chia sẻ': int(post.get('shares') or 0),
                'Lượt xem': 0,
                'Cảm xúc chính': detect_sentiment(text),
                'Từ khoá chính': keyword,
                'Đối tượng': 'Công chúng',
                'Ngành liên quan': 'Giáo dục',
                'Năm học': '2025-2026',
                'Điểm tương tác': calculate_interaction(
                    int(post.get('likes') or 0),
                    int(post.get('comments') or 0),
                    int(post.get('shares') or 0),
                    0
                ),
                'Ghi chú': 'Facebook public'
            })
            count += 1
    except Exception as e:
        logging.warning(f"[Facebook] Lỗi hoặc bị hạn chế: {e}")
    return posts

@app.post("/collect")
async def collect(request: CollectRequest):
    global seen_posts
    seen_posts.clear()                     # Reset trùng lặp mỗi lần gọi
    start_time = time.time()
    all_posts = []

    logging.info(f"🚀 Bắt đầu thu thập {len(request.keywords)} từ khóa")

    # Parallel scrape
    tasks = []
    for kw in request.keywords:
        tasks.append(scrape_youtube(kw, max_results=10))
        tasks.append(scrape_facebook(kw, max_posts=6))

    results = await asyncio.gather(*tasks, return_exceptions=True)

    for res in results:
        if isinstance(res, list):
            all_posts.extend(res)

    # Chuẩn bị dữ liệu cho Google Sheet (22 cột)
    now = datetime.now()
    data_for_sheet = []
    for p in all_posts:
        row = [
            "",                                 # ID (để trống)
            p.get('Nền tảng'),
            p.get('ID Bài viết'),
            p.get('Thời gian đăng', now),
            now,                                # Thời gian thu thập
            p.get('Nội dung', ''),
            p.get('Tác giả', ''),
            p.get('Link Profile', ''),
            p.get('Số follower', 0),
            p.get('Link bài viết', ''),
            p.get('Loại nội dung', 'Post'),
            p.get('Lượt thích', 0),
            p.get('Lượt comment', 0),
            p.get('Lượt chia sẻ', 0),
            p.get('Lượt xem', 0),
            p.get('Cảm xúc chính', 'Trung tính'),
            p.get('Từ khoá chính', ''),
            p.get('Đối tượng', 'Sinh viên'),
            p.get('Ngành liên quan', 'Giáo dục'),
            p.get('Năm học', '2025-2026'),
            p.get('Điểm tương tác', 0),
            p.get('Ghi chú', 'Tự động HSC-v3')
        ]
        data_for_sheet.append(row)

    duration = round(time.time() - start_time, 2)
    logging.info(f"✅ Hoàn thành trong {duration} giây | Thu thập {len(data_for_sheet)} bản ghi (đã lọc trùng)")

    return {
        "success": True,
        "count": len(data_for_sheet),
        "newData": data_for_sheet,
        "message": f"Thu thập thành công {len(data_for_sheet)} bản ghi trong {duration} giây (YouTube + Facebook)"
    }

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="127.0.0.1", port=8000, log_level="info")
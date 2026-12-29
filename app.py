import os
import json
import uuid
import hmac
import hashlib
import time
from pathlib import Path
from typing import Optional

from fastapi import FastAPI, UploadFile, File, Form, Header, HTTPException
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = BASE_DIR / "data"
UPLOADS_DIR = BASE_DIR / "uploads"
POSTS_FILE = DATA_DIR / "posts.json"

DATA_DIR.mkdir(parents=True, exist_ok=True)
UPLOADS_DIR.mkdir(parents=True, exist_ok=True)

if not POSTS_FILE.exists():
    POSTS_FILE.write_text(json.dumps([
        {
            "id": "welcome-story",
            "type": "story",
            "playbackMode": "video",
            "title": "قصة البداية",
            "caption": "واجهة المشاهدة فقط — لا يمكن للزوار النشر هنا.",
            "mediaUrl": "",
            "pinned": True,
            "views": 0,
            "createdAt": "2026-01-01T00:00:00Z"
        }
    ], ensure_ascii=False, indent=2), encoding="utf-8")

ADMIN_PIN = os.getenv("ADMIN_PIN", "2026")
ADMIN_SECRET = os.getenv("ADMIN_SECRET", "change-me-secret")

app = FastAPI(title="Media Hub Single-App")
app.mount("/uploads", StaticFiles(directory=str(UPLOADS_DIR)), name="uploads")

tokens: dict[str, float] = {}


class LoginRequest(BaseModel):
    pin: str


class PatchPostRequest(BaseModel):
    playbackMode: Optional[str] = None
    title: Optional[str] = None
    caption: Optional[str] = None
    pinned: Optional[bool] = None


def read_posts() -> list[dict]:
    try:
        return json.loads(POSTS_FILE.read_text(encoding="utf-8"))
    except Exception:
        return []


def write_posts(posts: list[dict]) -> None:
    POSTS_FILE.write_text(json.dumps(posts, ensure_ascii=False, indent=2), encoding="utf-8")


def verify_admin(authorization: Optional[str]) -> None:
    if not authorization:
        raise HTTPException(status_code=401, detail="غير مصرح")
    token = authorization.replace("Bearer ", "").strip()
    exp = tokens.get(token)
    if not token or not exp or exp < time.time():
        raise HTTPException(status_code=401, detail="انتهت الجلسة")


HTML_PAGE = """<!DOCTYPE html>
<html lang="ar" dir="rtl">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>قصص وفيديوهات</title>
  <style>
    :root { --bg:#0d0f14; --card:#161a23; --text:#f3f4f6; --muted:#9ca3af; --accent:#3b82f6; --danger:#ef4444; }
    * { box-sizing:border-box; }
    body { margin:0; font-family:system-ui,-apple-system,sans-serif; background:var(--bg); color:var(--text); }
    .topbar { position:sticky; top:0; z-index:20; display:flex; justify-content:space-between; align-items:center; padding:14px 20px; background:rgba(13,15,20,0.92); backdrop-filter:blur(10px); border-bottom:1px solid #232836; }
    .filters { display:flex; gap:8px; }
    .filter-btn { background:var(--card); color:var(--text); border:1px solid #2b3142; padding:6px 12px; border-radius:999px; cursor:pointer; }
    .filter-btn.active { background:var(--accent); border-color:var(--accent); }
    .container { max-width:1000px; margin:0 auto; padding:20px; }
    .stories-row { display:flex; gap:12px; overflow-x:auto; padding-bottom:10px; }
    .story-card { min-width:130px; background:var(--card); border:2px solid var(--accent); border-radius:16px; padding:12px; cursor:pointer; text-align:center; }
    .feed-grid { display:grid; grid-template-columns:repeat(auto-fill,minmax(270px,1fr)); gap:16px; }
    .post-card { background:var(--card); border-radius:14px; padding:12px; border:1px solid #232836; }
    .post-card video { width:100%; border-radius:10px; max-height:220px; object-fit:cover; background:#000; }
    .post-meta { display:flex; justify-content:space-between; font-size:12px; color:var(--muted); margin-top:8px; }
    .mini-player { position:fixed; bottom:16px; left:16px; z-index:40; width:320px; background:#1b2130; border:1px solid #334155; border-radius:14px; padding:12px; box-shadow:0 12px 30px rgba(0,0,0,0.45); }
    .mini-player video, .mini-player audio { width:100%; margin-top:8px; }
    .mini-info, .mini-actions { display:flex; justify-content:space-between; align-items:center; gap:8px; }
    .badge { background:var(--accent); padding:2px 8px; border-radius:999px; font-size:12px; }
    .admin-drawer { position:fixed; inset:0; z-index:60; background:#11151f; overflow-y:auto; padding:20px; }
    .publish-form, .admin-item { background:var(--card); border:1px solid #283044; border-radius:12px; padding:14px; margin-bottom:14px; display:flex; flex-direction:column; gap:10px; }
    input, textarea, select, button { padding:10px; border-radius:8px; border:1px solid #2d3548; background:#0d1017; color:var(--text); }
    button { background:var(--accent); border:none; cursor:pointer; font-weight:600; }
    button.secondary { background:#374151; }
    button.danger { background:var(--danger); }
    .stats-grid { display:grid; grid-template-columns:repeat(4,1fr); gap:10px; margin-bottom:16px; }
    .stat-box { background:var(--card); padding:12px; border-radius:10px; text-align:center; }
    .modal { position:fixed; inset:0; z-index:70; background:rgba(0,0,0,0.7); display:flex; align-items:center; justify-content:center; }
    .modal-card { background:var(--card); padding:20px; border-radius:14px; width:300px; display:flex; flex-direction:column; gap:12px; }
    .modal-actions { display:flex; gap:8px; }
    .footer { text-align:center; padding:24px; color:var(--muted); font-size:13px; }
    .ghost-secret { background:transparent; color:#374151; padding:2px 6px; }
    .hidden { display:none !important; }
  </style>
</head>
<body>
  <header class="topbar">
    <h1>قصص وفيديوهات</h1>
    <div class="filters">
      <button class="filter-btn active" data-filter="all">الكل</button>
      <button class="filter-btn" data-filter="story">القصص</button>
      <button class="filter-btn" data-filter="video">الفيديوهات</button>
    </div>
  </header>

  <main class="container">
    <section>
      <h2>القصص</h2>
      <div id="storiesRow" class="stories-row"></div>
    </section>
    <section>
      <h2>الفيديوهات</h2>
      <div id="feedGrid" class="feed-grid"></div>
    </section>
  </main>

  <div id="miniPlayer" class="mini-player hidden">
    <div class="mini-info">
      <span id="miniBadge" class="badge">صوت</span>
      <strong id="miniTitle">عنوان المقطع</strong>
    </div>
    <div class="mini-actions">
      <button id="pipBtn" type="button">منبثق PiP</button>
      <button id="closeMiniBtn" type="button">إغلاق</button>
    </div>
    <video id="activeVideo" playsinline controls class="hidden"></video>
    <audio id="activeAudio" controls class="hidden"></audio>
  </div>

  <div id="loginModal" class="modal hidden">
    <div class="modal-card">
      <h3>دخول الأدمن</h3>
      <input id="adminPinInput" type="password" placeholder="أدخل رمز الأدمن" />
      <div class="modal-actions">
        <button id="loginSubmitBtn" type="button">دخول</button>
        <button id="loginCancelBtn" type="button" class="secondary">إلغاء</button>
      </div>
    </div>
  </div>

  <aside id="adminDrawer" class="admin-drawer hidden">
    <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:14px;">
      <h2>لوحة الأدمن</h2>
      <button id="closeAdminBtn" type="button">إغلاق</button>
    </div>
    <div id="adminStats" class="stats-grid"></div>
    <form id="publishForm" class="publish-form">
      <h3>نشر محتوى جديد</h3>
      <select name="type">
        <option value="video">فيديو</option>
        <option value="story">قصة</option>
        <option value="audio">مقطع صوتي</option>
      </select>
      <label>وضع التشغيل عند الخروج / الخلفية:</label>
      <select name="playbackMode">
        <option value="video">فيديو منبثق (PiP)</option>
        <option value="audio">صوت فقط في الخلفية</option>
      </select>
      <input type="text" name="title" placeholder="عنوان المحتوى" required />
      <textarea name="caption" placeholder="وصف أو نص القصة"></textarea>
      <label><input type="checkbox" name="pinned" /> تثبيت في الأعلى</label>
      <input type="file" name="media" accept="video/*,audio/*,image/*" />
      <button type="submit">نشر الآن</button>
    </form>
    <h3>إدارة المنشورات</h3>
    <div id="adminPostsList"></div>
  </aside>

  <footer class="footer">
    <span>وضع المشاهدة فقط — النشر متاح للأدمن</span>
    <button id="fallbackAdminBtn" class="ghost-secret" type="button" title="Admin">·</button>
  </footer>

  <script>
    let allPosts = [], currentFilter = 'all', adminToken = sessionStorage.getItem('adminToken') || '', activePost = null;
    const storiesRow = document.getElementById('storiesRow'), feedGrid = document.getElementById('feedGrid');
    const miniPlayer = document.getElementById('miniPlayer'), miniBadge = document.getElementById('miniBadge'), miniTitle = document.getElementById('miniTitle');
    const activeVideo = document.getElementById('activeVideo'), activeAudio = document.getElementById('activeAudio');
    const loginModal = document.getElementById('loginModal'), adminDrawer = document.getElementById('adminDrawer');

    async function loadPosts() {
      const res = await fetch('/api/posts');
      allPosts = await res.json();
      renderPublic();
      if (adminToken) renderAdminPosts();
    }

    function escapeHtml(str) {
      return String(str).replace(/[&<>"']/g, m => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[m]));
    }

    function renderPublic() {
      const stories = allPosts.filter(p => p.type === 'story');
      storiesRow.innerHTML = stories.map(s => `<div class="story-card" onclick="playPost('${s.id}')"><strong>${escapeHtml(s.title)}</strong><p style="font-size:12px;color:#9ca3af;margin:6px 0 0;">${escapeHtml(s.caption || 'قصة')}</p></div>`).join('') || '<p style="color:#9ca3af">لا توجد قصص حالياً</p>';
      const filtered = allPosts.filter(p => p.type !== 'story' && (currentFilter === 'all' || p.type === currentFilter));
      feedGrid.innerHTML = filtered.map(p => `
        <article class="post-card">
          ${p.mediaUrl && p.type !== 'audio' ? `<video src="${p.mediaUrl}" controls playsinline onplay="onCardPlay('${p.id}')"></video>` : `<div style="padding:28px;text-align:center;background:#0d1017;border-radius:10px;">${p.type === 'audio' ? '🎧 مقطع صوتي' : '📄 منشور'}</div>`}
          <h3 style="margin:10px 0 4px;">${escapeHtml(p.title)}</h3>
          <p style="margin:0;color:#9ca3af;font-size:14px;">${escapeHtml(p.caption || '')}</p>
          <div class="post-meta"><span>${p.playbackMode === 'audio' ? 'وضع صوتي' : 'وضع فيديو PiP'}</span><span>👁 ${p.views || 0}</span></div>
          <button style="width:100%;margin-top:10px;" onclick="playPost('${p.id}')">تشغيل في المشغل الذكي</button>
        </article>`).join('');
    }

    window.onCardPlay = async function(id) {
      const post = allPosts.find(p => p.id === id);
      if (!post) return;
      activePost = post;
      updateMediaSession(post);
      await fetch(`/api/posts/${id}/view`, { method: 'POST' });
    };

    window.playPost = async function(id) {
      const post = allPosts.find(p => p.id === id);
      if (!post || !post.mediaUrl) return;
      activePost = post;
      miniPlayer.classList.remove('hidden');
      miniTitle.textContent = post.title;
      if (post.playbackMode === 'audio') {
        miniBadge.textContent = 'صوت فقط';
        activeVideo.classList.add('hidden'); activeVideo.pause();
        activeAudio.classList.remove('hidden'); activeAudio.src = post.mediaUrl;
        await activeAudio.play().catch(() => {});
      } else {
        miniBadge.textContent = 'فيديو PiP';
        activeAudio.classList.add('hidden'); activeAudio.pause();
        activeVideo.classList.remove('hidden'); activeVideo.src = post.mediaUrl;
        await activeVideo.play().catch(() => {});
      }
      updateMediaSession(post);
      await fetch(`/api/posts/${id}/view`, { method: 'POST' });
      loadPosts();
    };

    function updateMediaSession(post) {
      if ('mediaSession' in navigator) {
        navigator.mediaSession.metadata = new MediaMetadata({ title: post.title, artist: post.playbackMode === 'audio' ? 'وضع الصوت فقط' : 'فيديو منبثق', album: 'قصص وفيديوهات' });
      }
    }

    async function requestPiP() {
      if (activePost?.playbackMode === 'video' && !document.pictureInPictureElement && activeVideo.requestPictureInPicture) {
        await activeVideo.requestPictureInPicture().catch(() => {});
      }
    }

    document.getElementById('pipBtn').addEventListener('click', requestPiP);
    document.getElementById('closeMiniBtn').addEventListener('click', () => { activeVideo.pause(); activeAudio.pause(); miniPlayer.classList.add('hidden'); });
    document.addEventListener('visibilitychange', () => { if (document.hidden && activePost?.playbackMode === 'video' && !activeVideo.paused) requestPiP(); });

    document.querySelectorAll('.filter-btn').forEach(btn => btn.addEventListener('click', () => {
      document.querySelectorAll('.filter-btn').forEach(b => b.classList.remove('active'));
      btn.classList.add('active');
      currentFilter = btn.dataset.filter;
      renderPublic();
    }));

    let threeFingerTriggered = false;
    document.addEventListener('touchstart', (e) => {
      if (e.touches.length === 3 && !threeFingerTriggered) {
        threeFingerTriggered = true;
        openAdminFlow();
        setTimeout(() => { threeFingerTriggered = false; }, 1200);
      }
    }, { passive: true });
    document.addEventListener('keydown', (e) => { if (e.ctrlKey && e.shiftKey && e.key.toLowerCase() === 'a') openAdminFlow(); });
    document.getElementById('fallbackAdminBtn').addEventListener('click', openAdminFlow);

    async function openAdminFlow() {
      if (adminToken) { adminDrawer.classList.remove('hidden'); loadAdminStats(); renderAdminPosts(); }
      else loginModal.classList.remove('hidden');
    }

    document.getElementById('loginCancelBtn').addEventListener('click', () => loginModal.classList.add('hidden'));
    document.getElementById('loginSubmitBtn').addEventListener('click', async () => {
      const pin = document.getElementById('adminPinInput').value;
      const res = await fetch('/api/admin/login', { method:'POST', headers:{'Content-Type':'application/json'}, body:JSON.stringify({pin}) });
      if (!res.ok) return alert('رمز الأدمن غير صحيح');
      const data = await res.json();
      adminToken = data.token;
      sessionStorage.setItem('adminToken', adminToken);
      loginModal.classList.add('hidden');
      adminDrawer.classList.remove('hidden');
      loadAdminStats(); renderAdminPosts();
    });
    document.getElementById('closeAdminBtn').addEventListener('click', () => adminDrawer.classList.add('hidden'));

    document.getElementById('publishForm').addEventListener('submit', async (e) => {
      e.preventDefault();
      const fd = new FormData(e.target);
      fd.set('pinned', e.target.pinned.checked ? 'true' : 'false');
      const res = await fetch('/api/posts', { method:'POST', headers:{Authorization:`Bearer ${adminToken}`}, body:fd });
      if (!res.ok) return alert('فشل النشر');
      e.target.reset();
      await loadPosts(); loadAdminStats();
    });

    async function loadAdminStats() {
      const res = await fetch('/api/admin/stats', { headers:{Authorization:`Bearer ${adminToken}`} });
      if (!res.ok) return;
      const s = await res.json();
      document.getElementById('adminStats').innerHTML = `
        <div class="stat-box"><strong>${s.totalPosts}</strong><div>المنشورات</div></div>
        <div class="stat-box"><strong>${s.totalViews}</strong><div>المشاهدات</div></div>
        <div class="stat-box"><strong>${s.videoCount}</strong><div>وضع فيديو</div></div>
        <div class="stat-box"><strong>${s.audioCount}</strong><div>وضع صوت</div></div>`;
    }

    function renderAdminPosts() {
      document.getElementById('adminPostsList').innerHTML = allPosts.map(p => `
        <div class="admin-item">
          <strong>${escapeHtml(p.title)}</strong>
          <div style="display:flex;gap:8px;flex-wrap:wrap;">
            <select onchange="updateMode('${p.id}', this.value)">
              <option value="video" ${p.playbackMode === 'video' ? 'selected' : ''}>صوت + فيديو منبثق</option>
              <option value="audio" ${p.playbackMode === 'audio' ? 'selected' : ''}>صوت فقط في الخلفية</option>
            </select>
            <button class="secondary" onclick="togglePin('${p.id}', ${!p.pinned})">${p.pinned ? 'إلغاء التثبيت' : 'تثبيت'}</button>
            <button class="danger" onclick="deletePost('${p.id}')">حذف</button>
          </div>
        </div>`).join('');
    }

    window.updateMode = async (id, playbackMode) => { await fetch(`/api/posts/${id}`, { method:'PATCH', headers:{'Content-Type':'application/json',Authorization:`Bearer ${adminToken}`}, body:JSON.stringify({playbackMode}) }); loadPosts(); loadAdminStats(); };
    window.togglePin = async (id, pinned) => { await fetch(`/api/posts/${id}`, { method:'PATCH', headers:{'Content-Type':'application/json',Authorization:`Bearer ${adminToken}`}, body:JSON.stringify({pinned}) }); loadPosts(); };
    window.deletePost = async (id) => { await fetch(`/api/posts/${id}`, { method:'DELETE', headers:{Authorization:`Bearer ${adminToken}`} }); loadPosts(); loadAdminStats(); };

    loadPosts();
  </script>
</body>
</html>
"""


@app.get("/", response_class=HTMLResponse)
def home():
    return HTML_PAGE


@app.post("/api/admin/login")
def admin_login(req: LoginRequest):
    if str(req.pin) != str(ADMIN_PIN):
        raise HTTPException(status_code=403, detail="رمز الأدمن غير صحيح")
    raw = f"{time.time()}-{uuid.uuid4()}".encode()
    token = hmac.new(ADMIN_SECRET.encode(), raw, hashlib.sha256).hexdigest()
    tokens[token] = time.time() + 60 * 60 * 12
    return {"token": token}


@app.get("/api/posts")
def get_posts():
    posts = read_posts()
    posts.sort(key=lambda p: (not bool(p.get("pinned")),))
    return posts


@app.post("/api/posts/{post_id}/view")
def add_view(post_id: str):
    posts = read_posts()
    for p in posts:
        if p["id"] == post_id:
            p["views"] = int(p.get("views", 0)) + 1
            write_posts(posts)
            return {"views": p["views"]}
    raise HTTPException(status_code=404, detail="غير موجود")


@app.post("/api/posts")
def create_post(
    authorization: Optional[str] = Header(default=None),
    type: str = Form("video"),
    playbackMode: str = Form("video"),
    title: str = Form("بدون عنوان"),
    caption: str = Form(""),
    pinned: str = Form("false"),
    media: Optional[UploadFile] = File(default=None),
):
    verify_admin(authorization)
    media_url = ""
    if media and media.filename:
        ext = Path(media.filename).suffix.lower()
        safe_name = f"{int(time.time())}-{uuid.uuid4().hex[:8]}{ext}"
        dest = UPLOADS_DIR / safe_name
        with dest.open("wb") as f:
            f.write(media.file.read())
        media_url = f"/uploads/{safe_name}"

    posts = read_posts()
    new_post = {
        "id": str(uuid.uuid4()),
        "type": type if type in ("video", "story", "audio") else "video",
        "playbackMode": "audio" if playbackMode == "audio" else "video",
        "title": title.strip() or "بدون عنوان",
        "caption": caption.strip(),
        "mediaUrl": media_url,
        "pinned": pinned.lower() == "true",
        "views": 0,
        "createdAt": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
    }
    posts.insert(0, new_post)
    write_posts(posts)
    return JSONResponse(status_code=201, content=new_post)


@app.patch("/api/posts/{post_id}")
def patch_post(post_id: str, req: PatchPostRequest, authorization: Optional[str] = Header(default=None)):
    verify_admin(authorization)
    posts = read_posts()
    for p in posts:
        if p["id"] == post_id:
            if req.playbackMode in ("audio", "video"):
                p["playbackMode"] = req.playbackMode
            if req.title is not None:
                p["title"] = req.title.strip()
            if req.caption is not None:
                p["caption"] = req.caption.strip()
            if req.pinned is not None:
                p["pinned"] = req.pinned
            write_posts(posts)
            return p
    raise HTTPException(status_code=404, detail="غير موجود")


@app.delete("/api/posts/{post_id}")
def delete_post(post_id: str, authorization: Optional[str] = Header(default=None)):
    verify_admin(authorization)
    posts = read_posts()
    target = next((p for p in posts if p["id"] == post_id), None)
    if not target:
        raise HTTPException(status_code=404, detail="غير موجود")
    media_url = target.get("mediaUrl", "")
    if media_url.startswith("/uploads/"):
        file_path = UPLOADS_DIR / Path(media_url).name
        if file_path.exists():
            file_path.unlink()
    posts = [p for p in posts if p["id"] != post_id]
    write_posts(posts)
    return {"ok": True}


@app.get("/api/admin/stats")
def admin_stats(authorization: Optional[str] = Header(default=None)):
    verify_admin(authorization)
    posts = read_posts()
    return {
        "totalPosts": len(posts),
        "totalViews": sum(int(p.get("views", 0)) for p in posts),
        "videoCount": sum(1 for p in posts if p.get("playbackMode") == "video"),
        "audioCount": sum(1 for p in posts if p.get("playbackMode") == "audio"),
    }

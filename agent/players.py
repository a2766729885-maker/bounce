"""Read time-labelled screenshots of public, embeddable ads. Never fetch player streams."""
import asyncio
import html
import io
import os
import re
import sys
from urllib.parse import parse_qs, urlsplit

from PIL import Image, ImageChops, ImageStat
from project import HERE
from react_agent import vision
import fieldwork as web
import film_length
import film_study

VIEWER = "http://127.0.0.1:2027/film-viewer"
YT = {"youtube.com","www.youtube.com","m.youtube.com","youtu.be","www.youtube-nocookie.com"}
VM = {"vimeo.com","www.vimeo.com","player.vimeo.com"}
HOSTS = ("www.youtube.com","www.youtube-nocookie.com","ytimg.com","googlevideo.com",
         "gstatic.com","player.vimeo.com","vimeocdn.com","akamaized.net")
NOTE = "公开播放器静音抽样。时间为近似播放位置，未测音轨和精确切点。播放器控件、标题和推荐浮层不属于广告画面。"

def player_error(code):
    reason={2:"视频参数无效",5:"HTML5 播放中断",100:"影片不存在或非公开",
            101:"发布方不允许嵌入",150:"发布方不允许嵌入",153:"播放器未识别来源"}
    return f"YouTube {code} · {reason.get(code,'播放器无法播放')}"

def identity(url):
    if not web.clean_url(url):
        return None
    u=urlsplit(url)
    path=u.path.strip("/")
    if u.hostname in YT:
        if u.hostname=="youtu.be":
            key=path
        elif path=="watch":
            key=parse_qs(u.query).get("v",[""])[0]
        elif path.startswith(("embed/","shorts/")):
            key=path.split("/",1)[1]
        else:
            return None
        if re.fullmatch(r"[A-Za-z0-9_-]{11}",key):
            return "YouTube",key
    if u.hostname in VM and "h" not in parse_qs(u.query,keep_blank_values=True):
        m=re.fullmatch(r"(?:video/)?([0-9]{5,14})",path)
        if m:
            return "Vimeo",m[1]
    return None

def candidates(sources,groups=(),exclude=()):
    seen={identity(u) for u in exclude}
    rows=[]
    for item in [*sources,*(v for r,_ in groups for v in r.get("embeds",[]))]:
        url=item.get("url","")
        key=identity(url)
        if not key or key in seen:
            continue
        seen.add(key)
        name,code=key
        title=item.get("title","")[:140]
        rows.append(dict(url=url,title=title,player=name,code=code))
    # Keep the searcher's order. A bare URL has less provenance than a named film.
    rows.sort(key=lambda r:not r["title"] or r["title"].startswith("https://"))
    return rows

def wrapper(row):
    code=row["code"]
    if row["player"]=="YouTube":
        host="www.youtube-nocookie.com" if "youtube-nocookie.com" in row["url"] else "www.youtube.com"
        frame=f"https://{host}/embed/{code}?enablejsapi=1&controls=0&origin=http%3A%2F%2F127.0.0.1%3A2027"
        sdk="https://www.youtube.com/iframe_api"
    else:
        frame=f"https://player.vimeo.com/video/{code}?muted=1&dnt=1"
        sdk="https://player.vimeo.com/api/player.js"
    return ('<body style="margin:0;background:black"><iframe style="border:0" width="640" height="360" '
            f'id="film" src="{html.escape(frame)}" allow="autoplay"></iframe><script src="{sdk}"></script>')

def allowed(url):
    if not web.clean_url(url):
        return False
    host=urlsplit(url).hostname
    return any(host==domain or host.endswith("."+domain) for domain in HOSTS)

async def open_player(page,row):
    await page.goto(VIEWER,wait_until="domcontentloaded",timeout=6500)
    if row["player"]=="YouTube":
        await page.wait_for_function("()=>window.YT && YT.Player",timeout=4500)
        await page.evaluate("""()=>new Promise((ok,fail)=>{
            window.pl=new YT.Player('film',{events:{
                onReady(){pl.mute();pl.playVideo();ok()},
                onError(e){window.errorCode=e.data;ok()}
            }})
        })""")
    else:
        await page.evaluate("""async()=>{window.pl=new Vimeo.Player('film');
            await pl.ready();await pl.setMuted(true);await pl.play()}""")
    await page.wait_for_function("""async()=>window.errorCode ||
        (await pl.getDuration()>0 && await pl.getCurrentTime()>.12)""",timeout=5500)
    code=await page.evaluate("()=>window.errorCode || false")
    if code:
        raise ValueError(player_error(code))
    seconds,title=await page.evaluate("""async()=>[await pl.getDuration(),
        typeof pl.getVideoTitle==='function'?await pl.getVideoTitle():pl.getVideoData().title]""")
    if not seconds or seconds<2 or seconds>600:
        raise ValueError("非可抽样的短片")
    if row.get("select"):
        # Don't let a short ad end while the other players report their durations.
        await page.evaluate("()=>typeof pl.pauseVideo==='function'?pl.pauseVideo():pl.pause()")
    return seconds,str(title or row["title"])[:160]

def thumbnail(buf):
    with Image.open(io.BytesIO(buf)) as im:
        return im.convert("L").resize((80,45)).crop((5,9,75,36))

def distinct(samples):
    """Reject a single still, stalled playback, or a UI change on a blank screen."""
    thumbs=[]
    for _,buf in samples:
        im=thumbnail(buf)
        if ImageStat.Stat(im).stddev[0] < 4:
            continue
        if all(ImageStat.Stat(ImageChops.difference(im,old)).mean[0]>3 for old in thumbs):
            thumbs.append(im)
    return len(thumbs)>=3

async def capture(page,video,target,seconds):
    """Require a moving player clock, the right duration and actual presented frames."""
    await page.evaluate("""async t=>{
        if(typeof pl.seekTo==='function'){
            pl.seekTo(t,true);
            if(pl.getPlayerState()!==1) pl.playVideo()
        }else{await pl.setCurrentTime(t);await pl.play()}
    }""",target)
    when=await video.evaluate("""(v,[t,d])=>new Promise(resolve=>{
        let id,first;
        const stop=setTimeout(()=>{v.cancelVideoFrameCallback(id);resolve(null)},3300);
        function frame(now,m){
            if(!v.seeking && !v.paused && v.readyState>=2 && v.videoWidth &&
                Math.abs(v.duration-d)<1.5 && Math.abs(v.currentTime-m.mediaTime)<.3 &&
                m.mediaTime>=t-.12 && m.mediaTime<t+1.5){
                first ??= m.mediaTime;
                if(m.mediaTime-first>=Math.min(.32,Math.max(.08,(d-t)/3))){
                    clearTimeout(stop);resolve(m.mediaTime);return;
                }
            }
            id=v.requestVideoFrameCallback(frame);
        }
        id=v.requestVideoFrameCallback(frame);
    })""",[target,seconds])
    if when is None:
        return None
    buf=await page.screenshot(type="jpeg",quality=83,timeout=1000)
    after=await video.evaluate("v=>v.seeking || v.readyState<2 ? null : v.currentTime")
    if after is None or abs(after-when)>.45 or ImageStat.Stat(thumbnail(buf)).stddev[0]<4:
        return None
    return round(when,2),buf

def overview(samples,seconds,missed,reason):
    samples=sorted(samples,key=lambda p:p[0])
    if len(samples)<3 or not distinct(samples):
        raise ValueError(f"{reason or '画面变化不足'}，取到 {len(samples)} 帧，未验证三个不同画面")
    first,last=samples[0][0],samples[-1][0]
    coverage=film_study.coverage(min(180,seconds),[t for t,_ in samples])
    partial=bool(coverage["missing"]) or seconds>180
    note=NOTE+f" 实际采样 {len(samples)} 帧，范围 {first}–{last} 秒。"
    if partial:
        note+="仅局部可见，不能概括全片。"
    if coverage["missing"]:
        note+=f" 逐秒缺口（区间起点）{coverage['missing'][:12]}。"
    if last<seconds*.9:
        note+="未覆盖片尾，不能推断收尾方式。"
    if missed and reason:
        note+=f" 未取到 {missed[:12]} 秒附近画面。{reason}"
    return dict(partial=partial,coverage=coverage,missed_s=missed,note=note),[
        dict(time=t,preview=vision.cache_preview(buf),level="视频抽帧") for t,buf in samples]

def overview_targets(seconds):
    span=min(seconds,180)
    # Allow playback and a screenshot to settle before short clips end.
    return [min(2,span*.035),min(10,span*.14),span*.28,span*.42,span*.56,span*.70,
            span*.84,min(span*.95,span-min(.72,span*.12))]

async def sample_preview(page, seconds):
    """A small, verified contact sheet. Do not run the expensive recovery pass."""
    from playwright.async_api import Error
    video=page.frame_locator("#film").locator("video:visible").first
    samples=[]
    try:
        async with asyncio.timeout(8):
            await video.wait_for(state="visible",timeout=2500)
            end=seconds-min(.9,seconds*.2)
            for i in range(film_length.PREVIEW_FRAMES):
                target=end*i/(film_length.PREVIEW_FRAMES-1)
                shot=await capture(page,video,target,seconds)
                if shot and 0<=shot[0]<seconds and (not samples or shot[0]>samples[-1][0]):
                    samples.append(shot)
    except (TimeoutError,Error):
        pass
    if len(samples)<3 or not distinct(samples):
        raise ValueError("选片预览未取得三个可核验的不同画面")
    return [dict(time=t,preview=vision.cache_preview(buf),level="视频抽帧") for t,buf in samples]

async def sample(page,row,seconds):
    """First pass at 1 Hz. Retake missed seconds using the actual player clock."""
    from playwright.async_api import Error
    video=page.frame_locator("#film").locator("video:visible").first
    await video.wait_for(state="visible",timeout=3000)
    duration=await video.evaluate("v=>v.duration")
    span=duration if duration and abs(duration-seconds)<1.5 else seconds
    end=min(180,span)
    clock=asyncio.get_running_loop().time
    remaining=row.get("deadline",clock()+110)-clock()
    window=dict(start_s=.20,end_s=end,fps=1,count=film_study.seconds_to_cover(end),overview=True,
                observed=[])
    try:
        # Sequential playback avoids a buffer miss at every seek on short ads.
        async with asyncio.timeout(min(max(1,remaining-5),6+end/(2 if end>20 else 1))):
            samples=await sample_window(page,span,window)
    except (ValueError,TimeoutError,Error):
        samples=window["observed"]
    if len(samples)<2:
        return await sparse_recovery(page,video,span)
    missing=film_study.coverage(end,[s[0] for s in samples])["missing"]
    try:
        async with asyncio.timeout(min(6,max(0,row.get("deadline",clock()+7)-clock()-1))):
            for k in (missing if len(missing)<=6 else [missing[-1],*missing[:5]]):
                shot=await capture(page,video,k+.06,span)
                if shot and int(shot[0])==k:
                    samples.append(shot)
    except (TimeoutError,Error):
        pass
    missing=film_study.coverage(end,[s[0] for s in samples])["missing"]
    return overview(samples,span,missing,"")


async def sparse_recovery(page,video,seconds):
    """A buffer stall can still leave usable fragments. Never mark them as full."""
    from playwright.async_api import Error
    samples,missed=[],[]
    reason=""
    # Establish the opening even for long films. Keep time for recovery within our deadline.
    # API durations can round upwards by almost a second. Use the actual video clock.
    duration=await video.evaluate("v=>v.duration")
    span=duration if duration and abs(duration-seconds)<1.5 else seconds
    targets=overview_targets(span)
    tail=targets[-1]
    deadline=asyncio.get_running_loop().time()+16
    recovery=False
    while targets:
        t=targets.pop(0)
        try:
            async with asyncio.timeout_at(min(deadline,asyncio.get_running_loop().time()+4.6)):
                shot=await capture(page,video,t,span)
                if shot and all(abs(shot[0]-at)>.09 for at,_ in samples):
                    samples.append(shot)
                    if len(samples)==1 and not recovery:
                        # Some embeds expose only rounded metadata until the first seek.
                        measured=await video.evaluate("v=>v.duration")
                        if measured and measured!=span and abs(measured-seconds)<1.5:
                            span=measured
                            updated=overview_targets(span)
                            targets=updated[len(updated)-len(targets):]
                            if targets:
                                tail=targets[-1]
                    continue
                missed.append(round(t,2))
                code=await page.evaluate("()=>window.errorCode || false")
                if code:
                    reason=player_error(code)
                    break
                ranges=await video.evaluate("v=>Array.from({length:v.buffered.length},(_,i)=>[v.buffered.start(i),v.buffered.end(i)])")
                if not ranges or t<ranges[-1][1]:
                    continue
                end=ranges[-1][1]
                reason=f"缓冲至约 {end:.1f} 秒。"
                if recovery:
                    break
                # Recover observations inside buffered footage. Try the tail once after that.
                recovery=True
                extra=[end*p for p in (.12,.51,.96) if end>3 and
                       any(a<=end*p<b-.3 for a,b in ranges) and
                       all(abs(end*p-at)>min(3,end*.09) for at,_ in samples)]
                targets=extra+([tail] if t<tail else [])
        except (TimeoutError,Error):
            if round(t,2) not in missed:
                missed.append(round(t,2))
            reason="播放器等待超时或播放中断。"
            if asyncio.get_running_loop().time()>=deadline:
                break
    return overview(samples,span,missed,reason)


async def sample_window(page,seconds,window):
    """Seek once, then watch presented frames in order, sampling by media time."""
    start,end,fps=window["start_s"],window["end_s"],window["fps"]
    if end>seconds+.01:
        raise ValueError("所选片段超出了可播放时长")
    player_rate=2 if window.get("overview") and end>20 else .25 if fps>6 else .5 if fps>3 else 1
    preroll=max(0,start-min(1.6,player_rate*2))
    video=page.frame_locator("#film").locator("video:visible").first
    await video.wait_for(state="visible",timeout=3500)
    await page.evaluate("""async ([t,rate])=>{
        if (typeof pl.seekTo==='function'){
            const choices=pl.getAvailablePlaybackRates();
            if(choices.includes(rate)) pl.setPlaybackRate(rate);
            pl.seekTo(t,true);
            if(pl.getPlayerState()!==1)pl.playVideo();
        }else{
            try{await pl.setPlaybackRate(rate)}catch{}
            await pl.setCurrentTime(t); await pl.play();
        }
    }""",[preroll,player_rate])
    # Never label requested time as observed time. The clock may advance while buffering.
    await video.evaluate("""v=>{
        window.presented=null;
        const tick=(now,meta)=>{
            if(!v.seeking && !v.paused && v.readyState>=2 && v.videoWidth)
                window.presented=[meta.mediaTime,v.duration,performance.now()];
            else window.presented=null;
            v.requestVideoFrameCallback(tick);
        };
        v.requestVideoFrameCallback(tick);
    }""")
    samples=window.get("observed",[])
    for k in range(window["count"]):
        target=start+k/fps
        try:
            async with asyncio.timeout(7 if k==0 else 4):
                at=await video.evaluate("""async(v,[t,limit,duration,previous])=>{
                    const until=performance.now()+5500;
                    while(performance.now()<until){
                        const m=window.presented;
                        if(m && !v.seeking && v.readyState>=2 && Math.abs(m[1]-duration)<1.5 &&
                            Math.abs(v.currentTime-m[0])<.3 && performance.now()-m[2]<380 &&
                            m[0]>=t-.015 && m[0]>previous+.01 && m[0]<limit)return m[0];
                        if(m && m[0]>=limit && previous>=0)return null;
                        await new Promise(r=>setTimeout(r,12));
                    }
                    return null;
                }""",[target,end,seconds,samples[-1][0] if samples else -1])
                if at is None:
                    break
                if at<start-.016 or at-target>max(.09,.72/fps):
                    continue
                buf=await page.screenshot(type="jpeg",quality=85,timeout=1200)
                last=await video.evaluate("v=>!v.seeking && window.presented ? window.presented[0] : null")
                if last is None or last<at or last-at>max(.12,.45/fps):
                    continue
                when=round((at+last)/2,3)
                if start<=when<end and (not samples or when>samples[-1][0]):
                    samples.append((when,buf))
        except TimeoutError:
            break
    # A held shot is a valid result. Verify presentation and independent timestamps,
    # but do not require the subject to move for every frame.
    if len(samples)<2 or all(ImageStat.Stat(thumbnail(buf)).stddev[0]<4 for _,buf in samples):
        raise ValueError("这段没有取得足够的实帧，可能未缓冲完成。请缩短或调整时间段")
    if window.get("overview"):
        return samples
    return [dict(time=t,preview=vision.cache_preview(buf),level="视频抽帧") for t,buf in samples]


async def one(browser,row):
    from playwright.async_api import Error
    info={k:row[k] for k in ("url","title","player")}
    ctx=None
    async def handler(route):
        req=route.request
        if req.url==VIEWER and req.resource_type=="document":
            return await route.fulfill(content_type="text/html",body=wrapper(row))
        if req.method in ("GET","HEAD","OPTIONS","POST") and allowed(req.url):
            return await route.continue_()
        await route.abort()
    statuses=[]
    try:
        ctx=await browser.new_context(viewport={"width":640,"height":360},service_workers="block",
                                      accept_downloads=False,permissions=[])
        await ctx.route("**/*",handler)
        page=await ctx.new_page()
        def response(res):
            if res.request.resource_type=="document" and res.status>=400:
                statuses.append(res.status)
        page.on("response",response)
        async with asyncio.timeout(9):
            seconds,title=await open_player(page,row)
        info["title"]=title
        window=row.get("window")
        if window:
            if abs(seconds-window["duration"])>1.5:
                raise ValueError("播放器当前片长与原片不一致")
            pics=await sample_window(page,seconds,window)
            return dict(**info,seconds=round(seconds,3),level="视频抽帧",mode="player",note=NOTE),pics
        if select:=row.get("select"):
            rank=await select(seconds)
            if rank>film_length.PREVIEWS:
                return dict(**info,seconds=round(seconds,2),level="片长线索",
                            note="已测片长，本次选片预览名额已满。未取帧。"),[]
            if rank:
                pics=await sample_preview(page,seconds)
                return film_length.preview(dict(**info,seconds=round(seconds,3),
                                               level="视频抽帧",mode="player"),pics)
        stats,pics=await sample(page,row,seconds)
        return dict(**info,seconds=round(seconds,2),truncated=seconds>180,level="视频抽帧",
                    mode="player",**stats),pics
    except (Error,TimeoutError,ValueError,OSError,TypeError) as exc:
        if isinstance(exc,ValueError):
            note=str(exc)[:100]
        elif "PrivacyError" in str(exc):
            note="发布方隐私设置不允许在此嵌入。请换其他公开作品。"
        elif statuses:
            note=f"播放器页面 HTTP {statuses[-1]}，无法公开读取。请换其他公开作品。"
        else:
            note="播放器未能公开播放或读取超时"
        return dict(**info,level="播放器不可用",note=note),[]
    finally:
        if ctx is not None:
            try:
                async with asyncio.timeout(2):
                    await ctx.close()
            except (TimeoutError,Error):
                pass

async def probe(browser,rows,*,target_seconds=None):
    # Measure up to four candidates together. Keep their contexts open so preview
    # and 1 Hz viewing share the same deadline and neither needs a second load.
    rows=rows[:4]
    if not rows:
        return []
    clock=asyncio.get_running_loop().time
    deadline=clock()+(46 if rows[0].get("window") else 112 if len(rows)==1 else 42)
    open_until=clock()+11 if len(rows)>1 else deadline
    ready=asyncio.Event()
    durations={}

    def report(i,seconds=None):
        durations.setdefault(i,seconds)
        if len(durations)==len(rows):
            ready.set()

    async def attempt(i,row):
        async def select(seconds):
            timer.reschedule(deadline)
            report(i,seconds)
            await ready.wait()
            # Use search order as the tie-breaker, never the faster player.
            order=sorted((j for j,t in durations.items() if t),
                         key=lambda j:(abs(durations[j]-target_seconds) if target_seconds else 0,j))
            return order.index(i)
        try:
            async with asyncio.timeout_at(open_until) as timer:
                return await one(browser,dict(row,deadline=deadline,
                                 select=select if len(rows)>1 else None))
        except (TimeoutError,OSError):
            return dict(url=row["url"],title=row["title"],level="未取得画面",note="播放器等待超时"),[]
        finally:
            # A failed player must not make the other candidates wait.
            report(i)

    results=await asyncio.gather(*(attempt(i,row) for i,row in enumerate(rows)))
    failures=[pair for pair in results if not pair[1]]
    previews=[pair for pair in results if pair[1] and pair[0].get("preview_only")]
    clips=[pair for pair in results if pair[1] and not pair[0].get("preview_only")]
    if not clips and previews and deadline-clock()>8:
        # If the measured favourite wouldn't play, promote a verified preview.
        # Keep it as a preview when the detailed pass fails.
        candidate=min(previews,key=lambda pair:film_length.measured_key(pair,target_seconds))
        row=next(r for r in rows if r["url"]==candidate[0]["url"])
        try:
            async with asyncio.timeout_at(deadline):
                replacement=await one(browser,dict(row,deadline=deadline))
            if replacement[1]:
                previews.remove(candidate)
                clips=[replacement]
        except (TimeoutError,OSError):
            pass
    if target_seconds:
        clips=sorted(clips,key=lambda pair:film_length.measured_key(pair,target_seconds))[:1]
    elif len(clips)>1:
        full=[pair for pair in clips if not pair[0].get("partial")]
        partials=[pair for pair in clips if pair[0].get("partial")]
        partials.sort(key=lambda pair:(pair[1][-1]["time"]-pair[1][0]["time"])/max(pair[0].get("seconds",1),1),
                      reverse=True)
        clips=full[:1]+partials[:1]
    return failures+clips+previews

async def watch(sources,groups=(),exclude=(),*,window=None,target_seconds=None):
    rows=candidates(sources,groups,exclude)
    if not rows:
        return []
    if window:
        rows=[dict(rows[0],window=window)]
        target_seconds=None
    try:
        from playwright.async_api import async_playwright, Error
    except ImportError:
        return [(dict(url=rows[0]["url"],title="公开播放器",level="未能启动",note="未安装 Playwright"),[])]
    try:
        async with async_playwright() as pw:
            env={k:os.environ[k] for k in ("SystemRoot","TEMP","TMP","USERPROFILE","PATH","LOCALAPPDATA") if k in os.environ}
            browser=await pw.chromium.launch(channel="msedge",headless=True,chromium_sandbox=True,
                env=env,args=["--disable-background-networking","--mute-audio"],timeout=6500)
            try:
                return await probe(browser,rows,target_seconds=target_seconds)
            finally:
                await browser.close()
    except (Error,TimeoutError,OSError):
        return [(dict(url=rows[0]["url"],title="公开播放器",level="未取得画面",note="浏览器启动失败或播放器等待超时"),[])]

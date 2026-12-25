"""Bounded local measurements. No source audio is kept or returned."""
from array import array
from bisect import bisect_left, bisect_right
import math
import re
import subprocess
import sys

import imageio_ffmpeg


def beat_schema():
    import board
    p=board.field
    return dict(type="array",maxItems=16,description=(
        "沿 film_range 顺序分段覆盖全部所选样帧。完整短片至少用三段解释开头、中段和收尾，"
        "每段可含多个镜头。各段从上段之后开始。未取片或舍弃则 []。"),
        items=board.obj(dict(
            through=p("原片本段最后一帧在回执中的图号（含），最后一段等于 film_range 结束图号","integer"),
            observe=p("已见的景别、动作与信息变化；只描述可见部分"),
            logic=p("镜头顺序、停留或剪辑怎样改变注意力和叙事；不用猜切点"),
            adapt=p("本片怎样换主体、镜头或调度完成对应作用，舍弃时写自己的替代方案"),
            until_s=p("本片这一段结束的累计秒数；最后一段是本片总时长","number"))))


def map_beats(board_data,selection,beats):
    """Bind each declared phase to real frame numbers within one checked range."""
    import board
    if not selection:
        if beats:
            raise ValueError("没有采用原片时 film_beats 应留空")
        return
    media,first,end=selection
    frame=media[first-1]
    group=[i for i,x in enumerate(media,1) if "time" in x and x.get("group")==frame.get("group")]
    if (first,end)!=(group[0],group[-1]):
        raise ValueError(f"按同一片源的全部已见样本 {group[0]}-{group[-1]} 分析。局部不适用请写替代做法")
    if len(beats)<min(3,len(group)):
        raise ValueError("请分段核对原片开头、中段与收尾，并分配本片时间")
    start_s=0
    mapped=[]
    lines=[]
    for i,entry in enumerate(beats,1):
        board.require_text(entry,["observe","logic","adapt"])
        last,until=entry["through"],entry["until_s"]
        if type(last)!=int or not first<=last<=end:
            raise ValueError("through 需是递增的原片回执图号，且在 film_range 内")
        if type(until) not in (float,int) or not math.isfinite(until) or not start_s<until:
            raise ValueError("本片各段累计结束秒数须为递增的有限正数")
        times=[x["time"] for x in media[first-1:last]]
        mapped.append(dict(**entry,first=first,times=times,start_s=start_s))
        at=f"{times[0]:g}" if len(times)==1 else f"{times[0]:g}–{times[-1]:g}"
        lines.append(f"第{i}段 · 原片约 {at} 秒 · {entry['observe']} {entry['logic']}\n本片 {start_s:g}–{until:g} 秒 · {entry['adapt']}")
        first,start_s=last+1,until
    if first!=end+1:
        raise ValueError("film_beats 尚未覆盖所选片尾，最后一个 through 应为 "+str(end))
    board_data["film_beats"]=mapped
    board_data["timing"]+="\n\n"+"\n\n".join(lines)


def apply_beats(plan,chosen,lines):
    if not plan and not chosen:
        return
    if not chosen or any(type(i)!=int or not 1<=i<=len(plan) for i in chosen):
        raise ValueError("用 beats 标明这张图对应本片的哪一段，序号从 1 开始")
    if lines is None:
        return
    for i in dict.fromkeys(chosen):
        row=plan[i-1]
        lines.append(f"本片第{i}段 {row['start_s']:g}–{row['until_s']:g}秒，按本镜瞬间取景。{row['adapt']}")
        if row.get("effect"):
            lines.append("本段要传达的观感："+row["effect"])


def edit_check(beats,periods,renders):
    """Flag discrepancies for review. A hold or composite can span multiple phases."""
    bindings={r["file"]:r.get("beats",[]) for r in renders}
    summary=[]
    for i,beat in enumerate(beats,1):
        begin,end=beat["start_s"],beat["until_s"]
        actual=[f for a,b,f in periods if a<end-.001 and b>begin+.001]
        summary.append(dict(beat=i,seconds=[begin,end],purpose=beat["adapt"],files=actual,
                            **({"finding":beat["finding"],"effect":beat["effect"]} if "finding" in beat else {}),
                            **{k:beat[k] for k in ("camera","edit","transfer") if k in beat},
                            unverified=[f for f in actual if f not in bindings],
                            check_match=[f for f in actual if f in bindings and i not in bindings[f]],
                            end_near_cut=any(abs(b-end)<=.05 for _,b,_ in periods)))
    return dict(phases=summary,delta_s=round(periods[-1][1]-beats[-1]["until_s"],3),
        check="逐段核实实际画面和新信息。合成图或跨段长镜请回看，偏离有意则说明，否则重剪。")


def seconds_to_cover(duration):
    # A nominal 15 s spot may be advertised as 14.98 or 15.03 by the container.
    return max(1, math.floor(duration + .05))


def coverage(duration, timestamps):
    """Use presented timestamps, never the number of requested frames."""
    count=seconds_to_cover(duration)
    bins={int(t) for t in timestamps if 0 <= t < duration}
    missing=[k for k in range(count) if k not in bins]
    return dict(total=count,covered=count-len(missing),missing=missing)


def fill_seconds(times, indices, end):
    by_second={}
    for i,t in enumerate(times):
        if 0 <= t < end:
            by_second.setdefault(int(t),[]).append(i)
    chosen=set(indices)
    for second in coverage(end,[times[i] for i in chosen])["missing"]:
        if second in by_second:
            chosen.add(min(by_second[second],key=lambda i:abs(times[i]-second-.5)))
    return sorted(chosen)


def choose_times(times, samples, cuts, log):
    """Match actual frame timestamps; densify one changing interval within a shot."""
    def nearest(t):
        r=bisect_left(times,t)
        if r==len(times) or (r and t-times[r-1]<=times[r]-t):
            return r-1
        return r
    selected={nearest(t) for t in samples}
    delta=[float(v) for v in re.findall(r"lavfi\.signalstats\.YDIF=([\d.]+)",log)]
    if len(delta)!=len(times):
        return sorted(selected),[]
    # Rank sustained changes within each shot, ignoring the cut frame itself.
    total=[0.]
    for v in delta:
        total.append(total[-1]+min(22.,v))
    best=None
    for a,b in zip(cuts,cuts[1:]):
        lo=bisect_left(times,a+.035)
        hi=bisect_left(times,b-.025)
        for i in range(lo,hi-3):
            j=bisect_right(times,times[i]+.85,i,hi)-1
            if j-i<3 or times[j]-times[i]<.24:
                continue
            score=(total[j+1]-total[i+1])/(j-i)*min(.75,times[j]-times[i])
            if score>.32 and (not best or score>best[0]):
                best=score,i,j
    if not best:
        return sorted(selected),[]
    _,i,j=best
    dense=sorted({nearest(times[i]+(times[j]-times[i])*k/5) for k in range(6)})
    return sorted(selected.union(dense)),[round(times[n],3) for n in dense]

def energy(pcm,cuts):
    """RMS in 40 ms windows. A rise is neither a musical beat nor a semantic label."""
    samples=array("h")
    samples.frombytes(pcm)
    if sys.byteorder=="big":
        samples.byteswap()
    if not samples:
        return dict(status="未取得音频样本")
    window=320
    levels=[]
    for i in range(0,len(samples),window):
        chunk=samples[i:i+window]
        power=sum(v*v for v in chunk)/len(chunk)
        levels.append(10*math.log10(max(.01,power)/32768**2))
    if max(levels)<-60:
        return dict(status="音轨接近静音")
    changes=[]
    for i in range(1,len(levels)):
        before=sum(levels[max(0,i-3):i])/min(i,3)
        jump=levels[i]-max(-65,before)
        if levels[i]>-48 and jump>=6 and levels[i]-levels[i-1]>=3:
            changes.append((jump+.3*levels[i],round(i*.04,2)))
    points=[]
    for _,t in sorted(changes,reverse=True):
        if all(abs(t-old)>.22 for old in points):
            points.append(t)
        if len(points)>=10:
            break
    points.sort()
    matches=[]
    for t in points:
        c=min(cuts,key=lambda x:abs(x-t),default=None)
        if c is not None and abs(t-c)<=.18:
            matches.append(dict(cut=c,rise=t,offset_ms=round((t-c)*1000)))
    return dict(status="已测声音强弱",rise_s=points,near_cuts=matches,window_ms=40)

def audio(path,end,cuts,log):
    if not re.search(r"Stream #0:\d+[^\r\n]*Audio:",log):
        return dict(status="无音轨")
    cmd=[imageio_ffmpeg.get_ffmpeg_exe(),"-nostdin","-v","error","-protocol_whitelist","file",
         "-format_whitelist","mov,matroska,webm","-threads","2","-i",str(path),
         "-t",str(end),"-map","0:a:0","-vn","-sn","-dn","-ac","1",
         "-af","aresample=8000:async=1:first_pts=0","-f","s16le","pipe:1"]
    try:
        result=subprocess.run(cmd,stdin=subprocess.DEVNULL,capture_output=True,timeout=8,
            check=True,creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))
        return energy(result.stdout,cuts)
    except (ValueError,OSError,subprocess.SubprocessError):
        return dict(status="音轨分析失败")

"use client";

import { useEffect, useState, useRef, useCallback } from "react";
import { useRouter } from "next/navigation";
import Link from "next/link";
import { PRODUCT_NAME, PRODUCT_TAGLINE } from "@/lib/brand";
import {
  ArrowUp,
  ArrowUpRight,
  ChevronDown,
  MessagesSquare,
  FolderClosed,
  ListVideo,
  ScanSearch,
  Film,
  Music,
  History,
  ImagePlus,
  LoaderCircle,
  Plus,
  Square,
  SquarePen,
  ThumbsDown,
  ThumbsUp,
  X,
  Play,
  FileText,
  Expand,
} from "lucide-react";
import s from "./tvc-thread.module.css";
import { StudioMark, ThemeSwitch } from "./tvc-theme";
import { Inspiration, LightField } from "./tvc-welcome";
import { Activity, type Progress } from "./tvc-activity";
import { Decisions } from "./tvc-decisions";
import { Conversation, type Exchange } from "./tvc-conversation";
import { ReferencePool, type ReferenceOption } from "./tvc-reference-pool";
import {
  VideoDraft,
  Prompt,
  type VideoBatch,
  type DraftChange,
} from "./tvc-video-draft";
import type { Options } from "./tvc-video-editor";

const editions = [{ id: "54t", version: "5.4T", title: "导演创作" }] as const;
type Edition = (typeof editions)[number]["id"];
type Card = ReferenceOption & {
  kind?: "创意方向" | "制作方式" | "画面方向" | "参考图片" | "主参考视频";
};
type Draft = {
  id: number;
  base?: number;
  summary: string;
  shots: { slot: string; file: string }[];
  movie?: string;
  still?: boolean;
  dynamic?: boolean;
  audio?: boolean;
  gap?: string;
  duration?: number;
  feedback?: string;
  selection: string[];
  application?: string;
  warnings: string[];
  docs: string[];
};
type MaterialGap = {
  turn: number;
  reason: string;
  kind?: "person" | "product";
};
type Project = {
  conversation?: Exchange[];
  historyUnavailable?: boolean;
  progress?: Progress;
  recovery?: {
    turn: number;
    reason:
      "unknown" | "failed" | "unavailable" | "offline" | "rejected" | "poll";
    token?: string;
    http?: number;
  };
  autoImages?: number | "unlimited";
  session?: string;
  canStop?: boolean;
  stopping?: boolean;
  interruption?: {
    previous: string;
    unknown: number;
    cancelled: number;
    saved: string[];
  };
  id: string;
  stamp: string;
  title: string;
  status: string;
  example?: boolean;
  current: number;
  approved?: number;
  versions: Draft[];
  answer?: string;
  materialGap?: MaterialGap | null;
  personNotice?: MaterialGap | null;
  brief: string;
  busy?: boolean;
  stage?: string;
  feedback?: string;
  observation?: string;
  diagnosis?: { observation: string };
  options: Card[];
  question?: string;
  turn: number;
  error?: string;
  docs?: string[];
  pending: { asset_id: string; reason: string; prompt: string }[];
  videoIssue?: string;
  videoUnavailable?: boolean;
  pendingVideo?: VideoBatch;
  deferredVideos?: { id: string; label: string; reason: string }[];
};
type Trace = {
  searches?: {
    query: string;
    cards: { key: string; url: string; selected: boolean }[];
  }[];
  id: string;
  cards: {
    key: string;
    shot: string;
    adapt: string;
    url: string;
    turn: number;
  }[];
  renders: {
    turn: number;
    id: string;
    file: string;
    references: string[];
    reference_use: string;
    prompt: string;
    revised?: string;
    labels?: string[];
    model?: string;
    known?: boolean;
    actual?: string;
    size?: string;
    ratio?: string;
    format?: string;
    quality?: string;
    recorded?: boolean;
    shot?: string;
  }[];
};
type Job = {
  action: string;
  videoToken?: string;
  retryToken?: string;
  text?: string;
  pick?: number;
  picks?: number[];
  count?: number;
  images?: string[];
};
type Entry = { id: string; title: string };
type Picture = { src: string; caption: string };

function service(API: string) {

  function file(id: string, path: string, ref = false) {
    return (
      API +
      "file?id=" +
      encodeURIComponent(id) +
      (ref ? "&ref=" : "&file=") +
      encodeURIComponent(path)
    );
  }

  async function call<T>(path: string, data?: object): Promise<T> {
    const res = await fetch(API + path, {
      cache: "no-store",
      ...(data
        ? {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify(data),
          }
        : {}),
    });
    const result = await res.json();
    if (!res.ok) throw Error(result.error || "请求没有完成，请检查本地服务。");
    return result as T;
  }

  function videoInput(id: string, batch: string, clip: number, index: number) {
    return (
      API +
      "video-input?" +
      new URLSearchParams({
        id,
        batch,
        clip: String(clip),
        input: String(index),
      })
    );
  }
  return { file, call, videoInput };
}
const services = { "54t": service("http://127.0.0.1:2040/tvc/") };

function errorText(e: unknown) {
  return e instanceof Error && !e.message.includes("fetch")
    ? e.message
    : "没有连上本地工作台，请检查服务。";
}

function textOnly(text: string) {
  return text
    .replace(/\[([^\]]+)\]\([^)]+\)/g, "$1")
    .replaceAll("**", "")
    .replace(/^#+\s/gm, "")
    .trim();
}

// Browsers can report M4A as video/mp4 and WAV as audio/x-wav.
function audioType(f: File) {
  const ext = f.name.split(".").pop()?.toLowerCase();
  return ext === "m4a"
    ? "audio/mp4"
    : ext === "wav"
      ? "audio/wav"
      : ext === "mp3"
        ? "audio/mpeg"
        : "";
}

function upload(f: File): Promise<string> {
  return new Promise((resolve, reject) => {
    const r = new FileReader();
    r.onload = () => resolve(String(r.result));
    r.onerror = () => reject(Error("素材读取失败"));
    const mime = audioType(f);
    r.readAsDataURL(mime ? f.slice(0, f.size, mime) : f);
  });
}

function Proof({
  edition,
  id,
  close,
  show,
  focus,
  inspect,
  traceTurn,
}: {
  id: string;
  edition: Edition;
  close: () => void;
  show: (v: Picture) => void;
  focus?: string;
  inspect: (name: string) => void;
  traceTurn?: (turn: number) => void;
}) {
  const { file, call } = services[edition];
  const [trace, setTrace] = useState<Trace>();
  const [error, setError] = useState("");
  useEffect(() => {
    let current = true;
    call<Trace>("proof?id=" + encodeURIComponent(id))
      .then((r) => {
        if (!current) return;
        // This archived run contains the preceding cut and the later C revision.
        setTrace(
          id === "nike56"
            ? {
                ...r,
                cards: r.cards.filter((c) => c.turn >= 23),
                renders: r.renders.filter((c) => c.turn >= 23),
              }
            : r,
        );
      })
      .catch((e) => {
        if (current) setError(errorText(e));
      });
    return () => {
      current = false;
    };
  }, [id, call]);
  const image = trace?.renders.find((x) => x.file === focus);
  const submitted = image?.prompt || "";
  const extra = submitted.lastIndexOf(
    "\n仅将下列条件用于本帧对应的动作阶段，不把说明写在画面上。\n",
  );
  const labels = image?.references
    .map((_, i) => "参考图 " + (i + 1))
    .join("\n");
  return (
    <div
      className={s.scrim}
      onClick={close}
    >
      <section
        className={s.proof}
        role="dialog"
        aria-modal="true"
        aria-label="镜头参考记录"
        onClick={(e) => e.stopPropagation()}
      >
        <header>
          <div>
            <small>
              {id === "nike56"
                ? "V5.6 · 方向 C"
                : id === "nike55"
                  ? "V5.5 · 初稿"
                  : "当前项目"}
            </small>
            <h2>{focus ? "图片生成详情" : "画面是怎么定的？"}</h2>
          </div>
          <button
            aria-label="关闭记录"
            onClick={close}
          >
            <X size={20} />
          </button>
        </header>
        {error && <p>{error}</p>}
        {!trace && !error ? <p>正在读取制作记录…</p> : null}
        {trace && focus && !image && (
          <p>当前文件尚未登记生成参数，请稍后再试。</p>
        )}
        {image && (
          <>
            <button
              type="button"
              className={s.detailImage}
              onClick={() =>
                show({ src: file(id, image.file), caption: image.file })
              }
            >
              <img
                src={file(id, image.file)}
                alt={image.file}
              />
            </button>
            <strong>
              {image.id} · {image.file}{" "}
              {image.turn ? "· 第 " + image.turn + " 轮" : ""}
            </strong>
            {image.shot && <p>{image.shot}</p>}
            {traceTurn && image.turn && (
              <button
                className={s.textAction}
                onClick={() => traceTurn(image.turn)}
              >
                <History size={15} /> 沿决策链追溯这张图
              </button>
            )}
            <div className={s.videoSpecs}>
              {image.model && <b>{image.model}</b>}
              {image.actual && <b>{image.actual} px</b>}
              {image.size && image.size.replace("x", "×") !== image.actual && (
                <b>请求尺寸 {image.size}</b>
              )}
              {image.ratio && <b>{image.ratio}</b>}
              {image.quality && (
                <b>
                  质量 {image.quality}
                  {!image.recorded && "（历史默认）"}
                </b>
              )}
              {image.format && <b>{image.format.toUpperCase()}</b>}
            </div>
            <h3>
              生图时实际附带的图片 ·{" "}
              {image.known === false
                ? "未记录"
                : image.references.length + " 张"}
            </h3>
            {image.reference_use && <p>{image.reference_use}</p>}
            {image.known !== false && !image.references.length && (
              <p>仅文字输入，未附图。</p>
            )}
            <div className={s.refGrid}>
              {image.references.map((f, i) => {
                const label =
                  "附件 " + (i + 1) + " · " + (image.labels?.[i] || f);
                return (
                  <div key={i}>
                    <button
                      type="button"
                      onClick={() => show({ src: file(id, f), caption: label })}
                    >
                      <img
                        src={file(id, f)}
                        alt={label}
                      />
                    </button>
                    <strong>{label}</strong>
                    <small>{f}</small>
                    {trace?.renders.some((r) => r.file === f) && (
                      <button
                        type="button"
                        className={s.textAction}
                        onClick={() => inspect(f)}
                      >
                        查看上游图片详情
                      </button>
                    )}
                  </div>
                );
              })}
            </div>
            {image.prompt && (
              <>
                <p>
                  共 {Array.from(submitted).length} 个字符
                  {extra > 0 && (
                    <>
                      {" · "}模型原文{" "}
                      {Array.from(submitted.slice(0, extra)).length}
                      {" · "}程序补充{" "}
                      {Array.from(submitted.slice(extra)).length}
                      （分镜与参考要求）
                    </>
                  )}
                </p>
                <Prompt
                  title="Agent 提交的提示词"
                  text={image.prompt}
                />
              </>
            )}
            {image.revised && image.revised !== image.prompt && (
              <details className={s.details}>
                <summary>
                  {labels && image.revised === submitted + labels
                    ? "查看平台回传文本（仅多了参考图编号）"
                    : "查看平台回传文本"}
                  <ChevronDown size={15} />
                </summary>
                <Prompt
                  title="平台回传版本"
                  text={image.revised}
                />
              </details>
            )}
          </>
        )}
        {trace && !focus && (
          <>
            {id === "nike56" && (
              <div className={s.work}>
                <strong>先看了踩水和倒影，再定分镜</strong>
                <p>
                  选 C 后，第 29 轮又搜了跑鞋踩水和路灯倒影，第 30 轮选图，第 31
                  轮定分镜。开场把脚踝高度的机位、浅水和被踩碎的暖色倒影写进了出图指令。
                </p>
                <p>
                  这 {trace.renders.length}{" "}
                  次出图的附件全部来自项目内的画面。下方每行左边是出图结果，右边是当时传入的图片。
                </p>
              </div>
            )}
            {id === "nike55" && (
              <div className={s.work}>
                <strong>第 4 轮找图，第 6 轮选参考</strong>
                <p>
                  Agent
                  借鉴了岸线的走向、灯下的跑姿和鞋面明暗。第一张河岸图靠文字生成，后续沿用项目里的图。搜索到的照片没有直接传给生图模型。
                </p>
              </div>
            )}
            {!!trace.searches?.length && (
              <>
                <h3>改稿时实际查过的图片</h3>
                <p>
                  点开可以看图。你喜欢的图会交给 Agent
                  研究，是否作为出图附件可以在下方逐次核对。
                </p>
                {trace.searches.map((row, i) => (
                  <details
                    key={i}
                    className={s.details}
                  >
                    <summary>
                      {row.query} · {row.cards.length} 张{" "}
                      <ChevronDown size={15} />
                    </summary>
                    <div className={s.refs}>
                      {row.cards.map((c, j) => {
                        const src = file(id, c.key, true);
                        return (
                          <article key={j}>
                            <button
                              onClick={() => show({ src, caption: row.query })}
                            >
                              <img
                                loading="lazy"
                                src={src}
                                alt={row.query}
                              />
                            </button>
                            {c.selected && <small>你喜欢的图 </small>}
                            {c.url?.startsWith("https://") && (
                              <a
                                href={c.url}
                                target="_blank"
                                rel="noreferrer"
                              >
                                查看来源 <ArrowUpRight size={13} />
                              </a>
                            )}
                          </article>
                        );
                      })}
                    </div>
                  </details>
                ))}
              </>
            )}
            <h3>选入参考板的图片</h3>
            <p>
              这里能看出 Agent
              想借鉴什么。只有下面出图记录里的附件才实际传给了生图模型。
            </p>
            {!trace.cards.length && <p>当前没有已登记的参考板。</p>}
            <div className={s.refs}>
              {trace.cards.map((c, i) => {
                const src = file(id, c.key, true);
                return (
                  <article key={i}>
                    <button onClick={() => show({ src, caption: c.shot })}>
                      <img
                        alt={c.shot}
                        src={src}
                      />
                    </button>
                    <small>
                      第 {c.turn} 轮 · {c.shot}
                    </small>
                    <p>{c.adapt}</p>
                    {c.url && (
                      <a
                        href={c.url}
                        target="_blank"
                        rel="noreferrer"
                      >
                        查看来源 <ArrowUpRight size={13} />
                      </a>
                    )}
                  </article>
                );
              })}
            </div>
            <h3>每次出图实际用了哪些附件</h3>
            {!trace.renders.length && <p>还没有实际出图记录。</p>}
            {trace.renders.map((r) => (
              <div
                className={s.render}
                key={r.file}
              >
                <div className={s.inputs}>
                  <button
                    onClick={() =>
                      show({ src: file(id, r.file), caption: r.file })
                    }
                  >
                    <img
                      alt={r.file}
                      src={file(id, r.file)}
                    />
                  </button>
                  <span>←</span>
                  {r.references.length ? (
                    r.references.map((f) => (
                      <button
                        key={f}
                        onClick={() => show({ src: file(id, f), caption: f })}
                      >
                        <img
                          src={file(id, f)}
                          title={f}
                          alt={f}
                        />
                      </button>
                    ))
                  ) : (
                    <span>纯文字出图</span>
                  )}
                </div>
                <strong>
                  第 {r.turn} 轮 · {r.id}
                </strong>
                {editions.some((e) => e.id === edition) && (
                  <button
                    type="button"
                    className={s.textAction}
                    onClick={() => inspect(r.file)}
                  >
                    图片生成详情
                  </button>
                )}
                <p>{r.reference_use}</p>
                <details>
                  <summary>实际指令与文件名</summary>
                  <p>
                    {r.file} ← {r.references.join("、") || "无附件"}
                  </p>
                  <p>{r.prompt}</p>
                </details>
              </div>
            ))}
          </>
        )}
      </section>
    </div>
  );
}

function PreviousDraft({
  fold,
  draft,
  children,
}: {
  fold: boolean;
  draft: Draft;
  children: React.ReactNode;
}) {
  if (!fold) return children;
  return (
    <details className={s.previous}>
      <summary>
        查看已有画面
        {draft.movie &&
          !!draft.duration &&
          " · " + draft.duration + " 秒" + (draft.still ? "静帧" : "") + "预览"}
        {draft.shots.length > 0 && " · " + draft.shots.length + " 张图"}
        <ChevronDown size={14} />
      </summary>
      {children}
    </details>
  );
}

function showLatest(thread: HTMLDivElement | null) {
  const lines = thread?.querySelectorAll<HTMLElement>("[data-chat]");
  if (!lines?.length || !thread) return;
  const last = lines[lines.length - 1];
  const previous = lines[lines.length - 2];
  const start =
    last.dataset.chat === "assistant" &&
    previous?.dataset.chat === "user" &&
    last.offsetTop - previous.offsetTop < thread.clientHeight / 2
      ? previous
      : last;
  start.scrollIntoView({ block: "start" });
}

export function TVCThread({ id, edition }: { id: string; edition: Edition }) {
  const { file, call, videoInput } = services[edition];
  const autonomous = false;
  const sharedReferences = false;
  const coDesign = false;
  const chatMode = true;
  const skillsMode = true;
  const referenceMode = true;
  const directorMode = true;
  const homeUrl = "/";
  const projectUrl = "/?project=";
  const router = useRouter();
  const [history, setHistory] = useState<Entry[]>([]);
  const [p, setProject] = useState<Project>();
  const [drawer, setDrawer] = useState(false);
  const [proof, setProof] = useState("");
  const [decisionTurn, setDecisionTurn] = useState<number | null>(null);
  const [zoom, setZoom] = useState<Picture>();
  const [message, setMessage] = useState("");
  const [sending, setSending] = useState(false);
  const [error, setError] = useState("");
  const [version, setVersion] = useState<number>();
  const [images, setImages] = useState<string[]>([]);
  const [audioUpload, setAudioUpload] = useState(false);
  const [no, setNo] = useState<number[]>([]);
  const [poll, setPoll] = useState(0);
  const [spoken, setSpoken] = useState("");
  const [heldToken, setHeldToken] = useState("");
  const [editingVideo, setEditingVideo] = useState(false);
  const [openVideo, setOpenVideo] = useState("");
  const focusClip = useRef<number | null>(null);
  const [auto, setAuto] = useState(false);
  const [limit, setLimit] = useState("8");
  const [stopping, setStopping] = useState(false);
  const [stopSession, setStopSession] = useState("");
  const input = useRef<HTMLTextAreaElement>(null);
  const attach = useRef<HTMLInputElement>(null);
  const thread = useRef<HTMLDivElement>(null);
  const step = useRef<HTMLDivElement>(null);
  const work = useRef<HTMLDivElement>(null);
  const approval = useRef<HTMLDivElement>(null);
  const readingHistory = useRef(false);
  const [sentAt, setSentAt] = useState(0);
  const block = useRef(false);
  const url = id ? "state?id=" + encodeURIComponent(id) : "";
  const project = id && p?.id === id ? p : undefined;
  const chat =
    chatMode && project?.conversation?.length
      ? project.conversation
      : undefined;
  const busy = sending || !!project?.busy;
  const stopped = !busy && project?.status === "stopped";
  const stoppingJob =
    !!project?.busy &&
    (!!project.stopping || (!!stopSession && project.session === stopSession));
  const draft = project?.versions.find(
    (v) => v.id === (version ?? project.current),
  );
  const payment = project?.pending?.length || 0;
  const videoBatch = project?.pendingVideo;
  const videoToken = videoBatch?.token;
  const videoOptions = useCallback(
    () =>
      call<Options>(
        "video-options?" + new URLSearchParams({ id, batch: videoToken || "" }),
      ),
    [id, videoToken, call],
  );
  const videoHeld = !!videoBatch && heldToken === videoBatch.token;
  function holdVideo(on: boolean) {
    if (!videoBatch || videoBatch.recover) return;
    setHeldToken(on ? videoBatch.token : "");
    // The draft already lives in the project. No model call or submission on hold.
    try {
      if (on) sessionStorage.setItem("video-hold-" + id, videoBatch.token);
      else sessionStorage.removeItem("video-hold-" + id);
    } catch {
      /* Storage is optional. Server-side approval is still required. */
    }
  }
  const picking =
    !!project && project.status === "choosing" && !busy && !payment;
  const choiceTopic = picking ? project.options[0]?.kind : undefined;
  const referenceChoice =
    sharedReferences &&
    (choiceTopic === "参考图片" || choiceTopic === "主参考视频");
  const discussingChoice = chat?.at(-1)?.discussingChoice;
  const review =
    !!project &&
    !!draft &&
    !busy &&
    !payment &&
    ["accepted", "review", "stalled"].includes(project.status);
  const older = !!project && !!draft && draft.id !== project.current;
  const filmTitle =
    draft?.summary?.match(/《[^》\n]{1,50}》/)?.[0] ||
    (!older && project?.progress?.board?.match(/《[^》\n]{1,50}》/)?.[0]);
  const previewTitle =
    filmTitle ||
    (project?.title !== project?.brief && project?.title) ||
    (draft?.movie ? "剪辑预览" : "分镜预览");
  const inProgress = busy || !!payment || !!videoBatch;
  const active = project?.status === "active" && !inProgress;
  // While a decision is open the server accepts answers and questions,
  // not uploads. A missing portrait is a reminder, not a second action.
  const choiceNeedsPhoto =
    (choiceTopic || (coDesign && picking)) &&
    (project?.personNotice || project?.materialGap?.kind === "person");
  const materialGap =
    referenceMode &&
    !inProgress &&
    !(coDesign ? picking : choiceTopic) &&
    project?.materialGap;
  const allowAudio =
    chatMode &&
    audioUpload &&
    !inProgress &&
    !materialGap &&
    (!id ||
      (!!project &&
        ["answered", "review", "accepted", "stopped"].includes(
          project.status,
        )));
  const revising =
    sharedReferences &&
    !inProgress &&
    !materialGap &&
    !!project &&
    ["answered", "review", "accepted", "stopped"].includes(project.status);
  const hasNewReference =
    revising && images.some((src) => src.startsWith("data:image/"));
  const fileTypes = [
    ...(!id || materialGap || revising
      ? ["image/jpeg", "image/png", "image/webp"]
      : []),
    ...(!id && directorMode ? ["video/mp4", "video/webm"] : []),
    ...(allowAudio ? [".wav", ".mp3", ".m4a"] : []),
  ];
  const personGap =
    materialGap && materialGap.kind === "person" ? materialGap : null;
  const personNotice = busy && !stoppingJob && project?.personNotice;
  const personReply =
    personGap &&
    project?.answer &&
    !project.versions.some((v) => v.summary === project.answer)
      ? textOnly(project.answer).replace(
          /^[【「]?(?:待补|等待补充)人物素材[】」]?[：:\s]*/,
          "",
        )
      : "";
  const projectDocs = (project?.docs ?? []).filter(
    (name) => !personGap || name !== "交付.md",
  );
  function documentLink(path: string) {
    return (
      <a
        key={path}
        target="_blank"
        rel="noreferrer"
        href={file(id, path)}
      >
        <FileText size={14} />
        {path.split("/").pop()}
      </a>
    );
  }
  const recentText = spoken || project?.feedback;
  const pendingText = chat && busy && chat.length === sentAt ? spoken : "";
  const reset = useCallback(() => {
    readingHistory.current = false;
    setOpenVideo("");
    setEditingVideo(false);
    focusClip.current = null;
    setAuto(false);
    setLimit("8");
    setNo([]);
    setMessage("");
    setError("");
    setImages([]);
    setVersion(undefined);
    setDrawer(false);
    setProof("");
    setDecisionTurn(null);
    setSpoken("");
  }, [setAuto, setLimit, setMessage, setImages, setProof, setDecisionTurn]);
  useEffect(() => {
    let live = true;
    const tid = setTimeout(() => {
      reset();
      const linked = window.location.hash.match(/^#decisions(?:-(\d+))?$/);
      if (id && linked) setDecisionTurn(Number(linked[1] || 0));
      if (!id) setProject(undefined);
    }, 0);
    call<Entry[]>("list")
      .then((r) => {
        if (live) setHistory(r);
      })
      .catch(() => {});
    if (chatMode) {
      call<{ audioUpload?: boolean }>("health")
        .then((r) => {
          if (live) setAudioUpload(r.audioUpload === true);
        })
        .catch(() => {
          if (live) setAudioUpload(false);
        });
    }
    return () => {
      live = false;
      clearTimeout(tid);
    };
  }, [id, reset, call, chatMode]);
  useEffect(() => {
    if (!url) return;
    let live = true;
    let timer: ReturnType<typeof setTimeout>;
    const load = async () => {
      try {
        const r = await call<Project>(url);
        if (!live) return;
        if (r.pendingVideo) {
          try {
            setHeldToken(sessionStorage.getItem("video-hold-" + id) || "");
          } catch {
            /* No browser storage. */
          }
        }
        setProject(r);
        setError("");
        if (r.busy || r.historyUnavailable)
          timer = setTimeout(load, r.busy ? 1200 : 8000);
        else
          call<Entry[]>("list")
            .then((h) => {
              if (live) setHistory(h);
            })
            .catch(() => {});
      } catch (e) {
        if (live) {
          setError(errorText(e) + " 正在重新读取进度。");
          timer = setTimeout(load, 4000);
        }
      }
    };
    void load();
    return () => {
      live = false;
      clearTimeout(timer);
    };
  }, [id, url, poll, call]);
  useEffect(() => {
    const el = thread.current;
    if (!el) return;
    if (focusClip.current != null && videoBatch?.token) {
      const card = document.getElementById("draft-clip-" + focusClip.current);
      focusClip.current = null;
      if (card) {
        card.scrollIntoView({ block: "start" });
        return;
      }
    }
    if (chat?.length) {
      if (readingHistory.current) return;
      if ((picking && !discussingChoice) || active) {
        step.current?.scrollIntoView({ block: "start" });
      } else {
        showLatest(el);
      }
      return;
    }
    if (step.current && !(referenceMode && inProgress))
      step.current.scrollIntoView({ block: "start" });
    else el.scrollTop = 0;
  }, [
    id,
    chat?.length,
    discussingChoice,
    pendingText,
    active,
    draft?.id,
    picking,
    busy,
    payment,
    videoBatch?.token,
    project?.status,
    referenceMode,
    inProgress,
  ]);
  useEffect(() => {
    if (stopped) input.current?.focus({ preventScroll: true });
  }, [stopped]);
  useEffect(() => {
    const escape = (e: KeyboardEvent) => {
      if (e.key !== "Escape") return;
      if (zoom) setZoom(undefined);
      else if (proof) setProof("");
      else if (decisionTurn !== null) setDecisionTurn(null);
      else setDrawer(false);
    };
    window.addEventListener("keydown", escape);
    return () => window.removeEventListener("keydown", escape);
  }, [zoom, proof, decisionTurn]);

  async function changeDraft(
    change: DraftChange | { action: "restore_video"; draftId: string },
  ) {
    if (block.current || busy) throw Error("当前请求正在处理，请稍后再试。");
    block.current = true;
    try {
      await call("action", {
        id,
        stamp: project?.stamp,
        videoToken: videoBatch?.token,
        ...change,
      });
      const next = await call<Project>(url);
      if (next.pendingVideo) {
        setOpenVideo(next.pendingVideo.token);
        const clip =
          change.action === "restore_video"
            ? next.pendingVideo.plans.length - 1
            : change.clip;
        focusClip.current =
          change.action === "restore_video"
            ? null
            : next.pendingVideo.plans[clip]?.deferred
              ? next.pendingVideo.plans.findIndex((p) => !p.deferred)
              : clip;
      }
      holdVideo(false);
      setProject(next);
      setError("");
    } finally {
      block.current = false;
    }
  }
  async function run(job: Job) {
    if (block.current || busy) return;
    const allowAuto =
      auto &&
      !videoBatch &&
      !["demo", "like"].includes(job.action) &&
      (!payment || job.action === "authorize");
    if (
      allowAuto &&
      limit !== "unlimited" &&
      (!/^[1-9]\d{0,2}$/.test(limit) || Number(limit) < payment)
    ) {
      setError("请设置足够本批使用的张数，或关闭自动出图。");
      return;
    }
    block.current = true;
    setSending(true);
    setError("");
    try {
      const result = await call<{ id: string }>("action", {
        id,
        stamp: project?.stamp,
        base: draft?.id,
        ...(allowAuto
          ? { autoImages: limit === "unlimited" ? limit : Number(limit) }
          : {}),
        ...job,
      });
      setNo([]);
      setMessage("");
      setImages([]);
      setVersion(undefined);
      setAuto(false);
      setDrawer(false);
      readingHistory.current = false;
      setSentAt(chat?.length ?? 0);
      const chosen = job.picks ?? (job.pick ? [job.pick] : []);
      const choiceReply =
        (choiceTopic || coDesign) && job.action === "choose" && chosen.length
          ? "我选" +
            chosen
              .map((n) => "「" + project?.options[n - 1]?.title + "」")
              .join("、")
          : (choiceTopic || coDesign) && job.action === "delegate"
            ? "你来决定"
            : coDesign && job.action === "skip"
              ? "都不喜欢，换一组。"
              : "";
      setSpoken(
        [choiceReply, job.text?.trim()].filter(Boolean).join("\n") ||
          (
            {
              dislike: "不喜欢，帮我改",
              skip: "这组都不喜欢",
              like: "喜欢这版",
              authorize: "确认生成本批图片",
              authorize_video: "确认生成本批视频",
              defer_video: "暂不生成，保留草稿并继续准备后续片段",
              recover_video: "查询已提交的视频",
            } as Record<string, string>
          )[job.action] ||
          "",
      );
      setProject((prev) =>
        prev && prev.id === result.id
          ? { ...prev, busy: true, stage: "正在处理…", error: "" }
          : prev,
      );
      if (result.id !== id) router.push(projectUrl + result.id);
      else setPoll((x) => x + 1);
    } catch (e) {
      setError(errorText(e));
    } finally {
      block.current = false;
      setSending(false);
    }
  }
  async function stopAuto() {
    if (stopping || !project?.session) return;
    setStopping(true);
    try {
      await call("action", { id, action: "manual", session: project.session });
      setPoll((x) => x + 1);
    } catch (e) {
      setError(errorText(e));
    } finally {
      setStopping(false);
    }
  }
  async function stopJob() {
    if (!project?.busy || !project.session || !project.canStop || stoppingJob)
      return;
    setStopSession(project.session);
    setError("");
    try {
      await call("action", { id, action: "stop", session: project.session });
      setAuto(false);
      setPoll((x) => x + 1);
    } catch (e) {
      setStopSession("");
      setError(errorText(e));
    }
  }
  function send() {
    const text =
      message.trim() ||
      (materialGap && images.length
        ? personGap
          ? "请核对我补充的人物照片，沿用已有方案继续制作。视频生成前先给我确认。"
          : "请核对我补充的商品图后继续"
        : hasNewReference
          ? "请根据这次补充的参考图调整方案，保留其他已确认的要求。"
          : "");
    if (!text || busy || videoBatch?.recover || editingVideo) return;
    // Discussion, a new idea, or a mix of options is never an implicit pick.
    if (coDesign && picking) return void run({ action: "message", text });
    if (
      videoBatch?.editable &&
      /^(?:暂时?不生成|先不生成|先别生成)(?:视频)?[，,。 ]*(?:继续(?:做)?(?:下一段|往下|后续))?[。！! ]*$/.test(
        text,
      )
    ) {
      return void run({ action: "defer_video", videoToken: videoBatch.token });
    }
    if (!id) return void run({ action: "new", text, images });
    if (images.length || materialGap)
      return void run({ action: "message", text, images });
    if (
      videoBatch &&
      /^(?:暂不生成|先不生成|先别生成|不生成|不要生成|只看参数|保留方案)(?:视频)?[。！! ]*$/.test(
        text,
      )
    ) {
      holdVideo(true);
      setMessage("");
      return;
    }
    if (
      review &&
      (/^(就这版|定稿|确认定稿)[！。! ]*$/.test(text) ||
        (!referenceMode && /^(喜欢|满意)[！。! ]*$/.test(text)))
    )
      return void run({ action: "like", text });
    if (
      picking &&
      !choiceTopic &&
      /^(都)?(不喜欢|不满意|不要|换一组)[！。! ]*$/.test(text)
    )
      return void run({ action: "skip" });
    void run({ action: "message", text });
  }
  async function addFiles(files: FileList | null) {
    if (!files?.length) return;
    const items = Array.from(files);
    if (
      items.length + images.length > 4 ||
      items.some((f) =>
        audioType(f) ? !allowAudio : !fileTypes.includes(f.type),
      ) ||
      items.reduce((n, f) => n + f.size, 0) + images.join("").length * 0.75 >
        12 * 1024 * 1024
    ) {
      setError(
        revising
          ? "支持 JPG、PNG、WebP" +
              (allowAudio ? "、WAV、MP3、M4A" : "") +
              "。最多 4 份，共 12 MB 以内。"
          : allowAudio
            ? (id
                ? "支持 WAV、MP3、M4A 音频。"
                : "支持图片、MP4、WebM、WAV、MP3、M4A。") +
              "最多 4 份，共 12 MB 以内。"
            : directorMode && !materialGap
              ? "最多 4 份图片或 MP4、WebM 参考，共 12 MB 以内。"
              : "最多添加四张 PNG、JPG 或 WebP，共 12 MB 以内。",
      );
      return;
    }
    try {
      const extra = await Promise.all(items.map(upload));
      setImages((prev) => [...prev, ...extra]);
      setError("");
    } catch (e) {
      setError(errorText(e));
    }
  }
  function pass(i: number) {
    if (!project) return;
    const next = no.includes(i) ? no.filter((j) => j !== i) : [...no, i];
    if (next.length === project.options.length)
      void run({ action: "skip", text: message });
    else setNo(next);
  }
  function pick(i: number) {
    const exclude = no.filter((n) => n !== i);
    const text =
      (exclude.length
        ? "不采用 " +
          exclude.map((j) => String.fromCharCode(65 + j)).join("、") +
          "。"
        : "") + message;
    void run({ action: "choose", pick: i + 1, text });
  }
  const home = !id;
  const notify =
    error ||
    project?.error ||
    (project?.historyUnavailable &&
      "完整对话暂时无法读取，正在重试。仍可查看制作记录。");
  const historyTitle = history.find((entry) => entry.id === id)?.title;
  const projectName = filmTitle
    ? filmTitle.slice(1, -1)
    : project?.title || historyTitle;
  const canReadDecisions = referenceMode && !!id && (!!project || !!notify);
  const recovery = active ? project?.recovery : undefined;
  const autoLabel =
    limit === "unlimited" ? "按需不限张数" : "最多 " + limit + " 张";
  const placeholder = home
    ? "描述你的想法，或添加参考素材…"
    : stopped
      ? "直接告诉我哪里说错了，或编辑上一条后发送…"
      : choiceTopic
        ? choiceTopic === "创意方向"
          ? "可以追问，也可以说「保留 A 的开头，换成 B 的结尾」…"
          : "可以先问两种做法的区别，或直接说你的想法…"
        : picking
          ? "也可以说「更喜欢第二张的光线」"
          : videoBatch?.recover
            ? "请先查询已提交的视频"
            : videoBatch
              ? chat
                ? "可以先提问，也可以直接说想改哪一段…"
                : "直接说想怎么改，例如「第二段换成固定机位，生成 5 秒」"
              : payment
                ? "要改动这批指令？写下意见即可撤回并修改"
                : review && draft.gap
                  ? "动态成片尚未完成，可以说「继续制作视频」"
                  : review
                    ? referenceMode
                      ? project.approved === draft.id
                        ? "这版已定稿，仍可直接提修改意见…"
                        : "直接说想怎么改，或输入「定稿」确认这版"
                      : "说说你的感受，或者直接点喜欢 / 不喜欢"
                    : "继续说说你的想法…";
  return (
    <main
      className={s.page}
      data-home={home || undefined}
    >
      <header className={s.nav}>
        <div className={s.navGroup}>
          <Link
            href={homeUrl}
            className={s.brand}
            title={`${PRODUCT_NAME}\n${PRODUCT_TAGLINE}`}
            translate="no"
          >
            <StudioMark size={31} />
            {PRODUCT_NAME}
          </Link>
          <button
            type="button"
            className={s.projects}
            title="我的项目 · 对话历史"
            aria-label="我的项目 · 对话历史"
            aria-expanded={drawer}
            onClick={() => setDrawer(true)}
          >
            <FolderClosed size={17} />
            <span>我的项目</span>
          </button>
        </div>
        {id && projectName && (
          <span
            className={s.projectName}
            title={projectName}
          >
            {projectName}
          </span>
        )}
        <div className={s.navGroup}>
          {canReadDecisions && (
            <button
              className={s.decisions}
              onClick={() => setDecisionTurn(0)}
              aria-label="项目决策链"
            >
              <History size={16} /> <span>决策链</span>
            </button>
          )}
          <ThemeSwitch />
          <Link
            href={homeUrl}
            className={s.newProject}
            title="新建项目"
            aria-label="新建项目"
            onClick={reset}
          >
            <Plus size={17} />
            <span>新建项目</span>
          </Link>
        </div>
      </header>
      {drawer && (
        <div
          className={s.scrim}
          onClick={() => setDrawer(false)}
        >
          <aside
            className={s.side}
            onClick={(e) => e.stopPropagation()}
          >
            <header>
              <h2>项目对话</h2>
              <button
                aria-label="关闭对话历史"
                className={s.iconButton}
                onClick={() => setDrawer(false)}
              >
                <X size={19} />
              </button>
            </header>
            <Link
              href={homeUrl}
              onClick={reset}
            >
              <Plus size={18} />
              新建项目
            </Link>
            <small>最近的项目</small>
            {history.map((x) => (
              <Link
                key={x.id}
                href={projectUrl + x.id}
                aria-current={x.id === id ? "page" : undefined}
                title={x.title}
                onClick={reset}
              >
                <Film size={16} />
                <span>
                  {x.id === id && projectName ? projectName : x.title}
                </span>
              </Link>
            ))}
            {!history.length && <p>提交需求或反馈后会保存在这里。</p>}
          </aside>
        </div>
      )}
      {chat && (
        <nav
          className={s.chatNav}
          aria-label="项目内导航"
        >
          <button
            type="button"
            onClick={() => {
              readingHistory.current = true;
              if (thread.current) thread.current.scrollTop = 0;
            }}
          >
            <MessagesSquare size={15} />
            对话开头
          </button>
          <button
            type="button"
            onClick={() => {
              readingHistory.current = false;
              showLatest(thread.current);
            }}
          >
            最新消息 <ChevronDown size={14} />
          </button>
          <button
            type="button"
            onClick={() => {
              readingHistory.current = true;
              const destination = picking ? step.current : approval.current;
              (destination ?? work.current)?.scrollIntoView({
                block: "start",
              });
            }}
          >
            <ListVideo size={16} />
            {busy
              ? "查看进度"
              : videoBatch
                ? "视频草稿 · " + videoBatch.plans.length
                : payment
                  ? "待确认图片 · " + payment
                  : picking
                    ? "待选方案"
                    : materialGap
                      ? "补充素材"
                      : "制作与素材"}
          </button>
        </nav>
      )}
      <div
        className={s.thread}
        ref={thread}
        onWheel={() => {
          readingHistory.current = true;
        }}
        onTouchMove={() => {
          readingHistory.current = true;
        }}
        onPointerDown={(e) => {
          if (e.target === e.currentTarget) readingHistory.current = true;
        }}
      >
        {home ? (
          <section className={s.home}>
            <h1>
              {autonomous
                ? "今天想拍点什么？"
                : referenceMode
                  ? "想为哪个品牌拍一条片？"
                  : "这次想拍什么？"}
            </h1>
            <p>
              {autonomous
                ? "我来找参考、设计分镜，你来定创作方向。"
                : sharedReferences
                  ? "我会先找参考。你可以选喜欢的广告片和图片，也可以直接说想法。我会根据你的选择调整创意和分镜。"
                  : coDesign
                    ? "我会先找参考，拿出几种具体拍法。你选喜欢的，也可以直接说新想法，我再接着调整分镜。"
                    : referenceMode
                      ? "从一句想法开始。我会找参考、设计分镜，等你确认视频费用后生成动态镜头，剪成一支短片。"
                      : directorMode
                        ? "先看作品，找出适合这支片的拍法。分镜、参考和预览会陆续出现在对话里。"
                        : "给我一个想法，我会准备分镜和剪辑预览。你只需要告诉我喜不喜欢。"}
            </p>
            {!referenceMode && (
              <button
                className={s.example}
                onClick={() => run({ action: "demo" })}
                disabled={busy}
              >
                <img
                  src={file("nike55", "image-01.png")}
                  alt="清晨河畔的跑者"
                />
                <span>
                  <small>体验审稿 · 打开不计费</small>
                  <strong>Nike《下一盏》</strong>看一版 15
                  秒的跑步广告，试试只给一句反馈。
                </span>
                <ArrowUpRight size={19} />
              </button>
            )}
          </section>
        ) : !project ? (
          notify ? (
            <section className={s.content}>
              {historyTitle && <div className={s.user}>{historyTitle}</div>}
              <div
                className={s.reopen}
                role="status"
              >
                <strong>暂时无法读取这条对话</strong>
                <p>正在重试读取。刷新不会重新提交生成任务。</p>
                <button onClick={() => setPoll((x) => x + 1)}>重新读取</button>
                {canReadDecisions && (
                  <button onClick={() => setDecisionTurn(0)}>
                    查看已记录的步骤
                  </button>
                )}
                <button onClick={() => setDrawer(true)}>打开对话历史</button>
              </div>
            </section>
          ) : (
            <div className={s.wait}>
              <LoaderCircle
                className={s.spin}
                size={18}
              />{" "}
              正在打开对话…
            </div>
          )
        ) : (
          <section className={s.content}>
            {chat && (
              <>
                <Conversation
                  messages={chat}
                  frames={project.progress?.frames}
                  preview={(name) => file(id, name)}
                  reference={(key) => file(id, key, true)}
                  show={setZoom}
                  inspect={setProof}
                  pendingText={pendingText}
                />
                <div
                  ref={work}
                  className={s.chatBreak}
                >
                  {busy
                    ? "正在处理"
                    : videoBatch
                      ? videoBatch.recover
                        ? "查询视频进度"
                        : "视频草稿 · 等待确认"
                      : payment
                        ? "图片生成 · 等待确认"
                        : picking
                          ? "选择方案"
                          : materialGap
                            ? "待补充素材"
                            : "制作与素材"}
                </div>
              </>
            )}
            {!chat && project.brief && !(picking && !draft) && (
              <div className={s.user}>
                {project.example ? "给 Nike 做一个 15 秒的 TVC" : project.brief}
              </div>
            )}
            {!chat &&
              referenceMode &&
              draft?.feedback &&
              draft.feedback !== project.brief &&
              !inProgress && <div className={s.user}>{draft.feedback}</div>}
            {personGap && (
              <div
                className={`${s.work} ${s.person}`}
                ref={step}
                role="status"
              >
                <strong>等待补充人物照片 · 动态成片未完成</strong>
                {chat ? null : personReply.length > 220 ? (
                  <>
                    <p>{textOnly(personGap.reason)}</p>
                    <details>
                      <summary>查看镜头与素材说明</summary>
                      <p className={s.text}>{personReply}</p>
                    </details>
                  </>
                ) : (
                  <p className={s.text}>
                    {personReply || textOnly(personGap.reason)}
                  </p>
                )}
                <p className={s.note}>
                  已保留制作进度。发送照片后接着做，视频生成前会单独请你确认。
                </p>
                <div className={s.personActions}>
                  <button
                    type="button"
                    className={s.like}
                    onClick={() =>
                      images.length ? send() : attach.current?.click()
                    }
                  >
                    {images.length ? (
                      <>发送并继续 · {images.length} 张</>
                    ) : (
                      <>
                        <ImagePlus size={16} />
                        选择人物照片
                      </>
                    )}
                  </button>
                  <small>最多 4 张 JPG、PNG 或 WebP，共 12 MB 以内</small>
                </div>
              </div>
            )}
            {personGap && !draft && !!project.progress?.frames?.length && (
              <div
                className={s.shots}
                aria-label="已保存的静帧"
              >
                {project.progress.frames.map((frame) => (
                  <button
                    type="button"
                    key={frame.file}
                    onClick={() => setProof(frame.file)}
                  >
                    <img
                      src={file(id, frame.file)}
                      alt={frame.slot}
                    />
                    <small>{frame.slot} · 生成详情</small>
                  </button>
                ))}
              </div>
            )}
            {personGap && !draft && projectDocs.length > 0 && (
              <div className={s.details}>{projectDocs.map(documentLink)}</div>
            )}
            {draft && (
              <PreviousDraft
                fold={referenceMode && (inProgress || picking || active)}
                draft={draft}
              >
                <div className={s.by}>
                  <StudioMark />
                  {PRODUCT_NAME}
                  {(!referenceMode || project.example) && (
                    <span>{project.example ? "示例项目" : project.title}</span>
                  )}
                  {project.versions.length > 1 && (
                    <select
                      aria-label="查看版本"
                      disabled={busy || picking || !!payment || !!videoBatch}
                      value={draft.id}
                      onChange={(e) => setVersion(Number(e.target.value))}
                    >
                      {project.versions.map((v) => (
                        <option
                          key={v.id}
                          value={v.id}
                        >
                          V{v.id}
                          {v.id === project.approved ? " · 已定稿" : ""}
                        </option>
                      ))}
                    </select>
                  )}
                </div>
                {!referenceMode && draft.feedback && (
                  <p className={s.note}>
                    上次反馈 {draft.feedback} {draft.selection.join("、")}
                  </p>
                )}
                <h1>
                  {project.example
                    ? "下一盏"
                    : referenceMode
                      ? previewTitle
                      : project.title}{" "}
                  <span>V{draft.id}</span>
                </h1>
                {referenceMode && !project.example && (
                  <p className={s.delivery}>
                    {draft.movie
                      ? draft.still
                        ? "我把画面剪成了 " +
                          (draft.duration ? draft.duration + " 秒的" : "") +
                          "无声静帧预览，方便你看分镜和节奏。"
                        : "已剪好" +
                          (draft.duration ? " " + draft.duration + " 秒" : "") +
                          "视频。"
                      : draft.shots.length
                        ? "我准备了 " +
                          draft.shots.length +
                          " 张画面，尚未合成视频。"
                        : "已整理制作方案。"}
                    {draft.gap &&
                      (!personGap || older) &&
                      (draft.movie ? "动态成片还没完成。" : "") + draft.gap}
                    {review &&
                      !older &&
                      project.approved !== draft.id &&
                      !draft.gap &&
                      "你可以直接说想改哪里。"}
                  </p>
                )}
                {draft.movie ? (
                  <video
                    key={draft.movie}
                    controls
                    playsInline
                    preload="metadata"
                    poster={
                      draft.shots.length &&
                      !draft.dynamic &&
                      !(referenceMode && draft.gap)
                        ? file(
                            id,
                            (project.example && draft.id === 1
                              ? draft.shots[2]
                              : draft.shots[0]
                            )?.file ?? draft.shots[0]?.file,
                          )
                        : undefined
                    }
                    src={file(id, draft.movie)}
                    className={s.video}
                  />
                ) : (
                  draft.shots.length > 0 && (
                    <button
                      className={s.large}
                      onClick={() =>
                        setZoom({
                          src: file(id, draft.shots[0].file),
                          caption: draft.shots[0].slot,
                        })
                      }
                    >
                      <img
                        src={file(id, draft.shots[0].file)}
                        alt="第一张分镜"
                      />
                    </button>
                  )
                )}
                <div className={s.meta}>
                  <span>
                    {draft.duration ? draft.duration + " 秒 · " : ""}
                    {draft.dynamic
                      ? draft.audio
                        ? "动态成片 · 有音轨"
                        : "动态成片 · 无声"
                      : draft.still
                        ? "无声静帧预览"
                        : draft.movie
                          ? "剪辑预览"
                          : "候选画面"}
                  </span>
                  <button
                    onClick={() =>
                      setProof(
                        project.example && draft.id === 1 ? "nike55" : id,
                      )
                    }
                  >
                    <ScanSearch size={15} />
                    镜头参考
                  </button>
                  {project.example && (
                    <button onClick={() => setProof("nike56")}>
                      上一轮方向 C
                    </button>
                  )}
                </div>
                {draft.gap && !referenceMode && (
                  <p className={s.note}>动态成片未完成 · {draft.gap}</p>
                )}
                {review && referenceMode && project.approved === draft.id && (
                  <p className={s.note}>这版已定稿</p>
                )}
                {review && !referenceMode && (
                  <div className={s.prompt}>
                    <strong>
                      {project.approved === draft.id
                        ? "这版已定稿"
                        : "这版你喜欢吗？"}
                    </strong>
                    {project.approved !== draft.id && (
                      <button
                        className={s.like}
                        onClick={() => run({ action: "like" })}
                      >
                        <ThumbsUp size={16} />
                        喜欢，就这版
                      </button>
                    )}
                    <button
                      className={s.btn}
                      onClick={() =>
                        run({
                          action: "dislike",
                          text: message.trim() || "感觉一般",
                        })
                      }
                    >
                      <ThumbsDown size={16} />
                      {project.approved === draft.id
                        ? "再改一版"
                        : "不喜欢，帮我改"}
                    </button>
                  </div>
                )}
                {review && project.status === "stalled" && !older && (
                  <p className={s.notice}>
                    {textOnly(project.answer || "未完成新稿，保留原稿。")}
                  </p>
                )}
                <details className={s.details}>
                  <summary>
                    查看 {draft.shots.length} 张分镜和制作说明{" "}
                    <ChevronDown size={16} />
                  </summary>
                  <div className={s.shots}>
                    {draft.shots.map((x) => (
                      <div key={x.slot}>
                        <button
                          onClick={() =>
                            setZoom({ src: file(id, x.file), caption: x.slot })
                          }
                        >
                          <img
                            src={file(id, x.file)}
                            alt={x.slot}
                          />
                          <small>{x.slot}</small>
                        </button>
                        {referenceMode && /^image-\d+\.png$/.test(x.file) && (
                          <button
                            className={s.textAction}
                            onClick={() => setProof(x.file)}
                          >
                            生成详情
                          </button>
                        )}
                      </div>
                    ))}
                  </div>
                  {(!chat || older) &&
                    (!personGap || draft.summary !== project.answer) && (
                      <p>{textOnly(draft.summary)}</p>
                    )}
                  {draft.application && <p>参考取舍 {draft.application}</p>}
                  {draft.warnings.length > 0 && (
                    <p className={s.note}>{draft.warnings.join(" · ")}</p>
                  )}
                  {[...draft.docs, ...(older ? [] : projectDocs)].map(
                    documentLink,
                  )}
                </details>
              </PreviousDraft>
            )}
            {picking && choiceTopic && !coDesign && (
              <>
                {!chat && !draft && (
                  <div className={s.user}>
                    {project.feedback || project.brief}
                  </div>
                )}
                <div
                  className={s.by}
                  ref={step}
                >
                  <StudioMark /> {PRODUCT_NAME} <span>{choiceTopic}</span>
                </div>
                <h2 id="choice-question">{project.question}</h2>
                {choiceNeedsPhoto && (
                  <p className={s.note}>先选方向，人物照片可以稍后补。</p>
                )}
                <div
                  className={s.choiceGrid}
                  role="group"
                  aria-labelledby="choice-question"
                >
                  {project.options.map((x, i) => {
                    const label = String.fromCharCode(65 + i);
                    return (
                      <button
                        type="button"
                        key={label}
                        aria-label={"选 " + label + " · " + x.title}
                        aria-describedby={"choice-detail-" + label}
                        onClick={() =>
                          run({
                            action: "choose",
                            pick: i + 1,
                            text: message.trim(),
                          })
                        }
                      >
                        <strong>
                          <b>{label}</b>
                          {x.title}
                        </strong>
                        <span id={"choice-detail-" + label}>{x.change}</span>
                        <em>
                          选 {label}
                          {message.trim() && "，附上我的补充"}
                          <ArrowUpRight size={14} />
                        </em>
                      </button>
                    );
                  })}
                </div>
                <div className={s.choiceActions}>
                  <button
                    type="button"
                    className={s.btn}
                    onClick={() =>
                      run({ action: "delegate", text: message.trim() })
                    }
                  >
                    你来决定
                  </button>
                  <span>
                    {message.trim()
                      ? "点选方案会一并发送补充。只想提问或混搭，直接发送即可。"
                      : "可以先在下方提问，选项会保留。选方案不会提交视频。"}
                  </span>
                </div>
              </>
            )}
            {picking && (!choiceTopic || coDesign) && (
              <>
                {!chat && (
                  <div className={s.user}>
                    {project.feedback || project.brief}
                  </div>
                )}
                <div
                  className={s.by}
                  ref={step}
                >
                  <StudioMark />
                  {PRODUCT_NAME}
                  {coDesign && <span>{choiceTopic || "画面方案"}</span>}
                </div>
                {project.diagnosis?.observation && (
                  <p className={s.reason}>{project.diagnosis.observation}</p>
                )}
                <h2 id="choice-question">
                  {project.question ||
                    (choiceTopic
                      ? "你更喜欢哪种方案？"
                      : "哪种画面更接近你想要的感觉？")}
                </h2>
                {referenceChoice ? (
                  <p className={s.choiceHint}>
                    {choiceTopic === "参考图片"
                      ? "可以多选。我会根据你喜欢的图调整原方案。"
                      : "点画面可放大，打开原片可看完整节奏。选一支作为主参考。"}
                    也可以直接
                    <button
                      type="button"
                      onClick={() => input.current?.focus()}
                    >
                      写自己的想法
                    </button>
                    。
                  </p>
                ) : coDesign ? (
                  <p className={s.choiceHint}>
                    选一项，我会接着调整。想混搭、追问或换个方向，可以直接
                    <button
                      type="button"
                      onClick={() => input.current?.focus()}
                    >
                      写自己的想法
                    </button>
                    。
                  </p>
                ) : (
                  <p className={s.note}>
                    {referenceMode
                      ? "可以选图，也可以在下方直接说你的想法。"
                      : "喜欢一张就会接着改。都不喜欢，我会换一组。"}
                  </p>
                )}
                {choiceNeedsPhoto && (
                  <p className={s.note}>先选方向，人物照片可以稍后补。</p>
                )}
                {referenceChoice ? (
                  <ReferencePool
                    key={id + ":" + project.stamp}
                    options={project.options}
                    video={choiceTopic === "主参考视频"}
                    hasNote={!!message.trim()}
                    reference={(key) => file(id, key, true)}
                    show={setZoom}
                    choose={(picks) =>
                      run({
                        action: "choose",
                        ...(choiceTopic === "主参考视频"
                          ? { pick: picks[0] }
                          : { picks }),
                        text: message.trim(),
                      })
                    }
                  />
                ) : (
                  <div
                    className={
                      coDesign ? s.options + " " + s.proposals : s.options
                    }
                    role="group"
                    aria-labelledby="choice-question"
                  >
                    {project.options.map((x, i) => (
                      <article
                        key={x.key || i}
                        className={no.includes(i) ? s.dim : ""}
                      >
                        {x.key && (
                          <button
                            className={s.picture}
                            aria-label={"放大查看 " + x.title}
                            onClick={() =>
                              setZoom({
                                src: file(id, x.key, true),
                                caption: x.title,
                              })
                            }
                          >
                            <img
                              src={file(id, x.key, true)}
                              alt={x.title}
                            />
                            <Expand size={16} />
                          </button>
                        )}
                        <strong>
                          <b>{String.fromCharCode(65 + i)}</b> {x.title}
                        </strong>
                        <p id={"choice-detail-" + i}>{x.change}</p>
                        {x.url?.startsWith("https://") && (
                          <a
                            href={x.url}
                            target="_blank"
                            rel="noreferrer"
                          >
                            {x.site || "查看来源"} <ArrowUpRight size={12} />
                          </a>
                        )}
                        <footer>
                          {coDesign ? (
                            <button
                              className={s.btn}
                              aria-label={
                                "选 " +
                                String.fromCharCode(65 + i) +
                                " · " +
                                x.title
                              }
                              aria-describedby={"choice-detail-" + i}
                              onClick={() =>
                                run({
                                  action: "choose",
                                  pick: i + 1,
                                  text: message.trim(),
                                })
                              }
                            >
                              选 {String.fromCharCode(65 + i)}
                              {message.trim() && "，附上我的补充"}
                              <ArrowUpRight size={15} />
                            </button>
                          ) : (
                            <>
                              <button
                                className={s.like}
                                onClick={() => pick(i)}
                              >
                                <ThumbsUp size={15} />
                                喜欢
                              </button>
                              <button
                                className={s.btn}
                                aria-pressed={no.includes(i)}
                                onClick={() => pass(i)}
                              >
                                <ThumbsDown size={15} />
                                {no.includes(i) ? "撤销" : "不喜欢"}
                              </button>
                            </>
                          )}
                        </footer>
                      </article>
                    ))}
                  </div>
                )}
                <div className={coDesign ? s.alternatives : s.meta}>
                  <button
                    onClick={() => run({ action: "skip", text: message })}
                  >
                    都不喜欢，换一组
                  </button>
                  <button
                    onClick={() => run({ action: "delegate", text: message })}
                  >
                    你来决定
                  </button>
                  {coDesign && message.trim() && (
                    <span>点选会一并发送补充。只发文字请用下方发送键。</span>
                  )}
                </div>
              </>
            )}
            <div ref={busy || payment || videoBatch ? step : undefined}>
              {!chat &&
                (busy || payment > 0) &&
                recentText &&
                (!referenceMode || recentText !== project.brief) && (
                  <div className={s.user}>{recentText}</div>
                )}
              {personNotice && (
                <div
                  className={`${s.work} ${s.person}`}
                  role="status"
                >
                  <strong>制作动态镜头前需要人物照片</strong>
                  <p className={s.note}>
                    可以先准备好清晰的本人照片。我会继续其他步骤，需要补充时会显示上传入口。
                  </p>
                </div>
              )}
              <Activity
                data={project.progress}
                hidePlan={older || !skillsMode}
                inspect={referenceMode ? setProof : undefined}
                traceTurn={referenceMode ? setDecisionTurn : undefined}
                running={busy}
                waiting={(!!payment || !!videoBatch) && !busy}
                waitLabel={
                  videoBatch
                    ? videoBatch.recover
                      ? "已保留视频任务"
                      : videoHeld
                        ? "视频方案已保留 · 未提交"
                        : "等待你确认视频生成"
                    : undefined
                }
                observation={
                  project.observation || project.diagnosis?.observation
                }
                stage={project.stage}
                media={(f, ref) => file(id, f, ref)}
                show={setZoom}
              >
                {!busy && videoBatch && (
                  <div
                    ref={approval}
                    className={videoBatch.recover ? s.pay : undefined}
                  >
                    {videoBatch.recover ? (
                      <>
                        <strong>
                          {videoBatch.interrupted
                            ? "已停止本地等待"
                            : "视频任务已有提交记录"}
                        </strong>
                        <p>
                          平台可能仍在生成并计费。继续会查询已有任务，取回视频后接着制作，未提交的片段会跳过。
                        </p>
                        <button
                          className={s.like}
                          onClick={() =>
                            run({
                              action: "recover_video",
                              videoToken: videoBatch.token,
                            })
                          }
                        >
                          继续查询原视频
                        </button>
                      </>
                    ) : (
                      <VideoDraft
                        key={videoBatch.token}
                        batch={videoBatch}
                        compact={
                          referenceMode &&
                          videoBatch.editable &&
                          openVideo !== videoBatch.token
                        }
                        expand={() => setOpenVideo(videoBatch.token)}
                        collapse={
                          referenceMode ? () => setOpenVideo("") : undefined
                        }
                        held={videoHeld}
                        hasFeedback={Boolean(message.trim())}
                        hold={holdVideo}
                        checkReferences={chatMode}
                        options={videoOptions}
                        preview={(f) => file(id, f)}
                        details={setProof}
                        onEditing={setEditingVideo}
                        change={changeDraft}
                        defer={() =>
                          run({
                            action: "defer_video",
                            videoToken: videoBatch.token,
                          })
                        }
                        media={(i, j) => videoInput(id, videoBatch.token, i, j)}
                        show={setZoom}
                        approve={() =>
                          run({
                            action: "authorize_video",
                            videoToken: videoBatch.token,
                          })
                        }
                      />
                    )}
                  </div>
                )}
                {!busy && payment > 0 && (
                  <div
                    className={s.pay}
                    ref={approval}
                  >
                    <strong>需要生成 {payment} 张图</strong>
                    <p>
                      {auto
                        ? "确认后本次连续付费出图，" +
                          autoLabel +
                          "，含本批和返工。"
                        : "只授权这批图片。也可以在下方开启自动出图。"}
                    </p>
                    {project.pending.map((x, i) => (
                      <details key={i}>
                        <summary>
                          {x.asset_id || "图片 " + (i + 1)} ·{" "}
                          {x.reason || "查看出图说明"}
                        </summary>
                        <p>{x.prompt}</p>
                      </details>
                    ))}
                    <button
                      className={s.like}
                      onClick={() =>
                        run({ action: "authorize", count: payment })
                      }
                    >
                      {auto
                        ? "确认自动付费出图 · " + autoLabel
                        : "确认付费生成 " + payment + " 张"}
                    </button>
                  </div>
                )}
              </Activity>
              {!busy &&
                !payment &&
                !videoBatch?.recover &&
                !!project.deferredVideos?.length && (
                  <section className={s.videoDraft}>
                    <header>
                      <strong>暂缓的视频草稿</strong>
                      <small>恢复只打开参数，不提交生成</small>
                    </header>
                    {project.deferredVideos.map((d) => (
                      <article key={d.id}>
                        <div className={s.clipTitle}>
                          <strong>{d.label}</strong>
                          <button
                            className={s.btn}
                            disabled={editingVideo || picking}
                            onClick={() =>
                              changeDraft({
                                action: "restore_video",
                                draftId: d.id,
                              }).catch((e) => setError(errorText(e)))
                            }
                          >
                            恢复并查看草稿
                          </button>
                        </div>
                        {referenceMode ? (
                          <details>
                            <summary>查看这段的用途</summary>
                            <p>{d.reason}</p>
                          </details>
                        ) : (
                          <p>{d.reason}</p>
                        )}
                      </article>
                    ))}
                  </section>
                )}
            </div>
            {!chat && referenceMode && review && !older && project.feedback && (
              <div ref={step}>
                {project.feedback !== draft.feedback &&
                  project.feedback !== project.brief && (
                    <div className={s.user}>{project.feedback}</div>
                  )}
                <p className={s.text}>{textOnly(project.answer || "")}</p>
              </div>
            )}
            {project.videoUnavailable && (
              <p className={s.note}>
                本项目未取得可用的视频模型，仅能制作预览。
              </p>
            )}
            {!busy && project.videoIssue && (
              <p className={s.note}>{project.videoIssue}</p>
            )}
            {materialGap && !personGap && (
              <div
                className={s.work}
                ref={step}
                role="status"
              >
                <strong>等待补充商品信息</strong>
                {!chat && (
                  <p className={s.text}>
                    {textOnly(project.answer || materialGap.reason)}
                  </p>
                )}
                <div className={s.inputs}>
                  <button
                    className={s.btn}
                    onClick={() => setDecisionTurn(materialGap.turn)}
                  >
                    查看检索记录
                  </button>
                  {!images.length && !message.trim() && (
                    <button
                      className={s.btn}
                      onClick={() => {
                        setMessage("允许用示意款");
                        input.current?.focus();
                      }}
                    >
                      填入「允许用示意款」
                    </button>
                  )}
                </div>
              </div>
            )}
            {!chat &&
              !materialGap &&
              (!draft || (chatMode && project.status === "answered")) &&
              !busy &&
              !stopped &&
              project.answer && (
                <p
                  className={s.text}
                  ref={chatMode ? step : undefined}
                >
                  {textOnly(project.answer)}
                </p>
              )}
            {recovery ? (
              <div
                className={s.work}
                ref={step}
                role="status"
              >
                <strong>
                  {recovery.reason === "poll"
                    ? `第 ${recovery.turn} 轮等待返回`
                    : `第 ${recovery.turn} 轮对话中断`}
                </strong>
                <p>
                  {recovery.reason === "poll"
                    ? "已保存任务编号，可以继续查询原请求，不会重复提交。"
                    : recovery.reason === "failed"
                      ? "服务端未完成这轮对话。重新提交可能产生新费用。"
                      : recovery.reason === "offline"
                        ? "多次重连仍未能发送，请检查网络后继续。"
                        : recovery.reason === "rejected"
                          ? `接口拒绝了请求（HTTP ${recovery.http}），请先核对接口配置和额度。`
                          : recovery.reason === "unavailable"
                            ? "原任务已无法查询。重新提交可能重复计费。"
                            : "没有收到任务编号，无法确认上次是否已计费。重新提交可能重复计费。"}
                  {project.turn > 0 && ` 已保留前 ${project.turn} 轮的进度。`}
                </p>
                <button
                  className={s.like}
                  onClick={() =>
                    run(
                      recovery.token
                        ? { action: "retry_turn", retryToken: recovery.token }
                        : { action: "resume" },
                    )
                  }
                >
                  {recovery.reason === "poll"
                    ? "继续查询原任务"
                    : `重新提交第 ${recovery.turn} 轮并继续`}
                </button>
              </div>
            ) : (
              active && (
                <div>
                  {project.progress?.paused && (
                    <p className={s.note}>
                      本次连续执行已达 40 轮，进度已保存。
                    </p>
                  )}
                  <button
                    className={s.btn}
                    onClick={() => run({ action: "resume" })}
                  >
                    继续未完成的任务
                  </button>
                </div>
              )
            )}
          </section>
        )}
      </div>
      <div className={s.dock}>
        {home && <LightField />}
        {notify && (
          <p
            className={s.notice}
            role="alert"
          >
            {notify}{" "}
            {id && <button onClick={() => setPoll((x) => x + 1)}>刷新</button>}
          </p>
        )}
        {stopped && (
          <div
            className={s.stopped}
            role="status"
          >
            <div>
              <strong>已停止</strong>
              <span>已完成的内容会保留，发送新要求后继续。</span>
              <small>
                {project.interruption?.unknown
                  ? "部分请求未确认取消，请核对平台记录。"
                  : "已提交的请求仍可能计费。"}
              </small>
            </div>
            {!message && project.interruption?.previous && (
              <button
                type="button"
                className={s.btn}
                onClick={() => {
                  setMessage(project.interruption?.previous ?? "");
                  input.current?.focus();
                }}
              >
                <SquarePen size={14} />
                编辑上一条
              </button>
            )}
          </div>
        )}
        {busy && !stoppingJob && project?.autoImages && (
          <div className={s.autoBar}>
            <strong>
              自动出图中 ·{" "}
              {project.autoImages === "unlimited"
                ? "按需不限"
                : "本次最多 " + project.autoImages + " 张"}
            </strong>
            <button
              className={s.btn}
              disabled={stopping}
              onClick={stopAuto}
            >
              下一批改为询问
            </button>
          </div>
        )}
        {!busy && auto && !videoBatch && (
          <div className={s.autoBar}>
            <strong>本次自动付费出图</strong>
            <select
              value={limit === "unlimited" ? limit : "bounded"}
              aria-label="自动出图方式"
              onChange={(e) =>
                setLimit(
                  e.target.value === "bounded"
                    ? String(Math.max(8, payment))
                    : "unlimited",
                )
              }
            >
              <option value="bounded">最多</option>
              <option value="unlimited">按需不限</option>
            </select>
            {limit !== "unlimited" && (
              <label>
                <input
                  aria-label="最多自动生成张数"
                  type="number"
                  min="1"
                  max="999"
                  value={limit}
                  onChange={(e) => setLimit(e.target.value)}
                />{" "}
                张
              </label>
            )}
            <small>
              {home && "发送即授权本次付费出图。"}
              含返工，按调用计费。审稿或暂停后恢复询问。
            </small>
          </div>
        )}
        <div className={s.composer}>
          {images.length > 0 && (
            <div className={s.attach}>
              {images.map((src, i) => (
                <button
                  key={i}
                  onClick={() => setImages(images.filter((_, j) => i !== j))}
                >
                  {src.startsWith("data:audio") ? (
                    <>
                      <Music size={16} />
                      后期音频 {i + 1}
                    </>
                  ) : src.startsWith("data:video") ? (
                    <>
                      <Film size={16} />
                      视频参考
                    </>
                  ) : (
                    <img
                      src={src}
                      alt="项目素材"
                    />
                  )}
                  <X size={13} />
                </button>
              ))}
            </div>
          )}
          <textarea
            ref={input}
            rows={home ? 3 : 2}
            maxLength={6000}
            disabled={
              busy ||
              editingVideo ||
              !!active ||
              !!videoBatch?.recover ||
              (!!id && !project)
            }
            placeholder={
              editingVideo
                ? "请先保存或取消片段修改"
                : referenceChoice
                  ? "直接发文字可以提问或改方向。选好后点确认，会一起发送你的补充…"
                  : revising && !stopped
                    ? "直接说想怎么改，或补一张新参考图。我会在这版上接着调整…"
                    : coDesign && picking
                      ? "直接写新想法、混搭或提问。也可以先写补充，再点选方案…"
                      : recovery
                        ? "请先在上方恢复本轮对话"
                        : personGap
                          ? "补充人物照片，或直接说想怎么改…"
                          : materialGap
                            ? "发送商品图、链接或款号，接着做这支片…"
                            : placeholder
            }
            aria-label="需求或反馈"
            value={message}
            onChange={(e) => setMessage(e.target.value)}
            onKeyDown={(e) => {
              if (
                e.key === "Enter" &&
                !e.shiftKey &&
                !e.nativeEvent.isComposing
              ) {
                e.preventDefault();
                send();
              }
            }}
          />
          <div className={s.composerTools}>
            {home || materialGap || allowAudio || revising ? (
              <>
                <input
                  type="file"
                  hidden
                  multiple
                  ref={attach}
                  accept={fileTypes.join(",")}
                  onChange={(e) => {
                    void addFiles(e.target.files);
                    e.target.value = "";
                  }}
                />
                <button
                  className={s.upload}
                  onClick={() => attach.current?.click()}
                  title={
                    home
                      ? allowAudio
                        ? "添加图片、视频或音频，音频仅用于本地剪辑"
                        : directorMode
                          ? "添加图片或视频"
                          : "添加参考图"
                      : allowAudio
                        ? "WAV、MP3、M4A 仅用于本地剪辑"
                        : undefined
                  }
                >
                  {home ? (
                    <Plus size={18} />
                  ) : allowAudio && !revising ? (
                    <Music size={17} />
                  ) : (
                    <ImagePlus size={17} />
                  )}
                  {home
                    ? "添加素材"
                    : revising
                      ? allowAudio
                        ? "补参考图或音频"
                        : "补参考图"
                      : allowAudio
                        ? "加后期音频"
                        : personGap
                          ? "补人物照片"
                          : materialGap
                            ? "补商品图"
                            : directorMode
                              ? "加图片或视频"
                              : "添加参考"}
                </button>
              </>
            ) : null}
            {!busy && !videoBatch && (
              <label className={s.autoToggle}>
                <input
                  type="checkbox"
                  role="switch"
                  checked={auto}
                  onChange={(e) => {
                    setAuto(e.target.checked);
                    if (
                      e.target.checked &&
                      limit !== "unlimited" &&
                      Number(limit) < payment
                    )
                      setLimit(String(payment));
                  }}
                />
                自动出图
              </label>
            )}
            {!home && (
              <small className={s.fee}>
                {stoppingJob
                  ? "正在停止并保存进度…"
                  : busy
                    ? "已提交的请求仍可能计费"
                    : auto
                      ? "本次按选定额度付费"
                      : videoBatch
                        ? "视频单独授权"
                        : "对话和检索可能计费，出图前询问"}
              </small>
            )}
            {project?.busy && project.canStop && project.session ? (
              <button
                type="button"
                aria-label="停止"
                title="停止当前任务，保留已完成的内容"
                className={s.stop}
                disabled={stoppingJob || stopping}
                onClick={stopJob}
              >
                <Square
                  size={11}
                  fill="currentColor"
                />
                {stoppingJob ? "停止中" : "停止"}
              </button>
            ) : (
              <button
                aria-label="发送"
                className={s.send}
                disabled={
                  busy ||
                  (!message.trim() &&
                    !(materialGap && images.length) &&
                    !hasNewReference) ||
                  editingVideo ||
                  !!active ||
                  !!videoBatch?.recover ||
                  (!!id && !project)
                }
                onClick={send}
              >
                <ArrowUp size={19} />
              </button>
            )}
          </div>
        </div>
      </div>
      {home && referenceMode && (
        <Inspiration
          draft={message}
          disabled={busy}
          onPick={(value) => {
            setMessage(value);
            input.current?.focus();
          }}
        />
      )}
      {home && (
        <footer className={s.terms}>
          <span>对话与附件使用付费接口，公开关键词用于检索。</span>
          {referenceMode && (
            <span>选中的公开制作参考图会随镜头发给生图模型。</span>
          )}
          {!auto && (
            <span>
              {referenceMode
                ? "出图和视频生成前会分别确认。"
                : "出图前会另行确认。"}
            </span>
          )}
          {auto && referenceMode && <span>视频生成单独确认。</span>}
        </footer>
      )}
      {canReadDecisions && decisionTurn !== null && (
        <div
          className={s.scrim}
          onClick={() => setDecisionTurn(null)}
        >
          <Decisions
            key={id + "-" + decisionTurn}
            id={id}
            brief={project?.brief || historyTitle || "项目记录"}
            focus={decisionTurn}
            change={project?.turn ?? -1}
            call={call}
            close={() => setDecisionTurn(null)}
            show={setZoom}
            media={(name, ref) => file(id, name, ref)}
            inspect={setProof}
          />
        </div>
      )}
      {proof && (
        <Proof
          edition={edition}
          id={proof.endsWith(".png") ? id : proof}
          focus={proof.endsWith(".png") ? proof : undefined}
          inspect={setProof}
          traceTurn={
            referenceMode
              ? (turn) => {
                  setProof("");
                  setDecisionTurn(turn);
                }
              : undefined
          }
          close={() => setProof("")}
          show={setZoom}
        />
      )}
      {zoom && (
        <div
          role="dialog"
          aria-modal="true"
          aria-label={zoom.caption}
          className={s.scrim}
          onClick={() => setZoom(undefined)}
        >
          <div className={s.zoom}>
            <img
              src={zoom.src}
              alt={zoom.caption}
            />
            <span>{zoom.caption}</span>
            <button aria-label="关闭大图">
              <X />
            </button>
          </div>
        </div>
      )}
    </main>
  );
}

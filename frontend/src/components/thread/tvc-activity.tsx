"use client";
import { useState } from "react";
import {
  Clock3,
  LoaderCircle,
  ChevronDown,
  ListVideo,
  CheckCircle2,
  Image as ImageIcon,
  Play,
} from "lucide-react";
import s from "./tvc-activity.module.css";
import { WorkUpdate } from "./tvc-work-update";
import {
  ProductionSummary,
  type ProductionPlan,
} from "./tvc-production-summary";

type Step = {
  round: number;
  seconds: number;
  label: string;
  purpose?: string;
  waiting?: boolean;
};
type ReferenceUse = "广告整体" | "广告片段" | "仅视觉" | "局部借鉴";

function referenceLabel(use?: ReferenceUse) {
  if (use === "局部借鉴") return "局部借鉴";
  if (use === "仅视觉") return "视觉参考";
  if (use === "广告整体") return "主参考 · 整支广告";
  if (use === "广告片段") return "主参考 · 广告片段";
  return "主参考";
}
type Stats = {
  total: number;
  models: number;
  images: number;
  videos?: number;
  gap: number;
  other: number;
};
export type Progress = {
  productionPlan?: ProductionPlan | null;
  lastResult?: { issue?: string; summary?: string };
  checkResult?: string;
  checkLimit?: string;
  checkFile?: string;
  beats?: { start?: number; end?: number; action: string; camera?: string }[];
  insight?: string;
  timing?: string;
  viewer?: string;
  meaning?: string;
  treatment?: {
    work: string;
    turn: number;
    prior: string;
    level: string;
    alternative: string;
    treatment: string;
    cue: string;
    key_shot: string;
    observation: string;
    change: string;
    limitation: string;
    risk: string;
    key: string;
    url: string;
  };
  readback?: { text: string; error?: string };
  storyCheck?: { result: string; explanation: string };
  studies?: {
    findings?: {
      id: number;
      use?: ReferenceUse;
      fit?: "主体" | "辅助";
      performance_frames?: number[];
      camera?: string;
      edit?: string;
      limitation?: string;
      source: string;
      work: string;
      keys: string[];
      frames: number[];
      times: number[];
      observe: string;
      effect: string;
      without: string;
      principle: string;
    }[];
    rejected?: string;
    retry_fit?: boolean;
    skill?: string;
    skill_origin?: "auto" | "manual";
    intent?: {
      basis: string;
      open: string;
      brand?: string;
      work?: string;
      visual?: string;
      photo?: string;
      product?: string;
      cast?: string;
    };
    image_search?: {
      role: string;
      query: string;
      returned: number;
      services: string[];
      queries: string[];
      notes: string[];
    }[];
    brand_history?: { engine?: string; fallback?: string; queries?: string[] };
    video_search?: {
      scope: string;
      engine?: string;
      original?: string;
      queries?: string[];
      fallback?: string;
      rejected?: string[];
    };
    motion_question?: string;
    rewatch?: {
      before: string;
      start_s: number;
      end_s: number;
      fps: number;
      count: number;
      returned: number;
      max_gap: number;
      first: number;
      last: number;
    };
    queries?: {
      brand?: string;
      work?: string;
      visual?: string;
      photo?: string;
      product?: string;
      cast?: string;
    };
    development?: {
      finding?: number;
      primary_use?: ReferenceUse;
      primary_keys?: string[];
      key: string;
      observation: string;
      principle: string;
      drop: string;
      scene: string;
      test: string;
      keep: string;
      choice?: string;
    };
    works?: {
      mode?: string;
      player?: string;
      partial?: boolean;
      coverage?: { total: number; covered: number; missing: number[] };
      title: string;
      url: string;
      level: string;
      seconds?: number;
      cuts?: number[];
      times?: number[];
      dense_s?: number[];
      audio?: {
        status: string;
        rise_s?: number[];
        near_cuts?: { cut: number; rise: number; offset_ms: number }[];
      };
      numbers: number[];
      note?: string;
      truncated?: boolean;
    }[];
    turn: number;
    level: string;
    keys: string[];
    question: string;
    url: string;
    note?: string;
  }[];
  step: Step | null;
  rounds: number;
  stats: Partial<Stats>;
  research: number;
  sourceTopics: string[];
  direction: string;
  directionTurn: number;
  board: string;
  boardTurn: number;
  planTitle: string;
  planTurn: number;
  refs: {
    key: string;
    title: string;
    note: string;
    work?: string;
    level?: string;
    mode?: string;
    used?: string[];
    attached?: string[];
    observe?: string;
    url?: string;
    time?: number;
    author?: string;
    license?: string;
  }[];
  shots: { id: string; seconds: number; action: string }[];
  frames: {
    file: string;
    slot: string;
    note?: string;
    turn: number;
    verdict?: string;
  }[];
  clips: {
    file: string;
    seconds: number;
    still: boolean;
    turn: number;
    audio?: boolean;
  }[];
  footage?: {
    file: string;
    seconds: number;
    audio: boolean;
    model: string;
    reason: string;
    turn: number;
  }[];
  review: string;
  reviewTurn: number;
  checked: number;
  paused: boolean;
  revision?: number;
  found: number;
  change: string;
};
type Props = {
  hidePlan?: boolean;
  traceTurn?: (turn: number) => void;
  inspect?: (name: string) => void;
  children?: React.ReactNode;
  data?: Progress;
  running: boolean;
  waiting: boolean;
  waitLabel?: string;
  stage?: string;
  observation?: string;
  media: (f: string, ref?: boolean) => string;
  show: (x: { src: string; caption: string }) => void;
};

function duration(n = 0) {
  return Math.floor(n / 60) + "分" + String(n % 60).padStart(2, "0") + "秒";
}
function Timing({ stats }: { stats: Partial<Stats> }) {
  if (!stats.total) return null;
  const items = [
    ["对话模型", stats.models],
    ["生图请求", stats.images],
    ...(stats.videos != null ? [["视频请求", stats.videos] as const] : []),
    ["出图前间隔", stats.gap],
    ["其他", stats.other],
  ] as const;
  return (
    <details className={s.timing}>
      <summary>
        <Clock3 size={14} />
        项目耗时 {duration(stats.total)}
        <ChevronDown size={13} />
      </summary>
      <div>
        {items.map(([label, n]) => (
          <span key={label}>
            {label}
            <b>{duration(n)}</b>
          </span>
        ))}
      </div>
      <small>
        按本地请求时间计算，包含暂停和改稿。出图前间隔含等待确认及提交准备，其他含检索、软件处理和两次操作之间的空档。
      </small>
    </details>
  );
}

const verdicts: Record<string, string> = {
  accept: "已核对",
  limited: "待确认",
  revise: "需调整",
  reject: "未采用",
  replaced: "已替换",
};
function Feed({
  data: p,
  running,
  waiting,
  waitLabel,
  stage,
  observation,
  children,
  media,
  show,
  inspect,
}: Props) {
  const [clip, setClip] = useState<string>();
  const since = running || waiting ? (p?.revision ?? 0) : 0;
  const last = p?.clips.filter((c) => c.turn > since).at(-1);
  const video = p?.clips.find((c) => c.file === clip) || last;
  const step = p?.step;
  const shots = p?.shots || [];
  const frames = p?.frames.filter((x) => x.turn > since) || [];
  const busy = running && !!step;
  const concept = p?.studies?.findLast((row) => row.development)?.development;
  const primaryKey = concept
    ? (p?.refs.find((x) => x.key === concept.key)?.key ??
      p?.refs.find((x) => concept.primary_keys?.includes(x.key))?.key)
    : p?.refs[0]?.key;
  return (
    <div className={s.feed}>
      {(running || waiting) && (
        <div className={s.status}>
          <div role="status">
            {running ? (
              <LoaderCircle
                className={s.spin}
                size={16}
              />
            ) : (
              <Clock3 size={16} />
            )}
            <strong>
              {waiting
                ? waitLabel || "等待你确认本批出图"
                : step?.label || stage || "正在准备项目…"}
            </strong>
            {busy && (
              <span>
                第 {step.round} 轮 · 本步 {duration(step.seconds)}
              </span>
            )}
          </div>
          {busy && step.seconds >= 90 && (
            <p>
              这一步已超过 90 秒，尚未收到新结果。正在跟踪原任务，请勿重复提交。
            </p>
          )}
          {observation && <p>{observation}</p>}
          {p?.found ? (
            <p>
              已找到 {p.found} 张候选参考图。{p.change || "正在和原稿对照。"}
            </p>
          ) : p?.change ? (
            <p>{p.change}</p>
          ) : null}
          {children}
        </div>
      )}
      {p && (
        <>
          <div className={s.counts}>
            <span>
              {shots.length ? shots.length + " 镜 · " : ""}已出{" "}
              {p.frames.length} 张
              {!!p.footage?.length &&
                " · 已生成 " + p.footage.length + " 段视频"}
              {p.clips.length ? " · 已剪 " + p.clips.length + " 版" : ""}
            </span>
            <Timing stats={p.stats} />
          </div>
          {p.insight && (
            <section className={s.selection}>
              <h3>
                参考怎样改变了方案 <small>第 {p.boardTurn} 轮</small>
              </h3>
              <strong>{p.board}</strong>
              <p>{p.insight}</p>
              <p className={s.rhythm}>{p.timing}</p>
              {inspect && (
                <p>
                  {concept?.primary_use === "局部借鉴"
                    ? "没有找到匹配主体的广告。仅借局部做法，主体调度与节奏由 Agent 自行设计。"
                    : concept?.primary_use === "仅视觉"
                      ? "本次没有选用合适的广告片，镜头节奏由 Agent 自行设计。"
                      : concept?.primary_use
                        ? "主参考展示广告中的一个代表画面，借鉴的是镜头关系与节奏。制作参考补充商品、人物和场景细节。"
                        : "主参考决定借鉴的表现手法，制作参考补充商品、人物和场景细节。"}
                  下方分别列出文字借鉴与实际生图附件。
                </p>
              )}
              {p.refs.map((x) => (
                <div
                  className={s.choice}
                  key={x.key}
                >
                  <button
                    type="button"
                    onClick={() =>
                      show({
                        src: media(x.key, true),
                        caption: x.work || x.title,
                      })
                    }
                  >
                    <img
                      alt={x.title}
                      src={media(x.key, true)}
                    />
                  </button>
                  <div>
                    <small>
                      {primaryKey === x.key
                        ? referenceLabel(concept?.primary_use)
                        : "制作参考"}{" "}
                      · {x.level}
                      {x.time != null && " · 约" + x.time + " 秒"}
                    </small>
                    <strong>{x.title}</strong>
                    <p>{x.observe}</p>
                    <p>{x.note}</p>
                    <small>
                      {x.attached
                        ? x.used?.length
                          ? [
                              x.attached.length
                                ? "实际附图 " + x.attached.join("、")
                                : "",
                              x.used.filter((id) => !x.attached?.includes(id))
                                .length
                                ? "文字转译 " +
                                  x.used
                                    .filter((id) => !x.attached?.includes(id))
                                    .join("、")
                                : "",
                            ]
                              .filter(Boolean)
                              .join(" · ")
                          : "未用于已生成图片"
                        : x.used?.length
                          ? x.used.join("、") + " · " + x.mode
                          : "计划" + x.mode}{" "}
                      {x.author}{" "}
                      {x.url?.startsWith("https://") && (
                        <a
                          href={x.url}
                          target="_blank"
                          rel="noreferrer"
                        >
                          查看原作 ↗
                        </a>
                      )}{" "}
                      {x.license?.startsWith("https://") && (
                        <a
                          href={x.license}
                          target="_blank"
                          rel="noreferrer"
                        >
                          许可 ↗
                        </a>
                      )}
                    </small>
                  </div>
                </div>
              ))}
            </section>
          )}
          {p.viewer && (
            <section className={s.viewer}>
              <h3>这支片要让观众看懂什么</h3>
              <p>{p.viewer}</p>
              {p.meaning && <small>{p.meaning}</small>}
              {p.readback && (
                <>
                  <h3>只看转折前后的画面，模型读到了什么</h3>
                  <p>{p.readback.text || p.readback.error}</p>
                  {p.storyCheck && (
                    <small>
                      {p.storyCheck.result === "revise"
                        ? "需要再改"
                        : p.storyCheck.result === "limited"
                          ? "仍有局限"
                          : "模型认为可读"}{" "}
                      · {p.storyCheck.explanation}
                    </small>
                  )}
                </>
              )}
            </section>
          )}
          {!!p.footage?.length && (
            <section className={s.cut}>
              <h3>
                <Play size={15} />
                动态素材 <small>剪辑前 · {p.footage.length} 段</small>
              </h3>
              {p.footage.map((x, i) => (
                <details key={x.file}>
                  <summary>
                    片段 {i + 1} · {x.seconds} 秒 · {x.model} ·{" "}
                    {x.audio ? "有音轨" : "无声"}
                  </summary>
                  <p>{x.reason}</p>
                  <video
                    controls
                    playsInline
                    preload="none"
                    src={media(x.file)}
                  />
                </details>
              ))}
            </section>
          )}
          {video && (
            <section className={s.cut}>
              <h3>
                <Play size={15} />
                剪辑预览{" "}
                <small>
                  {video.seconds} 秒
                  {video.still ? " · 无声静帧" : video.audio ? " · 有音轨" : ""}
                </small>
                {p.clips.length > 1 && (
                  <select
                    aria-label="切换阶段预览"
                    value={video.file}
                    onChange={(e) => setClip(e.target.value)}
                  >
                    {p.clips.map((x, i) => (
                      <option
                        key={x.file}
                        value={x.file}
                      >
                        第 {i + 1} 版{x === last ? " · 最新" : ""}
                      </option>
                    ))}
                  </select>
                )}
              </h3>
              <video
                key={video.file}
                controls
                playsInline
                preload="metadata"
                src={media(video.file)}
              />
            </section>
          )}
          {!!frames.length && (
            <section>
              <h3>
                <ImageIcon size={16} />
                {since ? "本次改稿图片" : "阶段图片"}{" "}
                <small>最新在前 · 点击放大</small>
              </h3>
              <div className={s.pics}>
                {frames.reverse().map((x) => {
                  const label =
                    x.slot + " · " + (verdicts[x.verdict || ""] || "待检查");
                  return (
                    <div key={x.file}>
                      <button
                        onClick={() =>
                          show({ src: media(x.file), caption: x.note || label })
                        }
                        title={x.note}
                      >
                        <img
                          src={media(x.file)}
                          alt={label}
                        />
                        <span>{label}</span>
                      </button>
                      {inspect && (
                        <button
                          type="button"
                          className={s.detailLink}
                          aria-label={x.slot + " 生成详情"}
                          onClick={() => inspect(x.file)}
                        >
                          生成详情
                        </button>
                      )}
                    </div>
                  );
                })}
              </div>
            </section>
          )}
          {p.review && p.reviewTurn > since && (
            <section>
              <h3>
                <CheckCircle2 size={15} />
                最近一次画面检查 <small>第 {p.reviewTurn} 轮</small>
              </h3>
              <p>{p.review}</p>
            </section>
          )}
          {p.treatment && (
            <section className={s.intent}>
              <h3>
                导演方案 <small>第 {p.treatment.turn} 轮</small>
              </h3>
              <p>{p.treatment.treatment}</p>
              <strong>{p.treatment.key_shot} · 要让人看到的线索</strong>
              <p>{p.treatment.cue}</p>
              <div className={s.influence}>
                {p.treatment.key && (
                  <button
                    onClick={() =>
                      show({
                        src: media(p.treatment!.key, true),
                        caption: p.treatment!.observation,
                      })
                    }
                  >
                    <img
                      src={media(p.treatment.key, true)}
                      alt={p.treatment.work}
                    />
                  </button>
                )}
                <div>
                  <strong>{p.treatment.work}</strong>
                  <small> · {p.treatment.level}</small>
                  <p>{p.treatment.change}</p>
                </div>
              </div>
              {p.treatment.limitation && <p>{p.treatment.limitation}</p>}
              <details>
                <summary>看最初设想和取舍</summary>
                <p>最初设想 · {p.treatment.prior}</p>
                <p>观察 · {p.treatment.observation}</p>
                <p>另一个拍法 · {p.treatment.alternative}</p>
                <p>可能的误读 · {p.treatment.risk}</p>
              </details>
            </section>
          )}
          {!!p.studies?.length && (
            <section>
              <h3>作品研究</h3>
              {p.studies.map((row, i) => (
                <div
                  className={s.study}
                  key={i}
                >
                  {row.findings ? (
                    <article className={s.transfer}>
                      <h4>
                        原作怎么拍 <small>第 {row.turn} 轮</small>
                      </h4>
                      {row.findings.map((f) => (
                        <details
                          className={s.sources}
                          key={f.id}
                        >
                          <summary>
                            发现 {f.id} · {f.principle}
                          </summary>
                          <small>
                            {f.work} · {f.source}
                            {f.use && " · " + f.use}
                            {f.fit &&
                              " · " +
                                (f.fit === "主体" ? "主体候选" : "辅助参考")}
                          </small>
                          <div>
                            {f.keys.map((key, j) => {
                              const label =
                                "图 " +
                                f.frames[j] +
                                (f.times[j] != null
                                  ? " · " + f.times[j] + " 秒"
                                  : "");
                              return (
                                <button
                                  type="button"
                                  key={f.frames[j]}
                                  onClick={() =>
                                    show({
                                      src: media(key, true),
                                      caption: f.work + " · " + label,
                                    })
                                  }
                                >
                                  <img
                                    alt={f.work + " " + label}
                                    loading="lazy"
                                    src={media(key, true)}
                                  />
                                  <small>
                                    {label}
                                    {f.performance_frames?.includes(
                                      f.frames[j],
                                    ) && " · 人物"}
                                  </small>
                                </button>
                              );
                            })}
                          </div>
                          <dl>
                            <dt>画面依据</dt>
                            <dd>{f.observe}</dd>
                            {f.camera && (
                              <>
                                <dt>摄影机与人物</dt>
                                <dd>{f.camera}</dd>
                              </>
                            )}
                            {f.edit && (
                              <>
                                <dt>剪辑与叙事</dt>
                                <dd>{f.edit}</dd>
                              </>
                            )}
                            <dt>观众感受</dt>
                            <dd>{f.effect}</dd>
                            <dt>换个拍法</dt>
                            <dd>{f.without}</dd>
                          </dl>
                          {f.limitation && <p>{f.limitation}</p>}
                        </details>
                      ))}
                      {row.rejected && <p>舍弃的参考 · {row.rejected}</p>}
                      {row.retry_fit && (
                        <p>本轮缺少匹配主体的参考，下一步换词补找广告。</p>
                      )}
                    </article>
                  ) : row.rewatch ? (
                    <article className={s.transfer}>
                      <h4>
                        片段复看 · {row.rewatch.start_s}–{row.rewatch.end_s} 秒{" "}
                        <small>第 {row.turn} 轮</small>
                      </h4>
                      <strong>{row.works?.[0]?.title}</strong>
                      <dl>
                        <dt>初步判断</dt>
                        <dd>{row.rewatch.before}</dd>
                        <dt>要核实的事</dt>
                        <dd>{row.motion_question}</dd>
                      </dl>
                      <small>
                        计划每秒 {row.rewatch.fps} 帧 · 取到{" "}
                        {row.rewatch.returned} / {row.rewatch.count} 帧
                        <br />
                        实测 {row.rewatch.first}–{row.rewatch.last} 秒 ·
                        最大间隔 {row.rewatch.max_gap} 秒
                      </small>
                    </article>
                  ) : row.development ? (
                    <article className={s.transfer}>
                      <h4>
                        从原作到新画面{" "}
                        <small>
                          第 {row.turn} 轮
                          {row.development.finding &&
                            " · 采用发现 " + row.development.finding}
                        </small>
                      </h4>
                      <div className={s.influence}>
                        <button
                          type="button"
                          onClick={() =>
                            show({
                              src: media(row.development!.key, true),
                              caption: referenceLabel(
                                row.development?.primary_use,
                              ),
                            })
                          }
                        >
                          <img
                            alt={
                              "查看" +
                              referenceLabel(row.development.primary_use)
                            }
                            src={media(row.development.key, true)}
                          />
                        </button>
                        <div>
                          <p>{row.development.observation}</p>
                          <strong>{row.development.principle}</strong>
                        </div>
                      </div>
                      <dl>
                        {row.development.choice && (
                          <>
                            <dt>选择依据</dt>
                            <dd>{row.development.choice}</dd>
                          </>
                        )}
                        <dt>舍弃</dt>
                        <dd>{row.development.drop}</dd>
                        <dt>新画面</dt>
                        <dd>{row.development.scene}</dd>
                        <dt>看成图</dt>
                        <dd>{row.development.test}</dd>
                      </dl>
                      <small>
                        {row.development.keep
                          ? "按你的要求保留「" + row.development.keep + "」"
                          : "创作手法按原理借鉴，实际用图见镜头参考"}
                      </small>
                      <h4>为新画面查找制作参考</h4>
                    </article>
                  ) : (
                    <p>{row.question}</p>
                  )}
                  {row.intent && (
                    <article className={s.transfer}>
                      <h4>这轮为什么这样找</h4>
                      <dl>
                        <dt>已有依据</dt>
                        <dd>{row.intent.basis}</dd>
                        <dt>待比较</dt>
                        <dd>{row.intent.open}</dd>
                      </dl>
                    </article>
                  )}
                  <small>
                    {row.level} {row.note}{" "}
                    {row.url?.startsWith("https://") && (
                      <a
                        href={row.url}
                        target="_blank"
                        rel="noreferrer"
                      >
                        查看出处 ↗
                      </a>
                    )}
                  </small>
                  {row.motion_question && !row.rewatch && (
                    <p>这次看片想弄清什么 · {row.motion_question}</p>
                  )}
                  {row.skill && (
                    <p>
                      第 {row.turn} 轮 · 写搜索词前已加载「专业参考检索」
                      {row.video_search && (
                        <> · 视频范围 {row.video_search.scope}</>
                      )}
                    </p>
                  )}
                  {row.queries && (
                    <details className={s.sources}>
                      <summary>查看实际搜索词</summary>
                      {row.skill && (
                        <p>
                          {row.skill_origin === "manual"
                            ? "模型主动加载"
                            : "自动加载"}
                          的 Skill · {row.skill}
                        </p>
                      )}
                      {row.queries.brand && (
                        <p>品牌往作 · {row.queries.brand}</p>
                      )}
                      {row.intent?.brand && <p>{row.intent.brand}</p>}
                      {row.brand_history?.engine && (
                        <small>品牌搜索服务 · {row.brand_history.engine}</small>
                      )}
                      {row.brand_history?.fallback && (
                        <p>启用备用搜索 · {row.brand_history.fallback}</p>
                      )}
                      {row.brand_history?.queries?.map((q) => (
                        <p key={q}>品牌服务回传 · {q}</p>
                      ))}
                      {row.video_search?.original &&
                        row.video_search.original !== row.queries.work && (
                          <p>模型原词 · {row.video_search.original}</p>
                        )}
                      {row.queries.work && (
                        <p>
                          {row.video_search ? "视频检索" : "作品"} ·{" "}
                          {row.queries.work}
                        </p>
                      )}
                      {row.video_search?.engine && (
                        <p>视频搜索服务 · {row.video_search.engine}</p>
                      )}
                      {row.intent?.work && <p>{row.intent.work}</p>}
                      {row.video_search?.fallback && (
                        <p>启用备用搜索 · {row.video_search.fallback}</p>
                      )}
                      {row.video_search?.rejected?.map((title) => (
                        <p key={title}>跳过疑似音乐视频 · {title}</p>
                      ))}
                      {row.video_search?.queries?.map((q) => (
                        <p key={q}>服务回传的搜索词 · {q}</p>
                      ))}
                      {(["visual", "photo", "product", "cast"] as const).map(
                        (lane) =>
                          row.queries?.[lane] && (
                            <div key={lane}>
                              <p>
                                {
                                  {
                                    visual: "画面",
                                    photo: "实景",
                                    product: "产品",
                                    cast: "人物",
                                  }[lane]
                                }{" "}
                                · {row.queries[lane]}
                              </p>
                              {row.intent?.[lane] && <p>{row.intent[lane]}</p>}
                            </div>
                          ),
                      )}
                      {row.image_search?.map((attempt, index) => (
                        <div key={index}>
                          <strong>
                            {attempt.role} ·{" "}
                            {attempt.services.join(" / ") || "未命中"} ·{" "}
                            {attempt.returned} 张候选
                          </strong>
                          <p>实际查询 · {attempt.query}</p>
                          {attempt.queries.map((q) => (
                            <p key={q}>图片服务回传 · {q}</p>
                          ))}
                          {!!attempt.notes.length && (
                            <p>{attempt.notes.join(" · ")}</p>
                          )}
                        </div>
                      ))}
                    </details>
                  )}
                  {row.works?.length ? (
                    <details>
                      <summary>
                        展开 {row.works.length} 个来源与看片记录
                      </summary>
                      {row.works.map((w, j) => (
                        <article
                          key={j}
                          className={s.sources}
                        >
                          <strong>{w.title}</strong>
                          <small>
                            {w.partial ? "仅取得局部画面" : w.level}{" "}
                            {w.url?.startsWith("https://") && (
                              <a
                                href={w.url}
                                target="_blank"
                                rel="noreferrer"
                              >
                                来源 ↗
                              </a>
                            )}
                          </small>
                          {w.note && <p>{w.note}</p>}
                          {w.coverage && (
                            <p>
                              逐秒覆盖 {w.coverage.covered} / {w.coverage.total}{" "}
                              秒
                              {!!w.coverage.missing.length &&
                                " · 未取到的区间从第 " +
                                  w.coverage.missing
                                    .slice(0, 12)
                                    .map((v) => v + 1)
                                    .join("、") +
                                  " 秒开始"}
                            </p>
                          )}
                          {w.mode === "player" && !row.rewatch && (
                            <p>
                              {w.player} · 全片约 {w.seconds} 秒 · 实际取到{" "}
                              {w.numbers.length} 帧
                              {w.truncated && "（抽样前 180 秒）"}
                            </p>
                          )}
                          {w.mode !== "player" && w.seconds != null && (
                            <p>
                              {w.truncated ? "抽样前 " : ""}
                              {w.seconds} 秒 ·{" "}
                              {w.cuts?.length
                                ? "候选切点（秒） " +
                                  w.cuts.slice(0, 20).join(" / ")
                                : "未检出明显硬切"}
                            </p>
                          )}
                          {!!w.dense_s?.length && (
                            <p>
                              连续动作抽样 {w.dense_s[0]}–{w.dense_s.at(-1)} 秒
                              · {w.dense_s.length} 帧
                            </p>
                          )}
                          {w.audio && (
                            <p>
                              {w.audio.status}
                              {!!w.audio.rise_s?.length &&
                                " · 明显增强（秒） " +
                                  w.audio.rise_s.join(" / ")}
                              {w.audio.near_cuts?.map((a) => (
                                <small
                                  key={a.rise}
                                  className={s.audioLine}
                                >
                                  约 {a.cut} 秒切镜，声音
                                  {a.offset_ms === 0
                                    ? "同时增强"
                                    : (a.offset_ms < 0 ? "提前" : "晚") +
                                      Math.abs(a.offset_ms) +
                                      " 毫秒增强"}
                                </small>
                              ))}
                              {w.audio.rise_s && (
                                <small className={s.audioLine}>
                                  只测强弱变化，未判断音乐节拍或台词。
                                </small>
                              )}
                            </p>
                          )}
                          <div>
                            {w.numbers.map(
                              (n, index) =>
                                row.keys[n - 1] && (
                                  <button
                                    key={n}
                                    onClick={() =>
                                      show({
                                        src: media(row.keys[n - 1], true),
                                        caption:
                                          w.title +
                                          (w.times?.[index] != null
                                            ? " · 约 " + w.times[index] + " 秒"
                                            : ""),
                                      })
                                    }
                                  >
                                    <img
                                      alt={w.title + " " + n}
                                      loading="lazy"
                                      src={media(row.keys[n - 1], true)}
                                    />
                                    {w.times?.[index] != null && (
                                      <small>{w.times[index]} 秒</small>
                                    )}
                                  </button>
                                ),
                            )}
                          </div>
                        </article>
                      ))}
                    </details>
                  ) : (
                    <div>
                      {row.keys.map((k, j) => (
                        <button
                          key={j}
                          onClick={() =>
                            show({
                              src: media(k, true),
                              caption: row.level + " · " + (j + 1),
                            })
                          }
                        >
                          <img
                            alt={row.level + " " + (j + 1)}
                            src={media(k, true)}
                          />
                        </button>
                      ))}
                    </div>
                  )}
                </div>
              ))}
            </section>
          )}
          {!!shots.length && (
            <section>
              <h3>
                <ListVideo size={16} />
                {p.planTitle || "分镜方案"} <small>第 {p.planTurn} 轮</small>
              </h3>
              <ol>
                {shots.map((x, i) => {
                  const from = shots
                    .slice(0, i)
                    .reduce((total, q) => total + q.seconds, 0);
                  const cursor = from + x.seconds;
                  return (
                    <li key={x.id}>
                      <span>
                        {+from.toFixed(2)}–{+cursor.toFixed(2)} 秒
                      </span>
                      <p>{x.action}</p>
                    </li>
                  );
                })}
              </ol>
            </section>
          )}
          {!p.insight && !!p.refs.length && (
            <section>
              <h3>
                选中的参考 <small>第 {p.boardTurn} 轮</small>
              </h3>
              <p>{p.board}</p>
              <div className={s.pics}>
                {p.refs.map((x) => (
                  <button
                    key={x.key}
                    onClick={() =>
                      show({
                        src: media(x.key, true),
                        caption: x.note || x.title,
                      })
                    }
                  >
                    <img
                      src={media(x.key, true)}
                      alt={x.title}
                    />
                    <span>{x.title}</span>
                  </button>
                ))}
              </div>
            </section>
          )}
          {p.direction && (
            <section>
              <h3>
                创意方向 <small>第 {p.directionTurn} 轮</small>
              </h3>
              <p>{p.direction}</p>
            </section>
          )}
          {!!p.research && (
            <section>
              <details>
                <summary>查看检索词 · 已记录 {p.research} 条资料</summary>
                {p.sourceTopics.slice(0, 3).map((q) => (
                  <p key={q}>{q}</p>
                ))}
              </details>
            </section>
          )}
        </>
      )}
    </div>
  );
}

export function Activity(props: Props) {
  const [expanded, setExpanded] = useState(false);
  const live = props.running || props.waiting;
  if (!props.inspect && live) return <Feed {...props} />;
  const plan = !props.hidePlan && props.data?.productionPlan;
  const summary = plan && (
    <ProductionSummary
      key={
        plan.turn + (props.waitLabel ? "-video" : live ? "-work" : "-archive")
      }
      plan={plan}
      live={live}
      media={props.media}
      show={props.show}
      inspect={props.inspect}
      traceTurn={props.traceTurn}
    />
  );
  return (
    <>
      {live ? (
        <WorkUpdate
          {...props}
          summary={summary}
        />
      ) : (
        summary
      )}
      {!!props.data?.rounds && (
        <details
          className={s.archive}
          onToggle={(event) => setExpanded(event.currentTarget.open)}
        >
          <summary>
            <Clock3 size={15} />
            {live
              ? "参考原图与制作记录"
              : props.data.insight
                ? "查看参考与制作过程"
                : "查看制作过程"}{" "}
            · {props.data.rounds} 轮 · {duration(props.data.stats.total)}{" "}
            <ChevronDown size={14} />
          </summary>
          {(!props.inspect || expanded) && (
            <Feed
              {...props}
              running={false}
              waiting={false}
            >
              {null}
            </Feed>
          )}
        </details>
      )}
    </>
  );
}

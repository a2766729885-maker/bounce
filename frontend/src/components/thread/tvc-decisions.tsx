"use client";

import { useEffect, useRef, useState } from "react";
import { ChevronDown, X } from "lucide-react";
import s from "./tvc-decisions.module.css";

type Action = {
  tool: string;
  title: string;
  summary: string;
  failed?: boolean;
  validation?: boolean;
  approval?: boolean;
  info?: boolean;
  resolved?: boolean;
  resolution?: string;
  badge?: string;
  pending?: boolean;
  held?: boolean;
  notes: string[];
  image?: string;
  links?: [number, string][];
  pictures: { name: string; label: string; ref: boolean; muted: boolean }[];
  details: [string, string][];
};
type Round = {
  turn: number;
  seconds: number | null;
  model: boolean;
  actions: Action[];
};
type Log = {
  rounds: Round[];
  models: number;
  failed: number;
  openErrors?: number;
  validations?: number;
  reviews: number;
  repeated: number | null;
  images: number;
  videos: number;
  notice: string;
};
type Props = {
  id: string;
  brief: string;
  focus: number;
  change: number;
  call: <T>(path: string) => Promise<T>;
  media: (name: string, ref: boolean) => string;
  show: (v: { src: string; caption: string }) => void;
  inspect: (name: string) => void;
  close: () => void;
};

function issue(a: Action) {
  return (
    !a.resolved &&
    (a.failed ||
      (!a.info && !a.validation && !a.approval && a.notes.length > 0))
  );
}

const filters = [
  "全部",
  "需关注",
  "图片与自检",
  "已处理",
  "校验退回",
  "报错",
] as const;
const imageTools = ["render_image", "compare_frame", "record_review"];

export function Decisions({
  id,
  brief,
  focus,
  change,
  call,
  media,
  show,
  inspect,
  close,
}: Props) {
  const [log, setLog] = useState<Log>();
  const [error, setError] = useState(false);
  const [retry, setRetry] = useState(0);
  const [filter, setFilter] = useState<(typeof filters)[number]>("全部");
  const [active, setActive] = useState(focus);
  const [jump, setJump] = useState(focus);
  const body = useRef<HTMLDivElement>(null);
  const ready = !!log;
  function goTo(turn: number) {
    setFilter("全部");
    setActive(turn);
    setJump(turn);
    if (jump === turn) {
      body.current
        ?.querySelector('[data-round="' + turn + '"]')
        ?.scrollIntoView({ block: "start" });
    }
  }
  useEffect(() => {
    let mounted = true;
    call<Log>("decisions?id=" + encodeURIComponent(id))
      .then((data) => {
        if (mounted) {
          setLog(data);
          setError(false);
        }
      })
      .catch(() => {
        if (mounted) setError(true);
      });
    return () => {
      mounted = false;
    };
  }, [id, call, retry, change]);
  useEffect(() => {
    if (!ready || !jump) return;
    const target = body.current?.querySelector<HTMLElement>(
      '[data-round="' + jump + '"]',
    );
    target?.scrollIntoView({ block: "start" });
  }, [ready, jump]);
  const rounds = log?.rounds.filter(
    (r) =>
      filter === "全部" ||
      r.actions.some((a) =>
        filter === "需关注"
          ? issue(a)
          : filter === "已处理"
            ? a.resolved
            : filter === "校验退回"
              ? a.validation
              : filter === "报错"
                ? a.failed && !a.resolved
                : imageTools.includes(a.tool),
      ),
  );
  const highlighted = log?.rounds.find((r) =>
    r.actions.some((a) => issue(a) && a.notes.length),
  );
  const warning = highlighted?.actions.find((a) => issue(a) && a.notes.length);
  const resolved =
    log?.rounds.filter((r) => r.actions.some((a) => a.resolved)).length ?? 0;
  return (
    <section
      className={s.panel}
      role="dialog"
      aria-modal="true"
      aria-label="项目决策链"
      onClick={(e) => e.stopPropagation()}
    >
      <div className={s.head}>
        <div className={s.top}>
          <h2>项目决策链</h2>
          <button
            autoFocus
            aria-label="关闭决策链"
            onClick={close}
          >
            <X size={20} />
          </button>
        </div>
        <p className={s.brief}>{brief}</p>
        {log && (
          <>
            <div className={s.stats}>
              <strong>{log.models} 轮模型调用</strong>
              <span>出图 {log.images} 张</span>
              {log.repeated != null && (
                <span title="相同参考板和分段再次出图，可能是修改或补充素材">
                  同段再出图 {log.repeated} 张
                </span>
              )}
              <span>自检 {log.reviews} 次</span>
              <span>视频生成 {log.videos} 段</span>
              {!!log.validations && (
                <span title="提交前发现的参数问题，包含后来已纠正的记录">
                  校验退回 {log.validations} 轮
                </span>
              )}
              {resolved > 0 && (
                <span className={s.resolved}>{resolved} 轮有后续处理</span>
              )}
              {(log.openErrors ?? log.failed) > 0 && (
                <span className={s.red}>
                  {log.openErrors ?? log.failed} 轮报错待处理
                </span>
              )}
            </div>
            {log.notice && <p className={s.pending}>{log.notice}</p>}
            {highlighted && warning && (
              <button
                className={s.warning}
                onClick={() => goTo(highlighted.turn)}
              >
                第 {highlighted.turn} 轮 · {warning.notes[0]} 查看依据 ↗
              </button>
            )}
            <div className={s.filters}>
              {filters
                .filter((f) => f !== "校验退回" || log.validations)
                .map((f) => (
                  <button
                    key={f}
                    aria-pressed={filter === f}
                    onClick={() => {
                      setFilter(f);
                      setActive(0);
                      setJump(0);
                      body.current?.scrollTo(0, 0);
                    }}
                  >
                    {f}
                  </button>
                ))}
            </div>
          </>
        )}
      </div>
      <div
        className={s.body}
        ref={body}
      >
        {error ? (
          <p>
            读取记录时遇到问题。
            <button onClick={() => setRetry(retry + 1)}>重新读取</button>
          </p>
        ) : !log ? (
          <p>正在读取本机记录…</p>
        ) : !rounds?.length ? (
          <p>暂无符合条件的记录。</p>
        ) : null}
        {rounds?.map((r) => (
          <div
            className={s.row}
            key={r.turn}
            data-round={r.turn}
          >
            <button
              className={s.title}
              aria-expanded={active === r.turn}
              onClick={() => {
                setActive(r.turn === active ? 0 : r.turn);
                setJump(0);
              }}
            >
              <span className={s.number}>
                {String(r.turn).padStart(2, "0")}
              </span>
              <span className={s.steps}>
                {r.actions.map((a, i) => (
                  <span
                    className={s.step}
                    key={i}
                  >
                    <span>
                      <b>{a.title}</b>{" "}
                      {a.resolved ? (
                        <em className={s.resolved}>{a.badge || "已处理"}</em>
                      ) : a.approval ? (
                        r.actions.findIndex((item) => item.approval) === i && (
                          <em className={s.amber}>
                            {r.actions.filter((item) => item.approval).length >
                            1
                              ? "本批待一次授权"
                              : a.badge || "待授权"}
                          </em>
                        )
                      ) : a.validation ? (
                        <em className={s.amber}>{a.badge || "校验退回"}</em>
                      ) : issue(a) ? (
                        <em className={a.failed ? s.red : s.amber}>
                          {a.badge || (a.failed ? "报错" : "需关注")}
                        </em>
                      ) : a.held ? (
                        <em>已暂缓</em>
                      ) : a.pending ? (
                        <em>{a.badge || "暂无回执"}</em>
                      ) : a.badge ? (
                        <em className={s.summaryLabel}>{a.badge}</em>
                      ) : null}
                    </span>
                    <span className={s.summary}>
                      {a.resolution || a.summary}
                    </span>
                  </span>
                ))}
              </span>
              <span
                className={s.time}
                title="只计模型响应，不含工具执行和等待确认"
              >
                {r.seconds != null
                  ? Math.round(r.seconds) + " 秒"
                  : r.model
                    ? ""
                    : "本地"}
              </span>
              <ChevronDown size={15} />
            </button>
            {active === r.turn &&
              r.actions.map((a, i) => (
                <div
                  key={i}
                  className={s.content}
                >
                  {r.actions.length > 1 && <b>{a.title}</b>}
                  {a.resolved && (
                    <p className={s.summary}>当时的记录 · {a.summary}</p>
                  )}
                  {!a.resolved &&
                    a.notes.map((n, j) => (
                      <p
                        className={a.info ? s.summary : s.note}
                        key={j}
                      >
                        {n}
                      </p>
                    ))}
                  {!!a.links?.length && (
                    <div className={s.links}>
                      {a.links.map(([turn, label], j) => (
                        <button
                          key={j}
                          onClick={() => goTo(turn)}
                        >
                          第 {turn} 轮 · {label}
                        </button>
                      ))}
                    </div>
                  )}
                  {a.pictures.length > 0 && (
                    <div className={s.pictures}>
                      {a.pictures.map((p, j) => {
                        const src = media(p.name, p.ref);
                        return (
                          <button
                            key={j}
                            onClick={() => show({ src, caption: p.label })}
                          >
                            <img
                              src={src}
                              alt={p.label}
                            />
                            <span className={p.muted ? s.amber : ""}>
                              {p.label}
                            </span>
                          </button>
                        );
                      })}
                    </div>
                  )}
                  {a.image && (
                    <button
                      className={s.link}
                      onClick={() => inspect(a.image!)}
                    >
                      查看生成参数和模型返回的提示词 ↗
                    </button>
                  )}
                  <dl>
                    {a.details.map(([label, value], j) => (
                      <div key={j}>
                        <dt>{label}</dt>
                        <dd>{value}</dd>
                      </div>
                    ))}
                  </dl>
                  <small>工具记录 · {a.tool}</small>
                </div>
              ))}
          </div>
        ))}
        {log && (
          <p className={s.foot}>
            右侧时间只计模型响应，不含检索、生成和等待确认。展开任一轮查看当时的决定和实际结果。附图记录可以核对输入，无法证明生成结果一定相似。
          </p>
        )}
      </div>
    </section>
  );
}

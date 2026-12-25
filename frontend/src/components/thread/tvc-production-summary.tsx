"use client";

import { useState } from "react";
import { ArrowUpRight, ChevronDown, ClipboardList } from "lucide-react";
import s from "./tvc-production-summary.module.css";

type PlanRef = {
  key: string;
  role: string;
  work: string;
  time?: number | null;
  use: string;
  shot: string;
  turn?: number;
  ready: boolean;
  attached: string[];
};

type Origin = { turn: number; work: string; use: string; times?: number[] };
type Basis = { cards?: number[]; origin?: Origin | null; note?: string };

type Beat = {
  clips?: number[];
  start?: number;
  end?: number;
  action: string;
  camera?: string;
  edit?: string;
  transfer?: string;
  finding?: number | null;
  origin?: Origin | null;
  join?: string;
  cameraOrigin?: Origin | null;
  editOrigin?: Origin | null;
  unsupported?: string[];
  frame?: {
    file: string;
    label: string;
    review?: { turn: number; verdict: string; action: string } | null;
  };
};

export type ProductionPlan = {
  turn: number;
  concept: boolean;
  legacy: boolean;
  direction: string;
  overview: {
    subject: string;
    cast: string;
    setting: string;
    lighting: string;
    sound: string;
    open: string;
  };
  basis?: Record<string, Basis>;
  insight: string;
  timing: string;
  test: string;
  refs: PlanRef[];
  beats: Beat[];
};

type Props = {
  plan: ProductionPlan;
  live: boolean;
  media: (name: string, ref?: boolean) => string;
  show: (picture: { src: string; caption: string }) => void;
  inspect?: (name: string) => void;
  traceTurn?: (turn: number) => void;
};

export function ProductionSummary({
  plan,
  live,
  media,
  show,
  inspect,
  traceTurn,
}: Props) {
  const [section, select] = useState(0);
  const [open, setOpen] = useState(live);
  const { refs, beats, overview } = plan;
  const seconds = beats.at(-1)?.end;
  const combined =
    plan.legacy && !!overview.sound && plan.timing.includes(overview.sound);
  const rows = [
    ["subject", "主推对象", overview.subject],
    ["cast", "人物与造型", overview.cast],
    ["setting", "场景与走位", overview.setting],
    ["lighting", "光线与色彩", overview.lighting],
    ["sound", "声音", overview.sound],
    ["timing", combined ? "声音与节奏" : "剪辑节奏", plan.timing],
    [
      "open",
      "待确认",
      [plan.concept && "示意款，尚未核实正式商品。", overview.open]
        .filter(Boolean)
        .join(" "),
    ],
  ].filter(([key]) => key !== "sound" || !combined);
  function source(turn?: number) {
    if (!traceTurn || !turn) return null;
    return (
      <button
        type="button"
        className={s.link}
        onClick={() => traceTurn(turn)}
        aria-label={"查看第 " + turn + " 轮记录"}
      >
        第 {turn} 轮 <ArrowUpRight size={13} />
      </button>
    );
  }
  function origin(item: Origin) {
    return (
      <span className={s.origin}>
        {item.work || item.use || "参考作品"}
        {item.times?.length ? (
          <small title={"取样秒数 " + item.times.join("、")}>
            {" "}
            · 取样 {item.times[0]}
            {item.times.length > 1 && "–" + item.times.at(-1)} 秒 ·{" "}
            {item.times.length} 帧
          </small>
        ) : null}
        {source(item.turn)}
      </span>
    );
  }
  function basisOf(key: string) {
    const item = plan.basis?.[key];
    if (item?.cards?.length) {
      const sources = item.cards.map((number) => {
        const ref = refs[number - 1];
        if (!ref) return null;
        const src = media(ref.key, true);
        return (
          <div
            className={s.basisItem}
            key={number}
          >
            <div className={s.basisRef}>
              <button
                type="button"
                onClick={() => show({ src, caption: ref.use || ref.work })}
                title={ref.work}
                aria-label={"查看" + ref.role + "参考 " + number}
              >
                <img
                  src={src}
                  alt=""
                />
                参考图 {number}
              </button>
              {source(ref.turn)}
            </div>
            {ref.use && (
              <details>
                <summary>借鉴了什么</summary>
                <div>{ref.use}</div>
              </details>
            )}
          </div>
        );
      });
      return (
        <>
          {item.origin && origin(item.origin)}
          {sources}
        </>
      );
    }
    if (item?.origin) return origin(item.origin);
    if (item?.note) {
      return (
        <span
          className={
            item.note.startsWith("未") || item.note.startsWith("引用")
              ? s.missing
              : s.empty
          }
        >
          {item.note}
        </span>
      );
    }
    return (
      <span className={s.empty}>
        {key === "sound" ? "未记录音频来源" : "未单独记录"}
      </span>
    );
  }
  return (
    <section
      className={s.plan}
      aria-label="制作方案"
    >
      <button
        type="button"
        className={s.heading}
        aria-expanded={open}
        onClick={() => setOpen(!open)}
      >
        <ClipboardList size={18} />
        <strong>制作方案</strong>
        <span>
          {seconds != null && seconds + " 秒 · "}
          {beats.length ? beats.length + " 段" : "未分段"}
        </span>
        <ChevronDown size={16} />
      </button>
      {open && (
        <>
          <div className={s.direction}>{plan.direction}</div>
          <div
            className={s.nav}
            role="group"
            aria-label="切换制作方案内容"
          >
            {["整体设计", "分镜表", "参考依据"].map((name, i) => (
              <button
                key={name}
                type="button"
                onClick={() => select(i)}
                aria-pressed={section === i}
              >
                {name}
              </button>
            ))}
            {source(plan.turn)}
          </div>
          {section === 0 && (
            <div className={s.overview}>
              <table>
                <thead>
                  <tr>
                    <th>设计项</th>
                    <th>方案</th>
                    <th>设计依据</th>
                  </tr>
                </thead>
                <tbody>
                  {rows.map(
                    ([key, label, value]) =>
                      (value || key !== "open") && (
                        <tr
                          key={key}
                          className={key === "open" ? s.note : undefined}
                        >
                          <th scope="row">{label}</th>
                          <td colSpan={key === "open" ? 2 : 1}>
                            {value || (
                              <span className={s.empty}>未单独说明</span>
                            )}
                          </td>
                          {key !== "open" && (
                            <td className={s.basis}>{basisOf(key)}</td>
                          )}
                        </tr>
                      ),
                  )}
                </tbody>
              </table>
            </div>
          )}
          {section === 1 && (
            <div className={s.sheet}>
              {plan.timing && <p className={s.rhythm}>{plan.timing}</p>}
              {beats.length ? (
                beats.map((beat, i) => {
                  const frame = beat.frame;
                  const review = frame?.review;
                  return (
                    <article
                      key={i}
                      className={s.shot}
                    >
                      <div className={s.cue}>
                        <b>
                          {beat.start != null && beat.end != null
                            ? beat.start + "–" + beat.end + " 秒"
                            : "第 " + (i + 1) + " 段"}
                        </b>
                        {!!beat.clips?.length && (
                          <span className={s.segment}>
                            视频草稿 {beat.clips.join("、")}
                          </span>
                        )}
                        {frame && (
                          <button
                            type="button"
                            className={s.still}
                            onClick={() =>
                              inspect
                                ? inspect(frame.file)
                                : show({
                                    src: media(frame.file),
                                    caption: frame.label,
                                  })
                            }
                          >
                            <img
                              alt=""
                              src={media(frame.file)}
                            />
                            最近出图 · {frame.label}
                          </button>
                        )}
                      </div>
                      <div>
                        <p>{beat.action}</p>
                        {beat.camera && (
                          <p>
                            <span>摄影</span>
                            {beat.camera}
                          </p>
                        )}
                        {beat.edit && (
                          <p>
                            <span>剪辑</span>
                            {beat.edit}
                          </p>
                        )}
                        {review?.action && (
                          <div className={s.revision}>
                            <b>
                              {review.verdict === "revise"
                                ? "需修改"
                                : review.verdict === "limited"
                                  ? "试稿限制"
                                  : "出图后复核"}
                            </b>
                            {source(review.turn)}
                            <p>{review.action}</p>
                          </div>
                        )}
                        {(beat.transfer ||
                          beat.finding != null ||
                          beat.join) && (
                          <div className={s.why}>
                            <b>设计依据</b>
                            <div>
                              画面 ·{" "}
                              {beat.origin
                                ? origin(beat.origin)
                                : beat.finding === 0
                                  ? "自主设计"
                                  : "未记录"}
                            </div>
                            {beat.join ? (
                              <>
                                <div>
                                  摄影 ·{" "}
                                  {beat.cameraOrigin
                                    ? origin(beat.cameraOrigin)
                                    : beat.unsupported?.includes("摄影")
                                      ? "参考未能验证"
                                      : "自主设计"}
                                </div>
                                <div>
                                  {beat.join} ·{" "}
                                  {beat.editOrigin
                                    ? origin(beat.editOrigin)
                                    : beat.unsupported?.includes(beat.join)
                                      ? "参考未能验证"
                                      : "自主设计"}
                                </div>
                              </>
                            ) : (
                              <div className={s.empty}>
                                摄影和剪辑依据未分开记录
                              </div>
                            )}
                            {beat.transfer && (
                              <details>
                                <summary>为什么这样拍</summary>
                                <p>{beat.transfer}</p>
                              </details>
                            )}
                          </div>
                        )}
                      </div>
                    </article>
                  );
                })
              ) : (
                <p className={s.empty}>尚无逐段分镜记录。</p>
              )}
            </div>
          )}
          {section === 2 && (
            <div className={s.sheet}>
              {plan.insight && <p className={s.rhythm}>{plan.insight}</p>}
              {refs.map((ref) => (
                <article
                  key={ref.key}
                  className={s.reference}
                >
                  <button
                    type="button"
                    onClick={() =>
                      show({
                        src: media(ref.key, true),
                        caption: ref.work || ref.shot,
                      })
                    }
                  >
                    <img
                      src={media(ref.key, true)}
                      alt={"放大" + (ref.role || "制作") + "参考"}
                    />
                  </button>
                  <div>
                    <b>
                      {ref.role === "原理"
                        ? "创作手法"
                        : (ref.role || "制作") + "参考"}
                    </b>
                    {ref.time != null && " · " + ref.time + " 秒"}{" "}
                    {source(ref.turn)}
                    <p>{ref.work}</p>
                    <p>{ref.use}</p>
                    <p className={s.record}>
                      {ref.attached.length
                        ? "实际附图 · " + ref.attached.join("、")
                        : ref.ready
                          ? "可作附件，尚无附图记录"
                          : "仅借鉴，未附图"}
                    </p>
                  </div>
                </article>
              ))}
              {!refs.length && <p className={s.empty}>未选用独立参考图。</p>}
              {plan.test && (
                <p className={s.check}>
                  <b>检查重点</b>
                  {plan.test}
                </p>
              )}
            </div>
          )}
          {plan.legacy && (
            <p className={s.legacy}>
              从已有分镜和参考记录摘录，未补写缺失的设计。
            </p>
          )}
        </>
      )}
    </section>
  );
}

import { ArrowUpRight, LoaderCircle } from "lucide-react";
import { PRODUCT_NAME } from "@/lib/brand";
import { StudioMark } from "./tvc-theme";
import type { Progress } from "./tvc-activity";
import s from "./tvc-work-update.module.css";

type Props = {
  summary?: React.ReactNode;
  children?: React.ReactNode;
  data?: Progress;
  running: boolean;
  waitLabel?: string;
  stage?: string;
  media: (file: string, ref?: boolean) => string;
  show: (picture: { src: string; caption: string }) => void;
  traceTurn?: (turn: number) => void;
  inspect?: (name: string) => void;
};

function brief(text?: string, limit = 74) {
  const line = text?.replace(/\s+/g, " ").trim() || "";
  if (line.length <= limit) return line;
  const part = line.slice(0, limit);
  const cut = Math.max(part.lastIndexOf("。"), part.lastIndexOf("；"));
  return cut > 12 ? part.slice(0, cut) + "。" : part + "…";
}

export function WorkUpdate({
  children,
  summary,
  data: p,
  running,
  waitLabel,
  stage,
  traceTurn,
  media,
  show,
  inspect,
}: Props) {
  const step = running ? p?.step : null;
  const since = p?.revision ?? 0;
  const studies = p?.studies?.filter((row) => row.turn > since) || [];
  const study = studies.findLast((row) => row.findings?.length);
  const finding =
    study?.findings?.find((x) => x.fit === "主体") || study?.findings?.[0];
  const viewing = studies.findLast((row) =>
    row.works?.some((w) => w.level === "视频抽帧" && w.numbers?.length),
  );
  const film = viewing?.works?.find(
    (w) => w.level === "视频抽帧" && w.numbers?.length,
  );
  const selection = studies.findLast((row) => row.development);
  const idea = selection?.development;
  const board = p && p.boardTurn > since ? p.board : "";
  const pictures = p?.frames?.filter((frame) => frame.turn > since) || [];
  const recent = pictures.at(-1);
  const clip = p?.clips?.filter((x) => x.turn > since).at(-1);
  const footage = p?.footage?.filter((x) => x.turn > since) || [];
  const outcome = [
    pictures.length && "已出 " + pictures.length + " 张图",
    footage.length && "已生成 " + footage.length + " 段视频",
    clip &&
      "剪出了 " + clip.seconds + (clip.still ? " 秒静帧预览" : " 秒剪辑预览"),
  ]
    .filter(Boolean)
    .join("，");
  const review = p && p.reviewTurn > since && p.review;
  const reviewed = pictures.find((x) => x.file === p?.checkFile);
  const result = p?.checkResult;
  const last = p?.lastResult;
  const waitingModel = step?.waiting && step?.label === "正在等待模型回复";
  const label = running
    ? waitingModel && last?.summary
      ? last.summary + "，正在等模型回复"
      : step?.label || stage || "正在准备项目…"
    : waitLabel || "等待你确认本批出图";
  const problem = running && last?.issue;
  const stopping = label.includes("正在停止");
  const latest = studies.at(-1);
  const examples = board
    ? p?.refs?.map((x) => x.key)
    : finding?.keys?.length
      ? finding.keys
      : film && viewing
        ? film.numbers.map((n) => viewing.keys[n - 1])
        : latest?.keys;
  const previews = [...new Set(examples?.filter(Boolean))];
  const samples =
    previews.length > 3
      ? [
          previews[0],
          previews[Math.floor(previews.length / 2)],
          previews[previews.length - 1],
        ]
      : previews;
  function source(turn?: number) {
    if (!traceTurn || !turn || turn > (p?.rounds ?? 0)) return null;
    return (
      <button
        type="button"
        className={s.turn}
        onClick={() => traceTurn(turn)}
        aria-label={"查看第 " + turn + " 轮决策"}
      >
        第 {turn} 轮 <ArrowUpRight size={13} />
      </button>
    );
  }
  return (
    <section aria-label="当前制作进度">
      <div className={s.reply}>
        <header>
          <StudioMark size={18} />
          {PRODUCT_NAME}{" "}
          {p && (!!p.rounds || !!step) && (
            <span>
              {step ? "第 " + step.round + " 轮" : "已完成 " + p.rounds + " 轮"}
            </span>
          )}
        </header>
        <div
          className={s.headline}
          role="status"
        >
          {running && (
            <LoaderCircle
              size={18}
              className={s.spin}
            />
          )}
          <strong>{label}</strong>
          {step && step.seconds > 0 && (
            <small>
              本步{" "}
              {step.seconds >= 60 ? Math.floor(step.seconds / 60) + "分" : ""}
              {step.seconds % 60}秒
            </small>
          )}
        </div>
        {running && !stopping && (
          <p className={s.next}>
            {step && step.seconds >= 90
              ? "这一步已超过 90 秒，仍在等结果，请勿重复提交。"
              : "完成这一步后会自动继续，你不用操作。"}
          </p>
        )}
        {problem && (
          <p className={s.issue}>
            刚才遇到问题了。{brief(problem, 95)}。 {source(p?.rounds)}
          </p>
        )}
        {step?.purpose && !step.waiting && !stopping && (
          <p>{brief(step.purpose, 95)}</p>
        )}
        {outcome && (
          <p className={s.outcome}>
            {outcome}。
            {source(
              Math.max(
                clip?.turn || 0,
                pictures.at(-1)?.turn || 0,
                footage.at(-1)?.turn || 0,
              ),
            )}
          </p>
        )}
        {running && recent && (
          <div className={s.thumbs}>
            {pictures.slice(-4).map((x) => (
              <button
                key={x.file}
                type="button"
                onClick={() =>
                  inspect && x.turn <= (p?.rounds ?? 0)
                    ? inspect(x.file)
                    : show({ src: media(x.file), caption: x.slot })
                }
              >
                <img
                  alt={x.slot}
                  src={media(x.file)}
                />
                <span>
                  {x.slot} · {x.turn <= (p?.rounds ?? 0) ? "详情" : "放大"}
                </span>
              </button>
            ))}
          </div>
        )}
        {running && recent?.note && recent.note !== step?.purpose && (
          <p>
            <b>{recent.slot} 用途</b>
            {brief(recent.note, 100)}
          </p>
        )}
        {review && reviewed && (running || reviewed.file === recent?.file) && (
          <p className={s.check}>
            <b>{reviewed.slot} 自检</b>
            {result === "limited"
              ? "仅限试用。"
              : result === "revise"
                ? "建议修改。"
                : result === "keep"
                  ? "保留。"
                  : ""}
            {brief(p?.checkLimit || review, 75)} {source(p?.reviewTurn)}
          </p>
        )}
      </div>
      {summary}
      {(summary || waitLabel) && children}
      {!summary && (
        <div className={s.reply}>
          {finding || film ? (
            <p>
              <b>{finding ? "参考分析" : "取到了画面"}</b>
              {finding
                ? brief(finding.work, 70) +
                  "。" +
                  brief(finding.principle || finding.effect, 54)
                : film?.title + " · " + film?.numbers.length + " 张抽帧"}{" "}
              {source(finding ? study?.turn : viewing?.turn)}
            </p>
          ) : (
            latest && (
              <p>
                <b>在找什么</b>
                {brief(
                  latest.question || latest.motion_question || latest.note,
                )}{" "}
                {source(latest.turn)}
              </p>
            )
          )}
          {(running || !waitLabel) &&
            !pictures.length &&
            samples.length > 0 && (
              <div className={s.thumbs}>
                {samples.map((key, i) => {
                  const caption = board
                    ? "选用的参考"
                    : finding || film
                      ? "参考画面"
                      : "候选参考";
                  return (
                    <button
                      key={key}
                      type="button"
                      onClick={() => show({ src: media(key, true), caption })}
                    >
                      <img
                        src={media(key, true)}
                        alt={caption + " " + (i + 1)}
                      />
                      <span>
                        {caption} {i + 1}
                      </span>
                    </button>
                  );
                })}
              </div>
            )}
          {(board || idea || p?.change) && (
            <p>
              <b>{board ? "分镜方案" : p?.change ? "修改方向" : "初步想法"}</b>
              {brief(
                board || p?.change || idea?.choice || idea?.scene,
                105,
              )}{" "}
              {source(board ? p?.boardTurn : selection?.turn)}
            </p>
          )}
          {board && !!p?.beats?.length && (
            <details className={s.beats}>
              <summary>查看 {p.beats.length} 段画面与运镜</summary>
              {p.beats.map((beat, i) => (
                <div key={i}>
                  <b>
                    {beat.start}–{beat.end} 秒
                  </b>
                  {beat.action}
                  {beat.camera && <p>摄影机 · {beat.camera}</p>}
                </div>
              ))}
            </details>
          )}
        </div>
      )}
      {!summary && !waitLabel && children}
    </section>
  );
}

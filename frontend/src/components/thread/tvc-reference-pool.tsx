import { useState } from "react";
import { ArrowUpRight, Check, Expand } from "lucide-react";
import s from "./tvc-thread.module.css";
import p from "./tvc-reference-pool.module.css";

export type ReferenceOption = {
  key: string;
  title: string;
  change?: string;
  site?: string;
  url?: string;
  frames?: string[];
};

// Options use one-based positions in this particular question. The caller keys
// this component by project and snapshot so selections cannot cross pools.
export function ReferencePool({
  options,
  video,
  hasNote,
  reference,
  show,
  choose,
}: {
  options: ReferenceOption[];
  video: boolean;
  hasNote: boolean;
  reference: (key: string) => string;
  show: (image: { src: string; caption: string }) => void;
  choose: (picks: number[]) => void;
}) {
  const [selected, setSelected] = useState<number[]>([]);
  function toggle(index: number) {
    setSelected((prev) =>
      prev.includes(index)
        ? prev.filter((n) => n !== index)
        : video
          ? [index]
          : [...prev, index],
    );
  }
  return (
    <div
      role="group"
      aria-labelledby="choice-question"
      className={p.pool}
    >
      <div className={video ? p.films : p.gallery}>
        {options.map((option, i) => {
          const number = i + 1;
          const active = selected.includes(number);
          const frames =
            video && option.frames?.length ? option.frames : [option.key];
          return (
            <article
              key={number}
              className={active ? p.selected : ""}
            >
              {video && (
                <div className={p.strip}>
                  {frames.filter(Boolean).map((key, j) => {
                    const caption = option.title + " · 画面 " + (j + 1);
                    const src = reference(key);
                    return (
                      <button
                        type="button"
                        key={key + j}
                        aria-label={"放大查看 " + caption}
                        onClick={() => show({ src, caption })}
                      >
                        <img
                          src={src}
                          alt={caption}
                          loading="lazy"
                        />
                        <Expand size={15} />
                      </button>
                    );
                  })}
                </div>
              )}
              <button
                type="button"
                className={p.toggle}
                aria-pressed={active}
                aria-label={"选 " + number + " · " + option.title}
                onClick={() => toggle(number)}
              >
                {!video && option.key && (
                  <img
                    src={reference(option.key)}
                    alt={option.title}
                    loading="lazy"
                  />
                )}
                <span>
                  <b>{active ? <Check size={15} /> : number}</b>
                  {option.title}
                </span>
              </button>
              {!video && option.key && (
                <button
                  type="button"
                  className={p.expand}
                  aria-label={"放大查看 " + option.title}
                  onClick={() =>
                    show({ src: reference(option.key), caption: option.title })
                  }
                >
                  <Expand size={16} />
                </button>
              )}
              {option.change && <p>{option.change}</p>}
              {option.url && /^https?:\/\//i.test(option.url) && (
                <a
                  href={option.url}
                  target="_blank"
                  rel="noreferrer"
                >
                  {video ? "打开原片" : option.site || "查看来源"}
                  <ArrowUpRight size={13} />
                </a>
              )}
            </article>
          );
        })}
      </div>
      <div className={p.confirm}>
        <button
          type="button"
          className={s.like}
          disabled={!selected.length}
          onClick={() => choose(selected)}
        >
          {hasNote ? "确认并附上补充" : "确认选中并继续"}
        </button>
        <span role="status">
          {selected.length
            ? "已选 " + selected.join("、")
            : video
              ? "点击标题选一支"
              : "点击图片选择，可多选"}
        </span>
      </div>
    </div>
  );
}

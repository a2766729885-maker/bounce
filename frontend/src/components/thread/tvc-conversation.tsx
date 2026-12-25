"use client";

import { memo } from "react";
import { ArrowUpRight } from "lucide-react";
import { StudioMark } from "./tvc-theme";
import { PRODUCT_NAME } from "@/lib/brand";
import Markdown from "react-markdown";
import remarkGfm from "remark-gfm";
import type { Progress } from "./tvc-activity";
import type { ReferenceOption } from "./tvc-reference-pool";
import s from "./tvc-conversation.module.css";

export type Exchange = {
  id: string;
  role: "user" | "assistant";
  text: string;
  turn: number;
  discussingChoice?: boolean;
  selected?: ReferenceOption[];
};

// Only render public text. Local generated files are shown from the project's
// frame list, never by following an arbitrary image URL in an assistant reply.
const Reply = memo(function Reply({ text }: { text: string }) {
  return (
    <div className={s.prose}>
      <Markdown
        skipHtml
        remarkPlugins={[remarkGfm]}
        components={{
          img: ({ alt }) => <span>{alt}</span>,
          a: ({ href, children }) =>
            href && /^https?:\/\//i.test(href) ? (
              <a
                href={href}
                target="_blank"
                rel="noreferrer"
              >
                {children}
              </a>
            ) : (
              <span>{children}</span>
            ),
          table: ({ children }) => (
            <div className={s.tableWrap}>
              <table>{children}</table>
            </div>
          ),
        }}
      >
        {text}
      </Markdown>
    </div>
  );
});

export function Conversation({
  messages,
  frames = [],
  preview,
  reference,
  show,
  inspect,
  pendingText,
}: {
  messages: Exchange[];
  frames?: Progress["frames"];
  preview: (file: string) => string;
  reference: (key: string) => string;
  show: (image: { src: string; caption: string }) => void;
  inspect: (file: string) => void;
  pendingText?: string;
}) {
  const grouped = new Map<number, Progress["frames"]>();
  for (const frame of frames) {
    // Place completed frames before the next message, not under the latest
    // user question. Chat turns can share the same production round.
    const next = messages.findIndex((m) => m.turn > frame.turn);
    const after = next < 0 ? messages.length - 1 : Math.max(0, next - 1);
    const row = grouped.get(after) ?? [];
    row.push(frame);
    grouped.set(after, row);
  }
  return (
    <div
      role="log"
      aria-label="项目对话"
      aria-relevant="additions"
      className={s.log}
    >
      {messages.map((m, i) => (
        <div key={m.id}>
          {m.role === "user" ? (
            <div
              data-chat="user"
              className={s.question}
            >
              {m.text}
              {!!m.selected?.some((o) => o.key) && (
                <div className={s.selected}>
                  {m.selected
                    .filter((o) => o.key)
                    .map((o) => (
                      <button
                        key={o.key}
                        type="button"
                        aria-label={"回看已选参考 " + o.title}
                        onClick={() =>
                          show({ src: reference(o.key), caption: o.title })
                        }
                      >
                        <img
                          src={reference(o.key)}
                          alt={o.title}
                          loading="lazy"
                        />
                      </button>
                    ))}
                </div>
              )}
            </div>
          ) : (
            <article
              data-chat="assistant"
              className={s.reply}
            >
              <div className={s.author}>
                <StudioMark />
                {PRODUCT_NAME}
              </div>
              <Reply text={m.text} />
            </article>
          )}
          {grouped.has(i) && (
            <div className={s.frames}>
              {grouped.get(i)?.map((f) => (
                <button
                  type="button"
                  key={f.file}
                  onClick={() => inspect(f.file)}
                  aria-label={f.slot + " · 查看生成详情"}
                >
                  <img
                    src={preview(f.file)}
                    alt={f.slot}
                    loading="lazy"
                  />
                  <span className={s.caption}>
                    <span>
                      {f.slot} · 第 {f.turn} 轮
                    </span>
                    <span>
                      生成详情 <ArrowUpRight size={14} />
                    </span>
                  </span>
                </button>
              ))}
            </div>
          )}
        </div>
      ))}
      {pendingText && (
        <div
          data-chat="user"
          className={s.question}
        >
          {pendingText}
        </div>
      )}
    </div>
  );
}

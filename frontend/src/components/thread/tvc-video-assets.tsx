import { useRef, useState } from "react";
import { ArrowLeft, ArrowRight, Expand, Plus, Upload, X } from "lucide-react";
import type { Options } from "./tvc-video-editor";
import s from "./tvc-thread.module.css";

type Asset = Options["files"][number];
export type Imported = Asset & { data: string; size: number };
export function AssetList({
  kind,
  files,
  list,
  limit,
  endpoints,
  preview,
  show,
  change,
  upload,
}: {
  kind: Asset["kind"];
  files: Asset[];
  list: string[];
  limit: number;
  endpoints: boolean;
  preview: (file: string) => string;
  show: (picture: { src: string; caption: string }) => void;
  change: (next: string[]) => void;
  upload?: (files: File[], index: number) => void;
}) {
  const [picker, open] = useState<number>();
  const input = useRef<HTMLInputElement>(null);
  const target = useRef(-1);
  const image = kind === "image";
  const label = image ? "参考图" : "参考视频";
  const available = files.filter((f) => f.kind === kind);
  const count = endpoints ? limit : list.length;
  function choose(index: number, file: string) {
    const next = [...list];
    next[index] = file;
    change(next);
    open(undefined);
  }
  function move(index: number, to: number) {
    const next = [...list];
    [next[index], next[to]] = [next[to], next[index]];
    change(next);
    open(undefined);
  }
  function browse(index: number) {
    if (!input.current) return;
    open(undefined);
    target.current = index;
    input.current.multiple = index === -1 && limit - list.length > 1;
    input.current.click();
  }
  if (!limit) return null;
  return (
    <div className={s.editAssets}>
      <div className={s.assetHeading}>
        <strong>
          {endpoints
            ? limit === 2
              ? "首尾帧"
              : "首帧"
            : label + " · " + list.length + " / " + limit}
        </strong>
        {!endpoints && count < limit && (
          <>
            {available.length > 0 && (
              <button
                type="button"
                className={s.textAction}
                onClick={() => {
                  change([...list, ""]);
                  open(image ? list.length : undefined);
                }}
              >
                <Plus size={15} />
                添加{label}
              </button>
            )}
            {upload && (
              <button
                type="button"
                className={s.textAction}
                onClick={() => browse(-1)}
              >
                <Upload size={14} />
                从电脑添加{image ? "图片" : "视频"}
              </button>
            )}
          </>
        )}
      </div>
      {upload && (
        <input
          hidden
          type="file"
          ref={input}
          aria-label={"选择本机" + label}
          accept={image ? ".png,.jpg,.jpeg,.webp" : ".mp4,.mov,.webm"}
          onChange={(e) => {
            const files = Array.from(e.target.files ?? []);
            e.target.value = "";
            if (files.length) upload(files, target.current);
          }}
        />
      )}
      <div className={s.assetGrid}>
        {Array.from({ length: count }, (_, i) => {
          const name = endpoints
            ? i === 0
              ? "首帧"
              : "尾帧"
            : label + " " + (i + 1);
          const file = list[i];
          const src = file ? preview(file) : "";
          return (
            <div
              key={i}
              className={s.assetSlot}
            >
              <div className={s.assetHeading}>
                <strong>{name}</strong>
                {count > 1 && (
                  <>
                    <button
                      type="button"
                      aria-label={"前移" + name}
                      title="前移"
                      disabled={i === 0}
                      onClick={() => move(i, i - 1)}
                    >
                      <ArrowLeft size={16} />
                    </button>
                    <button
                      type="button"
                      aria-label={"后移" + name}
                      title="后移"
                      disabled={i === count - 1}
                      onClick={() => move(i, i + 1)}
                    >
                      <ArrowRight size={16} />
                    </button>
                  </>
                )}
                {!endpoints && (
                  <button
                    type="button"
                    aria-label={"移除" + name}
                    title="移除"
                    onClick={() => {
                      open(undefined);
                      change(list.filter((_, j) => j !== i));
                    }}
                  >
                    <X size={16} />
                  </button>
                )}
              </div>
              {src &&
                (image ? (
                  <button
                    type="button"
                    className={s.assetPreview}
                    onClick={() => show({ src, caption: name })}
                  >
                    <img
                      src={src}
                      alt={name + "预览"}
                    />
                    <Expand size={19} />
                  </button>
                ) : (
                  <video
                    src={src}
                    controls
                    preload="metadata"
                    aria-label={name + "预览"}
                  />
                ))}
              <select
                data-field={kind + "-" + i}
                aria-label={name}
                required
                value={file || ""}
                onChange={(e) => choose(i, e.target.value)}
              >
                <option value="">请选择素材</option>
                {available.map((f) => (
                  <option
                    key={f.file}
                    value={f.file}
                  >
                    {f.label}
                    {f.file.startsWith("local:") ? "" : " · " + f.file}
                  </option>
                ))}
              </select>
              <div className={s.assetHeading}>
                {image && available.length > 0 && (
                  <button
                    className={s.textAction}
                    type="button"
                    aria-expanded={picker === i}
                    onClick={() => open(picker === i ? undefined : i)}
                  >
                    {picker === i ? "收起图库" : "从项目选图"}
                  </button>
                )}
                {upload && (
                  <button
                    type="button"
                    className={s.textAction}
                    onClick={() => browse(i)}
                  >
                    <Upload size={13} />
                    {file ? "本机替换" : "本机选择"}
                  </button>
                )}
              </div>
              {image && picker === i && (
                <div className={s.assetPicker}>
                  {available.map((item, j) => (
                    <button
                      type="button"
                      key={item.file}
                      title={item.label}
                      aria-label={"选用" + item.label + " " + (j + 1)}
                      aria-pressed={item.file === file}
                      onClick={() => choose(i, item.file)}
                    >
                      <img
                        alt=""
                        loading="lazy"
                        src={preview(item.file)}
                      />
                    </button>
                  ))}
                </div>
              )}
            </div>
          );
        })}
      </div>
    </div>
  );
}

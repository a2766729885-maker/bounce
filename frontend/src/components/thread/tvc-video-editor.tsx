import { useEffect, useRef, useState } from "react";
import { AssetList, type Imported } from "./tvc-video-assets";
import s from "./tvc-thread.module.css";
import type { VideoBatch } from "./tvc-video-draft";

import { modes } from "./tvc-video-modes";
type Plan = VideoBatch["plans"][number];
type Specs = {
  low: number;
  high: number;
  resolutions: string;
  ratios: string[];
  images: number;
  videos: number;
  endpoints: number;
  audio: boolean;
};
export type Options = {
  uploadLimitBytes?: number;
  models: Record<string, Specs>;
  files: { file: string; label: string; kind: "video" | "image" }[];
  beats: Plan["timeline"];
  advice?: {
    trial: boolean;
    warnings: string[];
    suggested: string[];
    attachments?: { file: string; role: string; card: number }[];
    optionalProducts?: string[];
    omitted?: { card: number; role: string; reason: string }[];
  }[];
};
export type Edit = Pick<
  Plan,
  "model" | "mode" | "prompt" | "resolution" | "seconds" | "ratio" | "audio"
> & {
  reason?: string;
  imports?: Pick<Imported, "file" | "data">[];
  images: string[];
  videos: string[];
  beats: number[];
};
const formats: Record<string, string> = {
  png: "image/png",
  jpg: "image/jpeg",
  jpeg: "image/jpeg",
  webp: "image/webp",
  mp4: "video/mp4",
  webm: "video/webm",
  mov: "video/quicktime",
};

async function readMedia(
  file: File,
  kind: Imported["kind"],
): Promise<Imported> {
  const mime = formats[file.name.split(".").pop()?.toLowerCase() ?? ""];
  if (!file.size || !mime?.startsWith(kind + "/"))
    throw new Error(
      kind === "image"
        ? "请选择 PNG、JPG 或 WebP 图片。"
        : "请选择 MP4、WebM 或 MOV 视频。",
    );
  const data = await new Promise<string>((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve(String(reader.result));
    reader.onerror = () => reject(new Error("文件读取失败，请重新选择。"));
    reader.readAsDataURL(file.slice(0, file.size, mime));
  });
  return {
    file: "local:" + crypto.randomUUID(),
    label: file.name,
    size: file.size,
    data,
    kind,
  };
}

function supported(spec: Specs) {
  return (Object.keys(modes) as Plan["mode"][]).filter(
    (mode) =>
      mode === "text" ||
      (mode === "reference"
        ? spec.images + spec.videos > 0
        : spec.endpoints >= (mode === "pair" ? 2 : 1)),
  );
}
function capacity(mode: Plan["mode"], spec: Specs) {
  return mode === "reference"
    ? spec.images
    : mode === "pair"
      ? 2
      : mode === "first"
        ? 1
        : 0;
}
export function VideoEditor({
  plan,
  options,
  additions = [],
  focus = "model",
  error,
  show,
  save,
  cancel,
  preview,
  disabled,
}: {
  plan: Plan;
  options: Options;
  additions?: string[];
  focus?: string;
  error?: string;
  show: (picture: { src: string; caption: string }) => void;
  save: (edit: Edit) => void;
  cancel: () => void;
  preview: (file: string) => string;
  disabled: boolean;
}) {
  const form = useRef<HTMLFormElement>(null);
  const [imports, setImports] = useState<Imported[]>([]);
  const [reading, setReading] = useState(false);
  const [issue, setIssue] = useState("");
  const uploadLimit = options.uploadLimitBytes;
  useEffect(() => {
    const el =
      form.current?.querySelector<HTMLElement>(
        '[data-field="' + focus + '"]:not(:disabled)',
      ) ?? form.current?.querySelector("select");
    el?.focus({ preventScroll: true });
    el?.scrollIntoView({ block: "center" });
  }, [focus]);
  const [value, set] = useState<Edit>({
    ...(uploadLimit ? { reason: plan.reason } : {}),
    model: plan.model,
    mode: additions.length ? "reference" : plan.mode,
    resolution: plan.resolution,
    seconds: plan.seconds,
    ratio: plan.ratio,
    audio: plan.audio,
    prompt: plan.prompt,
    beats: plan.timeline.map((t) => t.number),
    images: [
      ...plan.inputs.filter((x) => x.kind === "image").map((x) => x.file),
      ...additions,
    ],
    videos: plan.inputs.filter((x) => x.kind === "video").map((x) => x.file),
  });
  const [aside, setAside] = useState<{ images: string[]; videos: string[] }>({
    images: [],
    videos: [],
  });
  const spec = options.models[value.model];
  function change(model: string, desired = value.mode) {
    const m = options.models[model];
    const possible = supported(m);
    const mode = possible.includes(desired)
      ? desired
      : value.images.length + value.videos.length &&
          possible.includes("reference")
        ? "reference"
        : possible[0];
    const resolutions = m.resolutions.split(" ");
    const images = [...value.images, ...aside.images].filter(Boolean);
    const videos = [...value.videos, ...aside.videos].filter(Boolean);
    const imageLimit = capacity(mode, m);
    const videoLimit = mode === "reference" ? m.videos : 0;
    setAside({
      images: images.slice(imageLimit),
      videos: videos.slice(videoLimit),
    });
    setIssue("");
    set({
      ...value,
      images: images.slice(0, imageLimit),
      videos: videos.slice(0, videoLimit),
      model,
      mode,
      resolution: resolutions.includes(value.resolution)
        ? value.resolution
        : resolutions[0],
      seconds: Math.max(m.low, Math.min(m.high, value.seconds)),
      ratio: m.ratios.includes(value.ratio) ? value.ratio : m.ratios[0],
      audio: m.audio ? (value.audio ?? true) : null,
    });
  }

  // Keep the whole selection while trying a different model or input mode.
  const limits = {
    images: capacity(value.mode, spec),
    videos: value.mode === "reference" ? spec.videos : 0,
  };
  const chosen = [...value.images, ...value.videos];
  const hidden = aside.images.length + aside.videos.length;
  const changed =
    plan.mode !== value.mode ||
    chosen.length !== plan.inputs.length ||
    plan.inputs.some((x, i) => x.file !== chosen[i]);
  const used = imports.filter((item) => chosen.includes(item.file));
  const maxSeconds =
    value.model === "grok-imagine-video" && value.mode === "reference"
      ? 10
      : spec.high;

  function validationError() {
    if (!value.prompt.trim()) return "请填写视频提示词。";
    if (value.reason !== undefined && !value.reason.trim())
      return "请填写片段用途。";
    if (options.beats.length && !value.beats.length)
      return "请选择对应的成片位置。";
    if (value.mode === "reference" && !chosen.length)
      return "请添加至少一份素材，或切换到文生视频。";
    if (
      ((value.mode === "first" || value.mode === "pair") &&
        value.images.length < limits.images) ||
      chosen.some((f) => !f)
    )
      return "请补齐素材或移除空位。";
    if (
      value.seconds < spec.low ||
      value.seconds > maxSeconds ||
      !Number.isInteger(value.seconds)
    )
      return "生成时长需为 " + spec.low + "–" + maxSeconds + " 整秒。";
    if (
      value.model === "grok-imagine-video-1.5" &&
      ["reference", "pair"].includes(value.mode) &&
      value.resolution === "1080p"
    )
      return "当前模式最高支持 720p。";
    if (
      value.model === "minimax-h3" &&
      value.resolution !== "768p" &&
      (!["16:9", "9:16"].includes(value.ratio) ||
        ["first", "pair"].includes(value.mode) ||
        value.images.length > 6)
    )
      return "此设置请改为 768p，或选择横竖屏文生视频或最多 6 张参考图。";
    if (
      value.model.startsWith("kling-3") &&
      Array.from(value.prompt).length > 2500
    )
      return "可灵 3 的提示词最多 2500 字。";
    return "";
  }
  const invalid = validationError();
  function assets(field: "images" | "videos") {
    const kind = field === "images" ? "image" : "video";
    const list = value[field];
    const limit = limits[field];
    function changeList(next: string[], added: Imported[] = []) {
      setIssue("");
      const nextValue = { ...value, [field]: next };
      set(nextValue);
      const keep = new Set([
        ...nextValue.images,
        ...nextValue.videos,
        ...aside.images,
        ...aside.videos,
      ]);
      setImports([...imports, ...added].filter((x) => keep.has(x.file)));
    }
    async function upload(files: File[], index: number) {
      if (!uploadLimit) return;
      if (index < 0 && list.length + files.length > limit) {
        setIssue("本次最多还能添加 " + (limit - list.length) + " 份同类素材。");
        return;
      }
      const remaining = new Set([
        ...aside.images,
        ...aside.videos,
        ...value[field].filter((_, i) => i !== index),
        ...value[field === "images" ? "videos" : "images"],
      ]);
      const bytes =
        imports.reduce((v, f) => (remaining.has(f.file) ? v + f.size : v), 0) +
        files.reduce((v, f) => v + f.size, 0);
      if (bytes > uploadLimit) {
        setIssue(
          "本次添加的文件合计不能超过 " + uploadLimit / 1024 ** 2 + " MB。",
        );
        return;
      }
      setReading(true);
      try {
        const added = await Promise.all(files.map((f) => readMedia(f, kind)));
        const next = [...list];
        if (index < 0) next.push(...added.map((x) => x.file));
        else next[index] = added[0].file;
        changeList(next, added);
      } catch (e) {
        setIssue(e instanceof Error ? e.message : "无法读取素材。");
      } finally {
        setReading(false);
      }
    }
    return (
      <AssetList
        key={field + value.mode}
        kind={kind}
        limit={limit}
        list={list}
        files={[...options.files, ...imports]}
        endpoints={value.mode !== "reference"}
        preview={(file) =>
          imports.find((x) => x.file === file)?.data ?? preview(file)
        }
        show={show}
        change={changeList}
        upload={uploadLimit ? upload : undefined}
      />
    );
  }
  const selected = options.beats.filter((t) => value.beats.includes(t.number));
  const neededMs = selected.reduce(
    (v, x) => v + Math.round(x.end * 1000) - Math.round(x.start * 1000),
    0,
  );
  return (
    <form
      ref={form}
      className={s.editor}
      inert={disabled || reading}
      onSubmit={(e) => {
        e.preventDefault();
        if (disabled || reading || invalid) return;
        save({
          ...value,
          ...(used.length
            ? { imports: used.map(({ file, data }) => ({ file, data })) }
            : {}),
        });
      }}
    >
      {!!additions.length && (
        <small role="status">
          已将建议图片带入编辑，原提示词保留。请核对素材顺序与用途，保存后仍需确认才能生成。
        </small>
      )}
      <div className={s.editGrid}>
        <label>
          视频模型
          <select
            data-field="model"
            value={value.model}
            onChange={(e) => change(e.target.value)}
          >
            {Object.keys(options.models).map((n) => (
              <option key={n}>{n}</option>
            ))}
          </select>
        </label>
        <label>
          输入方式
          <select
            data-field="mode"
            value={value.mode}
            onChange={(e) =>
              change(value.model, e.target.value as Plan["mode"])
            }
          >
            {supported(spec).map((m) => (
              <option
                key={m}
                value={m}
              >
                {modes[m]}
              </option>
            ))}
          </select>
        </label>
        <label>
          生成时长（秒）
          <input
            type="number"
            min={spec.low}
            max={maxSeconds}
            required
            step={1}
            data-field="seconds"
            value={value.seconds || ""}
            onChange={(e) => set({ ...value, seconds: Number(e.target.value) })}
          />
        </label>
        <label>
          分辨率
          <select
            data-field="resolution"
            value={value.resolution}
            onChange={(e) => set({ ...value, resolution: e.target.value })}
          >
            {spec.resolutions.split(" ").map((n) => (
              <option key={n}>{n}</option>
            ))}
          </select>
        </label>
        <label>
          画幅
          <select
            data-field="ratio"
            value={value.ratio}
            onChange={(e) => set({ ...value, ratio: e.target.value })}
          >
            {spec.ratios.map((n) => (
              <option key={n}>{n}</option>
            ))}
          </select>
        </label>
        <label>
          声音
          <select
            disabled={!spec.audio}
            data-field="audio"
            value={String(value.audio)}
            onChange={(e) =>
              set({ ...value, audio: e.target.value === "true" })
            }
          >
            {spec.audio ? (
              <>
                <option value="true">生成音频</option>
                <option value="false">关闭音频</option>
              </>
            ) : (
              <option>模型默认（不可调）</option>
            )}
          </select>
        </label>
      </div>
      {!spec.audio && (
        <small>
          当前模型由平台控制声音。如需开关音频，可切换到支持该功能的模型。
        </small>
      )}
      {!!options.beats.length && (
        <fieldset
          data-field="beats"
          tabIndex={-1}
        >
          <legend>对应成片位置</legend>
          {options.beats.map((b) => (
            <label key={b.number}>
              <input
                type="checkbox"
                checked={value.beats.includes(b.number)}
                onChange={(e) =>
                  set({
                    ...value,
                    beats: e.target.checked
                      ? [...value.beats, b.number].sort((a, b) => a - b)
                      : value.beats.filter((n) => n !== b.number),
                  })
                }
              />
              {b.start}–{b.end} 秒
            </label>
          ))}
          {neededMs > value.seconds * 1000 && (
            <small>
              生成时长短于选中的成片区间，后续剪辑可能需要补充素材。
            </small>
          )}
        </fieldset>
      )}

      {value.mode === "text" ? (
        <p>仅提交文字。要使用参考图或视频，请切换上方的输入方式。</p>
      ) : (
        <div
          data-field="assets"
          tabIndex={-1}
        >
          <strong>将要提交的素材</strong>
          {uploadLimit && (
            <small>
              {" "}
              · 图片 PNG / JPG / WebP
              {limits.videos ? "，视频 MP4 / MOV / WebM" : ""}
              ，本次新增合计不超过 {uploadLimit / 1024 ** 2} MB
            </small>
          )}
        </div>
      )}
      {!!hidden && (
        <p className={s.notice}>
          当前设置将排除 {hidden} 份素材。保存前切回原输入方式和模型可恢复。
        </p>
      )}
      {assets("images")}
      {assets("videos")}
      {changed && (
        <small className={s.orderHint}>
          素材或顺序已变更。请核对提示词中的「图 1」「图
          2」等编号，正文不会自动改写。
        </small>
      )}
      {value.reason !== undefined && (
        <label>
          片段用途
          <textarea
            data-field="reason"
            rows={2}
            required
            value={value.reason}
            onChange={(e) => set({ ...value, reason: e.target.value })}
          />
        </label>
      )}
      <label>
        视频提示词
        <textarea
          data-field="prompt"
          value={value.prompt}
          required
          rows={10}
          onChange={(e) => set({ ...value, prompt: e.target.value })}
        />
      </label>
      <small>
        请核对提示词中的时长、画幅、声音与素材顺序。保存只更新本地草稿，确认生成后才会发给视频平台。
      </small>
      <div className={s.draftSave}>
        {(issue || error || invalid) && (
          <div role="alert">{issue || error || invalid}</div>
        )}
        <div className={s.editActions}>
          <button
            type="button"
            className={s.btn}
            disabled={disabled || reading}
            onClick={cancel}
          >
            取消修改
          </button>
          <button
            type="submit"
            className={s.like}
            disabled={disabled || reading || !!invalid}
          >
            {disabled ? "保存中…" : reading ? "读取中…" : "保存草稿"}
          </button>
        </div>
      </div>
    </form>
  );
}

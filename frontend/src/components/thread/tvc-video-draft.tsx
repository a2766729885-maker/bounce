import { useEffect, useRef, useState } from "react";
import { Check, Copy, Expand, Film, PencilLine, Replace } from "lucide-react";
import s from "./tvc-thread.module.css";
import { modes } from "./tvc-video-modes";
import { VideoEditor, type Options, type Edit } from "./tvc-video-editor";

export type DraftChange = {
  action: "edit_video" | "hold_video";
  clip: number;
  edit?: Edit;
};

export type VideoBatch = {
  token: string;
  recover: boolean;
  editable?: boolean;
  interrupted?: boolean;
  target?: number;
  notice?: string;
  plans: {
    model: string;
    seconds: number;
    ratio: string;
    resolution: string;
    mode: keyof typeof modes;
    prompt: string;
    reason: string;
    upload: boolean;
    audio?: boolean | null;
    files: string[];
    deferred?: boolean;
    inputs: {
      kind: "image" | "video";
      label: string;
      file: string;
      source?: string;
    }[];
    timeline: { number: number; start: number; end: number }[];
  }[];
};

type Props = {
  batch: VideoBatch;
  compact?: boolean;
  expand?: () => void;
  collapse?: () => void;
  media: (clip: number, index: number) => string;
  show: (picture: { src: string; caption: string }) => void;
  held: boolean;
  hasFeedback: boolean;
  hold: (on: boolean) => void;
  approve: () => void;
  defer: () => void;
  change: (change: DraftChange) => Promise<void>;
  options: () => Promise<Options>;
  checkReferences?: boolean;
  preview: (file: string) => string;
  details: (file: string) => void;
  onEditing: (active: boolean) => void;
};

function suggestions(
  plan: VideoBatch["plans"][number],
  clip: number,
  options: Options | undefined,
  group: "suggested" | "optionalProducts",
) {
  const advice = options?.advice?.[clip];
  if (!advice || !options || !["text", "reference"].includes(plan.mode))
    return [];
  const capacity = options.models[plan.model]?.images ?? 0;
  const used = plan.inputs.filter((input) => input.kind === "image").length;
  // Only offer extra product/set references, never replace endpoints or cast.
  const candidates = new Set(advice[group]);
  return options.files
    .filter(
      (item) =>
        item.kind === "image" &&
        ["产品参考", "场景参考"].includes(item.label) &&
        candidates.has(item.file) &&
        !plan.files.includes(item.file),
    )
    .slice(0, Math.max(0, capacity - used));
}

export function Prompt({
  text,
  title = "视频提示词",
  edit,
  disabled,
}: {
  text: string;
  title?: string;
  edit?: () => void;
  disabled?: boolean;
}) {
  const [copy, setCopy] = useState<"ready" | "done" | "failed">("ready");
  return (
    <div className={s.videoPrompt}>
      <div>
        <strong style={{ marginRight: "auto" }}>{title}</strong>
        {edit && (
          <button
            type="button"
            onClick={edit}
            disabled={disabled}
          >
            <PencilLine size={14} />
            编辑提示词
          </button>
        )}
        <button
          type="button"
          onClick={async () => {
            try {
              await navigator.clipboard.writeText(text);
              setCopy("done");
            } catch {
              setCopy("failed");
            }
          }}
        >
          {copy === "done" ? <Check size={14} /> : <Copy size={14} />}
          {copy === "done"
            ? "已复制"
            : copy === "failed"
              ? "请手动复制"
              : "复制"}
        </button>
      </div>
      <p>{text}</p>
    </div>
  );
}

export function VideoDraft({
  batch,
  compact,
  expand,
  collapse,
  media,
  show,
  held,
  hasFeedback,
  hold,
  approve,
  defer,
  change,
  options,
  checkReferences,
  preview,
  details,
  onEditing,
}: Props) {
  const [loaded, setLoaded] = useState<Record<string, boolean>>({});
  const [sizes, setSizes] = useState<Record<string, string>>({});
  const [retry, setRetry] = useState(0);
  const plans = batch.plans;
  const [editor, setEditor] = useState<{
    clip: number;
    data: Options;
    additions?: string[];
    focus?: string;
  }>();
  // The parent keys this component by the exact draft token. The catalog is
  // read-only and shared with the editor only during that draft's lifetime.
  const request = useRef<Promise<Options> | null>(null);
  const [catalog, setCatalog] = useState<Options | null>();
  useEffect(() => {
    if (!checkReferences || !batch.editable) return;
    let active = true;
    const current = (request.current ??= options());
    current.then(
      (data) => {
        if (active) setCatalog(data);
      },
      () => {
        if (active) {
          request.current = null;
          setCatalog(null);
        }
      },
    );
    return () => {
      active = false;
    };
  }, [checkReferences, batch.editable, options]);
  const [error, setError] = useState<{ clip: number; message: string }>();
  const [pending, setPending] = useState<number>();
  async function local(clip: number, update?: DraftChange, focus?: string) {
    setPending(clip);
    setError(undefined);
    try {
      if (update) {
        await change(update);
        setEditor(undefined);
        onEditing(false);
      } else {
        const data = await (request.current ?? options());
        if (checkReferences) setCatalog(data);
        setEditor({ clip, data, focus });
        onEditing(true);
      }
    } catch (e) {
      setError({
        clip,
        message: e instanceof Error ? e.message : "请检查参数后重试",
      });
    } finally {
      setPending(undefined);
    }
  }
  const selected = plans.filter((x) => !x.deferred);
  const locked = pending != null || !!editor;
  const checking = checkReferences && batch.editable && catalog === undefined;
  const ready =
    selected.length > 0 &&
    !checking &&
    !locked &&
    plans.every(
      (plan, i) =>
        plan.deferred ||
        (plan.inputs?.length === plan.files.length &&
          (plan.mode === "text" || plan.inputs.length > 0) &&
          plan.inputs.every((_, j) => loaded[media(i, j)])),
    );
  const failed = plans.some(
    (p, i) =>
      !p.deferred &&
      (!p.inputs || p.inputs.some((_, j) => loaded[media(i, j)] === false)),
  );
  const duration = selected.reduce((v, x) => v + x.seconds, 0);
  const saved =
    batch.notice === "已更新本地草稿，未提交。请核对当前素材、时长和提示词。";
  if (compact) {
    const firstWarnings = plans.flatMap((plan, i) =>
      plan.deferred ? [] : [catalog?.advice?.[i]?.warnings[0]],
    );
    const sharedWarning =
      firstWarnings.length > 1 &&
      firstWarnings.every((text) => text === firstWarnings[0])
        ? firstWarnings[0]
        : undefined;
    return (
      <div className={s.videoBrief}>
        <strong>
          视频草稿 · {selected.length} 段，拟生成 {duration} 秒，尚未提交
        </strong>
        {sharedWarning && (
          <p className={s.warning}>
            本批 {selected.length} 段均需留意 ·{" "}
            {sharedWarning.replace(/^本段/, "")}
          </p>
        )}
        {plans.map((plan, i) => {
          if (plan.deferred) return null;
          const advice = catalog?.advice?.[i];
          const poster =
            plan.inputs?.findIndex((x) => x.kind === "image") ?? -1;
          const imageCount =
            plan.inputs?.filter((input) => input.kind === "image").length ?? 0;
          const times = plan.timeline || [];
          const continuous =
            times.length > 1 &&
            times.every((t, j) => !j || times[j - 1].end === t.start);
          return (
            <div
              className={s.videoLine}
              key={i}
            >
              {poster >= 0 && (
                <button
                  type="button"
                  onClick={() =>
                    show({
                      src: media(i, poster),
                      caption: plan.inputs[poster].label,
                    })
                  }
                >
                  <img
                    src={media(i, poster)}
                    alt={plan.inputs[poster].label}
                  />
                </button>
              )}
              <div>
                <b>
                  {continuous
                    ? "成片 " +
                      times[0].start +
                      "–" +
                      times[times.length - 1].end +
                      " 秒，共 " +
                      times.length +
                      " 段画面"
                    : times.length
                      ? "成片 " +
                        times.map((t) => t.start + "–" + t.end).join("、") +
                        " 秒"
                      : "片段 " + (i + 1)}{" "}
                  · {modes[plan.mode]}
                  {imageCount > 0 && " · 拟附 " + imageCount + " 张图"}
                  {advice && (advice.trial ? " · 技术预演" : " · 成片草稿")}
                </b>
                {sharedWarning ? (
                  <p>
                    {plan.inputs?.length
                      ? plan.inputs
                          .map((input) =>
                            input.source
                              ? "项目裁图"
                              : catalog?.files.find(
                                  (item) => item.file === input.file,
                                )?.label || input.label,
                          )
                          .join("、")
                      : "仅提交文字"}
                  </p>
                ) : advice?.warnings.length ? (
                  <p className={s.warning}>{advice.warnings[0]}</p>
                ) : (
                  <p>{plan.reason}</p>
                )}
              </div>
            </div>
          );
        })}
        {!selected.length && <p>所有片段已暂缓，仍可打开草稿调整。</p>}
        {batch.notice && (
          <p className={saved ? s.savedDraft : s.warning}>{batch.notice}</p>
        )}
        <div className={s.reviewActions}>
          <button
            className={s.like}
            type="button"
            onClick={expand}
          >
            查看参考图、提示词和参数
          </button>
          {batch.editable && selected.length === 1 && (
            <button
              type="button"
              className={s.btn}
              disabled={locked}
              onClick={() => {
                expand?.();
                void local(plans.indexOf(selected[0]));
              }}
            >
              <PencilLine size={15} />
              编辑草稿
            </button>
          )}
          <button
            className={s.btn}
            type="button"
            disabled={hasFeedback}
            onClick={defer}
          >
            暂不生成，继续下一段
          </button>
        </div>
        <small>
          可以直接说想怎么改。确认付费后才会生成视频，继续下一段可能产生对话费用。
        </small>
      </div>
    );
  }
  // Count actual input files once across this batch. Card candidates, crops
  // derived from them and deferred clips never imply an external upload.
  const external = new Map<string, string>();
  if (checkReferences) {
    plans.forEach((plan, index) => {
      if (plan.deferred) return;
      const attached = catalog?.advice?.[index]?.attachments;
      for (const item of plan.inputs ?? []) {
        if (item.kind !== "image") continue;
        const card = attached?.find((entry) => entry.file === item.file);
        if (card) external.set(item.file, card.role + "卡 " + card.card);
      }
    });
  }
  return (
    <div className={s.videoDraft}>
      <header>
        <strong>
          <Film size={17} />
          视频生成方案
        </strong>
        {batch.editable && collapse && (
          <button
            className={s.btn}
            disabled={locked}
            type="button"
            onClick={collapse}
          >
            收起参数
          </button>
        )}
        <small>
          {batch.target ? "目标成片 " + batch.target + " 秒 · " : ""}本批{" "}
          {selected.length} 段待确认，拟生成 {duration} 秒
          {selected.length !== plans.length &&
            " · 暂缓 " + (plans.length - selected.length) + " 段"}
        </small>
      </header>
      {checking && <small role="status">正在核对分镜与视频附件…</small>}
      {batch.notice && (
        <p
          role={saved ? "status" : "alert"}
          className={saved ? s.savedDraft : s.notice}
        >
          {batch.notice}
        </p>
      )}
      {catalog === null && (
        <p
          className={s.notice}
          role="status"
        >
          暂时无法核对参考图，打开编辑可重试。
        </p>
      )}
      {plans.map((plan, i) => {
        const advice = catalog?.advice?.[i];
        const editable = batch.editable && !plan.deferred;
        const editAt = (field: string) => void local(i, undefined, field);
        const specs = [
          ["seconds", "生成时长", "生成 " + plan.seconds + " 秒"],
          ["resolution", "分辨率", plan.resolution],
          ["ratio", "画幅", plan.ratio],
          ["mode", "输入方式", modes[plan.mode]],
          [
            "audio",
            "声音",
            plan.audio == null
              ? "声音按模型默认设置"
              : plan.audio
                ? "生成音频"
                : "关闭音频",
          ],
          ["model", "视频模型", plan.model],
        ];
        const groups = (["suggested", "optionalProducts"] as const)
          .map((group) => ({
            group,
            extras: suggestions(plan, i, catalog ?? undefined, group),
          }))
          .filter(({ extras }) => extras.length > 0);
        return (
          <article
            key={i}
            id={"draft-clip-" + i}
          >
            <div className={s.clipTitle}>
              <strong>
                片段 {String(i + 1).padStart(2, "0")}
                {advice && (advice.trial ? " · 技术预演" : " · 成片草稿")}
              </strong>
              {plan.deferred && <b>已暂缓 · 本批不提交</b>}
              {plan.timeline?.length > 0 && (
                <b>
                  成片位置{" "}
                  {plan.timeline
                    .map((t) => t.start + "–" + t.end + " 秒")
                    .join("、")}
                  {editable && editor?.clip !== i && (
                    <button
                      type="button"
                      className={s.inlineEdit}
                      disabled={locked}
                      aria-label="修改成片位置"
                      title="修改成片位置"
                      onClick={() => editAt("beats")}
                    >
                      <PencilLine size={14} />
                    </button>
                  )}
                </b>
              )}
            </div>
            {batch.editable && (
              <div className={s.editActions}>
                {!plan.deferred && editor?.clip !== i && (
                  <button
                    type="button"
                    className={s.textAction}
                    disabled={locked}
                    onClick={() => local(i)}
                  >
                    <PencilLine size={14} />
                    编辑参数与提示词
                  </button>
                )}
                {(plan.deferred || selected.length > 1) && (
                  <button
                    type="button"
                    className={s.textAction}
                    disabled={locked}
                    onClick={() => local(i, { action: "hold_video", clip: i })}
                  >
                    {plan.deferred ? "重新加入本批" : "暂不生成此段"}
                  </button>
                )}
                {pending === i && <small>正在核对本地草稿…</small>}
              </div>
            )}
            {error?.clip === i && editor?.clip !== i && (
              <p
                className={s.notice}
                role="alert"
              >
                {error.message}
              </p>
            )}
            {editor?.clip === i ? (
              <VideoEditor
                plan={plan}
                options={editor.data}
                focus={editor.focus}
                error={error?.clip === i ? error.message : undefined}
                show={show}
                additions={editor.additions}
                disabled={pending != null}
                save={(edit) =>
                  local(i, { action: "edit_video", clip: i, edit })
                }
                cancel={() => {
                  setEditor(undefined);
                  setError(undefined);
                  onEditing(false);
                }}
                preview={(file) => {
                  for (const [segment, row] of plans.entries()) {
                    const index = row.inputs.findIndex((x) => x.file === file);
                    if (index >= 0) return media(segment, index);
                  }
                  return preview(file);
                }}
              />
            ) : (
              <>
                <p>
                  片段用途 · {plan.reason}
                  {editable && catalog?.uploadLimitBytes && (
                    <button
                      type="button"
                      className={s.inlineEdit}
                      disabled={locked}
                      aria-label="修改片段用途"
                      title="修改片段用途"
                      onClick={() => editAt("reason")}
                    >
                      <PencilLine size={14} />
                    </button>
                  )}
                </p>
                <div className={s.videoSpecs}>
                  {specs.map(([field, label, content]) =>
                    editable ? (
                      <button
                        type="button"
                        key={field}
                        disabled={locked}
                        aria-label={"修改" + label + "，当前" + content}
                        onClick={() => editAt(field)}
                      >
                        {content}
                        <PencilLine
                          size={12}
                          aria-hidden
                        />
                      </button>
                    ) : (
                      <b key={field}>{content}</b>
                    ),
                  )}
                </div>
                {editable && (
                  <button
                    type="button"
                    disabled={locked}
                    className={s.textAction}
                    onClick={() =>
                      editAt(plan.mode === "text" ? "mode" : "assets")
                    }
                  >
                    <PencilLine size={14} />
                    编辑参考图与视频
                  </button>
                )}
                {plan.mode === "text" ? (
                  <p>本段仅提交文字，无参考图或视频。</p>
                ) : (
                  <p className={s.attachmentNote}>
                    {plan.deferred ? "已保存的输入" : "本段拟提交的素材"} ·{" "}
                    {plan.mode === "first"
                      ? "1 张首帧，无额外参考图或视频"
                      : plan.mode === "pair"
                        ? "首帧和尾帧各 1 张"
                        : plan.inputs
                            ?.map((x) => {
                              const role = catalog?.files.find(
                                (f) => f.file === x.file,
                              )?.label;
                              return (
                                x.label +
                                (x.source
                                  ? "（项目裁图）"
                                  : role
                                    ? "（" + role + "）"
                                    : "")
                              );
                            })
                            .join("、")}
                  </p>
                )}
                {!!plan.inputs?.length && (
                  <div className={s.clipInputs}>
                    {plan.inputs.map((item, j) => {
                      const src = media(i, j);
                      const caption = item.label + " · " + item.file;
                      const report = (ok: boolean) =>
                        setLoaded((old) => ({ ...old, [src]: ok }));
                      return (
                        <figure key={src + "-" + retry}>
                          {item.kind === "video" ? (
                            <video
                              src={src}
                              aria-label={caption}
                              controls
                              playsInline
                              preload="metadata"
                              onLoadedMetadata={() => report(true)}
                              onError={() => report(false)}
                            />
                          ) : (
                            <button
                              type="button"
                              aria-label={"放大" + caption}
                              onClick={() => show({ src, caption })}
                            >
                              <img
                                src={src}
                                alt={caption}
                                onLoad={(e) => {
                                  const { naturalWidth: w, naturalHeight: h } =
                                    e.currentTarget;
                                  setSizes((old) => ({
                                    ...old,
                                    [src]: w + "×" + h,
                                  }));
                                  report(true);
                                }}
                                onError={() => report(false)}
                              />
                              <Expand size={22} />
                            </button>
                          )}
                          <figcaption>
                            {editable && (
                              <button
                                type="button"
                                className={s.replaceAsset}
                                disabled={locked}
                                aria-label={"替换" + item.label}
                                onClick={() =>
                                  editAt(
                                    item.kind +
                                      "-" +
                                      plan.inputs
                                        .slice(0, j)
                                        .filter((x) => x.kind === item.kind)
                                        .length,
                                  )
                                }
                              >
                                <Replace size={14} />
                                替换
                              </button>
                            )}
                            <b>
                              {item.label}
                              {!plan.deferred && external.has(item.file)
                                ? " · " + external.get(item.file)
                                : ""}
                            </b>{" "}
                            {item.file}
                            {sizes[src] && " · " + sizes[src] + " px"}
                            {item.source && " · 裁剪自 " + item.source}
                            {item.kind === "image" &&
                              /^image-\d+\.png$/.test(
                                item.source || item.file,
                              ) && (
                                <button
                                  className={s.textAction}
                                  type="button"
                                  onClick={() =>
                                    details(item.source || item.file)
                                  }
                                >
                                  {item.source
                                    ? "原图生成详情"
                                    : "查看这张图的生成详情"}
                                </button>
                              )}
                          </figcaption>
                        </figure>
                      );
                    })}
                  </div>
                )}
                {!!advice?.warnings.length && (
                  <div className={s.refAdvice}>
                    {advice.warnings.map((warning, j) => (
                      <div key={j}>{warning}</div>
                    ))}
                  </div>
                )}
                {catalog &&
                  groups.map(({ group, extras }) => (
                    <div
                      className={s.extraRefs}
                      key={group}
                    >
                      <b>
                        {group === "optionalProducts"
                          ? "可选产品图 · 可在提交前调整"
                          : "建议参考 · 尚未附加"}
                      </b>
                      {extras.map((item) => (
                        <button
                          type="button"
                          key={item.file}
                          onClick={() =>
                            show({
                              src: preview(item.file),
                              caption: item.label + " · " + item.file,
                            })
                          }
                        >
                          <img
                            src={preview(item.file)}
                            alt=""
                          />
                          {item.label}
                        </button>
                      ))}
                      {!plan.deferred && (
                        <button
                          className={s.textAction}
                          type="button"
                          disabled={locked}
                          onClick={() => {
                            setEditor({
                              clip: i,
                              data: catalog,
                              additions: extras.map((item) => item.file),
                            });
                            onEditing(true);
                          }}
                        >
                          <PencilLine size={14} />
                          带入编辑（{extras.length} 张）
                        </button>
                      )}
                    </div>
                  ))}
                {!!advice?.omitted?.length && (
                  <details className={s.omittedRefs}>
                    <summary>
                      为什么没附这 {advice.omitted.length} 张原图？
                    </summary>
                    <small>
                      选图说明由 Agent 提供。素材权限请以实际授权为准。
                    </small>
                    {advice.omitted.map((item) => (
                      <p key={item.card}>
                        <b>
                          卡 {item.card} · {item.role}
                        </b>{" "}
                        {item.reason}
                      </p>
                    ))}
                  </details>
                )}
                <Prompt
                  text={plan.prompt}
                  edit={editable ? () => editAt("prompt") : undefined}
                  disabled={locked}
                />
              </>
            )}
          </article>
        );
      })}
      <footer>
        {failed && (
          <div
            className={s.notice}
            role="alert"
          >
            有素材无法预览，已暂停提交。
            <button
              type="button"
              onClick={() => {
                setLoaded({});
                setRetry((x) => x + 1);
              }}
            >
              重新加载素材
            </button>
          </div>
        )}
        {held ? (
          <>
            <p>方案已保留在本项目，未提交视频。可以继续提修改意见。</p>
            <button
              type="button"
              className={s.btn}
              onClick={() => hold(false)}
            >
              查看生成选项
            </button>
            {batch.editable && (
              <button
                type="button"
                className={s.btn}
                disabled={locked || hasFeedback}
                onClick={defer}
              >
                保留草稿，继续下一段
              </button>
            )}
          </>
        ) : (
          <>
            {editor ? (
              <p>
                正在编辑片段 {String(editor.clip + 1).padStart(2, "0")}
                ，请先保存或取消修改。
              </p>
            ) : (
              <p>
                方案已保存。确认后才会将本批提示词和所列素材发给
                88API，按实际用量计费。
                {selected.some((x) => x.upload) &&
                  "部分素材会先上传至平台并生成临时链接。"}
                {checkReferences &&
                  !external.size &&
                  selected.some((x) => x.inputs?.length) &&
                  "确认付费时，请一并确认有权将所列素材用于本次生成。"}
                已受理的请求即使停止也可能计费。
              </p>
            )}
            {hasFeedback && (
              <p>请先发送修改意见，或清空输入框后确认当前方案。</p>
            )}
            {batch.editable && !editor && (
              <p>
                继续下一段会保留未生成的草稿，Agent
                会准备其余可独立完成的内容。可能产生对话费用，不会提交视频。
              </p>
            )}
            {!editor && external.size > 0 && (
              <p className={s.referenceConsent}>
                <b>
                  本批拟附 {external.size} 张外部参考图 ·{" "}
                  {[...external.values()].join("、")}
                </b>
                点击「确认付费生成」即表示你确认有权将这些图片用于本批视频生成。
              </p>
            )}
            <div>
              <button
                type="button"
                className={s.btn}
                disabled={locked}
                onClick={() => hold(true)}
              >
                {batch.editable ? "仅保留草稿" : "暂不生成"}
              </button>
              {batch.editable && (
                <button
                  type="button"
                  className={s.btn}
                  disabled={locked || hasFeedback}
                  onClick={defer}
                >
                  暂不生成，继续下一段
                </button>
              )}
              <button
                type="button"
                className={s.like}
                disabled={!ready || hasFeedback || failed}
                onClick={approve}
              >
                确认付费生成 {selected.length} 段视频
              </button>
            </div>
          </>
        )}
      </footer>
    </div>
  );
}

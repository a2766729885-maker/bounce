"use client";

import Image from "next/image";
import { useTheme } from "next-themes";
import { useEffect, useRef } from "react";
import { ArrowUpRight } from "lucide-react";
import s from "./tvc-thread.module.css";

// Static dot field. Only redraw if the available space or the palette changes.
export function LightField() {
  const ref = useRef<HTMLCanvasElement>(null);
  const { theme } = useTheme();
  useEffect(() => {
    const canvas = ref.current;
    const ctx = canvas?.getContext("2d");
    if (!canvas || !ctx) return;
    const observer = new ResizeObserver(([entry]) => {
      const { width, height } = entry.contentRect;
      const scale = Math.min(2, window.devicePixelRatio);
      canvas.width = Math.round(width * scale);
      canvas.height = Math.round(height * scale);
      ctx.scale(scale, scale);
      ctx.fillStyle = getComputedStyle(canvas).color;
      const step = Math.max(4, width / 320);
      const columns = width / step;
      for (let j = 0; j < 54; j++) {
        const depth = j / 54;
        ctx.globalAlpha = Math.sin(depth * Math.PI) ** 2;
        ctx.beginPath();
        for (let i = -1; i < columns + 1; i++) {
          const x = (i + depth) * step;
          const u = x / width;
          const wave = Math.sin(u * 10 - depth * 3.7 + 1.6);
          const ridge = Math.cos(u * 7 + depth * 2.6);
          const y = height * (0.21 + 0.52 * depth + 0.17 * wave + 0.09 * ridge);
          const radius = ((0.64 + 0.38 * depth) * step) / 4.5;
          ctx.moveTo(x + radius, y);
          ctx.arc(x, y, radius, 0, Math.PI * 2);
        }
        ctx.fill();
      }
    });
    observer.observe(canvas);
    return () => observer.disconnect();
  }, [theme]);
  return (
    <div
      aria-hidden="true"
      className={s.lightField}
    >
      <canvas ref={ref} />
    </div>
  );
}

const examples = [
  {
    image: "run",
    name: "adidas Originals",
    kind: "运动时尚",
    seconds: 15,
    brief:
      "给 adidas Originals 的新品做一支 15 秒 TVC。用贴近跑者的侧向跟拍，让红色运动夹克在飞驰的街景中格外醒目。",
  },
  {
    image: "scent",
    name: "雨后森林",
    kind: "香氛广告",
    seconds: 15,
    brief:
      "为一款木质调香水拍一支 15 秒广告。从雨后苔藓上的一滴水开始，让瓶身折射的阳光一点点照亮森林。",
  },
  {
    image: "drive",
    name: "追逐落日",
    kind: "汽车短片",
    seconds: 20,
    brief:
      "拍一支 20 秒的汽车短片。一辆银色跑车穿过暮色里的峡谷，最后一束夕阳从车身滑过，与点亮的尾灯接在一起。",
  },
  {
    image: "sky",
    name: "飞向云端",
    kind: "手绘动画",
    seconds: 15,
    brief:
      "做一支 15 秒的夏日手绘动画。一架红色水上飞机掠过海面，在云里发现一座漂浮的岛。画面要有童年的冒险感。",
  },
];

type InspirationProps = {
  draft: string;
  disabled: boolean;
  onPick: (text: string) => void;
};

export function Inspiration({ draft, disabled, onPick }: InspirationProps) {
  // Only switch the example at the end. Never replace the user's own text.
  const current = examples.find(
    (item) => draft === item.brief || draft.endsWith("\n" + item.brief),
  );
  const prefix = current
    ? draft.slice(0, -current.brief.length)
    : draft && !draft.endsWith("\n")
      ? draft + "\n"
      : draft;
  return (
    <section
      className={s.inspiration}
      aria-label="创作灵感"
    >
      <header>
        <h2>创作灵感</h2>
        <span>
          {current
            ? "点击切换示例"
            : prefix
              ? "点击添加到草稿末尾"
              : "点击填入示例提示词"}
        </span>
      </header>
      <div className={s.covers}>
        {examples.map((item) => (
          <button
            key={item.image}
            type="button"
            title={item.brief}
            aria-current={item === current ? "true" : undefined}
            disabled={disabled || prefix.length + item.brief.length > 6000}
            onClick={() => onPick(prefix + item.brief)}
          >
            <Image
              src={"/inspiration/" + item.image + ".png"}
              alt=""
              fill
              sizes="(max-width: 900px) 48vw, (max-width: 1440px) 24vw, 340px"
            />
            <span>
              <strong>{item.name}</strong>
              <span>
                {item.kind} · {item.seconds} 秒
              </span>
            </span>
            <ArrowUpRight size={20} />
          </button>
        ))}
      </div>
    </section>
  );
}

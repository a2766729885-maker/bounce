"use client";

import { Suspense } from "react";
import { useSearchParams } from "next/navigation";
import { TVCThread } from "@/components/thread/tvc-thread";

function Workspace() {
  const project = useSearchParams().get("project") ?? "";
  return <TVCThread id={project} edition="54t" />;
}

export default function Page() {
  return (
    <Suspense fallback={<p>正在打开 Bounce…</p>}>
      <Workspace />
    </Suspense>
  );
}

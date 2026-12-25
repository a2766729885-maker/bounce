import type { Metadata } from "next";
import "./globals.css";

import React from "react";
import { ThemeProvider } from "next-themes";
import { PRODUCT_NAME, PRODUCT_TAGLINE } from "@/lib/brand";

export const metadata: Metadata = {
  title: `${PRODUCT_NAME} · 创意工作台`,
  description: `和 ${PRODUCT_NAME}一起找参考、设计分镜、制作广告短片。${PRODUCT_TAGLINE}`,
};

export default function RootLayout({
  children,
}: Readonly<{
  children: React.ReactNode;
}>) {
  return (
    <html
      lang="zh-CN"
      suppressHydrationWarning
    >
      <body>
        <ThemeProvider
          attribute="data-studio-theme"
          storageKey="bounce.theme"
          defaultTheme="light"
          enableSystem={false}
          enableColorScheme={false}
        >
          {children}
        </ThemeProvider>
      </body>
    </html>
  );
}

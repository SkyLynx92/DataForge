import type { Metadata } from "next";
import type { ReactNode } from "react";

import "./globals.css";

export const metadata: Metadata = {
  title: "DataForge — AI Data Analysis & AutoML Platform",
  description:
    "Reproducible tabular data profiling, EDA, baseline machine learning, and grounded explanations.",
};

export default function RootLayout({ children }: { children: ReactNode }) {
  return (
    <html lang="en">
      <body className="antialiased">{children}</body>
    </html>
  );
}

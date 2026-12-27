import type { Metadata, Viewport } from "next";
import { connection } from "next/server";
import type { ReactNode } from "react";
import { Providers } from "./providers";
import "./globals.css";

export const metadata: Metadata = {
  title: { default: "BusinessOS", template: "%s · BusinessOS" },
  description: "Sales, stock and accounts for shops and pharmacies.",
};
export const viewport: Viewport = { themeColor: "#0f6b4a", width: "device-width", initialScale: 1 };

export default async function RootLayout({ children }: { children: ReactNode }) {
  // Pages are built per request, because each response carries its own script nonce.
  await connection();
  return (
    <html lang="en">
      <body className="min-h-dvh font-sans antialiased">
        <Providers>{children}</Providers>
      </body>
    </html>
  );
}

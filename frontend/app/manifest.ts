import type { MetadataRoute } from "next";

export default function manifest(): MetadataRoute.Manifest {
  return {
    name: "BusinessOS",
    short_name: "BusinessOS",
    description: "Sales, stock and accounts for shops and pharmacies.",
    start_url: "/",
    display: "standalone",
    background_color: "#f6f7f6",
    theme_color: "#0f6b4a",
    icons: [
      { src: "/icon-192.png", sizes: "192x192", type: "image/png" },
      { src: "/icon-512.png", sizes: "512x512", type: "image/png" },
      { src: "/icon-512.png", sizes: "512x512", type: "image/png", purpose: "maskable" },
    ],
  };
}

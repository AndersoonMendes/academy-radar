import type { MetadataRoute } from "next";

// Servido em /manifest.webmanifest. O share_target faz o app aparecer na folha de
// compartilhamento do Android (WhatsApp, PDFs, imagens) — ver design D11 e src/app/sw.ts.
export default function manifest(): MetadataRoute.Manifest {
  return {
    id: "/",
    name: "Radar Acadêmico",
    short_name: "Radar",
    description: "Prazos, provas, listas e materiais da faculdade em um só lugar.",
    lang: "pt-BR",
    start_url: "/",
    scope: "/",
    display: "standalone",
    orientation: "portrait",
    background_color: "#F8FAFC",
    theme_color: "#4F46E5",
    categories: ["education", "productivity"],
    icons: [
      { src: "/icons/icon-192.png", sizes: "192x192", type: "image/png", purpose: "any" },
      { src: "/icons/icon-512.png", sizes: "512x512", type: "image/png", purpose: "any" },
      { src: "/icons/icon-maskable-512.png", sizes: "512x512", type: "image/png", purpose: "maskable" },
    ],
    share_target: {
      action: "/share-target",
      method: "POST",
      enctype: "multipart/form-data",
      params: {
        title: "title",
        text: "text",
        url: "url",
        files: [{ name: "files", accept: ["application/pdf", "image/png", "image/jpeg", "image/webp", ".pdf"] }],
      },
    },
  };
}

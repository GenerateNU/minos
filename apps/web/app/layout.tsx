import { Suspense } from "react";
import type { Metadata } from "next";
import { IBM_Plex_Mono, Newsreader, Public_Sans } from "next/font/google";
import { Access } from "./access";
import "./globals.css";

const newsreader = Newsreader({ variable: "--font-newsreader", subsets: ["latin"] });
const publicSans = Public_Sans({ variable: "--font-public-sans", subsets: ["latin"] });
const plexMono = IBM_Plex_Mono({
  variable: "--font-plex-mono",
  subsets: ["latin"],
  weight: ["400", "700"],
});

// Run before hydration, even when the application bundles are slow.
const bootstrap = `
  window.EXCALIDRAW_ASSET_PATH = "/excalidraw/";
  if (location.pathname.startsWith("/c/") && location.hash) {
    const token = location.hash.slice(1);
    history.replaceState(history.state, "", location.pathname);
    window.takeCandidateToken = () => {
      delete window.takeCandidateToken;
      return token;
    };
  }
`;

export const metadata: Metadata = {
  title: "Minos",
  description: "Interview scoring for Generate Data",
};

export default function RootLayout({ children }: LayoutProps<"/">) {
  return (
    <html
      lang="en"
      className={`${newsreader.variable} ${publicSans.variable} ${plexMono.variable} h-full antialiased`}
    >
      <head>
        <link rel="apple-touch-icon" href="/icon.svg" />
        <script dangerouslySetInnerHTML={{ __html: bootstrap }} />
      </head>
      <body className="min-h-full flex flex-col">
        <Suspense>
          <Access>{children}</Access>
        </Suspense>
      </body>
    </html>
  );
}

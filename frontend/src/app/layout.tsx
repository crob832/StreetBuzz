import "./globals.css";
import { ReactNode } from "react";

export const metadata = {
  title: "StreetBuzz",
  description: "Reddit Trend Watch — US markets",
};

export default function RootLayout({ children }: { children: ReactNode }) {
  return (
    <html lang="en">
      <body>
        <div className="min-h-screen">
          <header className="p-6">
            <h1 className="text-2xl md:text-3xl font-semibold">StreetBuzz</h1>
            <p className="muted mt-1">See what retail investors are buzzing about today.</p>
          </header>
          <main className="px-4 md:px-6 pb-10 max-w-7xl mx-auto">{children}</main>
        </div>
      </body>
    </html>
  );
}


import type { Metadata } from 'next';
import './globals.css';

export const metadata: Metadata = {
  title: 'PTB Paper Generator — Slice 1',
  description:
    'Generate board-pattern exam papers for PTB classes with OMR sheets and answer keys.',
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en">
      <body className="min-h-screen">{children}</body>
    </html>
  );
}

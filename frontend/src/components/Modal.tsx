"use client";
import { ReactNode } from "react";

export function Modal({ open, onClose, children }: { open: boolean; onClose: () => void; children: ReactNode }) {
  if (!open) return null;
  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center">
      <div className="absolute inset-0 bg-black/60" onClick={onClose} />
      <div className="relative card p-4 max-w-2xl w-[90%]">
        <button onClick={onClose} className="absolute top-2 right-2 muted">✕</button>
        {children}
      </div>
    </div>
  );
}


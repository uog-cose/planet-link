import { useEffect, useRef, type ReactNode } from "react";
import { createPortal } from "react-dom";
import { X } from "lucide-react";

export function GamePlayDialog({
  title,
  onClose,
  children,
}: {
  title: string;
  onClose: () => void;
  children: ReactNode;
}) {
  const closeRef = useRef(onClose);
  closeRef.current = onClose;

  useEffect(() => {
    const previousOverflow = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") closeRef.current();
    };
    document.addEventListener("keydown", onKey);
    return () => {
      document.body.style.overflow = previousOverflow;
      document.removeEventListener("keydown", onKey);
    };
  }, []);

  return createPortal(
    <div
      className="modal-backdrop game-play-backdrop"
      role="presentation"
      onMouseDown={(e) => {
        if (e.currentTarget === e.target) closeRef.current();
      }}
    >
      <div
        className="modal game-play-modal"
        role="dialog"
        aria-modal="true"
        aria-labelledby="game-play-dialog-title"
        onMouseDown={(e) => e.stopPropagation()}
      >
        <div className="game-play-modal-head">
          <div>
            <span className="eyebrow">PLAYING</span>
            <h2 id="game-play-dialog-title">{title}</h2>
          </div>
          <button
            type="button"
            className="icon-btn modal-close"
            aria-label="Close game"
            onClick={() => closeRef.current()}
          >
            <X size={18} />
          </button>
        </div>
        {children}
      </div>
    </div>,
    document.body,
  );
}

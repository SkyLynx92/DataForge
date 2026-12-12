"use client";

import { useEffect, useId } from "react";

interface ConfirmDialogProps {
  open: boolean;
  title: string;
  message: string;
  supportingText?: string;
  confirmLabel?: string;
  loadingLabel?: string;
  cancelLabel?: string;
  destructive?: boolean;
  loading?: boolean;
  errorMessage?: string | null;
  onConfirm: () => void;
  onCancel: () => void;
}

/** Accessible centered confirmation modal with loading, error, and Escape/backdrop handling. */
export function ConfirmDialog({
  open,
  title,
  message,
  supportingText,
  confirmLabel = "Confirm",
  loadingLabel = "Working...",
  cancelLabel = "Cancel",
  destructive = false,
  loading = false,
  errorMessage = null,
  onConfirm,
  onCancel,
}: ConfirmDialogProps) {
  const titleId = useId();
  const descId = useId();

  useEffect(() => {
    if (!open) return;
    function handleKeyDown(event: KeyboardEvent) {
      if (event.key === "Escape" && !loading) {
        onCancel();
      }
    }
    window.addEventListener("keydown", handleKeyDown);
    return () => window.removeEventListener("keydown", handleKeyDown);
  }, [open, loading, onCancel]);

  if (!open) {
    return null;
  }

  return (
    <div
      data-testid="confirm-dialog-backdrop"
      className="fixed inset-0 z-50 flex items-center justify-center bg-black/75 p-4"
      onClick={() => {
        if (!loading) {
          onCancel();
        }
      }}
    >
      <div
        role="dialog"
        aria-modal="true"
        aria-labelledby={titleId}
        aria-describedby={descId}
        onClick={(event) => event.stopPropagation()}
        className="w-full max-w-md rounded-2xl border border-[#E4DFD3] bg-[#FCFBF8] p-6 shadow-2xl dark:border-[#2A2A2A] dark:bg-[#171717]"
      >
        <div className="flex items-start gap-3.5">
          {destructive ? (
            <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-full bg-rose-100 text-rose-600 dark:bg-rose-950/70 dark:text-rose-400">
              <svg
                aria-hidden="true"
                viewBox="0 0 24 24"
                fill="none"
                stroke="currentColor"
                strokeWidth="1.8"
                strokeLinecap="round"
                strokeLinejoin="round"
                className="h-5 w-5"
              >
                <path d="M10.29 3.86 1.82 18a2 2 0 0 0 1.71 3h16.94a2 2 0 0 0 1.71-3L13.71 3.86a2 2 0 0 0-3.42 0Z" />
                <line x1="12" y1="9" x2="12" y2="13" />
                <line x1="12" y1="17" x2="12.01" y2="17" />
              </svg>
            </div>
          ) : null}
          <div className="min-w-0 flex-1">
            <h3
              id={titleId}
              className="text-base font-semibold text-[#1F1E1B] dark:text-[#EDEDED]"
            >
              {title}
            </h3>
            <p
              id={descId}
              className="mt-1.5 text-sm text-[#5E5A50] dark:text-[#A1A1A1]"
            >
              {message}
            </p>
            {supportingText ? (
              <p className="mt-1.5 text-xs text-[#5E5A50] dark:text-[#898989]">
                {supportingText}
              </p>
            ) : null}
          </div>
        </div>

        {errorMessage ? (
          <div
            role="alert"
            className="mt-4 rounded-xl border border-rose-200 bg-rose-50 px-3.5 py-2.5 text-xs text-rose-700 dark:border-rose-900/60 dark:bg-rose-950/50 dark:text-rose-200"
          >
            {errorMessage}
          </div>
        ) : null}

        <div className="mt-6 flex items-center justify-end gap-2">
          <button
            type="button"
            disabled={loading}
            onClick={onCancel}
            className="rounded-lg border border-[#D6D0C2] bg-[#FCFBF8] px-3.5 py-2 text-xs font-medium text-[#5E5A50] hover:bg-[#F0ECE3] disabled:opacity-50 dark:border-[#333333] dark:bg-[#232323] dark:text-[#EDEDED] dark:hover:bg-[#2C2C2C]"
          >
            {cancelLabel}
          </button>
          <button
            type="button"
            disabled={loading}
            onClick={onConfirm}
            className={
              destructive
                ? "rounded-lg bg-rose-600 px-3.5 py-2 text-xs font-medium text-white hover:bg-rose-700 disabled:opacity-50 dark:bg-rose-600 dark:hover:bg-rose-500"
                : "rounded-lg border border-[#3ECF8E]/40 bg-[#006239] px-3.5 py-2 text-xs font-medium text-white hover:bg-[#004F2E] disabled:opacity-50 dark:border-[#3ECF8E]/40 dark:bg-[#006239] dark:text-white dark:hover:bg-[#007746]"
            }
          >
            {loading ? loadingLabel : confirmLabel}
          </button>
        </div>
      </div>
    </div>
  );
}

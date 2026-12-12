import { type FormEvent, useId, useState } from "react";
import { useTranslation } from "react-i18next";

import { cn } from "@/lib/utils";
import { ConfirmDialog } from "@/components/ui/dialog";
import { ApiError } from "@/pages/movimenti/useTransactions";

import { type ThreadOut, useDeleteThread, useRenameThread, useThreads } from "./useChat";

/** The conversations, latest first: open one, rename it, delete it (with confirmation). */
export function ThreadList({
  current,
  onOpen,
  onDeleted,
}: {
  current: string | null;
  onOpen: (id: string) => void;
  onDeleted: (id: string) => void;
}) {
  const { t } = useTranslation();
  const titleId = useId();
  const threads = useThreads();
  const rename = useRenameThread();
  const remove = useDeleteThread();
  const [editing, setEditing] = useState<string | null>(null);
  const [title, setTitle] = useState("");
  const [deleting, setDeleting] = useState<ThreadOut | null>(null);

  const name = (thread: ThreadOut) => thread.title ?? t("chat.threads.untitled");

  function save(event: FormEvent, id: string) {
    event.preventDefault();
    if (!title.trim()) return;
    rename.mutate({ id, title: title.trim() }, { onSuccess: () => setEditing(null) });
  }

  const deleteError =
    remove.error instanceof ApiError ? t(remove.error.key) : remove.error ? t("error.domain") : null;

  return (
    <nav aria-labelledby={titleId} className="mb-6">
      <h2 id={titleId} className="mb-2 text-sm font-semibold text-gray-600">
        {t("chat.threads.title")}
      </h2>
      {threads.isError && <p className="text-sm text-red-700">{t("chat.threads.error")}</p>}
      {threads.data?.length === 0 && (
        <p className="text-sm text-gray-500">{t("chat.threads.empty")}</p>
      )}
      <ul className="space-y-1">
        {threads.data?.map((thread) => (
          <li
            key={thread.id}
            className={cn(
              "group rounded px-2 py-1 text-sm",
              thread.id === current ? "bg-blue-50" : "hover:bg-gray-50",
            )}
          >
            {editing === thread.id ? (
              <form onSubmit={(e) => save(e, thread.id)} className="flex gap-1">
                <input
                  aria-label={t("chat.threads.newTitle")}
                  className="min-w-0 flex-1 rounded border border-gray-300 px-1 text-sm"
                  maxLength={80}
                  value={title}
                  autoFocus
                  onChange={(e) => setTitle(e.target.value)}
                  onKeyDown={(e) => {
                    if (e.key === "Escape") setEditing(null);
                  }}
                />
                <button type="submit" className="text-xs text-blue-800" disabled={!title.trim()}>
                  {t("chat.threads.save")}
                </button>
              </form>
            ) : (
              <div className="flex items-center gap-1">
                <button
                  type="button"
                  aria-current={thread.id === current ? "page" : undefined}
                  className="min-w-0 flex-1 truncate text-left"
                  onClick={() => onOpen(thread.id)}
                >
                  {name(thread)}
                </button>
                <button
                  type="button"
                  aria-label={t("chat.threads.rename", { title: name(thread) })}
                  className="text-xs text-gray-500 hover:text-gray-800"
                  onClick={() => {
                    setTitle(thread.title ?? "");
                    setEditing(thread.id);
                  }}
                >
                  ✎
                </button>
                <button
                  type="button"
                  aria-label={t("chat.threads.delete", { title: name(thread) })}
                  className="text-xs text-gray-500 hover:text-red-700"
                  onClick={() => {
                    remove.reset();
                    setDeleting(thread);
                  }}
                >
                  ✕
                </button>
              </div>
            )}
          </li>
        ))}
      </ul>
      {deleting && (
        <ConfirmDialog
          open
          onOpenChange={(open) => !open && setDeleting(null)}
          message={t("chat.threads.confirmDelete", { title: name(deleting) })}
          confirmLabel={t("chat.threads.deleteConfirm")}
          error={deleteError}
          busy={remove.isPending}
          onConfirm={() =>
            remove.mutate(deleting.id, {
              onSuccess: () => {
                onDeleted(deleting.id);
                setDeleting(null);
              },
            })
          }
        />
      )}
    </nav>
  );
}

import { type FormEvent, useId, useState } from "react";
import { Pencil, Trash2 } from "lucide-react";
import { useTranslation } from "react-i18next";

import { Alert } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/form";
import { Skeleton } from "@/components/ui/skeleton";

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
    <nav aria-labelledby={titleId}>
      <h2 id={titleId} className="mb-2 px-2 text-xs font-semibold tracking-wide text-muted-foreground uppercase">
        {t("chat.threads.title")}
      </h2>
      {threads.isError && <Alert tone="danger" className="mb-3">{t("chat.threads.error")}</Alert>}
      {threads.isPending && <Skeleton className="h-24" />}
      {threads.data?.length === 0 && (
        <p className="px-2 text-sm text-muted-foreground">{t("chat.threads.empty")}</p>
      )}
      <ul className="space-y-0.5">
        {threads.data?.map((thread) => (
          <li
            key={thread.id}
            className={cn(
              "group rounded-control px-2 py-1.5 text-sm transition-colors",
              thread.id === current ? "bg-accent font-medium text-accent-foreground" : "hover:bg-muted",
            )}
          >
            {editing === thread.id ? (
              <form onSubmit={(e) => save(e, thread.id)} className="flex gap-1">
                <Input
                  aria-label={t("chat.threads.newTitle")}
                  className="h-8 min-w-0 flex-1"
                  maxLength={80}
                  value={title}
                  autoFocus
                  onChange={(e) => setTitle(e.target.value)}
                  onKeyDown={(e) => {
                    if (e.key === "Escape") setEditing(null);
                  }}
                />
                <Button type="submit" size="sm" disabled={!title.trim()}>
                  {t("chat.threads.save")}
                </Button>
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
                  title={t("chat.threads.rename", { title: name(thread) })}
                  className="rounded p-1 text-muted-foreground opacity-0 transition-opacity group-hover:opacity-100 hover:text-foreground focus-visible:opacity-100"
                  onClick={() => {
                    setTitle(thread.title ?? "");
                    setEditing(thread.id);
                  }}
                >
                  <Pencil size={14} aria-hidden="true" />
                </button>
                <button
                  type="button"
                  aria-label={t("chat.threads.delete", { title: name(thread) })}
                  title={t("chat.threads.delete", { title: name(thread) })}
                  className="rounded p-1 text-muted-foreground opacity-0 transition-opacity group-hover:opacity-100 hover:text-danger focus-visible:opacity-100"
                  onClick={() => {
                    remove.reset();
                    setDeleting(thread);
                  }}
                >
                  <Trash2 size={14} aria-hidden="true" />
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

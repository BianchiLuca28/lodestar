import type { ComponentPropsWithoutRef } from "react";
import ReactMarkdown, { type Components } from "react-markdown";
import remarkGfm from "remark-gfm";

import { cn } from "@/lib/utils";

// An answer's Markdown (#239), styled with the theme tokens. Raw HTML is never rendered
// (react-markdown's default) and links show as plain text: the cited sources are the links.

interface HastNode {
  type: string;
  tagName?: string;
  value?: string;
  properties?: Record<string, unknown>;
  children?: HastNode[];
}

const CITATION = /\[(\d+)\]/g;

/** Wraps each citation marker "[n]" in a badge, keeping its text; never inside code. */
function rehypeCitations() {
  const walk = (node: HastNode) => {
    if (!node.children || node.tagName === "code" || node.tagName === "pre") return;
    node.children = node.children.flatMap((child): HastNode[] => {
      if (child.type !== "text" || !child.value || !CITATION.test(child.value)) {
        walk(child);
        return [child];
      }
      CITATION.lastIndex = 0;
      const out: HastNode[] = [];
      let last = 0;
      for (const match of child.value.matchAll(CITATION)) {
        if (match.index > last) out.push({ type: "text", value: child.value.slice(last, match.index) });
        out.push({
          type: "element",
          tagName: "span",
          properties: { dataCitation: match[1] },
          children: [{ type: "text", value: match[0] }],
        });
        last = match.index + match[0].length;
      }
      if (last < child.value.length) out.push({ type: "text", value: child.value.slice(last) });
      return out;
    });
  };
  return (tree: HastNode) => walk(tree);
}

const components: Components = {
  p: (props) => <p className="my-2 first:mt-0 last:mb-0" {...strip(props)} />,
  ul: (props) => <ul className="my-2 list-disc space-y-1 pl-5 marker:text-muted-foreground" {...strip(props)} />,
  ol: (props) => <ol className="my-2 list-decimal space-y-1 pl-5 marker:text-muted-foreground" {...strip(props)} />,
  li: (props) => <li className="pl-1 [&>ol]:my-1 [&>ul]:my-1" {...strip(props)} />,
  h1: (props) => <h3 className="mt-4 mb-2 text-base font-semibold first:mt-0" {...strip(props)} />,
  h2: (props) => <h3 className="mt-4 mb-2 text-base font-semibold first:mt-0" {...strip(props)} />,
  h3: (props) => <h4 className="mt-3 mb-1.5 font-semibold first:mt-0" {...strip(props)} />,
  h4: (props) => <h4 className="mt-3 mb-1.5 font-semibold first:mt-0" {...strip(props)} />,
  strong: (props) => <strong className="font-semibold text-foreground" {...strip(props)} />,
  blockquote: (props) => (
    <blockquote className="my-2 border-l-2 border-border pl-3 text-muted-foreground" {...strip(props)} />
  ),
  code: ({ className, ...props }) => (
    <code
      className={cn(
        "rounded bg-muted px-1 py-0.5 font-mono text-[0.85em]",
        // inside a code block the <pre> frames it
        "[pre_&]:bg-transparent [pre_&]:p-0",
        className,
      )}
      {...strip(props)}
    />
  ),
  pre: (props) => (
    <pre className="my-2 overflow-x-auto rounded-control border border-border bg-muted p-3 text-xs" {...strip(props)} />
  ),
  table: (props) => (
    <div className="my-2 overflow-x-auto">
      <table className="w-full border-collapse text-left text-xs" {...strip(props)} />
    </div>
  ),
  th: (props) => <th className="border-b border-border px-2 py-1.5 font-semibold" {...strip(props)} />,
  td: (props) => <td className="border-b border-border px-2 py-1.5" {...strip(props)} />,
  hr: () => <hr className="my-3 border-border" />,
  a: ({ children }) => <span className="underline decoration-dotted underline-offset-2">{children}</span>,
  img: () => null,
  span: ({ className, ...props }) => {
    const citation = (props as Record<string, unknown>)["data-citation"];
    return (
      <span
        className={cn(
          citation !== undefined &&
            "mx-0.5 rounded bg-accent px-1 py-px align-[1px] text-[0.75em] font-semibold text-accent-foreground tabular-nums",
          className,
        )}
        {...strip(props)}
      />
    );
  },
};

/** react-markdown passes the hast node along; it must not reach the DOM. */
function strip<T extends { node?: unknown }>(props: T): Omit<T, "node"> {
  const rest = { ...props };
  delete rest.node;
  return rest;
}

export function Markdown({ children, className }: { children: string } & Pick<ComponentPropsWithoutRef<"div">, "className">) {
  return (
    <div className={cn("leading-relaxed break-words", className)}>
      <ReactMarkdown remarkPlugins={[remarkGfm]} rehypePlugins={[rehypeCitations]} components={components}>
        {children}
      </ReactMarkdown>
    </div>
  );
}

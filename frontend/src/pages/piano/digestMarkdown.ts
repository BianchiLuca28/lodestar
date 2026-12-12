// The monthly digest is plain text, written for Telegram (jobs/digest.py). On Piano it is shown
// formatted (#245): the first line is a heading, a line right above a list is that list's title,
// and the other line breaks are kept. The text itself is never changed.

const LIST_ITEM = /^(\d+\.|-)\s/;

export function digestMarkdown(text: string): string {
  if (!text.trim()) return "";
  const blocks = text.split(/\n{2,}/);
  return blocks
    .map((block, index) => {
      const lines = block.split("\n");
      if (index === 0 && lines.length === 1) return `### ${lines[0] ?? ""}`;
      const [first, ...rest] = lines;
      if (first !== undefined && !LIST_ITEM.test(first) && rest.length > 0 && rest.every((l) => LIST_ITEM.test(l))) {
        return `**${first}**\n\n${rest.join("\n")}`;
      }
      if (lines.every((l) => LIST_ITEM.test(l))) return lines.join("\n");
      return lines.join("  \n"); // a hard break: the line stays a line
    })
    .join("\n\n");
}

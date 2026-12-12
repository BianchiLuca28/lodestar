/** Lodestar's mark: the guiding star and a small companion star, on clay (ADR 0034).
 * The same drawing is public/favicon.svg and public/apple-touch-icon.png. */
export function Logo({ size = 32 }: { size?: number }) {
  return (
    <svg width={size} height={size} viewBox="0 0 32 32" aria-hidden="true" className="shrink-0">
      <rect width="32" height="32" rx="9" fill="#b9532c" />
      <path d="M16 5.5 18.3 13.7 26.5 16 18.3 18.3 16 26.5 13.7 18.3 5.5 16 13.7 13.7Z" fill="#fff8f1" />
      <circle cx="23.5" cy="8.5" r="1.6" fill="#fff8f1" opacity="0.75" />
    </svg>
  );
}

import { expectThemeTokensOnly } from "@/test/themeTokensOnly";

// The shared components use only the theme tokens (ADR 0034), so dark mode is a swap of values.
expectThemeTokensOnly(__dirname);

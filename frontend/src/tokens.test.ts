import { expectThemeTokensOnly } from "@/test/themeTokensOnly";

// Dark mode can't regress (#226): every source file under src/ uses the theme tokens only. The
// theme itself lives in index.css; the logo keeps its brand colours in both themes; the component
// sheet is for development only.
expectThemeTokensOnly(__dirname, ["components/Logo.tsx", "dev/ComponentSheet.tsx"]);

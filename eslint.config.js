import js from "@eslint/js";
import reactHooks from "eslint-plugin-react-hooks";
import globals from "globals";
import tseslint from "typescript-eslint";

export default tseslint.config(
  { ignores: [".worktrees/", "factory/", ".venv/", "data/", "web/dist/"] },
  js.configs.recommended,
  tseslint.configs.recommended,
  reactHooks.configs.flat.recommended,
  {
    files: ["web/src/**", "web/test/**"],
    languageOptions: { globals: globals.browser },
  },
  {
    files: ["web/dev/**", "vite.config.ts"],
    languageOptions: { globals: globals.node },
  },
);

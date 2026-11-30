// title: Unit runner configuration
// layer: frontend
// summary: Vitest over this app's own modules and its doc generator (`npm run test:unit`, `make test-fe-unit`).
//
// The include list is explicit so the runner never collects the browser
// journeys under e2e/, and passWithNoTests is stated rather than left to a
// default: a suite that finds no test fails the gate. allowOnly is stated for
// the same reason: the runner otherwise honours a focused test (`.only`)
// whenever CI is unset, skipping the rest of the suite and still exiting 0.
import react from "@vitejs/plugin-react";
import { defineConfig } from "vitest/config";

export default defineConfig({
  plugins: [react()],
  test: {
    include: ["src/**/*.test.{ts,tsx}", "scripts/**/*.test.ts"],
    environment: "jsdom",
    globals: true,
    setupFiles: ["./src/test/setup.ts"],
    css: false,
    passWithNoTests: false,
    allowOnly: false,
  },
});

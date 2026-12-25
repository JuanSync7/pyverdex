import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { SkippedInputs } from "./SkippedInputs";

describe("SkippedInputs", () => {
  it("names each file the audit could not read", () => {
    render(
      <SkippedInputs
        items={[
          { path: "src/pkg/broken.py", stage: "edge map", reason: "SyntaxError: invalid syntax" },
          { path: "tests/test_broken.py", stage: "test realness", reason: "SyntaxError: invalid syntax" },
        ]}
      />,
    );
    expect(screen.getByRole("alert").textContent).toContain("2 files could not be read");
    expect(screen.getByText("src/pkg/broken.py")).toBeTruthy();
    expect(screen.getByText("tests/test_broken.py")).toBeTruthy();
  });

  it("shows nothing when every file was read", () => {
    const { container } = render(<SkippedInputs items={[]} />);
    expect(container.innerHTML).toBe("");
  });
});

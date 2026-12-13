import { describe, it, expect } from "vitest";
import { render, screen } from "@testing-library/react";
import React from "react";
import { Markdown, parseBlocks } from "./Markdown";

describe("Markdown", () => {
  it("renders headings, bold, inline code and lists instead of raw symbols", () => {
    const { container } = render(
      <Markdown source={"## Root cause\n**Steps:** turn off `wifi`\n\n- one\n- two"} />
    );
    expect(screen.getByRole("heading", { name: "Root cause" })).toBeInTheDocument();
    expect(screen.getByText("Steps:").tagName).toBe("STRONG");
    expect(screen.getByText("wifi").tagName).toBe("CODE");
    expect(screen.getAllByRole("listitem")).toHaveLength(2);
    expect(container.textContent).not.toContain("**");
    expect(container.textContent).not.toContain("##");
  });

  it("never turns ticket text into HTML", () => {
    const { container } = render(<Markdown source={'<img src=x onerror="alert(1)"> [x](javascript:alert(1))'} />);
    expect(container.querySelector("img")).toBeNull();
    expect(container.querySelector("a")).toBeNull();
    expect(container.textContent).toContain("<img");
  });

  it("colours diff lines in a fenced diff block", () => {
    render(<Markdown source={"```diff\n-old line\n+new line\n```"} />);
    expect(screen.getByText("+new line").className).toContain("bg-[#E9F7EE]");
    expect(screen.getByText("-old line").className).toContain("bg-[#FDECEC]");
  });

  it("keeps an unclosed code block instead of losing text", () => {
    expect(parseBlocks("```\nstill here")).toEqual([{ kind: "code", lang: "", lines: ["still here"] }]);
  });
});

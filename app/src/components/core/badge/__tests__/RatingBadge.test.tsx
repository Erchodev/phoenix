import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it } from "vitest";

import { installTestMatchMedia } from "@phoenix/__tests__/installTestMatchMedia";
import { ThemeProvider } from "@phoenix/contexts/ThemeContext";

import { RatingBadge } from "../RatingBadge";

installTestMatchMedia();

let container: HTMLDivElement;
let root: Root;

function render(element: React.ReactNode) {
  act(() => {
    root.render(<ThemeProvider>{element}</ThemeProvider>);
  });
}

beforeEach(() => {
  container = document.createElement("div");
  document.body.appendChild(container);
  root = createRoot(container);
});

afterEach(() => {
  act(() => {
    root.unmount();
  });
  container.remove();
});

describe("RatingBadge", () => {
  it("renders the score as a rounded percent", () => {
    render(<RatingBadge score={0.75} band="ready" />);
    expect(container.querySelector(".badge")?.textContent).toContain("75%");
  });

  it.each([
    ["ready", "success"],
    ["needs_tweaking", "warning"],
    ["needs_rework", "danger"],
  ] as const)("maps band %s to badge variant %s", (band, variant) => {
    render(<RatingBadge score={0.5} band={band} />);
    expect(container.querySelector(".badge")?.getAttribute("data-variant")).toBe(variant);
  });

  it("falls back to the default variant for an unrecognized band", () => {
    render(<RatingBadge score={0.5} band="unknown" />);
    expect(container.querySelector(".badge")?.getAttribute("data-variant")).toBe("default");
  });

  it("appends the band label only when showLabel is set", () => {
    render(<RatingBadge score={0.9} band="ready" showLabel />);
    expect(container.querySelector(".badge")?.textContent).toBe("90% · Ready");
  });
});

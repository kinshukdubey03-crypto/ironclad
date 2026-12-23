import { describe, expect, it } from "vitest";
import { render, screen } from "@testing-library/react";
import { Badge, Progress, Table, formatBytes, formatDuration } from "../components/ui";

describe("formatBytes", () => {
  it("formats binary units and unknown values", () => {
    expect(formatBytes(null)).toBe("—");
    expect(formatBytes(0)).toBe("0 B");
    expect(formatBytes(1024)).toBe("1.0 KiB");
    expect(formatBytes(5 * 1024 * 1024 * 1024)).toBe("5.0 GiB");
  });
});

describe("formatDuration", () => {
  it("formats seconds, minutes and hours", () => {
    expect(formatDuration(null)).toBe("—");
    expect(formatDuration(2.5)).toBe("2.5s");
    expect(formatDuration(90)).toBe("1m 30s");
    expect(formatDuration(3700)).toBe("1h 1m");
  });
});

describe("Badge", () => {
  it("uses an honest tone per state", () => {
    render(
      <>
        <Badge value="HEALTHY" />
        <Badge value="VERIFICATION_OVERDUE" />
        <Badge value="FAILED" />
        <Badge value="UNKNOWN_STATE" />
      </>,
    );
    expect(screen.getByText("healthy")).toHaveClass("badge", "ok");
    expect(screen.getByText("verification overdue")).toHaveClass("badge", "warn");
    expect(screen.getByText("failed")).toHaveClass("badge", "crit");
    expect(screen.getByText("unknown state")).toHaveClass("badge", "muted");
  });
});

describe("Table", () => {
  it("renders an accessible empty state", () => {
    render(<Table columns={[{ key: "a", label: "A" }]} rows={[]} empty="Nothing here." />);
    expect(screen.getByText("Nothing here.")).toBeInTheDocument();
  });

  it("renders column headers", () => {
    render(
      <Table
        columns={[
          { key: "name", label: "Name" },
          { key: "size", label: "Size", numeric: true },
        ]}
        rows={[{ key: "r1", name: "snapshot", size: 12 }]}
        caption="Snapshots"
      />,
    );
    expect(screen.getByRole("columnheader", { name: "Name" })).toBeInTheDocument();
    expect(screen.getByRole("cell", { name: "snapshot" })).toBeInTheDocument();
  });
});

describe("Progress", () => {
  it("exposes its value to assistive technology", () => {
    render(<Progress value={42.4} tone="warn" />);
    const bar = screen.getByRole("progressbar");
    expect(bar).toHaveAttribute("aria-valuenow", "42");
    expect(bar.className).toContain("warn");
  });
});
